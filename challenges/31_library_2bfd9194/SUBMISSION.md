# Submission — Research-file intake, versioning, and archive audit

## 好任务

科研文件整理的风险在于同名覆盖、漏掉难处理文件、凭文件名猜元数据、以及无法复核版本链。本作品把只读盘点、哈希、字段出处、版本关系与操作核对分开记录；先证明输入清单完整，再决定是否按实际工单执行入库。

## 好作品

`SKILL.md` 规定先读取真实任务和完整 output contract，盘点所有输入且不跟随 symlink/junction。`scripts/inventory.py` 是只读标准库工具：按源相对路径列出目录和普通文件、流式计算 SHA-256、标出完全相同字节的文件组和错误；不移动、重命名、展开或改写源文件。用 `PYTHONDONTWRITEBYTECODE=1 python -u -B scripts/inventory.py --root <明确授权的输入目录>` 运行。`references/intake-ledger.md` 用于记录字段来源、关系证据、授权操作和源/目标复核，不是官方输出 schema。

SHA-256 相同只证明字节一致，不自动授权删除；不同版本只有在行政注记、版本标识或实际内容证据支持时才连接。没有权限、目标冲突、文件不稳定、元数据缺失或解析失败时，保留问题并报告 partial，不宣称全部完成。没有上传云端、访问私人 Zotero 或长久保留的主张。

## 好效果

本地合成夹具测试 9 项通过，另有 2 项目录 symlink 测试因当前 Windows 环境禁止创建 symlink 而跳过；这些测试仅验证代码行为，不含真实案例答案。包预检通过（5 个文本文件，无错误）。未运行官方固定案例或基线比较，因此不主张质量/效率提升、备份成功或平台得分。官方效果由平台对照测试。未授权 GitHub 推送，不创建公开链接。
