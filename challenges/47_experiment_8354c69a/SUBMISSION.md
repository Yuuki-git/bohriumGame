# Submission — Evidence-Grounded Experimental Result Interpretation

## 好任务

实验完成后，研究者面对的往往是成百上千条原始曲线、多工作表 Excel（`.xlsx`）、MATLAB 脚本、计算实验折次表及设备日志。核心痛点在于把读数复述当作趋势、凭空编造异常阈值或静默删除离群点、把计算折次/工作表误作独立湿实验重复，以及只给单一机理猜测而无排除证据或可执行复核动作。本 Skill 面向有边界的实验结果趋势判读、异常定位、多候选归因与复核清单生成，不替代实验方案审批、安全伦理评审或领域专家最终裁决。

## 好作品

本作品采用纯 Python 3 标准库确定性脚本（内置纯标准库 OOXML `.xlsx` 多工作表解析器，无需外部强依赖）+ 五段式实验判读流程的 Topic #108 架构（共 8 个纯 UTF-8 文本文件，零 `__pycache__`）：

1. **`SKILL.md`**：定义正负触发边界、湿实验/计算实验模态隔离规则（明确区分 197 条弯曲原始曲线与工作簿/MATLAB、5-split/2-estimator Iris 计算实验、12 工作表 Cefixime 主工作簿等不同数据结构）、5 步确定性工作流、验证清单及 900 秒降级阶梯。
2. **`scripts/screen_experiment.py`**：只读遍历 `/input`（CSV/TSV、JSON 及多工作表 `.xlsx`），计算全部文件 SHA-256、解析 `case_id` 与 `output_contract`，确定性计算分组均值/标准差/变异系数（CV%）/中位数/MAD/IQR，联合 Tukey `1.5*IQR` 与修正 Z 分数（`|0.6745*(x-med)/MAD| > 3.5`）筛查候选离群点，检测 `<LOD`/`ND`/`OVR`/`NaN` 删失/饱和标记、重复样本 ID、组内高离散（CV > 20%）与运行序单调漂移（Spearman `rho`），并同步输出含/不含候选异常点的敏感性对比，写出 `/app/work/experiment_screen.json` 与可选诚实早检查点（绝不提前宣称 `completed`）。
3. **`scripts/audit_interpretation.py`**：对照 `experiment_screen.json` 对 `/app/output/result.json` 执行 `--strict` 审计，校验严格 JSON（拒绝 `NaN`/`Infinity`）、`case_id`、完整 `output_contract` 合规、零占位符泄漏、高严重度筛查异常逐项回应、禁止静默删点与无证实单一因果断言、原始输入 SHA-256 未篡改以及 `parse_status` 与 `case_status` 诚实一致。
4. **`references/result-interpretation-ledger.md` 与 `tests/`**：提供 `/app/work` 过程账本模板及纯合成自动化单元测试套件（动态生成真实 OOXML `.xlsx` 与 CSV 测试样例）。
5. **`GITHUB_URL.txt`**：指向公开仓库对应目录与入口文件 `SKILL.md`。

## 好效果

本地已完成全量合成自动化测试（`tests/test_skill_structure.py` 与 `tests/test_experiment_toolkit.py` 全部通过）和提交包预检（`preflight_pkg.py` 零错误、零警告、纯 UTF-8、零 `__pycache__`），验证了 CSV + 多工作表 `.xlsx` 确定性筛查、离群点与 `<LOD` 标记识别、含/不含异常点敏感性对比、干净结果 `--strict` 通过，以及对忽略高严重度异常、无证据绝对因果断言、占位符泄漏、源数据修改与损坏输入虚假 `completed` 的严格拦截。

**诚实限制说明**：未运行官方固定案例或平台同条件基线/A-B 对照，不宣称任何未测平台得分或增益幅度；实际案例效果由 Harbor 评测平台运行测量。
