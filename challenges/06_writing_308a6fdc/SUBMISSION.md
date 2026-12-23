# 好任务 / 好作品 / 好效果：把研究材料写成可复核论文稿

## 好任务

实验记录、CSV/TSV/XLSX 结果表、DOCX 草稿、PDF 文献、图表和章节要求往往分散在不同文件中。直接交给通用大模型写作，常见问题包括：数值/单位/样本量/显著性漂移、图文编号不一致、引用悬浮或元数据凭空补全、输出提纲而非可编辑正文、原样合同结构被破坏、模板占位符（`TBD`/`TODO`/`<...>`/合同说明原文）泄漏，以及把材料未提供的伦理/利益冲突/资金声明默认写成“无”。

本作品面向一个明确任务：在给定真实研究材料与写作合同的前提下，产出作者可直接修改的论文稿，并通过确定性材料提取与成稿审计闭环，为每条关键事实、数字和引用保留精确到 `file:location` 的来源定位、变更记录与人工确认项。本 Skill 不捏造证据之外的科学结论，也不假定所有学科模板相同，完全以真实 `/input/task.md` 与 `/input/case.json` 中的 `output_contract` 为准。

## 好作品

本包由 `SKILL.md` 驱动，配套两个纯 Python 3.9+ 标准库脚本（部署在 Harbor 运行路径 `/skills/weekly-skill/scripts/`，均禁用 `.pyc` 字节码生成）：

1. **`scripts/paper_case.py`（确定性 intake、材料提取与锁定账本）**
   - 只读清点 `/input` 下全部常规文件（不跟随符号链接、不执行/导入输入文件），校验 `case.json` 严格 JSON（拒绝重复键与非标准常量），原样保留 `case_id` 与完整 `output_contract`，写入初始 `partial` `/app/output/result.json` 与 `/app/work/input_inventory.json`。
   - 生成 `/app/work/materials_digest.json`：解析 Markdown（标题/表格）、JSON（顶层键与路径）、CSV/TSV（精确行列数、表头、数值列统计）、BibTeX、纯标准库 XML 解析的 `.docx`（段落与表格）与 `.xlsx`（工作表与单元格），并按实际安装情况只读调用 `pymupdf`/`pypdf`/`pdftotext` 解析 `.pdf`（显式记录 `parse_method` 与 `parse_status`，无解析器或扫描件绝不谎称已解析）。
   - 自动抽取锁定数值与引用账本（`locked_ledger`）：记录带上下文的 `p` 值、`n=`、置信区间、均值±标准差、百分比、带单位量、表格数值及 `[1]` / `(Author, Year)` / DOI，全部绑定到精确 `file:location`。

2. **`scripts/audit_manuscript.py`（确定性成稿与合同审计器）**
   - 核验 `case_id` 与 `output_contract`（支持 dict、list 及 JSON Schema `properties`/`required`）原样保留与必填键完备；拦截占位符泄漏（`TBD`/`TODO`/`<...>`/独立 `...`/复述合同模板说明），同时保留合法字面量（如 `case_id`、`output_contract` 内字面值、`<0.001`、`<LOD` 与显式 `[作者确认：...]` / `[Author confirmation: ...]` 标记）。
   - 核验正文可编辑性（非纯提纲列表）、`task.md` 请求章节覆盖、未证实的套话声明警告、正文数值向 `materials_digest.json` 的回溯、正文引用与参考文献列表解析（拦截悬浮引用如 `[99]`）、图表正文引用与图注一致，以及账本诚实度（拦截未执行渲染却声称 PDF/DOCX 视觉 QA `pass` 的造假记录）。
   - 传入 `--strict` 时，若存在硬错误（`placeholder_leak`、`missing_case_id`、`missing_contract_key`、`dangling_citation`、`empty_manuscript`、`dishonest_verification_claim`、`status_inconsistency`）即返回退出码 1，驱动 Agent 闭环修复直至清零。

平台运行环境调用方式：

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/paper_case.py \
  --input-root /input --case /input/case.json --task /input/task.md \
  --work /app/work --output /app/output

PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_manuscript.py \
  --digest /app/work/materials_digest.json \
  --manuscript /app/output/draft.md \
  --result /app/output/result.json \
  --report /app/work/audit_report.json \
  --strict
```

合成接口最小示例（仅演示接口形态，不含真实研究案例或答案）：在临时 `/tmp/paper-demo/input/` 放入 `case.json`：

```json
{"case_id":"SYNTHETIC-ONLY","output_contract":{"deliverables":[{"path":"draft.md","type":"text/markdown"}]}}
```

及 `task.md`（`合成接口演示；不含研究事实。`），运行 `paper_case.py` 后将生成 `/tmp/paper-demo/work/materials_digest.json` 与 `parse_status="partial"`、`case_status="partial"` 的起始 `result.json`（仅表示 intake 完成，须由 Agent 完成写稿并通过 `audit_manuscript.py --strict` 后更新最终状态）。

## 好效果

本包在提交前通过以下本地自动化验证（仅使用临时目录内动态构造的合成材料，不含任何官方测试案例或预制答案）：

- `tests/test_paper_case.py`：覆盖嵌套合同原样保留、缺失 `case_id`/`output_contract` 不造值、重复 JSON key 与越界路径拒绝、Markdown/JSON/CSV/TSV/合成 `.docx`/合成 `.xlsx` 解析、二进制/异常 PDF 不谎称已解析、锁定数值与引用账本抽取、`audit_manuscript.py --strict` 干净通过与各类硬错误/警告拦截、合法字面量保留、`blocked` 状态优雅处理，以及端到端 CLI 退出码验证。
- `_tools/preflight_pkg.py`：验证全包纯 UTF-8 文本、无二进制与符号链接、无 `__pycache__`/`.pyc`、文件数与体积符合 Harbor 限制、`SKILL.md` Frontmatter 与 JSON 块合法且全部自测通过。

本地自测不替代平台官方三例测评与基础 Agent 对照，本文不编造任何未经平台实跑的评分或增益数据。公开仓库链接见根目录 `GITHUB_URL.txt`。

## 目录内容

- `SKILL.md`：触发边界、Harbor 运行契约、五步确定性写稿与审计闭环、结果结构、验证清单及 900s 降级顺序。
- `scripts/paper_case.py`：Python 标准库 intake、多格式材料解析与锁定数值/引用账本提取脚本。
- `scripts/audit_manuscript.py`：Python 标准库确定性合同、占位符、正文完备性、数值回溯、引用解析、图表一致性与账本诚实度审计脚本。
- `tests/test_paper_case.py`：仅使用临时合成数据的单元测试与 CLI 回归测试。
- `GITHUB_URL.txt`：公开作品仓库链接。

本地自测与预检命令：

```sh
PYTHONDONTWRITEBYTECODE=1 python -u -B challenges/06_writing_308a6fdc/tests/test_paper_case.py
PYTHONDONTWRITEBYTECODE=1 python -u -B _tools/preflight_pkg.py challenges/06_writing_308a6fdc --no-github
```
