# 来源约束的单页图形摘要：使用说明

## 交付内容

- `SKILL.md`：运行契约、面板—要点映射、单页四要素版式、数据编码与图例、可编辑导出、校验与异常处理。
- `scripts/graphical_abstract.py`：确定性 2×2 阅读顺序面板、上图要点/仅图注分离、mini 示意/图表、Okabe–Ito 色觉友好编码、字号/溢出/来源校验、CJK 回退、SVG 局部编辑。
- `examples/minimal_demo.py`：明确标记为合成示例的最小接口演示。
- `GITHUB_URL.txt`：公开作品位置。

本提交只含文本资源，不含固定案例答案或预制运行结果；平台在三个原始案例上实际加载并运行 Skill。

## 关键方法

1. **面板—要点映射**：区分上图 `key_points` 与仅图注 `caption_only`（后者只进 `.caption.md`，不画上图），避免单页过载。
2. **阅读顺序**：question→method→result→conclusion 固定 2×2 网格，面板序号 1–4，结论强调边框作焦点；布局纯函数无随机，同输入复现结构一致。
3. **数据编码自洽**：柱高（长度）主编码 + Okabe–Ito 颜色辅编码，灰度可读；数据点带来源、图表带单位、柱顶数值/柱底类别标签；图例只列实际使用项。
4. **视觉层级与溢出**：字号层级总标题>面板>正文>图例，正文≥7pt；要点自动换行，超容量由 verify 报 overflow。
5. **可编辑与导出**：一次规格导出 SVG(真实文字)+PNG(300dpi)+PDF(矢量嵌字体)+spec.json+caption.md；`edit_svg_text` 局部改标签保留结构；CJK 自动回退避免方框。

## 本版新增（相对初版）

- 因果纪律：相关性边无向虚线、因果结论必须有因果边支撑。
- 分组多系列图表（带 source、纹理区分）、灰度亮度分离检查、比例尺、空图表检测。
- `spec_hash` + `deterministic_layout` 复现一致性报告。

## 最小调用

```bash
python3 /skills/weekly-skill/examples/minimal_demo.py
```

示例在 `/tmp` 生成合成单页摘要（四面板、方法 mini 示意、结果柱状图带单位、仅图注分离），输出 SVG/PNG/PDF/spec/caption/检查报告并演示一次源保留编辑。内容标记 synthetic，非正式案例答案。

## 依赖

- Python 3 与 matplotlib（平台 `scientific-python` 提供）。
- CJK 字体由平台 `font-discovery` 提供，脚本自动选择。SVG 局部编辑仅用标准库。

## 适用边界

适用于论文/基金/成果汇报的单页图形摘要生成与编辑。论文正文写作、统计分析、实验方案设计不在本 Skill 范围。
