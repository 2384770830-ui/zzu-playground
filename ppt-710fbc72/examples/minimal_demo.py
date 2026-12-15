"""Minimal synthetic interface demonstration; not a formal case answer.

Builds a small deck from a synthetic outline, writes every slide onto a real
template layout, verifies lineage and overflow, then renders PDF/PNG.
"""
import sys
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_ROOT / "scripts"))
import ppt_adapt

# A template must be supplied by the case. For this synthetic demo we reuse the
# python-pptx default template so the interface can be exercised end to end.
from pptx import Presentation
from pptx.util import Inches

demo_template = Path("/tmp/minimal_demo_template.pptx")
if not demo_template.exists():
    tpl = Presentation()
    tpl.slide_width = Inches(13.333)
    tpl.slide_height = Inches(7.5)
    tpl.save(str(demo_template))

outline = ppt_adapt.build_outline("synthetic_demo", "Synthetic deck (interface example)",
                                  "demo audience", 6, 4, "synthetic example")
outline["sections"] = [
    {"title": "Background",
     "bullets": [{"text": "Synthetic point about method", "source": "synthetic p.1"}],
     "notes": "Explain why this matters."},
    {"title": "Results",
     "bullets": [{"text": "Synthetic result with number 42", "source": "synthetic p.2"}]},
    {"title": "Conclusion",
     "bullets": [{"text": "Synthetic conclusion", "source": "synthetic p.3"}]},
]
path = ppt_adapt.build_deck(outline, "/tmp/minimal_demo_deck.pptx", template=str(demo_template))
report = ppt_adapt.verify(outline, path, template=str(demo_template))
print({"verify_ok": report["ok"], "slides": report["n_slides"],
       "layouts": report["template_layouts_used"]})
render = ppt_adapt.render_deck(path, "/tmp/minimal_demo_deck")
print({"pdf": bool(render["pdf"]), "png": bool(render["png"]), "renderer": render["renderer"]})
