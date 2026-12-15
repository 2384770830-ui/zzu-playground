"""Minimal synthetic interface demonstration; not a formal case answer.

Builds a multi-compartment pathway with a feedback loop, a gene/protein pair and
a data-encoding legend, verifies it, then performs a source-preserving SVG edit.
"""
import sys
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_ROOT / "scripts"))
import pathway_fig as pf

spec = pf.build_spec("synthetic_demo", "Synthetic signalling pathway (interface example)")
spec["nodes"] = [
    {"id": "lig", "label": "Ligand", "type": "protein", "compartment": "extracellular", "source": "synthetic"},
    {"id": "rec", "label": "Receptor", "type": "receptor", "compartment": "membrane", "source": "synthetic"},
    {"id": "kin", "label": "Kinase", "type": "protein", "compartment": "cytoplasm", "source": "synthetic"},
    {"id": "tf", "label": "TF", "type": "protein", "compartment": "nucleus", "source": "synthetic"},
    {"id": "gene", "label": "TargetGene", "type": "gene", "compartment": "nucleus", "source": "synthetic"},
]
spec["edges"] = [
    {"from": "lig", "to": "rec", "kind": "binds", "source": "synthetic"},
    {"from": "rec", "to": "kin", "kind": "activates", "source": "synthetic"},
    {"from": "kin", "to": "tf", "kind": "phosphorylates", "source": "synthetic"},
    {"from": "tf", "to": "gene", "kind": "activates", "source": "synthetic"},
    {"from": "gene", "to": "kin", "kind": "inhibits", "label": "feedback", "source": "synthetic"},
]
spec["encodings"] = [
    {"channel": "node_size", "variable": "expression", "source": "synthetic"},
]
spec["legend"] = [
    {"kind": "protein", "label": "Protein"},
    {"kind": "gene", "label": "Gene (italic)"},
    {"kind": "receptor", "label": "Receptor"},
    {"kind": "activates", "label": "Activation"},
    {"kind": "inhibits", "label": "Inhibition"},
    {"kind": "phosphorylates", "label": "Phosphorylation"},
    {"kind": "binds", "label": "Binding"},
]
# data encodings drive real size / line width; direction-unknown edges are not arrows
spec["nodes"][2]["value"] = 0.9
spec["nodes"][3]["value"] = 0.3
spec["edges"][1]["value"] = 0.9
spec["edges"][1]["confidence"] = "high"
spec["edges"][4]["value"] = 0.2
spec["edges"][4]["confidence"] = "low"
spec["encodings"] = [
    {"channel": "node_size", "variable": "expression", "range": [0, 1], "source": "synthetic"},
    {"channel": "line_width", "variable": "confidence", "range": [0, 1], "source": "synthetic"},
]
pf.draw_pathway(spec, "/tmp/minimal_pathway_demo")
report = pf.verify(spec, "/tmp/minimal_pathway_demo")
print({"verify_ok": report["ok"], "editable": report["svg_text_is_editable"],
       "nodes": report["n_nodes"], "edges": report["n_edges"]})
changes = pf.edit_svg_text("/tmp/minimal_pathway_demo.svg",
                           {"text_kin": "Kinase (edited)"},
                           "/tmp/minimal_pathway_demo_edited.svg")
print({"source_preserving_edits": len(changes)})
