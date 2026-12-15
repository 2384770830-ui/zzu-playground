# 科研数据图表生成与编辑 Skill — 使用与方法说明

## 用途
从真实源数据表生成/编辑可复核的科研数据图表，保证每个图元可回到源数据字段、标注与图例一致，并交付可编辑 SVG 与 PDF/PNG。

## 调用方式
Skill 本体为 `SKILL.md`（YAML frontmatter 声明 name/description），配套脚本在 `scripts/sci_fig.py 中`。平台加载 Skill 后，Agent 在给定案例上按 SKILL.md 的工作流执行：
1. 读 `/input/case.json` 与 `/input/task.md`；
2. 读真实来源材料并抽取带来源定位的清单/主线；
3. 布局/编排并生成可编辑图稿或演示页；
4. 校验图例/标注/页级映射一致性；
5. 导出 SVG/PPTX + PDF + PNG 并检查；
6. 写 `/app/output/result.json`（含 case_id 与 output_contract 全部字段）。

## 关键方法
- **来源可追溯**：每个实体/关系/图元/要点都标注来源位置，杜绝凭空生成。
- **数据→图元映射（柱高/点位置/色阶/扇区角度/误差线）、轴标签单位量级、图例与系列对应、误差线/显著性/样本量校验。**
- **可编辑性**：SVG 文字为 `<text>`、图层 `<g>`、箭头 `<marker>`；PPTX 用真实文本框架与版式占位符。
- **可核验**：`verify()` 输出检查报告；result.json 报告诚实 status、sources、uncertainty、change_records。

## 最小调用示例（示意，非正式案例答案）
`draw_chart 示例：series 列表 + axes 单位，导出 chart.svg/.png/.pdf`。示意输出仅说明接口与流程，不冒充正式案例结果。

## 适用场景与限制
- 适用：本课题对应场景（见 SKILL.md「何时使用」）。
- 不适用：见 SKILL.md 的「注意区分」条目（相邻课题负责的内容不在本 Skill 范围）。

## 依赖与版本
- Python 3、matplotlib（平台 `scientific-python` 工具提供）。
- `scripts/sci_fig.py` 仅依赖 matplotlib，无其他第三方依赖。
