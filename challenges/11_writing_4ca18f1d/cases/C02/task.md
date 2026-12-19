# C02 — 进阶案例：从原始材料新建术语表

## 公开任务

在多孔材料气体吸附与孔结构表征范围内，使用官方离线材料中实际提供的原始文献语境建立新表。候选表达、定义、概念边界与证据关联须由材料支持；不得使用已有中英答案表，不以关键词出现代替概念核对。记录实际读取范围和完成覆盖情况，无法确认的条目进入待补证。

官方 C02 `input.json` 已下载并核验，提供领域、子方向、scope 和 offline-only 限制。但它指向的 brief.json、sources.json 和 source-cards 均未包含在本次公开数据集 manifest 中；这些文件和文献内容不能从 scope 推断。当前未执行离线文献建表，状态为 `blocked_missing_materials`。

## 期望产物

在 `output/` 下生成 `terms.json`、`pending.json`、`sources.json`、`evidence.json`、`changes.json`、`run-log.json` 和 `summary.md`。当前同名文件仅为空白阻塞模板，不是术语表。每个正式词条都需要真实文献 ID、实际读过的原文短引、定位和阅读范围。

## 输入和运行限制

精确缺失列表见同目录 `input.json`。本任务仅允许离线处理正式提供的材料，不联网；未提供的来源标记为 `missing`，不能标成 `access_failed`。平台材料补齐后才可运行并生成真实记录。
