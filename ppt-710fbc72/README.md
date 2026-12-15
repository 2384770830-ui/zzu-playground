# 模板忠实的学术 PPT 适配：使用说明

## 交付内容

- `SKILL.md`：运行契约、模板盘点、证据映射、生成、校验、导出与异常处理流程。
- `scripts/ppt_adapt.py`：模板检查、基于版式的 deck 构建、继承/溢出/一致性校验、PDF/PNG 渲染。
- `examples/minimal_demo.py`：明确标记为合成示例的最小接口演示。
- `GITHUB_URL.txt`：公开作品位置。

本提交只含文本资源，不含任何固定测试案例的答案或预制运行结果；平台在三个原始案例上实际加载并运行 Skill。

## 关键方法

1. **真实模板继承**：每页通过 `slides.add_slide(layout)` 挂到模板的真实版式，再向占位符写入标题与正文；不新建空白版式模仿样式。封面与正文页分别选择语义匹配的版式（封面优先 title slide，正文优先 title and content），避免整册误用封面版式。
2. **模板盘点**：`inspect_template` 记录母版、每个版式的占位符类型与位置、幻灯片尺寸，保存为 `template_report.json`，供后续映射与复核。
3. **页级证据映射**：每页记录主张、要点、引用的图/表/章节与来源定位；数字与结论来自源材料，不改写、不臆造。
4. **溢出与一致性校验**：`verify` 检查版式是否属于模板、标题/正文是否写入占位符、按字号与版心估算文本溢出、整册正文版式是否一致，输出 `deck.check.json` 与 `deck.pptx.inheritance.json`。
5. **真实导出**：`render_deck` 用 LibreOffice 导出 PDF 与首页 PNG，并记录渲染器与失败原因；导出失败时如实报告，不伪造成功。

## 版面适配能力

- 节页（模板分节版式）；图页优先用模板的 PICTURE 占位符版式、原生保持宽高比，无此版式时才图文分栏；多图并列按图数匹配占位符数量最接近的版式，选择器按结构而非名称匹配；表格页字号适配下限 10pt；长标题自动缩字不低于 14pt。
- 校验含：母版 shape 保留、正文字页版式一致、导出 PDF 字体全部嵌入（pdffonts）。

## 最小调用

在平台默认安装路径下：

```bash
python3 /skills/weekly-skill/examples/minimal_demo.py
```

示例会在 `/tmp` 生成合成模板、适配后的 deck、继承与检查报告，以及 PDF/PNG 预览。所有内容均标记为 synthetic，不代表任何正式案例答案。

## 依赖

- Python 3 与 python-pptx（若缺失执行 `pip install python-pptx`）。
- 渲染依赖 LibreOffice（平台 `office-renderer` 提供）；缺失时仍交付 pptx 并如实记录未渲染。

## 适用边界

适用于把论文或研究材料套入指定 PowerPoint 模板的任务，覆盖模板套用、版式约束、字体颜色、图表适配、批量一致性与导出渲染。论文精读结论、科研绘图素材生产与学术写作润色不在本 Skill 范围内。
