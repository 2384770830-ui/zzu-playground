# 学术汇报内容组织 Skill — 使用与方法说明

## 用途
按目标、听众、时长、页数组织学术汇报内容：叙事顺序、页级重点、图表引用与问答准备。

## 调用方式
Skill 本体为 `SKILL.md`（YAML frontmatter 声明 name/description），配套脚本在 `scripts/sci_ppt.py 中`。平台加载 Skill 后，Agent 在给定案例上按 SKILL.md 的工作流执行：
1. 读 `/input/case.json` 与 `/input/task.md`；
2. 读真实来源材料并抽取带来源定位的清单/主线；
3. 布局/编排并生成可编辑图稿或演示页；
4. 校验图例/标注/页级映射一致性；
5. 导出 SVG/PPTX + PDF + PNG 并检查；
6. 写 `/app/output/result.json`（含 case_id 与 output_contract 全部字段）。

## 关键方法
- **来源可追溯**：每个实体/关系/图元/要点都标注来源位置，杜绝凭空生成。
- **目标/听众/时长画像、叙事顺序、页数≈时长、图表公式编号对应、备注问答准备。**
- **可编辑性**：SVG 文字为 `<text>`、图层 `<g>`、箭头 `<marker>`；PPTX 用真实文本框架与版式占位符。
- **可核验**：`verify()` 输出检查报告；result.json 报告诚实 status、sources、uncertainty、change_records。

## 最小调用示例（示意，非正式案例答案）
`build_outline（含 audience/duration/target_slides）+ build_deck + render_deck，导出 deck.pptx/.pdf/.png`。示意输出仅说明接口与流程，不冒充正式案例结果。

## 适用场景与限制
- 适用：本课题对应场景（见 SKILL.md「何时使用」）。
- 不适用：见 SKILL.md 的「注意区分」条目（相邻课题负责的内容不在本 Skill 范围）。

## 依赖与版本
- Python 3、python-pptx（若缺失执行 `pip install python-pptx`）、LibreOffice（平台 `office-renderer` 提供渲染）。
- `scripts/sci_ppt.py` 依赖 python-pptx；渲染依赖 LibreOffice。
