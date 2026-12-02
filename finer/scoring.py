import json
import re


def extract_object(content, expected_keys=None):
    try:
        value = json.loads(content)
        if isinstance(value, dict):
            return value, True
    except (ValueError, TypeError):
        pass
    decoder = json.JSONDecoder()
    for match in re.finditer(r"\{", content or ""):
        try:
            value, unused_end = decoder.raw_decode(content[match.start():])
            if isinstance(value, dict) and any(key in value for key in (expected_keys if expected_keys is not None else ["answer", "status", "calculations"])):
                return value, False
        except ValueError:
            continue
    return None, False
