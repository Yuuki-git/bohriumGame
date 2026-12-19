# Submission — Auditable multistep scientific data analysis

## 好任务

数据分析任务通常是一串相互依赖的步骤：字段解释错、清洗口径不透明或上游失败被忽略，会使后续统计、图表和报告一起失真。本 Skill 把导入、校验、清洗、分析、可视化、报告及恢复流程拆成有依赖关系的阶段，要求每个输出可追溯并通过验证后才供下游使用。

## 好作品

Agent 先读取实际 case/task、全部输入、字典、workorder 和完整 `output_contract`，建立流程图与 stage ledger。实际 case 决定用哪些阶段；仅在授权和明确规则下清洗，保留原值和逐单元映射；SQLite 只读；聚合数据不得当作原始观测做个体层面的推断。失败要保留最近有效检查点、错误和受影响的下游阶段。报告数字与图表仅从已验证结果生成。`references/stage-ledger.md` 是工作底稿，不是官方 output schema。

题目修订提到 Concrete/Iris/Wine 数据快照和 SQLite；运行时必须核实这些确切文件/版本是否真实提供。本 Skill 不假设 legacy case 或旧占位数据仍适用，不声称数据来源获某人批准。

## 好效果

当前仅完成可复核流程说明及结构模板；未运行官方固定案例、统计基准或 A/B 对照，无质量、效率或平台得分主张。官方效果由平台实际运行测量。未授权 GitHub 推送，不创建公开链接。
