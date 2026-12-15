# 科研示意图生成与编辑 Skill — 使用与方法说明

## 用途
从真实科研材料（论文、数据表、图）中抽取科学实体与关系，生成可编辑、可核验的科研示意图（关系图 / 机制图 / 流程图 / 结构图），同时交付可编辑 SVG 源文件与 PDF/PNG 导出件。

## 调用方式
Skill 本体为 `SKILL.md`（YAML frontmatter 声明 name/description），配套脚本在 `scripts/sci_fig.py`。平台加载该 Skill 后，Agent 在给定案例上按 SKILL.md 的工作流执行：

1. 读 `/input/case.json` 与 `/input/task.md`；
2. 读真实来源材料并抽取「实体—关系清单」（每项带来源位置）；
3. 布局并生成可编辑图稿；
4. 图例与数据映射一致性核对；
5. 导出 SVG + PNG + PDF 并做合规检查；
6. 写 `/app/output/result.json`（含 case_id 与 output_contract 全部字段）。

## 关键方法
- **实体—关系抽取**：先建清单再画图，杜绝凭空生成实体名/数值/单位。
- **层级表达**：包含关系用嵌套框，并列关系同层等距，激活/抑制方向严格来自材料。
- **可编辑性**：SVG 文字为 `<text>`（可选、可检索），图层用 `<g>` 分组；箭头用 `<marker>`。
- **数据映射**：图例与颜色/标记/分类一一对应，数值与单位来自数据表，数据更新可重绘。
- **导出合规**：PNG ≥300 dpi、PDF 矢量、字体嵌入、线宽一致。
- **可核验**：每个元素标注来源；`verify()` 输出检查报告。

## 最小调用示例（示意，非正式案例答案）
```python
import sys; sys.path.insert(0, "/skills/weekly-skill/scripts")
import sci_fig
spec = sci_fig.build_spec("demo_case", "示例：受体激活激酶")
spec["nodes"] = [
    {"id": "a", "label": "受体 A", "type": "protein", "kind": "default", "source": "示例材料 p.1"},
    {"id": "b", "label": "激酶 B", "type": "protein", "kind": "default", "source": "示例材料 p.1"},
]
spec["edges"] = [
    {"from": "a", "to": "b", "kind": "activates", "label": "+", "source": "示例材料 p.1"},
]
spec["legend"] = [{"label": "protein", "kind": "default"}]
sci_fig.draw_schematic(spec, "/app/output/demo_figure")   # -> .svg/.png/.pdf
sci_fig.verify(spec, "/app/output/demo_figure")           # -> _check.json
```
示意输出仅用于说明接口与流程，不冒充正式案例结果。

## 适用场景与限制
- 适用：科研关系/机制/流程/结构示意图的生成与编辑。
- 不适用：统计图表的统计方法选择、海报封面版式设计、艺术插画美化、论文正文写作。

## 依赖与版本
- Python 3、matplotlib（平台 `scientific-python` 工具提供）。
- 脚本 `scripts/sci_fig.py` 仅依赖 matplotlib，无其他第三方依赖。
