---
name: audience-and-duration-aware-academic-talk
description: 按报告目标、听众与时长组织学术汇报：把汇报目的转成可检查目标（决定页数、时长与结论强度），按听众画像决定背景比例、术语解释深度与证据深度，从时长预算推导页数并逐页分配秒数，在问题—方法—结果—结论骨架上安排叙事，为每页确定唯一主张并标注证据强度（强度必须绑定量化来源），预判机制/数据/对照/局限类追问并绑定可引用页面与备用页，生成模板忠实、可编辑、带讲解备注的演示文件。适用于组会、答辩、评审、合作者同步与会议报告的内容组织任务。
---

# 按听众与时长组织学术汇报

同一份研究，组会要讲清方法与进度，答辩要讲清创新点与边界，评审要讲清结论与证据强度。本 Skill 先把「目标、听众、时长」变成可检查的约束，再决定哪些内容上页、按什么顺序讲、每页留一句什么话、被追问时答什么。核心原则：每个论断能在源材料找到位置；叙事顺序服务于指定听众与时长；取舍过程可被他人复核。

## 1. 输入与运行契约

1. 读 `/input/case.json` 与 `/input/task.md`，记录 `case_id`、材料、模板、可选起始 deck、**听众、时长、页数上限**、报告目标、`output_contract`。
2. 列出 `/input` 实际文件并读取；数字、图表引用以原文为准，不按印象取整。
3. 过程写 `/app/work`；最终写 `/app/output`。`result.json` 含 `case_id` 与全部 `output_contract` 字段，补 `status`、`sources`、`uncertainty`、`change_records`、`files`、`export_checks`。
4. Skill 根目录通常 `/skills/weekly-skill`，脚本在 `scripts/`。

## 2. 报告目标 → 可检查目标

`build_plan(case_id, title, goal, audience, duration_min, source)`。`goal` 取：`convince novelty` / `show progress` / `justify conclusion` / `share update`。每个目标绑定**必需叙事角色**与**结论强度上限**（如 share update 不得标 strong）。缺目标或听众类型直接报错，不猜。

## 3. 听众 → 内容深度

`AUDIENCE_PROFILES` 定义 group_meeting / defense / review_panel / collaborators / conference 的背景比例、术语解释深度、证据深度与关注点。脚本据此检查：

- 背景页秒数占比不得超过该听众比例 + 15%（会议报告一半时间讲背景会被标记）；
- 术语深度为 high 的听众，页面须带 `term` 要点，否则告警；
- 证据深度为 high 的听众，方法/结果页须有量化引用，否则告警。

## 4. 时长 → 页数与逐页秒数

`plan_slide_count(duration_min, audience)` 扣除问答与约 10% 缓冲，按听众背景比例加权的每页秒数推导内容页数；每页按叙事角色分配秒数（背景 60s、方法 90s、结果 90s、结论 60s、节页 15s、封面 20s）。`check_plan` 校验：页数不超预算、总秒数不超时段。页数与讲述时长由此挂钩，不能脱节。

## 4b. 双向时间预算、听众知识声明与取舍记录（本版新增）

- **双向时间预算**：计划总秒数不得超过时隙的 90%，也不得低于 60%——过少说明内容撑不起报告时长；报告 `slot_fill`。
- **听众知识声明**：`declare_knowledge(plan, already_knows, does_not_know)` 显式声明听众已知/未知；背景页若重讲已知项、或全篇未覆盖未知项，均报错。背景深度成为决策而非默认。
- **取舍记录**：`record_cut(plan, item, reason)` 记录刻意不讲的内容及理由；无记录给出 warning。附录页展示每页秒数与占时隙比例、总时长、以及「Left out」清单。
- **计划检查并入 deck 校验**：`verify_deck` 现在合并 `check_plan` 的全部规则（目标角色、Q&A 类别、引用页码、时间预算、听众知识、取舍），并返回 `slot_fill`/`audience_knowledge`/`cuts`。

## 5. 叙事顺序与逐页重点

- 骨架 `background → gap → method → results → discussion → limitations → conclusion`，按目标取舍角色，不按论文目录逐节搬运。
- 每页**唯一主张**：`make_claim(paragraph)` 把一段源文字压成一句可讲的结论，保留原文数字与图表引用；`check_claim_fidelity` 检查主张里的数字/引用是否都来自原文，防止改写。
- `add_section(...)` 要求：角色合法、有源锚点、每条要点带 source、要点数 ≤6、**证据强度与目标上限匹配**；`evidence="strong"` 必须附表/图/公式/数据引用，否则拒绝。
- 标题以 `[strong|moderate|weak]` 标注证据强度；备注写入主张、强度、锚点与秒数。

## 6. 问答准备

`add_question(plan, kind, question, answer_points, cite_slide, backup)`：

- `kind` 取 mechanism / data / controls / limitations；`check_plan` 要求至少覆盖 data 与 limitations。
- **口径一致**：答案中的量化数字必须出现在引用页上，引用的图表必须在该页 refs 中，否则拒绝——避免问答时说出页面上没有的新数字。
- `backup=True` 生成备用页；引用页索引越界被标记。

## 7. 生成、校验与导出

`build_deck(plan, out, template=...)`：封面与正文挂模板真实版式（封面不复用于正文），标题正文写占位符，正文 ≥12pt，输出 `.plan.json` 记录逐页角色/主张/强度/锚点/秒数。`verify_deck` 检查版式归属、字号、每页有备注。导出用 LibreOffice 生成 PDF/PNG（见示例），失败如实记录。

## 8. 诚实状态与异常

`status`：success / partial / failed；论文缺图、图表分辨率不足、公式丢失、模板与内容冲突、字体缺失、导出失败、超时分别说明并保留已证实部分。预算紧张时优先 目标/听众/时长约束 → 大纲与证据 → 可编辑 deck → result.json → PDF/PNG。

## 9. 交付前检查

目标必需角色齐全；背景比例符合听众；页数与总秒数在时段内；每页唯一主张且数字可追溯；strong 结论有量化来源；Q&A 覆盖 data/limitations 且口径与页面一致、引用页有效；模板真实继承；导出正常。`examples/minimal_demo.py` 为合成示例，非正式案例答案。
