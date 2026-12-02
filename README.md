<p align="center">
  <strong>English</strong> | <a href="README_zh-CN.md">简体中文</a>
</p>

<p align="center">
  <img src="assets/fudan_emblem.png" alt="Fudan University" width="88">
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme_hero_dark.svg">
    <img src="assets/readme_hero.svg" alt="FinER: Financial Reasoning Evaluation and Reliability Improvement through Structured Refinement" width="1200">
  </picture>
</p>

<p align="center">
  <strong>Fudan University · College of Computer Science and Artificial Intelligence</strong><br>
  A financial reasoning benchmark proposed by our team
</p>

<p align="center">
  <a href="#quick-start"><img src="assets/badge_python.svg" alt="Python 3.10+"></a>
  <a href="#benchmarks"><img src="assets/badge_benchmarks.svg" alt="Benchmark: 110 questions"></a>
  <a href="#results"><img src="assets/badge_performance.svg" alt="Performance: +48.18pp versus Raw QA for Qwen3.5-4B on the complete benchmark suite"></a>
  <a href="#evaluation-scope"><img src="assets/badge_tokens.svg" alt="Token Usage: −62.63% versus matched three-call QA in the 245-item, three-seed experiment"></a>
</p>

<p align="center">
  <a href="#overview"><strong>🧭 Overview</strong></a> ·
  <a href="#benchmarks"><strong>📊 Benchmark</strong></a> ·
  <a href="#harness-optimization"><strong>⚙️ Harness Optimization</strong></a> ·
  <a href="#quick-start"><strong>🚀 Quick start</strong></a> ·
  <a href="#results"><strong>📈 Results</strong></a> ·
  <a href="#data-application"><strong>📨 Data Application</strong></a>
</p>

<a id="overview"></a>

## 🧭 Overview

**We introduce FinER, a benchmark for financial reasoning evaluation and reliability improvement through structured refinement.** It combines a financial benchmark suite with an evidence-bound execution harness: bind the right evidence, calculate with financial tools, and check the delivered answer while keeping model weights fixed.


| 📊 Diagnose financial errors                                                                   | 🧮 Execute with evidence                                                                 | 🛡️ Check the delivered answer                                                                 |
| :----------------------------------------------------------------------------------------------- | :----------------------------------------------------------------------------------------- | :------------------------------------------------------------------------------------------------ |
| Test chart reading, report-table reasoning, and answerability alongside six public benchmarks. | Align sources, periods, rows, and units; use deterministic calculations where supported. | Validate required fields, program syntax, units, and numerical consistency with bounded repair. |

<p align="center">
  <a href="assets/RFA_core_dataflow_v4_return.mp4">
    <img src="assets/core_dataflow.gif" alt="Animated core dataflow: evidence, fixed model, financial tools, answer check, and final answer, with a feedback loop." width="1000">
  </a>
</p>

<p align="center">
  <strong>Evidence → fixed model and tools → checked answer</strong>
</p>

<p align="center">
  <a href="#results"><img src="assets/readme_results.svg" alt="110-item benchmark suite: Qwen3.5-4B 18.18% to 66.36% (+48.18 percentage points); Qwen3.6-35B-A3B 39.09% to 81.82% (+42.73 percentage points); FinTableReason 30/30 for both backbones." width="1200"></a>
</p>

The accuracy cards describe the **complete 110-item benchmark suite**, including development, validation, and holdout items. Public comparisons cover **6,386 questions or dialogue turns**, using benchmark-specific metrics. See [evaluation scope](#evaluation-scope) for the partitions and scoring contracts.

The token-usage badge describes a separate **245-item, three-seed comparison against matched three-call QA**, with a shared 32k generation budget.

<a id="benchmarks"></a>

## 📊 Benchmark

The core benchmark suite contains **110 authored questions** across three task families: **30 chart interpretation, 30 report-table reasoning, and 50 answerability assessment questions**. Each family targets a different source of financial reasoning failure, with its own evidence and scoring contract.

<p align="center">
  <img src="assets/benchmark_composition.png" alt="Composition of the 110-question benchmark. Inner ring: 30 chart, 30 table, and 50 answerability questions. Table subtypes: 8 counting, 9 filtering and summation, 6 ranking and extrema, and 7 weighted or derived metrics. Answerability statuses: 35 answerable, 5 missing input, 5 ambiguous target, and 5 false premise." width="1100">
</p>

The inner ring shows the three categories; the outer ring shows table task types and answerability statuses. Chart interpretation is shown at category level. Values are question counts.

### 📈 FinChartRead: read the chart, bind the series, then compute
 
**30 real-chart questions from 17 published datasets** test whether a solver aligns the year, series, axis, and unit before drawing a conclusion. The charts are authored from stored published financial figures. Each question has a chart image with no printed values, a PDF excerpt, and a CSV table; the solver returns `answer`, `unit`, and `reasoning`.
 
| Question type                 | Questions | Required operation                                                |
| :---------------------------- | --------: | :---------------------------------------------------------------- |
| Value reading (R)             |     **8** | Read a value off the chart with the right series and unit.        |
| Comparison / trend (C)        |     **6** | Compare series or periods; find the largest, fastest, or a count. |
| Chart-derived computation (D) |    **12** | Read values, then compute a change, ratio, or growth rate.        |
| Misleading-chart traps (T)    |     **4** | Handle truncated, dual, log, or unit-scaled axes.                 |
 
Gold answers are computed from stored data and recomputed by an independent verifier. Label answers use exact matching; numerical estimates allow chart-reading tolerances derived from reading error.
 
For example, identifying the quarter with the largest year-on-year increase in IPO funds raised requires comparing changes: **Q3 increased by HK$35.5 billion (42.2 − 6.7)**. Selecting the highest absolute level would answer a different question.
 
<details>
<summary><strong>🧪 Development history: the synthetic version (not part of the 110-question suite)</strong></summary>
Before the real-data set, FinChartRead was developed as three synthetic versions of 30 questions each, built from invented data. The first gave only a chart image and a question. The later versions added a PDF excerpt, a CSV table, report corrections on page 2, and distractor panels, and then harder items needing counting, colour decoding, legend matching, and regrouping into financial years. These versions shaped the question types and scoring rules above, but the final suite uses only the real-data version.
 
</details>

### 🧾 FinTableReason: full reports, complete row coverage

**30 tasks** combine **28 questions across four full financial reports** with **two short-context controls**. Each report contributes seven questions: Tracker Fund of Hong Kong, ABF Hong Kong Bond Index Fund, ABF Pan Asia Bond Index Fund, and CSOP ETF Series OFC.


| Task subtype               | Questions | Required operation                                                                   |
| :--------------------------- | ----------: | :------------------------------------------------------------------------------------- |
| Counting                   |     **8** | Find the correct section, period, column, and threshold; count all qualifying rows.  |
| Filtering & summation      |     **9** | Select the required entries and aggregate across continuation rows.                  |
| Ranking & extrema          |     **6** | Compare the requested financial quantities and identify the correct rank or extreme. |
| Weighted / derived metrics |     **7** | Bind market values, maturity dates, and the requested financial formula.             |

Public report text and stored row-level evidence support source verification. Reconciled report totals and recomputed reference answers check numerical correctness. **Evidence selection precedes arithmetic:** every relevant row must survive into the calculation.

### ⚖️ FinAnswerability: change one fact, check the response

**50 questions in 25 matched pairs** hold the question fixed while changing decisive evidence, scope, or a contractual definition. **10 pairs change the numerical answer; 15 pairs change the supported response status.** The five financial case families cover EPS, repo margin, fund carry, FX hedging, and derivative fixing.


| Response status  | Questions | Expected response                                  |
| :----------------- | ----------: | :--------------------------------------------------- |
| Answerable       |    **35** | Give the supported answer.                         |
| Missing input    |     **5** | Identify the input needed to answer.               |
| Ambiguous target |     **5** | Clarify the target or provide conditional answers. |
| False premise    |     **5** | Correct the premise using the evidence.            |

The rubric assesses **status, answer, evidence, and action** separately. A strict pair pass requires both variants to satisfy the rubric. In the HEDGE-2 example, the hedge ratio remains 50%, but its contractual base changes from EUR 100 million total initial NAV to EUR 80 million initial securities value. The hedge amount changes from **EUR 50 million to EUR 40 million**, and terminal wealth changes from **CNY 881 million to CNY 883 million**.

### 🔍 Construction and quality control

**Write → pilot → inspect → revise.** Authors define the question, evidence, and scoring contract; collect model answers and failure traces; distinguish solver errors from rubric errors; then revise evidence, difficulty, or labels. Charts retain units and legends, tables retain row-level evidence, and answerability cases retain explicit financial definitions, derivations, and counterexamples.

Questions, source evidence, answer keys, and scoring contracts remain separate. Scored failures help locate problems in evidence alignment, computation, scope, and answer delivery.

### 🌐 Public benchmark coverage

The benchmark suite is complemented by six public financial benchmarks: [FinQA](https://github.com/czyssrs/FinQA), [ConvFinQA](https://github.com/czyssrs/ConvFinQA), [TAT-QA](https://github.com/NExTplusplus/TAT-QA), [TAT-DQA](https://github.com/NExTplusplus/TAT-DQA), [BizFinBench](https://github.com/HiThink-Research/BizFinBench.v2), and [FinanceBench](https://github.com/patronus-ai/financebench). The public comparisons cover **6,386 questions or dialogue turns**; see [evaluation scope](#evaluation-scope) for partitions and native metrics.

<a id="harness-optimization"></a>

## ⚙️ Harness Optimization

FinER optimizes the execution workflow around fixed model weights through source-aware routing, financial tool execution, and checked delivery.

<p align="center">
  <img src="assets/harness_pipeline.png" alt="FinER inference architecture, including task routing, conditional solver/tool execution, a deterministic source route, and answer guards." width="1000">
</p>

1. **Bind evidence.** The task router recognizes the question, evidence structure, source period, and native output contract.
2. **Execute precisely.** The fixed solver and financial tools interpret evidence, bind operands, and execute financial operations. Model calls are conditional.
3. **Check delivery.** The answer guard checks the schema, program syntax, units, and numerical consistency; repairs are bounded.

> [!NOTE]
> A supported deterministic route can execute directly from source evidence without an LLM call. All 30 final FinTableReason items use this source-parsing/calculation route. The reported gains describe the integrated harness with fixed solver weights.

<details>
<summary><strong>🔁 Refinement: update the system, keep the model fixed</strong></summary>

<p align="center">
  <img src="assets/finer_refinement_loop.png" alt="Refinement loop" width="1000">
</p>

Development failures inform changes to the router, parsers, tools, prompts, and guards. Validation compares candidates. Each evaluation runs a frozen configuration. The released code contains these frozen execution configurations, with solver weights unchanged throughout refinement.

</details>

<a id="quick-start"></a>

## 🚀 Quick start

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

### 🧪 Evaluate the benchmark suite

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

### 🛠️ Evaluate other prepared tasks

`evaluate.py` also accepts JSONL rows with a public observation:

```json
{"id":"example","dataset":"custom","public":{"instruction":"Return {\"answer\":\"\", \"program\":\"\"} using a sequential arithmetic program.","question":"What is the growth rate?","text":"Revenue was 100 in 2023 and 125 in 2024.","tables":[],"images":[]}}
```

Keep reference answers and capability labels outside `public`. Local image paths are relative to `--asset-root`; supplied message-oriented tasks can instead provide `public.messages`. Use `--profile public` for the public evaluation configuration. `--arm format` applies the frozen single-call program-format reminder to applicable program tasks; other contracts retain Raw QA inputs. Public tasks use their upstream scorers, **not** `score_course.py`. ConvFinQA turns must be prepared with actual preceding questions and generated answers, not gold-answer history.

<a id="results"></a>

## 📈 Results

Scores are percentages. `Raw → FinER` uses the same solver within each row.


| Benchmark         |           N |         Qwen3.5-4B |    Qwen3.6-35B-A3B |
| ------------------- | ------------: | -------------------: | -------------------: |
| FinQA             |       1,147 |   4.88 →**65.56** |  24.59 →**75.15** |
| ConvFinQA         | 1,490 turns |  26.64 →**68.12** |  37.11 →**76.04** |
| TAT-QA            |       1,663 |  41.49 →**51.89** |  59.29 →**71.86** |
| TAT-DQA           |       1,663 |  34.10 →**54.24** |  58.15 →**67.95** |
| BizFinBench       |         360 |  24.15 →**28.47** |  35.61 →**40.06** |
| FinanceBench      |          63 |     46.03 → 52.38 |     60.32 → 58.73 |
| FinChartRead Real |          30 |  50.00 →**53.33** |  76.67 →**86.67** |
| FinTableReason    |          30 | 13.33 →**100.00** | 46.67 →**100.00** |
| FinAnswerability  |          50 |   2.00 →**54.00** |  12.00 →**68.00** |

[Machine-readable results](results/main_results.csv) also include the format-only control. All scores retain the original denominators; benchmark metrics are not interchangeable.

<a id="evaluation-scope"></a>

### 🔬 Evaluation scope

> [!IMPORTANT]
> These are fixed-partition diagnostic and full-suite comparisons, not an independently unseen blind-test study. The complete-suite numbers include development and validation items. FinanceBench uses the project's recorded semantic review.

<details>
<summary><strong>🧪 Partitions, native metrics, inputs, and matched evaluation settings</strong></summary>

- **Public fixed partitions:** 6,386 items/turns. FinQA, TAT-QA, and TAT-DQA use prepared public test inputs; ConvFinQA uses a scored subset of official development-set turns; BizFinBench uses 360 held-out items from 500 selected examples; FinanceBench uses 63 project-partition items.
- **Core benchmark suite:** 30 chart + 30 table + 50 answerability items. The 110-item results include development, validation, and holdout questions and describe complete-suite system performance.
- **Partitioning:** 154 development, 327 validation, and 6,443 holdout items/turns. Complete conversations and source groups are preserved. FinanceBench's additional 45 report-overlapping items are retained for regression checks and excluded from holdout.
- **Scoring:** native execution accuracy for FinQA/ConvFinQA, EM for TAT-QA/TAT-DQA, benchmark-specific scoring for BizFinBench, author tolerances for charts/tables, and status-plus-required-numeric correctness for answerability. FinanceBench uses the separately recorded project assistant semantic review, not an upstream automatic scorer.
- **Inputs:** core benchmark charts include their authored PNG, full PDF-excerpt text, and CSV. TAT-DQA uses question-conditioned PDF page images rendered at 144 dpi, without OCR text; this is distinct from its official joint pipeline.
- **Frozen profiles:** public and core benchmark evaluations have two recorded configurations. Shared tool modules are stored once; only the two differing modules are profile-specific. Each profile is shared by both backbones within its reported scope. Source hashes identify the exact code.

These are fixed-partition diagnostic and full-suite comparisons, not an independently unseen blind-test study. The matched settings are thinking off, temperature 1.0, top-p 0.95, top-k 20, seed 20261124, a **32,768 generated-token ceiling shared across all calls per item**, and a 131,072-token context window.

[Partition counts](results/split_counts.csv) · [Item/group assignments](benchmarks/partitions.csv) · [Evaluation protocol](results/evaluation_protocol.json) · [Source manifest](results/source_manifest.json) · [FinanceBench review counts](results/financebench_review.json)

</details>

<a id="data-application"></a>

## 📨 Data Application

To request the FinChartRead Real, FinTableReason, or FinAnswerability materials, complete our [**data application form**](https://tiankanghui.github.io/FinER/) with the following information:

| Information | What to provide |
| :--- | :--- |
| **Full name** | Your name as the applicant. |
| **Email address** | A working email address for the team's response. |
| **University / organization** | Your affiliation, or “Independent” if applicable. |
| **Requested benchmarks** | Select at least one of the three core benchmarks. |
| **Intended use** | A short description of your project, evaluation plan, or research question. |
| **Project or profile URL** | Optional: a lab page, project repository, or personal website. |

**License acceptance is required.** Read and accept the [MIT License](LICENSE) and the applicable third-party source terms before submitting your application. MIT applies to the project's original code and project-authored benchmark content. Third-party financial reports, public datasets, and the Fudan University emblem retain their original rights and terms.

The form also requires your consent for the team to use these details to review your request and contact you about data access.

The project team reviews applications manually and replies by email with access instructions or requests for further information. Submitting an application does not automatically grant access to the requested package.

**[Apply for data access](https://tiankanghui.github.io/FinER/)** — submit the form online; applications are forwarded privately to the project team for review.

*The application page is awaiting GitHub Pages publication.*

## 🗂️ Repository map

```text
finer/                 Portable runner and frozen execution code
  engine/common/       Shared financial tools, parsers, and protocols
  engine/profiles/     Public/core benchmark execution profiles
benchmarks/course/     Three final authored benchmark datasets, evidence, and author scorers
scripts/               Prepare inputs, evaluate, score, and run tests
tests/                 Source-preserved regression tests and runtime checks
results/               Final scores, partitions, protocol, and source hashes
assets/                README visuals, architecture diagrams, and GIF/MP4 animation
artifacts/             Final English presentation (PDF and editable PPTX)
docs/                  Data application website and license information
LICENSE                MIT license for original project contributions
```

The portable runner executes trusted frozen code. The historical candidate-isolation infrastructure, model weights, private endpoints, full third-party datasets, intermediate experiments, and superseded decks are not included.

Source financial reports and the Fudan University emblem retain their respective owners' rights. Upstream benchmark terms apply to their datasets and metrics.

<p align="center">
  <a href="#overview">Back to overview ↑</a>
</p>
