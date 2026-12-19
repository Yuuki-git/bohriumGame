# 好任务

面向长表 CSV 电池充放电与循环性能作图。输入是测试记录、明确的 JSON design、真实 case/task/output_contract 及全部 resources；运行接口为 `plot_cycles.py <数据.csv> <要求.json> <输出目录>`。期望输出是运行时 `figure.svg` 和符合真实合同的 `result.json`，而不是预制答案。

同名容量可能是单工步计数、跨工步计数、增量或比容量；formation、技术重复、循环编号、CE 分子分母或 retention 基准的一次误认，就会得到外观正确而科学口径错误的图。此包优先处理这些确定性错误，不推导新机理、不增加 p 值、不插补/拟合/滤波测量，不承诺兼容全部商业仪器私有格式。

# 好作品

- `SKILL.md`：完整运行时材料/合同/resources 读取，证据检查、适配、执行、验证和降级。
- `plot_cycles.py`：规定的三参数接口、实际 matplotlib draw、精确物理图宽、可编辑 SVG、文字/legend 位置及 XML 检查、最终发布保护。
- `_battery.py`：Decimal 算术，显式列名与 step/stage/身份规则，循环/计数器/质量单位/容量/retention/CE 账本、缺失与行守恒。
- `_contract.py`：只读输入清点/哈希、完整实际合同引用、显式字段绑定及 jsonschema 校验、无损 Decimal JSON 序列化。
- `references/CONFIG.md`、`references/CONTRACT.md`：支持字段、逐键原设计证据、运行时适配、局限及未知合同的处理。
- `tests/test_cycles.py`：仅内存/临时合成数据与合成合同，不包含官方输入或答案。

原始 CSV、JSON、task、resources 不修改。独立适配 JSON 必须说明原 design 每个键如何解释，所有规范化 scientific section 有原文来源；不接受静默猜列、换基准、把重复当循环或以合成合同冒充平台。Python 3.10+，依赖 matplotlib 与 jsonschema；不联网安装，不调用 API。支持空输出 mount，拒绝覆盖既有文件。成功只发布 SVG 和真实合同 JSON；失败不造空白科学图或伪合同，代理必须按真实平台合同报告 blocked/partial。

只写本包及测试临时目录；没有修改其他题包或全局设置，没有 Git/Playground 提交。不含 GITHUB_URL.txt，因为此题 has_github_bonus=False。

# 好效果

## 实际自测与修复

工作区没有平台 case、官方 CSV、design.json 或完整统一 output_contract。因此没有官方端到端结果、没有平台分数，也不将自备样例当实际实验数据。

已实际执行合成自测 **38 项，全部通过**。覆盖三参数 CLI；UTF-8/NUL/重复 JSON/重复列/非有限数拦截；列映射和 decimal comma；活性质量与 mAh/Ah/C/比容量单位；单/双容量列与符号；phase/incremental/run counters（含排除 stage 仍提供前一物理计数器）；显式完成标记；工步实例 sum 和禁止多段策略；formation 排除与行守恒；raw/offset/ordinal 编号；指定 retention 基准、零基准、反向 CE 与 fraction；技术重复隔离；缺容量端点和 SVG 缺电压断线；完整输入/resources 清点、哈希变化、输入保护/输出防覆盖、已有空 mount；合同 required 字段不自动填充及远程 schema 拦截；超长标题保持 blocked；以及 case_id provenance 的逐字来源绑定、整数类型保持、缺失/错误 ID 拒绝和必需绑定检查。

早期测试确实失败，已修复合成配置的 metric/origin 不一致、两循环测试错误索引、范围外自动刻度、SVG 元数据位置、合同绑定多余字段、Decimal 序列化及意外源码 NUL。未关闭文字边界或合同检查来放行；NUL 已回归检查，source/AST 均检查。

实际渲染并查看了合成四面板预览。首次预览发现电压面板 legend 遮挡曲线/轴标签，修正为实际测量 legend 高度、放到 data region 上方并加间距校验，再次渲染、逐面板查看，确认此合成例 legend、曲线、标题、单位、80% CE 和 100% retention 与算术账本一致。预览是临时合成图，不在提交包。自动脚本仍诚实保留 `visual_review=not_performed_by_script`，不会把开发时一次目视检查冒充每个未来案例的人工验收。

本地最终包预检使用 `_tools/preflight_pkg.py <本包> --no-github`，包括重跑全部合成测试、AST/UTF-8/尺寸/禁用文件/字节码检查。实际结果 `ok=true`、**8 个文件、114,332 字节、0 errors、0 warnings**；不含预制 figure/result、图片、日志、pycache、pyc 或 symlink。

另运行了通用期刊 figure source audit：其报告 4 FAIL / 2 WARN，原因是该静态规则要求固定 publication 字体、PDF fonttype/PDF/raster 导出、静态尺寸及 raster DPI，而本题必须按 design 动态字体/宽度、只发布 SVG + 合同 JSON。没有为取悦此不同用途的审计而擅自添加交付物，也不声称通过了通用 Nature 投稿 bundle 审计；本包对实际字体存在/字形、动态 SVG 宽度和 renderer 位置另做确定性校验，使用三个颜色的 all-pairs palette validator 已通过。

## 已知边界

Generic binder 仅支持实际 case 内联对象 JSON Schema、exact figure/result 文件名及明确 JSON Pointer 字段绑定；其他真实合同形式应在运行时小范围适配，不假造官方 schema。输入限定 UTF-8 文本、所列单位与计数器、最多三 series 共享明确活性质量、最多六目标 cycle。未证明 step/stage/重复身份、缺资源/工具/字体、无法拟合指定宽度、不同 cell 质量或专有格式等保持 partial/blocked。未对所有仪器、全部字体、全部目标宽度/拥挤布局或官方案例完成验收。

本包实际读真实 `case_id` 并保留其字符串/整数类型；缺失、报告冲突或结果 schema 未显式绑定实际 ID 时会阻塞。对应 case_id 回归已包含在上述38项中。本说明不能代替这些执行结果。
