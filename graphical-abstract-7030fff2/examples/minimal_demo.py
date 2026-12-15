"""Minimal synthetic interface demonstration; not a formal case answer.

Builds a single-page graphical abstract with the four reading-order panels,
separates on-figure key points from caption-only notes, verifies integrity and
reproducibility, then performs a source-preserving SVG edit.
"""
import sys
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_ROOT / "scripts"))
import graphical_abstract as ga

spec = ga.build_spec("synthetic_demo", "Synthetic graphical abstract (interface example)")
spec["panels"] = [
    {"id": "q", "role": "question", "title": "Question",
     "key_points": [{"text": "Does X improve Y?", "source": "synthetic"}],
     "caption_only": [{"text": "Background detail kept in caption only", "source": "synthetic"}]},
    {"id": "m", "role": "method", "title": "Method",
     "key_points": [{"text": "Approach A then B", "source": "synthetic"}],
     "nodes": [{"id": "a", "label": "A", "type": "sample", "source": "synthetic"},
               {"id": "b", "label": "B", "type": "device", "source": "synthetic"}],
     "edges": [{"from": "a", "to": "b", "kind": "flows", "source": "synthetic"}]},
    {"id": "r", "role": "result", "title": "Result",
     "key_points": [{"text": "Y increased", "source": "synthetic"}],
     "chart": {"unit": "%", "data": [{"label": "ctrl", "value": 20, "source": "synthetic"},
                                    {"label": "treat", "value": 65, "source": "synthetic"}]}},
    {"id": "c", "role": "conclusion", "title": "Conclusion",
     "key_points": [{"text": "X improves Y", "source": "synthetic"}]},
]
spec["legend"] = [{"kind": "sample", "label": "Sample"},
                  {"kind": "device", "label": "Device"},
                  {"kind": "flows", "label": "Flow"}]
# grouped series with greyscale-safe hatching; association stays undirected
spec["panels"][2]["chart"] = {"unit": "%", "categories": ["ctrl", "treat"],
    "series": [{"name": "WT", "color": "#0072B2",
                "points": [{"label": "ctrl", "value": 20, "source": "synthetic"}, {"label": "treat", "value": 65, "source": "synthetic"}]},
               {"name": "KO", "color": "#E69F00",
                "points": [{"label": "ctrl", "value": 22, "source": "synthetic"}, {"label": "treat", "value": 30, "source": "synthetic"}]}],
    "scale_bar": "10 µm"}
ga.draw(spec, "/tmp/minimal_ga_demo")
report = ga.verify(spec, "/tmp/minimal_ga_demo")
print({"verify_ok": report["ok"], "roles": report["roles"],
       "editable": report["svg_text_is_editable"], "font_used": report["font_used"]})
# reproducibility: same spec -> same panel layout
r1 = ga._layout_panels(spec)
r2 = ga._layout_panels(spec)
print({"deterministic_layout": r1 == r2})
changes = ga.edit_svg_text("/tmp/minimal_ga_demo.svg", {"text_a": "A (edited)"},
                           "/tmp/minimal_ga_demo_edited.svg")
print({"source_preserving_edits": len(changes)})
