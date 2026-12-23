# Submission: Fidelity-Preserving Scientific Rewrite

## 好任务

科研写作局部改写的核心痛点不在于“删套话”，而在于**去 AI 味儿的同时绝不破坏科学保真度**。审稿或编辑常在完整 Word 原稿中圈定少数编号段落（固定案例 `E01—E08`，公开开发案例 `E01—E09`），并用黄色高亮与原生 Word 批注、编辑委托表给出具体修改要求与锁定边界；作者需要的是逐段可直接粘贴替换的成稿以及可回溯至原文定位的保真核对表。

本 Skill 明确聚焦该高价值场景：
- **适用输入**：含完整上下文、编号目标段、黄色高亮、编辑表格与原生 Word 批注（`word/comments.xml`）的 `.docx` 科研原稿，以及 `input.json`/`case.json`、公共任务说明与输出要求。
- **期望产出**：符合外层统一字段契约（`case_id`、`result`、`evidence`、`status`、`uncertainties` 及合同附加字段）的结构化交付物，逐段提供无元评论的替换稿与对应保真核对表；对 `C01 E01` 等已表述清楚且获准保留的目标，支持原样保留并给出明确理由。
- **明确不处理**：AI 文本检测、整篇全文润色、未编号上下文段落改写、无改写意图的外部文献检索或事实核验、纯翻译任务，以及编造数据/引文/研究状态。

## 好作品

本 Skill 采用“确定性 OOXML 解析 + 锁定要素改写协议 + 严格确定性审计闸门”的三段式架构，全部脚本仅依赖 Python 3 标准库（零第三方依赖），均内置 `sys.dont_write_bytecode = True` 并要求以 `PYTHONDONTWRITEBYTECODE=1 python3 -B` 运行，挂载路径兼容 `/skills/weekly-skill`：

1. **入口规范 `SKILL.md`**：定义正负触发边界、五步确定性工作流、六类重大保真错误防线（对应 `R1=0, R<=40` 封顶风险）、`C01 E01` 保留例外、去元评论替换稿规范、验收清单以及 900 秒 / 64 轮预算下的三级降级顺序。
2. **OOXML 确定性解析脚本 `scripts/inspect_docx_targets.py`**：使用 `zipfile` + `xml.etree.ElementTree` 直接解析 `word/document.xml` 与 `word/comments.xml`（弥补普通 `python-docx` 漏读原生批注、淡化高亮及脱离表格顺序的缺陷）。脚本自动发现 `input.json`/`case.json`、公共指令和 `.docx` 并校验 SHA-256；按文档精确顺序解析正文 `<w:p>` 与表格 `<w:tbl>/<w:tr>/<w:tc>/<w:p>`，提取 `w:highlight`/`w:shd` 高亮片段、上标引文/科学计数幂次，将 `commentRangeStart`..`commentRangeEnd` 及 `commentReference` 绑定到对应段落和锚定文本，定位全部 `E01—E09` 目标（支持正文标签、独立标签行、表格单元格及仅在批注中标号的目标），附带前后各 2 段只读上下文与确定性锁定要素（数字/单位/范围/p 值、引文、极性/否定词、研究状态/拟计划/构造示例提示词），输出 `/app/work/targets_manifest.json`；当 `.docx` 缺失或损坏时优雅降级为 `parse_status="failed"`、`case_status="blocked"` 而不崩溃。
3. **确定性保真审计闸门 `scripts/audit_rewrite.py`**：基于 `targets_manifest.json` 对 `/app/output/result.json` 执行严格审计（`--strict` 在发现硬错误时退出码为 1），覆盖外层合同字段、零占位符/元评论泄漏、目标 1 对 1 完整与无越界改写、归一化数值守恒（`.05==0.05`、`10^-3==1e-3`、全角半角与范围）、引文守恒（编号/上标/中英文作者年份）、重大错误防线（拟计划/待冻结/构造示例/自述拔高为已完成或实测、相关性升级为强因果、否定/例外丢失、比较方向反转、语种错配）、`C01 E01` 保留理由核验以及逐段保真核对表字段完备性。
4. **复用参考与测试**：`references/fidelity-checklist.md` 提供可复用的空白核对框架，`examples/minimal-call.md` 说明命令行调用与合同结构（不含任何官方案例内容）；`tests/test_rewrite_toolkit.py` 在临时目录动态构建合法合成 `.docx` ZIP 包完成端到端自测，包内不存放任何二进制文件或预制答案。

## 好效果

- **实际完成的本地验证**：
  1. 在本地使用 `PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_rewrite_toolkit.py` 执行 8 项端到端合成测试，全部通过（8/8 OK）：覆盖真实合成 `.docx`（正文 + 编辑委托表 + 表格单元格目标 + `w:highlight`/`w:shd` 高亮 + `word/comments.xml` 范围与引用 + 上标引文与 `10^-3` + 独立标签段前向绑定 + 中英文混排）、`C01 E01` 原样保留与数值/引文等价归一化通过、`replacements`+`fidelity_checklist` 替代结构与附加外层字段校验，以及缺漏/重复/越界目标、丢数字/丢引文、计划变已完成/因果升级/否定丢失/方向反转、占位符与元评论泄漏、缺失/损坏 `.docx` 优雅阻塞态及伪造目标拦截等严格失败用例。
  2. 运行确定性提交包预检 `PYTHONDONTWRITEBYTECODE=1 python -u -B _tools/preflight_pkg.py challenges/07_writing_ai_e194e609 --no-github`，确认纯 UTF-8 文本合规、文件数与体积达标、无非法扩展名、无 `__pycache__`/`.pyc` 残留且测试全过。
- **未验证边界与诚实限制**：
  1. 本仓库未随附主办方隐藏固定案例（`C01`–`C03`）或 `P01` 公开开发案例 `.docx` 原件，因此本提交未在本地执行官方案例改写或形成 `P01` 的 M02 记录，也不声称任何线下 A/B 增益或平台分数。
  2. `audit_rewrite.py` 能确定性拦截数值/引文丢失、占位符、范围越界及典型词面状态/因果/极性漂移，但无法替代对文本流畅度、隐含语境偏移或引文错配至邻近句的语义复核，仍须结合 `SKILL.md` 第 5 步语义终审；此外，若 Word 原稿将目标文字嵌入位图图片或非标准文本框形状中，标准 OOXML 正文/表格解析无法直接读取，运行时须按失败模式如实记录于 `uncertainties`。
- **仓库链接**：根目录已保留 `GITHUB_URL.txt`（指向本题公开目录与入口 `SKILL.md`）。
