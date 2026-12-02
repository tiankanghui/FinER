<p align="center">
  <img src="assets/fudan_emblem.png" alt="Fudan University" width="140">
</p>

<p align="center">
  <img src="assets/title.svg" alt="FinER: Financial Reasoning Evaluation and Reliability Improvement through Structured Refinement" width="1280">
</p>
<p align="center">Fudan University · Fintech and Artificial Intelligence Course Project</p>

FinER combines a financial benchmark suite with an evidence-bound execution harness. The project connects **benchmark design, failure diagnosis, and structured refinement** to make financial analysis more reliable without updating model weights.

- **Benchmark coverage:** chart reading, report-table reasoning, and answerability, alongside six public financial benchmarks.
- **Financial execution:** source parsing, period alignment, deterministic calculation, dialogue state, and native answer validation.
- **Matched comparison:** single-call Raw QA, a format-only control where applicable, and FinER on two fixed solver backbones.

On the complete 110-item course suite, FinER raises Qwen3.5-4B from **18.18% to 66.36%** and Qwen3.6-35B-A3B from **39.09% to 81.82%**. The public comparisons cover **6,386 questions or dialogue turns** with benchmark-specific metrics.

## How it works

<img src="assets/harness_pipeline.png" alt="FinER inference architecture" width="920">

1. **Task router** recognizes the public question, evidence structure, and output contract.
2. **Solver and financial tools** interpret evidence, bind operands, and execute financial operations.
3. **Answer guard** checks the delivered schema, program syntax, units, and numerical consistency; repairs are bounded.

A supported deterministic route can execute directly from source evidence without an LLM call. This is a component of the harness, not an improvement to model weights. All 30 final FinTableReason items use this source-parsing/calculation route. Other routes combine the fixed solver with tools and checks.

<details>
<summary><strong>Refinement: update the system, keep the model fixed</strong></summary>

<img src="assets/finer_refinement_loop.png" alt="Refinement loop" width="920">

Development failures inform changes to the router, parsers, tools, prompts, and guards. Validation compares candidates. Each evaluation runs a frozen configuration. The released code contains these frozen execution configurations, with solver weights unchanged throughout refinement.

</details>

## Quick start

Python 3.10 or later. Core financial tools use the standard library; preparation reads PDF excerpts with PyMuPDF.

```bash
git clone https://github.com/tiankanghui/FinER.git
cd FinER
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

python scripts/run_tests.py --profile course
python scripts/run_tests.py --profile public
```

The tests run **without a model server**, including all 30 deterministic report-table cases.

### Evaluate the course suite

Start an OpenAI-compatible solver endpoint, then prepare the public inputs:

```bash
python scripts/prepare_course.py

python scripts/evaluate.py \
  --inputs outputs/course_inputs.jsonl --asset-root . \
  --base-url http://127.0.0.1:8014/v1 --model qwen35-4b \
  --profile course --arm raw --concurrency 16 \
  --output outputs/raw.jsonl

python scripts/evaluate.py \
  --inputs outputs/course_inputs.jsonl --asset-root . \
  --base-url http://127.0.0.1:8014/v1 --model qwen35-4b \
  --profile course --arm finer --concurrency 16 \
  --output outputs/finer.jsonl

python scripts/score_course.py outputs/raw.jsonl
python scripts/score_course.py outputs/finer.jsonl
```

Use `--concurrency 64` or `128` when the server has sufficient capacity. Set `FINER_API_KEY` through the environment if authentication is required. Credentials are not written into trajectories. Add `--tokenizer /path/to/tokenizer.json` to use the solver's native text-token counts for the context guard; without it, the portable adapter uses a conservative UTF-8 byte estimate.

### Evaluate other prepared tasks

`evaluate.py` also accepts JSONL rows with a public observation:

```json
{"id":"example","dataset":"custom","public":{"instruction":"Return {\"answer\":\"\", \"program\":\"\"} using a sequential arithmetic program.","question":"What is the growth rate?","text":"Revenue was 100 in 2023 and 125 in 2024.","tables":[],"images":[]}}
```

Keep reference answers and capability labels outside `public`. Local image paths are relative to `--asset-root`; supplied message-oriented tasks can instead provide `public.messages`. Use `--profile public` for the public evaluation configuration. `--arm format` applies the frozen single-call program-format reminder to applicable program tasks; other contracts retain Raw QA inputs. Public tasks use their upstream scorers, **not** `score_course.py`. ConvFinQA turns must be prepared with actual preceding questions and generated answers, not gold-answer history.

## Results

Scores are percentages. `Raw → FinER` uses the same solver within each row.

| Benchmark | N | Qwen3.5-4B | Qwen3.6-35B-A3B |
|---|---:|---:|---:|
| FinQA | 1,147 | 4.88 → **65.56** | 24.59 → **75.15** |
| ConvFinQA | 1,490 turns | 26.64 → **68.12** | 37.11 → **76.04** |
| TAT-QA | 1,663 | 41.49 → **51.89** | 59.29 → **71.86** |
| TAT-DQA | 1,663 | 34.10 → **54.24** | 58.15 → **67.95** |
| BizFinBench | 360 | 24.15 → **28.47** | 35.61 → **40.06** |
| FinanceBench | 63 | 46.03 → 52.38 | 60.32 → 58.73 |
| FinChartRead Real | 30 | 50.00 → **53.33** | 76.67 → **86.67** |
| FinTableReason | 30 | 13.33 → **100.00** | 46.67 → **100.00** |
| FinAnswerability | 50 | 2.00 → **54.00** | 12.00 → **68.00** |

[Machine-readable results](results/main_results.csv) also include the format-only control. All scores retain the original denominators; benchmark metrics are not interchangeable.

### Evaluation scope

- **Public fixed partitions:** 6,386 items/turns. FinQA, TAT-QA, and TAT-DQA use prepared public test inputs; ConvFinQA uses a scored subset of official development-set turns; BizFinBench uses 360 held-out items from 500 selected examples; FinanceBench uses 63 project-partition items.
- **Course full suite:** 30 chart + 30 table + 50 answerability items. The 110-item results include development, validation, and holdout questions and describe complete-suite system performance.
- **Partitioning:** 154 development, 327 validation, and 6,443 holdout items/turns. Complete conversations and source groups are preserved. FinanceBench's additional 45 report-overlapping items are retained for regression checks and excluded from holdout.
- **Scoring:** native execution accuracy for FinQA/ConvFinQA, EM for TAT-QA/TAT-DQA, benchmark-specific scoring for BizFinBench, author tolerances for charts/tables, and status-plus-required-numeric correctness for answerability. FinanceBench uses the separately recorded project assistant semantic review, not an upstream automatic scorer.
- **Inputs:** course charts include their authored PNG, full PDF-excerpt text, and CSV. TAT-DQA uses question-conditioned PDF page images rendered at 144 dpi, without OCR text; this is distinct from its official joint pipeline.
- **Frozen profiles:** public and course evaluations have two recorded configurations. Shared tool modules are stored once; only the two differing modules are profile-specific. Each profile is shared by both backbones within its reported scope. Source hashes identify the exact code.

These are fixed-partition diagnostic and course full-suite comparisons, not an independently unseen blind-test study. The matched settings are thinking off, temperature 1.0, top-p 0.95, top-k 20, seed 20261124, a **32,768 generated-token ceiling shared across all calls per item**, and a 131,072-token context window.

[Partition counts](results/split_counts.csv) · [Item/group assignments](benchmarks/partitions.csv) · [Evaluation protocol](results/evaluation_protocol.json) · [Source manifest](results/source_manifest.json) · [FinanceBench review counts](results/financebench_review.json)

## Repository map

```text
finer/                 Portable runner and frozen execution code
  engine/common/       Shared financial tools, parsers, and protocols
  engine/profiles/     Public/course scope-specific modules
benchmarks/course/     Three final course datasets, evidence, and author scorers
scripts/               Prepare inputs, evaluate, score, and run tests
tests/                 Source-preserved regression tests and runtime checks
results/               Final scores, partitions, protocol, and source hashes
assets/                Fudan emblem and final architecture diagrams
artifacts/             Final English presentation (PDF and editable PPTX)
```

The portable runner executes trusted frozen code. The historical candidate-isolation infrastructure, model weights, private endpoints, full third-party datasets, intermediate experiments, and superseded decks are not included.

## Benchmarks and presentation

The course package contains the final FinChartRead Real, FinTableReason, and FinAnswerability datasets. Questions, source assets, and answer keys are separate; input preparation never reads answer keys. Financial source links are retained in the chart provenance and evidence files. The plotted charts are authored from published financial figures.

Public datasets remain with their original maintainers: [FinQA](https://github.com/czyssrs/FinQA), [ConvFinQA](https://github.com/czyssrs/ConvFinQA), [TAT-QA](https://github.com/NExTplusplus/TAT-QA), [TAT-DQA](https://github.com/NExTplusplus/TAT-DQA), [BizFinBench](https://github.com/HiThink-Research/BizFinBench.v2), and [FinanceBench](https://github.com/patronus-ai/financebench).

**Final presentation:** [PDF](artifacts/FinER_slides.pdf) · [Editable PowerPoint](artifacts/FinER_slides.pptx). The final appendix lists benchmark partitions and evaluation scopes.

## Team

| Member | Contribution |
|---|---|
| 莫桃 · Hayam Moutaoukil | FinChartRead: chart benchmark construction, answer verification, scoring, and pilot evaluation |
| 白文雅 · Victoria Barbieri | FinTableReason: report-table benchmark construction and answer verification |
| 李星煜 | FinAnswerability: contrastive question design and answerability/numerical scoring |
| 田康辉 | Financial harness design, structured refinement, and matched evaluation |
| 刘宇轩 · Yuxuan Liu | Team coordination and optimization/ablation experiments |

Source financial reports and the Fudan University emblem retain their respective owners' rights. Upstream benchmark terms apply to their datasets and metrics.
