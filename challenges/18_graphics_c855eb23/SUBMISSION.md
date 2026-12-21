# 好任务

本作品面向电池充放电与循环性能作图任务（输入为电池测试记录 CSV 与 JSON 作图配置文件，运行接口为 `plot_cycles.py <数据.csv> <要求.json> <输出目录>`），目标是在不伪造缺失测量值、不擅自更改配置口径的前提下，稳定产出可编辑矢量图 `figure.svg`（可选 `figure.png` 预览）与符合平台约定的 `result.json`。

真实电池测试记录常混用中英文列名、括号内嵌单位（`mAh`/`Ah`/`uAh`/`mAh/g`/`mAh g-1`/`V`/`mV`）、独立或共享容量列、正负号及 CC-CV 多工步重置；同时不同案例的活性物质量、目标循环、保持率基准、容量类型和库仑效率定义各异。本 Skill 优先把工步识别、单位换算、Decimal 指标计算与缺失数据断线处理固化为可复用流程，不推断新机理、不插补拟合、不承诺支持所有私有二进制仪器格式。

# 好作品

- `SKILL.md`：按标准工作流指导运行时 Agent 先读真实输入与合同、核对六项核心参数与单位换算、直接调用三参数 CLI `plot_cycles.py <csv> <req.json> <out_dir>`，再抽检数值与图稿并说明特殊案例适配路径。
- `plot_cycles.py`：三参数入口（启用 `sys.dont_write_bytecode = True`），同时支持真实组织方灵活 `requirements.json` 与显式 `battery-cycles/1` 适配器；使用 matplotlib Agg 实际渲染并检查物理图宽、字体字形、标签边界与图例净空，跨缺失循环插入 `NaN` 断线，支持已存在/非空输出目录的原子发布（保留目录中无关既有文件），并把完整行/指标账本写入 SVG 元数据。
- `_flexible.py`：灵活配置与 CSV 适配层，兼容 `active_mass`/`active_mass_mg`/`mass_g`/`mass_unit`、`target_cycles`/`cycles`/`selected_cycles`/`plot_cycles`/`charge_discharge_cycles`、`retention_base_cycle`/`baseline_cycle`/`reference_cycle`、`capacity_type`、`ce_definition`/`coulombic_efficiency_definition`、`figure_width_mm`/`width_cm`/`width_in`/`fig_width` 等别名；不拒绝未知元数据键并记录于 `ignored_keys`；自动匹配中英文电池测试列名与表头单位，识别充放电/静置工步、容量正负号与 CC-CV 重置。
- `_battery.py`：50 位精度 `Decimal` 确定性算术账本，支持 `mAh`/`Ah`/`uAh`/`C` 及 `mAh/g`/`Ah/kg`/`Ah/g`/`mAh/mg`/`C/g` 单位换算（已是比容量时绝不二次除质量）、行守恒核验、缺失循环与缺失半循环诚实标记（绝不插值或替换基准）。
- `_contract.py`：零第三方 schema 强依赖——若环境已安装 `jsonschema` 则使用之，缺失时无缝回退内置纯标准库 JSON-Schema 子集校验器（支持 `type`、`required`、`enum`、`const`、`properties`、`items`、`minimum`/`maximum`、`minLength`/`maxLength`、`minItems`/`maxItems`、`pattern`、`additionalProperties`、`anyOf`/`oneOf`/`allOf` 与本地 `$ref`），保证在无 `jsonschema` 环境中稳定运行。
- `references/CONFIG.md`、`references/CONTRACT.md` 与 `tests/test_cycles.py`：配置说明、合同说明与全临时目录合成自测。

# 好效果

- 在本地**未安装 `jsonschema`** 的环境中实际运行 `tests/test_cycles.py` 全部 **42 项合成自测，全部通过**：
  - 覆盖三参数 CLI 与结构化合同绑定（经纯标准库 JSON-Schema 校验器通过）、`case_id` 类型保真、非空输出目录保留无关文件、未知配置键记录于 `ignored_keys`。
  - 覆盖灵活 `requirements.json`（别名、未知元数据键、可选 PNG 预览）、中文列名与表头单位（`圈数`/`工步`/`电压(mV)`/`充电容量(uAh)`/`放电容量(uAh)` 与反向 `charge/discharge` 库仑效率）、英文内嵌比容量表头（`Specific_Capacity (mAh g-1)` 不二次除质量）、缺失整数循环与缺失半循环诚实记录与断线处理、以及纯标准库 JSON-Schema 校验器单测。
  - 覆盖原有全部 Decimal 单位换算、phase/incremental/run 计数器、formation 排除、技术重复隔离、完成标记、超长标题边界拦截与输入哈希不变校验。
- 已知边界：所有测试均基于临时目录中的合成样例，未在官方评测数据集上运行，未编造任何平台分数；高度非标准的私有测试仪导出格式或特殊非对象合同仍需运行时小范围适配，且脚本自动验收不替代人工目视检查（`visual_review: "not_performed_by_script"`）。本题无 GitHub 附加分，未放置 `GITHUB_URL.txt`。
