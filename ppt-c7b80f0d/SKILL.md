---
name: paper-to-template-faithful-academic-slides
description: 把论文或研究材料转为主线成立、证据可追溯、模板合规且可编辑的学术 PPT。提取研究问题/方法/证据/限制形成页序叙事，为每页保留图表编号与论文定位，生成与页面文字分离的讲解备注，在指定母版/版式内排版并校验导出渲染。适用于组会、会议、开题/结题与基金汇报的论文转 PPT 任务，支持给定模板与起始 deck 的适配编辑。
---

# 论文转学术 PPT（模板忠实 + 证据可追溯）

论文是连续叙述，PPT 是页级离散表达：一页一个主张，主张背后挂着论文里的某张图/表/结论。本 Skill 把「论文 → 主线大纲 → 页级证据映射 → 模板忠实生成 → 讲解备注 → 校验导出」固化为可复现流程。核心原则：主线与论文贡献一致而非按段落搬运；每页可回溯到论文图/表/章节/数据；成品在指定模板与软件中可打开、播放、编辑并复跑同版式。

## 1. 输入与运行契约

1. 读 `/input/case.json` 与 `/input/task.md`，记录 `case_id`、论文材料、模板路径、可选起始 deck、听众/时长/页数、`output_contract`。
2. 列出 `/input` 实际文件并读取：PDF 用文本与渲染工具核对（图表编号、数值、单位）；模板用 `inspect_template` 盘点；既有 deck 逐页读取。不得按文件名或标签补造内容。
3. 过程写 `/app/work`；最终写 `/app/output`。
4. `result.json` 含 `case_id` 与 `output_contract` 全部原字段，补 `status`、`sources`、`uncertainty`、`change_records`、`files`、`export_checks`。
5. Skill 根目录通常 `/skills/weekly-skill`，脚本在 `scripts/`；路径不同以实际 `SKILL.md` 所在目录为根。

## 2. 论文主线提取（先大纲后排版）

从论文识别问题、核心做法、关键证据、结论与限制，形成页序可讲的叙事骨架，写入 `outline.json`。每个 section 记录：

- `title`、`role`（background/method/results/discussion/limitations/conclusion）
- `claim`：本页主张（一句话）
- `bullets`：可讲述短语，每条带 `source`（论文章节/页码）
- `refs`：本页引用的图/表/公式 `{kind,id,anchor}`，编号与正文一致，不引用不存在的图表
- `notes`：讲解备注（过渡、强调点、被问到的补充证据），**不重复页面文字**

主结论与支撑细节分层；示意图不得当作实验数据展示；他人结果与本文结果明确区分；数值与单位搬运不改写。

**论文登记表（防止引用错位与编造数值）**：用 `paper_registry(figures, tables, facts)` 记录论文实际存在的图/表编号与数值事实。`verify` 据此拒绝：引用论文中不存在的图/表（含要点文本里出现的 `Fig.x`/`Table x`）、论文事实列表里没有的数字（防止按印象取整或编造）、方法/背景页把示意图当实验数据呈现（`presents_as="data"`）。

**段落→可讲述要点**：`paragraph_to_bullets(paragraph, max_bullets=4, max_chars=80, source)` 把密集段落转成短要点，保留原文数字与图表引用，长句在子句边界截断并报告。单页要点上限 5 条。

**讲解备注结构**：备注须包含过渡、强调点、被追问时的补充证据三要素；`check_notes_structure` 缺哪项报哪项（warning），与「备注重复页面文字」检查并用。

**页面插图与页数上限**：section 可带 `image`+`caption`+`figure_ref`，插入时保持宽高比、图文分栏、图注在图下，body 不会漂入标题带（verify 几何检查）。`target_slides` 为硬上限，超出直接报错要求合并页面。

## 3. 模板忠实生成

调用 `scripts/paper_deck.py` 的 `build_deck(outline, out, template=...)`：

- 每页 `slides.add_slide(layout)` 挂到模板真实版式；封面用 cover 版式、正文用 content 版式、节页用 section 版式，**封面版式不得被正文复用**。
- 标题/正文写入占位符；页脚/配色/母版来自模板，不覆盖。
- 保留模板的占位符、字号层级、配色与页脚规则；长标题/多图/大表格在版心内排布，不靠压小字号硬塞（正文 ≥12pt）。
- 若有起始 deck 且任务要求适配编辑，则在其版式基础上修改并记录变更，不另起空白版式。

## 4. 页级证据映射与讲解备注

- 每页在 `inheritance.json` 记录版式、角色、`refs`、`anchor`，使「第 N 页 ↔ 论文某图/表/章节」可逐条核对。
- 备注写入 `notes_slide`，与页面文字分离；`verify` 计算备注与页面文字的重合度，重合过高（仅复述页面）视为缺陷。

## 5. 校验与导出渲染

`verify(outline, deck, template=...)` 检查：版式属于模板、标题/正文在占位符、每页有 anchor/refs/source、单页要点数与长句溢出风险、正文字号下限、备注重复度；输出 `deck.check.json` 与逐页记录。

`render_deck(pptx, out)` 用 LibreOffice 导出 PDF 与首页 PNG；记录渲染器与返回码；导出失败如实报告，不伪造成功。导出后核对字体未替换、图形与项目符号未崩坏。

## 6. 诚实状态

`status`：`success`（deck+证据映射+检查+导出齐全）、`partial`（有可用成果但列明缺失）、`failed`（无可用 deck，保留错误与已抽取大纲）。不编造分数、软件状态或论文数据。

## 7. 异常与预算

- 图表无法提取/公式为图片/PDF 加密：保留可证实内容，标记无法核验项。
- 模板占位符不足：选语义最近版式并记录替代。
- 字体缺失：用可用字体并记录替换，检查导出崩版。
- 页数超限：合并支撑细节页、保留主线必需页。
- 预算紧张：优先 主线大纲+证据映射 → 可编辑 deck → result.json → PDF/PNG → 美化；每次修改后重跑校验。

## 8. 交付前检查

逐项确认：主线与论文贡献一致；每页可回溯论文图/表/章节；图表编号与正文一致、示意图未当数据；备注与页面分离不重复；模板版式真实继承、页脚配色未覆盖；导出 PDF/PNG 真实生成且字体未崩；输出字段完整；不确定性与修改记录齐全。`examples/minimal_demo.py` 为合成示例，非正式案例答案。
