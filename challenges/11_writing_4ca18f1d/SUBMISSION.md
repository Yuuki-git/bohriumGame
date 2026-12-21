# 科研写作｜专业领域中英术语库建设 Skill 提交说明

## 好任务

本 Skill 面向科研写作中的**专业领域中英术语库建设与持续维护**任务，覆盖竞赛定义的 `writing25-input@1.0` 三类标准业务场景：已有术语表核查与修订（`audit` / C01）、基于给定文献材料离线构建新术语表（`build` / C02），以及按变更请求执行有版本记录的更新与来源核查（`maintain` / C03）。适用范围以案例 `input.json` 声明的 `domain`、`subfield`、`scope` 与 `network_policy` 为准，直接支持官方参考子方向**材料科学｜多孔材料的气体吸附与孔结构表征**，也可无缝复用于任何提前冻结并采用同等输入契约的科研领域任务。

典型输入包括案例 `input.json` 及其相对路径引用的本地材料：`materials/sources.json`、`materials/source-cards/`、`materials/existing-library.json`、`materials/existing-evidence.json`、`materials/brief.json`、`materials/change-requests.json` 与 `materials/provenance.json`。期望产出为完全对齐官方 `output-requirements.md` 的 7 份 UTF-8 可编辑文件（`terms.json`、`pending.json`、`sources.json`、`evidence.json`、`changes.json`、`run-log.json`、`summary.md`）、原始自动化输出快照目录 `raw/`，以及当运行环境要求时的 `/app/output/result.json` 桥接结果。

本 Skill 明确不处理的情况包括：在 `offline_materials_only` 约束下发起联网检索或引用未提供文献；为了凑齐 `target_term_count` 编造术语、定义或原文引文；把编者转述冒充原文 `quote`；将“仅在关键词/标题出现”等同于“定义已核实”；以及把结构校验通过或 `status="collected"` 等同于领域专家学术评审通过。之所以值得做成标准 Skill，是因为科研写作中中英词面相似常掩盖概念边界差异（如比表面积、孔容、微孔/介孔宽度阈值与回滞环等），只有把“原文短引文 + 精确位置 + 稳定 ID + 同论文去重 + 前后变更追踪”固化为可执行工作流与确定性校验，才能避免误译沿用和静默丢词。

## 好作品

本 Skill 包结构精简、职责清晰（共 8 个纯 UTF-8 文本文件，零外部第三方依赖）：

- **`SKILL.md`**：入口规范与执行协议。定义五条核心认知约束（先证后收、关键词不等于定义、按 `work_id` 唯一计数、严格区分 `missing` / `unread` / `access_failed` / `concept_mismatch`、`collected` 独立于学术复核）、预算与离线纪律、四步主流程（合同与材料盘点 → `audit`/`build`/`maintain` 分模式执行 → 7 文件及 `raw/` 落盘 → 确定性校验修复），以及面向 900 秒 / 40 步预算的三级降级策略。
- **`references/output-schemas.md`**：7 份交付文件及可选 `/app/output/result.json` 的逐字段契约与枚举表，与官方 `output-requirements.md` 的字段名（如 `usage_boundary`、`evidence_ids`、`status`、`status_reason`、`work_id`、`excerpts[{excerpt_id, quote, locator}]`、`support_type`、`concept_note`、`before`/`after`）保持 100% 一致。
- **`references/audit-maintain-checklist.md`**：概念等价性与词面相似判别、合词与分立规则、证据充分性阶梯、来源卡与同论文多入口去重规范，以及 C01/C02/C03 逐案检查清单。
- **`scripts/inventory_case.py`**：只读输入盘点脚本。自动解析 `input.json` 中声明的所有相对路径并扫描 `materials/`，计算真实文件 SHA-256、区分 `present` 与 `missing`、提取既有 `term_id` 与 `request_id`、标记全文受限来源，并基于 `work_id`、标准化 DOI 与标准化标题聚类识别“来源卡与索引双视图”及“同一论文的不同入口”，避免重复计数。
- **`scripts/validate_terminology.py`**：确定性交付校验脚本。检查 7 份文件与 `raw/` 快照完整性、字段与枚举合规性、正式词条非空 `evidence_ids` 与 `status=="collected"`、跨文件 `term_id`/`source_id`/`excerpt_id` 引用闭合、**`evidence.json` 引文与 `sources.json` 原文摘录的逐字一致性**（拦截编者转述或编造引文）、`work_id`/DOI 重复计数检测、`audit`/`maintain` 模式下旧表 `term_id` 静默删除拦截与 `change-requests.json` 全覆盖核查、离线模式 `network_used` 违规拦截，以及 `result.json` 占位符泄漏与 `output_contract` 原样保留检查。
- **`tests/test_terminology.py`**：纯标准库 `unittest` 自动化测试套件，全部在隔离临时目录（`tempfile.TemporaryDirectory()`）中使用明确标注的合成样例验证上述正反向用例。
- **`GITHUB_URL.txt`**：指向公开 GitHub 仓库对应目录与入口文件 `SKILL.md`（满足公开作品链接核验要求）。

复用方式：针对任意新科研领域，按 `writing25-input@1.0` 提前冻结公开 `input.json` 与 `materials/` 后，先运行 `PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/inventory_case.py <input.json>` 盘点材料与重复文献，再按 `SKILL.md` 分模式生成 7 份结果及 `raw/` 快照，最后执行 `PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/validate_terminology.py <output_dir> --input-json <input.json>` 直至返回 `"ok": true` 且 `0` 错误。

## 好效果

本次在本地实际完成的核查与验证如下（严格区分真实已完成验证与尚未运行的平台评测，不编造任何基准分数）：

1. **官方公开契约核对**：逐项核对了固定题面与公开数据集中的 `C01/C02/C03 input.json`、`task-instruction.txt`、`output-requirements.md` 与 `scoring-overview.md`，确保本 Skill 的所有输出文件名、核心字段、枚举值与维护追溯要求 100% 对齐官方规范，并彻底移除了旧版包中误导运行时 Agent 的阻塞空模板与字段偏差。
2. **合成样例自动化测试（`tests/test_terminology.py`）**：在临时目录构造合成的 `audit`、`build`、`maintain` 三类场景，实际运行 `inventory_case.py` 与 `validate_terminology.py`，覆盖并全部通过以下验证：
   - 真实 SHA-256 盘点、`missing` 文件识别、同论文多入口 + 来源卡聚类去重及摘要/摘录受限来源识别；
   - 合规 7 文件 + `raw/` 快照及含数学边界符号（如 `< 2 nm`、`2–50 nm`）的正常术语表在 `--strict` 模式下通过校验；
   - 拦截无证据正式词条、失效 `source_id`/`excerpt_id`、编者转述冒充原文 `quote`、非法 `support_type`、同 `work_id`/同 DOI 重复计数、维护模式下旧 `term_id` 静默删除、遗漏 `change-requests` 请求、离线模式误报 `network_used=true`、未经人工复核擅标 `review_status="verified"`，以及 `result.json` 占位符泄漏与 `output_contract` 篡改。
3. **提交包预检（`preflight_pkg.py`）**：通过 UTF-8 编码、文件数量/体积上限、零 `__pycache__`/`.pyc`/符号链接、`SKILL.md` YAML frontmatter 与体积、`GITHUB_URL.txt` 格式以及内嵌单元测试的全部检查。

**已知限制与坦诚说明**：公开下载清单仅包含三案例的 `input.json` 与公共说明，未随公开清单下发主办方私有挂载的案例实质材料（`materials/existing-library.json`、`materials/sources.json`、`materials/source-cards/`、`materials/brief.json`、`materials/change-requests.json`）。因此，本地未生成真实的 C01–C03 领域术语产出，也未主张任何基线对比增益分数；端到端真实案例运行与领域效果评测需在 Harbor 外部评测容器挂载完整案例材料后执行。同时，确定性脚本只能保障结构、引用闭合、原文一致性与变更可追溯性，不能替代领域专家的学术概念复核。
