---
name: source-bound-pathway-diagrams
description: 从论文、机制描述或数据生成并编辑可核验的生物机制图与通路图。处理基因/蛋白书写区分、相互作用语义（激活/抑制/磷酸化/泛素化/结合/募集/转运）、区室约束布局与反馈环、图例与数据编码一致，并交付可编辑 SVG 与 PNG/PDF 导出件及来源记录。适用于信号通路、代谢通路、基因调控与蛋白互作图任务。
---

# 来源约束的生物机制与通路图

生物机制图是一份可被逐条质疑的机制陈述，不是装饰插图。本 Skill 把「机制材料 → 实体与相互作用清单 → 区室约束布局 → 图例与数据编码 → 可编辑源文件与导出」固化为可复现流程。核心原则：每个实体、每条边、每处区室定位、每档颜色/线宽/大小都能回到输入材料或权威命名；激活与抑制、上下游方向不可颠倒；他人能打开源文件改一个标签并重新导出。

## 1. 输入与运行契约

1. 读取 `/input/case.json` 与 `/input/task.md`，记录 `case_id`、材料清单、既有源文件、目标画布/导出参数与 `output_contract`。
2. 列出 `/input` 实际文件并读取内容：PDF 用文本与渲染工具交叉核对；机制描述逐句抽取；数据表用 pandas 读真实行列；既有 SVG 直接解析 XML。不得按文件名或学科标签补造实体、数值或方向。
3. 过程文件写 `/app/work`（抽取清单、布局规格、渲染日志、检查报告）；最终产物写 `/app/output`。
4. `result.json` 必须含 `case_id` 与 `output_contract` 全部原字段，并补充 `status`、`sources`、`uncertainty`、`change_records`、`files`、`export_checks`。
5. Skill 安装根目录通常为 `/skills/weekly-skill`，脚本在 `scripts/`；路径不同时以实际 `SKILL.md` 所在目录为根。

## 2. 实体与命名规范（先清单后画图）

建立 `/app/work/extraction.json`，每个实体记录：`id`、原文标签、类型、区室、物种前缀、同义名/旧名、来源定位。

- **基因与蛋白区分**：基因符号用斜体（脚本对 `type=gene` 自动斜体），蛋白用正体；同名基因与蛋白不得混为一个节点。物种前缀（如 hsa/mmu）按材料保留。
- **复合物与家族**：复合物用嵌套边界（`complexes`）表示其成员，不画成并列独立节点；家族成员逐一列出或明确标注代表成员。
- **同义名/旧名**：归一到材料或权威命名使用的名称，并在 `sources` 记录别名映射；不得凭空引入材料中不存在的基因/蛋白名。
- **区室**：extracellular / membrane / cytoplasm / nucleus / mitochondrion 等，必须来自材料；跨膜受体放在 membrane 带，转录因子放在 nucleus 带。区室未知时标注「区室未提供」，不强行归位。

## 3. 相互作用语义

把机制动词映射为可区分的边类型。脚本提供 `classify_interaction(text)` 词表（中英文）：

- 促进/激活/activate → `activates`（实心箭头）
- 抑制/inhibit/suppress → `inhibits`（T 形端头）
- 磷酸化/phosphorylate → `phosphorylates`（箭头 + P 标记）
- 泛素化/ubiquitinate → `ubiquitinates`（箭头 + Ub 标记）
- 结合/bind → `binds`（无向线）
- 募集/recruit → `recruits`（箭头）
- 转运/translocate → `translocates`（虚线箭头）
- 转化/convert → `converts`；调控/regulate → `regulates`

每条边记录 `from,to,kind,label,source`，必要时附证据强度或不确定性。**方向必须来自材料**；方向缺失时用无向连接并在 `uncertainty` 说明，不得猜成有向箭头。词表未命中时标 `unknown` 并保留原文标签，不强行归类。

## 4. 区室约束布局与反馈环

调用 `scripts/pathway_fig.py` 的 `draw_pathway(spec, out)`：

- 区室按信号方向排成左→右的带（extracellular→membrane→cytoplasm→nucleus），带内节点自上而下排列；布局确定性，重复运行结构一致。
- 跨区室边为下游直箭头；回到上游区室的边自动画为弧线反馈环。
- 复合物用嵌套虚线边界；节点类型用配色区分，基因斜体。
- 节点过多导致拥挤时，优先增大画布或拆分子图，不得把字号压到不可读；在 `uncertainty` 记录拥挤与拆分决策。

若自动布局不满足案例约束，可在规格中给显式归一化坐标 `x,y,w,h`，但不得跳过来源记录。

## 5. 图例与数据编码一致

- 图例只列图中真正使用的节点类型、相互作用类型与数据编码通道；颜色/线宽/节点大小若编码表达量、显著性、置信度或时间点，必须在 `encodings` 中声明变量与来源，并自动生成对应图例项。
- 校验图例、图面与数据三者一致：类别数、配色、标记与数据逐项对应；数据更新后重绘（规格与数据分离）。
- 数值、单位、量级来自源数据，不改写、不臆造。

## 6. 可编辑源文件与导出

- 一次规格同时导出 SVG（真实 `<text>`，图层 `<g>`，箭头 `<marker>`）、PNG（默认 300 dpi）、PDF（矢量、嵌入 TrueType），并保存 `.spec.json` 供修改后重绘。
- 编辑既有 SVG 用 `edit_svg_text(source, {element_id: new_label}, out)`：只改目标文本，保留其他元素 ID、图层与样式，输出逐元素修改记录与源文件哈希。不得从位图重建冒充源文件编辑。
- 导出后核对：文字可选、字体未替换（中文不成方框）、分辨率达标、图层完整。编辑后的 SVG 可用 `render_svg` 重渲染（CairoSVG 可选）；不可用时如实记录 `not_rendered`。

## 7. 校验与诚实状态

`verify(spec, out)` 检查：节点/边/复合物/编码的来源缺失、未知引用、图例错配、节点重叠、导出缺失、SVG 文字可编辑性。结果写 `_check.json`。技术检查不证明科学内容已被金标准验证。

`status` 按实际交付：`success`（源文件+导出+来源+检查齐全）、`partial`（有可用成果但列明缺失）、`failed`（无可用图稿，保留错误与已抽取证据）。不编造模型分数、软件状态或实验数据。

## 8. 异常与预算

- 方向缺失/名称歧义/数据与图示矛盾：保留已证实部分，标记待确认项。
- 字体缺失：换可用字体并记录替换，检查中文方框。
- 导出失败：仍交付可编辑 SVG 与检查报告，status=partial。
- 预算紧张：优先顺序为实体/边清单 → 可编辑 SVG → result.json → PNG/PDF → 额外美化；每次修改后重跑校验。

## 9. 交付前检查

逐项确认：实体与边可追溯；基因/蛋白与区室正确；相互作用类型与方向正确；反馈环与分支走向正确；图例与数据编码自洽；SVG 文字可选且可局部编辑重导出；PNG/PDF 真实生成；输出字段完整；不确定性与修改记录齐全。`examples/minimal_demo.py` 为合成接口示例，不是正式案例答案。
