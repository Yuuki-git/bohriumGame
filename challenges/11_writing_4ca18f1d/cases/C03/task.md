# C03 — 挑战案例：来源核查与术语维护

## 公开任务

在多孔材料气体吸附与孔结构表征范围内，基于已提供旧表、证据、来源索引和变更请求维护词库。保留原始版本和稳定 ID；逐项核对孔容对应、重复词形、同一论文的多入口、孔宽边界、拟新增回滞环及全文未取得的影响。对每项请求明确应用、延期或拒绝，并保留前后值和证据链。不得因访问受限编造引文或静默删条。

官方 C03 `input.json` 已下载并核验，确认 maintain 模式和请求主题。但原 glossary、evidence、sources 和 change-requests.json 未包含在本次公开数据集 manifest 中；请求主题不等于具体请求或证据。本包没有执行维护，状态为 `blocked_missing_materials`。

## 期望产物

在 `output/` 下生成 `terms.json`、`pending.json`、`sources.json`、`evidence.json`、`changes.json`、`run-log.json` 和 `summary.md`。当前输出为阻塞模板而非更新后的词库。材料补齐后，changes.json 必须保留原值、新值、稳定 ID、请求 ID、依据和处理状态；无法完成的请求须留存原因。

## 输入和运行限制

精确缺失列表见同目录 `input.json`。只处理平台提供的离线材料，不联网。不能读取的材料与根本未提供的材料分别记录为 `access_failed` 与 `missing`；来源重复需按同一底层文献归并，不重复计数。
