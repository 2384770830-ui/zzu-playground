"""Minimal synthetic interface demonstration; not a formal case answer.

Generates a deck on a template, snapshots v1, compresses slide 2 and retargets
slide 3 for an advisor audience, shows the per-slide diff, rolls back, and
renders PDF/PNG.
"""
import sys
import json
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_ROOT / "scripts"))
import slide_edit as se
from pptx import Presentation
from pptx import Presentation
from pptx.util import Inches

def chart_slide_layout(prs):
    for l in prs.slide_layouts:
        if "content" in l.name.lower() or "blank" in l.name.lower():
            return l
    return prs.slide_layouts[min(1, len(prs.slide_layouts) - 1)]


tpl_path = Path("/tmp/minimal_edit_template.pptx")
if not tpl_path.exists():
    t = Presentation()
    t.slide_width = Inches(13.333)
    t.slide_height = Inches(7.5)
    t.save(str(tpl_path))

outline = se.build_outline("synthetic_demo", "Synthetic talk (interface example)", "peers", 10, 4, "synthetic")
outline["sections"] = [
    {"title": "Background", "role": "background", "anchor": "synthetic §1",
     "bullets": [{"text": "Motivation and gap", "source": "synthetic §1"}], "notes": "Set the scene."},
    {"title": "Method", "role": "method", "anchor": "synthetic §2",
     "bullets": [{"text": f"Step {c}", "source": "synthetic §2"} for c in "ABCDE"],
     "notes": "Walk through the steps."},
    {"title": "Results", "role": "results", "anchor": "synthetic Table 1",
     "bullets": [{"text": "Metric improved to 42", "source": "synthetic Table 1", "value": 42}],
     "refs": [{"kind": "table", "id": "Table 1", "anchor": "synthetic p.3"}],
     "notes": "Stress the comparison."},
]
deck = se.build_deck(outline, "/tmp/minimal_edit_deck.pptx", template=str(tpl_path))
report = se.verify(deck, outline, template=str(tpl_path))
print({"verify_ok": report["ok"], "slides": report["n_slides"]})

se.snapshot(deck, "/tmp/minimal_edit_versions", "v1")
se.edit_slide(deck, 2, new_bullets=[b["text"] for b in se.compress_bullets(outline["sections"][1]["bullets"])],
              reason="compress for a shorter slot")
se.edit_slide(deck, 3, new_bullets=[b["text"] for b in se.retarget_bullets(outline["sections"][2]["bullets"], "advisor")],
              reason="retarget for advisor")
diff = se.diff_decks("/tmp/minimal_edit_versions/v1.pptx", deck)
print({"changed_slides": [d["slide"] for d in diff["changed_slides"]]})

se.rollback("/tmp/minimal_edit_versions", "v1", "/tmp/minimal_edit_restored.pptx")
restored = se.diff_decks("/tmp/minimal_edit_versions/v1.pptx", "/tmp/minimal_edit_restored.pptx")
print({"rollback_diff": restored["changed_count"]})

# change log with reasons + master fingerprint; overflow guard; unavailable content
se.snapshot(deck, "/tmp/minimal_edit_versions", "v2", reason="compressed and retargeted")
tail = json.load(open("/tmp/minimal_edit_versions/index.json"))[-1]
assert tail["reason"] == "compressed and retargeted" and len(tail["master_fingerprint"]) == 64
assert tail["diff_from_previous"] and tail["diff_from_previous"]["changed_slides"] == [2, 3]
fresh = se.build_deck(outline, "/tmp/minimal_edit_fresh.pptx", template=str(tpl_path))
chk = se.edit_slide(fresh, 1, new_title="Retitled cover")
assert chk["master_untouched"] is True and chk["changed_slides"] == [1]
try:
    se.edit_slide(fresh, 2, new_bullets=["word " * 300] * 8)
    raise SystemExit("overflow guard failed")
except ValueError:
    pass
notes = []
recs = se.record_unavailable([{"kind": "formula_image", "where": "slide 2", "detail": "Eq.1 is a raster"}], notes)
assert recs[0]["handling"].startswith("cited") and notes[0].startswith("[unavailable:")
print({"change_log_reason": tail["reason"], "diff": tail["diff_from_previous"]["changed_slides"],
       "master_untouched": chk["master_untouched"], "overflow_guard": True, "unavailable_recorded": recs[0]["kind"]})

# figure insertion: redraw from sourced data, bind caption/number/unit
chart_prs = Presentation(deck)
chart_slide = chart_prs.slides.add_slide(chart_slide_layout(chart_prs))
chart_result = se.insert_chart(chart_slide, {
    "type": "bar", "title": "Metric by condition (synthetic)", "unit": "%",
    "xlabel": "condition", "ylabel": "metric",
    "series": [{"name": "ours", "points": [{"x": "ctrl", "y": 20, "source": "synthetic Table 1"},
                                            {"x": "treat", "y": 65, "source": "synthetic Table 1"}]}],
    "figure_ref": {"kind": "figure", "id": "Fig.2", "anchor": "synthetic p.3"},
    "caption": "Redrawn from Table 1 (synthetic)"}, "/tmp/minimal_edit_chart.png")
print({"chart_mode": chart_result["mode"], "chart_inserted": chart_result["inserted"]})
chart_prs.save("/tmp/minimal_edit_deck_chart.pptx")

# expand rejects unsourced / over-limit; translate preserves numbers and refs
try:
    se.expand_bullets([{"text": "p", "source": "s"}], [{"text": "no source"}])
except ValueError as exc:
    print({"expand_rejects_unsourced": True})
translated, untranslated = se.translate_bullets([{"text": "方法 准确率 72% (Fig.2)", "source": "synthetic"}])
print({"translated": translated[0]["text"], "untranslated_reported": len(untranslated)})

# starting-deck adaptation keeps slide count and master
adapt_result = se.adapt_starting_deck("/tmp/minimal_edit_versions/v1.pptx", "/tmp/minimal_edit_adapted.pptx",
                                      [{"slide": 2, "title": "Method (adapted)", "reason": "clarify"}])
print({"adapt_changed": adapt_result["changed_slides"], "n_slides": adapt_result["n_slides"]})

render = se.render_deck(deck, "/tmp/minimal_edit_deck")
print({"pdf": bool(render["pdf"]), "png": bool(render["png"]), "renderer": render["renderer"]})
