---
name: apparatus-and-technical-route-diagram
description: 从真实实验材料提取装置部件、管路连接、材料流向与步骤顺序，生成可编辑、可核验的实验装置图与技术路线图，保持部件名称、连接方向、步骤编号与图例一致，并交付可编辑 SVG 与 PDF/PNG 导出件。当任务要求画实验装置图、技术路线图、流程图时使用。
---

# 实验装置与技术路线图绘制 Skill

实验装置图与技术路线图用于把「装置怎么搭、步骤怎么走、物料从哪来到哪去、路线分几个阶段」画成一张可复核的图。本 Skill 把「部件与连接 → 材料流向与步骤顺序 → 阶段划分 → 可编辑导出」固化为流程。核心原则：**部件名称、管路连接、流向箭头、步骤编号都必须与来源材料一致**；不凭空补齐连接；颜色图例与图形一致；交付物可编辑。

## 何时使用
- 输入有实验方案、方法部分、装置描述、技术路线，要求画装置图/路线图/流程图。
- 任务关键词：apparatus、装置、管路、技术路线、步骤、流向、阶段。
- 注意区分：本 Skill 不负责数据分析与数值拟合、不判断实验方案科学合理性、不负责论文排版。

## 输入契约（执行时必读）
1. 读 `/input/case.json`（case_id、任务、材料路径、output_contract）与 `/input/task.md`。
2. **读真实来源材料**：方法部分/方案文字逐段抽取；装置图用 `pdf-render-tool`/`ocr-tool` 查看；步骤与物料流向逐条记录。
3. 产物写 `/app/output/`，过程写 `/app/work/`。

## 工作流（严格按序）

### 第 1 步：部件—连接—流向清单
- **部件（节点）**：`{id, label, type, source}`。type：vessel/泵/阀/管路/传感器/样品/试剂/阶段/步骤 等；label 用材料原名（含型号、编号若提供）。
- **连接（边）**：`{from, to, kind, direction, label, source}`。kind：`flows`（物料流向，→）、`connects`（管路连接）、`controls`（控制）等；**流向箭头方向必须来自材料**。
- **步骤/阶段**：按正文顺序编号（1,2,3…），技术路线按阶段分组（如「制备→表征→测试」）。

**硬规则**：
- 部件名称与材料一致，不凭空补管路/部件。
- 流向箭头方向正确（物料从哪来到哪去）；步骤编号与正文顺序一致。
- 材料矛盾时记录并说明，不擅自取舍。

### 第 2 步：布局
- 装置图：按真实空间关系/物料流向排布（上游在左/上，下游在右/下）。
- 技术路线：按阶段用分组框（group）划分，阶段内步骤按序排列；阶段间用大箭头连接。
- 步骤用编号+短标签，避免文字溢出。

### 第 3 步：生成可编辑图稿
用 `scripts/sci_fig.py`：

```python
import sys; sys.path.insert(0, "/skills/weekly-skill/scripts")
import sci_fig
spec = sci_fig.build_spec(case_id, "route title")
spec["nodes"] = [{"id":"a","label":"原料 A","type":"vessel","source":"methods p.3"}, ...]
spec["edges"] = [{"from":"a","to":"b","kind":"flows","label":"","source":"methods p.3"}, ...]
spec["legend"] = [{"label":"material flow","kind":"flows"}]
sci_fig.draw_schematic(spec, "/app/output/apparatus")
sci_fig.verify(spec, "/app/output/apparatus")
```

也可手写 SVG（文字用 `<text>`、图层 `<g>`、箭头 `<marker>`、节点加 `data-source`）。

### 第 4 步：图例与标注校验
- 图例颜色/线型与图中部件类型/流向一致。
- 步骤编号与正文顺序一致；阶段分组边界正确。
- 无中文乱码、无文字溢出。

### 第 5 步：导出与检查
交付 SVG（可编辑）+ PNG（≥300 dpi）+ PDF（矢量，字体嵌入）；核对连接方向、编号顺序、图例一致。

### 第 6 步：写 result.json
读 `output_contract`，**原样复制其字段并用实际结果填充**，补充 case_id、status、sources、uncertainty、change_records、files。**不伪造部件或流向**。

## 异常处理
- 材料只描述部分装置/步骤：画已知部分，其余留白并说明。
- 流向不明：标注「方向未提供」，不擅自定方向。
- 导出失败：交付可编辑 SVG，status=partial。
- 预算紧张：先交付最小可用图 + result.json，再增量补导出与检查。

## 交付自检清单
- [ ] 每个部件/连接/步骤都有来源位置
- [ ] 部件名称、流向方向、步骤编号与材料一致
- [ ] 阶段分组边界正确
- [ ] 图例与部件/流向类型一致
- [ ] 同时有可编辑 SVG + PNG + PDF
- [ ] result.json 含 case_id 与 output_contract 全部字段
