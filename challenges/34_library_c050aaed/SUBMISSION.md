# Submission — Source-Linked Reading-Annotation Curation

## 好任务

科研阅读产生的 PDF 高亮、划线、页边批注、扫描件标记与网页剪藏往往分散在多份文件与不同版本中；一旦脱离原文件，页码、坐标、批注类型、颜色原值与所属版本就会丢失，甚至把 OCR 识别结果或编者转述混作原文引文，导致后续研究与写作无法回溯核对。本 Skill 面向有边界的阅读批注整理、版本保真与可验证检索，不负责外部文献检索、全文科学评审或论文写作。

## 好作品

本作品采用纯 Python 3 标准库确定性脚本（可选 `pymupdf`/`fitz` 原生 PDF 批注抽取）+ 版本保真整理流程的 Topic #108 三段式架构（共 8 个纯 UTF-8 文本文件，零强制第三方依赖、零 `__pycache__`）：

1. **`SKILL.md`**：定义明确的正负触发边界、64 请求 / 900 秒预算纪律、4 步确定性工作流（只读盘点与版本哈希索引 -> 原始批注属性与引文/转述分离 -> 保守结构化与本地精确检索 -> `--strict` 溯源与契约审计）、合成示例、验证清单及 900 秒降级阶梯。
2. **`scripts/index_annotations.py`**：只读遍历 `/input`（不跟随符号链接），计算全部文件 SHA-256、识别字节级重复副本簇（`duplicate_file_clusters`）与重复批注簇（严格保持不同版本分离），解析 `case.json`（`case_id`、`output_contract`）与 `task.md`，支持从原生 PDF 批注层（含页码、边界框与原始十六进制颜色）、JSON/JSONL、CSV/TSV 及 Markdown/TXT 笔记抽取结构化批注并写出 `/app/work/annotation_index.json`；内置确定性本地检索模式（`--index ... --query/--tag/--doc/--type`），按精确短语与 IDF 加权返回带原始定位的命中列表，无命中时诚实返回 `no_hit`。
3. **`scripts/audit_annotations.py`**：对照 `annotation_index.json` 对 `/app/output/result.json` 执行 `--strict` 审计，校验 `case_id`、完整 `output_contract` 合规、零占位符泄漏、每一条被引用的 `annotation_id` 均真实存在且 `quoted_text` 与索引原文一致（拦截伪造 ID 与篡改引文）、原始文件 SHA-256 未被修改，以及 `parse_status` 与 `case_status` 诚实一致。
4. **`references/annotation-ledger.md` 与 `tests/`**：提供 `/app/work` 过程账本模板（不替代正式 `output_contract`）及纯合成单元测试套件。
5. **`GITHUB_URL.txt`**：指向公开仓库对应目录与入口文件 `SKILL.md`。

## 好效果

本地已完成全量合成自动化测试（`tests/test_skill_structure.py` 与 `tests/test_annotation_toolkit.py` 全部通过）和提交包预检（`preflight_pkg.py` 零错误、零警告、纯 UTF-8、零 `__pycache__`），验证了多格式（JSON/CSV/Markdown）批注索引、重复文件/批注聚类、精确命中与诚实无命中检索、干净结果 `--strict` 通过，以及对伪造 `annotation_id`、引文篡改、占位符泄漏、源数据修改与损坏 PDF 虚假 `completed` 的严格拦截。

**诚实限制说明**：未运行官方固定案例或平台同条件基线/A-B 对照，不宣称任何未测平台得分、召回率或效率提升；实际 9 文档库与检索任务效果由 Harbor 评测平台运行测量。
