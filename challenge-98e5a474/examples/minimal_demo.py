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
