# 好任务

本 Skill 面向“曲线图片的数据恢复与可编辑重绘”（S05）：给定二维折线图或竖棒图的 PNG/JPG 图片及配套 `meta.json`（含坐标轴类型、范围/刻度、轴名称及系列名称与颜色），从像素中估读可辨认的数据表 `data.csv`（固定表头 `series,x,y`），并重绘文字可编辑、数据对象为真实矢量图元的 `figure.svg` 与 `result.json`。

该任务适用于历史论文或档案中遗失源数据表、仅剩栅格图但需二次编辑坐标轴、配色或字体的场景。能力边界明确：输出是对图像像素的估读而非找回原始实验测量记录；严禁将原 PNG/JPG 位图直接嵌入 SVG 冒充矢量重绘；不扩展到自然照片、散点图、水平/堆叠棒或凭空编造刻度与遮挡数据。

# 好作品

- `SKILL.md`：提供端到端 3 参数执行流程（`digitize.py <图片> <meta.json> <输出目录>`）、结果核验、必要时的显式覆盖适配与降级策略。
- `digitize.py`：核心引擎同时支持两种元数据输入：
  1. **直接解析常规 `meta.json`**（无需自创 `schema`、`provenance` 或像素 `plot` ROI）：兼容常见字段别名（`chart_type`/`plot_type`/`type`/`kind`、嵌套或扁平 `x_axis`/`y_axis`/`xlim`/`ylim`/`x_min`/`x_max`、`series`/`curves`/`datasets`/`traces`/`legend`、十六进制/RGB/matplotlib 与 CSS 命名颜色），忽略额外未知键并记录于 `ignored_keys`；未提供 `plot` ROI 时自动检测 4 边框箱式坐标轴与 2 边框 L 形开放坐标轴（避开浅色网格线与 JPEG 压缩噪声），并在命名颜色与实际调色板存在偏差时对图内主色簇进行 1 对 1 色相校准；纵轴支持线性、对数（`log10`）及坐标框高度比例（`height`/`relative`/`box_height_ratio`）。
  2. **显式 `digitize-input/1` 覆盖模式**（见 `ADAPTER.md`）：遇到无边框图或图内图例压线等特殊情况时，可显式提供像素 ROI、刻度锚点和 `exclusions` 排除框重新运行。
- 输出安全与完整性：允许已存在或非空 `<输出目录>`，仅覆盖自身生成的 `data.csv`、`figure.svg`、`preview.png`、`result.json`，绝不改动输入文件；`figure.svg` 通过 `svg.fonttype='none'` 导出真正可编辑 `<text>` 与真实 `<path>`/`<rect>` 矢量对象，零 `<image>` 嵌入；保留 `output_contract`（若存在）并在全部结构与数据检查通过时返回 `status: "completed"`、`case_status: "completed"`、`parse_status: "ok"` 与退出码 `0`。

# 好效果

在临时目录（`tempfile.TemporaryDirectory()`）上运行了全部合成单元测试（涵盖纯像素合成图与 matplotlib 生成的真实 PNG/JPG 折线图与竖棒图）：
- 覆盖直接解析无 `schema`、无 `plot` ROI 的 4 边框箱式双曲线 PNG（含浅灰虚线网格、未知额外字段、同目录 `case.json` 的 `output_contract` 保留）、2 边框 L 形开放轴 JPEG（`quality=88` 与 `"blue"`/`"red"` 命名颜色映射到 `tab:blue`/`tab:red`）、`log10` 对数纵轴、坐标框高度比例纵轴、双系列分组竖棒图，以及非空输出目录保留无关文件与全部既有 `digitize-input/1` 回归测试。
- 实测各合成用例均以 `rc=0` 完成，`data.csv` 按 `series,x,y` 升序输出且数值误差控制在像素标定容差内，`figure.svg` 可解析、包含原生 `<text>` 与矢量对象且无 `<image>` 标签。
- 局限性：以上均为本地合成测试，不代表未见官方评测集的基准分数；对于无坐标轴边框且无浅灰背景面板的极简图表、强烈抗锯齿重叠曲线或图内大型图例直接遮挡折线的情况，仍需查看 `preview.png` 后补充显式 `plot` 或 `exclusions` 覆盖。
