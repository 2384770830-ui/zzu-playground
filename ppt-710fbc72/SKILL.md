---
name: template-faithful-academic-slides
description: 把论文或研究材料套入指定 PowerPoint 模板，生成真正继承母版与版式的可编辑学术演示文件，并完成图表等比适配、整册一致性校验和 PDF/PNG 导出核对。适用于模板套用、版式约束、字体颜色、图表适配、批量一致性和导出渲染任务。
---

# 模板忠实的学术 PPT 适配

目标是让每一页都真实继承指定模板的母版与版式，同时保证内容可追溯到源材料。判断是否做对，不看生成了多少页，而看三件事：模板继承关系可查、页内内容与源材料一致、整册可复跑并逐页核对。

## 1. 输入与运行契约

1. 读取 `/input/case.json` 与 `/input/task.md`，记录 `case_id`、模板路径、起始 deck（如有）、听众、时长、页数、语言、必交产物和 `output_contract`。
2. 列出 `/input` 实际文件。用 python-pptx 打开模板和起始 deck，读取真实的母版、版式、占位符、主题字体与配色；不得根据文件名假设模板结构。
3. 论文用 PDF 文本与渲染工具交叉核对；图表记录图号、表号、单位和正文引用位置。
4. 过程文件写入 `/app/work`，最终产物写入 `/app/output`。`result.json` 必须包含 `case_id` 与 `output_contract` 的全部原字段，并补充 `status`、`sources`、`uncertainty`、`change_records`、`files`、`template_inheritance`、`export_checks`。
5. 本 Skill 安装根目录通常为 `/skills/weekly-skill`，脚本在 `scripts/`。若路径不同，以实际 `SKILL.md` 所在目录为根。

## 2. 模板盘点（决定后续所有页）

先运行 `scripts/ppt_adapt.py` 的 `inspect_template`，保存 `/app/work/template_report.json`：

- 每个 slide layout 的名称、索引、占位符类型与位置；
- 主题字体（标题/正文、中英文）和主题色；
- 页脚、页码、日期占位符是否存在；
- 起始 deck 若存在，逐页记录其使用的 layout、已有内容和需要保留的元素。

把内容类型映射到版式：封面→标题版式，章节过渡→章节版式，正文→标题+内容版式，图表→带图片占位符的版式。模板缺少所需版式时，选择语义最接近的版式并在 `uncertainty` 与 `change_records` 中说明，不得改用空白版式冒充套用。

## 3. 内容与证据映射

在写页面前建立页级证据表 `/app/work/evidence_map.json`：

- 每页一条：页码、版式名、页级主张、要点、引用的图/表/章节、来源定位；
- 数字、单位、结论必须来自源材料，不改写、不取整、不臆造；示意图不得当作实验数据；
- 图表引用使用源材料的真实编号，正文与图注一致；
- 备注写讲解要点与可能的追问，不重复页面文字。

页数与时长匹配（通常约 1 页/分钟），超出时优先保留核心证据页，不靠压缩字号塞内容。

## 4. 生成：通过版式与占位符写入

调用 `scripts/ppt_adapt.py`：

```python
import sys
sys.path.insert(0, "/skills/weekly-skill/scripts")
import ppt_adapt

report = ppt_adapt.inspect_template("/input/template.pptx", "/app/work/template_report.json")
outline = ppt_adapt.build_outline(case_id, title, audience, duration_min, target_slides, source)
outline["sections"] = [...]          # 来自证据表
deck_path = ppt_adapt.build_deck(outline, "/app/output/deck.pptx", template="/input/template.pptx")
checks = ppt_adapt.verify(outline, deck_path, template="/input/template.pptx")
render = ppt_adapt.render_deck(deck_path, "/app/output/deck")
```

规则：

- 每页通过 `slides.add_slide(layout)` 挂到模板的真实版式，再向占位符写入文本；不得新建空白版式后手工模仿样式。
- 字体、字号层级、颜色跟随主题；需要强调时使用主题强调色，不逐页硬编码覆盖母版。
- 文本框溢出时优先删减要点或调整版式，不把字号压到不可读；确需调整时在 `change_records` 记录原值、新值与原因。
- 图表按容器等比缩放，保持宽高比，不拉伸变形；矢量图与位图混排时统一视觉尺寸与编号样式。
- 只修改目标页时，加载起始 deck 并保留其他页的 layout、元素与备注。

## 5b. 节页、图页、表格页与长标题（版面适配）

- **节页**：`role="section"` 优先用模板的分节版式（section/divider）；模板无分节版式时退回正文页并记录。
- **图页（占位符优先）**：单图优先选用模板中带 `PICTURE` 占位符的版式（如 Picture with Caption），把图插入该占位符（原生保持宽高比），要点进 BODY 占位符、图注进图注占位符；模板无此类版式时才退回 body 区域按 55/45 图文分栏摆放。
- **多图并列**：`images=[...]` 按图数选择内容占位符数量**最接近**图数的版式（2 图→2 列、3 图→3 列），每图插入各自占位符并保持宽高比，`captions` 逐图写图注。选择器按**占位符结构**而非版式名称匹配，模板命名不规范时仍能正确路由。
- **表格页**：优先选用含 OBJECT 占位符的版式，表格插入该占位符框内；字号从 14pt 逐级缩小直到行高放得下，**不低于 10pt**。
- **表格页**：`table`（二维列表）插入 body 区域，字号从 14pt 逐级缩小直到行高放得下，**不低于 10pt**；放不下则 verify 报错，应拆表而非再缩字。
- **长标题**：`_fit_title` 逐步缩字号（不低于 14pt）直到两行内放得下，记录实际 `title_pt`。
- 溢出估算在图页会扣除图注高度，避免误判。

## 5. 校验：继承、溢出与一致性
模板约束校验（verify 额外检查）：**母版 shape 数不变**（页脚/品牌标识未丢）；正文字页版式一致（节页与封面不计入）；导出 PDF 用 `pdffonts` 核验**字体全部嵌入**，未嵌入即报错——对应「字体未嵌入导致中文变方框」的失败模式。


`ppt_adapt.verify` 检查：

- 每页的 `slide_layout` 是否属于模板，记录 layout 名称与索引；
- 标题与正文是否写入占位符，而非游离文本框；
- 文本长度是否超出占位符容量（按字符数与版心估算），字号是否低于可读下限；
- 图片宽高比与源文件是否一致；
- 页脚、页码、标题位置和字号层级是否整册一致；
- 每页要点是否都有来源定位。

检查结果写入 `/app/output/deck_check.json`。技术检查不证明科学内容正确，科学判断仍需对照源材料。

## 6. 导出与记录

用 LibreOffice（平台 `office-renderer`）导出 PDF 与首页 PNG，核对字体未被替换、无文字溢出、图片未丢失、版式与 pptx 一致。导出失败时仍交付 pptx，并把状态标为 `partial`，写明失败的导出件。

`change_records` 至少包含：页码、修改类型、原值、新值、依据。`template_inheritance` 记录每页使用的版式。`sources` 记录每页对应的论文章节、图号或表号。

## 7. 异常处理

- 模板缺版式/占位符：用最接近版式，保留可编辑文本，记录替代方案。
- 字体缺失：使用主题字体或系统可用中文字体，检查中文是否成方框，并记录替换。
- 图表源文件失效：保留占位与图号引用，标注“图源不可用”，不生成假图。
- 页数超限：按叙事重要性删减，不删证据链。
- 预算紧张：先交付可编辑 pptx 与证据映射，再补导出件与检查。

## 8. 交付前检查

逐项确认：模板版式真实继承；占位符内容与源材料一致；图号与正文引用对应；无文字溢出与字体替换；整册页脚页码一致；PDF/PNG 真实生成；输出字段完整；不确定性与修改记录齐全。`examples/minimal_demo.py` 为合成接口示例，不是正式案例答案。
