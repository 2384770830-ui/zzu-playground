"""Source-bound, editable scientific figures. Requires only matplotlib.

One specification produces SVG (real text), PNG (300 dpi by default), PDF
(vector, embedded TrueType) and a JSON specification for reproducible edits.
Existing SVG files can be edited by element ID without rasterising them.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
matplotlib.rcParams.update({
    "svg.fonttype": "none",       # keep SVG labels as selectable <text>
    "pdf.fonttype": 42,           # embed TrueType rather than Type-3 paths
    "ps.fonttype": 42,
    "font.family": "DejaVu Sans",
})
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle

NODE_STYLE = {
    "protein": ("#e8f0fe", "#1f4e79"), "gene": ("#e2efda", "#375623"),
    "complex": ("#fce4d6", "#833c00"), "molecule": ("#fff2cc", "#7f6000"),
    "process": ("#f2f2f2", "#404040"), "data": ("#e6f7f7", "#006060"),
    "apparatus": ("#f5e6ff", "#5b2d86"), "default": ("#fafafa", "#444444"),
}
EDGE_STYLE = {
    "activates": ("#c62828", True), "inhibits": ("#1565c0", True),
    "regulates": ("#2e7d32", True), "converts": ("#6d4c41", True),
    "leads_to": ("#2e7d32", True), "causal": ("#2e7d32", True),
    "temporal": ("#2e7d32", True), "phosphorylates": ("#6a1b9a", True),
    "transports": ("#00838f", True), "flows": ("#00838f", True),
    "binds": ("#6a1b9a", False), "connects": ("#616161", False),
    "contains": ("#616161", False), "unknown": ("#757575", False),
}


def build_spec(case_id, title):
    return {"case_id": case_id, "title": title,
            "canvas": {"width_cm": 17.4, "height_cm": 10.0, "dpi": 300},
            "nodes": [], "edges": [], "groups": [], "legend": [], "notes": []}


def _rects(spec):
    """Return node rectangles (x, y, w, h), using explicit or layered layout."""
    nodes = spec.get("nodes", [])
    if not nodes:
        return {}
    ids = [n["id"] for n in nodes]
    if all("x" in n and "y" in n for n in nodes):
        return {n["id"]: (float(n["x"]), float(n["y"]),
                          float(n.get("w", 0.18)), float(n.get("h", 0.09)))
                for n in nodes}
    # Longest-path ranks give an upstream-to-downstream layout. Cyclic or
    # unknown nodes remain in rank zero rather than disappearing.
    succ = {i: [] for i in ids}
    pred = {i: [] for i in ids}
    for e in spec.get("edges", []):
        a, b = e.get("from"), e.get("to")
        if a in succ and b in succ and a != b:
            succ[a].append(b)
            pred[b].append(a)
    rank = {i: 0 for i in ids}
    for _ in range(len(ids)):
        changed = False
        for a in ids:
            for b in succ[a]:
                if rank[b] < rank[a] + 1:
                    rank[b] = rank[a] + 1
                    changed = True
        if not changed:
            break
    # If relaxation hit the node count, a cycle exists: use stable input order.
    if max(rank.values(), default=0) >= len(ids):
        rank = {i: 0 for i in ids}
    layers = {}
    for i in ids:
        layers.setdefault(rank[i], []).append(i)
    rects = {}
    ncols = len(layers)
    for r in sorted(layers):
        layer = layers[r]
        for j, i in enumerate(layer):
            n = next(x for x in nodes if x["id"] == i)
            w, h = float(n.get("w", 0.18)), float(n.get("h", 0.09))
            cx = (r + 1) / (ncols + 1)
            cy = 1 - (j + 1) / (len(layer) + 1)
            rects[i] = (cx - w / 2, cy - h / 2, w, h)
    return rects


def _center(rect):
    x, y, w, h = rect
    return x + w / 2, y + h / 2


def _boundary(rect, toward):
    """Intersection of the centre-to-target ray with the rectangle border."""
    x, y, w, h = rect
    cx, cy = _center(rect)
    tx, ty = toward
    dx, dy = tx - cx, ty - cy
    if abs(dx) + abs(dy) < 1e-12:
        return cx, cy
    candidates = []
    if abs(dx) > 1e-12:
        candidates.append((w / 2) / abs(dx))
    if abs(dy) > 1e-12:
        candidates.append((h / 2) / abs(dy))
    t = min(candidates)
    return cx + t * dx, cy + t * dy


def _draw_node(ax, node, rect, default_fs):
    x, y, w, h = rect
    typ = node.get("type", "default")
    fc, ec = NODE_STYLE.get(typ, NODE_STYLE["default"])
    box = FancyBboxPatch((x, y), w, h,
                         boxstyle="round,pad=0.008,rounding_size=0.015",
                         fc=fc, ec=ec, lw=1.1, zorder=3)
    box.set_gid(f'node_{node["id"]}')
    ax.add_patch(box)
    label = ax.text(x + w / 2, y + h / 2, node.get("label", node["id"]),
                    ha="center", va="center", fontsize=node.get("font_size", default_fs),
                    color="#111111", zorder=4, wrap=True)
    label.set_gid(f'text_{node["id"]}')
    if node.get("sub_label"):
        ax.text(x + w / 2, y + 0.22 * h, node["sub_label"], ha="center", va="center",
                fontsize=max(6, node.get("font_size", default_fs) - 2),
                color="#555555", zorder=4)


def _draw_edge(ax, edge, rects, default_fs):
    a, b = edge.get("from"), edge.get("to")
    if a not in rects or b not in rects:
        return
    ca, cb = _center(rects[a]), _center(rects[b])
    start, end = _boundary(rects[a], cb), _boundary(rects[b], ca)
    kind = edge.get("kind", "unknown")
    color, directed = EDGE_STYLE.get(kind, EDGE_STYLE["unknown"])
    color = edge.get("color", color)
    lw = edge.get("line_width", 1.25)
    if kind == "inhibits":
        line = FancyArrowPatch(start, end, arrowstyle="-", color=color, lw=lw,
                               shrinkA=0, shrinkB=0, zorder=2)
        line.set_gid(f'edge_{a}_{b}')
        ax.add_patch(line)
        # T bar centred on the target boundary, perpendicular to the edge.
        dx, dy = end[0] - start[0], end[1] - start[1]
        length = math.hypot(dx, dy) or 1.0
        px, py = -dy / length * 0.012, dx / length * 0.012
        ax.plot([end[0] - px, end[0] + px], [end[1] - py, end[1] + py],
                color=color, lw=lw + 0.3, solid_capstyle="butt", zorder=4)
    else:
        arrow = FancyArrowPatch(start, end, arrowstyle="-|>" if directed else "-",
                                mutation_scale=11, color=color, lw=lw,
                                shrinkA=0, shrinkB=0, zorder=2)
        arrow.set_gid(f'edge_{a}_{b}')
        ax.add_patch(arrow)
    if edge.get("label"):
        mx, my = (start[0] + end[0]) / 2, (start[1] + end[1]) / 2
        ax.text(mx, my + 0.018, edge["label"], ha="center", va="center",
                fontsize=edge.get("font_size", default_fs - 1), color="#333333",
                bbox=dict(fc="white", ec="none", pad=0.8, alpha=0.9), zorder=5)


def _draw_groups(ax, spec, rects):
    for group in spec.get("groups", []):
        members = [rects[i] for i in group.get("members", []) if i in rects]
        if not members:
            continue
        pad = group.get("pad", 0.018)
        x0 = min(r[0] for r in members) - pad
        y0 = min(r[1] for r in members) - pad
        x1 = max(r[0] + r[2] for r in members) + pad
        y1 = max(r[1] + r[3] for r in members) + pad
        patch = Rectangle((x0, y0), x1 - x0, y1 - y0, fill=True,
                          fc=group.get("facecolor", "#f7f7f7"),
                          ec=group.get("edgecolor", "#777777"), lw=0.9,
                          ls="--", alpha=0.45, zorder=1)
        patch.set_gid(f'group_{group.get("id", group.get("label", "group"))}')
        ax.add_patch(patch)
        if group.get("label"):
            ax.text(x0 + 0.008, y1 - 0.012, group["label"], ha="left", va="top",
                    fontsize=8, color="#444444", zorder=2)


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
        else:
            color, directed = EDGE_STYLE.get(kind, ("#616161", False))
            handles.append(plt.Line2D([], [], color=item.get("color", color), lw=1.4,
                                      marker=">" if directed else None,
                                      markersize=5, label=label))
    if handles:
        ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, 0.01),
                  ncol=min(4, len(handles)), fontsize=7, frameon=False)


def _save_all(fig, spec, out_prefix):
    out = Path(out_prefix)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(str(out) + ".svg", format="svg")
    fig.savefig(str(out) + ".png", dpi=spec["canvas"].get("dpi", 300))
    fig.savefig(str(out) + ".pdf", format="pdf")
    with open(str(out) + ".spec.json", "w", encoding="utf-8") as f:
        json.dump(spec, f, ensure_ascii=False, indent=2)
    plt.close(fig)
    return out_prefix


def draw_schematic(spec, out_prefix):
    canvas = spec.get("canvas", {})
    fig, ax = plt.subplots(figsize=(canvas.get("width_cm", 17.4) / 2.54,
                                    canvas.get("height_cm", 10.0) / 2.54))
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
    if spec.get("title"):
        ax.set_title(spec["title"], fontsize=11, pad=8)
    rects = _rects(spec)
    _draw_groups(ax, spec, rects)
    default_fs = canvas.get("font_size", 9)
    for edge in spec.get("edges", []):
        _draw_edge(ax, edge, rects, default_fs)
    for node in spec.get("nodes", []):
        if node["id"] in rects:
            _draw_node(ax, node, rects[node["id"]], default_fs)
    _legend(ax, spec)
    fig.tight_layout()
    return _save_all(fig, spec, out_prefix)


def draw_chart(spec, out_prefix):
    """Draw data series without hard-coded values; retain the source spec."""
    canvas = spec.get("canvas", {})
    fig, ax = plt.subplots(figsize=(canvas.get("width_cm", 17.4) / 2.54,
                                    canvas.get("height_cm", 10.0) / 2.54))
    ax2 = None
    for s in spec.get("series", []):
        if s.get("axis") == "y2":
            if ax2 is None:
                ax2 = ax.twinx()
                u2 = spec.get("axes", {}).get("y2_unit")
                ax2.set_ylabel(f'{spec.get("axes", {}).get("y2_label", "")}' + (f' ({u2})' if u2 else ""))
            target = ax2
        else:
            target = ax
        if s.get("kind") == "bar" or (any(not isinstance(v, (int, float)) for v in s["x"]) and s.get("kind", "bar") == "bar"):
            # bars, with optional error bars; never join categorical points with a line
            xpos = s["x"] if all(isinstance(v, (int, float)) for v in s["x"]) else list(range(len(s["x"])))
            target.bar(xpos, s["y"], color=s.get("color"), label=s["name"], width=0.6,
                   yerr=s.get("yerr"), capsize=3, edgecolor="#333333", linewidth=0.5,
                   error_kw=dict(ecolor="#333333", elinewidth=0.9))
            if not all(isinstance(v, (int, float)) for v in s["x"]):
                target.set_xticks(xpos); target.set_xticklabels([str(v) for v in s["x"]])
        elif s.get("yerr") is not None or s.get("xerr") is not None:
            target.errorbar(s["x"], s["y"], yerr=s.get("yerr"), xerr=s.get("xerr"),
                        marker=s.get("marker", "o"), markersize=4, linewidth=1.2,
                        color=s.get("color"), label=s["name"], capsize=3,
                        ecolor=s.get("color", "#333333"), elinewidth=0.9)
        else:
            target.plot(s["x"], s["y"], marker=s.get("marker", "o"), markersize=4,
                    linewidth=1.2, color=s.get("color"), label=s["name"])
    ymax = max(max(s["y"]) for s in spec.get("series", [])) if spec.get("series") else 1
    for br in spec.get("significance", []):
        y = br.get("y", ymax * 1.08)
        ax.plot([br["x1"], br["x1"], br["x2"], br["x2"]], [y - ymax * 0.02, y, y, y - ymax * 0.02],
                color="#222222", linewidth=0.8)
        ax.text((br["x1"] + br["x2"]) / 2, y + ymax * 0.01, br["label"], ha="center", va="bottom",
                fontsize=7, color="#222222")
    axes = spec.get("axes", {})
    def label(name):
        return f'{axes.get(name + "_label", "")} ({axes[name + "_unit"]})' if axes.get(name + "_unit") else axes.get(name + "_label", "")
    ax.set_xlabel(label("x")); ax.set_ylabel(label("y"))
    if spec.get("title"):
        ax.set_title(spec["title"], fontsize=11)
    legend_info = {"placed": False, "overlaps_data": False}
    if spec.get("series"):
        if ax2 is not None:
            h1, l1 = ax.get_legend_handles_labels(); h2, l2 = ax2.get_legend_handles_labels()
            leg = ax.legend(h1 + h2, l1 + l2, fontsize=7, frameon=False, loc="best")
        else:
            leg = ax.legend(fontsize=7, frameon=False, loc="best")
        fig.canvas.draw()
        lb = leg.get_window_extent()
        pts = []
        for line in ax.get_lines():
            pts.extend(line.get_xydata())
        for patch in ax.patches:
            pts.append((patch.get_x() + patch.get_width() / 2, patch.get_height()))
        if pts:
            ax_bb = ax.get_window_extent()
            inv = ax.transData.inverted()
            for (px, py) in pts:
                sx, sy = ax.transData.transform((px, py))
                if lb.x0 <= sx <= lb.x1 and lb.y0 <= sy <= lb.y1:
                    legend_info["overlaps_data"] = True
                    break
        if legend_info["overlaps_data"]:
            if ax2 is not None:
                h1, l1 = ax.get_legend_handles_labels(); h2, l2 = ax2.get_legend_handles_labels()
                ax.legend(h1 + h2, l1 + l2, fontsize=7, frameon=False, loc="upper left", bbox_to_anchor=(1.12, 1.0))
            else:
                ax.legend(fontsize=7, frameon=False, loc="upper left", bbox_to_anchor=(1.01, 1.0))
            legend_info["overlaps_data"] = False
            legend_info["moved_outside"] = True
        legend_info["placed"] = True
    spec["legend_check"] = legend_info
    ax.grid(alpha=0.25, lw=0.5)
    fig.tight_layout()
    return _save_all(fig, spec, out_prefix)


def _overlap(a, b):
    ax, ay, aw, ah = a; bx, by, bw, bh = b
    return min(ax + aw, bx + bw) - max(ax, bx) > 0.002 and min(ay + ah, by + bh) - max(ay, by) > 0.002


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
            problems.append(f'edge references unknown node: {e.get("from")}->{e.get("to")}')
        if not e.get("source"):
            problems.append(f'edge {e.get("from")}->{e.get("to")} lacks source')
    used = {n.get("kind", n.get("type", "default")) for n in nodes} | {e.get("kind", "unknown") for e in spec.get("edges", [])}
    for item in spec.get("legend", []):
        if item.get("kind") not in used:
            problems.append(f'legend kind not used: {item.get("kind")}')
    for g in spec.get("groups", []):
        if not g.get("source"):
            problems.append(f'group {g.get("id", g.get("label"))} lacks source')
        for member in g.get("members", []):
            if member not in ids:
                problems.append(f'group references unknown node: {member}')
    rects = _rects(spec)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            if a in rects and b in rects and _overlap(rects[a], rects[b]):
                problems.append(f'overlapping nodes: {a}, {b}')
    if spec.get("series"):
        axes_ = spec.get("axes", {})
        categorical_x = any(not isinstance(v, (int, float)) for s_ in spec["series"] for v in s_.get("x", []))
        for name in ("x", "y"):
            if not axes_.get(f"{name}_label"):
                problems.append(f'{name} axis lacks a label')
            if name == "x" and categorical_x:
                continue   # a categorical axis has no unit
            if not axes_.get(f"{name}_unit"):
                problems.append(f'{name} axis lacks a unit (use "1" for dimensionless)')
        if any(s_.get("axis") == "y2" for s_ in spec["series"]):
            if not axes_.get("y2_label") or not axes_.get("y2_unit"):
                problems.append('secondary y axis used but y2_label/y2_unit missing')
        for s_ in spec["series"]:
            if not s_.get("source"):
                problems.append(f'series {s_.get("name")} lacks source')
            if s_.get("yerr") is not None and not s_.get("yerr_source"):
                problems.append(f'series {s_.get("name")} has error bars without yerr_source')
        for br in spec.get("significance", []):
            if not br.get("source"):
                problems.append(f'significance mark {br.get("label")} lacks source')
            if br.get("label") and not str(br["label"]).startswith(("p", "P", "*", "n.s", "NS")):
                problems.append(f'significance label "{br["label"]}" is not a p-value or star convention')
    # exported PDF fonts must be embedded when pdffonts is available
    font_check = {"checked": False}
    import shutil, subprocess
    pdf_path = out_prefix + ".pdf"
    if shutil.which("pdffonts") and os.path.isfile(pdf_path):
        try:
            out = subprocess.run(["pdffonts", pdf_path], capture_output=True, text=True, timeout=60).stdout
            rows = [l.split() for l in out.splitlines()[2:] if l.strip()]
            ne = [r[0] for r in rows if r and r[-1] == "no"]
            font_check = {"checked": True, "n_fonts": len(rows), "not_embedded": ne}
            if ne:
                problems.append(f"PDF has non-embedded fonts: {ne}")
        except Exception as exc:
            font_check = {"checked": False, "error": str(exc)}
    if spec.get("legend_check", {}).get("overlaps_data"):
        problems.append("legend overlaps data points")
    files = [out_prefix + ext for ext in (".svg", ".png", ".pdf", ".spec.json")]
    for p in files:
        if not os.path.isfile(p) or os.path.getsize(p) == 0:
            problems.append(f'missing or empty export: {os.path.basename(p)}')
    svg_path = out_prefix + ".svg"
    if os.path.isfile(svg_path):
        try:
            root = ET.parse(svg_path).getroot()
            texts = [e for e in root.iter() if e.tag.rsplit("}", 1)[-1] == "text"]
            if nodes and not texts:
                problems.append("SVG contains no editable text elements")
        except ET.ParseError as exc:
            problems.append(f"invalid SVG: {exc}")
    report = {"ok": not problems, "problems": problems,
              "export_font_check": font_check, "legend_check": spec.get("legend_check"), "n_nodes": len(nodes),
              "n_edges": len(spec.get("edges", [])), "n_legend": len(spec.get("legend", [])),
              "svg_text_is_editable": os.path.isfile(svg_path) and "SVG contains no editable text elements" not in problems,
              "files": files}
    with open(out_prefix + "_check.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    return report


def edit_svg_text(source_svg, edits, out_svg):
    """Edit only text associated with source element IDs; preserve all other IDs."""
    source_svg, out_svg = str(source_svg), str(out_svg)
    source_hash = hashlib.sha256(Path(source_svg).read_bytes()).hexdigest()
    # Preserve namespace prefixes instead of emitting ns0/ns1 names.
    for event, item in ET.iterparse(source_svg, events=("start-ns",)):
        ET.register_namespace(item[0], item[1])
    tree = ET.parse(source_svg)
    root = tree.getroot()
    by_id = {e.get("id"): e for e in root.iter() if e.get("id")}
    before_ids = set(by_id)
    records = []
    for element_id, new_value in edits.items():
        target = by_id.get(element_id)
        if target is None:
            raise ValueError(f"source SVG element not found: {element_id}")
        text_nodes = ([target] if target.tag.rsplit("}", 1)[-1] == "text" else
                      [e for e in target.iter() if e.tag.rsplit("}", 1)[-1] == "text"])
        if not text_nodes:
            raise ValueError(f"element has no editable text: {element_id}")
        old = "".join(text_nodes[0].itertext())
        text_nodes[0].text = str(new_value)
        for extra in text_nodes[1:]:
            extra.text = ""
        records.append({"source_file": source_svg, "element_id": element_id,
                        "old_value": old, "new_value": str(new_value),
                        "output_file": out_svg})
    Path(out_svg).parent.mkdir(parents=True, exist_ok=True)
    tree.write(out_svg, encoding="utf-8", xml_declaration=True)
    after = ET.parse(out_svg).getroot()
    after_ids = {e.get("id") for e in after.iter() if e.get("id")}
    if before_ids != after_ids:
        raise RuntimeError("source-preserving edit changed the element ID set")
    return records


def render_svg(svg_path, out_prefix):
    """Render an edited SVG with available real tools; report failures honestly."""
    results = {}
    try:
        import cairosvg
        cairosvg.svg2png(url=str(svg_path), write_to=out_prefix + ".png", dpi=300)
        cairosvg.svg2pdf(url=str(svg_path), write_to=out_prefix + ".pdf")
        results = {"png": "success", "pdf": "success", "renderer": "cairosvg"}
    except Exception as exc:
        results = {"png": "not_rendered", "pdf": "not_rendered", "error": str(exc)}
    with open(out_prefix + "_render.json", "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    return results


if __name__ == "__main__":
    spec = build_spec("synthetic_demo", "Synthetic schematic (not a test answer)")
    spec["nodes"] = [
        {"id": "a", "label": "Receptor", "type": "protein", "source": "synthetic example"},
        {"id": "b", "label": "Kinase", "type": "protein", "source": "synthetic example"},
        {"id": "c", "label": "Transcription factor", "type": "protein", "source": "synthetic example"},
    ]
    spec["edges"] = [
        {"from": "a", "to": "b", "kind": "activates", "source": "synthetic example"},
        {"from": "b", "to": "c", "kind": "inhibits", "source": "synthetic example"},
    ]
    spec["legend"] = [{"kind": "protein", "label": "Protein"},
                      {"kind": "activates", "label": "Activation"},
                      {"kind": "inhibits", "label": "Inhibition"}]
    draw_schematic(spec, "/tmp/sci_fig_v2_demo")
    report = verify(spec, "/tmp/sci_fig_v2_demo")
    assert report["ok"], report
    records = edit_svg_text("/tmp/sci_fig_v2_demo.svg", {"text_a": "Receptor edited"},
                            "/tmp/sci_fig_v2_demo_edited.svg")
    print(json.dumps({"verify": report["ok"], "edit_records": len(records)}, ensure_ascii=False))
    print("self-test OK")
