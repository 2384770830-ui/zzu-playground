# 科研数据图表生成与编辑 Skill

从真实源数据表生成可复核、可编辑的科研数据图表，并保证图元与源数据的双向可追溯。

## 一句话定位

图上每一根柱子的高度、每一个点的位置、每一个热图格子都能回到源文件的**行与列**；`verify()` 重新解析导出的 SVG，确认绘制几何与源数值成比例——而不是只靠「看起来对」。

## 支持图型

柱状图（bar）、折线图（line）、散点图（scatter）、箱线图（box）、热图（heatmap）、多面板（multipanel）。

## 核心函数

| 函数 | 作用 |
|---|---|
| `load_table(path)` | 读 CSV/TSV/JSON/XLSX，返回带行号/列名溯源的表 |
| `build_spec(case_id, title, type)` | 建图规格与溯源存储 |
| `set_axes` / `set_sample_size` | 声明轴标签/单位、样本量 |
| `series_from_table` / `add_series` | 从表建系列，每点记录 source 文件+行+列 |
| `draw_figure(spec, prefix)` | 出 SVG+PDF+PNG，标记 gid，写 mapping.json |
| `verify(spec, prefix)` | 六类校验：溯源、几何比例、标注、数据合理性、字体嵌入、CJK |
| `edit_svg_text` / `render_svg` | 源保持文字编辑 + 重渲染 |
| `write_result` | 写运行时契约要求的 result.json |

## 快速开始

```bash
python3 scripts/data_fig.py          # 自测（含几何校验）
python3 examples/minimal_demo.py     # 最小示例 + 负例演示
```

## 依赖

- 必需：`matplotlib`、`numpy`、`lxml`
- 可选：`pandas`（读 XLSX）、`cairosvg`（SVG 重渲染；缺失时自动退回 LibreOffice headless）
- 系统：`pdffonts`（PDF 字体嵌入校验，缺失时跳过并报告）、`soffice`

## 本版实现的关键检查

1. **几何一致性**：柱子用 `gid` 标记后写入 SVG，verify 解析 `<g id="mark_*">` 内的 rect/path，验证柱高与源数值成比例（容忍 1%）；值标签逐字比对。
2. **单位/量级**：数值轴单位必填；百分比单位下负值报错、>100% 警告；单值偏离中位数 100 倍警告。
3. **图例避让**：图例覆盖数据点时自动移到轴外。
4. **误差线/显著性**：误差线须带来源；显著性标签须为 p 值/星号约定且带来源。
5. **中文与字体**：CJK 字体回退；`pdffonts` 核验 PDF 字体全部嵌入。
6. **可编辑源文件**：SVG 文字保持 `<text>`（`svg.fonttype=none`），支持 `edit_svg_text` 改标签后重渲染，不重画。

## 诚实处置

缺列、缺值、量级异常、字体缺失、导出失败均在 result.json 中如实报告；无法提取的数据标为不确定，不补造数值。
