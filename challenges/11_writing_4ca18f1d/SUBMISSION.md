# 好任务

本 Skill 聚焦多孔材料气体吸附与孔结构表征领域的中英术语表审查、离线建表和有版本记录的维护，目标使用者是需要整理术语、回看文献证据并持续修订的科研写作者。典型输入应包括明确的子方向和范围、已有术语表（如适用）、授权的文献来源卡或原文摘录、来源索引、变更请求及原始版本信息；期望得到可追溯的正式术语表、待补证表、来源与逐条证据、变更记录、运行记录和摘要。它不做联网检索，不处理未声明领域，不靠主题提示、常识或关键词命中推断词条。

这项工作值得做，因为中英词面相似不保证科学概念一致；稳定 ID、精确边界和可复核的短引文能减少错误沿用和无证据扩表。本次本地工作区已下载并核验官方固定版本的公开数据集清单、C01/C02/C03 case input.json，以及 common task/output/scoring 文件；三个 case input 都与 pinned dataset 逐字节一致，SHA-256 与 public-manifest 匹配。但公开 manifest 实际只包含这六项资源，没有包含它们引用的旧词表、brief、sources.json、source-cards、证据、provenance 或 change-requests。故本包的案例输出仍为明确阻塞的空模板：未伪造词条、引文或运行结果，且目前仍不是完整术语数据成果。

# 好作品

根目录 `SKILL.md` 定义窄领域、contract-first 工作流、C01 审表/C02 离线新建/C03 变更维护的规则、来源去重与证据要求、字段契约、断点状态和复用方式。`cases/C01`、`cases/C02`、`cases/C03` 各含从官方指南范围整理的 `task.md` 与 `input.json`，并提供完整的七种输出文件名；当前输出是明确标记的空模板，不是结果。正式词条字段预留稳定 ID、中英表达、子方向、定义、边界、别名、source/evidence refs、collected 状态与独立 review_status；待补证概念与缺少的案例输入分开记录。`tools/check_package.py` 只执行 UTF-8/文件限额、JSON 结构、字段/来源关联与 manifest 检查，并用内存合成值做自测；它不判断领域概念、翻译正确性或学术质量。

复用时先冻结新的公开任务和 input.json，再逐项清点实际可用输入；仅对真正读取的授权材料生成来源和证据记录。运行时保留平台给出的完整 `output_contract`，并为输入、来源及输出记录真实版本和 SHA-256；对无材料、未读、访问失败和概念不对应作不同标记。只有经过人工概念审查的条目才可标记为 verified。不同来源入口若是同一文献，只保留一条来源实体；source card 与结构化来源记录不重复计数。当前已获取的官方 case input 只是任务配置，不含证据数据；还需补齐各案例 `material-status.json` 列出的材料，才能实际运行和积累术语。

# 好效果

实际核查现已包括官方 pinned dataset 公共 manifest 与其六个 listed resources 的 SHA-256 校验，以及 C01/C02/C03 官方输入配置和公共任务/输出/评分说明读取。校验确认 case inputs 完整，但 public manifest 未列出它们引用的实质案例材料，因此没有执行术语抽取、概念核验、来源卡阅读、C01/C02/C03 案例运行或 M01 术语积累，也没有增益对照。包内 `terms.json`、`sources.json`、`evidence.json` 均为空，case output 明确阻塞；这不是术语成果，也不声称达到条目数或质量/效率提升。

已执行的本地验证覆盖结构、字段关联、UTF-8 文本、文件数/大小限制、清单 SHA-256 和包内合成自测；Harbor 本地预检通过（49 个 UTF-8 文本文件，无错误/警告）。这些检查不等价于学术核验或平台复跑。`GITHUB_URL.txt` 未提供，因为没有已授权且验证过的公开远端。下一步所需不是重复下载已取得的公共任务配置，而是补齐公开 manifest 未包含的各 case `materials/` 资源：C01 旧术语表/证据/sources/provenance/source cards；C02 brief/sources/source cards；C03 原表/原证据与来源索引/change-requests/source cards。收到这些经授权材料后，才可运行三案例、记录真实输出和人工变更，并由领域人员审核概念与证据。当前包仍不是完整术语数据成果。
