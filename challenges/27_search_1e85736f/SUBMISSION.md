# Submission — Source-bounded literature tracking

## 好任务

科研最新文献发现与追踪中，检索结果里的“新增”可能只是旧论文刚被本地导入，也可能是同一作品的预印本/期刊版本、重复收录或元数据更新。若缺少实际请求与响应、来源文档、参考文献关系和上次快照状态作为可核查依据，追踪提醒就无法复核，也容易把局部观察误报为全局新发现或编造未执行过的外部检索。本作品面向有界、可审计的文献追踪与增量核查任务，严格区分本地快照变化与全局出版状态，不处理脱离材料凭空推断引用数或伪造外部 API 响应的请求。

## 好作品

本 Skill 包采用纯 Python 3 标准库确定性脚本 + 结构化追踪规范的 Topic #108 三段式架构（共 8 个纯 UTF-8 文本文件，零第三方依赖、零 `__pycache__`）：

1. **`SKILL.md`**：定义明确的正负触发边界、64 请求 / 900 秒运行预算纪律、确定性工作流（Step 1 执行包盘点与响应解析 -> 分来源核验与引用图关联 -> 增量状态比对 -> 最终 `--strict` 契约与证据审计）、验证清单以及失败模式与 900 秒降级阶梯。
2. **`scripts/track_packet_intake.py`**：只读遍历 `/input` 下所有文件（含嵌套目录、隐藏文件与归属文档），计算 SHA-256，解析 `case.json`（含 `case_id` 与多形态 `output_contract`）及 `task.md`，自动识别并结构化归类真实 Crossref / Europe PMC / 出版社响应、历史快照、参考关系边与缺失/不可读文件，输出 `/app/work/packet_manifest.json` 并可生成诚实的早期检查点（绝不提前宣称 `completed`）。
3. **`scripts/audit_tracking_result.py`**：对照 `packet_manifest.json` 对 `/app/output/result.json` 执行 `--strict` 确定性审计，校验 `case_id`、`output_contract` 完整合规、零占位符/模板泄漏、来源定位锚点可回查、不跨界宣称全局新颖性或未执行的外部 API 检索、禁止凭空估算引用计数，以及 `parse_status` 与 `case_status` 一致性。
4. **`references/trace-ledger-template.md`**：`/app/work` 过程工作底稿模板（明确注明不替代正式 `output_contract`）。
5. **`tests/test_trace_structure.py` 与 `tests/test_tracking_toolkit.py`**：纯合成样例自动化测试套件，全部在隔离临时目录运行，包内不含任何真实官方案例数据或答案。
6. **`GITHUB_URL.txt`**：指向公开仓库对应目录与入口文件 `SKILL.md`。

## 好效果

本地已完成全量合成自动化测试（`tests/test_trace_structure.py` 与 `tests/test_tracking_toolkit.py` 全部通过）和提交包预检（`preflight_pkg.py` 零错误、零警告、纯 UTF-8、零 `__pycache__`），验证了多源响应盘点、本地增量与全局新颖性边界防护、缺失/损坏输入优雅降级、`--strict` 契约与占位符泄漏拦截以及来源定位回查能力。

**诚实限制说明**：本地未运行官方隐藏固定案例、未做同条件基础 Agent A/B 对照，也不宣称任何未测平台得分或基线增益；真实多源文档与组织方本地增量状态需在 Harbor 评测运行时由 `/input` 挂载并由官方评测测量实际效果。
