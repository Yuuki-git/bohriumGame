# 提交说明｜科研图表解析

## 好任务

科研论文中的图表与配套表格承载着关键实验证据，但在自动化阅读场景下存在四类高频痛点：
1. **读图与范围失焦**：仅凭旧领域标签或图注猜测图型，遗漏 `organizer_supplied_scope` 明确指定的真实原图或必做字面原表；或者对论文文字中仅提及但未提供像素的其他图（`unprovided_objects`）擅自补造曲线/坐标，或错误地把已完整解析所给对象的案例从 `answered` 降级为 `partial`。
2. **字面原表失真**：手工转抄 `material.json` 中的表格时容易漏表、篡改数值、用物理直觉擅自改列、将未标注单位误判为无量纲，或把空白/`NA`/`—` 缺失单元格静默填成 `0`。
3. **坐标与统计边界混淆**：误读对数轴、双轴、比例尺或照片/示意图的定量适用性，把误差线几何长度直接说成 SD/SEM/CI，或把星号直接推断为未报告的统计检验。
4. **证据锚点与视觉诚实性缺失**：结论缺少可回溯到真实 `paragraph_id` / 原图路径的 `source_id` 与 `location`，或在图像缺失/未查看像素的情况下虚报视觉观测。

本作品聚焦“可复核、有边界的科研图表与字面原表解析”，通过确定性工具链与协议约束把上述薄弱环节全部工程化兜底，不替代原始数据统计分析、绘图生成或临床/标本专业诊断。

## 好作品

作品入口为根目录 `SKILL.md`，围绕 2 个零强制外部依赖（纯 Python 标准库，可选 `PIL.Image` 获取更丰富图像元数据与像素解码自检）的确定性脚本构建完整闭环。所有脚本首行禁用字节码（`sys.dont_write_bytecode = True`），通过 `PYTHONDONTWRITEBYTECODE=1 python3 -B` 运行：

1. **`scripts/intake_figure_case.py`（确定性案例盘点、资产校验与字面原表抽取）**
   - 安全遍历 `/input`（绝不跟随符号链接），读取 `/input/case.json`、`/input/task.md`、`organizer-supplied-scope.json`（与 `case.json["organizer_supplied_scope"]` 自动合并核对）及 `material.json`。
   - 对 `required_actual_image_files`（及 `/input` 下其余图像文件）逐一核验存在性、SHA-256、图像格式、宽高像素、色彩模式、DPI 与像素解码/文件头完整性（无 `PIL` 时自动回退至纯标准库 PNG/JPEG/GIF/BMP/WebP/TIFF/SVG 头解析），并诚实记录 `visual_inspection_performed: false`，提醒 Agent 必须继续实际查看像素。
   - 确定性抽取 `required_literal_source_table_ids` 及 `material.json` 中所有字面表（支持结构化 JSON、HTML `<table>`、Markdown 管道表、无分隔线管道表、TSV、多空格对齐列与纯文本行），逐字保留表头、单位、脚注、数值字面量与 `missing_cells`（明确保留缺失态，绝不转 `0`），同时标记未明示单位的数值列（提醒不能视作无量纲）。
   - 自动按已提供原图清单分离 `supplied_figure_context`（原图对应图注与正文引用）与 `cited_but_unprovided_figures`（仅文字提及而无像素的图），输出 `/app/work/figure_case_digest.json` 与简明执行清单，并支持 `--bootstrap-output` 在任务早期落盘诚实部分骨架。

2. **`scripts/audit_figure_result.py`（终稿契约、覆盖度、数值保真与视觉诚实审计门禁）**
   - 校验精确 `case_id`、完整 `output_contract`（兼容 dict 模板含 `a|b|c` 枚举、键列表与 JSON Schema）、合法 `status` 枚举与零占位符泄漏（同时避免误报合法科学不等式如 `p < 0.05`）。
   - 强制核对每一项 `required_actual_image_files` 与每一项 `required_literal_source_table_ids` 均已在 `/app/output/result.json` 中覆盖，且未遗漏对 `cited_but_unprovided_figures` 缺口的说明。
   - 逐条校验 `claims` 均包含非空 `kind`、`evidence`、`source_id`、`location`，且 `source_id` 精确解析至本次输入真实存在的 `paragraph_id` 或原图/文件路径；拦截对无像素图的视觉/数字化虚构主张。
   - 对比抽取的原表字面数值与 `missing_cells`，拦截原表数值篡改与缺失单元格填 `0`；核验视觉检查诚实披露（原图缺失/损坏时严禁声明 `visual_inspection_performed: true` 或 `status: "answered"`）；并在所给原图与原表均完整覆盖时，警示不要仅因存在 `cited_but_unprovided_figures` 而把 `answered` 误降级为 `partial`。

配套文本资源包括：
- `references/figure-reading-protocol.md`：坐标轴分类与像素标定方程、不确定度传播、误差线/显著性/比例尺读取细则与自查清单；
- `examples/minimal-call.md`：合成端到端 CLI 调用与输出结构示意（明确标为合成示例，不含官方答案）；
- `tests/test_figure_reading_toolkit.py`：纯标准库自包含单元测试与端到端回归套件；
- `GITHUB_URL.txt`：保留原仓库公开路径指向。

## 好效果

本地已完成自动化工程回归测试与提交包合规预检：
- 运行 `PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_figure_reading_toolkit.py`，在完全合成的测试夹具（含临时目录动态生成的真实 PNG、模拟 `organizer_supplied_scope`、`material.json` 字面原表与缺失单元格、无像素图注）上验证了：
  - 正常完整解析且存在无像素图注时，`intake_figure_case.py` 与 `audit_figure_result.py --strict` 以 `status="answered"` 零错误零警告通过；
  - 缺失必做原表 ID、篡改原表字面数值、把原表缺失单元格填 `0`、`claims` 中 `source_id` 锚点无法解析、模板占位符泄漏、对无像素图虚构视觉观测、以及所给对象完整却因无像素图误标 `partial` 等缺陷均被门禁准确拦截；
  - 必做原图缺失、损坏或 SHA-256 不匹配时，诚实报告 `partial`/`input_error` 且 `visual_inspection_performed=false` 可合法通过，虚报视觉检查或 `answered` 则被严格拦截。
- 运行 `preflight_pkg.py` 确认纯 UTF-8 文本合规、无二进制/符号链接/字节码缓存、YAML frontmatter 与文件规模满足 Harbor 技术规范。

上述验证均基于合成测试集与本地静态/运行自检，不包含组织方固定案例或预制答案，也不报告或推测平台实测准确率、提分幅度或耗时；真实评测效果以 Harbor 平台在固定案例与白板对照上的正式运行结果为准。
