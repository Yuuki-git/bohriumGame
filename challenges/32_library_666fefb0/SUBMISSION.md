# Submission — Evidence-Grounded Reference-Library Curation

## 好任务

科研资料库常混杂期刊 PDF、预印本、会议论文、数据集、补充材料与扫描件，光凭文件名分类或盲目去重极易造成元数据编造、跨版本误合并与不可逆覆盖。本 Skill 面向有边界的文献资料盘点、证据驱动分类、版本/副本区分、冲突安全命名与可回滚批量整理，不负责外部文献发现、全文精读或未经授权的文件删改。

## 好作品

本作品采用纯 Python 3 标准库确定性脚本（可选 `pymupdf`/`fitz` 读取 PDF 元数据）+ 保守整理规范（共 8 个纯 UTF-8 文本文件，零强制第三方依赖、零 `__pycache__`）：

1. **`SKILL.md`**：定义明确正负触发边界、6 步证据驱动整理工作流、保守关系分级（`exact_byte_duplicate`、`same_identifier_candidate`、`explicit_version_link`、`possible_version`、`supplementary_to`、`unresolved`）、冲突安全命名与授权回滚规则。
2. **`scripts/inventory_and_dedup.py`**：只读遍历 `/input`（不跟随符号链接），计算全部文件 SHA-256 与格式/元数据，自动聚类字节级重复副本、同 DOI 候选与同标题异字节潜在版本，生成确定性、防特殊字符与防重名冲突的 dry-run 命名计划并输出 `/app/work/library_plan.json`；仅在显式授权传参 `--apply-to <独立输出目录>` 时复制文件、逐件复核 SHA-256 并生成可回滚清单，绝不修改 `/input`。
3. **`scripts/audit_curation.py`**：对照 `library_plan.json` 对 `/app/output/result.json` 执行 `--strict` 校验，核验严格 JSON、`case_id`、完整 `output_contract`、零占位符泄漏、全量输入文件无遗漏、目标命名零重名冲突、源输入 SHA-256 未被篡改及 `parse_status`/`case_status` 诚实一致。
4. **`references/curation-ledger.md` 与 `tests/`**：提供 `/app/work` 过程账本模板及纯合成单元测试套件。
5. **`GITHUB_URL.txt`**：指向公开仓库对应目录与入口文件 `SKILL.md`。

## 好效果

本地已完成全量合成自动化测试（`tests/test_skill_structure.py` 与 `tests/test_curation_toolkit.py` 全部通过）和提交包预检（`preflight_pkg.py` 零错误、零警告、纯 UTF-8、零 `__pycache__`）。本地未运行官方固定案例或平台 A/B 对照，不宣称任何未测平台分数或效率增益；实际 9 文档库整理与命名效果由 Harbor 评测平台运行测量。
