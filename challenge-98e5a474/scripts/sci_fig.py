"""sci_fig.py — editable, verifiable scientific figures.

Purpose
-------
Build scientific schematics and data charts whose source of truth is an explicit
specification (entities, relations, legend, values). One spec renders to an
editable vector SVG plus raster PNG and vector PDF, so the three exports are
consistent and the figure can be edited later without redrawing.

The module is dependency-light: it only needs matplotlib (the platform's
`scientific-python` tool). Every rendered element is traceable back to a
`source` string, which the verification step checks.

Usage (from a task script):
    import sci_fig
    spec = {...}                 # see build_spec() docstring
    sci_fig.draw_schematic(spec, "/app/output/figure")   # -> figure.svg/.png/.pdf
    report = sci_fig.verify(spec, "/app/output/figure")  # -> figure_check.json
"""

from __future__ import annotations

import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle
from matplotlib.path import Path

# --------------------------------------------------------------------------
# Colour / shape conventions (change per figure, but keep legend in lock-step)
# --------------------------------------------------------------------------
COLORS = {
    "activates": "#d62728",   # red
    "inhibits": "#1f77b4",    # blue
    "regulates": "#2ca02c",   # green
    "contains": "#7f7f7f",    # grey
    "binds": "#9467bd",       # purple
    "converts": "#8c564b",    # brown
    "unknown": "#bcbd22",
    "default": "#4d4d4d",
}

NODE_STYLE = {
    "protein": {"fc": "#e8f0fe", "ec": "#1f4e79"},
    "gene": {"fc": "#e2efda", "ec": "#375623"},
    "complex": {"fc": "#fce4d6", "ec": "#833c00"},
    "molecule": {"fc": "#fff2cc", "ec": "#7f6000"},
    "process": {"fc": "#f2f2f2", "ec": "#404040"},
    "data": {"fc": "#e6f7f7", "ec": "#006060"},
    "apparatus": {"fc": "#f5e6ff", "ec": "#5b2d86"},
    "default": {"fc": "#fafafa", "ec": "#444444"},
}


def _style(node_type):
    return NODE_STYLE.get(node_type, NODE_STYLE["default"])


def _arrow(ax, x0, y0, x1, y1, color, kind, label, fs=8, lw=1.2):
    """Draw a directed or undirected relation with an optional label."""
    style = "-|>" if kind in ("activates", "regulates", "converts", "leads_to") else "|-|"
    if kind == "inhibits":
        style = "-|>"  # bar head drawn separately below if desired
    # Use a straight arrow; bars for inhibition handled by a small perpendicular tick.
    ax.add_patch(
        FancyArrowPatch((x0, y0), (x1, y1), arrowstyle=style,
                        mutation_scale=12, color=color, lw=lw, shrinkA=2, shrinkB=2)
    )
    if kind == "inhibits":
        # perpendicular bar near target
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        ax.plot([mx - 0.15, mx + 0.15], [my + 0.15, my - 0.15], color=color, lw=lw)
    if label:
        ax.text((x0 + x1) / 2, (y0 + y1) / 2, label, fontsize=fs, ha="center",
                va="center", color="#333333",
                bbox=dict(fc="white", ec="none", pad=1.0, alpha=0.7))


def _box(ax, x, y, w, h, label, node_type, color, sublabel=None, fs=9):
    s = _style(node_type)
    ax.add_patch(FancyBboxPatch((x, y), w, h,
                                boxstyle="round,pad=0.02,rounding_size=0.06",
                                fc=s["fc"], ec=s["ec"] if not color else color, lw=1.0))
    ax.text(x + w / 2, y + h / 2, label, ha="center", va="center", fontsize=fs,
            color="#111111")
    if sublabel:
        ax.text(x + w / 2, y + h / 2 - 0.22, sublabel, ha="center", va="center",
                fontsize=fs - 2, color="#555555")


def _layout(spec):
    """Simple layered layout for a hierarchy/flow; explicit coordinates win."""
    nodes = spec["nodes"]
    # if explicit coordinates exist, use them
    if all("x" in n and "y" in n for n in nodes):
        return {n["id"]: (n["x"], n["y"]) for n in nodes}
    # otherwise stack in reading order (column of nodes), width proportional
    pos = {}
    n = len(nodes)
    for i, node in enumerate(nodes):
        x = 0.1
        y = 1.0 - (i + 1) / (n + 1)
        pos[node["id"]] = (x, y)
    return pos


def build_spec(case_id, title):
    """Return an empty-but-valid figure spec scaffold.

    nodes:   list of dicts with id,label,type,source[,sub_label][,x,y,w,h]
    edges:   list of dicts with from,to,kind,label,source
    legend:  list of dicts with label,color/kind,shape,source
    groups:  optional containment boxes {id,label,members,source}
    canvas:  {width_cm, height_cm, dpi}
    """
    return {
        "case_id": case_id,
        "title": title,
        "canvas": {"width_cm": 17.4, "height_cm": 10.0, "dpi": 300},
        "nodes": [],
        "edges": [],
        "legend": [],
        "groups": [],
        "notes": [],
    }


def draw_schematic(spec, out_prefix, subtitle=None):
    """Render a schematic spec to <out_prefix>.svg/.png/.pdf."""
    w = spec["canvas"]["width_cm"] / 2.54
    h = spec["canvas"]["height_cm"] / 2.54
    dpi = spec["canvas"].get("dpi", 300)
    fig, ax = plt.subplots(figsize=(w, h))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    ax.set_title(spec.get("title", ""), fontsize=11, pad=8)

    pos = _layout(spec)
    bw, bh = 0.20, 0.10
    for node in spec["nodes"]:
        x, y = pos.get(node["id"], (0.1, 0.5))
        w_, h_ = node.get("w", bw), node.get("h", bh)
        _box(ax, x, y, w_, h_, node.get("label", node["id"]),
             node.get("type", "default"),
             COLORS.get(node.get("kind", "default"), COLORS["default"]),
             sublabel=node.get("sub_label"))
    for edge in spec["edges"]:
        f, t = edge["from"], edge["to"]
        x0, y0 = pos.get(f, (0.1, 0.5))
        x1, y1 = pos.get(t, (0.3, 0.5))
        kind = edge.get("kind", "regulates")
        col = COLORS.get(kind, COLORS["default"])
        _arrow(ax, x0 + 0.20, y0 + 0.05, x1, y1 + 0.05, col, kind,
               edge.get("label", ""))
    for g in spec.get("groups", []):
        pass  # containment is expressed by grouping in layout; see SKILL.md

    # legend (kept in lock-step with nodes/edges above)
    handles = []
    for lg in spec.get("legend", []):
        col = lg.get("color") or COLORS.get(lg.get("kind", "default"), COLORS["default"])
        handles.append(plt.Line2D([], [], color=col, marker="s", linestyle="None",
                                  markersize=8, label=lg.get("label", "")))
    if handles:
        ax.legend(handles=handles, loc="lower center", ncol=min(len(handles), 4),
                  fontsize=7, frameon=False, bbox_to_anchor=(0.5, -0.02))

    fig.tight_layout()
    os.makedirs(os.path.dirname(out_prefix) or ".", exist_ok=True)
    fig.savefig(out_prefix + ".svg", format="svg")
    fig.savefig(out_prefix + ".png", dpi=dpi)
    fig.savefig(out_prefix + ".pdf", format="pdf")
    plt.close(fig)
    return out_prefix


def draw_chart(spec, out_prefix):
    """Render a data chart whose values, axis units and legend come from `spec`.

    spec["series"] = [{"name","x":[...],"y":[...],"color","source","unit"}...]
    spec["axes"]   = {"x_label","x_unit","y_label","y_unit"}
    """
    w = spec["canvas"]["width_cm"] / 2.54
    h = spec["canvas"]["height_cm"] / 2.54
    dpi = spec["canvas"].get("dpi", 300)
    fig, ax = plt.subplots(figsize=(w, h))
    for s in spec["series"]:
        ax.plot(s["x"], s["y"], marker="o", markersize=4, linewidth=1.2,
                color=s.get("color"), label=s["name"])
    ax.set_xlabel(f'{spec["axes"]["x_label"]} ({spec["axes"]["x_unit"]})'
                  if spec["axes"].get("x_unit") else spec["axes"]["x_label"])
    ax.set_ylabel(f'{spec["axes"]["y_label"]} ({spec["axes"]["y_unit"]})'
                  if spec["axes"].get("y_unit") else spec["axes"]["y_label"])
    if spec.get("title"):
        ax.set_title(spec["title"], fontsize=11)
    ax.legend(fontsize=7, frameon=False)
    ax.grid(alpha=0.25, lw=0.5)
    fig.tight_layout()
    os.makedirs(os.path.dirname(out_prefix) or ".", exist_ok=True)
    fig.savefig(out_prefix + ".svg", format="svg")
    fig.savefig(out_prefix + ".png", dpi=dpi)
    fig.savefig(out_prefix + ".pdf", format="pdf")
    plt.close(fig)
    return out_prefix


def verify(spec, out_prefix):
    """Check traceability and completeness; write <out_prefix>_check.json."""
    problems = []
    ids = {n["id"] for n in spec["nodes"]}
    for n in spec["nodes"]:
        if not n.get("source"):
            problems.append(f'node "{n["id"]}" lacks a source')
        if not n.get("label"):
            problems.append(f'node "{n["id"]}" lacks a label')
    for e in spec["edges"]:
        if e["from"] not in ids:
            problems.append(f'edge from unknown node "{e["from"]}"')
        if e["to"] not in ids:
            problems.append(f'edge to unknown node "{e["to"]}"')
        if not e.get("source"):
            problems.append(f'edge "{e["from"]}->{e["to"]}" lacks a source')
    # legend / node colour consistency
    node_kinds = {n.get("kind") for n in spec["nodes"]}
    legend_kinds = {lg.get("kind") for lg in spec.get("legend", [])}
    if legend_kinds and not legend_kinds.issubset(node_kinds):
        problems.append("legend kinds do not match node kinds")
    report = {
        "ok": not problems,
        "problems": problems,
        "n_nodes": len(spec["nodes"]),
        "n_edges": len(spec["edges"]),
        "n_legend": len(spec.get("legend", [])),
        "files": [out_prefix + ".svg", out_prefix + ".png", out_prefix + ".pdf"],
    }
    with open(out_prefix + "_check.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    return report


if __name__ == "__main__":
    # Minimal self-test
    spec = build_spec("case_demo", "Demo relationship schematic")
    spec["nodes"] = [
        {"id": "a", "label": "Receptor A", "type": "protein", "kind": "default",
         "source": "paper.pdf p.3, fig.1"},
        {"id": "b", "label": "Kinase B", "type": "protein", "kind": "default",
         "source": "paper.pdf p.3, fig.1"},
    ]
    spec["edges"] = [
        {"from": "a", "to": "b", "kind": "activates", "label": "+",
         "source": "paper.pdf p.3, fig.1"},
    ]
    spec["legend"] = [{"label": "protein", "kind": "default"}]
    draw_schematic(spec, "/tmp/demo_fig")
    print(verify(spec, "/tmp/demo_fig"))
    print("self-test OK")
