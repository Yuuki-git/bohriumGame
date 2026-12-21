# Submission — Challenge b4718418, S03

## 好任务

本包面向多样品、多通道 16 位多页灰度 TIFF 荧光显微图的组图与比例尺标注任务，自动完成来源核验、跨样品统一通道显示范围、伪彩上色与多通道 Merge 合成、按物理像素尺寸计算比例尺并输出完整视野组图。运行时输出 `figure.svg`（原分辨率位图 + 可编辑 `<text>` 文字）、`figure.pdf`、300 dpi `figure.png`、`figure_info.json` 与 `result.json`。该任务的核心价值在于杜绝通道错配、跨样品不一致调窗与像素单位换算错误，避免比较结论失真。

不处理细胞计数、图像分割、病理诊断、视野裁切、非等比拉伸、去噪/局部增强或生图模型重绘；不猜测缺失的物理像素尺寸或未知单位；超出当前 2D 多通道范围的 OME Z/T 栈、外部 UUID 引用等会诚实阻塞并输出诊断记录。

## 好作品

入口 `SKILL.md` 按 Topic #108 结构组织适用边界、直接执行/双模式适配、7 步工作流、量化校验与失败降级顺序。`make_figure.py` 实现标准两参数 CLI（`make_figure.py <输入目录> <输出目录>`），同时兼容标准组织方普通 `figure.json`（无需 `local-fluorescence-v1` 或 `provenance` 包装，自动发现多页 16 位 TIFF、OME-XML、同名 `.json` 或 `figure.json` 共享元数据，未知键安全忽略并记录至 `diagnostics.ignored_keys`）、严格 `local-fluorescence-v1`（支持 `format`/`schema` 两种声明）以及可选 `runtime_adapter.py`。支持安全写入已存在/非空的输出目录，不删除无关既有文件，通过临时目录 staging + `os.replace` 原子更新 5 个产物，并在 `result.json` 中完整输出 `status`、`case_status` 与 `parse_status`。

`imaging.py` 负责校验无符号 16 位单通道灰度 TIFF 标签、实际位深上限、多格式物理单位换算（`nm`/`um`/`µm`/`mm`/`cm`/`m`/`pm`/`Å`）、OME-XML/侧车一致性校验、跨样品池化直方图百分位与浮点伪彩 Merge 合成（仅在最终导出量化一次）。所有面板保留完整视野与原始纵横比，比例尺严格按 `scale_bar_um / pixel_size_x_um` 保留小数像素精度并以矢量线段绘制。

## 好效果

本地使用 `PYTHONDONTWRITEBYTECODE=1 python -u -B tests/test_core.py` 运行了 38 项独立合成测试（所有临时 TIFF、侧车与输出位于临时目录，测试结束自动清理），38 项全部通过。覆盖范围包括：多页 uint16 灰度 TIFF 与反序页映射、物理单位换算与未知单位阻塞、OME-XML 默认及显式 IFD 映射、OME/侧车冲突检测、跨样品共享直方图百分位与独立 NumPy oracle 对照、浮点 gamma 与 `add_clip`/`max` 合成、SVG 嵌入式原分辨率位图逐像素 SHA-256 校验与可编辑文字验证、300 dpi PNG、PDF 头检查、各向异性像素下比例尺精度与纵横比保持、普通组织方 `figure.json`（含同名 JSON 侧车 + OME-XML 混合、未知键、非空输出目录、自动发现 TIFF）、`schema: "local-fluorescence-v1"` 别名、以及可选 `runtime_adapter.py` 契约校验。

局限与边界说明：本地仅运行了自备合成样例，未获取官方测试案例或运行平台 Harbor 评测器；核心的几何与像素校验不能替代人工目视检查（`visual_review` 如实记为 `not_performed`）；若遇到非标准压缩 TIFF 编码，会优先尝试已安装的 `tifffile`，未安装且 Pillow 无法解码时诚实阻塞且不联网安装。包内仅含纯 UTF-8 文本文件，无二进制产物或 `__pycache__`。
