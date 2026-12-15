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
# paper registry guards against citing non-existent figures and invented numbers
outline["registry"] = pd.paper_registry(figures=["Fig.1", "Fig.2"], tables=["Table 1"],
                                        facts=["71.3", "84.9"])
bad = pd.build_outline("synthetic_bad", "Bad talk", "peers", 8, 5, "synthetic")
bad["registry"] = outline["registry"]
bad["sections"] = [{"title": "Results", "role": "results",
                    "bullets": [{"text": "Accuracy 99.9 (Fig.9)", "source": "synthetic"}],
                    "anchor": "synthetic", "notes": "Transition. Emphasise. If asked see backup."}]
bad_report = pd.verify(bad, pd.build_deck(bad, "/tmp/minimal_paper_bad.pptx"))
print({"registry_rejects": bad_report["problems"][:2]})

# paragraph -> speakable bullets with numbers preserved
para = ("We evaluated on three benchmarks. Our method reaches 84.9% accuracy versus 71.3% (Table 1). "
        "Ablation in Fig.2 shows the gain comes from module X.")
conv = pd.paragraph_to_bullets(para, source="synthetic §4")
print({"bullets": len(conv["bullets"]), "numbers_kept": conv["preserved_numbers"]})

report = pd.verify(outline, path, template=str(tpl_path))
print({"verify_ok": report["ok"], "slides": report["n_slides"]})
for s in report["per_slide"]:
    print(" slide", s["slide"], s["layout"], "| notes:", s.get("notes_present"))
render = pd.render_deck(path, "/tmp/minimal_paper_deck")
print({"pdf": bool(render["pdf"]), "png": bool(render["png"]), "renderer": render["renderer"]})
