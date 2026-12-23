# Submission — Challenge b4718418, S03

## 好任务

本包面向科研论文中的多样品、多通道 16 位多页灰度 TIFF 荧光显微组图与比例尺自动排版任务。给定包含成品图宽（`8.3 cm` 单栏或 `17.1 cm` 双栏）和样品列表的 `figure.json`，以及每个样品的 OME-TIFF 或普通 TIFF + 同名 JSON 元数据，脚本自动完成元数据解析与单位换算、跨样品通道名对齐与按发射波长升序排布、跨样品统一线性灰度显示范围、色盲友好伪彩合成（`<490 nm` 蓝、`490–560 nm` 绿、`560–640 nm` 品红、`≥640 nm` 灰白）以及按各样品物理像素尺寸独立绘制比例尺，输出可直接投稿的 `figure.svg`（可编辑文字 + 原分辨率嵌入位图 + 标准 `gid`）、`figure.pdf`、300 dpi `figure.png` 与 `figure_info.json`。

该任务解决了科研绘图中常见且易被审稿人质疑的图像规范问题（跨样品对比度不一致、不同物镜共用比例尺、红绿配色不友好、比例尺描边误差、非等比拉伸或视野裁切）。本包明确不执行细胞分割、计数、病理诊断、Z/T 投影、裁切拉伸或生图重绘。

## 好作品

包内采用精简双模块架构，根目录仅包含入口 `SKILL.md`、`SUBMISSION.md`、直接可运行的 `make_figure.py`、辅助模块 `imaging.py` 及合成测试 `tests/test_core.py`，完全不依赖 `tifffile` 和 `scikit-image`，仅使用预装的 `PIL.Image`、`numpy`、`matplotlib` 与 Python 标准库：

- `imaging.py`：以 `PIL.Image` + `seek(i)` 逐页读取 16 位多页灰度 TIFF（兼容小端 `I;16`/`I;16L` 与大端 `I;16B`）；优先从 tag `270` 解析 OME-XML（自动处理命名空间、`&#181;` 实体、省略 `PhysicalSizeXUnit` 默认 `µm`、省略 `SignificantBits` 默认 `16` 及显式 `TiffData` 映射），非 OME 描述（如 ImageJ 字符串）时自动回退至去掉 `.ome`/`.tif` 后缀的同名 `.json` 并执行大小写不敏感解析；跨样品按通道名对齐并按发射波长升序排序；以全样品合并像素计算共享线性 `[display_min, display_max]`（确保 `display_min <= 中位数`、`display_max >= 99 百分位`）；按四段发射波长映射蓝/绿/品红/灰白并线性叠加合成；为每个样品挑选占图宽 `8%–40%` 的 `1/2/5 × 10^n` 整数比例尺（自动格式化为 `µm` 或 `nm`）。
- `make_figure.py`：提供标准两参数命令行 `python -X utf8 make_figure.py <输入目录> <输出目录>`。基于 Matplotlib 实际文字渲染器量测标签尺寸，在精确成品图宽（`bbox_inches=None`）下自动排版，确保所有文字位于 `6–8 pt`、零重叠零越界、各样品按自身原始像素宽高比完整呈现；通过 `image.composite_image = False` 与 `set_resample(False)` 在 SVG 与 PDF 中无损保留原图像素分辨率；使用无描边填充 `Rectangle(..., linewidth=0, edgecolor='none')` 绘制比例尺以避免线端/描边长度膨胀；精确写入全部必填 `gid`（`img-<i>-<k>`、`merge-<i>`、`chlabel-<k>`、`chlabel-merge`、`name-<i>`、`scalebar-<i>`、`scalelabel-<i>`，单通道时不输出合成列）并原子写出全部 4 个结果文件（安全保留非空输出目录中的其他既有文件）。

## 好效果

已分别在官方公开示例数据与独立合成测试集上完成完整实测验证：

1. **官方公开示例（`输入/示例/`：`ctrl.ome.tif` + `sirna.tif` + `sirna.json` + `figure.json`，`17.1 cm`）**：
   - 执行 `python -X utf8 -u -B make_figure.py` 正常退出（`rc=0`），生成 `figure.svg`、`figure.pdf`、`figure.png`（`2019×1015 px`、300 dpi）与 `figure_info.json`（两样品均准确记录 `pixel_size_um=0.108`、`bit_depth=12`，共享范围 `DAPI [81, 1709]`、`Alexa Fluor 488 [81, 1998]`、`Alexa Fluor 568 [81, 1692]`，均满足 `display_min <= 中位数` 且 `display_max >= p99`）。
   - SVG 实测宽度 `17.1000 cm`（误差 `0.0000 cm`），全部 18 个必填 `gid` 齐全，全部 8 幅嵌入位图在 SVG 与 PDF 中均为完整 `512×512` 原始分辨率、宽高比误差 `0.0000%`、单通道灰度与蓝/绿/品红合成图逐像素与 `figure_info.json` 线性 LUT 完全一致；两样品比例尺均为 `10 µm`（占图宽 `18.08%`，可见长度误差 `0.00011%`，无描边）；全部可编辑 `<text>` 字号位于 `6.8–7.5 pt`。并已对生成的 `figure.png` 进行目视核查，背景干净、siRNA 敲低差异与三通道合成清晰无重叠。
2. **独立合成测试（`PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_core.py`）**：
   - 覆盖 6 组综合场景：OME-XML（`&#181;`）与大小写混写伴随 JSON（`nm` 单位、省略位深）混排+跨样品页序错乱+异尺寸（`240×320` 与 `512×512`）+非空输出目录安全覆写；单通道 `8.3 cm`（验证无 `merge-*` / `chlabel-merge`）；4 通道（含 `≥640 nm` 灰白通道）× 4 样品异纵横比在 `8.3 cm` 与 `17.1 cm` 下的无重叠排版与像素核验；`nm`/`µm` 比例尺边界、显式 `TiffData` 换页映射与大端 `I;16B` TIFF 读取；波长边界与稀疏/平坦极端图像显示范围退化保护；跨工作目录 CLI 调用验证。全部通过。

限制说明：仅支持 Pillow 可解码的 2D 多页 16 位灰度 TIFF（不含高维 Z/T 栈投影或未安装解码器的专有压缩 TIFF）；本地未运行平台隐藏评测用例，仅验证了官方公开示例与上述合成边界用例。包内仅含纯 UTF-8 文本文件，无二进制文件或 `__pycache__`。
