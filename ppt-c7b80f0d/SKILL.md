---
name: paper-to-academic-slides
description: 把论文或研究材料转成结构清楚、证据可追溯、可编辑并符合模板要求的学术 PPT：提取研究问题/方法/结果/限制形成主线，设计页级主张与图表引用，按给定模板生成可编辑演示文件与讲稿备注，并为每页内容保留来源定位并检查导出渲染。当任务要求「论文转 PPT / 根据论文做汇报」时使用。
---

# 论文转学术 PPT Skill

论文是连续叙述，PPT 是页级离散表达：一页一个主张，主张背后挂着论文里的图/表/结论，还要在给定模板里排得下、讲得通。本 Skill 把「论文 → 主线 → 页级主张 → 可编辑 PPT → 导出核验」固化为流程。核心原则：**每页一个主张，主张可回溯到论文具体位置；图表编号与正文引用一致；数值与单位不得改写；模板母版/版式真实套用；导出渲染正确**。

## 何时使用
- 输入有论文/研究材料，要求产出学术汇报 PPT（组会、开题、答辩、评审）。
- 任务关键词：论文转 PPT、presentation、汇报、slides、deck。
- 注意区分：本 Skill 不负责论文精读结论、科研绘图本身、学术写作润色。

## 输入契约（执行时必读）
1. 读 `/input/case.json`（case_id、任务、论文/材料路径、模板路径、听众/时长/页数约束、output_contract）与 `/input/task.md`。
2. **读真实论文/材料**：PDF 用 `pdf-text-tool` 提取正文、图注、表注；图用 `pdf-render-tool` 查看；记录图表编号与正文引用位置。
3. 若提供模板 `.pptx`，**真实读取其母版与版式**（用 python-pptx 读 slide layouts），不要丢弃。
4. 产物写 `/app/output/`，过程写 `/app/work/`。

## 工作流（严格按序）

### 第 1 步：提取主线（先主线后分页）
从论文提取，每项带来源定位（页/段/图号/表号）：
- 研究问题（background + gap）
- 方法（关键设计，压缩到必要）
- 结果（哪些图/表支撑哪个结论）
- 限制与结论（证据强度）

**硬规则**：
- 图表编号与正文引用一致；引用图 3 时该图必须真实存在且内容对应。
- 数值、单位、结论不得改写、取整或凭空生成；示意图不得当实验数据展示。
- 材料矛盾/缺失时记录并在 uncertainty 说明。

### 第 2 步：页级主张与叙事顺序
- 每页一个主张（标题即结论，正文只放支撑该主张的证据）。
- 顺序：问题→方法→结果（按证据链）→结论与限制；图 3 与图 4 谁先出现按叙事逻辑，不按论文页码硬排。
- 页数/时长约束：约 1 分钟 1 页；给定页数上限时优先保留核心证据页。

### 第 3 步：生成可编辑 PPT
用 `scripts/sci_ppt.py`（python-pptx，真实文本框架 + 备注 + 模板版式）：

```python
import sys; sys.path.insert(0, "/skills/weekly-skill/scripts")
import sci_ppt
out = sci_ppt.build_outline(case_id, "talk title", "audience", duration_min, target_slides, "paper.pdf")
out["sections"] = [
  {"title":"问题","bullets":[{"text":"...","source":"paper p.1"}],"notes":"..."},
  {"title":"结果","bullets":[{"text":"图3显示...","source":"paper fig.3"}],"notes":"..."},
]
sci_ppt.build_deck(out, "/app/output/deck.pptx", template="/input/template.pptx")  # 有模板则传
sci_ppt.render_deck("/app/output/deck.pptx", "/app/output/deck")   # -> PDF + PNG
sci_ppt.verify(out, "/app/output/deck")
```

若 python-pptx 缺失：`pip install python-pptx`。若需改母版/版式，用真实 layout 占位符（title + body），不覆盖母版配色与页脚。

### 第 4 步：图表与备注
- 图表：插入真实图表（从材料提取或引用图号），不放占位图/凭空生成的曲线；图注与正文一致。
- 备注（speaker notes）：写「这一页要强调什么/可能的追问」，不重复页面文字。

### 第 5 步：导出渲染检查
- 用 LibreOffice（office-renderer）导出 PDF 与首页 PNG 预览。
- 核对：文字无溢出、字号可读、字体未替换（无中文方框）、图片未裁切、母版/配色/页脚符合模板。
- 用 `verify()` 核对页数≤上限、每页每个要点都有 source。

### 第 6 步：写 result.json
读 `output_contract`，**原样复制其字段并用实际结果填充**，补充 case_id、status（success/partial/failed）、sources、uncertainty、change_records、files（deck.pptx/.pdf/.png）。**不伪造论文内容**。

## 异常处理
- 论文部分缺失：只做可追溯部分，缺失在 uncertainty 说明。
- 模板缺失：用 16:9 默认版式，change_records 记录「无模板」。
- 字体缺失/中文方框：换可用中文字体并记录。
- 导出失败：交付可编辑 PPTX，status=partial。
- 预算紧张：先交付主线清晰的最小 PPT + result.json，再补图与渲染。

## 交付自检清单
- [ ] 每页一个主张，主张可回溯到论文位置
- [ ] 图表编号与正文引用一致，无占位图/伪造图
- [ ] 数值与单位未改写
- [ ] 模板母版/版式真实套用（有模板时）
- [ ] 有讲稿备注，且不重复页面文字
- [ ] 导出 PDF/PNG 无溢出/乱码/裁切
- [ ] result.json 含 case_id 与 output_contract 全部字段
