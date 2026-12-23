# 好任务

本 Skill 面向 S06“科研绘图·规范导出与文件检查”任务：给定期刊技术要求配置文件（12 字段 `<要求.json>`）以及提供 `make_figure()`（返回 `matplotlib.figure.Figure`）的 Python 作图脚本，自动导出符合规范的 `TIFF`、`PDF` 或 `EPS` 图文件，并对磁盘上实际生成的文件逐项重读量测，产出真实准确的预检报告 `preflight.json`（含 `file`、各项 `required`/`measured`/`pass` 与总开关 `all_pass`）及 `result.json`。

科研绘图在投稿系统技术预检中常因物理栏宽不符、缩至单栏后坐标轴标题或图例裁边、网格线/误差棒/刻度线宽不足、半透明区域未白底拼合、PDF 出现 Type 3 位图字体或未按要求转曲、嵌入热图有效分辨率不足、TIFF 色彩空间或无损压缩不符而被退回。本任务把“不改科学数据的自动合规导出”与“脱离导出设置的真实文件实测预检”结合，复用价值高。能力边界清晰：不修改输入作图脚本，不增删科学数据，不通过低分辨率渲染后放大伪造高 DPI，也不谎报未通过的指标或未验证的外部软件兼容性。

# 好作品

- `SKILL.md` 与 `docs/USAGE.md`：完整说明标准 3 参数 CLI 调用（`python -X utf8 export_artwork.py <要求.json> <作图脚本.py> <输出目录>`）、12 字段输入契约、`preflight.json` 实测结构、自动修复步骤与失败诚实上报规则。
- `export_artwork.py`（包根目录主入口）：采用标准 `importlib` 加载作图脚本（不使用会破坏容器依赖路径的 `-I` 隔离模式，不触发 `if __name__ == '__main__'`，允许脚本在 import 时修改 `plt.rcParams`），串联修复导出、真实文件预检与 `preflight.json` / `result.json` 原子写出，支持已存在或非空输出目录且不残留临时文件。
- `artwork_common.py`：解析官方 12 字段规范（`width_mm` + `max_height_mm`、`transparency_allowed`、`fonts: "embed"|"outline"|null`、`min_line_width_pt`、`max_file_size_mb` 等）并兼容常见别名与安全文件名校验。
- `artwork_remediate.py`：执行全部合规导出修复——
  1. 强制重置作图脚本可能污染的 `savefig.bbox='tight'`、`pdf.fonttype=3`、`ps.fonttype=3`、`text.usetex` 等 `rcParams`，保证导出物理宽度严格匹配 `width_mm`（`±0.5 mm`）且纵横比受 `max_height_mm` 约束；
  2. 缩窄至单栏时按阻尼比例温和缩放字号（同步更新 `tick_params`）并执行三级防裁边重排（`tight_layout` → `constrained` → 保持 `figsize` 不变的仿射轴框内收与超宽单文本微缩），确保标题、坐标轴标签、刻度、颜色条与外置图例均无裁切；
  3. 对曲线、边框、主次刻度线与误差棒帽（含 `markeredgewidth`）、柱状图边框、等高线、图例框、注释箭头及填充线统一提升正线宽至 `>= min_line_width_pt`（含 float32 舍入余量与渲染器二级兜底）；
  4. 当 `transparency_allowed` 为 `false` 时，对矢量 PDF/EPS 按 `c_out = alpha * c + (1 - alpha) * 1.0` 对所有半透明图元、图例框、热图/颜色条色表进行白底等效拼合，并在 PDF 渲染层消除残留 `/CA < 1` ExtGState 与 `/SMask`；TIFF 直接按目标 `dpi` 原生渲染并白底合成后导出无 Alpha 的 `RGB`/`CMYK`/`Grayscale` 及 `LZW`；
  5. PDF/EPS 的 `fonts="embed"` 强制 TrueType（Type 42 / Type 0）嵌入；`fonts="outline"` 通过挂钩 `RendererPdf`/`RendererPS` 的 `draw_text`/`draw_mathtext` 调用 Matplotlib `TextToPath` 输出纯矢量填充路径，实现零字体、零可提取文字、数学公式与旋转标签位置零漂移且低内存占用；
  6. PDF/EPS 内嵌 `AxesImage`（如 `imshow(interpolation='none')`）自动切换为 `'nearest'` 并开启 `resample`，以略高于目标 `dpi` 的采样率导出，确保嵌入位图有效分辨率达标。
- `artwork_preflight.py`、`file_probe.py`、`verify_artwork.py`：关闭图形对象后独立读取磁盘文件字节实测——TIFF 用 Pillow 解码全像素与 IFD 标签（分辨率、像素数、色彩模式、Tag 259 压缩、Alpha 通道）；PDF 用 PyMuPDF + pypdf 实测 MediaBox、单页可渲染性、字体程序嵌入与 Type 3 排错、文本提取、描边路径最小线宽、嵌入位图有效 DPI 及全对象 ExtGState/SMask 透明度扫描；EPS 解析 DSC/`HiResBoundingBox`、字体定义与算子、`setlinewidth`、嵌入图像有效 DPI 与透明度算子。

# 好效果

1. **官方公开 v2 样例实测**（使用 `fig_example.py` 与官方两份要求运行 `export_artwork.py` 至临时目录，并渲染 PNG 人工目检画面完整性）：
   - `要求_示例A.json`（`Figure2.tif`，TIFF/RGB/600 dpi/LZW/85 mm）：退出码 `0`，实测 `format="TIFF"`、`width_mm=85.01`、`height_mm=55.8`（`<= 230`）、`dpi=600`、`color_mode="RGB"`、`compression="LZW"`、`transparency="none"`、`file_size_mb=0.2889`（`<= 20`），`all_pass: true`，画布外文字数为 `0`，目检曲线、半透明误差带白底拼合、图例与数学上标 `mAh g⁻¹` 完整清晰。
   - `要求_示例B.json`（`Fig2.pdf`，PDF/89 mm/embed/0.5 pt/无透明）：退出码 `0`，实测 `format="PDF"`、`width_mm=89.0`、`height_mm=58.41`（`<= 240`）、`fonts="TrueType"`、`min_line_width_pt=0.505`（`>= 0.5`）、`transparency="none"`、`file_size_mb=0.0215`（`<= 5`），`all_pass: true`，画布外文字数为 `0`，目检文字与虚线网格完整清晰。
2. **本地合成与边界压测**：
   - 运行 `tests/test_file_probes.py`（1 项）与 `tests/test_synthetic.py`（8 项）全部通过：覆盖 TIFF（RGB 600 dpi LZW、CMYK 300 dpi、Grayscale 600 dpi LZW）、PDF 嵌入字体（含 import 时篡改 `savefig.bbox='tight'`/`pdf.fonttype=3`/`image.composite_image=False`、`fill_between` 半透明、0.3 pt 细线/误差棒/柱框/次刻度、含 NaN 的 `imshow(interpolation='none')` 热图与颜色条、数学公式）、PDF 文字转曲 `outline`（实测 0 字体、0 可提取文字、非空白渲染）、EPS 嵌入字体与文字转曲双模式，以及不可达 `max_file_size_mb: 0.0001` 负向诚实性测试（如实报告 `file_size_mb.pass=false` 与 `all_pass=false`）。
   - 额外完成 2×2 多子图压测（`suptitle` + `twinx` 双纵轴 + `contour`/`contourf` + `imshow` 含 NaN + `pcolormesh` + 外置图例 `bbox_to_anchor` + `mathtext.fontset='cm'`），PDF `outline`（180 mm / 0.6 pt）、PDF `embed`（85 mm / 0.7 pt）、EPS `outline`（175 mm / 0.5 pt）与 TIFF CMYK 高度截断（85 mm / `max_height_mm=55`）全部 `all_pass: true` 且渲染图无裁边。
   - 通过 `verify_package.py` 与 `_tools/preflight_pkg.py --no-github` 检查，纯 UTF-8 文本包、零 `__pycache__`。
3. **已知限制**：
   - 以上验证均在本地公开样例与合成测试上完成，不代表平台隐藏评测集分数；
   - 若作图脚本依赖容器未安装的专有商业字体或设置了低于无损压缩物理极限的文件大小上限，脚本会如实输出不通过结果而非造假；EPS 未依赖外部 Ghostscript，视觉渲染验证在 PDF/TIFF 下由 PyMuPDF/Pillow 完成。
