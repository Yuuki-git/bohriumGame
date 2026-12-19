# 好任务 / 好作品 / 好效果：把研究材料写成可复核论文稿

## 好任务

实验记录、结果表、图表、参考文献和章节要求往往分散在不同文件。把它们直接交给通用写作模型，容易产生数字/单位漂移、图文口径不一致、引用和论断错配、材料外补写，以及缺失声明被当作“无”处理等问题。本作品面向一个明确任务：根据本次真实研究材料与写作合同，生成作者可继续修改的论文稿，同时保留每条关键事实、数字和引用的来源位置、修改理由、冲突和待作者确认项。

它不承诺替作者判断证据以外的科学事实，也不假定所有学科或期刊要求相同；实际案例的 `task.md` 与 `output_contract` 决定体裁、格式、章节和交付内容。

## 好作品

核心入口为 `SKILL.md`。Agent 首先读取真实 `/input/case.json`、`/input/task.md`、`/input` 中全部材料及真实 `environment/resources.yaml` 声明的环境资源；逐项提取并原样保留 `case_id` 与完整 `output_contract`，然后建立输入清单、事实/数字/引用证据账本，完成合同所要求的可编辑正文和辅助映射。成稿会经过正文—来源、数字与统计、图表/图注、引文、章节、变更记录和合同状态复核。未提供或相互冲突的信息进入缺失清单/人工确认项，不通过合理猜测补齐。

`parse_status` 表示材料解析情况，`case_status` 表示合同完成情况，两者分开并按明确规则判定。`scripts/paper_case.py` 是可选的标准库 intake 助手：清点输入文件、计算哈希，并在 `/app/output/result.json` 写入一个明确为 `partial` 的起始骨架。它不撰写论文、不解析 PDF/Office、不验证文献，也不负责判定完成状态；最终结果必须由 Agent 根据实际材料继续写入和更新。要求 Python 3.9+，仅标准库，无额外包或安装步骤。

正常案例调用示例（平台运行环境）：

```sh
PYTHONDONTWRITEBYTECODE=1 python -u -B /app/submission/scripts/paper_case.py --input-root /input --case /input/case.json --task /input/task.md --work /app/work --output /app/output
```

合成接口示例（仅展示调用方式，不是科研案例或答案；临时 `/tmp/paper-demo/input/` 下只放以下两个文件）：

`case.json`：
```json
{"case_id":"SYNTHETIC-ONLY","output_contract":{"deliverables":[{"path":"draft.md","type":"text/markdown"}]}}
```

`task.md` 内容：`合成接口演示；不含研究事实。`

```sh
PYTHONDONTWRITEBYTECODE=1 python -u -B /app/submission/scripts/paper_case.py --input-root /tmp/paper-demo/input --case /tmp/paper-demo/input/case.json --task /tmp/paper-demo/input/task.md --work /tmp/paper-demo/work --output /tmp/paper-demo/output
```

输出形态示意（不是本次实跑日志）：
```json
{"inventory_file_count":2,"inventory_read_errors":0,"intake_errors":0,"result_json":"/tmp/paper-demo/output/result.json","parse_status":"partial","case_status":"partial"}
```

真实案例调用仅使用平台实际路径。intake 输出只代表清点与起始骨架；`result.json` 的 `partial` 不是论文完成状态，必须按真实材料继续写稿并更新合同字段、账本和状态。包内自测也仅在临时目录构造合成数据，不含真实研究材料、正式案例答案或白板。

## 好效果

本包提供可执行的自测与本地预检；它们检查合成输入下的合同保留、缺失字段不造值、重复 JSON key 拒绝、输入边界约束，以及包格式限制。它们不衡量论文质量，也不模拟官方固定案例评分。

目前没有在平台固定案例上运行，也没有基础 Agent 对照、A/B 增益或评分结果，因此不对实际效果作未经验证的量化声明。官方三例和比较由平台提供。题面提及 GitHub 公开作品加分；当前没有公开远端操作授权，因此未伪造链接、未提交 `GITHUB_URL.txt`，待获得明确授权后再考虑公开。

## 目录内容

- `SKILL.md`：触发边界、Harbor runtime contract、工作流、结果结构、验证、失败与预算降级规则。
- `scripts/paper_case.py`：Python 标准库 intake 清单和 partial 结果骨架。
- `tests/test_paper_case.py`：只使用临时合成材料的自测。

运行自测与根目录预检请使用 Python 字节码禁用参数：

```sh
PYTHONDONTWRITEBYTECODE=1 python -u -B challenges/06_writing_308a6fdc/tests/test_paper_case.py
PYTHONDONTWRITEBYTECODE=1 python -u -B _tools/preflight_pkg.py challenges/06_writing_308a6fdc --no-github
```
