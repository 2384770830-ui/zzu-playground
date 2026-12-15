---
name: graphical-abstract-authoring
description: 把论文或研究材料压缩成单页可编辑的图形摘要（Graphical Abstract），在一页内自洽表达研究问题、方法路线、核心结果与结论，保持空间/因果关系、数据编码（颜色/长度/面积）、图例、比例尺、单位与条件标签可核验，并交付可编辑 SVG 与 PDF/PNG 导出件。当任务要求制作图形摘要/TOC 图/单页研究摘要时使用。
---

# Graphical Abstract（图形摘要）制作 Skill

图形摘要是单页之内自洽的视觉摘要：研究问题、方法、核心结果、结论用一套视觉语言表达。本 Skill 把「研究主线抽取 → 视觉编码与空间/因果关系 → 图例/比例尺/单位标注 → 可编辑导出」固化为流程。核心原则：**图中的实体、箭头方向、颜色/长度/面积编码、数值标签、图例、比例尺、单位都必须能回到原始数据/机制描述/实验记录**；两次运行同一材料应得到一致的主线与编码（可复现）。

## 何时使用
- 输入有论文/研究描述/实验记录，要求产出单页图形摘要（Graphical Abstract / TOC 图 / 研究一图）。
- 任务关键词：graphical abstract、图形摘要、TOC、单页摘要、研究一图。
- 注意区分：本 Skill 负责单页视觉摘要，不负责海报版式设计、艺术插画、论文正文写作。

## 输入契约（执行时必读）
1. 读 `/input/case.json`（case_id、任务、材料路径、output_contract）与 `/input/task.md`。
2. **读真实来源材料**：提取研究问题、方法、核心结果（含数值/单位）、结论；机制与数据逐项定位。
3. 产物写 `/app/output/`，过程写 `/app/work/`。

## 工作流（严格按序）

### 第 1 步：主线抽取（先主线后画）
从材料提取四要素，每项带来源定位：
- 研究问题（对象是什么：分子/细胞/材料/器件/样本）
- 方法路线（关键步骤/机制链）
- 核心结果（关键数值、单位、效应方向）
- 结论（一句可核验的话）

**硬规则**：
- 实体、箭头方向、数值、单位必须来自材料；不张冠李戴、不反向因果。
- 图中出现的数字必须在来源中找得到对应记录，否则删除或标注「示意」。
- 材料矛盾时记录并在 uncertainty 说明。

### 第 2 步：视觉编码设计
- 空间关系：用位置/嵌套表达（内/外、上/下游、胞内/胞外）。
- 因果/时序：用箭头，方向必须正确。
- 数据编码：颜色、长度、面积若编码数值，必须给图例或比例尺说明规则；颜色分类数目与图例一致。
- 比例尺、单位、条件标签（温度、浓度、时间点、n）放在图内显眼处。

### 第 3 步：生成可编辑图稿
用 `scripts/sci_fig.py`：

```python
import sys; sys.path.insert(0, "/skills/weekly-skill/scripts")
import sci_fig
spec = sci_fig.build_spec(case_id, "graphical abstract")
spec["nodes"] = [{"id":"q","label":"问题/对象","type":"default","source":"paper p.1"}, ...]
spec["edges"] = [{"from":"q","to":"m","kind":"leads_to","label":"","source":"paper p.2"}, ...]
spec["legend"] = [{"label":"causal","kind":"leads_to"}]
sci_fig.draw_schematic(spec, "/app/output/abstract")
sci_fig.verify(spec, "/app/output/abstract")
```

也可手写 SVG（文字用 `<text>`、图层 `<g>`、箭头 `<marker>`、元素加 `data-source`）。保持单页画布（默认约 17.4×10 cm，可随期刊要求调整）。

### 第 4 步：标注与可复现性
- 图例、比例尺、单位、条件标签齐备且与内容一致。
- 同一材料两次运行：主线、编码、图例保持一致（可复现），不要每次随机版式。
- 无中文乱码、无画布溢出、字号在目标尺寸下可读（≥7 pt @300 dpi）。

### 第 5 步：导出与检查
交付 SVG（可编辑）+ PNG（≥300 dpi）+ PDF（矢量，字体嵌入）；核对实体、方向、编码、图例、比例尺、单位。

### 第 6 步：写 result.json
读 `output_contract`，**原样复制其字段并用实际结果填充**，补充 case_id、status、sources、uncertainty、change_records、files。**不伪造数值或结果**。

## 异常处理
- 材料不完整：只画可追溯的主线，其余留白并说明。
- 数值缺失/不确定：标注「数值未提供」，不臆造。
- 导出失败：交付可编辑 SVG，status=partial。
- 预算紧张：先交付最小可用摘要 + result.json，再增量补导出与检查。

## 交付自检清单
- [ ] 研究问题/方法/结果/结论四要素齐全且可追溯
- [ ] 实体、箭头方向、数值、单位与材料一致
- [ ] 颜色/长度/面积编码有图例或比例尺说明
- [ ] 图例、比例尺、单位、条件标签齐备
- [ ] 同时有可编辑 SVG + PNG + PDF
- [ ] result.json 含 case_id 与 output_contract 全部字段
