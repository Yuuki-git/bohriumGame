# 输出要求

每个案例输出到独立目录，不覆盖原始材料。推荐 JSON，文件使用 UTF-8；CSV/XLSX 替代格式需保留同等字段和关联关系。

| 文件 | 内容 |
|---|---|
| terms.json | library_version 与 terms；每条含 term_id、zh、en、subfield、definition、usage_boundary、aliases、evidence_ids、status、status_reason |
| pending.json | terms；字段同上，status=pending，说明缺什么证据或存在什么冲突 |
| sources.json | sources；文献信息、稳定 source_id/work_id、语言、链接、实际阅读范围及有限原文 excerpts |
| evidence.json | evidence；evidence_id、term_id、source_id、excerpt_id、quote、locator、support_type、concept_note |
| changes.json | changes；新增、修改、合并或转待补证的前后变化、理由与证据；建新表可为空 |
| run-log.json | 实际模型、工具、模式、网络使用、开始结束时间、人工改动与已知限制 |
| summary.md | 完成情况、收录及待补证数量、关键修订、未完成部分 |

`status=collected` 表示整理者收录，`pending` 表示需补证。source.excerpts 的每项包含 excerpt_id、quote、locator。support_type 为 term_usage / definition / bilingual_mapping。不要把编者转述放入 quote。若只读摘要或关键词，准确写明该范围。

旧表的 term_id 尽量保留。合并要记录旧 ID 的去向，修正要保存 before 和 after。原始输出存 raw/；人工修订写明 actor=human。没有待补证或变更也保留空数组文件。

输出模板见 templates/。模板是空白填写结构，不是完整答案。地区信息不是选手额外提交材料。无需提供与任务无关的机器配置、登录信息或凭据。
