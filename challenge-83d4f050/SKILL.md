---
name: biological-pathway-diagram-authoring
description: 从真实生物学材料（论文、通路描述、数据）提取生物实体（基因、蛋白、复合物、细胞类型、亚细胞区室）与相互作用（激活、抑制、结合、修饰、转运），生成可编辑、可核验的生物机制图/通路图，保持通路方向、亚细胞定位、图例编码（颜色/线宽/大小）正确，并交付可编辑 SVG 与 PDF/PNG 导出件。当任务要求画生物机制图、信号通路、代谢通路时使用。
---

# 生物机制图与通路图绘制 Skill

生物机制图/通路图是一份可被逐条质疑的机制陈述，不是装饰插图。本 Skill 把「生物实体与相互作用 → 通路方向与亚细胞定位 → 图例编码 → 可编辑导出」固化为可复现流程。核心原则：**每一个箭头、每一处定位、每一档颜色/线宽/大小都有语义且能回到来源材料**；激活与抑制不可颠倒；通路上下游不可反向；亚细胞区室不可错位。

## 何时使用
- 输入有生物学材料，要求产出信号通路、代谢通路、基因调控、蛋白互作、机制图。
- 任务关键词：pathway、signaling、通路、机制、激活、抑制、结合、磷酸化、转运、受体、区室。
- 注意区分：本 Skill 不负责数值统计与显著性结论、实验方案设计、论文写作与版式美化。

## 输入契约（执行时必读）
1. 读 `/input/case.json`（case_id、任务、材料路径、output_contract）与 `/input/task.md`。
2. **读真实来源材料**：论文 PDF 用 `pdf-text-tool` 提取，图用 `pdf-render-tool`/`ocr-tool` 查看，通路描述逐句抽取。
3. 产物写 `/app/output/`，过程写 `/app/work/`。

## 工作流（严格按序）

### 第 1 步：实体—相互作用清单（先清单后画图）
- **实体（节点）**：`{id, label, type, compartment, source}`。
  - type：gene / protein / complex / metabolite / cell_type / compartment / receptor 等。
  - **compartment（亚细胞定位）**：膜外/膜/胞质/胞核/线粒体等，必须来自材料；跨膜受体画在膜上，转录因子画在核内。
- **相互作用（边）**：`{from, to, kind, direction, label, source}`。
  - kind：`activates`（→）、`inhibits`（⊥）、`binds`、`phosphorylates`（修饰）、`transports`（转运）、`converts`（转化）等。
  - **方向必须来自材料**，激活/抑制不可颠倒；通路按信号流动方向排布（胞外→受体→胞内→核）。

**硬规则**：
- 不允许出现材料中不存在的基因/蛋白/复合物名；不允许凭空连线。
- 材料矛盾时记录并在 uncertainty 说明，不擅自取舍。
- 复合物用嵌套/聚合框表示其组成，不画成并列节点。

### 第 2 步：布局与区室
- 按亚细胞区室分区（细胞膜为界、胞质、胞核等），实体放在对应区室内。
- 通路方向：上游在左，下游在右（或上→下），保持一致。
- 激活用实心箭头，抑制用 ⊥ 短线（区分颜色亦可，但形状语义优先）。

### 第 3 步：图例编码一致
- 颜色/线宽/大小若编码数据（表达量、显著性、置信度），图例必须说明编码规则并与图中一致。
- 图例只列图中真正出现的实体类型与相互作用类型，一一对应。

### 第 4 步：生成可编辑图稿
用 `scripts/sci_fig.py`（matplotlib，一次导出 SVG/PNG/PDF）：

```python
import sys; sys.path.insert(0, "/skills/weekly-skill/scripts")
import sci_fig
spec = sci_fig.build_spec(case_id, "pathway title")
spec["nodes"] = [{"id":"r","label":"受体 R","type":"protein","compartment":"membrane","source":"paper p.2 fig.1"}, ...]
spec["edges"] = [{"from":"r","to":"k","kind":"activates","label":"+","source":"paper p.2 fig.1"}, ...]
spec["legend"] = [{"label":"activation","kind":"activates"},{"label":"inhibition","kind":"inhibits"}]
sci_fig.draw_schematic(spec, "/app/output/pathway")
sci_fig.verify(spec, "/app/output/pathway")
```

也可手写 SVG：文字用 `<text>`，图层用 `<g>`，箭头用 `<marker>`，节点/边加 `data-source`。区室可用嵌套 `<g>`/矩形表示。

### 第 5 步：导出与检查
- 交付 SVG（可编辑）+ PNG（≥300 dpi）+ PDF（矢量，字体嵌入）。
- 核对：每个箭头方向、每处区室定位、图例编码与图一致；无中文乱码；无文字溢出。

### 第 6 步：写 result.json
读 `output_contract`，**原样复制其字段并用实际结果填充**，补充 case_id、status（success/partial/failed）、sources、uncertainty、change_records、files。**不伪造机制或数据**。

## 异常处理
- 材料只描述部分通路：画已知部分，其余留白并说明。
- 激活/抑制方向不明：标注「方向未提供」，不擅自定方向。
- 区室信息缺失：不强行画区室，节点标注「区室未知」。
- 导出失败：交付可编辑 SVG，status=partial，说明缺导出件。
- 预算紧张：先交付最小可用通路图 + result.json，再增量补导出与检查。

## 交付自检清单
- [ ] 每个实体/相互作用都有来源位置
- [ ] 无材料中不存在的基因/蛋白/复合物
- [ ] 激活/抑制、通路方向与材料一致
- [ ] 亚细胞区室定位正确
- [ ] 图例编码（颜色/线宽/大小）与图一致
- [ ] 同时有可编辑 SVG + PNG + PDF
- [ ] result.json 含 case_id 与 output_contract 全部字段
