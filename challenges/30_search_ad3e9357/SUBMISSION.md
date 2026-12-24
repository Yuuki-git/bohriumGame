# Submission — Source-Bounded Patent & Technical-Literature Search

## 好任务

专利与技术文献查新中，公开号/申请号/授权号/优先权号口径混用、将仅关键词相似的专利误合并为“完整同族”、把二手聚合站或旧快照当作“当前官方有效法律状态”，以及混淆专利文献与非专利技术文献，都会导致研发情报失真。本 Skill 面向有授权边界的专利与技术文献盘点、标识保真、来源定位与法律状态不确定性披露，不提供侵权判定、自由实施（FTO）结论或法律意见。

## 好作品

本作品采用纯 Python 3 标准库确定性脚本 + 来源有界查新规范（共 8 个纯 UTF-8 文本文件，零第三方依赖、零 `__pycache__`）：

1. **`SKILL.md`**：定义明确正负触发边界、专利号类型隔离规则（公开/申请/授权/优先权/DOI 分栏留存）、简单族/扩展族依据规范、权利要求版本与 WO/PCT OCR 边界保护、官方登记日校验及失败降级表。
2. **`scripts/patent_corpus_intake.py`**：只读遍历 `/input`，计算 SHA-256、解析 `case_id`/`output_contract`，自动区分专利记录、USPTO 影印件 PDF、技术对比论文与官方登记文件，抽取原始号码与 IPC/CPC/DOI（保留原始拼写与可逆标准化键），检测是否存在带日期的官方登记并提示 WO/PCT OCR 边界风险，输出 `/app/work/patent_intake.json` 与诚实早检查点。
3. **`scripts/audit_patent_result.py`**：对照 `patent_intake.json` 对 `/app/output/result.json` 执行 `--strict` 校验，核验严格 JSON、`case_id` 与完整 `output_contract`、零占位符泄漏、在无官方登记时拦截“当前有效/失效”断言、拦截自由实施/完备同族/等同权利范围越界主张、核验源输入 SHA-256 未篡改以及 `parse_status` 与 `case_status` 一致性。
4. **`references/patent-evidence-ledger.md` 与 `tests/`**：提供 `/app/work` 过程底稿模板及纯合成单元测试套件。
5. **`GITHUB_URL.txt`**：指向公开仓库对应目录与入口文件 `SKILL.md`。

## 好效果

本地已完成全量合成自动化测试（`tests/test_skill_structure.py` 与 `tests/test_patent_toolkit.py` 全部通过）和提交包预检（`preflight_pkg.py` 零错误、零警告、纯 UTF-8、零 `__pycache__`）。本地未运行官方固定案例或平台 A/B 对照，没有准确率、效率或平台分数主张；实际案例效果由 Harbor 评测平台运行测量。
