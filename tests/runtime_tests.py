import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from finer.runtime import SolverSDK, observation, solve
from finer.scoring import extract_object
from prepare_course import prepare


class RuntimeTests(unittest.TestCase):
    def test_scoring_preserves_first_delivered_object(self):
        value, strict = extract_object('{"answer":3}\n{"answer":5}')
        self.assertEqual(value["answer"], 3)
        self.assertFalse(strict)

    def test_budget_is_shared_across_requests(self):
        responses = iter([{"model": "test", "choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
                           "usage": {"completion_tokens": 120}}] * 2)
        sdk = SolverSDK("http://127.0.0.1:8014/v1", "test", transport=lambda payload: next(responses))
        messages = [{"role": "user", "content": "Compute a ratio"}]
        sdk.model(messages, max_tokens=1000)
        sdk.model(messages, max_tokens=1000)
        self.assertEqual(sdk.remaining_tokens, 32768 - 240)
        self.assertFalse(sdk.calls[0]["request"]["chat_template_kwargs"]["enable_thinking"])
        with self.assertRaises(ValueError):
            sdk.model(messages, max_tokens=32768)

    def test_credentials_are_not_written_to_trajectories(self):
        sdk = SolverSDK("http://127.0.0.1:8014/v1", "test", api_key="example-private-value",
                        transport=lambda payload: {"model": "test", "choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}], "usage": {"completion_tokens": 1}})
        sdk.model([{"role": "user", "content": "Compute"}], max_tokens=100)
        self.assertNotIn("example-private-value", json.dumps(sdk.calls))

    def test_public_inputs_reject_references(self):
        with self.assertRaises(ValueError):
            observation({"question": "Compute", "reference": {"answer": 5}}, ROOT)

    def test_preparation_contains_all_110_items_without_answers(self):
        tasks = prepare()
        self.assertEqual(len(tasks), 110)
        self.assertTrue(all(set(task) == {"id", "dataset", "public"} for task in tasks))
        self.assertTrue(all("reference" not in task["public"] for task in tasks))

    def test_all_report_table_items_execute_without_a_model(self):
        keys = {row["id"]: row for row in map(json.loads, (ROOT / "benchmarks/course/fintablereason/answer_key.jsonl").read_text().splitlines())}
        grader = __import__("runpy").run_path(str(ROOT / "benchmarks/course/fintablereason/score.py"))
        tasks = [row for row in prepare() if row["dataset"] == "fintablereason"]
        for task in tasks:
            def forbidden(payload):
                raise AssertionError("This recorded deterministic case must not call the model")
            sdk = SolverSDK("http://127.0.0.1:8014/v1", "test", transport=forbidden)
            result = solve(task["public"], sdk, asset_root=ROOT)
            value = json.loads(result["content"])
            self.assertEqual(result["model_calls"], 0, task["id"])
            self.assertTrue(grader["is_correct"](keys[task["id"]], value["answer"]), task["id"])


if __name__ == "__main__":
    unittest.main()
