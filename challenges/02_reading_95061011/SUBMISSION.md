# Submission: Evidence-Aligned Paper Comparison

## 好任务

多篇科研论文围绕同一主题展开，并不意味着它们的实验任务、材料体系、目标污染物/染料、样本划分、评价指标、物理单位或资源预算处于同一口径。基础 Agent 在直接阅读多篇长文并做跨论文综合时，常见四类高风险失误：（1）静默遗漏某篇论文、截断结果表格或误把同一研究的预印本与正式版重复计票；（2）未核验指标定义和物理量纲就把不可比数据直接相减或合并；（3）用空值或 `0` 掩盖 `not_reported` / `not_extractable`，或强行抹平论文间真实冲突；（4）单元格缺少精确的文档 ID 与段落/页码定位，且交付的 `result.json` 偏离 `output_contract` 或在解析失败时虚报 `completed`。

本作品聚焦“确定性语料清单化 + 条件对齐门控 + 冲突归因保留 + 严格合约自审”，确保多文档比较做到“对得齐、填得准、说得清、查得回”。

## 好作品

本 Skill 包采用结构化指令与零外部强依赖 Python 3 标准库脚本协同的架构，总入口为 `SKILL.md`：

1. **确定性语料接入脚本（`scripts/ingest_papers.py`）**：
   - 递归盘点 `/input` 下全部文件（SHA-256、字节大小、格式与可读性），解析 `case.json`（含 `case_id` 与 `output_contract`）、`task.md`、`comparison-workorder.json` 及 `environment/resources.yaml`。
   - 支持 Markdown、TXT、JSON（单文档与多文档打包 JSON）、XML、HTML、CSV/TSV 及 PDF（按 `pymupdf/fitz` -> `pypdf/PyPDF2` -> `pdftotext` 优雅降级；对损坏 PDF 或低文本扫描件标记 `parse_status="failed"` / `"partial"` 而不崩溃）。
   - 为每篇论文分配稳定编号 `P01..PNN`，保留原生 `source_document_id` 与 `paragraph_id`（无原生 ID 时生成带 `derived:` 前缀的确定性位置 ID），抽取章节标题、图表题注、数值/单位/指标候选片段，并基于 SHA-256、DOI 与标题相似度检测潜在重复/多版本论文，输出 `/app/work/corpus_manifest.json` 及逐篇 `/app/work/extracted/*.txt`。
2. **共享字段字典与可比性规则（`SKILL.md` + `references/field-dictionary.md` + `references/minimal-example.md`）**：
   - 先固定共享列定义再逐篇独立抽取，原始值/单位与归一值/换算说明分列存放，严格区分 `reported`、`not_reported`、`not_extractable`、`not_applicable`、`ambiguous`、`conflicting`。
   - 在任何定量整合前，强制执行覆盖 `task`、`metric`、`units`、`material`、`pollutant`、`budget` 六维及样本/基线/条件的两两可比性门控；严禁对不同数据集、材料、染料或未换算的异量纲单位做不当合并；保留所有不可比项与分歧归因。
3. **确定性严格审计脚本（`scripts/audit_synthesis.py`）**：
   - 对 `/app/output/result.json` 与 `/app/work/corpus_manifest.json` 执行 8 项自动校验：JSON 结构与 `case_id` 精确匹配、完整 `output_contract` 校验、占位符/模板词零泄漏（兼容中英文科研正文与数学不等式）、可读论文全覆盖、无虚构论文 ID / 原生段落 ID 且已报告定量单元格必带定位、异量纲未换算与 `non_comparable` 误合并拦截、缺失值零填充与冲突归因检查、以及 `parse_status` 与 `case_status` 诚实一致性。`--strict` 模式在存在硬错误时返回非零退出码。
4. **自检单元测试（`tests/test_synthesis_toolkit.py`）**：
   - 使用标准库 `unittest` 与临时目录验证多格式接入、损坏 PDF 优雅降级、重复/多版本检测、合规对比矩阵 `--strict` 零错误通过，以及对遗漏论文、虚构 ID、占位符泄漏、合约缺项、不当合并和虚报 `completed` 的严格拦截。

本作品不含任何预制答案、正式案例数据或隐藏白板。

## 好效果

本工作区不包含组织方隐藏的三个正式测评案例及其基础 Agent 对照运行结果，因此不虚报任何正式测评分数或平台对比增益数值；最终质量与效率增益以平台在同一固定案例与预算下的实测结果为准。

在本地工具链自测层面，新增的确定性脚本与单元测试能够稳定拦截多文档比较中的核心失分点（漏读论文、虚构定位 ID、占位符残留、合约字段漂移、异量纲误比/不可比误合并、以及输入不可读时虚报完成），并满足 Harbor 提交包的纯 UTF-8 文本、无字节码、无符号链接与体积规范。仓库公开链接见根目录 `GITHUB_URL.txt`。
