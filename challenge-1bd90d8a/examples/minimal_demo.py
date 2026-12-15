"""Minimal end-to-end demo for data_fig.

Shows the complete loop: source table -> source-bound spec -> figure -> verify
(geometry + labels) -> source-preserving edit -> compliant result.json, and one
negative case that verify rejects.  All data is synthetic and clearly marked.
"""

import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import data_fig as df

tmp = tempfile.mkdtemp()

# --- a synthetic source table with explicit row/column provenance -----------
csv_path = os.path.join(tmp, "source.csv")
with open(csv_path, "w", encoding="utf-8") as f:
    f.write("condition,mean,sd\ncontrol,20.0,2.1\ntreatment,65.0,4.3\n")
table = df.load_table(csv_path)
print({"columns": table["columns"], "n_rows": table["n_rows"]})

# --- build a source-bound bar chart with error bars and significance --------
spec = df.build_spec("synthetic_demo", "Response by condition (synthetic)", "bar")
df.set_axes(spec, x_label="condition", y_label="response", y_unit="%")
df.series_from_table(spec, "response", table, "condition", "mean",
                     yerr_col="sd", yerr_kind="SD", color="#0072B2")
df.set_sample_size(spec, 3, "synthetic, three biological replicates")
df.add_significance(spec, 0, 1, 72, "**", "synthetic Welch t p<0.01", test="Welch t")

out = os.path.join(tmp, "fig")
df.draw_figure(spec, out)
report = df.verify(spec, out)
assert report["ok"], report["problems"]
assert report["geometry_check"]["n_marks"] == 2   # both bars traced back
print({"verify_ok": report["ok"],
       "mapped_marks": len(report["mapping_table"]),
       "fonts": report["font_check"],
       "cjk_font": report["cjk_font"]})

# --- source-preserving label edit + re-render (no full redraw) --------------
edits = df.edit_svg_text(out + ".svg", {"mark_0_0_label": "21.5"},
                         out + "_edited.svg")
rerendered = df.render_svg(out + "_edited.svg", out + "_edited")
print({"edited": edits, "rerendered": rerendered["renderer"]})

# --- compliant result.json ---------------------------------------------------
result = df.write_result("synthetic_demo", report, tmp,
                         output_contract={"figure": "required", "editable": "required"},
                         changes=[{"what": "added significance bracket", "why": "show pairwise comparison"}])
print({"result_status": result["status"], "result_fields": sorted(result.keys())})

# --- negative case: missing units / error-bar source / bad significance -----
bad = df.build_spec("synthetic_bad", "Bad figure", "bar")
df.set_axes(bad, x_label="condition", y_label="value")       # no units
df.add_series(bad, "v", ["a", "b"], [20, 65], {"file": "synthetic"},
              yerr=[1, 1], yerr_kind="SD")                    # no yerr_source
bad["significance"] = [{"x1": 0, "x2": 1, "y": 70, "label": "better"}]  # no source, non-p label
df.draw_figure(bad, os.path.join(tmp, "bad"))
bad_rep = df.verify(bad, os.path.join(tmp, "bad"))
assert not bad_rep["ok"]
rejections = [p for p in bad_rep["problems"]
              if "unit" in p or "yerr_source" in p or "significance" in p]
print({"negative_rejections": rejections})
