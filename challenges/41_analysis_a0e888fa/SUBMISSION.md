# Submission — Workorder-bound data cleaning and QC audit

## 好任务

公开表格转录中可能有存储或编码错误，但异常值也可能是有效观测；若清洗依赖直觉，会把猜测混进数据。本 Skill 将清洗严格绑定到实际字典、每指标单位/QC 规则和明确 workorder，保留原值、逐单元修改依据和最终核对记录。

## 好作品

运行时读取实际 case/task、全部转录表、数据字典、metric-specific 规则、workorder 和完整 output contract。按表格/行 ID 逐项盘点；只执行文档明确授权的编码/单位/质量控制操作，原始值另存，输出到新文件。缺失、无效、超限和解析歧义分开处理；按命令 flag/retain/exclude，禁止自行插补。题目具体修订将数据指向发表的 aggregate tables 而非 raw experiments，因此不根据转录表推断人群分布、样本量或统计量，也不假设存在 `quality-gold.md`。`references/cleaning-ledger.md` 是工作底稿，不是官方 schema。

## 好效果

本地只进行了规则与输出边界的结构检查，没有真实 case 文件或平台运行，因此不声称清洗准确率、统计结论、质量金标准比较、效率提升或平台分数。官方效果由实际固定案例测量。未授权 GitHub 推送，不创建公开链接。
