---
name: scientific-diagram-authoring
description: 从真实科研材料（论文、数据表、图片）提取实体与关系，生成可编辑的科研示意图（关系/机制/流程/结构图），同时交付可编辑 SVG 源文件与 PDF/PNG 导出件，并给出可核验的来源记录。当任务要求依据给定材料画科研示意图、机制图、关系图、流程图时使用。
---

# 科研示意图生成与编辑 Skill

本 Skill 把「来源材料 → 可编辑图稿 → 合规导出件」的链路固化成可复现、可核验的流程。核心原则：**图中每一个实体、每一条关系、每一个数值与单位都必须能回到来源材料**；不能凭空生成基因名、浓度、时间点、单位或关系方向。

## 何时使用
- 输入中有科研材料（论文 PDF、数据表、图、文字描述），要求产出科研示意图/机制图/关系图/流程图/结构图。
- 任务关键词：schematic、机制图、通路、关系、流程、结构、包含/上下游/因果/时序。
- 注意区分：本 Skill 不负责统计图表的数值计算方法选择，不负责海报封面版式，不负责论文写作。

## 输入契约（执行时必读）
1. 读取 `/input/case.json`：其中通常包含 `case_id`、任务说明、来源材料路径、以及 `output_contract`（评分要求的输出字段清单）。
2. 读取 `/input/task.md`：本案例的具体要求与约束。
3. **读取真实来源文件**（不要根据文件名或领域标签臆测内容）：
   - PDF：用 `pdf-text-tool` 提取文本；需要看图时用 `pdf-render-tool`/`ocr-tool`。
   - 数据表（CSV/XLSX/TSV）：用 pandas 读取实际行列。
   - 图片：用 `ocr-tool` 或直接查看。
4. 所有产物写入 `/app/output/`；中间过程写入 `/app/work/`。

## 工作流（严格按序）

### 第 1 步：抽取实体与关系（先清单，后画图）
从材料中逐项抽取，形成「实体—关系清单」，并给每项标注来源位置（页码/图号/行号/文件列名）：

- **实体（节点）**：`{id, label, type, attributes, values, units, source}`。
  - type 建议取值：protein/gene/complex/molecule/process/data/apparatus 等。
  - 属性与数值必须来自材料：浓度、时间点、比例、单位都要原样记录。
- **关系（边）**：`{from, to, kind, direction, label, source}`。
  - kind 建议取值：`activates`（激活，→ 箭头）、`inhibits`（抑制，⊥/T 形箭头）、`regulates`（调节）、`contains`（包含/组成）、`part_of`、`causal`（因果）、`temporal`（时序）、`converts`（转化）、`binds`（结合）。
  - **方向必须来自材料**：上游→下游、抑制/激活不可颠倒。
- **分组/层级**：包含关系用嵌套框（group）表示，不要画成并列关系；并列关系放同一层级。

**硬规则**：
- 清单中不允许出现材料中不存在的实体名、数值、单位。材料里没有就标注「材料未提供」。
- 出现矛盾（同一实体两处描述不一致）时，记录矛盾点并在 `uncertainty` 中说明，不要擅自取舍。
- 保留原语言的术语，不要臆测翻译。

### 第 2 步：布局与层级
- 层次结构：上游在左/上，下游在右/下；因果/时序沿同一方向推进。
- 包含关系：内层框套在外层框内。
- 并列关系：同一水平/垂直层级，等距对齐。
- 避免重叠、文字溢出、引导线交叉；字号分主次（节点 > 关系标签 > 图例）。
- 画布默认 A4 单栏宽（约 17.4 cm），最小字号不小于 7 pt（300 dpi 下可读）。

### 第 3 步：生成可编辑图稿
优先用随 Skill 附带的 `scripts/sci_fig.py`（封装 matplotlib，一次规格同时导出 SVG/PNG/PDF）：

```python
import sys; sys.path.insert(0, "/skills/weekly-skill/scripts")
import sci_fig
spec = sci_fig.build_spec(case_id, "figure title")
spec["nodes"] = [...来自第 1 步清单...]
spec["edges"] = [...来自第 1 步清单...]
spec["legend"] = [...颜色/形状↔分类 映射...]
sci_fig.draw_schematic(spec, "/app/output/figure")
sci_fig.verify(spec, "/app/output/figure")
```

也可以手写 SVG（无额外依赖、图层最清晰），但必须满足：
- 文字用 `<text>`（可选、可检索），不要转成 path。
- 分层用 `<g id="...">`：节点层、关系层、标签层、图例层分开。
- 箭头用 `<marker>`：激活/转化用实心三角，抑制用 ⊥ 短线。
- 每个节点/关系加 `data-source` 属性，指向来源位置。

### 第 4 步：图例与数据映射一致性
- 图例项必须与图中的颜色/标记/分类**一一对应**，类别数目一致。
- 数值、坐标轴标签、单位必须与数据表一致；改动数据后图应能重绘（数据驱动，不是手写死值）。
- 图例只列图中真正出现的类别，不要多列或少列。

### 第 5 步：导出件与合规检查
- 同时交付：可编辑源文件（SVG）+ 导出件（PNG ≥300 dpi + PDF 矢量）。
- 检查：字体是否嵌入、线宽是否一致、色彩空间是否可打印、分辨率是否达标。
- 用 `verify()` 或手工核对：每个节点/边/图例项都有 source；无未知实体；箭头方向正确；无文字溢出。

### 第 6 步：写 result.json（最关键）
读取 `case.json` 的 `output_contract`，**把其中的每个字段原样复制到 result.json 并用实际结果填充**，并额外补充：

```json
{
  "case_id": "<case_id>",
  "status": "success | partial | failed",
  "...output_contract 中要求的每个字段...": "实际结果",
  "sources": {"<元素id>": "来源位置"},
  "uncertainty": ["不确定或材料缺失的说明"],
  "change_records": [{"what": "...", "why": "...", "source": "..."}],
  "files": ["figure.svg", "figure.png", "figure.pdf"]
}
```

- `status` 必须诚实：完整交付写 success，缺图例/缺导出/部分实体无法确认写 partial，无法运行写 failed。
- 可编辑源文件与导出件都放到 `/app/output/` 下，并在 `files` 中列出。
- **不要伪造材料中没有的科学数据或软件状态**。

## 异常处理
- 来源缺失：标注「材料未提供」，画已知部分，其余留白并说明。
- 描述矛盾：保留矛盾、在 uncertainty 说明，不擅自取舍。
- 字体缺失：换用系统可用字体并在 change_records 记录；不要因此省略文字。
- 导出失败：仍交付可编辑 SVG 作为主产物，status=partial，说明缺哪个导出件。
- 时间/预算紧张：先交付最小可用结果（至少一个可编辑源文件 + result.json），再增量补导出件与检查。

## 交付自检清单（提交前逐项勾选）
- [ ] 每个节点/边/图例项都有来源位置
- [ ] 无材料中不存在的实体/数值/单位
- [ ] 关系方向（激活/抑制/上下游）与材料一致
- [ ] 图例与图中颜色/标记/分类一一对应
- [ ] 同时有可编辑 SVG + PNG + PDF
- [ ] result.json 含 case_id 与 output_contract 全部字段
- [ ] 不确定/缺失/失败均有说明
