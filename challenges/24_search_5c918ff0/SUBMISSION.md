# Submission — bounded federated literature search

## 好任务

多库检索的关键不只是拼接结果，而是把研究问题、各源查询、返回字段、身份判定、冲突和覆盖缺口串成可审计链路。本作品针对有限且有授权的来源情境设计；它不把本地快照说成实时远端覆盖，也不推断全球新颖性、最新性、全文内容或撤稿状态。

## 好作品

`SKILL.md` 指导 Agent 先运行 `scripts/intake_federated_case.py` 对 `/input` 原始响应计算 SHA-256、提取 `case_id` 与完整官方 `output_contract` 并生成保守的精确 DOI 重复组与人工复核候选，再按源计划查询（`scripts/query_plan.py`，不发网络请求）、映射字段、保守去重并保留逐字段来源和冲突，终稿前使用 `scripts/check_contract.py` 核验合并记录与契约。字段映射和本地接口说明见 `references/local-interface.md`。无官方 `output_contract` 时，本包明确标记本地接口为非官方。

仅当实际输入包含明确授权的来源响应或案例资料时，才可按授权使用；本次本地检查未发现本题专属离线案例/数据包，因此没有预置真实结果或所谓官方 expected result。也不跨题包复用资料。

## 好效果

尚未在官方三个案例、指定运行环境或固定基线下执行；没有可报告的质量/效率增益数据。实现层面的可验证能力是纯标准库查询计划校验（`scripts/query_plan.py`）、合并记录与官方契约核验（`scripts/check_contract.py`：来源哈希、逐字段依据、冲突保留、仅规范化 DOI 精确匹配允许自动合并、占位符泄漏拦截）以及全合成测试（`tests/test_federated_search.py`）。测试数据均显式为 synthetic，不能证明真实检索召回改善。题面公开的原 16 项评分维度保持不变；公开仓库链接已记录在根目录 `GITHUB_URL.txt`（指向 `challenges/24_search_5c918ff0` 与 `SKILL.md`）。
