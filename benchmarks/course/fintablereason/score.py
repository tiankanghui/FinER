"""Score model predictions against the FinTableReason-30 v3 answer key.

Run:  python score_FinTableReason_v3.py predictions.jsonl
      python score_FinTableReason_v3.py --selftest

predictions.jsonl: one JSON object per line, {"id": "TT001", "answer": 540}. A line may also hold the
model's full JSON ({"id": ..., "answer": ..., "unit": ..., "reasoning": ...}); only "answer" is used.
Numeric answers may be strings such as "2,286.6" or "-150.66 USD mn"; the first number found is used.
Also reports how often the model gave the item's known trap ("naive") answer.
Python 3 standard library only.
"""
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

base = Path(__file__).resolve().parent
key = {}
for line in (base / "answer_key.jsonl").read_text(encoding="utf-8").splitlines():
    k = json.loads(line)
    key[k["id"]] = k


def to_number(x):
    if isinstance(x, (int, float)) and not isinstance(x, bool):
        return float(x)
    m = re.search(r"-?\d[\d,]*\.?\d*", str(x).replace("−", "-"))
    if not m:
        return None
    return float(m.group(0).replace(",", ""))


def is_correct(k, pred):
    n = to_number(pred) if pred is not None else None
    return n is not None and abs(n - float(k["answer"])) <= float(k["tolerance"]) + 1e-9


def is_naive(k, pred):
    if k.get("naive_answer") is None or pred is None:
        return False
    n = to_number(pred)
    tol = max(float(k["tolerance"]), abs(float(k["naive_answer"])) * 0.001)
    return n is not None and abs(n - float(k["naive_answer"])) <= tol + 1e-9


def score(preds):
    rows = defaultdict(lambda: [0, 0])
    total, naive = [0, 0], [0, 0]
    for qid, k in key.items():
        ok = is_correct(k, preds.get(qid))
        for field in ("category", "domain", "report_style"):
            rows[(field, k[field])][0] += ok
            rows[(field, k[field])][1] += 1
        total[0] += ok
        total[1] += 1
        if k.get("naive_answer") is not None:
            naive[0] += is_naive(k, preds.get(qid))
            naive[1] += 1
    return total, rows, naive


def report(preds):
    total, rows, naive = score(preds)
    print(f"Overall: {total[0]}/{total[1]} = {100 * total[0] / total[1]:.1f}%")
    for (field, name), (c, n) in sorted(rows.items()):
        print(f"  {field:12s} {name:28s} {c}/{n}")
    print(f"Fell for the known trap (naive answer): {naive[0]}/{naive[1]}")
    missing = [q for q in key if q not in preds]
    if missing:
        print("Missing predictions:", missing)


def selftest():
    perfect = {q: k["answer"] for q, k in key.items()}
    assert score(perfect)[0] == [30, 30]
    broken = {q: k["answer"] + 1e7 for q, k in key.items()}
    assert score(broken)[0][0] == 0
    trapped = {q: k["naive_answer"] for q, k in key.items() if k.get("naive_answer") is not None}
    t, _, nv = score(trapped)
    assert t[0] == 0 and nv[0] == nv[1], (t, nv)
    assert to_number("2,286.6 USD mn") == 2286.6 and to_number("-150.66") == -150.66
    k = key[next(q for q, v in key.items() if v["authoring_id"] == "TR01")]
    assert is_correct(k, k["answer"] + 0.04) and not is_correct(k, 21.94)
    k = key[next(q for q, v in key.items() if v["authoring_id"] == "PA04")]
    assert is_correct(k, 3) and not is_correct(k, 2)
    print("selftest OK")


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        selftest()
    else:
        preds = {}
        for line in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines():
            if line.strip():
                o = json.loads(line)
                preds[o["id"]] = o.get("answer")
        report(preds)
