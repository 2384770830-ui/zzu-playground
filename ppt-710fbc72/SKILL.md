---
name: academic-slide-template-and-format-adaptation
description: 完成学术 PPT 的模板套用与格式适配：真实继承母版/版式/占位符，统一字体、配色、页脚，适配图表图片不变形，批量一致地套用到整册，并检查导出渲染。当任务要求「套模板 / 统一格式 / 模板适配」时使用。
---

# 学术 PPT 模板与格式适配 Skill

本 Skill 覆盖模板套用、版式约束、字体颜色、图表适配与批量一致性。核心原则：**指定模板被真实套用（母版、版式、占位符继承关系可查）；页内内容与源论文/图表对得上；整册版式一致；导出渲染可逐页核对**。判断是否做对，不看生成了多少页，而看「母版是否真正继承、内容是否对得上、能否复跑核对」。

## 何时使用
- 输入有内容材料 + 指定模板（.pptx），要求套模板、统一格式、批量适配。
- 任务关键词：模板套用、格式适配、母版、版式、占位符、字体、配色、页脚、批量一致。
- 注意区分：本 Skill 负责模板/格式，不负责论文精读结论、科研绘图素材生产。

## 输入契约（执行时必读）
1. 读 `/input/case.json`（case_id、任务、材料路径、**模板路径/起始 deck 路径**、output_contract）与 `/input/task.md`。
2. **真实读取模板**：用 python-pptx 读取 slide master 与 slide layouts、占位符类型、主题字体/配色；不要只改封面与前三页。
3. 产物写 `/app/output/`，过程写 `/app/work/`。

## 工作流（严格按序）

### 第 1 步：模板资产盘点
读取模板并记录：
- 母版（master）与版式（layouts）列表、每个版式的占位符（title/body/picture/footer）。
- 主题字体（标题/正文中英文字体）、配色、页脚、编号位置。

### 第 2 步：内容与版式映射
- 每类内容选对应版式：封面→title layout，正文→title+content，图表→带 picture 占位符的版式。
- **通过占位符写内容**，不新建文本框硬套；保持母版继承（页面版式指向对应 layout）。
- 字体/配色/页脚跟随主题，不逐页硬编码覆盖。

### 第 3 步：批量一致生成/适配
用 `scripts/sci_ppt.py`（python-pptx，传模板路径以复用其版式）：

```python
import sys; sys.path.insert(0, "/skills/weekly-skill/scripts")
import sci_ppt
out = sci_ppt.build_outline(case_id, "title", "audience", 15, 12, "material.pdf")
out["sections"] = [{"title":"...","bullets":[{"text":"...","source":"p.1"}],"notes":"..."}, ...]
sci_ppt.build_deck(out, "/app/output/deck.pptx", template="/input/template.pptx")
sci_ppt.render_deck("/app/output/deck.pptx", "/app/output/deck")
sci_ppt.verify(out, "/app/output/deck")
```

- 若内容来自已有 deck，加载后逐页按模板重映射，**整册一致**，不只修前几页。
- 图表图片：保持宽高比缩放，不拉伸变形；图号与正文引用一致。

### 第 4 步：导出渲染检查（重点）
- LibreOffice 导出 PDF + 首页 PNG。
- 核对：母版/版式继承是否可查；字体未替换（无中文方框）；文字无溢出（不靠压字号硬塞）；图片未丢失/裁切；页脚/编号/配色统一。
- 记录可复跑步骤，便于他人逐页核对。

### 第 5 步：写 result.json
读 `output_contract`，**原样复制其字段并用实际结果填充**，补充 case_id、status、sources、uncertainty、change_records、files。**不伪造内容**。

## 异常处理
- 模板无对应版式：用最接近的版式，change_records 说明。
- 字体缺失：用主题字体或系统可用中文字体，change_records 记录替换。
- 内容超出占位符：删减要点而非压字号；仍超则记录 overflow 并在 uncertainty 说明。
- 导出失败：交付可编辑 PPTX，status=partial。

## 交付自检清单
- [ ] 母版/版式/占位符真实继承（可查）
- [ ] 整册字体/配色/页脚一致，不只修封面与前几页
- [ ] 图表不变形、图号与正文一致
- [ ] 导出 PDF/PNG 无字体替换/溢出/图片丢失
- [ ] 复跑步骤完整，可逐页核对
- [ ] result.json 含 case_id 与 output_contract 全部字段
