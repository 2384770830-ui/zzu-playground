---
name: source-bound-apparatus-and-route-diagrams
description: 从装置清单、装配说明、工艺描述或研究内容生成并编辑可核验的实验装置图、编号流程图与技术路线图。处理部件与接口、步骤编号与正文对照、物料/能量/信息流向（分流合流/回流/废料口）、阶段与里程碑推进、图例一致与中文字体回退，交付可编辑 SVG 与 PNG/PDF 及来源记录。适用于实验方案、方法部分、组会与基金申请的装置/流程/路线图任务。
---

# 来源约束的实验装置与技术路线图

装置图/流程图/路线图的每个部件、每条管路、每个箭头都对应真实实验条件；错一个连接方向、漏一个关键单元，读者对方案的理解就会偏。本 Skill 把「材料 → 实体—连接—步骤—流向清单 → 布局 → 图例 → 可编辑源文件与导出」固化为可复现流程。核心原则：每个实体可追溯输入材料；连接与先后顺序成立；交付物可打开、修改、复跑出同一张图。

## 1. 输入与运行契约

1. 读 `/input/case.json` 与 `/input/task.md`，记录 `case_id`、材料清单、既有源文件、图类型（装置/流程/路线）、画布与导出参数、`output_contract`。
2. 列出 `/input` 实际文件并读取：装置清单/装配说明/方法段落逐条抽取部件与接口；工艺描述抽取步骤与流向；研究内容抽取阶段与里程碑；既有 SVG 解析 XML。不得按文件名补造部件、连接或方向。
3. 过程写 `/app/work`（清单、规格、日志、检查）；最终写 `/app/output`。
4. `result.json` 含 `case_id` 与 `output_contract` 全部原字段，补 `status`、`sources`、`uncertainty`、`change_records`、`files`、`export_checks`。
5. Skill 根目录通常 `/skills/weekly-skill`，脚本在 `scripts/`；路径不同以实际 `SKILL.md` 所在目录为根。

## 2. 实体—连接—步骤—流向清单

建立 `/app/work/extraction.json`：

- **部件/实体**：`id,label,type,source`；type 如 reactor/vessel/pump/valve/sensor/pipe/sample/reagent/product/waste/stage/milestone/step。名称与数量来自材料；同类部件用编号或位置区分；接口对齐关系记录在边或 notes。
- **连接/流向**：`from,to,kind,label,source`；kind：`flows`（物料实线箭头）、`connects`（管路无向线）、`controls`（控制虚线箭头）、`recycle`（回流弧线）、`waste`（废料出口）、`info`（信息点线）、`leads_to`（阶段依赖）。**方向必须来自材料**；分流/合流用多条边表达；不得凭空补管路或断头箭头。
- **步骤**：流程模式给每个节点 `step` 编号，编号与正文顺序逐条对照；主序列递增，并行支路同编号不同行，回流显式标 `recycle`，终止节点 type 为 waste/product/output/termination。
- **阶段**：路线模式给 `stages` 顺序与节点 `stage` 归属；阶段内放方法/里程碑，阶段间用 `leads_to` 表达推进依赖，而非并列罗列。

## 3. 布局（三种模式，确定性）

调用 `scripts/apparatus_fig.py` 的 `draw(spec, out)`，`spec["mode"]`：

- `flow`：按 step 左→右列，同 step 并行支路自上而下行；回流自动弧线；废料口指向终止节点。
- `route`：阶段左→右带，带内成员自上而下；阶段间依赖箭头体现推进。
- `apparatus`：优先显式坐标 `x,y,w,h`；否则确定性网格；管路/连接与流向箭头按 kind 绘制。

重复运行结构一致。节点过多拥挤时增大画布或拆子图，不压字号到不可读；在 `uncertainty` 记录。

## 4. 图例与中文字体

- 图例只列实际使用的部件类型与连接类型；颜色/线型与图面一致。
- **中文字体回退**：脚本检测标签含中文时自动选择已安装 CJK 字体（Noto Sans CJK 等）并记录 `font_used`，避免导出中文变方框；若无 CJK 字体，`font_used=null`，须在 `uncertainty` 说明并改用可用字体或英文标签。
- 数值、单位、参数来自材料，不改写、不臆造。

## 5. 可编辑源文件与导出

- 一次规格导出 SVG（真实 `<text>`、图层 `<g>`、箭头 `<marker>`）+ PNG（默认 300 dpi）+ PDF（矢量嵌字体）+ `.spec.json` 供重绘。
- 编辑既有 SVG 用 `edit_svg_text(source,{element_id:new},out)`：只改目标文本，保留其他元素 ID/图层/样式，输出修改记录与源哈希；不得从位图重建冒充编辑。
- 导出后核对文字可选、字体未替换、分辨率达标、图层完整。

## 5b. 顺序、连接与路线的结构校验（本版新增）

- **编号连续**：flow 模式 step 必须连续（如 1,2,3…），跳号报错；同 step 的多个节点自动识别为并行支路并记入 `parallel_branches`。
- **断头检测**：边端点不存在报错；product/waste 等终端节点没有入口报「dangling terminal」。
- **分流合流账目**：节点可声明 `junction="split"|"merge"`，verify 对照实际入度/出度，声明与拓扑不符即报错；实际分流/合流点记入报告。
- **路线推进**：route 模式依赖边不得跨阶段倒退；每个阶段须声明 `stage_meta` 的 milestone 与 output，阶段 input 必须是更早阶段的 output（体现推进而非并列）。
- **局部放大**：节点 `zoom=True` + `ports=[...]` 渲染为带引线的放大框，列出接口位置，用于接口对齐检查。
- **导出字体**：PDF 用 `pdffonts` 核验全部嵌入。

## 6. 校验与诚实状态

`verify(spec,out)` 检查：节点/边来源缺失、未知引用、**反向主序列流未标 recycle**、**孤立无连接节点**（终止类型除外）、图例错配、节点重叠、导出缺失、SVG 文字可编辑；报告含 `font_used`。技术检查不证明科学内容已被金标准验证。

`status`：`success`（源+导出+来源+检查齐全）、`partial`（有可用成果但列明缺失）、`failed`（无可用图稿，保留错误与已抽取证据）。不编造分数、软件状态或实验数据。

## 7. 异常与预算

- 部件参数缺失/工艺歧义/接口冲突：保留已证实部分，标记待确认。
- 字体缺失：回退可用字体并记录；检查中文方框。
- 导出失败：仍交付可编辑 SVG 与检查，status=partial。
- 预算紧张：优先 清单 → 可编辑 SVG → result.json → PNG/PDF → 美化；每次修改后重跑校验。

## 8. 交付前检查

逐项确认：实体/连接/步骤/流向可追溯；编号与正文对照；方向与回流正确、无断头箭头；阶段推进而非并列；图例与中文字体正确；SVG 可局部编辑重导出；PNG/PDF 真实生成；输出字段完整；不确定性与修改记录齐全。`examples/minimal_demo.py` 为合成示例，非正式案例答案。
