# 生物机制图与通路图绘制 Skill — 使用与方法说明

## 用途
从真实生物学材料提取生物实体与相互作用，生成可编辑、可核验的机制图/通路图，保持通路方向、亚细胞定位、图例编码正确。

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
- **生物实体（基因/蛋白/复合物/细胞类型/区室）、相互作用（激活/抑制/结合/修饰/转运）、通路方向、亚细胞区室、颜色线宽大小编码。**
- **可编辑性**：SVG 文字为 `<text>`、图层 `<g>`、箭头 `<marker>`；PPTX 用真实文本框架与版式占位符。
- **可核验**：`verify()` 输出检查报告；result.json 报告诚实 status、sources、uncertainty、change_records。

## 最小调用示例（示意，非正式案例答案）
`draw_schematic 示例：受体→激酶激活边（activates 实心箭头 / inhibits ⊥），导出 pathway.svg/.png/.pdf`。示意输出仅说明接口与流程，不冒充正式案例结果。

## 适用场景与限制
- 适用：本课题对应场景（见 SKILL.md「何时使用」）。
- 不适用：见 SKILL.md 的「注意区分」条目（相邻课题负责的内容不在本 Skill 范围）。

## 依赖与版本
- Python 3、matplotlib（平台 `scientific-python` 工具提供）。
- `scripts/sci_fig.py` 仅依赖 matplotlib，无其他第三方依赖。
