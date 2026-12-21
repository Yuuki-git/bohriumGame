# SUBMISSION — Challenge c4f793cd, S04

## 好任务

本 Skill 面向生物实验统计作图任务：输入原始实验数据表 `raw.csv` 与实验设计说明 `design.json`，严格区分独立生物学样本与技术重复，按设计执行技术重复聚合、配对样本全条件完整性剔除、线性（算术均值）或 `log10`（对数空间聚合与统计后再 `10**x` 还原为几何均值及乘性误差线）计算，产出矢量图 `figure.svg`（可编辑文本）、600 dpi `figure.png`、一致英文图注 `caption.txt`、`numerical_pool.json` 与 `result.json`。

本 Skill 坚持由 `design.json` 明确驱动口径，不自行增加显著性检验或 p 值，不做插补或伪计数（`log10` 下非正值直接按规则剔除或报错），也不将技术重复误计为独立样本量 `n`。

## 好作品

入口 `SKILL.md` 按 Topic #108 组织范围、直接调用与别名兼容规则、6 步工作流、量化校验与失败降级策略。核心分为三模块：
1. `stat_core.py`：既支持直接解析普通组织方 `design.json` + `raw.csv`（无需 `.adapter.json` 或 `.runtime.json` 侧车；兼容 `group_col`/`subject_col`/`sample_col`/`bio_rep_col`/`tech_rep_col`/`value_col`/`pair_col`/`paired`/`scale`/`transform`/`error_bar` 等常见别名，未知键安全忽略并记录至 `diagnostics.ignored_keys`），又保留严格 `s04/v1` 与哈希绑定 `s04-adapter/v1` 兼容；统一执行技术重复聚合、配对 listwise 剔除、`SD`/`SEM`/`CI`（含无 `scipy` 时的纯标准库 Student-t 精确回退）/`IQR`/`none` 计算，并以单一 `numerical_pool.json` 驱动作图与英文 `caption.txt`。
2. `runtime_contract.py`：在可选 `s04-runtime/v1` 契约校验中优先使用已安装的 `jsonschema`，缺失时自动回退至内置纯标准库 JSON-Schema 子集校验器，消除 `jsonschema` 硬依赖崩溃。
3. `make_plot.py`：实现 `make_plot.py <raw.csv> <design.json> <输出目录>`，安全兼容已存在/非空输出目录（保留无关既有文件，原子替换自有产物），强制校验所有数据点、配对连线、中心值与误差线端点完全落于坐标轴范围内不被截断，并验证 SVG 可编辑 `<text>` 与 600 dpi PNG，输出含 `status`、`case_status` 与 `parse_status` 的 `result.json`。

## 好效果

本地使用 `PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_pipeline.py` 执行了 17 项独立合成单元测试（全部运行于临时目录并在结束后自动清理），17 项全部通过（在未安装 `jsonschema` 的环境下运行，纯标准库校验器正常通过）。验证场景涵盖：不等技术重复次数下的独立样本量 `n` 统计、配对缺失个体整对剔除、`log10` 空间技术聚合与几何均值/乘性误差线（SD/IQR）、线性未配对与 `CI95`（t/normal）、未知键忽略日志、非正值与 NaN 剔除/报错策略、SVG 可编辑文本与 600 dpi PNG 导出、非空输出目录保留无关文件、纯标准库 JSON-Schema 约束校验以及 `s04-adapter/v1` / `s04-runtime/v1` 兼容。

局限说明：本地验证全部基于自备合成样例，未在官方测试集或平台 Harbor 评测器上运行；几何防截断校验不能替代人工目视检查（`rendered_visual_inspection` 如实记录为 `not_run`）。提交包内仅含纯 UTF-8 文本文件，无预制结果图或 `__pycache__`。
