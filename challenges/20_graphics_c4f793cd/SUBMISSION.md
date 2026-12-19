# SUBMISSION

## 好任务

本 Skill 面向生物实验中原始测量表与实验设计说明已明确、但需避免把技术重复误当独立样本的统计作图任务。输入为 raw.csv 和 design.json；输出包括按设计聚合的每个独立生物样本点、中心值及误差线、配对连线、SVG、600 dpi PNG、英文 caption 和可追溯数值池。它适用于组别、独立个体、技术重复、配对、分析尺度和误差规则均有明确说明的任务。它不推断未知设计、不做显著性检验或 p 值、不插补、不添加伪计数，也不代替正式平台 result.json schema 映射。此任务值得做，因为技术重复数不是生物样本量；处理层级或配对错误会让图、n 和图注相互矛盾。

## 好作品

`SKILL.md` 规定 Harbor 运行时先读真实 case、任务、全体输入与完整 output_contract，再读原设计并显式适配；未知官方字段不臆造。`INTERFACE.md` 定义小型 `s04/v1` 规范化接口、hash 绑定的适配器及字段语义。`stat_core.py` 实现输入验证、技术重复聚合、完整配对剔除、线性/log10 统计、n 与误差及单一可复算数值池。`make_plot.py` 以同一池生成 SVG、600 dpi PNG、英文 caption 和真实运行时 result.json，并保护非空输出目录。`tests/test_pipeline.py` 使用临时合成数据独立验证重复数、配对缺失、log 几何均值、SD/SEM、单位与输出保护。复用时按源 design 映射到接口，使用新空输出目录运行：`PYTHONDONTWRITEBYTECODE=1 python -u -B make_plot.py <raw.csv> <design.json> <输出目录>`。

## 好效果

本地实际检查了 NumPy 2.2.6、SciPy 1.15.3、Matplotlib 3.10.9、Pillow 11.3.0 已安装，未安装依赖。使用合成用例运行统计、作图、hash 绑定适配和 runtime 契约投影测试，14 项测试全部通过；输出保护用例确认既有文件不被覆盖。本地包预检通过，8 个 UTF-8 文本文件，总计不足 100 KB，无错误或警告。另生成并实际查看了一个双条件配对 SEM 合成图：可见全部 4 个独立样本点、2 条配对线、2 组中心和误差线及 n=2 标签；这仅是该样例的有限视觉检查，不代表所有设计/长标签/高密度图均已通过。通用 Nature source validator 报告了其 PDF 与 pdf.fonttype 检查不适用：本题交付合同要求 SVG 和 600-dpi PNG，而非 PDF。没有获得官方 case.json/output_contract 样例，故官方适配与平台评分未知。正式运行仍需逐个检查渲染图与实际平台合同；超出已支持规则或设计不明确时需显式适配或报告阻塞。
