# Submission — Paper Equation Audit

## 好任务

论文公式把变量层级、分式边界、上下标索引、单位约束和推导前提压缩在紧凑的数学排版中。如果仅靠大模型人工阅读 XML/PDF 并口算复核，常见四类失效：
1. **认不准**：将 MathML 嵌套节点（`<mfrac>`、`<msub>`、`<msup>`、`<msubsup>`、`<mroot>`、`<mover>`、`<munderover>`、`<mtable>` 等）线性压平，导致分子分母错位、上下标丢失或希腊符号混淆；
2. **讲不清**：将 `source-formulas.xml` 与原文 `publisher-source.xml` 脱节，未能回到公式所在章节与前后段落定位变量定义，把领域常识冒充作者定义；
3. **推不顺 / 算不对**：依赖心算完成单位换算、对数指数运算或代数等价验证，容易引入符号、单位或数量级偏差；
4. **越界补全**：当原快照确实不含公式表示、逐条预测或可复算原始数据时，错误地将缺失归咎为解析失败（`parse_status="failed"`），或根据结果反推公式、把未知输入填 `0` 强行复算。

本作品聚焦于“可溯源、可复跑的论文公式解析、推导与复算审计”，用确定性 Python 工具链把上述四个薄弱环节全部工程化兜底。

## 好作品

作品入口为根目录 `SKILL.md`，围绕 3 个零外部依赖（纯 Python 标准库，可选 `sympy`）的确定性脚本构建完整闭环（所有脚本默认禁用字节码 `sys.dont_write_bytecode = True`，通过 `PYTHONDONTWRITEBYTECODE=1 python3 -B` 运行）：

1. **`scripts/extract_mathml_formulas.py`（确定性 MathML 递归解析与原文回链）**
   - 自动盘点 `/input` 目录、提取 `/input/case.json` 中的精确 `case_id` 与 `output_contract` 及 `/input/task.md`。
   - 兼容任意命名空间及出版商 HTML/MathML 命名实体（`&alpha;`、`&minus;`、`&times;` 等），递归还原完整的 Presentation MathML（及基础 Content MathML）到结构保真 LaTeX，覆盖 `mfrac`、`msub`、`msup`、`msubsup`、`mmultiscripts`、`msqrt`、`mroot`、`mover`（`\bar`/`\hat`/`\tilde`/`\vec`/`\dot`/`\overset`）、`munder`、`munderover`、`mfenced`、`mtable`/`cases` 及完整希腊字母与数学算符映射。
   - 自动将 `artifacts/source-formulas.xml` 的公式 ID（并辅以结构指纹与容器 ID 回退）回链至 `artifacts/publisher-source.xml`，抓取公式所属章节标题、`<label>` 编号、XPath 定位、前后文段落及去重符号列表，直接为变量溯源表提供上下文证据。
   - 当输入中确实不存在公式节点时，自动标出 `has_formula_nodes: false` 与 `missing_formula_branch: true`，建议保持 `parse_status: "ok"` 与 `case_status: "partial"`，引导 Agent 仅核对有明确原文锚点的指标与条件，严禁反推公式或补零。
   - 支持 `--bootstrap-output` 在任务早期落盘诚实部分骨架（绝不覆盖已有完成结果），保障 900s 预算下不丢产。

2. **`scripts/verify_equation_calc.py`（安全 AST 数值/单位复算与可选 SymPy 等价检验）**
   - 使用白名单 AST 计算器执行精确数值复算（支持常用数学函数、单位换算、子表达式中间值提取、高精 `Decimal` 核算及定义域条件检验），自动计算绝对/相对偏差、符号反转与数量级偏移（`log10` 比值）。
   - **严格防虚构保护**：只要任一必需变量缺失、为 `null` 或占位符，立即阻断计算并输出 `status: "not_computable"`、`reason: "insufficient_evidence"` 与 `missing_variables`，绝不以 `0` 代填。
   - 支持通过可选 `sympy` 校验推导步骤 `symbolic_lhs == symbolic_rhs`；若环境未安装 `sympy`，诚实报告 `sympy_not_installed` 而不伪造工具运行记录。

3. **`scripts/audit_equation_result.py`（终稿契约与反虚构审计门禁）**
   - 在输出前强制校验 `case_id` 一致性、`output_contract` 键/嵌套/类型/枚举完整性、零占位符泄漏（同时避免对 `raw_mathml` 中的真实 MathML 标签误报）。
   - 自动比对 `formula_inventory.json` 中的结构标签与终稿 LaTeX，拦截被压平丢结构的公式（例如源含 `<mfrac>` 但终稿无 `\frac`）。
   - 严格检验 `parse_status` 与 `case_status` 语义分离、缺失公式分支保护以及与 `calc_report.json` 的一致性（防止将 `not_computable` 或 `discrepancy` 虚报为 `passed`）。

配套文本资源包括空白可复用审计清单 `references/audit-record-template.md`、合成端到端调用示例 `examples/minimal-call.md`（明确标注为合成示例），以及自包含回归测试 `tests/test_equation_toolkit.py`。公开 GitHub 仓库地址记录于根目录 `GITHUB_URL.txt`。

## 好效果

本包在本地通过 `tests/test_equation_toolkit.py` 自动化测试与 `preflight_pkg.py` 交付合规校验，覆盖了以下可复现验证场景：
- 深层嵌套 Presentation MathML（含嵌套分式、`msubsup`、`mroot`、`mover` 各类重音、`munderover`、`mmultiscripts`、`mfenced`、矩阵与分段 `cases`、希腊字母及命名实体）无损转 LaTeX；
- `source-formulas.xml` 到 `publisher-source.xml` 的精确 ID 回链、指纹回退、未匹配诚实标记、前后段落及符号种子抽取与防覆盖骨架初始化；
- 数值复算精确通过、单位换算、偏差/符号/数量级误差捕捉、缺参强制 `not_computable`/`insufficient_evidence`（绝不填 `0`）以及推导等价检验；
- 缺失公式可读快照分支（`parse_status="ok"` + `case_status="partial"`）正向放行与违规虚报拦截；
- 终稿审计门禁对占位符泄漏、契约缺字段、LaTeX 压平丢结构、伪造复算结果的精准拦截。

以上均为基于合成测试集的本地工程自检，不包含组织方固定案例或预制答案；不提前声称平台官方基准得分、时间节省或相对基础 Agent 的实际提分幅度，实际表现以 Harbor 平台在固定 3 案例与白板上的真实运行结果为准。
