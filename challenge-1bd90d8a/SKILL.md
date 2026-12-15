---
name: scientific-data-figure-authoring
description: 从真实源数据表生成或编辑可复核、可编辑的科研数据图表。核心保证是图元到源数据的双向映射：每根柱高、每个点位置、每个热图格子、每条误差线都能回到源文件的行与列，且 verify() 会重新解析导出的 SVG 确认绘制几何与源数值成比例。当任务要求依据给定数据画柱状图、折线图、散点图、箱线图、热图或多面板图，或要求校验现有图表的数值/单位/图例/误差线/显著性时使用。
---

# 科研数据图表生成与编辑 Skill

把「读源数据 → 正确图元 → 样式调整 → 标注校验 → 可编辑导出」固化为可复现流程。**核心原则：图上每一根柱子的数值、每一个点的位置、每一档颜色都要能回到源数据的某一行某一列**；图例与系列一一对应；轴标签、单位、量级不得写错；交付物同时包含可编辑 SVG 与 PDF/PNG 导出件。

## 何时使用
- 输入有真实数据表（CSV/TSV/JSON/XLSX）或论文里的表格，要求产出柱状/折线/散点/箱线/热图/多面板图。
- 任务关键词：chart、plot、数据图表、柱状图、折线图、散点图、误差线、显著性、量级、单位、热图。
- 本 Skill 只负责「数据到图」的准确映射与标注；**不负责**统计方法选择或显著性检验是否成立（相邻课题负责）。

## 执行时必读（运行时契约）
1. 读 `/input/case.json`：取 `case_id`、任务说明、数据文件路径、`output_contract`。
2. 读 `/input/task.md` 与组织方提供的真实数据文件。**用脚本读实际行列，不凭文件名或标题臆测数据**；数据在论文图/表中时，先用可用工具提取表格并核对，无法提取就如实记 `uncertainty`，不得补造数值。
3. 过程文件写 `/app/work/`，最终可编辑件与 `result.json` 写 `/app/output/`。

## 工具脚本
`scripts/data_fig.py`，纯 Python（matplotlib + numpy + 原生 csv/json；XLSX 需 pandas，缺则退化报错）。按需 `import data_fig as df`。

## 工作流（严格按序）

### 第 1 步：读数据并建映射（先建映射，后画图）
```python
import data_fig as df
table = df.load_table("/path/to/source.csv")   # 返回 {file, columns, rows:[{row,values}]}
spec = df.build_spec(case_id, title, figure_type="bar")   # bar/line/scatter/box/heatmap/multipanel
df.set_axes(spec, x_label="...", x_unit="...", y_label="...", y_unit="...")
df.series_from_table(spec, "系列名", table, "x列", "y列",
                     yerr_col="误差列", yerr_kind="SD")   # SD/SE/CI95/range
df.set_sample_size(spec, n=..., source="样本量来源")
```
- 每个点的 `row`/`x_col`/`y_col` 与源文件路径被记入 `mapping`，保证可回溯。
- 数值轴必须给 `*_unit`（无量纲写 `"1"`）；分类 x 轴（字符串标签）免单位。
- 误差线必须同时给 `yerr_kind` 与来源（`yerr_source`），否则 verify 报错。

### 第 2 步：出图
```python
df.draw_figure(spec, "/app/output/fig")
```
同一图幅写出 `fig.svg`（文字可编辑、字体不转曲）、`fig.pdf`（`pdf.fonttype=42` 嵌入字体）、`fig.png`（300 dpi 预览）、`fig.spec.json` 与 `fig.mapping.json`（完整溯源）。

### 第 3 步：校验（必须运行，不能跳过）
```python
report = df.verify(spec, "/app/output/fig")
```
verify 重新解析 SVG，做六类检查：
1. **图元溯源**：每个点的 source 文件/行/列齐备，误差线有来源。
2. **几何一致性**：SVG 中每个 `mark_*` 柱子的高度与源数值成比例（容忍 1%），值标签与源数值一致。
3. **标注**：轴标签与单位、系列名不重复、显著性标签须为 p 值/星号约定且带来源、样本量已声明。
4. **数据合理性**：百分比单位下出现负值报错，>100% 或单值偏离中位数 100 倍、分类标签过长给 warning。
5. **导出**：`pdffonts` 核验 PDF 字体全部嵌入；SVG 含可编辑 `<text>`。
6. **CJK**：中文标签用 Noto/文泉驿等回退，绝不输出方框。

### 第 4 步：写结果（运行时契约）
```python
df.write_result(case_id, report, "/app/output/",
                output_contract=case.get("output_contract"),
                changes=[{"what": "...", "why": "..."}],
                uncertainty=["..."] if 有不确定 else None)
```
`result.json` 含 `case_id`、诚实 `status`、`problems`/`warnings`、`sources`、`mapping_table`、`font_check`、`geometry_check`，并原样携带 `output_contract` 字段，不伪造数值。

### 第 5 步：改图（源保持编辑，不重画）
```python
recs = df.edit_svg_text("fig.svg", {"mark_0_0_label": "21.5"}, "fig_edited.svg")
df.render_svg("fig_edited.svg", "fig_edited")   # cairosvg 优先，缺则 soffice
```

## 异常与诚实处置（reliable experience）
- **缺列**：`series_from_table` 抛 `KeyError` 并列出可用列；缺值/NaN 报出具体源行号。
- **量级/单位异常**：verify 记入 problems 或 warnings，不静默放行。
- **字体缺失**：`_setup_cjk` 自动回退，报告实际使用的字体（`report["cjk_font"]`）。
- **导出失败/无法提取数据**：在 `result.json` 的 `status`/`uncertainty` 里如实说明，保留 partial 结果，**禁止编造软件状态或科学数据**。
- 每项结论的强度与其证据匹配：能追溯的说事实，无法判断的标为不确定。

## 边界
不负责：统计检验方法选择、显著性计算是否成立、实验方案设计、海报封面版式。只保证「数据→图」映射正确、标注一致、可编辑、可复核。
