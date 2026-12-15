"""Source-bound, editable biological mechanism / pathway figures.

Adds biology-specific capabilities on top of a spec-driven renderer:
compartment-constrained layout (extracellular -> membrane -> cytoplasm ->
nucleus), gene/protein书写区分, an interaction lexicon mapping mechanism verbs
to distinguishable arrow styles, feedback-loop arcs, complex boundaries and
data-encoding legends. SVG keeps real <text>; PDF embeds TrueType; PNG 300 dpi.
Existing SVG can be edited by element ID without rasterising.
Requires only matplotlib.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import xml.etree.ElementTree as ET
from pathlib import Path

import matplotlib
import matplotlib.colors
matplotlib.use("Agg")
matplotlib.rcParams.update({
    "svg.fonttype": "none",
    "pdf.fonttype": 42,
    "ps.fonttype": 42,
    "font.family": "DejaVu Sans",
})
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle

# Compartment order along the canonical signalling direction (left -> right).
DEFAULT_COMPARTMENTS = ["extracellular", "membrane", "cytoplasm", "nucleus"]
# Extended compartment order used when a case names organelles etc.
EXTENDED_COMPARTMENTS = ["extracellular", "membrane", "cytoplasm", "endoplasmic reticulum",
                         "golgi", "mitochondrion", "lysosome", "nucleus"]
# Semantic constraints: a node type is only valid in certain compartments.
TYPE_COMPARTMENT_RULES = {
    "receptor": {"membrane"},
    "ligand": {"extracellular"},
    "tf": {"nucleus"}, "transcription_factor": {"nucleus"},
    "gene": {"nucleus"},
    "channel": {"membrane"}, "transporter": {"membrane"},
}
# Edge direction sanity: signalling flows downstream; a receptor cannot receive
# from an intracellular kinase unless the edge is an explicit feedback.
FORBIDDEN_EDGE_KINDS = {("receptor", "activates", "extracellular")}

NODE_STYLE = {
    "gene": ("#e2efda", "#375623"), "protein": ("#e8f0fe", "#1f4e79"),
    "complex": ("#fce4d6", "#833c00"), "metabolite": ("#fff2cc", "#7f6000"),
    "cell_type": ("#f5e6ff", "#5b2d86"), "receptor": ("#dceefb", "#0b5394"),
    "default": ("#fafafa", "#444444"),
}

# kind -> (color, directed, linestyle, marker_label)
EDGE_STYLE = {
    "activates": ("#c62828", True, "-", ""),
    "inhibits": ("#1565c0", True, "-", ""),
    "phosphorylates": ("#6a1b9a", True, "-", "P"),
    "ubiquitinates": ("#8e24aa", True, "-", "Ub"),
    "binds": ("#6a1b9a", False, "-", ""),
    "recruits": ("#00838f", True, "-", ""),
    "translocates": ("#00838f", True, "--", ""),
    "converts": ("#6d4c41", True, "-", ""),
    "regulates": ("#2e7d32", True, "-", ""),
    "unknown": ("#757575", False, "-", ""),
    "direction_unknown": ("#757575", False, "--", "?"),
}

# Mechanism verb lexicon (Chinese + English) -> interaction kind.
INTERACTION_LEXICON = [
    (("磷酸化", "phosphorylat"), "phosphorylates"),
    (("泛素化", "ubiquitin"), "ubiquitinates"),
    (("抑制", "inhibit", "suppress", "downregulat", "down-regulat", "repress"), "inhibits"),
    (("促进", "激活", "activate", "upregulat", "up-regulat", "induce", "promote", "stimulat"), "activates"),
    (("募集", "recruit"), "recruits"),
    (("转运", "转位", "translocat", "transport", "shuttle"), "translocates"),
    (("结合", "bind", "interact", "associate"), "binds"),
    (("转化", "convert", "metaboliz"), "converts"),
    (("调控", "调节", "regulat", "modulat"), "regulates"),
]


def classify_interaction(text):
    """Map a mechanism phrase to an interaction kind; unknown if no match."""
    low = (text or "").lower()
    for terms, kind in INTERACTION_LEXICON:
        if any(t in low for t in terms):
            return kind
    return "unknown"


def build_spec(case_id, title):
    return {"case_id": case_id, "title": title,
            "canvas": {"width_cm": 19.0, "height_cm": 11.0, "dpi": 300, "font_size": 9},
            "compartments": None,   # derived at layout time; set explicitly to override order
            "nodes": [], "edges": [], "complexes": [], "legend": [],
            "encodings": [], "notes": []}


def _comp_index(spec, comp):
    comps = spec.get("compartments") or DEFAULT_COMPARTMENTS
    if comp in comps:
        return comps.index(comp)
    # unknown compartment appended after known ones, deterministic
    extra = [c for c in dict.fromkeys(n.get("compartment", "cytoplasm") for n in spec["nodes"])
             if c not in comps]
    order = comps + extra
    return order.index(comp) if comp in order else len(comps)


def _layout(spec):
    """Compartment bands left->right; rows within a band top->bottom.

    Deterministic: no randomness, so repeated runs give identical structure.
    """
    nodes = spec["nodes"]
    if not nodes:
        return {}, {}
    if all("x" in n and "y" in n for n in nodes):
        rects = {n["id"]: (float(n["x"]), float(n["y"]),
                           float(n.get("w", 0.14)), float(n.get("h", 0.08))) for n in nodes}
        return rects, {}
    referenced = {n.get("compartment", "cytoplasm") for n in nodes}
    if spec.get("compartments"):
        comps = list(spec["compartments"])
    elif referenced - set(DEFAULT_COMPARTMENTS):
        # keep the canonical signalling order (extracellular -> membrane -> cytoplasm
        # -> organelles -> nucleus), only for compartments actually referenced
        comps = [c for c in EXTENDED_COMPARTMENTS if c in referenced]
    else:
        comps = list(DEFAULT_COMPARTMENTS)
    used = [c for c in comps if any(n.get("compartment", "cytoplasm") == c for n in nodes)]
    extra = [c for c in dict.fromkeys(n.get("compartment", "cytoplasm") for n in nodes) if c not in used]
    bands = used + extra
    nb = max(1, len(bands))
    rects = {}
    band_ranges = {}
    for bi, comp in enumerate(bands):
        x0 = bi / nb + 0.02
        x1 = (bi + 1) / nb - 0.02
        band_ranges[comp] = (x0, x1)
        members = [n for n in nodes if n.get("compartment", "cytoplasm") == comp]
        # local order: input order (stable); rows top->bottom
        nr = max(1, len(members))
        # if nodes are data-enlarged, shrink base boxes so the scaled result still fits
        enc_active = any(e.get("channel") == "node_size" for e in spec.get("encodings", []))
        base_h = 0.06 if enc_active else 0.08
        base_w_frac = 0.6 if enc_active else 0.72
        for ri, n in enumerate(members):
            w = float(n.get("w", (x1 - x0) * base_w_frac))
            h = float(n.get("h", base_h))
            cx = (x0 + x1) / 2
            cy = 1 - (ri + 1) / (nr + 1)
            rects[n["id"]] = (cx - w / 2, cy - h / 2, w, h)
    return rects, band_ranges


def _center(r):
    x, y, w, h = r
    return x + w / 2, y + h / 2


def _boundary(r, toward):
    x, y, w, h = r
    cx, cy = _center(r)
    dx, dy = toward[0] - cx, toward[1] - cy
    if abs(dx) + abs(dy) < 1e-12:
        return cx, cy
    cand = []
    if abs(dx) > 1e-12:
        cand.append((w / 2) / abs(dx))
    if abs(dy) > 1e-12:
        cand.append((h / 2) / abs(dy))
    t = min(cand)
    return cx + t * dx, cy + t * dy


def _is_feedback(spec, a, b):
    ca = next(n.get("compartment", "cytoplasm") for n in spec["nodes"] if n["id"] == a)
    cb = next(n.get("compartment", "cytoplasm") for n in spec["nodes"] if n["id"] == b)
    return _comp_index(spec, ca) > _comp_index(spec, cb)


def _draw_bands(ax, spec, band_ranges):
    for comp, (x0, x1) in band_ranges.items():
        ax.add_patch(Rectangle((x0, 0.04), x1 - x0, 0.92, fill=True,
                               fc="#f7f9fc", ec="#b0bec5", lw=0.8, ls=":", alpha=0.5, zorder=0))
        ax.text((x0 + x1) / 2, 0.975, comp, ha="center", va="top",
                fontsize=8, color="#546e7a", zorder=1)


def _encoding_scale(spec, channel, value):
    """Map a data value to a visual magnitude for a declared encoding channel.

    channel: 'node_size' -> scale factor for node box; 'line_width' -> edge lw;
    'opacity' -> alpha. Returns None when the channel is not declared."""
    enc = next((e for e in spec.get("encodings", []) if e.get("channel") == channel), None)
    if enc is None or value is None:
        return None
    lo, hi = enc.get("range", [0, 1])
    v = float(value)
    if channel == "node_size":
        return 0.75 + 0.5 * min(1, max(0, (v - lo) / (hi - lo))) if hi > lo else 1.0
    if channel == "line_width":
        return 1.0 + 1.6 * min(1, max(0, (v - lo) / (hi - lo))) if hi > lo else 1.3
    if channel == "opacity":
        return 0.4 + 0.6 * min(1, max(0, (v - lo) / (hi - lo))) if hi > lo else 1.0
    return None


def _draw_node(ax, node, rect, fs, spec=None):
    x, y, w, h = rect
    # node_size encoding: grow the box around its centre by the scaled factor
    scale = _encoding_scale(spec or {}, "node_size", node.get("value"))
    if scale and scale != 1.0:
        cx, cy = x + w / 2, y + h / 2
        w, h = w * scale, h * scale
        x, y = cx - w / 2, cy - h / 2
    typ = node.get("type", "protein")
    fc, ec = NODE_STYLE.get(typ, NODE_STYLE["default"])
    box = FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.006,rounding_size=0.012",
                         fc=fc, ec=ec, lw=1.1, zorder=3)
    box.set_gid(f'node_{node["id"]}')
    ax.add_patch(box)
    # Gene symbols are italicised to distinguish gene from protein.
    style = "italic" if typ == "gene" else "normal"
    label = node.get("label", node["id"])
    if node.get("species"):
        label = f'{node["species"]}:{label}'
    t = ax.text(x + w / 2, y + h / 2, label, ha="center", va="center",
                fontsize=node.get("font_size", fs), fontstyle=style,
                color="#111111", zorder=4)
    t.set_gid(f'text_{node["id"]}')


def _draw_edge(ax, spec, edge, rects, fs):
    a, b = edge.get("from"), edge.get("to")
    if a not in rects or b not in rects:
        return
    kind = edge.get("kind") or classify_interaction(edge.get("label", ""))
    color, directed, ls, tag = EDGE_STYLE.get(kind, EDGE_STYLE["unknown"])
    color = edge.get("color", color)
    lw = edge.get("line_width") or _encoding_scale(spec, "line_width", edge.get("value")) or 1.3
    alpha = _encoding_scale(spec, "opacity", edge.get("value"))
    if alpha is not None:
        color = matplotlib.colors.to_rgba(color, alpha)
    ca, cb = _center(rects[a]), _center(rects[b])
    start, end = _boundary(rects[a], cb), _boundary(rects[b], ca)
    feedback = _is_feedback(spec, a, b)
    conn = "arc3,rad=0.35" if feedback else "arc3,rad=0.0"
    if kind == "inhibits":
        patch = FancyArrowPatch(start, end, arrowstyle="-", color=color, lw=lw,
                                linestyle=ls, connectionstyle=conn, zorder=2)
        patch.set_gid(f'edge_{a}_{b}')
        ax.add_patch(patch)
        dx, dy = end[0] - start[0], end[1] - start[1]
        L = math.hypot(dx, dy) or 1
        px, py = -dy / L * 0.012, dx / L * 0.012
        ax.plot([end[0] - px, end[0] + px], [end[1] - py, end[1] + py],
                color=color, lw=lw + 0.3, solid_capstyle="butt", zorder=4)
    else:
        patch = FancyArrowPatch(start, end, arrowstyle="-|>" if directed else "-",
                                mutation_scale=11, color=color, lw=lw, linestyle=ls,
                                connectionstyle=conn, zorder=2)
        patch.set_gid(f'edge_{a}_{b}')
        ax.add_patch(patch)
    text = edge.get("label", "")
    if tag and tag not in text:
        text = (text + " " + tag).strip()
    conf = edge.get("confidence")
    if conf and conf not in text:
        text = (text + f" [{conf}]").strip()
    if text:
        # Place the label on the first third of the edge (near the source), where it
        # is least likely to cover the target node; shorten long labels hard.
        dx, dy = end[0] - start[0], end[1] - start[1]
        L = math.hypot(dx, dy) or 1
        t = 0.3 if L > 0.12 else 0.5
        mx, my = start[0] + t * dx, start[1] + t * dy
        max_chars = int(22 * (fs / 9))
        if len(text) > max_chars:
            text = text[:max_chars].rstrip() + "…"
        px, py = -dy / L, dx / L
        off = 0.04 if feedback else 0.02
        ax.text(mx + px * off, my + py * off, text, ha="center", va="center",
                fontsize=edge.get("font_size", fs - 1), color="#333333",
                bbox=dict(fc="white", ec="none", pad=0.6, alpha=0.95), zorder=5)


def _draw_complexes(ax, spec, rects):
    for cx in spec.get("complexes", []):
        members = [rects[i] for i in cx.get("members", []) if i in rects]
        if not members:
            continue
        pad = cx.get("pad", 0.015)
        x0 = min(r[0] for r in members) - pad
        y0 = min(r[1] for r in members) - pad
        x1 = max(r[0] + r[2] for r in members) + pad
        y1 = max(r[1] + r[3] for r in members) + pad
        p = Rectangle((x0, y0), x1 - x0, y1 - y0, fill=True, fc="#fff3e0",
                      ec="#833c00", lw=1.0, ls="--", alpha=0.5, zorder=1)
        p.set_gid(f'complex_{cx.get("id", cx.get("label", "complex"))}')
        ax.add_patch(p)
        if cx.get("label"):
            ax.text(x0 + 0.006, y1 - 0.01, cx["label"], ha="left", va="top",
                    fontsize=7.5, color="#833c00", zorder=2)


def _legend(ax, spec):
    handles = []
    for item in spec.get("legend", []):
        kind = item.get("kind", "default")
        label = item.get("label", kind)
        if kind in NODE_STYLE:
            fc, ec = NODE_STYLE[kind]
            handles.append(plt.Line2D([], [], marker="s", linestyle="None",
                                      markerfacecolor=item.get("color", fc),
                                      markeredgecolor=ec, markersize=7, label=label))
        elif kind in EDGE_STYLE:
            color, directed, ls, _ = EDGE_STYLE[kind]
            handles.append(plt.Line2D([], [], color=item.get("color", color), lw=1.4,
                                      linestyle=ls, marker=">" if directed else None,
                                      markersize=5, label=label))
        else:
            handles.append(plt.Line2D([], [], color=item.get("color", "#616161"),
                                      lw=1.4, label=label))
    # data-encoding legend entries
    for enc in spec.get("encodings", []):
        handles.append(plt.Line2D([], [], color="#616161", lw=1.4,
                                  label=f'{enc.get("channel", "?")} ~ {enc.get("variable", "?")}'))
    if handles:
        ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, 0.015),
                  ncol=min(4, len(handles)), fontsize=7, frameon=False)


def _save(fig, spec, out_prefix):
    out = Path(out_prefix)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(str(out) + ".svg", format="svg")
    fig.savefig(str(out) + ".png", dpi=spec["canvas"].get("dpi", 300))
    fig.savefig(str(out) + ".pdf", format="pdf")
    with open(str(out) + ".spec.json", "w", encoding="utf-8") as f:
        json.dump(spec, f, ensure_ascii=False, indent=2)
    plt.close(fig)
    return out_prefix


def draw_pathway(spec, out_prefix):
    c = spec.get("canvas", {})
    fig, ax = plt.subplots(figsize=(c.get("width_cm", 19.0) / 2.54,
                                    c.get("height_cm", 11.0) / 2.54))
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
    if spec.get("title"):
        ax.set_title(spec["title"], fontsize=11, pad=8)
    rects, bands = _layout(spec)
    _draw_bands(ax, spec, bands)
    _draw_complexes(ax, spec, rects)
    fs = c.get("font_size", 9)
    for e in spec.get("edges", []):
        _draw_edge(ax, spec, e, rects, fs)
    for n in spec.get("nodes", []):
        if n["id"] in rects:
            _draw_node(ax, n, rects[n["id"]], fs, spec)
    _legend(ax, spec)
    fig.tight_layout()
    return _save(fig, spec, out_prefix)


def _overlap(a, b):
    ax, ay, aw, ah = a; bx, by, bw, bh = b
    return (min(ax + aw, bx + bw) - max(ax, bx) > 0.002 and
            min(ay + ah, by + bh) - max(ay, by) > 0.002)


def verify(spec, out_prefix):
    problems = []
    nodes = spec.get("nodes", [])
    ids = [n.get("id") for n in nodes]
    if len(ids) != len(set(ids)):
        problems.append("duplicate node id")
    for n in nodes:
        if not n.get("source"):
            problems.append(f'node {n.get("id")} lacks source')
        if not n.get("label"):
            problems.append(f'node {n.get("id")} lacks label')
    for e in spec.get("edges", []):
        if e.get("from") not in ids or e.get("to") not in ids:
            problems.append(f'edge unknown node {e.get("from")}->{e.get("to")}')
        if not e.get("source"):
            problems.append(f'edge {e.get("from")}->{e.get("to")} lacks source')
        if not e.get("kind") and not e.get("label"):
            problems.append(f'edge {e.get("from")}->{e.get("to")} has no kind/label')
    used = ({n.get("type", "protein") for n in nodes} |
            {e.get("kind", "unknown") for e in spec.get("edges", [])} |
            {enc.get("channel") for enc in spec.get("encodings", [])})
    for item in spec.get("legend", []):
        if item.get("kind") not in used:
            problems.append(f'legend kind not used: {item.get("kind")}')
    for enc in spec.get("encodings", []):
        if not enc.get("source"):
            problems.append(f'encoding {enc.get("channel")} lacks source')
        if enc.get("channel") not in ("node_size", "line_width", "opacity"):
            problems.append(f'encoding channel not renderable: {enc.get("channel")}')
        # declared encoding must actually be used by some element
        ch = enc.get("channel")
        used = any(n.get("value") is not None for n in nodes) if ch == "node_size" else \
               any(e.get("value") is not None for e in spec.get("edges", []))
        if not used:
            problems.append(f'encoding {ch} declared but no element carries a value')
    # Semantic compartment constraints (task: transmembrane receptors in the membrane,
    # transcription factors and genes in the nucleus).
    for n in nodes:
        allowed = TYPE_COMPARTMENT_RULES.get(n.get("type", ""))
        comp = n.get("compartment", "cytoplasm")
        if allowed and comp not in allowed:
            problems.append(f'{n.get("type")} "{n.get("id")}" placed in "{comp}" but must be in {sorted(allowed)}')
    # An edge from extracellular to an intracellular compartment must pass through
    # a membrane node; otherwise the drawing implies the ligand crosses the bilayer.
    order = {c: i for i, c in enumerate(EXTENDED_COMPARTMENTS)}
    comp_of = {n["id"]: n.get("compartment", "cytoplasm") for n in nodes}
    node_type = {n["id"]: n.get("type", "protein") for n in nodes}
    membrane_nodes = {n["id"] for n in nodes if n.get("compartment") == "membrane"}
    for e in spec.get("edges", []):
        a, b = e.get("from"), e.get("to")
        if a in comp_of and b in comp_of and e.get("kind") not in ("translocates",):
            ca, cb = comp_of[a], comp_of[b]
            if ca == "extracellular" and cb not in ("extracellular", "membrane") and not membrane_nodes:
                problems.append(f'edge {a}->{b} crosses the membrane without any membrane node')
    # A symbol may legitimately appear as a gene AND a protein, but only as two
    # distinct nodes with distinct ids; a single node cannot be both. Also flag a
    # symbol that appears as two nodes with the same type (duplicate, not a split).
    by_label = {}
    for n in nodes:
        by_label.setdefault((n.get("label", "")).lower(), []).append(n)
    for label, group in by_label.items():
        types = [g.get("type", "protein") for g in group]
        if len(group) == 1 and types[0] in ("gene", "protein"):
            continue   # unambiguous single node
        if len(group) > 1 and len(set(types)) == len(types):
            continue   # proper split: gene node + protein node with different ids
        if len(group) > 1:
            problems.append(f'symbol "{group[0].get("label")}" has {len(group)} nodes of types {types}; '
                            'same-type duplicates should be merged, gene/protein must be distinct nodes')
    for n in nodes:
        if n.get("type") not in ("gene", "protein") and "gene" in str(n.get("also_type", "")):
            problems.append(f'node {n.get("id")} cannot be both gene and protein')
    for cx in spec.get("complexes", []):
        if not cx.get("source"):
            problems.append(f'complex {cx.get("id")} lacks source')
        for m in cx.get("members", []):
            if m not in ids:
                problems.append(f'complex unknown member {m}')
    rects, _ = _layout(spec)
    # apply the same node_size scaling the renderer uses, so overlaps caused by
    # data-driven enlargement are detected rather than only layout-time overlaps
    scaled = {}
    for nid, (x, y, w, h) in rects.items():
        n = next((q for q in nodes if q["id"] == nid), {})
        sc = _encoding_scale(spec, "node_size", n.get("value"))
        if sc and sc != 1.0:
            cx, cy = x + w / 2, y + h / 2
            w, h = w * sc, h * sc
            x, y = cx - w / 2, cy - h / 2
        scaled[nid] = (x, y, w, h)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            if a in scaled and b in scaled and _overlap(scaled[a], scaled[b]):
                problems.append(f'overlapping nodes {a},{b} (after node_size scaling)')
    files = [out_prefix + x for x in (".svg", ".png", ".pdf", ".spec.json")]
    for p in files:
        if not os.path.isfile(p) or os.path.getsize(p) == 0:
            problems.append(f'missing/empty export {os.path.basename(p)}')
    svg = out_prefix + ".svg"
    editable = False
    if os.path.isfile(svg):
        try:
            root = ET.parse(svg).getroot()
            texts = [e for e in root.iter() if e.tag.rsplit("}", 1)[-1] == "text"]
            editable = bool(nodes) and bool(texts)
            if nodes and not texts:
                problems.append("SVG has no editable text")
        except ET.ParseError as exc:
            problems.append(f'invalid SVG: {exc}')
    uncertain = [f'{e.get("from")}->{e.get("to")}' for e in spec.get("edges", [])
                 if e.get("kind") == "direction_unknown"]
    report = {"ok": not problems, "problems": problems, "direction_uncertain_edges": uncertain,
              "n_nodes": len(nodes), "n_edges": len(spec.get("edges", [])),
              "n_legend": len(spec.get("legend", [])),
              "svg_text_is_editable": editable, "files": files}
    with open(out_prefix + "_check.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    return report


def edit_svg_text(source_svg, edits, out_svg):
    source_svg, out_svg = str(source_svg), str(out_svg)
    for _, item in ET.iterparse(source_svg, events=("start-ns",)):
        ET.register_namespace(item[0], item[1])
    tree = ET.parse(source_svg)
    root = tree.getroot()
    by_id = {e.get("id"): e for e in root.iter() if e.get("id")}
    before = set(by_id)
    records = []
    for eid, new in edits.items():
        target = by_id.get(eid)
        if target is None:
            raise ValueError(f"element not found: {eid}")
        tnodes = ([target] if target.tag.rsplit("}", 1)[-1] == "text" else
                  [e for e in target.iter() if e.tag.rsplit("}", 1)[-1] == "text"])
        if not tnodes:
            raise ValueError(f"no editable text: {eid}")
        old = "".join(tnodes[0].itertext())
        tnodes[0].text = str(new)
        for extra in tnodes[1:]:
            extra.text = ""
        records.append({"source_file": source_svg, "element_id": eid,
                        "old_value": old, "new_value": str(new), "output_file": out_svg})
    Path(out_svg).parent.mkdir(parents=True, exist_ok=True)
    tree.write(out_svg, encoding="utf-8", xml_declaration=True)
    after = {e.get("id") for e in ET.parse(out_svg).getroot().iter() if e.get("id")}
    if before != after:
        raise RuntimeError("edit changed element ID set")
    return records


if __name__ == "__main__":
    spec = build_spec("synthetic_demo", "Synthetic pathway (interface example)")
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
    spec["legend"] = [{"kind": "protein", "label": "Protein"}, {"kind": "gene", "label": "Gene (italic)"},
                      {"kind": "activates", "label": "Activation"}, {"kind": "inhibits", "label": "Inhibition"},
                      {"kind": "phosphorylates", "label": "Phosphorylation"}, {"kind": "binds", "label": "Binding"}]
    draw_pathway(spec, "/tmp/pathway_demo")
    rep = verify(spec, "/tmp/pathway_demo")
    assert rep["ok"], rep
    rec = edit_svg_text("/tmp/pathway_demo.svg", {"text_kin": "Kinase edited"}, "/tmp/pathway_demo_edited.svg")
    print(json.dumps({"verify": rep["ok"], "editable": rep["svg_text_is_editable"], "edits": len(rec)}))
    print("self-test OK")
