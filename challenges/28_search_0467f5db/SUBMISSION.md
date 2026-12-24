# Submission — Search Coverage Audit

## 好任务

检索返回大量文献并不代表关键已知文献都被检全。本 Skill 面向固定案例的检索覆盖率审计与遗漏归因任务，解决“以结果反推分母”“将未命中静默移出清单”“归因泛泛落不到查询/字段/窗口”“同义词空转补检虚增收益”四大痛点，严格区分本地快照/响应证据与未执行的联网检索。

## 好作品

本作品采用纯 Python 3 标准库确定性脚本 + 严谨覆盖率审计规范（共 8 个纯 UTF-8 文本文件，零第三方依赖、零 `__pycache__`）：

1. **`SKILL.md`**：定义明确的正负触发边界、固定案例证据处理表（9 份真实源文档、Crossref/Europe PMC/出版社响应、保留引用图与组织方本地导入状态）、6 步审计工作流、验证要求与安全降级策略。
2. **`scripts/audit_coverage_packet.py`**：只读遍历 `/input`，计算 SHA-256、解析 `case_id`/`output_contract`、归类参考集与各次检索响应，执行标准化 DOI 与标题+年份匹配，按冻结分母 `|K|` 计算逐轮累计覆盖率 `|M_i|/|K|` 与净新增命中 `N_i = M_i - M_{i-1}`，输出 `/app/work/coverage_intake.json` 与可选诚实早检查点。
3. **`scripts/verify_coverage_result.py`**：对照 `coverage_intake.json` 对 `/app/output/result.json` 执行 `--strict` 校验，核验严格 JSON、`case_id` 与完整 `output_contract`、零占位符泄漏、分子分母与覆盖率算术一致性（拦截 `matched > denominator` 或重复计数虚增）、禁止离线案例宣称实时联网检索或全局完备、源输入 SHA-256 未篡改以及 `parse_status` 与 `case_status` 一致性。
4. **`references/coverage-ledger-template.md` 与 `tests/`**：提供 `/app/work` 过程底稿模板及纯合成不变量/端到端测试套件。
5. **`GITHUB_URL.txt`**：指向公开仓库对应目录与入口文件 `SKILL.md`。

## 好效果

本地已完成全部合成自动化测试（`tests/test_coverage_invariants.py` 与 `tests/test_coverage_toolkit.py` 全部通过）和提交包预检（`preflight_pkg.py` 零错误、零警告、纯 UTF-8、零 `__pycache__`）。本地未运行官方隐藏固定案例或平台 A/B 对照，不宣称任何未测平台得分或增益幅度；实际案例效果由 Harbor 平台运行测量。
