# Submission — Workorder-Bound Data Cleaning & QC Audit

## 好任务

科研数据清洗在真实场景（尤其是已发表汇总表转录与注入存储/编码故障的场景）中，最大风险在于脱离数据字典和逐指标工单规则做猜测性修改，或将“未检测/缺失”静默填补为均值或 `0`、把汇总表误作原始实验个体做分布推断，以及改写原文件导致无法回溯核对。本 Skill 面向有边界的工单驱动表格存储/编码故障清洗与质量审计，不负责统计建模、缺失值插补或群体推断。

## 好作品

本作品采用纯 Python 3 标准库确定性脚本 + 工单约束清洗规范的 Topic #108 架构（共 8 个纯 UTF-8 文本文件，零第三方依赖、零 `__pycache__`）：

1. **`SKILL.md`**：明确正负触发边界（仅处理汇总表转录的授权存储/编码清洗，不假设存在 `quality-gold.md`，禁止缺失值插补与原始样本推断）、5 步确定性工作流、验证清单及 900 秒降级阶梯。
2. **`scripts/scan_table_faults.py`**：只读遍历 `/input`，计算 SHA-256、识别非 UTF-8 编码/BOM/乱码（mojibake）、Unicode 负号（`−`/`–`）、欧式逗号小数与不换行空格、全角数字、微符号不一致（`U+00B5`）、数值单元格内嵌单位、首尾空白、精确与近似重复行及 `<LOD`/`-999`/`NA` 哨兵标记，写出 `/app/work/cleaning_scan.json` 与可选诚实早检查点（绝不提前宣称 `completed`）。
3. **`scripts/audit_cleaning.py`**：对照 `cleaning_scan.json` 对 `/app/output/result.json` 及可选清洗后 CSV 执行 `--strict` 审计，核验严格 JSON、`case_id` 与完整 `output_contract`、零占位符泄漏、源输入 SHA-256 未篡改、清洗表行数血缘及零静默插补检查（拦截缺失数异常减少或自述插补），以及 `parse_status` 与 `case_status` 一致性。
4. **`references/cleaning-ledger.md` 与 `tests/`**：提供 `/app/work` 过程账本模板与纯合成单元测试套件。
5. **`GITHUB_URL.txt`**：指向公开仓库对应目录与入口文件 `SKILL.md`。

## 好效果

本地已完成全量合成自动化测试（`tests/test_skill_structure.py` 与 `tests/test_cleaning_toolkit.py` 全部通过）和提交包预检（`preflight_pkg.py` 零错误、零警告、纯 UTF-8、零 `__pycache__`），验证了存储/编码故障精准定位、清洗后 CSV 无静默插补核对、干净结果 `--strict` 通过，以及对静默填补缺失值、修改原始文件、占位符泄漏、缺契约键与损坏输入虚假 `completed` 的严格拦截。

**诚实限制说明**：未运行官方固定案例或同条件基线对比，不假设也不依赖 `quality-gold.md`，不宣称任何未测平台分数或增益幅度；实际案例清洗与评测由 Harbor 平台运行测量。
