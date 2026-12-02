"""Score model predictions against the FinChartRead-30 v2 answer key.

Run:  python score_FinChartRead_real.py predictions.jsonl [--tol-scale 1.5]
      python score_FinChartRead_real.py --selftest

--tol-scale multiplies the tolerance of items whose tolerance was computed from chart-reading precision
(tolerance_basis = "computed"). 1.0 is the default (a reader with 0.7% of axis range error passes ~95%);
1.5-2.0 is a more lenient setting. Hand-set and zero tolerances are never scaled.

predictions.jsonl: one JSON object per line, {"id": "Q001", "answer": 70}. A line may also hold the
model's full JSON ({"id": ..., "answer": ..., "unit": ..., "reasoning": ...}); only "answer" is used.
Numeric answers may be strings such as "72,000" or "7.2 CNY"; the first number found is used.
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


TOL_SCALE = 1.0


def is_correct(k, pred):
    if pred is None:
        return False
    if k["answer_type"] == "category":
        return str(pred).strip().lower() == str(k["answer"]).strip().lower()
    n = to_number(pred)
    tol = float(k["tolerance"]) * (TOL_SCALE if k.get("tolerance_basis") == "computed" else 1.0)
    return n is not None and abs(n - float(k["answer"])) <= tol + 1e-9


def score(preds):
    rows = defaultdict(lambda: [0, 0])
    total = [0, 0]
    for qid, k in key.items():
        ok = is_correct(k, preds.get(qid))
        for field in ("category", "domain", "report_style"):
            rows[(field, k[field])][0] += ok
            rows[(field, k[field])][1] += 1
        total[0] += ok
        total[1] += 1
    return total, rows


def report(preds):
    total, rows = score(preds)
    print(f"Overall: {total[0]}/{total[1]} = {100 * total[0] / total[1]:.1f}%")
    for (field, name), (c, n) in sorted(rows.items()):
        print(f"  {field:12s} {name:34s} {c}/{n}")
    missing = [q for q in key if q not in preds]
    if missing:
        print("Missing predictions:", missing)
    wrong = [q for q, k in key.items() if not is_correct(k, preds.get(q))]
    if wrong:
        print("Wrong or missing:", ", ".join(f"{q}({key[q]['authoring_id']})" for q in wrong))


def selftest():
    perfect = {q: k["answer"] for q, k in key.items()}
    assert score(perfect)[0] == [30, 30]
    broken = {q: (k["answer"] * 10 + 1000000 if k["answer_type"] != "category" else "zzz") for q, k in key.items()}
    assert score(broken)[0][0] == 0
    assert to_number("72,000 CNY") == 72000.0 and to_number("-50") == -50.0
    global TOL_SCALE
    # Computed tolerance: inside passes, outside fails, and --tol-scale widens it.
    k = key[next(q for q, v in key.items() if v["authoring_id"] == "R06")]
    TOL_SCALE = 1.0
    assert is_correct(k, k["answer"] + 0.9 * k["tolerance"]) and not is_correct(k, k["answer"] + 1.5 * k["tolerance"])
    TOL_SCALE = 2.0
    assert is_correct(k, k["answer"] + 1.5 * k["tolerance"])
    TOL_SCALE = 1.0
    # Exact items (counts and labels): no tolerance.
    k = key[next(q for q, v in key.items() if v["authoring_id"] == "C02")]
    assert is_correct(k, k["answer"]) and not is_correct(k, k["answer"] + 1)
    k = key[next(q for q, v in key.items() if v["authoring_id"] == "C04")]
    assert is_correct(k, 2024) and not is_correct(k, "2023")
    print("selftest OK")


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        selftest()
    else:
        args = sys.argv[1:]
        if "--tol-scale" in args:
            i = args.index("--tol-scale")
            TOL_SCALE = float(args[i + 1])
            del args[i:i + 2]
        preds = {}
        for line in Path(args[0]).read_text(encoding="utf-8").splitlines():
            if line.strip():
                o = json.loads(line)
                preds[o["id"]] = o.get("answer")
        report(preds)
