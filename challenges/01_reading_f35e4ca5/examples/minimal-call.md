# 最小调用示例（合成接口示意，非正式案例）

**重要声明**：本文件仅为合成接口与命令行调用演示，不含任何组织方固定案例、真实论文数据、预制答案或平台测评记录。正式运行时必须读取 `/input` 下的真实文件并将结果写入 `/app/output/result.json`，不得把示例占位符写入结果。

## 1. 典型输入布局（合成示意）

- `/input/case.json`：包含真实 `case_id`、`output_contract` 与 `organizer_supplied_scope`（含 `required_actual_image_files`、`required_literal_source_table_ids`、`unprovided_objects`、`completion`、`source_fidelity`）。
- `/input/task.md`：任务卡片与具体问题要求。
- `/input/organizer-supplied-scope.json`（可选独立文件）：若存在，与 `case.json` 中的范围声明自动合并核对。
- `/input/material.json`：包含带 `paragraph_id` 的正文段落、图注和字面原表。
- `/input/artifacts/<image>.png`：清单内实际提供的原图文件。

## 2. 端到端执行流程

### 第一步：确定性盘点、图片哈希/尺寸校验与原表抽取

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/intake_figure_case.py \
  --input-dir /input \
  --work-dir /app/work \
  --bootstrap-output /app/output/result.json
```

脚本产出 `/app/work/figure_case_digest.json`，并在标准输出打印摘要清单：
- 校验每张 `required_actual_image_files` 的存在性、SHA-256、格式、分辨率、色彩模式与可解码性（同时诚实标注 `visual_inspection_performed: false`，提示 Agent 必须继续看图像像素）；
- 逐字提取 `required_literal_source_table_ids` 及 `material.json` 中所有字面表（保留原表头、单位、`missing_cells` 与脚注，绝不把缺失单元格填为 `0`）；
- 自动区分已提供原图的图注上下文（`supplied_figure_context`）与仅文字提及而缺像素的图（`cited_but_unprovided_figures`）。

### 第二步：视觉读图与跨源核对

Agent 使用运行环境的图像查看能力逐子图检查全部必做原图，结合 `references/figure-reading-protocol.md` 区分照片/示意图与定量图表，逐项核对 `figure_case_digest.json` 中的字面表、单位与缺失单元格，生成 `/app/output/result.json`。

### 第三步：严格终稿审计门禁

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B /skills/weekly-skill/scripts/audit_figure_result.py \
  --digest /app/work/figure_case_digest.json \
  --result /app/output/result.json \
  --strict
```

修复所有 `errors` 与 `warnings` 直至返回退出码 `0`。

## 3. 合成示意输出结构（非真实案例）

最终结构必须完全服从当次 `/input/case.json` 中的 `output_contract`；以下仅示意符合常见契约键位与审计规则的字段组织方式（尖括号项在正式运行时由真实结果替换）：

```json
{
  "case_id": "<actual_case_id_from_case_json>",
  "status": "answered",
  "result": {
    "images": [
      {
        "file": "<required_image_relative_path>",
        "visual_inspection_performed": true,
        "modality": "plot_or_photo_or_schematic",
        "panels": [],
        "axes_and_units": "explicitly not_applicable for non-plot photos/schematics, or calibrated axis records",
        "observations": []
      }
    ],
    "literal_source_tables": [
      {
        "table_id": "<required_paragraph_id>",
        "headers": [],
        "rows": [],
        "missing_cells_preserved": [],
        "footnotes": []
      }
    ],
    "unprovided_figures_gap": [
      "<figure_label_mentioned_only_in_text_without_pixels>"
    ]
  },
  "claims": [
    {
      "kind": "visually_observed",
      "evidence": "<concise observation or verbatim literal cell with unit and condition>",
      "source_id": "<exact paragraph_id or supplied image path from valid_source_ids>",
      "location": "<panel/axis/region or table row/column>"
    }
  ],
  "uncertainties": [
    "<unprovided figures listed as pixel gaps without downgrading status from answered; missing cells, unstated units, or unreadable regions>"
  ]
}
```
