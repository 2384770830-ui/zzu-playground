"""Minimal synthetic interface demonstration; not a formal case answer.

Builds a paper-style talk with per-page evidence anchors, figure/table refs and
speaker notes separate from slide text, verifies lineage and notes overlap, then
renders PDF/PNG.
"""
import sys
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_ROOT / "scripts"))
import paper_deck as pd
from pptx import Presentation
from pptx.util import Inches

tpl_path = Path("/tmp/minimal_paper_template.pptx")
if not tpl_path.exists():
    t = Presentation()
    t.slide_width = Inches(13.333)
    t.slide_height = Inches(7.5)
    t.save(str(tpl_path))

outline = pd.build_outline("synthetic_demo", "Synthetic paper talk (interface example)",
                           "demo audience", 8, 4, "synthetic example")
outline["sections"] = [
    {"title": "Problem", "role": "background",
     "bullets": [{"text": "Motivation and gap", "source": "synthetic §1"}],
     "refs": [{"kind": "figure", "id": "Fig.1", "anchor": "synthetic p.1"}],
     "anchor": "synthetic §1",
     "notes": "Open with why this problem matters; transition to approach."},
    {"title": "Approach", "role": "method",
     "bullets": [{"text": "Key idea of the method", "source": "synthetic §2"}],
     "anchor": "synthetic §2",
     "notes": "Emphasise novelty; if asked, refer to Fig.2 for the pipeline."},
    {"title": "Findings", "role": "results",
     "bullets": [{"text": "Main quantitative result", "source": "synthetic Table 1"}],
     "refs": [{"kind": "table", "id": "Table 1", "anchor": "synthetic p.4"}],
     "anchor": "synthetic Table 1",
     "notes": "Highlight the comparison; do not overclaim beyond Table 1."},
]
path = pd.build_deck(outline, "/tmp/minimal_paper_deck.pptx", template=str(tpl_path))
report = pd.verify(outline, path, template=str(tpl_path))
print({"verify_ok": report["ok"], "slides": report["n_slides"]})
for s in report["per_slide"]:
    print(" slide", s["slide"], s["layout"], "| notes:", s.get("notes_present"))
render = pd.render_deck(path, "/tmp/minimal_paper_deck")
print({"pdf": bool(render["pdf"]), "png": bool(render["png"]), "renderer": render["renderer"]})
