import argparse
import json
from pathlib import Path
import runpy
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from finer.scoring import extract_object


def score(predictions, root=ROOT):
    keys = {}
    graders = {}
    for dataset in ("finchartread_real", "fintablereason", "finanswerability"):
        directory = root / "benchmarks" / "course" / dataset
        keys[dataset] = {row["id"]: row for row in map(json.loads, (directory / "answer_key.jsonl").read_text().splitlines())}
        graders[dataset] = runpy.run_path(str(directory / "score.py"))
    indexed = {}
    for row in predictions:
        key = row["dataset"], row["id"]
        if key in indexed or key[0] not in keys or key[1] not in keys[key[0]]:
            raise ValueError("Duplicate or unknown prediction ID")
        indexed[key] = row
    rows = []
    for dataset, references in keys.items():
        for identifier, gold in references.items():
            record = indexed.get((dataset, identifier), {})
            result = record.get("result", {})
            value, strict_json = extract_object(result.get("content", ""))
            if dataset != "finanswerability":
                correct = graders[dataset]["is_correct"](gold, value.get("answer") if value else None)
            else:
                grader = graders[dataset]
                valid = grader["valid_schema"](value)
                delivered = valid and result.get("finish_reason") != "length" and not result.get("error")
                numeric = grader["numeric_checks"](value, gold)[0] if delivered else None
                correct = bool(delivered and value["status"] == gold["status"] and (numeric == 1 or not gold["required_outputs"]))
            rows.append({"dataset": dataset, "id": identifier, "correct": bool(correct), "prediction_present": bool(record)})
    summary = []
    for dataset, references in keys.items():
        selected = [row for row in rows if row["dataset"] == dataset]
        correct = sum(row["correct"] for row in selected)
        summary.append({"dataset": dataset, "questions": len(references), "predictions": sum(row["prediction_present"] for row in selected),
                        "correct": correct, "score": correct / len(references)})
    return {"by_dataset": summary, "questions": 110, "correct": sum(row["correct"] for row in rows),
            "score": sum(row["correct"] for row in rows) / 110, "items": rows}


def main():
    parser = argparse.ArgumentParser(description="Score course predictions with the recorded primary metrics; missing items remain in denominators")
    parser.add_argument("predictions", type=Path)
    args = parser.parse_args()
    records = [json.loads(line) for line in args.predictions.read_text().splitlines() if line.strip()]
    print(json.dumps(score(records), indent=2))


if __name__ == "__main__":
    main()
