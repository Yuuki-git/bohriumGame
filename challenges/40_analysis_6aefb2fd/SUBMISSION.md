# Submission — Auditable Multistep Scientific Data Analysis

## 好任务

科研数据分析很少是孤立的一段代码，而是相互依赖的多步骤链条：原始多表/数据库读入、字典与单位核对、缺失与异常清洗、统计建模与敏感性检验、可视化出图以及报告回填。只要上游出现字段误判、静默丢行、类型/编码失配或聚合表被误作个体样本检验，后续统计指标、图形和结论就会整体失真，且难以回溯或断点恢复。将这一真实高频链路封装为可核验、可重跑、带确定性工具护栏的 Skill，能够直接解决“只给结论、不可复算、口径漂移、失败即推倒重来”的核心痛点。

## 好作品

本作品采用纯 Python 3 标准库确定性脚本 + 结构化阶段编排的三段式 Skill 包（总计 7 个纯 UTF-8 文本文件，零第三方强依赖、零 `__pycache__`）：

1. **`SKILL.md`**：定义明确的正负触发边界、64 请求 / 900 秒预算纪律、6 步确定性工作流（`S01` 盘点画像与早检查点 -> `S02` 授权清洗 -> `S03` 统计建模与敏感性检验 -> `S04` 渲染出图与视觉核查 -> `S05` 单一数值源报告回填 -> `S06` 严格审计闭环）、最小合成示例以及失败模式与 900 秒降级阶梯。
2. **`scripts/profile_case.py`**：只读遍历 `/input`，计算所有输入文件 SHA-256、识别编码异常、解析 `case.json`（含 `case_id`、`output_contract` 多形态 schema 及声明文件清单）与 `task.md`，确定性画像 CSV/TSV（行列数、类型推断、缺失率、重复行、R-7 四分位与 IQR 异常、疑似哨兵值、大小写/空白类目变体、表头单位提示）、JSON/JSONL 以及只读 SQLite 数据库（`?mode=ro` + `PRAGMA query_only = ON`，表/视图/主键/外键/唯一索引/行数/空值率/连接提示），写出 `/app/work/case_profile.json` 并可生成诚实的早期检查点（`partial`/`blocked`，绝不提前宣称 `completed`）。
3. **`scripts/audit_analysis_result.py`**：对照 `case_profile.json` 对 `/app/output/result.json` 及输出产物执行 `--strict` 审计，覆盖严格 JSON 常量校验（拒绝 `NaN`/`Infinity`）、`case_id` 精确匹配、完整 `output_contract` 类型/枚举/嵌套键校验、占位符与模板泄漏检测（不误报 `p < 0.001` 或 `[0, 1]` 等合法科研表达）、`parse_status` 与 `case_status` 一致性校验、原始输入 SHA-256 未篡改核验、输出产物存在性与 PNG/PDF/SVG/JSON 魔数/格式校验、概率/`p` 值/相关性/非负统计量与区间上下界合法性、原始行数冲突核对、来源锚定与不确定性披露检查。
4. **`references/stage-ledger.md` 与 `tests/`**：提供工作底稿账本模板，以及基于 `tempfile.TemporaryDirectory()` 的端到端合成单元测试套件。

注：题目修订说明提及官方测试案例采用 Concrete/Iris/Wine 快照及 SQLite 数据库；本 Skill 在运行时严格读取并画像实际 `/input` 文件，不依赖旧版占位假设或预置答案，也不对任何外部批准作无依据声明。

## 好效果

本地已完成全量合成自动化测试（`tests/test_skill_structure.py` 与 `tests/test_analysis_toolkit.py`）和提交包预检（`preflight_pkg.py`），覆盖多格式（CSV/TSV/JSON/JSONL/SQLite）精确画像、缺失/损坏输入优雅降级为 `blocked`、干净结果 `--strict` 零误报通过，以及对占位符泄漏、契约缺键、越界 `p` 值/`NaN`、伪造产物路径、源数据篡改与虚假 `completed` 状态的准确拦截。

本提交未运行官方隐藏固定案例或平台 A/B 对照，不宣称任何平台测评分数或基线提升幅度；正式对比与质量/效率增益由 Harbor 评测平台实际运行测量。
