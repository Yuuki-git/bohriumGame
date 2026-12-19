# Submission — Bounded cross-site research workflow

## 好任务

跨网站科研任务容易在站点切换时丢失状态、字段含义或权限边界；失败后若整链重跑，还可能重复写入或覆盖他人更新。本 Skill 将流程表示为有依赖、输入/输出契约、权限和验证条件的状态图，并要求每个操作可追溯、可恢复、可由人接管。

## 好作品

运行时先审阅真实 `/input`、工具清单、授权范围和完整 `output_contract`，再识别实际可访问的站点/软件及任务目标。工作流使用只读盘点、typed field mapping、dry-run diff、授权写入闸门、幂等重试、last-validated checkpoint、读回核验和冲突保留；任何未知 API、权限、host/target 或状态不允许靠猜测补齐。没有运行轨迹就不声称操作完成。`references/workflow-trace-template.md` 只作 `/app/work` 工作台账，不是输出 schema。

题目附录若列出平台本地 SQLite/Datasette、分页接口或事务要求，运行时必须先以实际 resource manifest 和服务观测确认具体身份/版本/授权；不得把题面描述本身当成调用成功证据。本包不含真实服务连接器、不进行网络访问或跨站写入。

## 好效果

仅提供可复用流程与空白轨迹模板，未运行官方案例、浏览器或跨站服务，没有成功率、可靠性、效率或平台分数主张。实际跨站执行与故障恢复须在平台实际工具环境中验证。未提交、打包或推送 GitHub。
