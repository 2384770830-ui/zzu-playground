---
name: academic-slides-generate-edit-iterate
description: 从论文或研究材料生成学术 PPT，并支持页级定向编辑与多轮迭代：按指令压缩、扩写、换受众（导师/评审/同行）、换语言改写页面内容而保持术语、数字与引用一致；从论文数据表重绘图表并绑定图注/编号/单位（区分可重绘与只能引用原图）；可直接编辑给定起始 deck 而不碰母版；编辑只作用于目标页；版本快照、逐页 diff 与回退保证任何交付版可复现；模板真实继承，校验与 PDF/PNG 导出。适用于组会、开题、答辩、评审与基金汇报的 PPT 生成和迭代修改任务。
---

# 学术 PPT：生成、页级编辑与版本迭代

科研人员反复把同一份材料翻译成幻灯片，难点在取舍、重排与多轮修改：哪些结果单独占页、方法压到几条、改一页不能顺手改坏母版和后面所有页、多轮后要能回到上一版并说清哪版是交付版。本 Skill 把「材料 → 页序骨架 → 模板忠实成稿 → 页级定向编辑 → 版本快照/diff/回退 → 校验导出」固化为可复现流程。

## 1. 输入与运行契约

1. 读 `/input/case.json` 与 `/input/task.md`，记录 `case_id`、材料、模板、可选起始 deck、听众/时长/页数、`output_contract`。
2. 列出 `/input` 实际文件并读取；不按文件名补造内容；数字、图注、引用编号以原文为准，不按印象取整。
3. 过程写 `/app/work`；最终写 `/app/output`。`result.json` 含 `case_id` 与全部 `output_contract` 字段，补 `status`、`sources`、`uncertainty`、`change_records`、`files`、`export_checks`。
4. Skill 根目录通常 `/skills/weekly-skill`，脚本在 `scripts/`。

## 2. 页序骨架与成稿

- `build_outline(case_id, title, audience, duration_min, target_slides, source)` 后按论文主线填 `sections`：每页 `title`、`role`（background/method/results/discussion/limitations/conclusion/section）、`bullets[{text,source,value}]`、`refs[{kind,id,anchor}]`、`anchor`、`notes`。
- `build_deck(outline, out, template=...)`：每页挂模板真实版式（封面/正文/节页语义匹配，封面不复用于正文），标题正文写占位符，页脚配色不覆盖，正文≥12pt，单页≤7 条、每条≤120 字，备注写入 `notes_slide`，输出 `.lineage.json` 逐页证据映射。

## 3. 页级定向编辑（核心）

`edit_slide(deck, slide_number, new_bullets/new_title/new_notes, reason)`：

- 只改目标页占位符与备注，母版、版式、其他页**一律不动**；返回实际变更页列表（必须等于目标页）与前后 diff。
- 改写规则（均为脚本函数，原文/数值不被改写）：
  - `compress_bullets(bullets, max_bullets, max_chars)`：压缩要点数与长度。
  - `retarget_bullets(bullets, audience)`：换受众 advisor/reviewer/peers，加对应侧重点，保留来源与数值。
  - `expand_bullets(bullets, extra_points)`：扩写只追加**带 source** 的支撑要点；无来源抛错，结果超过单页上限抛错（应拆页而非硬塞）。
  - `translate_bullets(bullets, glossary)`：中→英机械翻译，数字、符号、`Fig./Table` 引用原样保留；词表外未译项以 `untranslated` 返回，交由 LLM/人工补译，**不臆造术语**。
- 数值不重打：bullet 带 `value` 时成稿与改写均从 source 取值；图注、编号与论文一致，示意图不得当实验数据。
- **起始 deck 适配**：`adapt_starting_deck(start_path, out_path, edits)` 在既有 deck 上按 `{slide,title?,bullets?,notes?,reason}` 编辑：不新增页、不改母版，返回实际变更页与每页版式，供 diff/回退串联。

## 3b. 图表插入（重绘 vs 引用原图）

`insert_chart(slide, chart_spec, out_png)`：

- `mode="redraw"`：仅当有真实数据点（每点带 `source`）时用 matplotlib 重绘柱/线图，标注数值、坐标轴、单位；图注绑定 `figure_ref{id,anchor}` 与 caption，编号与论文一致。
- `mode="cite_original"`：原图为位图无法取数、或任务要求引用原图时，**不插入任何臆造曲线**，仅记录引用并说明未重绘。
- 中文字体自动回退，避免方框。示意图不得当实验数据；数据表数值不改写、不按印象取整。

## 4. 版本迭代

- `snapshot(deck, version_dir, label)`：每轮修改前快照，`index.json` 记录标签与来源。
- `diff_decks(a, b)`：逐页对比两版，输出变更页与前后文本。
- `rollback(version_dir, label, restore_to)`：恢复到任意快照，恢复后 diff 为零。
- `change_records` 记录每轮：改了哪页、为什么改、依据哪条指令；交付版标明标签。

## 5. 校验与导出

`verify(deck, outline, template)` 检查：版式属于模板、每页有 anchor/refs/source、要点数与长句上限、字号下限。`render_deck` 用 LibreOffice 导出 PDF 与首页 PNG，失败如实记录。导出后核对字体未替换、文字未溢出、图片未裁。

## 6. 诚实状态与异常

`status`：`success` / `partial` / `failed`，partial 列明缺失。论文缺图、图片为位图无法取数、模板槽位不足、字体缺失、页数超限、导出失败分别说明并保留已证实部分。不编造分数、软件状态或数据。预算紧张时优先 骨架+证据映射 → 可编辑 deck → result.json → PDF/PNG → 美化。

## 7. 交付前检查

页序叙事角色明确；每页可回溯论文；数字/图注/引用与原文一致；重绘图表有真实数据来源、引用原图未臆造曲线；编辑只改目标页且母版未动；起始 deck 适配未新增页未改母版；版本快照、逐页 diff、回退记录齐全；模板真实继承；导出 PDF/PNG 正常；输出字段完整。`examples/minimal_demo.py` 为合成示例，非正式案例答案。
