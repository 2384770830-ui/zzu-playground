---
name: academic-slide-generation-and-editing
description: 生成与编辑学术 PPT 页面：把研究材料组织成页级主张，控制每页要点数量与图表插入，按模板生成可编辑演示文件，支持迭代改稿（改一页不破坏母版与其他页），并交付渲染预览与可复核的来源映射。当任务要求生成或编辑学术演示页面时使用。
---

# 学术 PPT 生成与编辑 Skill

本 Skill 覆盖学术页面的生成、内容编辑、图表插入与演示稿迭代。核心原则：**每页要点数让听众跟得上（一页一条主结论，要点≤5 条）；关键数字与图注来自原文不抄错；图表位置放真实图表不占位；改一页不破坏母版与其余页；导出后字体不替换、文字不溢出**。

## 何时使用
- 输入有研究材料，要求生成/编辑学术演示页面（组会、开题、答辩、评审）。
- 任务关键词：学术 PPT 生成、编辑、改稿、图表插入、页面迭代。
- 注意区分：本 Skill 负责页面级生成与编辑，不负责论文精读结论、科研绘图素材生产。

## 输入契约（执行时必读）
1. 读 `/input/case.json`（case_id、任务、材料/模板/起始 PPT 路径、页数/听众/时长约束、output_contract）与 `/input/task.md`。
2. **读真实材料**：正文、图注、表注逐项定位；若提供起始 PPT（起始 deck），真实读取其内容与母版，编辑时保留。
3. 产物写 `/app/output/`，过程写 `/app/work/`。

## 工作流（严格按序）

### 第 1 步：材料要点抽取
从材料提取可上页的要点，每项带来源（页/图号/表号）：
- 结论性主张（一页一条主结论）
- 支撑证据（图表/数字/引用）
- 方法与限制

**硬规则**：数字、单位、图注来自原文不抄错/取整；不凭空生成曲线或占位图。

### 第 2 步：页级编排
- 每页 ≤5 个要点，每条一句话；一页一个主结论。
- 图表紧跟其支撑的结论页；图表位置与正文引用一致。
- 字号在目标尺寸下可读（正文 ≥18 pt，标题更大），宁可删要点不可压字号硬塞。

### 第 3 步：生成/编辑可编辑 PPT
用 `scripts/sci_ppt.py`（python-pptx）。生成新 deck 用 `build_deck`；编辑已有 deck 时，**在 python-pptx 中加载起始 PPT 并只改目标页**，不动母版与其他页：

```python
import sys; sys.path.insert(0, "/skills/weekly-skill/scripts")
import sci_ppt
out = sci_ppt.build_outline(case_id, "title", "audience", 15, 12, "material.pdf")
out["sections"] = [{"title":"结论1","bullets":[{"text":"...","source":"p.4"}],"notes":"..."}, ...]
sci_ppt.build_deck(out, "/app/output/deck.pptx", template="/input/template.pptx")
sci_ppt.render_deck("/app/output/deck.pptx", "/app/output/deck")
sci_ppt.verify(out, "/app/output/deck")
```

改稿原则：每次修改保留版本记录（change_records）；母版/配色/页脚不被覆盖；改一页不影响其他页。

### 第 4 步：图表插入
- 插入真实图表（提取自材料）；图注与正文一致。
- 图片不拉伸变形、不裁切关键区域。

### 第 5 步：导出渲染检查
- LibreOffice 导出 PDF + 首页 PNG；核对无文字溢出、无字体替换（中文方框）、图片完好、版式一致。
- `verify()` 核对页数、每页要点有 source。

### 第 6 步：写 result.json
读 `output_contract`，**原样复制其字段并用实际结果填充**，补充 case_id、status、sources、uncertainty、change_records、files。**不伪造内容**。

## 异常处理
- 起始 deck 存在但内容与材料冲突：保留可追溯的部分，冲突在 uncertainty 说明。
- 模板/字体缺失：记录并回退到 16:9 默认 + 可用中文字体。
- 导出失败：交付可编辑 PPTX，status=partial。
- 预算紧张：先交付要点正确的最小 deck + result.json，再补图与渲染。

## 交付自检清单
- [ ] 每页 ≤5 要点、一个主结论
- [ ] 数字/图注来自原文，无占位图/伪造曲线
- [ ] 图表与结论对应、位置正确
- [ ] 改页不破坏母版与其他页，有版本记录
- [ ] 导出 PDF/PNG 无溢出/乱码/裁切
- [ ] result.json 含 case_id 与 output_contract 全部字段
