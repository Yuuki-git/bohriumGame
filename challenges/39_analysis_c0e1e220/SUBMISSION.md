# Submission — Design-Aware Statistical Analysis

## 好任务

科研统计分析最常见的风险不是算不出数字，而是跳过数据字典、缺失值/哨兵值、重复记录与观测依赖结构直接套用检验，或仅报告 `p` 值而省略效应量、置信区间与多重比较校正，甚至把不显著误读为“证明无差异”、把相关性误写为因果结论。本 Skill 面向有边界的科研数据统计分析与结果解读，不负责实验方案设计、样本量/功效估算、论文写作或无证据的因果推断。

## 好作品

本作品采用纯 Python 3 标准库确定性脚本 + 设计感知统计流程的 Topic #108 三段式架构（共 8 个纯 UTF-8 文本文件，零强制第三方依赖、零 `__pycache__`）：

1. **`SKILL.md`**：定义正负触发边界、64 请求 / 900 秒预算纪律、5 步确定性工作流（只读盘点与假设画像 -> 人口/分母核对 -> 设计匹配的代码计算 -> 有边界解释与合同装配 -> `--strict` 审计闭环）、合成示例、验证清单与 900 秒三级降级阶梯。
2. **`scripts/inspect_stats_case.py`**：只读遍历 `/input`（含 CSV/TSV、JSON 与 `?mode=ro` + `PRAGMA query_only = ON` SQLite），计算 SHA-256、解析 `case_id` 与完整 `output_contract`，确定性画像样本量、缺失率、精确重复行、疑似哨兵值（如 `-999`）、零方差、偏度/峰度/IQR 异常值、低频分类单元（`< 5`）及重复 ID（配对/聚类提示），输出 `/app/work/stats_intake.json` 并可落盘诚实的早期检查点（`partial`/`blocked`，绝不提前宣称 `completed`）。
3. **`scripts/stat_checks.py`**：可复用确定性统计计算工具（优先调用环境中的 `scipy.stats`，无第三方包时自动回退精确纯标准库数学实现），支持双组比较（Welch `t`、Mann-Whitney `U`、Cohen's `d`、Hedges' `g`、Cliff's delta 与均值差 95% CI）、相关性（Pearson `r` + Fisher-`z` 95% CI、Spearman `rho`）、2×2 列联表（卡方检验、纯 Python 超几何精确 Fisher 检验、比值比与 Cramér's `V`）以及多重比较校正（Bonferroni、Holm-Bonferroni、Benjamini-Hochberg FDR）。
4. **`scripts/audit_stats_result.py`**：对照 `stats_intake.json` 对 `/app/output/result.json` 执行 `--strict` 审计，校验严格 JSON（拒绝 `NaN`/`Infinity`）、`case_id` 与 `output_contract` 合规、零占位符泄漏（不误报 `p < 0.05` 或 `[0, 1]`）、数学范围合法性（`0 <= p <= 1`、`p_adj >= p_raw`、置信区间上下界与点估计一致、`-1 <= r <= 1`、非负计数/离散度）、输入文件 SHA-256 未篡改、`parse_status` 与 `case_status` 一致性，以及“将 `p > 0.05` 误作等价证明”等统计谬误拦截。
5. **`references/analysis-ledger.md` 与 `tests/`**：提供 `/app/work` 过程账本模板（不替代正式 `output_contract`）及纯合成单元测试套件。
6. **`GITHUB_URL.txt`**：指向公开仓库对应目录与入口文件 `SKILL.md`。

注：题目修订说明提及官方固定案例已采用归属完整的 UCI Concrete/Iris/Wine 快照及 SQLite 数据库；本 Skill 在运行时严格读取并画像实际 `/input` 文件，不依赖旧占位数据或预置答案。

## 好效果

本地已完成全量合成自动化测试（`tests/test_skill_structure.py` 与 `tests/test_stats_toolkit.py` 全部通过）和提交包预检（`preflight_pkg.py` 零错误、零警告、纯 UTF-8、零 `__pycache__`），验证了 CSV/SQLite 盘点画像、Welch `t`/Mann-Whitney `U`/精确 Fisher/BH-FDR 计算精度、干净结果 `--strict` 通过，以及对倒置置信区间、越界 `p` 值、`p_adj < p_raw`、占位符泄漏、零假设等价谬误、源数据篡改与损坏输入伪造 `completed` 的严格拦截。

**诚实限制说明**：未运行官方固定案例或平台同条件基线/A-B 对照，无准确率、效率或平台分数主张；合成样例仅用于验证脚本接口与审计规则，不代表官方测试结果，正式对比与得分由 Harbor 平台实际运行测量。
