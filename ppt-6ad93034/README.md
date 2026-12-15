# 学术 PPT 生成与编辑：使用说明

## 交付内容

- `SKILL.md`：运行契约、页序骨架、页级定向编辑、版本迭代、校验导出与异常处理。
- `scripts/slide_edit.py`：模板忠实成稿、页级编辑（压缩/换受众/改标题备注）、逐页 diff、快照/回退、校验与 PDF/PNG 渲染。
- `examples/minimal_demo.py`：明确标记为合成示例的最小接口演示。
- `SUBMISSION.md`：好任务/好作品/好效果说明（本题要求）。
- `GITHUB_URL.txt`：公开作品位置。

本提交只含文本资源，不含固定案例答案或预制运行结果；平台在三个原始案例上实际加载并运行 Skill。

## 关键方法

1. **页级定向编辑**：`edit_slide` 只改目标页占位符与备注，返回实际变更页列表与前后 diff；母版、版式、其他页不动，避免「改一页坏全稿」。
2. **按指令改写**：`compress_bullets` 压缩；`retarget_bullets` 换受众；`expand_bullets` 只追加带来源要点（无来源/超上限即拒绝）；`translate_bullets` 中→英保留数字、符号、图表引用，词表外未译项如实返回不臆造。
3. **图表插入**：`insert_chart` 仅用带来源的真实数据点重绘柱/线图并绑定图注、编号与单位；`cite_original` 模式在无法取数时只引用原图、不插臆造曲线。
4. **数值绑定来源**：bullet 可带 `value`，成稿与改写从 source 取值，不按印象重打；图注与编号与论文一致。
5. **版本迭代**：`snapshot` 每轮快照、`diff_decks` 逐页比对、`rollback` 恢复到任意快照（恢复后 diff 为零）；`change_records` 记录改了哪页、为什么。
6. **模板忠实与校验**：每页挂真实版式（封面不复用于正文）、标题正文写占位符、正文≥12pt、单页≤7条；`verify` 查版式归属、证据锚点、密度与字号；LibreOffice 导出 PDF/PNG。

## 最小调用

```bash
python3 /skills/weekly-skill/examples/minimal_demo.py
```

示例在 `/tmp` 生成合成演示稿，演示快照→压缩第 2 页→换受众改写第 3 页→逐页 diff→回退，并演示真实数据重绘图表、扩写/翻译改写、起始 deck 适配，最后导出 PDF/PNG。内容标记 synthetic，非正式案例答案。

## 依赖

- Python 3 与 python-pptx（`pip install python-pptx`）。
- 渲染依赖 LibreOffice（平台 `office-renderer` 提供）；缺失时仍交付 pptx 并如实记录未渲染。

## 适用边界

适用于论文/研究材料转学术 PPT 及其多轮编辑迭代。论文精读综述、绘图算法本身、文字润色与 PPT 软件开发不在本 Skill 范围。
