# 好任务

本 Skill 面向“规范导出与文件检查”（S06）：读取技术要求配置（`req.json`）与提供 `make_figure()` 的 Python/matplotlib 作图脚本（`plot.py`），按规范导出指定名称和格式的科研图稿（TIFF、PDF 或 EPS），并对磁盘上真实生成的文件逐项实测，产出 `preflight.json`（含各项 `required`/`measured`/`pass` 与总开关 `all_pass`）及 `result.json`。

核心价值在于把“导出参数自动合规修复”与“独立重读真实文件字节核验”结合，解决科研图导出常见的边缘文字裁切、线宽过细、字体未嵌入、透明度冲突、尺寸偏差和色彩空间不符等问题。能力边界明确：不增删科学数据或重绘内容、不修改输入脚本、不插值伪造高分辨率位图细节，也不谎称在未运行的外部软件中验证过兼容。

# 好作品

- `SKILL.md` 与 `docs/USAGE.md`：明确标准 3 参数调用（`export_artwork.py <要求.json> <作图脚本.py> <输出目录>`）、字段别名、自动修复与真实文件预检流程及失败降级规则。
- `artwork_common.py`：兼容常见真实技术要求别名（`file_name`/`format`、`width_mm`/`height_mm`/`width_cm`/`width_in`/`size_mm`/`size`、`dpi`/`min_dpi`、`color_mode`/`colorspace`、`compression`、`font`/`embed_fonts`/`min_font_size_pt`/`vector_text`、`transparency`/`allow_transparency`/`flatten_transparency`、`min_line_width_pt`、`max_file_size_mb`/`max_file_size_bytes`、`preserve_vector`）；遇到额外未知键不再崩溃，而是安全记录于 `ignored_keys`。
- `export_worker.py`：在隔离的 `-I -B` 子进程中调用 `make_figure()`，在不改变科学数据和精确物理尺寸的前提下自动完成：精确画布尺寸、字体族与最小字号修正、TrueType（Type 42）嵌入配置、正线宽下限提升、保留矢量的透明色合成扁平化、PDF/EPS 灰度转换、TIFF 的 RGB/CMYK/Grayscale 及 LZW/DEFLATE/PackBits 导出，以及不改变物理尺寸的边缘防裁切边距调整。
- `export_artwork.py`、`file_probe.py`、`verify_artwork.py`：允许已存在或非空输出目录，临时渲染目录自动清理使输出目录只保留干净交付件；对实际输出文件执行真实读取探测（TIFF 用 Pillow 全帧解码与 IFD 标签、PDF 用 PyMuPDF 渲染/资源流/字体程序提取/矢量路径、EPS 解析 DSC/`HiResBoundingBox`/字体定义/`selectfont`/`setlinewidth`/颜色与矢量算子）。标准 3 参数运行下不再把未传入的 `--contract` 或人工审查项强行注入 `all_pass`，全部真实技术检查通过即返回 `all_pass: true`、`status: "completed"`、`case_status: "completed"`、`parse_status: "ok"` 与退出码 `0`；真实约束不满足时如实返回 `all_pass: false` 与退出码 `2`。

# 好效果

在临时目录（`tempfile.TemporaryDirectory()`）运行了完整合成单元测试（`tests/test_file_probes.py` 与 `tests/test_synthetic.py`）：
- 覆盖标准 3 参数 CLI 导出 TIFF（RGB+DEFLATE、CMYK+LZW，含未知配置键与非空输出目录保护）、PDF（保留矢量、Type 42 字体嵌入、最小字号与线宽自动修复、半透明 `fill_between` 扁平化、紧缩画布边缘防裁切修复）、EPS（厘米尺寸、Grayscale 转换、字体嵌入、去透明与线宽修复），各项均实测通过（`rc=0`、`preflight["all_pass"] == True`、`result.json["case_status"] == "completed"`），并通过 `verify_artwork.py` 独立复核。
- 覆盖负向用例（文件字节超 `max_file_size_bytes` 上限），实测如实返回 `all_pass: false`、`failed_checks: ["file_size"]` 与退出码 `2`。
- 覆盖配置别名与安全文件名校验、合同 Schema 适配及源码静态安全审计；通过 `verify_package.py` 与工作区 `preflight_pkg.py` 检查，零 `__pycache__`。
- 局限性：以上均为本地合成测试，不代表官方测试集基准分数；若要求容器未安装的专有字体、超出无损压缩物理极限的文件大小上限或 PDF/EPS 的 CMYK 印刷分色，脚本会如实报失败而不造假。
