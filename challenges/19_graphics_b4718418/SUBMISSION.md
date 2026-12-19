# Submission — Challenge b4718418, S03

## 好任务

本包处理多样品、多通道 16 位多页灰度 TIFF 荧光显微图的来源核验、跨样品共享显示范围、指定伪彩和 merge、按物理像素尺寸计算比例尺，并排为完整视野组图。预期运行输出 SVG（位图图像与可编辑文字）、PDF、300 dpi PNG、图像事实记录及实际运行时 result.json。输入应给出明确的样品/通道/页映射、显示和合成规则、物理 X/Y 尺寸及比例尺规则。重要性在于通道错配、不一致调窗、像素单位错误会直接影响跨图比较。

不处理分割、计数、诊断、重绘、配准、投影、去噪或未获授权的局部增强；不猜未知通道、物理单位、官方字段或缩放值。实际 OME Z/T 栈、外置 OME UUID、打包 RGB 等超出当前实现范围时，明确要求基于真实材料扩展或阻塞。

## 好作品

入口 `SKILL.md` 强制 Agent 先逐项读取实际 case/task/resources/output_contract，再把真实 figure/sidecar/OME 映射到明确定义为本地接口的 `local-fluorescence-v1`；该名称不是官方 schema。`INPUT_INTERFACE.md` 固定字段、单位、公式、边界和适配步骤。`make_figure.py` 实现两目录 CLI、拒绝旧产物覆盖、早期真实状态记录、输出和源哈希；`imaging.py` 用 Pillow 读取实际 TIFF 页并对照 OME/sidecar、通道与 uint16 标签，执行共享范围与浮点伪彩合成。Runtime Agent 需要时在输出目录提供自身编写的 schema adapter，核心调用它对真实 output_contract 校验并写出契约 result.json，同时独立核对 adapter 声明的 CASE_ID_PATH 与真实 case_id 完全一致；无 adapter 时核心仍写实际 result.json，但明确标为本地/非官方格式。核心不把本地状态/字段冒称官方，也不会因没有公开案例而无条件阻塞。

面板按输入指定行列顺序排列，图像保留完整视野及像素纵横比，不拉伸图像、不裁切；scale-bar 用物理 X pixel size 计算原图像素长度，保留小数并以矢量对象绘制。来源文件哈希、映射锚点、实际像素摘要、位深、单位换算、共享显示范围、裁切比例、面板几何、比例尺端点、版本和逐项验证写进 runtime 记录。调用、Python 版本和依赖范围见 INPUT_INTERFACE.md。

## 好效果

本地执行了 35 项独立合成测试，所有 TIFF、sidecar、导出图与运行时文件仅存于工作区 `_scratch/` 下的临时目录，测试结束自动删除。测试覆盖实际 Pillow 多页 uint16 TIFF、每样品反序页映射、像素单位转换、OME 默认及显式 IFD 通道映射、OME/sidecar 冲突、共享直方图百分位及 NumPy oracle、合成公式与像素值、SVG 中每格嵌入的原分辨率位图逐像素校验和可选中文字、PDF 导出、PNG 300 dpi、各向异性物理像素下比例尺长度、保纵横比、缺失/错误映射阻塞、契约 adapter 测试及实际两参数 CLI。

35 项测试全部通过；另对包外合成 PNG 作了实际目视检查，确认样品行/通道列标签、合成色、完整边界、图像纵横比及比例尺有无明显布局问题（不代表对真实样品或官方案例的目视验证）。本地只运行了题包自备合成数据，**未运行官方案例、未取得公开案例、未运行平台 Harbor verifier，也未验证官方 output_contract**。因此没有官方得分或效果保证。脚本可测边界检查不能代替人眼检查：核心将 `visual_review` 如实记为 `not_performed`，真实运行 Agent 仍需查看 PNG/PDF 面板并按实际 schema 记录结果。环境测试版本 Python 3.10.8、numpy 2.2.6、Pillow 11.3.0、matplotlib 3.10.9；未安装 tifffile，亦未测试压缩 codec 的广泛兼容性。运行产物、二进制图像和预制 result 均未进入提交包。
