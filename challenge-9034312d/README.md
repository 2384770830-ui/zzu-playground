# 来源约束的实验装置与技术路线图：使用说明

## 交付内容

- `SKILL.md`：运行契约、实体—连接—步骤—流向清单、三模式布局、图例与中文字体、可编辑导出、校验与异常处理。
- `scripts/apparatus_fig.py`：flow/route/apparatus 三模式确定性布局、连接类型样式、回流弧线、反向流与孤立节点检测、CJK 字体回退、SVG 局部编辑。
- `examples/minimal_demo.py`：明确标记为合成示例的最小接口演示（流程模式，含回流与废料口）。
- `GITHUB_URL.txt`：公开作品位置。

本提交只含文本资源，不含固定案例答案或预制运行结果；平台在三个原始案例上实际加载并运行 Skill。

## 关键方法

1. **结构化中间表示**：从装置清单/工艺描述/研究内容抽取「实体—连接—步骤—流向」，再据此布图与自检，而非直接画印象图。
2. **顺序正确性**：flow 模式按 step 编号左→右，主序列递增、并行同编号、回流显式 `recycle`、终止节点明确；verify 抓「反向主序列流未标 recycle」与「孤立无连接节点」。
3. **路线推进**：route 模式阶段左→右带 + 阶段间 `leads_to` 依赖，体现推进而非并列罗列。
4. **流向语义**：flows/connects/controls/recycle/waste/info 用可区分线型与箭头；分流合流用多条边；不凭空补管路或断头箭头。
5. **中文字体回退**：检测中文标签自动选已安装 CJK 字体并记录 `font_used`，避免导出方框；无 CJK 字体时如实标记。
6. **可编辑与导出**：一次规格导出 SVG(真实文字)+PNG(300dpi)+PDF(矢量嵌字体)+spec.json；`edit_svg_text` 局部改标签保留其他结构。

## 最小调用

```bash
python3 /skills/weekly-skill/examples/minimal_demo.py
```

示例在 `/tmp` 生成合成流程（进料→泵→反应器→分离→产品/废料，含回流），输出 SVG/PNG/PDF/spec/检查报告并演示一次源保留编辑。内容标记 synthetic，非正式案例答案。

## 依赖

- Python 3 与 matplotlib（平台 `scientific-python` 提供）。
- CJK 字体由平台 `font-discovery` 提供；脚本自动选择。SVG 局部编辑仅用标准库。

## 适用边界

适用于实验装置图、编号工艺流程图、技术路线图的生成与编辑。数据分析与数值拟合、实验方案科学合理性判断、论文排版与投稿格式适配不在本 Skill 范围。
