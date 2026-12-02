import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from finer.runtime import SolverSDK, solve


def main():
    parser = argparse.ArgumentParser(description="Evaluate public inputs with a fixed FinER profile or single-call QA")
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--base-url", default="http://127.0.0.1:8014/v1")
    parser.add_argument("--model", default="qwen35-4b")
    parser.add_argument("--arm", choices=("raw", "format", "finer"), default="finer")
    parser.add_argument("--profile", choices=("public", "course"), default="course")
    parser.add_argument("--concurrency", type=int, default=16)
    parser.add_argument("--asset-root", type=Path)
    parser.add_argument("--tokenizer", type=Path)
    args = parser.parse_args()
    if not 1 <= args.concurrency <= 128:
        parser.error("Concurrency must be between 1 and 128")
    if args.output.exists():
        parser.error("Output already exists; choose a new path to preserve earlier runs")
    inputs = [json.loads(line) for line in args.inputs.read_text().splitlines() if line.strip()]
    keys = [(row.get("dataset", "custom"), row["id"]) for row in inputs]
    if len(set(keys)) != len(keys):
        parser.error("Duplicate dataset/item IDs in input file")
    tokenizer = None
    if args.tokenizer:
        from tokenizers import Tokenizer
        tokenizer = Tokenizer.from_file(str(args.tokenizer))
    asset_root = args.asset_root or args.inputs.parent
    if args.arm != "raw":
        from finer.runtime import load_engine
        load_engine(args.profile)

    def execute(row):
        sdk = SolverSDK(args.base_url, args.model, tokenizer=tokenizer)
        try:
            result = solve(row["public"], sdk, args.arm, args.profile, asset_root)
        except Exception as exception:
            result = {"content": "", "error": type(exception).__name__, "model_calls": len(sdk.calls),
                      "calls": sdk.calls, "notes": sdk.notes, "completion_tokens": 32768 - sdk.remaining_tokens}
        return {"id": row["id"], "dataset": row.get("dataset", "custom"), "arm": args.arm,
                "profile": args.profile, "model": args.model, "result": result}

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x") as stream, ThreadPoolExecutor(max_workers=args.concurrency) as executor:
        futures = [executor.submit(execute, row) for row in inputs]
        for completed, future in enumerate(as_completed(futures), 1):
            stream.write(json.dumps(future.result(), ensure_ascii=False) + "\n")
            stream.flush()
            print(f"{completed}/{len(inputs)}", flush=True)


if __name__ == "__main__":
    main()
