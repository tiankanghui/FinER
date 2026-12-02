<p align="center">
  <a href="README.md">English</a> | <strong>简体中文</strong>
</p>

<p align="center">
  <img src="assets/fudan_emblem.png" alt="复旦大学" width="88">
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme_hero_dark.svg">
    <img src="assets/readme_hero.svg" alt="FinER：通过结构化改进实现的金融推理评测与可靠性提升。Fin 对应 Financial，E 对应 Evaluation，R 对应 Refinement。" width="1200">
  </picture>
</p>

<p align="center">
  <strong>复旦大学 · 计算机科学与人工智能学院</strong><br>
  我们提出的金融推理评测基准
</p>

<p align="center">
  <a href="#quick-start"><img src="assets/badge_python.svg" alt="Python 3.10 及以上版本"></a>
  <a href="#benchmarks"><img src="assets/badge_benchmarks.svg" alt="评测基准：110 道题目"></a>
  <a href="#results"><img src="assets/badge_performance.svg" alt="性能：Qwen3.5-4B 在完整评测集上相对 Raw QA 提升 48.18 个百分点"></a>
  <a href="#evaluation-scope"><img src="assets/badge_tokens.svg" alt="Token 用量：在 245 个样本、3 个随机种子的独立实验中，相比同等设置的三次调用 QA 减少 62.63%"></a>
</p>

<p align="center">
  <a href="#overview"><strong>🧭 项目概览</strong></a> ·
  <a href="#benchmarks"><strong>📊 评测基准</strong></a> ·
  <a href="#harness-optimization"><strong>⚙️ 执行框架优化</strong></a> ·
  <a href="#quick-start"><strong>🚀 快速开始</strong></a> ·
  <a href="#results"><strong>📈 实验结果</strong></a> ·
  <a href="#data-application"><strong>📨 数据申请</strong></a>
</p>

<a id="overview"></a>

## 🧭 项目概览

**我们提出 FinER，一套通过结构化改进进行金融推理评测与可靠性提升的 benchmark。** FinER 将金融评测集与基于证据的执行框架结合：绑定正确的证据，使用金融工具进行计算，并检查最终交付的答案，全程保持模型权重不变。

| 📊 诊断金融推理错误 | 🧮 基于证据执行 | 🛡️ 检查最终答案 |
| :--- | :--- | :--- |
| 围绕图表理解、财报表格推理和可回答性判断构建任务，并结合六个公开金融评测集进行评估。 | 对齐来源、时期、行和单位；对支持的任务执行确定性计算。 | 检查必需字段、程序语法、单位和数值一致性，并进行有界修复。 |

<p align="center">
  <a href="assets/RFA_core_dataflow_v4_return.mp4">
    <img src="assets/core_dataflow.gif" alt="核心数据流动图：证据、固定模型、金融工具、答案检查与最终答案，以及反馈循环。" width="1000">
  </a>
</p>

<p align="center">
  <strong>证据 → 固定模型与工具 → 经过检查的答案</strong>
</p>

<p align="center">
  <a href="#results"><img src="assets/readme_results.svg" alt="110 题完整评测集：Qwen3.5-4B 从 18.18% 提升至 66.36%（增加 48.18 个百分点）；Qwen3.6-35B-A3B 从 39.09% 提升至 81.82%（增加 42.73 个百分点）；两个模型在 FinTableReason 均答对 30/30 题。" width="1200"></a>
</p>

以上准确率来自**完整的 110 题评测集**，包含开发、验证和留出题目。公开评测覆盖 **6,386 道问题或对话轮次**，分别使用各自的评测指标。数据划分与评分规则见[评测范围](#evaluation-scope)。

Token 用量徽章对应另一项独立实验：**245 个样本、3 个随机种子，与同等设置的三次调用 QA 比较**，每个样本共享 32k 生成预算。

<a id="benchmarks"></a>

## 📊 评测基准

核心评测集包含 **110 道人工编写的题目**，覆盖三类任务：**30 道图表理解、30 道财报表格推理、50 道可回答性判断**。各类任务分别针对不同的金融推理错误，使用对应的证据和评分规则。

<p align="center">
  <img src="assets/benchmark_composition.png" alt="110 题评测集构成。内环：图表 30 题、表格 30 题、可回答性 50 题。表格子类型：计数 8 题、筛选求和 9 题、排序与极值 6 题、加权或衍生指标 7 题。可回答性状态：可回答 35 题、缺少输入 5 题、目标歧义 5 题、错误前提 5 题。" width="1100">
</p>

内环展示三类任务，外环展示表格任务的子类型与可回答性状态。图表理解仅展示类别总量。图中数值均为题目数量。

### 📈 FinChartRead:读懂图表,对齐序列,再进行计算

**30 道真实图表题,来自 17 个已公开发布的数据集**,用于测试求解模型能否在得出结论之前,先对齐年份、数据序列、坐标轴和单位。图表根据已存储的公开财务数据绘制。每道题包含一张未标注数值的图表图片、一份 PDF 摘录和一份 CSV 表格;求解模型需返回 `answer`、`unit` 和 `reasoning`。

| 题型                     | 题数      | 所需操作                                         |
| :----------------------- | --------: | :----------------------------------------------- |
| 数值读取(R)             |     **8** | 在正确的数据序列和单位下,从图表中读出数值。     |
| 比较 / 趋势(C)          |     **6** | 比较不同序列或时期,找出最大值、增长最快者或计数。 |
| 基于图表的计算(D)       |    **12** | 先读出数值,再计算变化量、比率或增长率。         |
| 误导性图表陷阱(T)       |     **4** | 处理截断轴、双轴、对数轴或单位换算的坐标轴。     |

标准答案由存储的数据计算得出,并由独立的验证程序重新计算。标签类答案采用精确匹配;数值估计允许根据图表读数误差推导出的容差。

例如,要找出募资额同比增幅最大的季度,需要比较各季度的变化量:**第三季度增加了 HK$35.5 billion(42.2 − 6.7)**。直接选取绝对水平最高的季度,回答的将是另一个问题。

<details>
<summary><strong>🧪 开发历程:合成数据版本(不属于 110 道题的最终题集)</strong></summary>

在真实数据版本之前,FinChartRead 曾以三个合成数据版本进行开发,每个版本 30 道题,数据均为虚构。第一版只提供一张图表图片和一个问题。后续版本加入了 PDF 摘录、CSV 表格、第二页的报告更正以及干扰图表,随后又加入了需要计数、颜色辨认、图例匹配以及按财政年度重新分组的更难题目。这些版本确定了上文的题型和评分规则,但最终题集只使用真实数据版本。

</details>

### 🧾 FinTableReason：完整报告与完整行覆盖

**30 道任务**由**四份完整财务报告中的 28 道问题**和**两道短上下文对照题**组成。每份报告贡献七道题，来源分别为 Tracker Fund of Hong Kong、ABF Hong Kong Bond Index Fund、ABF Pan Asia Bond Index Fund 和 CSOP ETF Series OFC。

| 任务子类型 | 题目数 | 所需操作 |
| :--- | ---: | :--- |
| 计数 | **8** | 定位正确章节、时期、列和阈值，统计全部符合条件的行。 |
| 筛选与求和 | **9** | 筛选所需条目，并跨续表进行完整汇总。 |
| 排序与极值 | **6** | 比较指定金融量，确定正确排序或极值。 |
| 加权与衍生指标 | **7** | 绑定市值、到期日及题目要求的金融公式。 |

公开报告文本与保存的逐行证据用于核验来源，核对后的报告总量与重新计算的参考答案用于检查数值正确性。**先选择完整证据，再执行算术运算：**所有相关行都必须进入计算。

### ⚖️ FinAnswerability：改变一个事实，检查回答是否随之变化

**50 道题组成 25 个匹配题对**，保持问题措辞不变，仅改变关键证据、适用范围或合同定义。**10 个题对改变数值答案，15 个题对改变证据所支持的回答状态。**五类金融案例涵盖每股收益（EPS）、回购保证金、基金业绩报酬、外汇对冲和衍生品定盘（fixing）。

| 回答状态 | 题目数 | 预期回答 |
| :--- | ---: | :--- |
| 可回答 | **35** | 给出证据支持的答案。 |
| 缺少输入 | **5** | 指出作答所需的缺失输入。 |
| 目标存在歧义 | **5** | 澄清目标或给出条件式答案。 |
| 前提错误 | **5** | 依据证据纠正问题前提。 |

评分分别考察**状态、答案、证据和行动**。严格题对通过要求两个变体均满足评分规则。在 HEDGE-2 案例中，对冲比例保持 50%，但合同规定的计算基数从 1 亿欧元初始总净资产变为 8,000 万欧元初始证券价值。对冲金额由 **5,000 万欧元变为 4,000 万欧元**，期末财富由 **8.81 亿元人民币变为 8.83 亿元人民币**。

### 🔍 构建流程与质量控制

**编写 → 试测 → 检查 → 修订。** 作者定义问题、证据和评分规则，收集模型答案与失败轨迹，区分模型能力错误和评分规则错误，再修订证据、难度或标签。图表保留单位与图例，表格保留逐行证据，可回答性案例保留明确的金融定义、推导和反例。

问题、来源证据、答案与评分规则相互分离。评分后的失败案例用于定位证据对齐、计算、范围界定和答案交付中的问题。

### 🌐 公开评测覆盖

除我们提出的评测集外，还评估了六个公开金融基准：[FinQA](https://github.com/czyssrs/FinQA)、[ConvFinQA](https://github.com/czyssrs/ConvFinQA)、[TAT-QA](https://github.com/NExTplusplus/TAT-QA)、[TAT-DQA](https://github.com/NExTplusplus/TAT-DQA)、[BizFinBench](https://github.com/HiThink-Research/BizFinBench.v2) 和 [FinanceBench](https://github.com/patronus-ai/financebench)。公开对比覆盖 **6,386 道问题或对话轮次**，具体划分与原生指标见[评测范围](#evaluation-scope)。

<a id="harness-optimization"></a>

## ⚙️ 执行框架优化

FinER 在模型权重固定的条件下，通过识别证据来源的路由、金融工具执行与答案交付检查，优化推理执行流程。

<p align="center">
  <img src="assets/harness_pipeline.png" alt="FinER 推理架构：任务路由、条件式模型与工具执行、确定性来源解析路径，以及答案检查。" width="1000">
</p>

1. **绑定证据。** 任务路由识别问题、证据结构、来源时期与原生输出格式要求。
2. **精确执行。** 固定模型与金融工具解释证据、绑定操作数并执行金融运算；模型调用按需发生。
3. **检查交付。** 答案检查器验证输出结构、程序语法、单位与数值一致性；修复次数有明确边界。

> [!NOTE]
> 对支持的确定性路径，系统可以直接从来源证据执行任务，无需调用大模型。最终版 FinTableReason 的全部 30 道题均使用来源解析与计算路径。报告的提升描述的是模型权重固定时，整个执行框架的系统表现。

<details>
<summary><strong>🔁 迭代改进：更新系统，保持模型不变</strong></summary>

<p align="center">
  <img src="assets/finer_refinement_loop.png" alt="基于错误反馈的迭代改进流程" width="1000">
</p>

开发集上的失败案例用于改进路由、解析器、工具、提示词和答案检查器，验证集用于比较候选方案。每次评测均运行冻结配置。发布的代码包含这些固定执行配置，整个改进过程中模型权重保持不变。

</details>

<a id="quick-start"></a>

## 🚀 快速开始

需要 Python 3.10 或更高版本。核心金融工具使用标准库；数据准备通过 PyMuPDF 读取 PDF 节选。

```bash
git clone https://github.com/tiankanghui/FinER.git
cd FinER
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

python scripts/run_tests.py --profile course
python scripts/run_tests.py --profile public
```

上述测试**无需模型服务器**即可运行，包含全部 30 道确定性财报表格任务。

### 🧪 评估完整基准

启动兼容 OpenAI 接口的模型服务，然后准备公开输入：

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

服务器容量充足时，可使用 `--concurrency 64` 或 `128`。如需认证，通过环境变量设置 `FINER_API_KEY`；凭据不会写入执行轨迹。添加 `--tokenizer /path/to/tokenizer.json` 可在上下文检查中使用模型原生分词器统计 token；未提供时，便携适配器使用保守的 UTF-8 字节估计。

### 🛠️ 评估其他已准备的任务

`evaluate.py` 也接受包含公开观测信息的 JSONL 行：

```json
{"id":"example","dataset":"custom","public":{"instruction":"Return {\"answer\":\"\", \"program\":\"\"} using a sequential arithmetic program.","question":"What is the growth rate?","text":"Revenue was 100 in 2023 and 125 in 2024.","tables":[],"images":[]}}
```

参考答案与能力标签应保存在 `public` 之外。本地图像路径相对于 `--asset-root`；消息形式的任务也可提供 `public.messages`。使用 `--profile public` 选择公开评测配置。`--arm format` 会为适用的程序生成任务添加冻结的单次调用格式提醒，其余输出要求沿用 Raw QA 输入。公开任务使用各自上游评分器，**不使用** `score_course.py`。准备 ConvFinQA 轮次时，必须使用实际的前序问题和模型已生成的回答，不能使用标准答案历史。

<a id="results"></a>

## 📈 实验结果

以下分数均为百分数，每一行的 `Raw → FinER` 使用同一模型。

| 评测集 | N | Qwen3.5-4B | Qwen3.6-35B-A3B |
| --- | ---: | ---: | ---: |
| FinQA | 1,147 | 4.88 → **65.56** | 24.59 → **75.15** |
| ConvFinQA | 1,490 轮 | 26.64 → **68.12** | 37.11 → **76.04** |
| TAT-QA | 1,663 | 41.49 → **51.89** | 59.29 → **71.86** |
| TAT-DQA | 1,663 | 34.10 → **54.24** | 58.15 → **67.95** |
| BizFinBench | 360 | 24.15 → **28.47** | 35.61 → **40.06** |
| FinanceBench | 63 | 46.03 → 52.38 | 60.32 → 58.73 |
| FinChartRead Real | 30 | 50.00 → **53.33** | 76.67 → **86.67** |
| FinTableReason | 30 | 13.33 → **100.00** | 46.67 → **100.00** |
| FinAnswerability | 50 | 2.00 → **54.00** | 12.00 → **68.00** |

[机器可读结果](results/main_results.csv)也包含仅格式提醒的对照组。所有分数保留原始分母，不同基准的指标不能直接互换。

<a id="evaluation-scope"></a>

### 🔬 评测范围

> [!IMPORTANT]
> 这些结果来自固定划分诊断与完整评测集对比，并非独立、未见数据的盲测。完整评测集的分数包含开发集与验证集题目。FinanceBench 使用本项目记录的语义审核。

<details>
<summary><strong>🧪 数据划分、原生指标、输入与配对评测设置</strong></summary>

- **公开基准固定划分：**共 6,386 道题或对话轮次。FinQA、TAT-QA 和 TAT-DQA 使用准备好的公开测试输入；ConvFinQA 使用官方开发集中的已评分轮次子集；BizFinBench 从选取的 500 个样本中留出 360 个；FinanceBench 使用本项目划分的 63 个样本。
- **核心评测集：**30 道图表题、30 道表格题和 50 道可回答性题。110 题的结果包含开发、验证和留出题目，描述整个评测集上的系统表现。
- **数据划分：**154 个开发样本、327 个验证样本、6,443 个留出样本或对话轮次。完整对话与来源分组保持不拆分。FinanceBench 另有 45 个报告来源重叠样本，仅用于回归检查，不纳入留出集。
- **评分：**FinQA / ConvFinQA 使用原生执行准确率；TAT-QA / TAT-DQA 使用精确匹配（EM）；BizFinBench 使用其专用评分；图表与表格使用作者定义的容差；可回答性使用状态与必需数值同时正确的评分。FinanceBench 使用单独记录的项目助手语义审核，并非上游自动评分器。
- **输入：**核心图表任务包含作者绘制的 PNG、完整 PDF 节选文本和 CSV。TAT-DQA 使用按问题选取、以 144 dpi 渲染的 PDF 页图像，不包含 OCR 文本；这与其官方联合处理流程不同。
- **冻结配置：**公开基准与核心基准分别使用两套已记录配置。共享工具模块仅保存一份，只有两个存在差异的模块按配置分别存放。在各自报告范围内，两个模型使用相同配置。源码哈希标识实际运行的代码版本。

这些结果来自固定划分诊断与完整评测集对比，并非独立、未见数据的盲测。配对设置为：关闭 thinking，temperature 1.0，top-p 0.95，top-k 20，seed 20261124，**每道题的全部调用共享 32,768 个生成 token 的上限**，上下文窗口为 131,072 token。

[划分数量](results/split_counts.csv) · [题目与分组分配](benchmarks/partitions.csv) · [评测协议](results/evaluation_protocol.json) · [源码清单](results/source_manifest.json) · [FinanceBench 审核统计](results/financebench_review.json)

</details>

<a id="data-application"></a>

## 📨 数据申请

如需申请 FinChartRead Real、FinTableReason 或 FinAnswerability 的数据材料，请打开我们的[**数据申请表**](https://tiankanghui.github.io/FinER/?lang=zh)，填写以下信息：

| 信息 | 填写要求 |
| :--- | :--- |
| **姓名** | 申请人的姓名。 |
| **电子邮箱** | 可正常接收团队回复的邮箱。 |
| **学校 / 机构** | 所属单位；无所属机构时可填写“独立研究者”。 |
| **申请的数据集** | 至少选择三个核心评测集中的一个。 |
| **使用目的** | 简要说明项目、评测计划或研究问题。 |
| **项目或个人主页** | 选填，可提供实验室主页、项目仓库或个人网站。 |

**必须同意许可条款。** 提交申请前，请阅读并接受 [MIT 开源协议](LICENSE)及适用的第三方来源条款。MIT 适用于项目原创代码和自行编写的评测内容。第三方财务报告、公开数据集及复旦大学校徽保留各自原有的权利与条款。

表单还要求你同意团队使用上述信息审核申请，并就数据访问事宜与你联系。

团队会人工审核申请，并通过邮件提供访问方式或请求补充信息。提交申请不代表自动获得所申请数据包的访问权限。

**[申请数据访问](https://tiankanghui.github.io/FinER/?lang=zh)**：在线填写表单，申请将私密转发至项目团队进行审核。

*申请页面尚待发布至 GitHub Pages。*

## 🗂️ 仓库结构

```text
finer/                 便携运行器与冻结执行代码
  engine/common/       共享金融工具、解析器与协议
  engine/profiles/     公开基准与核心基准的执行配置
benchmarks/course/     三个最终版自建评测集、证据与作者评分器
scripts/               准备输入、执行评测、评分与运行测试
tests/                 保留原始源码的回归测试与运行时检查
results/               最终分数、划分、协议与源码哈希
assets/                README 视觉素材、架构图与 GIF / MP4 动画
artifacts/             最终英文演示文稿（PDF 与可编辑 PPTX）
docs/                  数据申请网站与许可说明
LICENSE                原创项目贡献采用的 MIT 协议
```

便携运行器会执行可信的冻结代码。仓库不包含历史候选方案隔离基础设施、模型权重、私有服务端点、完整第三方数据集、中间实验和已被替代的演示文稿。

原始财务报告与复旦大学校徽的权利归各自所有者所有。上游基准的数据与指标适用其原有条款。

<p align="center">
  <a href="#overview">返回项目概览 ↑</a>
</p>
