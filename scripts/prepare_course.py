import argparse
import csv
import io
import json
from pathlib import Path

import pymupdf


ROOT = Path(__file__).resolve().parents[1]
DATASETS = {"finchartread_real": "finchartread_real", "fintablereason": "fintablereason", "finanswerability": "finanswerability"}


def prepare(root=ROOT):
    tasks = []
    for dataset, folder in DATASETS.items():
        directory = root / "benchmarks" / "course" / folder
        instruction = (directory / "instruction.txt").read_text()
        for question in [json.loads(line) for line in (directory / "questions.jsonl").read_text().splitlines() if line.strip()]:
            public = {"instruction": instruction, "question": question["question"], "text": "", "images": [], "tables": []}
            if dataset == "finchartread_real":
                image, pdf, table = [directory / relative for relative in question["files"]]
                with pymupdf.open(pdf) as document:
                    text = "\n\n".join(page.get_text() for page in document)
                table_text = table.read_text()
                public.update(text="=== excerpt.pdf (all pages) ===\n" + text + "\n=== table.csv ===\n" + table_text,
                              images=[str(image.relative_to(root))], tables=[list(csv.reader(io.StringIO(table_text)))])
            elif dataset == "fintablereason":
                public["text"] = (directory / question["context"]).read_text()
            else:
                public["text"] = question["passage"]
            tasks.append({"id": question["id"], "dataset": dataset, "public": public})
    assert len(tasks) == 110
    return tasks


def main():
    parser = argparse.ArgumentParser(description="Prepare 110 course public inputs without reading answer keys")
    parser.add_argument("--output", type=Path, default=ROOT / "outputs" / "course_inputs.jsonl")
    args = parser.parse_args()
    tasks = prepare()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x") as stream:
        for row in tasks:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"Prepared {len(tasks)} public inputs. Pass --asset-root {ROOT} to evaluate.py.")


if __name__ == "__main__":
    main()
