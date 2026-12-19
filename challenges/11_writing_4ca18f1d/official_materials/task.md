# 科研写作｜专业领域中英术语库建设

本题属于产品周赛科研写作系列。运行环境资源以 environment/resources.yaml 为准；
各固定案例输入见 environment/cases/C0X/input.json（含案例材料与逐案说明），
公共任务说明与输出要求见 environment/common/。

## 一、固定题面

### 1. 题目介绍

**积累可靠的中英专业术语，也保留核验依据。** 科研写作需要准确、符合领域习惯的表达。本题希望积累不同专业领域、不同子方向的可靠中英术语表，并获得能够持续搜集、核验、补充和维护术语库的 Skill，减少人工逐条查找和整理文献的工作。

请提交一个可被 Agent 调用的术语库建设 Skill，以及使用它实际积累的中英术语表。作品可以聚焦一个领域或细分方向，也可以支持多个领域。请明确适用范围；通用型作品不因覆盖领域更多而自动得分更高。

Skill 应根据输入搜集候选术语，检查原文用法和中英概念对应，归并重复表达，给出简要含义、使用边界、来源位置及收录状态。无法确认的条目应进入待补证表，并说明原因。

### 2. 评分维度概要

共 100 分，依据实际术语表、公开任务运行及可核查记录评审。

| 维度 | 对应项目 | 分值 |
|---|---|---:|
| 任务与结果 | R01 任务完成度 15；R02 结果正确性 15；R03 结果完整性 5；R04 结果可核验性 5 | 40 |
| 质量与效率增益 | R05 质量增益 15；R06 效率增益 5；R07 增益可验证性 5 | 25 |
| 能力与方法 | R08 新增能力 5；R09 方法改进 5；R10 创新证据 5 | 15 |
| 使用与运行 | R11 调用与易用性 3；R12 运行稳定性 4；R13 异常处理 3 | 10 |
| 交付与复用 | R14 文档完整性 3；R15 资源可复用性 4；R16 分享推广价值 3 | 10 |

评分不以条目数量、文字篇幅或方法描述复杂程度单独判断。主张增益时须提供相同输入、模型、工具和预算下的基础 Agent 对照；没有对照，仍可评价成果和能力，不据此声称增益。

### 3. 交付要求

同时提交 Skill 本体、已积累术语表、待补证表（可为空）、逐条文献证据、公开建表任务及 input.json、运行记录和使用说明。建议使用本包 JSON 结构；CSV 也可（不接收 XLSX 等二进制格式），须保留同等字段和关联关系。

允许人工修订，但须保留原始输出和修订记录。既有词库可以作为资源，须注明版本、来源和使用方式，区分已有、补证及新增内容。

本题没有隐藏题。C01、C02、C03 是成果评审、公开建表复跑、来源与维护验证三个公开环节。平台提供白板时可展示进度与待办；未提供白板不影响结果，最终依据落盘成果评审。

### 4. SUBMISSION.md 提交说明

每份提交的 Skill 包，必须在包的根目录放置一份名为 `SUBMISSION.md` 的说明文件。文件名固定，不得改名，不得放入子目录。SUBMISSION.md 属于 Skill 文件包的一部分。该文件用于向评审说明你的任务选择、Skill 设计和实际效果，分三块撰写，每块用一个标题标明：

好任务：说明你的 Skill 面向“专业领域中英术语库建设”中的哪类任务：适用对象与场景、典型输入和期望产出，以及明确不处理的情况；并说明为什么这个任务值得做。

好作品：说明 Skill 本身怎么设计：入口 SKILL.md 与各脚本、配置、资源的分工，主要步骤和判断规则，以及如何调用并复用到新的案例。

好效果：说明实际效果：你用公开材料或自备样例验证过什么、结果如何，哪些情况仍会失败或有限制。只写实际做过的验证，不编造基准分数或未做过的检查。

评分：SUBMISSION.md 没有单独的分数项，缺失不会因此扣分，但仍须按本节要求提交。

文件类型：提交包只收文本类文件，常见类型如 .md、.txt、.json、.yaml/.yml、.toml、.csv、.tex、.py、.sh、.js、.html、.css、.svg，以及无扩展名的 LICENSE。pdf、docx、pptx、png 等二进制或图片文件不属于可接收的提交内容，请不要放入提交包，也不要用它们代替 SUBMISSION.md。

凭证：SUBMISSION.md 和包内其他任何文件，都不得写入账号、密码、令牌或 API Key。

与既有约定的关系：GITHUB_URL.txt 的要求不变，它与 SUBMISSION.md 同放在提交目录根路径。题面中已规定的运行输出契约（包括 `/app/output/result.json` 等机器可读结果）保持不变；SUBMISSION.md 不替代这些结果，选手也不需要另行提交它们。

## 二、输入、输出与执行

### 1. 输入

输入包括目标领域或子方向、概念范围、数量目标、可使用的来源及网络条件；维护任务另提供旧表和变更请求。本包给出“多孔材料的气体吸附与孔结构表征”参考任务，建表目标 6 条，维护案例可增加到 7 条，用于小规模流程验证。不得为了达到数量目标编造术语。

正式比赛中，选手按申报领域提交并提前冻结自己的公开建表任务。领域型 Skill 不需要回答本领域外的问题；通用型按已验证领域分别提供公开任务。本材料领域套件是可直接运行的参考材料，不把所有作品强制改为材料领域。其他领域的替换必须在运行前公开并冻结，保留 C01–C03 的业务结构。

本地路径相对于相应 input.json。来源卡与 sources.json 是同一份材料的阅读版与结构化版，不能重复计数。未提供的内容记为 missing；已有但未读取记为 unread；访问失败记为 access_failed；概念确实不对应才记为 concept_mismatch。

### 2. 输出

| 产物 | 最低内容 |
|---|---|
| Skill 文件包 | SKILL.md、必要脚本与资源、依赖和调用说明 |
| 术语表 | 稳定 ID、中英文、子方向、简要定义、使用边界、别名、证据 ID、收录状态 |
| 证据与来源 | 文献标识、真实原文短引文、具体位置、实际阅读范围、条目关联 |
| 运行与维护记录 | 公开输入、原始输出、修改记录、执行条件、实际工具及未完成部分 |

示范结构为 terms.json、pending.json、sources.json、evidence.json、changes.json、run-log.json、summary.md。`collected` 表示整理者收录，评审状态单独记录。结构检查通过不能等同于学术核验通过。

### 3. 执行与白板

读取任务 → 整理候选 → 读取证据 → 核对概念 → 输出正式表和待补证表 → 检查关联 → 保存运行与版本变化。

参考套件离线运行，每案例最多 40 个 Agent 步骤、20 分钟，超出时交付当前结果和未完成说明。这是本版新增的样例运行配置，不是 V0.2 已规定的平台预算。正式参赛的模型、工具、预算由主办方在开赛前统一公告并冻结；对照组与 Skill 组一致。

主办方复跑采用已公开输入，不临时增加未申报领域。验证流程、证据和产物结构，不要求随机生成的文字逐字相同。平台故障记录为本次无有效运行，修复后同条件重跑，不直接算作品错误。

## 三、公开任务与验证

### 1. C01｜基础案例：术语积累成果｜提交表评审

**目的：** 判断已有术语资源是否可回查、概念是否需要修订。输入为 7 行主办方自编旧表、对应证据及来源卡，含重复表达、待核对的中英对应和缺少学术来源的旧笔记。

**动作与产物：** 按申报范围核对，输出整理后的术语表、待补证表、逐项问题和修订依据。不得将模拟旧表当成真实选手成果。正式比赛此环节评审选手实际积累的表；本样例用于统一核验流程。

入口：`cases/C01/input.json`。材料：`existing-library.json`、`existing-evidence.json`、`sources.json`、`provenance.json`、`source-cards/`。

### 2. C02｜进阶案例：Skill 建表能力｜公开任务复跑

**目的：** 从原始文献语境产生可维护的新表。输入为领域范围、6 个概念主题与文献材料，不提供现成中英答案表。

**动作与产物：** Skill 自行确定规范表达、概念边界及证据关联，输出建表结果和待补证项，标明实际完成的搜集范围。本地材料来自真实文献，但离线建表不能声称已完成联网检索。此案例验证材料利用、整理和核验；外部搜集能力须用提前公开的联网任务另行验证。

入口：`cases/C02/input.json`。材料：`brief.json`、`sources.json`、`source-cards/`。如做增益对照，基础 Agent 和 Skill 组读取同样的公开题面与材料；唯一实验变量是 Skill 及其资源，不向任一组提供内部参考输出。

### 3. C03｜挑战案例：证据与维护能力｜来源核查与更新验证

**目的：** 在旧表上完成有记录的补证、修订和扩充。输入沿用旧表，附 6 项公开请求：核对孔容对应、合并重复词形、处理同一论文的不同入口、核对孔宽边界、尝试新增回滞环、说明未取得全文的影响。

**动作与产物：** 保留原始版本和稳定 ID，输出新版本、待补证项及 changes.json；记录合并去向和修改前后值。不能因访问受限而编造引文或静默删除条目。

入口：`cases/C03/input.json`。材料：旧表、原证据、`change-requests.json`、来源索引及来源卡。

三个案例均在 2026-12-01 整理，来源为 5 篇中文文献、3 篇英文文献和 1 个同论文入口。必要的短摘录、位置和情境摘要已落盘；外部链接用于回查，不是执行唯一依赖。原论文版权归权利人，全文未随包分发；材料性质、阅读范围、版本和 SHA-256 见来源清单、LICENSES.md 与 manifest.sha256。案例表和任务为主办方情景模拟，文献为真实资料。

## GitHub 公开作品链接（5 分）

提交本题作品的 GitHub 公开链接。评审无需登录即可打开链接并找到本次提交的作品，得 5 分。缺交或经核实链接无效，本项得 0 分，其他评分项按原规则计分。

请在提交材料中填写作品所在的 GitHub 仓库、目录或文件链接。如一个仓库包含多个作品，请直接链接到本题作品所在位置，或在链接旁注明目录或文件名。提交前请用未登录 GitHub 的浏览器窗口打开一次，确认能看到作品。

请在提交目录根路径放置 `GITHUB_URL.txt`，第一行写 GitHub 链接。如需指定作品文件，可在第二行写本次提交目录中的相对文件路径。


## Task goals, constraints and completion criteria (English summary)

### Goal
Build and submit a reusable Skill that lets an AI agent accumulate, verify and maintain a bilingual (Chinese-English) terminology library for a declared scientific domain or sub-field, together with a terminology table actually produced by running that Skill.

### Constraint
Every term must carry its Chinese and English expressions, meaning, usage boundary and traceable evidence (literature identifier, short original quote and a specific locator). Terms whose evidence is insufficient or disputed go into a pending table with a stated reason, never guessed or padded to reach the quantity target. Duplicate word forms are merged only with justification; keyword occurrence alone does not establish a definition. Only the provided offline materials may be used; no network access.

### Completion
For each fixed case (C01 audit of an existing table, C02 build a new table from source materials, C03 maintain an existing table from change requests) the agent produces the full output contract under the case's output directory - terms.json, pending.json, sources.json, evidence.json, changes.json, run-log.json and summary.md - so a reviewer can retrace every entry back to its source and compare the before and after states.

