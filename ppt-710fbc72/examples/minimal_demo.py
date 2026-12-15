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
                                  "demo audience", 8, 5, "synthetic example")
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
# multi-figure side-by-side on template content placeholders (synthetic images)
from PIL import Image
Image.new("RGB", (800, 400), (200, 60, 60)).save("/tmp/minimal_demo_wide.png")
Image.new("RGB", (400, 800), (60, 120, 200)).save("/tmp/minimal_demo_tall.png")
outline["sections"].append({"title": "Two figures side by side",
                            "images": ["/tmp/minimal_demo_wide.png", "/tmp/minimal_demo_tall.png"],
                            "captions": ["Fig.2 wide (synthetic)", "Fig.3 tall (synthetic)"],
                            "notes": "Each figure sits in its own template placeholder."})
path = ppt_adapt.build_deck(outline, "/tmp/minimal_demo_deck.pptx", template=str(demo_template))

report = ppt_adapt.verify(outline, path, template=str(demo_template))
print({"verify_ok": report["ok"], "slides": report["n_slides"],
       "layouts": report["template_layouts_used"]})
render = ppt_adapt.render_deck(path, "/tmp/minimal_demo_deck")
print({"pdf": bool(render["pdf"]), "png": bool(render["png"]), "renderer": render["renderer"]})
