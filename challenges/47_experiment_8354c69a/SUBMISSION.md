# Submission — Evidence-grounded experimental result interpretation

## 好任务

实验结果解读常把读数复述成趋势、把正常波动写成异常，或在没有排除过程时直接猜原因。本 Skill 要求趋势、异常点、原因候选、复核动作和后续建议逐项回到原始行/曲线/批次与阈值来源，帮助团队复算并区分证据和推测。

## 好作品

运行时先读取全量实际输入、原始 workbook/曲线/设备日志和完整 output contract，确认样本/批次/时间/单位映射及分析范围。严格区分不同案例模态：bending 原始 traces、Iris 计算实验和 Cefixime 多表 workbook 不混用；计算 folds 不是 wet-lab replicates；sheet 数不是实验数。无源阈值时不自己定义异常界限；原因按支持与反证排序，不写成未经验证的因果事实。建议复核动作需指出回查的文件/字段/对照。`references/result-interpretation-ledger.md` 是工作底稿，不是官方 schema。

本方案不虚构额外读数、复数、误差棒、单位、异常原因或真实完成的后续实验；未解决的来源/方法歧义留给人工确认。

## 好效果

未运行官方固定案例、对照或 A/B 评测，不主张异常判读准确率、因果归因正确性、效率提升或平台得分。包内只含流程说明和空白模板，不含预制案例答案。官方效果由平台实际案例评价。未授权 GitHub 推送，不创建公开链接。
