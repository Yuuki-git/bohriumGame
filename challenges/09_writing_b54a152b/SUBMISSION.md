# Submission: Evidence-Bounded Discussion Drafting

## 好任务

科研论文的讨论初稿需要让读者直接看清三件事：研究实际观察到了什么、结论适用于哪些设计与统计边界、以及后续工作如何衔接。实践中，作者把研究记录和来源状态不一的合作者提纲交给 Agent 起草讨论时，常出现两类高成本返工：其一，把提纲中待核实的开放疑问（如“会不会还有其他因素”）直接写成研究已经存在的缺陷，或在无材料支撑时堆砌泛化套话（如“值得注意的是”“一定程度上”“可能存在其他未测混杂因素”“尚有待进一步研究证实”），稀释有据发现；其二，为求简洁反而误删非随机设计边界、阴性结果、统计功效范围或区间估计，导致科学结论失真。

本 Skill 面向已具备研究记录（JSON/Markdown）、来源状态明确的讨论提纲及文体/字数编辑要求的科研作者，用于离线起草可直接编辑的完整论文讨论正文（支持中英文，以及自然正文与结构化契约两种交付模式）。它明确不执行联网检索、不凭记忆补造外部文献或实验数据、不把未证实疑问转写为研究缺陷，也不以提纲、JSON 包装或自评表替代所要求的讨论正文。

## 好作品

本 Skill 采用“自然正文优先 + 确定性脚本校验”的四步闭环架构，所有脚本均为零第三方依赖的纯 Python 标准库实现，且显式设置 `sys.dont_write_bytecode = True` 防止生成字节码文件：

- **`SKILL.md`（主入口）**：定义触发条件与负向边界、自动交付模式识别（`natural_text` 模式下严格仅输出可直接编辑的纯净讨论正文，零 JSON/代码块/自评表/来源表/寒暄语，工作留档全部隔离在 `/app/work/`）、四步执行流、R1–R4 验证清单及 900 秒预算降级顺序。
- **`scripts/intake_discussion.py`（确定性输入摄取与来源分类）**：自动发现 `input.json`/`case.json`、公共 `common/output-requirements.md` 与 `common/task-instruction.txt` 及全部 `materials/*` 相对路径材料，计算文件 SHA-256 哈希，识别 `output_mode`、语言、编辑字数目标与设计因果性；递归抽取研究记录中的数值事实（点估计、置信区间/标准差、单位、样本量、P 值与功效范围）、设计边界、阴性结果与真实限制；将提纲条目（支持列表、分段、Markdown 表格与 JSON 结构）分类为 6 类来源（`established_fact`、`author_interpretation`、`unverified_question`、`future_recommendation`、`actual_limitation`、`missing_or_conflict`），并为 `unverified_question` 提取受保护概念词，输出 `/app/work/discussion_brief.json` 及可执行摘要。
- **`scripts/audit_discussion.py`（确定性 R1–R4 质量与边界审计）**：基于 `discussion_brief.json` 对 `/app/work/draft.txt` 执行成稿回读，分别检查：R1 未锚定防御性套话与提纲待核实问题被升级为缺陷（同时基于证据实录自动豁免有据的真实限制，避免误杀）；R2 设计边界、非随机声明与阴性结果完整性及“无显著即等价”逻辑谬误；R3 数值/区间保真、未锚定数值告警、非因果设计的因果升级与无来源引用拦截；R4 自然正文洁净度（拦截 JSON 包装、代码块、自评/来源表、寒暄前后缀与纯提纲列表）及结构化契约一致性，输出 `/app/work/audit_report.json`。
- **`references/claim-ledger.md` 与 `examples/minimal-call.md`**：提供六类来源判定参考、有据边界与冗余设防对照表以及跨案例复用的标准命令行调用说明。
- **`tests/test_discussion_toolkit.py`**：使用独立合成的中英文与结构化契约测试样例，离线验证摄取与审计脚本的完整逻辑。

复用至新案例时，仅需将 `--input-dir` 指向新案例目录依次执行 `intake_discussion.py` -> 起草至 `/app/work/draft.txt` -> `audit_discussion.py` -> 依检测到的 `output_mode` 输出最终结果，无需修改任何规则或脚本。

## 好效果

本地已完成以下可复现验证（均未使用或内嵌官方隐藏案例答案，亦不宣称平台 A/B 得分）：

1. **合成测试套件验证**：运行 `PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_discussion_toolkit.py`，8 项单元与 CLI 集成测试全部通过（8/8 OK），覆盖：
   - 中文 `natural_text` 案例的 `common/` 自动发现、六类提纲分类、清洁初稿 `PASS`、R1 泛化套话与待核实问题升级为缺陷的精确拦截；
   - 当证据明确记录“样本量有限”为真实限制时，审计脚本不误报 `R1_GENERIC_SAMPLE_SIZE_CAVEAT`；
   - R2 非随机边界遗漏、阴性结果遗漏及“无显著即等价”谬误拦截，以及 R3 因果升级、篡改数值、无来源引用拦截；
   - R4 自然正文模式下对 JSON 包装、来源核对表、寒暄前缀、字数附注及纯要点提纲的拦截；
   - 英文 `natural_text` 案例、Markdown 表格提纲及缺失材料容错处理；
   - `structured_contract` 模式下的 JSON 契约校验与端到端 CLI 执行。
2. **公开元数据与包合规预检**：对公开可见的 `C01`–`C03` `input.json` 及公共说明文件试跑 `intake_discussion.py`，均正确识别 `output_mode = natural_text`、`language = zh`、对应字数目标（350–500 字 / 500–700 字）并如实报告本地未挂载的私密材料缺口；随后通过包结构与测试预检脚本，确认纯 UTF-8 文本、无字节码残留、YAML frontmatter 与测试全部合格。

**已知限制与边界**：`audit_discussion.py` 的规则检测基于正则与词项交集，对高度委婉隐喻式改写或语义反转仍需结合成稿逐句人工/模型回读；脚本无法替代真实研究记录，若输入材料缺失或存在事实冲突，仍须如实披露缺口并交由作者裁决。本地未执行主办方隐藏材料上的官方 Harbor A/B 评测，因此不编造评测分数或增益幅度。
