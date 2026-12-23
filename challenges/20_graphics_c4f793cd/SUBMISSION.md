# SUBMISSION — Challenge c4f793cd, S04

## 好任务

本 Skill 面向 S04「科研绘图·生物实验样本计数与误差线」静态直跑评测契约：Harbor 直接执行包根目录 `python -X utf8 make_plot.py <raw.csv> <design.json> <out_dir>`，按 `design.json` 严格区分独立生物学个体（`columns.unit`）与技术重复（`columns.technical`，无技术重复时为 `null`），过滤不在 `groups` 内的组别，执行配对全条件完整性剔除、线性或 `log10` 对数空间聚合与 `SD`/`SEM`/`CI95` 统计，输出矢量图 `figure.svg`、600 dpi `figure.png` 与一致英文图注 `caption.txt`。

## 好作品

包根目录仅保留唯一入口 `make_plot.py`（无 `scripts/` 冗余副本），核心由 `stat_core.py`、`make_plot.py` 与可选兼容模块 `runtime_contract.py` 组成，零 `jsonschema` 硬依赖、无 `scipy` 亦可纯标准库精确计算 Student-t 分位数：

1. **健壮表格读取与统计核（`stat_core.py`）**：
   - 采用纯标准库 `csv.reader` + `utf-8-sig` 读取 `raw.csv`，按去空白后首匹配列索引取值，天然兼容 UTF-8 BOM、重复表头、无关列（如 `plate`）、组名/个体名首尾空白、不齐行、空行、常见缺值标记（`""`/`NA`/`N/A`/`NaN`/`null`/`-`/`ND`/`BLQ`/`inf`）与科学计数法，彻底避免 pandas 二维 `Grouper` 崩溃。
   - 优先完整支持官方 `design.json` 字段（`columns.{group,unit,technical,value}`、`groups`、`paired`、`error_bar`、`scale`、`y_label`、`unit_name`、`width_cm`）：自动剔除 `groups` 外行；非配对个体按 `(group, unit)` 组内唯一计数；配对先做技术重复聚合再按全目标组完整剔除；`log` 口径严格先取 `log10`（非正值剔除、不加伪计数）聚合与统计后再 `10**x` 还原为几何均值与非对称误差端点。
   - 严格生成英文 `caption.txt`：仅出现唯一选用的误差线类型（`SD`/`SEM`/`95% CI` 绝不混提另两种），明确写入生物个体 `unit_name` 与各组 `n`，仅在 `columns.technical` 非空时写明 `technical`，仅在 `scale="log"` 时写明 `geometric`。
2. **精确物理尺寸与零重叠 SVG 布局求解器（`make_plot.py`）**：
   - 强制 `svg.fonttype='none'`（保留原生可编辑 `<text>`）、`Arial` 优先 sans-serif、`axes.unicode_minus=False`、全部文本严格 `6–8 pt`；对数与线性纵轴均输出纯数字/ASCII 科学计数刻度（杜绝 mathtext 上标 `<tspan>` 4.9 pt 越界或脱离坐标轴偏移因子）。
   - 不使用 `bbox_inches='tight'`，确保 `figure.svg` 物理宽度精确等于 `width_cm ± 0.05 cm`、高度 `<= 8.0 cm`，`figure.png` 严格 `600 dpi`。
   - 完整标注每组 `n = <整数>`，并为所有图元设置唯一规范 `gid` 前缀：`pts_*`、`mean_*`、`err_bar_*` 与 `err_cap_*`（对 `ax.errorbar` 的 `barcols` 与 `caplines` 分别赋值）、配对图 `pair_*`。
   - 内置多级确定性布局求解器（结合 Agg 渲染包围盒与跨字体保守 SVG 包围盒双重校验）：依次尝试水平单行、干净词边界换行、严格 AABB 零重叠旋转（含 90° 垂直标签）、自动 y 轴刻度稀疏化与 y 轴标题自适应，在窄画幅多长组名场景下确保「文字零重叠、零出界」。
   - 导出后直接解析磁盘 `figure.svg` XML、600 dpi `figure.png` 与 `caption.txt` 自检，并安全兼容已存在/非空输出目录（保留无关文件，原子替换自有产物）。

## 好效果

本地使用 `PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_pipeline.py` 运行 10 项端到端测试，并内置独立模拟 Harbor 评分器（仅读取输出目录 `figure.svg`、`figure.png`、`caption.txt`，从 SVG `ytick_*` 反演校准纵轴坐标并逐点核对 `pts`/`mean`/`err`/`pair` 数值误差 `< 0.2%`，同时校验 SVG XML 尺寸、Arial 6–8 pt、文本包围盒零重叠零出界及 `caption.txt` 唯一误差线与关键词规则）：

1. 官方 `design.json` 线性非配对 `SEM`（含 UTF-8 BOM、无关列 `plate`、组外行过滤、空白合并、缺值与科学计数法）；
2. 非配对跨组复用个体编号独立计数；
3. 配对 `SD` 缺失任一目标组整只个体剔除及 `pair_*` 校验；
4. `log` + `CI95`（含非正值剔除、几何均值与非对称端点、纯标准库 Student-t 分位数 10 位精度校验）；
5. `columns.technical = null` 不误认技术重复列且图注不误提 `technical`；
6. `width_cm = 8.3` 下 6 个超长组名极限防重叠压测（线性非配对与对数配对双场景均零重叠零出界）；
7. 重复 CSV 表头与跨板重复 `well` 编号安全防崩溃测试；
8. 非空输出目录保护、零方差与 `n = 1` 边界处理及纯标准库 JSON-Schema 校验；
9. 旧版 `s04/v1`、`s04-adapter/v1`、`s04-runtime/v1` 向后兼容验证。

全部测试通过，且 `preflight_pkg.py --no-github` 通过（0 errors、0 warnings、0 `__pycache__`）。
