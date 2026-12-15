"""Minimal synthetic interface demonstration; not a formal case answer."""
import sys
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_ROOT / "scripts"))
import sci_fig

spec = sci_fig.build_spec("synthetic_demo", "Synthetic receptor pathway (interface example)")
spec["nodes"] = [
    {"id": "receptor", "label": "Receptor", "type": "protein", "source": "synthetic example"},
    {"id": "kinase", "label": "Kinase", "type": "protein", "source": "synthetic example"},
    {"id": "tf", "label": "Transcription factor", "type": "protein", "source": "synthetic example"},
]
spec["edges"] = [
    {"from": "receptor", "to": "kinase", "kind": "activates", "source": "synthetic example"},
    {"from": "kinase", "to": "tf", "kind": "inhibits", "source": "synthetic example"},
]
spec["legend"] = [
    {"kind": "protein", "label": "Protein"},
    {"kind": "activates", "label": "Activation"},
    {"kind": "inhibits", "label": "Inhibition"},
]
sci_fig.draw_schematic(spec, "/tmp/minimal_demo")
print(sci_fig.verify(spec, "/tmp/minimal_demo"))
changes = sci_fig.edit_svg_text(
    "/tmp/minimal_demo.svg",
    {"text_receptor": "Receptor (edited)"},
    "/tmp/minimal_demo_edited.svg",
)
print(changes)

# data chart: bars with error bars, significance bracket, units, dual axis, legend check
chart = sci_fig.build_spec("synthetic_chart", "Accuracy by condition (synthetic)")
chart["axes"] = {"x_label": "condition", "y_label": "accuracy", "y_unit": "%",
                 "y2_label": "temperature", "y2_unit": "°C"}
chart["series"] = [
    {"name": "WT", "x": ["ctrl", "treat"], "y": [20, 65], "yerr": [3, 4], "kind": "bar",
     "yerr_source": "synthetic Table 1 SD", "source": "synthetic Table 1", "color": "#0072B2"},
    {"name": "temp", "x": [0, 1], "y": [21, 24], "axis": "y2", "source": "synthetic log", "color": "#D55E00"},
]
chart["significance"] = [{"x1": 0, "x2": 1, "y": 72, "label": "**", "source": "synthetic t-test p<0.01"}]
sci_fig.draw_chart(chart, "/tmp/minimal_demo_chart")
chart_rep = sci_fig.verify(chart, "/tmp/minimal_demo_chart")
assert chart_rep["ok"], chart_rep["problems"]
assert chart_rep["legend_check"]["placed"] and not chart_rep["legend_check"]["overlaps_data"]
bad_chart = sci_fig.build_spec("bad_chart", "Bad")
bad_chart["axes"] = {"x_label": "t"}
bad_chart["series"] = [{"name": "A", "x": ["a", "b"], "y": [1, 2], "yerr": [0.1, 0.1]}]
bad_chart["significance"] = [{"x1": 0, "x2": 1, "y": 3, "label": "better"}]
sci_fig.draw_chart(bad_chart, "/tmp/minimal_demo_bad_chart")
bad_rep = sci_fig.verify(bad_chart, "/tmp/minimal_demo_bad_chart")
assert any("unit" in p for p in bad_rep["problems"]) and any("yerr_source" in p for p in bad_rep["problems"])
print({"chart_ok": chart_rep["ok"], "fonts": chart_rep["export_font_check"],
       "rejected": [p for p in bad_rep["problems"] if "unit" in p or "yerr" in p or "significance" in p]})
