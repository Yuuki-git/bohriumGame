# 好任务

本 Skill 面向已有 Python/matplotlib `make_figure()` 的科研图交付：读取目标文件名、TIFF/PDF/EPS、物理尺寸、分辨率、颜色、压缩、字体、透明度、线宽与文件大小要求，实际导出并重读文件，生成真实 preflight 和运行时合同 result。价值在于区分“设置了参数”“文件实测合格”和“实际看图完整”，避免把三者混为一谈。

不负责新增数据分析、重绘论文结论、伪造正式案例、恢复低清位图细节、R 或其他绘图后端，也不承诺未运行的外部软件兼容。缺输入、字体、解码器或官方合同就如实失败/未评估。

# 好作品

入口 `SKILL.md` 提供合同优先、输入只读、Python 专用、源码审查、实际导出、文件实测、视觉门控及失败降级流程。三参数 `export_artwork.py` 调用平台源函数；配置与路径校验、隔离 worker、标准库文件探测、运行时 result schema 适配、独立图件/manifest 验证和包预检各自分工。`docs/USAGE.md` 说明精确 schema、别名、证据来源及能力边界；合成测试不依赖平台数据。

不提前提供官方合同或结果模板。运行时读取真正 output_contract，显式绑定证据、验证全部必需字段；无合同则输出标为本地 schema 的 partial，而不是编造官方成功。每个检查含 required/measured/pass；所有未知都不能让 all_pass 成真。

# 好效果

已运行临时目录中的合成测试 8/8 通过：配置/文件名安全、真实 output-contract schema enum 与 evidence mapping、源码审查不改输入、TIFF/PDF/EPS 结构探测，以及实际 matplotlib TIFF/PDF/EPS 导出。实测 Pillow 解码 TIFF 并输出预览；PyMuPDF 重读并渲染 PDF；EPS 只通过 PostScript 标头与 BoundingBox 探测，未渲染，因此阅读/兼容检查保持 not-assessable。独立 `verify_artwork.py` 重读 TIFF 并核对 manifest/hash；`verify_package.py` 与工作区包预检均执行于最终文件集。

当前包含 12 个 UTF-8 文本文件，合成测试均在临时目录运行并清理。没有正式平台案例输入或官方 `output_contract`，所以没有声称正式案例已测，也没有伪造统一 `result.json` schema；缺合同与人工查看图稿时，实际报告会保留失败/未评估，`all_pass` 不会谎报通过。
