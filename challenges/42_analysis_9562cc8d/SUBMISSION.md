# Submission — Evidence-aligned scientific data visualization

## 好任务

科研图稿不只是视觉排版：图型、分母、单位、统计汇总、误差线、色标或坐标变换错误，都可能改变实际结论。本 Skill 把图表设计、视觉编码、标注、导出和检查绑回原始数据与分析记录，确保可读性提升不会超出证据。

## 好作品

运行时先通过零外部依赖的标准库脚本 `scripts/profile_plot_data.py` 读取并盘点真实 `/input`（含 SHA-256、完整 `output_contract` 与 `case_id` 提取，CSV/TSV/XLSX/JSON/只读 SQLite 数据表行数、缺失/哨兵值、重复行与正负范围画像，并早落盘诚实 partial 检查点）。先明确图稿回答的问题和观察单位，选择与问题/数据结构匹配的图型；再将每个坐标、颜色、标记、统计注释和图注映射到数据字段或可重算公式。缺失值和聚合数据口径遵从任务，不自行推断。输出绘图源代码和指定图件后，运行 `scripts/audit_chart_artifact.py --strict` 独立重读验证导出的 PNG/SVG/PDF（头校验、尺寸、DPI、SVG XML 图元与缺字检查）、排查双 y 轴/彩虹色表、核验输入不可变性与契约零占位符泄漏，并在实际目标尺寸检查可读性、字体、碰撞、坐标与值一致性。`references/visualization-ledger.md` 是核对表，不是官方 schema。

目标为科研图稿时，严格遵从明确指定且授权的 Python/R 后端、期刊物理尺寸、格式、dpi、字体、线宽与图注规则；无需增加新图型或新分析。实际图是否生成与是否人工查看，须在运行时分别如实报告。

## 好效果

本包提供可复用的制图与验证方法及两枚纯标准库确定性脚本（`scripts/profile_plot_data.py`、`scripts/audit_chart_artifact.py`），未运行官方固定案例、绘图对照或 A/B 评测，不声称图件正确率、时间节约或平台得分。该 Skill 不含案例数据或预制答案。官方效果由固定案例实测。本地已执行结构检查与合成单元测试。
