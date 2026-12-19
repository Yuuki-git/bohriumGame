---
name: graphics-local-version-guard
description: >-
  Use for local edits to a specified object or region in an existing scientific image—color, material, shape, or replacement asset—and for chained revisions that must start from an explicitly named version while preserving confirmed edits and protected regions. Requires evidence-based source/version selection, actual image editing, and review of the resulting files. Not for creating a figure from scratch, global restyling, scientific interpretation or restoration of absent experimental detail, or grouped text/translation/language-layout work (G04).
---

# G03 — 局部修改与连续版本保护

## 目标与边界

只修改案例授权的对象/区域及指定属性；保护区域内的其他对象、背景、构图、标注和未授权内容应保持原样。每轮都从输入明确指定且已确认的版本开始，保留该底图中已有的确认修改。不得用“建议”“提示词”冒充编辑结果，不得从旧稿臆造或恢复原图不存在的实验细节。成组文字、翻译与语言排版属于 G04，不在本 Skill 范围内。

## Harbor runtime contract

**第一步先读输入，不先猜任务或工具。**

1. 完整读取 `/input/case.json`、`/input/task.md`、`/input` 下全部输入文件/子目录，以及 `environment/resources.yaml`。记录 `case_id`、每轮任务原文、输入版本标识、指定底图、目标对象/区域、允许改动的属性、保护范围、替换素材、轮次依赖和 `output_contract`。逐项抄录合同的确切文件名、字段/key、类型、必填项、状态枚举和路径规则；合同中的字面令牌不得改写。
2. 以 `resources.yaml` 和运行时实际可调用工具为准确认图像查看、编辑/遮罩、导出、差异比较及合同验证能力。不能假设某个模型、API、Python 库或 GUI 已安装。对输入文件建立只读清单和 SHA-256；可用本包 `scripts/input_inventory.py`：
   `PYTHONDONTWRITEBYTECODE=1 python -u -B /skills/weekly-skill/scripts/input_inventory.py --root /input --out /app/work/input_inventory.json`
   清单只记录输入文件路径、字节数和哈希，不会识别哪个版本在语义上正确；这一判断必须回到 task/case 的明确版本说明。
3. 在 `/app/work` 建立版本/范围台账：源文件与哈希、案例给定版本 ID、每轮要求的 base ID/哈希、parent/已确认版本、目标对象与 ROI/mask、许可属性、保护区、替换素材及哈希、工具/实际输出路径与哈希、差异/视觉检查证据、确认状态和阻塞项。输入只读，不覆盖或改名原件。将不确定的版本关系标为未确认，不能默认“最新文件”就是正确底图。
4. 完成输入清点和合同提取后，尽早在 `/app/output/result.json` 写诚实的 partial 草稿（若合同允许）；仅填已有证据支持的字段。不要用 `""`、`[]`、`0`、伪造路径或 `completed` 填合同空位。终稿必须覆盖草稿并通过完整合同校验。合同不允许 partial 时，遵守其字面 schema；不要伪造一个合法状态。

## Workflow

1. **锁定底图与版本链。** 对每轮按 task/case 指定的 version ID/path/hash 定位。打开候选底图确认图像可读，核对尺寸、色彩模式和必要元数据；台账记录 SHA-256。多候选、缺失版本、哈希/内容冲突，或所需已确认修改不在指定底图上时，先判为歧义/阻塞并使用可用字段报告，不擅自切换为原图或“最新稿”。后续轮次只从该轮明确指定的底图继续；接受的上一轮结果只有在依赖关系明确且确实是该底图时才可继承。
2. **画出权限边界。** 从原始任务中逐字摘取目标和改动属性，定位到对象及像素区域；同时列出必须保护的对象/背景/区域。用实际图像查看工具核实对象身份、位置与边界；若工具有 mask，预览 mask，确认白/黑语义和选区方向后仅把 mask 限于授权区，保护区作为排除区。替换素材须来自输入指定的文件并记录其哈希。缺少定位、素材或关键属性且无法从案例唯一确定时，不猜、不扩展范围。
3. **做一次受限编辑并落为新版本。** 选择环境确实提供且可调用的图像编辑工具；输入锁定的底图、目标/属性、保护要求以及需要的 mask/替换素材。保持非目标布局、尺寸、背景、比例和既有标注；不要求工具重绘整个画面。每轮输出到新路径，不覆盖底图；记录工具、实际调用结果、base 哈希、输出哈希、改动范围及轮次状态。不要将未确认的草稿当作后续轮次基底。
4. **检查实际文件和差异。** 用可用工具重新打开/渲染源图、编辑结果及前后对照；确认文件真实存在、可解码、属性修改正确、边界融合自然、分辨率/格式符合合同。执行实际可用的区域差异检查：授权 ROI 内核对预期变化，保护区与 ROI 外检查是否有意外变化；若可做像素级比较，记录方法、掩膜/阈值和结果。只有真正生成并查看差异图/预览才可写“已查看/通过”；文件存在或提示词正确不等于视觉 QA。发现外溢时，优先用局部 mask/composite 从正确底图恢复 ROI 外像素后复查；不能做到时如实标记未通过/partial，不能宣称保护区未变。
5. **逐轮继承并确认。** 按依赖顺序逐轮执行；每轮先校验其指定 base ID/hash，再编辑、查看和比较。确认结果才标 `confirmed` 并作为后续输入（仅当 case 明确要求该链）；若 case 指定较早版本，则严格使用指定版本，不自行合并较新分支。旧确认结果保留且不被后续操作覆盖。不得凭空补回某轮底图中没有的细节。
6. **交付实际产物。** 按 `output_contract` 的精确路径保存最终编辑图；按题目要求提供可实际打开的前后对照和简明修改记录（可用合同允许的图像拼版/对照视图及文本记录）。记录每轮 source/base/output 路径与 SHA-256、改动属性、目标/保护范围、已确认继承项、实际检查、未完成项。仅向 `/app/output` 写交付物；中间文件/台账放 `/app/work`。不得把测试案例结果、图片或 `result.json` 放进 Skill 包。
7. **生成并核对最终 `result.json`。** 以 `/input/case.json` 的真实 `output_contract` 为唯一 schema 来源，包含 `case_id` 和所有必填输出字段；保持 key、类型、状态枚举、路径和字面令牌准确。只填写实际生成的文件与真实状态。可选使用环境已提供的 schema validator；否则逐字段核对必填、类型、枚举、文件存在/可读性和路径。额外状态信息只能写在合同允许的位置，不可为方便验证而添加违反合同的键。最终更新台账和记录。


### Checkpoints and invariants

- **Checkpoint 0 — inputs/contracts:** case, task, all input entries and resource inventory were actually read; output contract is transcribed. Otherwise stop before editing and report the missing item.
- **Checkpoint 1 — edit authorization:** each round has one unambiguous base ID/hash, target/allowed attributes and protected regions; the actual image/mask was viewed. Otherwise do not call the editor.
- **Checkpoint 2 — version handoff:** current output is a real, readable file and the next round's explicitly named base; prior changes are marked confirmed only after inspection. Otherwise stop the chain.
- **Checkpoint 3 — delivery:** final image, A/B, edit log and all contract-required files exist; output was actually opened, scope/diff checks were run, and contract fields validate. Only then may the case be marked completed.
- **Invariants:** never mutate source or confirmed versions; never broaden the authorized ROI; never claim an unrun check; never select a base by filename recency; never infer absent scientific detail; never report an artifact that does not exist. A failed invariant blocks completion and must be recorded with evidence.

## Validation

将**可读性**与**任务完成度**分开记账：`parse_status` 为 `ok | partial | failed`；`case_status` 为 `completed | partial | blocked | failed`。若合同规定不同字段名/枚举，结果 JSON 严格服从合同；在合同允许的修改记录/工作台账中保留这两个内部判断，不加非法字段。状态须由实际检查决定：

- `parse_status=ok`：case、task、全部输入及资源清单均实际读取；部分缺失/无法解析为 `partial`，关键材料不可读为 `failed`。
- `case_status=completed`：所有必需轮次、文件和合同字段均完成；正确底图/继承链、目标变化、保护区检查和前后对照均有真实证据；输出已重新打开查看，合同校验通过。
- `partial`：至少已完成可证实的子步骤/实际产物，但必需修改、检查或交付仍缺失；列清缺项。
- `blocked`：缺少必要图像、底图版本、范围/素材或可调用图像工具，尚不能完成真实编辑；说明阻塞原因和缺失信息，不用建议替代产物。
- `failed`：执行过但编辑、解码、写出或合同验证失败；保留真实失败点，不谎报完成。

每个检查项记录 `pass/fail/not_run` 和证据路径/方法：输入清点；选定 base ID/hash；目标与保护范围；工具实际调用；每轮输出存在且可读；ROI 内预期变化；ROI 外/保护区差异；既有确认修改继承；A/B 查看；修改记录；`result.json` schema/必填字段/引用文件。未运行的检查只能是 `not_run`，不得写 pass。

## Failure modes and budget degradation

| 症状 | 原因 | 处理 |
|---|---|---|
| 底图版本无法唯一确认、哈希不符、依赖链断开 | 输入缺失或版本声明冲突 | 停止编辑；报告候选版本及缺失/冲突证据，状态 partial/blocked。不要改用原图或猜“最新”。 |
| 工具列表无图像编辑/查看能力，或工具拒绝 mask/输入格式 | 运行资源限制、格式不兼容 | 只尝试环境实际支持的转换/编辑方式；无真实能力则 blocked。不得用文字建议充当图片，不虚构视检。 |
| 保护区出现变化、边缘有接缝、目标改错 | mask 越界、对象识别错、生成漂移 | 回到本轮锁定的正确 base，缩小 mask/修正合成后重新实际查看和比较；记录每次新版本，不覆盖确认稿。无法消除则 partial。 |
| 后轮丢失先前确认内容 | 选错底图或把草稿当成确认稿 | 按依赖台账恢复到案例指定且有哈希证据的版本再做；若正确 base 不存在则 blocked，不从记忆补绘。 |
| 合同校验失败或输出路径不匹配 | 错读 schema、路径/字段/枚举臆测 | 回读原始 `output_contract`，逐字段修正并重验；不添加未经允许字段，不用伪占位值掩盖缺失。 |

预算上限按环境约定（参考 64 次请求、900 秒、单响应 16384 tokens）；少于 180 秒时：**一级**停止探索和多候选变体，按依赖链只做必要编辑并保留实际 A/B、修改记录和有效 `result.json`；**二级**删去非必需的美化/额外预览，保留合同必需交付及可证实的 QA；**三级**若无法真实完成，写最小诚实 partial/blocked 结果，保留已生成且真实的内容并列出未完成项。不得以节省时间为由伪造图片、哈希、检查或 completed 状态。
