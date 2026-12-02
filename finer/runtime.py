import base64
import copy
import hashlib
import importlib
import json
import mimetypes
import os
from pathlib import Path
import sys
import time
import urllib.error
import urllib.parse
import urllib.request


ROOT = Path(__file__).resolve().parents[1]
SAMPLING = {"temperature": 1.0, "top_p": 0.95, "top_k": 20, "seed": 20261124}
LIMITS = {"generation_tokens": 32768, "context_tokens": 131072,
          "context_safety_tokens": 2048, "image_tokens": 4096,
          "model_calls": 64, "identical_requests": 3, "notes": 256,
          "wall_seconds": 14400}
_PROFILE = None
PRIVATE_FIELDS = {"reference", "gold", "gold_answer", "answer_key", "rationale",
                  "required_outputs", "status", "primary_capability", "stratum"}


def load_engine(profile="course"):
    global _PROFILE
    if profile not in {"public", "course"}:
        raise ValueError("Profile must be public or course")
    if _PROFILE is not None and _PROFILE != profile:
        raise ValueError("Use a separate process for each frozen profile")
    engine = ROOT / "finer" / "engine"
    for path in (engine / "common", engine / "profiles" / profile):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))
    _PROFILE = profile
    return importlib.import_module("harness")


def image_content(path):
    path = Path(path).resolve()
    content_type = mimetypes.guess_type(path.name)[0]
    if content_type not in {"image/png", "image/jpeg", "image/webp"}:
        raise ValueError("Unsupported local image type")
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return {"type": "image_url", "image_url": {"url": f"data:{content_type};base64,{encoded}"}}


def observation(public, asset_root):
    if not isinstance(public, dict) or PRIVATE_FIELDS & public.keys():
        raise ValueError("Pass public inputs only; references and labels stay in the scorer")
    public = copy.deepcopy(public)
    if "messages" in public:
        messages = public["messages"]
    else:
        context = public.get("text", "")
        text = ("Report context:\n" + context + "\n\n" if context else "")
        text += "Question:\n" + public["question"]
        images = public.get("images", [])
        content = [{"type": "text", "text": text}]
        asset_root = Path(asset_root).resolve()
        resolved_images = []
        for relative in images:
            path = (asset_root / relative).resolve()
            if not path.is_relative_to(asset_root):
                raise ValueError("Image path escapes the input directory")
            content.append(image_content(path))
            resolved_images.append(str(path))
        public["images"] = resolved_images
        messages = [{"role": "system", "content": public["instruction"]},
                    {"role": "user", "content": content if images else text}]
    context_estimate(messages)
    return {"public": public, "messages": copy.deepcopy(messages)}


def context_estimate(messages, tokenizer=None):
    if not isinstance(messages, list) or not messages:
        raise ValueError("messages must be a nonempty list")
    texts = []
    images = 0
    for message in messages:
        if not isinstance(message, dict) or message.get("role") not in {"system", "user", "assistant", "tool"}:
            raise ValueError("Invalid message role")
        content = message.get("content", "")
        if isinstance(content, str):
            texts.append(content)
        elif isinstance(content, list):
            for part in content:
                if part.get("type") == "text":
                    texts.append(str(part.get("text", "")))
                elif part.get("type") == "image_url" and part.get("image_url", {}).get("url", "").startswith("data:image/"):
                    images += 1
                else:
                    raise ValueError("Only text and embedded local images are supported")
        else:
            raise ValueError("Invalid message content")
    text = "\n".join(texts)
    count = len(tokenizer.encode(text, add_special_tokens=False).ids) if tokenizer else len(text.encode("utf-8"))
    return count + 32 * len(messages) + images * LIMITS["image_tokens"]


class SolverSDK:
    def __init__(self, base_url, model, tokenizer=None, timeout=7200, api_key=None, transport=None):
        self.base_url = base_url.rstrip("/")
        address = urllib.parse.urlparse(self.base_url)
        if address.scheme not in {"http", "https"} or not address.hostname or address.username or address.password:
            raise ValueError("Use an HTTP(S) API base URL without embedded credentials")
        if address.query or address.fragment:
            raise ValueError("API base URL cannot contain a query or fragment")
        self.model_name = model
        self.tokenizer = tokenizer
        self.timeout = timeout
        self.api_key = api_key if api_key is not None else os.environ.get("FINER_API_KEY", "")
        self.transport = transport
        self.remaining_tokens = LIMITS["generation_tokens"]
        self.calls = []
        self.notes = []
        self.signatures = {}
        self.started = time.monotonic()

    def note(self, value):
        if len(self.notes) >= LIMITS["notes"]:
            raise ValueError("Tool-note limit exceeded")
        self.notes.append(copy.deepcopy(value))

    def request(self, payload):
        if self.transport is not None:
            return self.transport(copy.deepcopy(payload))
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = "Bearer " + self.api_key
        request = urllib.request.Request(self.base_url + "/chat/completions",
                                         data=json.dumps(payload, ensure_ascii=False).encode(), headers=headers)
        host = urllib.parse.urlparse(self.base_url).hostname
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({})) if host in {"localhost", "127.0.0.1", "::1"} else urllib.request.build_opener()
        remaining_seconds = LIMITS["wall_seconds"] - (time.monotonic() - self.started)
        with opener.open(request, timeout=min(self.timeout, remaining_seconds)) as response:
            return json.load(response)

    def model(self, messages, max_tokens=None):
        requested = self.remaining_tokens if max_tokens is None else max_tokens
        if type(requested) is not int or not 1 <= requested <= self.remaining_tokens:
            raise ValueError("Request exceeds the shared per-item generation budget")
        if len(self.calls) >= LIMITS["model_calls"]:
            raise ValueError("Model-call safety limit exceeded")
        if time.monotonic() - self.started >= LIMITS["wall_seconds"]:
            raise TimeoutError("Per-item wall-time limit exceeded")
        if context_estimate(messages, self.tokenizer) + requested + LIMITS["context_safety_tokens"] > LIMITS["context_tokens"]:
            return {"content": "", "error": "Context too large: compress working history, keep original evidence accessible",
                    "finish_reason": "context_guard", "completion_tokens": 0, "remaining_tokens": self.remaining_tokens}
        signature = hashlib.sha256(json.dumps([messages, requested], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        self.signatures[signature] = self.signatures.get(signature, 0) + 1
        if self.signatures[signature] > LIMITS["identical_requests"]:
            raise ValueError("Repeated identical request without new information")
        payload = dict(SAMPLING, model=self.model_name, messages=messages, max_tokens=requested,
                       stream=False, chat_template_kwargs={"enable_thinking": False})
        started = time.monotonic()
        error = None
        finish_reason = None
        content = ""
        reasoning = ""
        usage = {}
        charged = requested
        try:
            response = self.request(payload)
            if response.get("model") != self.model_name:
                raise ValueError("Response model differs from the requested fixed solver")
            choice = response["choices"][0]
            content = choice["message"].get("content") or ""
            if not isinstance(content, str):
                raise ValueError("Response content must be a string")
            reasoning = choice["message"].get("reasoning_content") or choice["message"].get("reasoning") or ""
            if "</think>" in content:
                prefix, separator, content = content.rpartition("</think>")
                reasoning = reasoning or prefix.removeprefix("<think>").strip()
                content = content.strip()
            elif content.lstrip().startswith("<think>"):
                reasoning = reasoning or content.lstrip()[7:]
                content = ""
            usage = response.get("usage") or {}
            charged = usage.get("completion_tokens", requested)
            if type(charged) is not int or not 0 <= charged <= requested:
                charged = requested
                raise ValueError("Invalid server-reported completion usage")
            finish_reason = choice.get("finish_reason")
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError, IndexError, TypeError):
            error = "Solver request failed; check endpoint, model identity and response schema"
        self.remaining_tokens -= charged
        result = {"content": content, "reasoning_content": reasoning, "error": error,
                  "finish_reason": finish_reason, "completion_tokens": charged,
                  "remaining_tokens": self.remaining_tokens}
        self.calls.append({"request": copy.deepcopy(payload), "result": copy.deepcopy(result),
                           "usage": usage, "latency_seconds": time.monotonic() - started})
        return result


def solve(public, sdk, arm="finer", profile="course", asset_root=ROOT):
    observed = observation(public, asset_root)
    if arm not in {"raw", "format", "finer"}:
        raise ValueError("Unknown evaluation arm")
    if arm == "finer":
        answer = load_engine(profile).solve(observed, sdk)
    else:
        if arm == "format":
            from finer.format_baseline import format_messages
            system = observed["messages"][0].get("content", "")
            messages = format_messages(observed["messages"]) if isinstance(system, str) and '"program"' in system else observed["messages"]
        else:
            messages = observed["messages"]
        answer = sdk.model(messages, max_tokens=sdk.remaining_tokens)["content"]
    if isinstance(answer, dict):
        answer = json.dumps(answer, ensure_ascii=False)
    if not isinstance(answer, str):
        raise TypeError("The harness must return text or a JSON object")
    errors = [call["result"]["error"] for call in sdk.calls if call["result"].get("error")]
    return {"content": answer, "model_calls": len(sdk.calls), "calls": sdk.calls,
            "notes": sdk.notes, "completion_tokens": LIMITS["generation_tokens"] - sdk.remaining_tokens,
            "finish_reason": sdk.calls[-1]["result"]["finish_reason"] if sdk.calls else "stop",
            "error": errors[-1] if errors else None}
