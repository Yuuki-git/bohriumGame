# 提交说明：去除稿件中的冗余防御性表达

## 好任务

科研论文讨论稿在多轮修改后，常夹杂三类稀释核心发现的冗余防御性表达：其一，缺少研究记录依据的泛化疑虑或未测混杂推测（如“可能存在其他未测量的混杂因素”“不能完全排除外界干扰”）；其二，“先夸大再否认”的自我拆台句式（如先称“普遍适用于所有场景”，随即补充“当然这并不意味着在所有情况下都成立”）；其三，不增加任何信息量的空泛套话与重复退让（如“值得注意的是”“不可否认”“在一定程度上”“本研究仍存在若干局限”“尚有待进一步研究证实”）。与此同时，稿件中真正必须保留的科学边界——非随机或单中心设计、统计功效范围、阴性/无显著结果、精确数值与区间估计、样本量、文献引用、作者后续计划及锁定引文——往往与冗余套话混在同一句中，稍有不慎便会误删关键边界、反转比较方向、升级因果表述，或把“未报告”错写成“已排除”。

本 Skill 面向已具备完整讨论原稿（`.txt`/`.md`/`.json`/`.docx`）、研究记录（`evidence.*`）及编辑要求的定点修订任务，交付符合运行输出契约 v0.6 的完整修订正文、材料锚点与可复核改动记录，并在对照材料确认原稿已准确时支持原样保留（`changes: []`）。本 Skill 明确不执行联网检索、不无中生有起草新结论、不以摘要或改动清单替代完整正文、不篡改锁定引文或忠实翻译，也不编造缺失材料或未报告因素“不存在”的结论。

## 好作品

本 Skill 采用“确定性脚本摄取 → 五类句子台账最小改写 → 严格自动化审计”的四步闭环架构，全部脚本仅使用 Python 标准库（零第三方依赖），且在脚本首行显式设置 `sys.dont_write_bytecode = True` 防止生成字节码残留：

- **`SKILL.md`（主入口）**：定义正负向触发边界、运行输出契约 v0.6 交付规范（`/app/output/result.json` 与最终响应一致）、清洁原稿原样保留规则、四步工作流（首步调用 `intake_defensive_edit.py`，交付前强制通过 `audit_defensive_edit.py --strict`）、R1–R4 与契约核验清单，以及缺失材料和 900 秒预算下的分级降级顺序。
- **`scripts/intake_defensive_edit.py`（确定性输入摄取与五类句子台账）**：自动发现 `case.json`/`input.json`、`task.md`、`output-contract.md` 及 `materials/*` 全部材料（支持 UTF-8 文本/Markdown/JSON/YAML/CSV 及纯标准库 XML `.docx` 段落/表格/批注/高亮提取，并如实记录只读文本未做视觉渲染校验），计算文件 SHA-256 哈希；将原稿按段落与句子切分为 `P#-S#` 编号单元，提取并锁定研究记录中的数值、单位、置信区间/标准差、P 值、样本量、引用、设计因果性、真实研究局限、阴性结果、作者后续计划、比较方向锚点及锁定引文/段落指令；将原稿中检出的中英文三类冗余防御候选逐一对照 `evidence.*` 交叉核验，区分 `PROTECTED_LOCKED`、`PROTECTED_EVIDENCE_BOUNDARY`、`MIXED_TRIM_PRESERVE_BOUNDARY`、`TRIM_CANDIDATE` 与 `CLEAN_KEEP`，并输出清洁原稿原样保留判定至 `/app/work/edit_brief.json`。
- **`scripts/audit_defensive_edit.py`（严格确定性契约与 R1–R4 审计器）**：对照 `/app/work/edit_brief.json` 对 `/app/output/result.json` 执行自动化核验并输出 `/app/work/audit_report.json`，覆盖：
  1. **契约与状态（CONTRACT）**：校验 v0.6 全部必填键及运行期扩展键、`case_id` 一致性、`status.code` 合法枚举与非 `success` 必填 `reason`、材料缺失时禁止伪报 `success`、`evidence[].material_id` 来源校验，以及零模板占位符泄漏；
  2. **R1 冗余防御清理**：拦截残留的未锚定中英文套话、无据疑虑、先夸大后否认及悬空否认句，同时基于 `evidence.*` 自动豁免真实记录的样本量或未测混杂局限；当原稿本身干净时，`result.text == original` 且 `changes == []` 可直接通过 `--strict`；
  3. **R2 事实与科学边界保护**：核验锁定数值、单位、区间端点、样本量、引用、真实设计边界类别、阴性结果及锁定引文/段落未被删改，拦截“无显著即证明等价”谬误；
  4. **R3 方向与证据力度**：按分句粒度检测比较方向反转、非因果设计的因果升级、“未报告→已排除”虚假无混杂宣称，以及无来源数值与引用；
  5. **R4 完整正文交付**：拦截摘要化过度删减、整段证据段落被删、改动对照表/JSON/代码块/寒暄前后缀混入 `result.text`，并在 `--strict` 模式下要求非原样修改必须填写 `changes`。
- **`references/defensive-vs-boundary-guide.md`**：提供五类句子处置矩阵、中英文冗余设防与有据边界对照表及 v0.6 字段说明。
- **`tests/test_defensive_edit_toolkit.py`**：使用独立编写的纯合成中英文及 `.docx` 案例（不含任何官方隐藏答案）验证完整摄取、审计与 CLI 流程。

跨新案例复用时无需修改脚本或规则，只需传入对应 `--input-dir` 按 `intake_defensive_edit.py` → 最小改写写 `/app/output/result.json` → `audit_defensive_edit.py --strict` 顺序执行即可。

## 好效果

本地完成了以下可复现验证（均未使用或内嵌官方隐藏案例答案，亦未运行主办方平台评测，不编造任何分数或 A/B 增益）：

1. **合成单元与 CLI 集成测试套件**：运行 `PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_defensive_edit_toolkit.py`，10 项测试全部通过（10/10 OK），覆盖：
   - 中文混合句修订（精准区分 `MIXED_TRIM_PRESERVE_BOUNDARY` 与 `TRIM_CANDIDATE`，清理先夸大后否认、空泛开场白与无据混杂疑虑，同时完整保留非随机/单中心边界、阴性结果 `p = 0.42`、全部数值与引用）；
   - 英文修订与锁定引文保护（清理 `It should be noted that`、`we cannot completely rule out` 等无据套话并验证改动锁定引文触发 `R2_LOCKED_SPAN_ALTERED`）；
   - 清洁原稿原样保留通过（含证据明确记录的“样本量有限”与“未测饮食混杂”自动豁免，`changes: []` 通过 `--strict`；而未清理脏原稿原样提交在 `--strict` 下被拦截）；
   - R2 数值/单位/引用/真实边界/阴性结果/锁定段落遗漏拦截，以及 R3 比较方向反转、非因果设计因果升级、虚假“已排除其他混杂”、无显著即等价谬误与无来源数值/引用拦截；
   - R4 摘要/对照表/整段证据误删拦截、运行输出契约 v0.6 及扩展键校验、占位符与伪造 `material_id` 拦截；
   - 缺失 `materials/evidence.md` 时的诚实 `partial` 降级（伪报 `success` 被拒，诚实 `partial` + `reason` + `uncertainties` 通过）；
   - 纯标准库 XML `.docx` 摄取与双脚本子进程 CLI 端到端闭环（并确认包内零 `__pycache__`/`.pyc` 生成）。
2. **公开案例元数据试跑与包合规预检**：对公开可见的 `C01`–`C03` `case.json` 与 `output-contract.md` 试跑 `intake_defensive_edit.py`，脚本准确解析 `case_id`、`question_id = DW02`、v0.6 契约必填字段与状态枚举，并如实报告本地未挂载的私密材料缺口；随后运行 `PYTHONDONTWRITEBYTECODE=1 python -u -B _tools/preflight_pkg.py challenges/12_writing_44dab433 --no-github`，全部结构、UTF-8、YAML frontmatter、零字节码与测试检查均通过。

**已知限制**：脚本依赖规则与词项匹配，对高度隐喻化、跨段隐式改写或语义细微偏移仍须结合原文与研究记录人工/模型逐句复核；对 `.docx` 仅做纯标准库 XML 文本/表格/批注提取，不构成视觉排版或渲染核验；当研究记录缺失或存在事实冲突时，仍须以 `partial`/`unable_to_determine` 如实披露并交由作者裁决。
