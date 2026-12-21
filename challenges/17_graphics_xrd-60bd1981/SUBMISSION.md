# 好任务

本作品面向约定双面板 XRD 图稿模板（包含 `figure.svg`、`figure.png`、`data.json` 及 `tools/svg2png.py`），通过可复用的标准两参数脚本 `fix_figure.py <图稿包目录> <输出目录>` 自动核验并最小修复四类典型标注错误：衍射峰位/晶面指数 `(hkl)` 标签错误、样品名称混淆、PDF 标准卡片编号拼写错误以及图例颜色与实验曲线不对应。任务聚焦于数据驱动的精确纠错与原样保留实验曲线几何，不做未知物相鉴定、晶体结构精修或新材料结论，也不扩展为任意科研图重建。

# 好作品

- `SKILL.md`：定义标准运行工作流——先只读检查 `<pkg_dir>` 与真实合同，再运行两参数 CLI 自动完成核验、最小修复与位图重导，最后逐项核对 `issues.json`、`figure.svg`、`figure.png` 与 `result.json`，并说明在特殊模板下通过 `--audit-only` 或 `--audit-plan` 进行显式覆写的方法。
- `fix_figure.py` 与 `_xrd_auto.py`（纯 Python 标准库，无第三方强依赖，启用 `sys.dont_write_bytecode = True`）：
  1. 默认两参数模式自动解析多种常见 `data.json` 组织形式（如 `samples`/`curves`/`patterns`、`peaks`/`reflections`/`hkl_labels`、`pdf_cards`/`jcpds`/`standards`、`legend`/`colors`、`panels`/`panel_a`/`panel_b`），自动忽略未知元数据键并记录于 `data_summary.ignored_keys`。
  2. 解析 SVG 变换链、内联 `style`/`<style>` 颜色、`<text>`/`<tspan>` 文本及 X 轴刻度标定（`2θ <-> SVG x`），对四类问题逐项核验并仅对确证错误的叶子文字或显式颜色执行最小替换，正确项保持原样。
  3. 严格曲线不可变性验证：修改前后对全部几何/坐标/变换属性以及每条实验 XRD 曲线的 `<path d>` / `<polyline points>` 做 SHA-256 守恒校验，并做反向 diff 完整 XML 结构复原证明；任意几何改动立即中止发布。
  4. 自动探测并调用 `<pkg_dir>/tools/svg2png.py`（支持位置参数及 `-i/-o`、`--input/--output` 等常见参数形式，仅当工具缺失时回退本地渲染器）由修复后的 `figure.svg` 重新导出 `figure.png`，支持已存在/非空输出目录的原子写入，同步产出 `figure.svg`、`figure.png`、`issues.json` 与 `result.json`（保留 `/input/case.json` 中的 `case_id` 与 `output_contract`）。
  5. 保留 `--audit-only` / `--dry-run` 及 `--audit-plan` / `--apply` / `--converter-args` 显式接口，便于精细控制。

# 好效果

- 在临时目录与内存环境中实际执行全部 **80 项合成自测，全部通过**：
  - `tests/test_fix_figure.py`（63 项）：覆盖严格 JSON/RFC 6901 指针、SVG 安全解析、PNG 块与 CRC 校验、路径重叠与软链防护、原子写与非空输出目录支持、转换器隔离及显式审计模式。
  - `tests/test_repair_fields.py`（14 项）：覆盖显式字段最小修复、正确项原样保留、曲线与父变换守恒、幂等性、数字显示格式规则与转换失败不发布。
  - `tests/test_auto_repair_e2e.py`（3 项端到端合成测试）：使用合成双面板 `figure.svg`、多种 `data.json` 变体及位置参数/标志参数合成 `tools/svg2png.py`，实测标准两参数 CLI 修复全部四类错误、保留正确标注与实验曲线字节一致、兼容非空输出目录与内联 CSS/`<tspan>`/标准 SVG DOCTYPE、验证幂等性与 `--audit-only` 模式，且输入源目录 SHA-256 全程未变。
- 已知边界：所有测试均基于本地合成样例，未在官方测试图稿包上运行，亦未编造平台分数；若图稿文字已被转为轮廓路径（无 `<text>` 节点）或含高度自定义的非标准坐标布局，仍需运行时人工复核或显式 `--audit-plan` 覆写。本题无 GitHub 附加分，未放置 `GITHUB_URL.txt`。
