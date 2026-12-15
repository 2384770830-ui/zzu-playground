---
name: academic-talk-content-organization
description: 按报告目标、听众、时长、页数与模板组织学术汇报内容：确定叙事顺序、页级重点信息、图表引用与问答准备，把已有内容材料组织成可讲、可核验、可编辑的演示页。当任务要求「按听众/时长组织汇报内容」时使用。
---

# 学术汇报内容组织 Skill

同一份研究，组会要讲方法与进度，答辩要讲创新点与边界，评审要讲结论与证据强度；听众、时长、页数、模板共同约束「哪些内容上页、按什么顺序、每页留一句什么话」。本 Skill 把「目标/听众/时长 → 叙事顺序与重点 → 页级信息 → 问答准备 → 可编辑交付」固化为流程。核心原则：**页数与时长匹配；每页重点服务于目标与听众；图表与页内结论对应；引用/公式编号不错位；有问答准备**。

## 何时使用
- 输入有研究材料 + 明确的目标/听众/时长/页数约束，要求组织汇报内容。
- 任务关键词：汇报组织、audience、时长、页数、叙事顺序、问答准备、组会/答辩/评审。
- 注意区分：本 Skill 负责「内容组织与交付」，不负责论文精读、学术写作成稿、科研绘图素材生产。

## 输入契约（执行时必读）
1. 读 `/input/case.json`（case_id、任务、材料路径、**目标/听众/时长/页数/模板约束**、output_contract）与 `/input/task.md`。
2. **读真实材料**：正文、图表编号、结论与限制逐项定位。
3. 产物写 `/app/output/`，过程写 `/app/work/`。

## 工作流（严格按序）

### 第 1 步：目标—听众—时长画像
- 明确：报告目标（组会进度/答辩创新点/评审结论）、听众（同行/评审/跨领域）、时长与页数。
- 据此决定取舍：
  - 组会：重方法与进度；答辩：重创新点与边界；评审：重结论与证据强度。
  - 跨领域听众：先补背景、少用行话；同行：可直接进方法结果。

### 第 2 步：叙事顺序与页级重点
- 顺序：背景（按听众裁剪）→ 问题 → 方法（压缩到必要）→ 结果（按证据链）→ 结论与限制 → 展望。
- 每页一个重点（标题即结论）；页数≈时长分钟数（约 1 页/分钟）；页数上限时优先保留核心证据页。
- 图表与页内结论对应，图 3/图 4 按叙事顺序安排；公式与引用编号不搬错。

**硬规则**：结论、证据强度、数值、单位来自材料不改写；不确定性（样本量、局限）如实呈现。

### 第 3 步：生成可编辑演示页
用 `scripts/sci_ppt.py`：

```python
import sys; sys.path.insert(0, "/skills/weekly-skill/scripts")
import sci_ppt
out = sci_ppt.build_outline(case_id, "title", "audience: 评审", 15, 12, "material.pdf")
out["sections"] = [
  {"title":"核心结论","bullets":[{"text":"...","source":"p.5"}],"notes":"追问：样本量/对照"},
  ...
]
sci_ppt.build_deck(out, "/app/output/deck.pptx", template="/input/template.pptx")
sci_ppt.render_deck("/app/output/deck.pptx", "/app/output/deck")
sci_ppt.verify(out, "/app/output/deck")
```

### 第 4 步：问答准备（本 Skill 特色）
- 每页备注写「可能追问 + 一句话应对」，尤其结论页与局限页。
- 准备「证据强度说明」：哪些结论有强证据、哪些是推测，供被追问时引用。

### 第 5 步：导出渲染检查
LibreOffice 导出 PDF + 首页 PNG；核对无溢出/乱码、母版/配色/页脚合规、页数与时长匹配；`verify()` 核对页数与 source 覆盖。

### 第 6 步：写 result.json
读 `output_contract`，**原样复制其字段并用实际结果填充**，补充 case_id、status、sources、uncertainty、change_records、files。**不伪造结论**。

## 异常处理
- 听众/时长未明确：按「同行、15 分钟、12 页」默认并在 change_records 说明。
- 材料不完整：只组织可追溯内容，缺失在 uncertainty 说明。
- 导出失败：交付可编辑 PPTX，status=partial。
- 预算紧张：先交付叙事主线 + 页级要点 + result.json，再补渲染。

## 交付自检清单
- [ ] 目标/听众/时长/页数已明确并据此取舍
- [ ] 叙事顺序合理，页数≈时长
- [ ] 每页一个重点，标题即结论
- [ ] 图表/公式/引用编号与页内结论对应
- [ ] 每页备注含追问准备
- [ ] result.json 含 case_id 与 output_contract 全部字段
