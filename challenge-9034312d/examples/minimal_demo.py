"""Minimal synthetic interface demonstration; not a formal case answer.

Builds a numbered process flow with a recycle loop and a waste outlet, verifies
order/connection integrity, then performs a source-preserving SVG edit.
"""
import sys
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_ROOT / "scripts"))
import apparatus_fig as af

spec = af.build_spec("synthetic_demo", "Synthetic process flow (interface example)", mode="flow")
spec["nodes"] = [
    {"id": "feed", "label": "Feed", "type": "sample", "step": 1, "source": "synthetic"},
    {"id": "pump", "label": "Pump", "type": "pump", "step": 2, "source": "synthetic"},
    {"id": "rx", "label": "Reactor", "type": "reactor", "step": 3, "source": "synthetic"},
    {"id": "sep", "label": "Separator", "type": "vessel", "step": 4, "source": "synthetic"},
    {"id": "prod", "label": "Product", "type": "product", "step": 5, "source": "synthetic"},
    {"id": "waste", "label": "Waste", "type": "waste", "step": 5, "source": "synthetic"},
]
spec["edges"] = [
    {"from": "feed", "to": "pump", "kind": "flows", "source": "synthetic"},
    {"from": "pump", "to": "rx", "kind": "flows", "source": "synthetic"},
    {"from": "rx", "to": "sep", "kind": "flows", "source": "synthetic"},
    {"from": "sep", "to": "prod", "kind": "flows", "source": "synthetic"},
    {"from": "sep", "to": "waste", "kind": "waste", "source": "synthetic"},
    {"from": "sep", "to": "rx", "kind": "recycle", "label": "recycle", "source": "synthetic"},
]
spec["legend"] = [
    {"kind": "reactor", "label": "Reactor"},
    {"kind": "pump", "label": "Pump"},
    {"kind": "flows", "label": "Material flow"},
    {"kind": "recycle", "label": "Recycle"},
    {"kind": "waste", "label": "Waste outlet"},
]
# a declared junction must match topology; zoom inset lists interfaces
spec["nodes"][3]["junction"] = "split"        # separator splits into product, waste and recycle
spec["nodes"][2]["zoom"] = True
spec["nodes"][2]["ports"] = ["inlet (top)", "outlet (bottom)"]
af.draw(spec, "/tmp/minimal_apparatus_demo")
report = af.verify(spec, "/tmp/minimal_apparatus_demo")
print({"verify_ok": report["ok"], "editable": report["svg_text_is_editable"],
       "font_used": report["font_used"], "nodes": report["n_nodes"], "edges": report["n_edges"]})
changes = af.edit_svg_text("/tmp/minimal_apparatus_demo.svg",
                           {"text_rx": "Reactor (edited)"},
                           "/tmp/minimal_apparatus_demo_edited.svg")
print({"source_preserving_edits": len(changes)})
