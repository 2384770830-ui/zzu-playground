"""Source-bound, editable apparatus / process-flow / technical-route figures.

Three layout modes share one spec-driven renderer:
  flow      numbered steps left->right, parallel branches as rows, recycle arcs,
            waste outlets; step order checked against edge direction.
  route     research stages as left->right bands with member methods/milestones
            and inter-stage dependency arrows (progression, not a flat list).
  apparatus explicit coordinates or a deterministic grid; pipes/connections and
            material-flow arrows.
SVG keeps real <text>; PDF embeds TrueType; PNG 300 dpi; spec JSON retained for
re-drawing. Existing SVG editable by element ID without rasterising.
Requires only matplotlib.
"""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
matplotlib.rcParams.update({"svg.fonttype": "none", "pdf.fonttype": 42,
                            "ps.fonttype": 42, "font.family": "DejaVu Sans"})
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle

NODE_STYLE = {
    "reactor": ("#e8f0fe", "#1f4e79"), "vessel": ("#e8f0fe", "#1f4e79"),
    "pump": ("#dceefb", "#0b5394"), "valve": ("#dceefb", "#0b5394"),
    "sensor": ("#e6f7f7", "#006060"), "pipe": ("#f2f2f2", "#616161"),
    "sample": ("#fff2cc", "#7f6000"), "reagent": ("#fff2cc", "#7f6000"),
    "product": ("#e2efda", "#375623"), "waste": ("#fce4d6", "#833c00"),
    "stage": ("#f5e6ff", "#5b2d86"), "milestone": ("#fce4ec", "#880e4f"),
    "step": ("#e8f0fe", "#1f4e79"), "default": ("#fafafa", "#444444"),
}
# kind -> (color, directed, linestyle)
EDGE_STYLE = {
    "flows": ("#00838f", True, "-"),
    "connects": ("#616161", False, "-"),
    "controls": ("#6a1b9a", True, "--"),
    "recycle": ("#ef6c00", True, "-"),
    "waste": ("#833c00", True, "-"),
    "info": ("#1565c0", True, ":"),
    "leads_to": ("#2e7d32", True, "-"),
    "unknown": ("#757575", False, "-"),
}
TERMINAL_TYPES = {"waste", "product", "output", "termination"}


def _has_cjk(text):
    return any("\u4e00" <= ch <= "\u9fff" for ch in (text or ""))


def _select_cjk_font():
    """Pick an installed CJK-capable font so Chinese labels do not become boxes."""
    from matplotlib import font_manager
    available = {f.name for f in font_manager.fontManager.ttflist}
    prefs = ["Noto Sans CJK SC", "Noto Sans CJK TC", "Noto Sans CJK JP",
             "Noto Sans CJK HK", "WenQuanYi Zen Hei", "WenQuanYi Micro Hei",
             "Source Han Sans SC", "AR PL UMing CN", "AR PL KaitiM GB"]
    for p in prefs:
        if p in available:
            return p
    for n in sorted(available):
        if "CJK" in n or "WenQuanYi" in n or "Hei" in n:
            return n
    return None


def _apply_font(spec):
    texts = [spec.get("title", "")]
    texts += [n.get("label", "") for n in spec.get("nodes", [])]
    texts += [e.get("label", "") for e in spec.get("edges", [])]
    texts += list(spec.get("stages", []))
    if any(_has_cjk(t) for t in texts):
        font = _select_cjk_font()
        if font:
            matplotlib.rcParams["font.family"] = [font, "DejaVu Sans"]
            spec["font_used"] = font
        else:
            spec["font_used"] = None  # no CJK font available; caller must note it
    else:
        matplotlib.rcParams["font.family"] = ["DejaVu Sans"]
        spec["font_used"] = "DejaVu Sans"
    return spec.get("font_used")


def build_spec(case_id, title, mode="flow"):
    return {"case_id": case_id, "title": title, "mode": mode,
            "canvas": {"width_cm": 19.0, "height_cm": 11.0, "dpi": 300, "font_size": 9},
            "stages": [], "nodes": [], "edges": [], "legend": [], "notes": []}


def _step_of(n, i):
    return n.get("step", i)


def _layout(spec):
    nodes = spec["nodes"]
    if not nodes:
        return {}, {}
    if all("x" in n and "y" in n for n in nodes):
        return {n["id"]: (float(n["x"]), float(n["y"]),
                          float(n.get("w", 0.14)), float(n.get("h", 0.08))) for n in nodes}, {}
    mode = spec.get("mode", "flow")
    rects, bands = {}, {}
    if mode == "route":
        stages = spec.get("stages") or list(dict.fromkeys(
            n.get("stage", "stage") for n in nodes))
        nb = max(1, len(stages))
        for bi, st in enumerate(stages):
            x0, x1 = bi / nb + 0.02, (bi + 1) / nb - 0.02
            bands[st] = (x0, x1)
            members = [n for n in nodes if n.get("stage", "stage") == st]
            nr = max(1, len(members))
            for ri, n in enumerate(members):
                w = float(n.get("w", (x1 - x0) * 0.72)); h = float(n.get("h", 0.08))
                cx = (x0 + x1) / 2; cy = 1 - (ri + 1) / (nr + 1)
                rects[n["id"]] = (cx - w / 2, cy - h / 2, w, h)
    elif mode == "apparatus":
        nc = max(1, math.ceil(math.sqrt(len(nodes))))
        nr = math.ceil(len(nodes) / nc)
        for i, n in enumerate(nodes):
            r, c = divmod(i, nc)
            w = float(n.get("w", 0.16)); h = float(n.get("h", 0.09))
            cx = (c + 0.5) / nc; cy = 1 - (r + 0.5) / nr
            rects[n["id"]] = (cx - w / 2, cy - h / 2, w, h)
    else:  # flow
        keys = sorted({_step_of(n, i) for i, n in enumerate(nodes)})
        nb = max(1, len(keys))
        for ci, k in enumerate(keys):
            x0, x1 = ci / nb + 0.02, (ci + 1) / nb - 0.02
            members = [n for i, n in enumerate(nodes) if _step_of(n, i) == k]
            nr = max(1, len(members))
            for ri, n in enumerate(members):
                w = float(n.get("w", (x1 - x0) * 0.72)); h = float(n.get("h", 0.08))
                cx = (x0 + x1) / 2; cy = 1 - (ri + 1) / (nr + 1)
                rects[n["id"]] = (cx - w / 2, cy - h / 2, w, h)
    return rects, bands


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


def _draw_bands(ax, bands):
    for st, (x0, x1) in bands.items():
        ax.add_patch(Rectangle((x0, 0.04), x1 - x0, 0.92, fc="#f7f9fc",
                               ec="#b0bec5", lw=0.8, ls=":", alpha=0.5, zorder=0))
        ax.text((x0 + x1) / 2, 0.975, st, ha="center", va="top",
                fontsize=8, color="#546e7a", zorder=1)


def _draw_node(ax, n, r, fs):
    x, y, w, h = r
    typ = n.get("type", "step")
    fc, ec = NODE_STYLE.get(typ, NODE_STYLE["default"])
    box = FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.006,rounding_size=0.012",
                         fc=fc, ec=ec, lw=1.1, zorder=3)
    box.set_gid(f'node_{n["id"]}')
    ax.add_patch(box)
    label = n.get("label", n["id"])
    if n.get("step") is not None:
        label = f'{n["step"]}. {label}'
    t = ax.text(x + w / 2, y + h / 2, label, ha="center", va="center",
                fontsize=n.get("font_size", fs), color="#111111", zorder=4)
    t.set_gid(f'text_{n["id"]}')


def _is_recycle(spec, e):
    if e.get("kind") == "recycle":
        return True
    if spec.get("mode", "flow") != "flow":
        return False
    fa = next((n for n in spec["nodes"] if n["id"] == e.get("from")), None)
    fb = next((n for n in spec["nodes"] if n["id"] == e.get("to")), None)
    if fa is None or fb is None:
        return False
    ia = next(i for i, n in enumerate(spec["nodes"]) if n["id"] == fa["id"])
    ib = next(i for i, n in enumerate(spec["nodes"]) if n["id"] == fb["id"])
    return _step_of(fa, ia) > _step_of(fb, ib)


def _draw_edge(ax, spec, e, rects, fs):
    a, b = e.get("from"), e.get("to")
    if a not in rects or b not in rects:
        return
    kind = e.get("kind", "flows")
    color, directed, ls = EDGE_STYLE.get(kind, EDGE_STYLE["unknown"])
    color = e.get("color", color)
    lw = e.get("line_width", 1.3)
    ca, cb = _center(rects[a]), _center(rects[b])
    start, end = _boundary(rects[a], cb), _boundary(rects[b], ca)
    conn = "arc3,rad=0.35" if _is_recycle(spec, e) else "arc3,rad=0.0"
    patch = FancyArrowPatch(start, end, arrowstyle="-|>" if directed else "-",
                            mutation_scale=11, color=color, lw=lw, linestyle=ls,
                            connectionstyle=conn, zorder=2)
    patch.set_gid(f'edge_{a}_{b}')
    ax.add_patch(patch)
    if e.get("label"):
        mx, my = (start[0] + end[0]) / 2, (start[1] + end[1]) / 2
        off = 0.05 if _is_recycle(spec, e) else 0.018
        ax.text(mx, my + off, e["label"], ha="center", va="center",
                fontsize=e.get("font_size", fs - 1), color="#333333",
                bbox=dict(fc="white", ec="none", pad=0.8, alpha=0.9), zorder=5)


def _draw_zoom_inset(ax, spec, rects):
    """Draw a magnified inset for nodes the spec marks with zoom=True.

    Shows the node's label plus its declared interfaces (ports) enlarged, with a
    leader line back to the original node, so interface alignment is inspectable.
    """
    zoomed = [n for n in spec.get("nodes", []) if n.get("zoom") and n["id"] in rects]
    if not zoomed:
        return []
    infos = []
    k = 0
    for n in zoomed:
        x, y, w, h = rects[n["id"]]
        cx, cy = x + w / 2, y + h / 2
        iw, ih = 0.22, 0.16
        ix = 0.74 if cx < 0.5 else 0.04
        iy = 0.04 + k * (ih + 0.03)
        k += 1
        ax.add_patch(Rectangle((ix, iy), iw, ih, fill=True, fc="#fffde7", ec="#8a6d00",
                               lw=1.0, ls="--", zorder=6))
        ax.annotate("", xy=(cx, cy), xytext=(ix + iw / 2, iy + ih / 2),
                    arrowprops=dict(arrowstyle="-", color="#8a6d00", lw=0.8, ls=":"), zorder=5)
        ax.text(ix + 0.01, iy + ih - 0.015, f'zoom: {n.get("label", n["id"])}', ha="left", va="top",
                fontsize=7.5, color="#5d4000", zorder=7)
        ports = n.get("ports") or []
        for pi, port in enumerate(ports):
            ax.text(ix + 0.01, iy + ih - 0.05 - pi * 0.03, f'  • {port}', ha="left", va="top",
                    fontsize=6.5, color="#333333", zorder=7)
        infos.append({"node": n["id"], "ports": ports, "inset": [round(ix, 3), round(iy, 3), iw, ih]})
    return infos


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
            color, directed, ls = EDGE_STYLE[kind]
            handles.append(plt.Line2D([], [], color=item.get("color", color), lw=1.4,
                                      linestyle=ls, marker=">" if directed else None,
                                      markersize=5, label=label))
    if handles:
        ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, 0.015),
                  ncol=min(4, len(handles)), fontsize=7, frameon=False)


def _save(fig, spec, out):
    p = Path(out); p.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(str(p) + ".svg", format="svg")
    fig.savefig(str(p) + ".png", dpi=spec["canvas"].get("dpi", 300))
    fig.savefig(str(p) + ".pdf", format="pdf")
    with open(str(p) + ".spec.json", "w", encoding="utf-8") as f:
        json.dump(spec, f, ensure_ascii=False, indent=2)
    plt.close(fig)
    return out


def draw(spec, out_prefix):
    _apply_font(spec)
    c = spec.get("canvas", {})
    fig, ax = plt.subplots(figsize=(c.get("width_cm", 19.0) / 2.54,
                                    c.get("height_cm", 11.0) / 2.54))
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
    if spec.get("title"):
        ax.set_title(spec["title"], fontsize=11, pad=8)
    rects, bands = _layout(spec)
    _draw_bands(ax, bands)
    fs = c.get("font_size", 9)
    for e in spec.get("edges", []):
        _draw_edge(ax, spec, e, rects, fs)
    for n in spec.get("nodes", []):
        if n["id"] in rects:
            _draw_node(ax, n, rects[n["id"]], fs)
    zoom_info = _draw_zoom_inset(ax, spec, rects)
    if zoom_info:
        spec["zoom_insets"] = zoom_info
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
    touched = set()
    for e in spec.get("edges", []):
        a, b = e.get("from"), e.get("to")
        if a not in ids or b not in ids:
            problems.append(f'edge unknown node {a}->{b}')
            continue
        touched.add(a); touched.add(b)
        if not e.get("source"):
            problems.append(f'edge {a}->{b} lacks source')
        # reversed main-sequence flow that is not an explicit recycle/waste
        if spec.get("mode", "flow") == "flow" and e.get("kind", "flows") == "flows":
            fa = next(n for n in nodes if n["id"] == a)
            fb = next(n for n in nodes if n["id"] == b)
            ia = next(i for i, n in enumerate(nodes) if n["id"] == a)
            ib = next(i for i, n in enumerate(nodes) if n["id"] == b)
            if _step_of(fa, ia) > _step_of(fb, ib):
                problems.append(f'reversed flow {a}->{b} not marked recycle')
    for n in nodes:
        if n["id"] not in touched and n.get("type") not in TERMINAL_TYPES:
            problems.append(f'isolated node {n["id"]} (no connection)')
    # --- step numbering must be contiguous and match declared sequence ---
    if spec.get("mode", "flow") == "flow":
        steps = sorted({n.get("step") for n in nodes if n.get("step") is not None})
        if steps:
            expected = list(range(steps[0], steps[0] + len(steps)))
            if steps != expected:
                problems.append(f'step numbering not contiguous: {steps} (expected {expected})')
        # nodes claiming the same step are parallel branches: record, do not flag
        by_step = {}
        for n in nodes:
            if n.get("step") is not None:
                by_step.setdefault(n["step"], []).append(n["id"])
        parallel = {k: v for k, v in by_step.items() if len(v) > 1}
    else:
        parallel = {}
    # --- dangling arrows: an edge endpoint must exist; a terminal node must have an inlet ---
    ids_set = set(ids)
    for e in spec.get("edges", []):
        if e.get("from") not in ids_set or e.get("to") not in ids_set:
            problems.append(f'dangling edge {e.get("from")}->{e.get("to")} (endpoint missing)')
    in_deg = {i: 0 for i in ids_set}
    for e in spec.get("edges", []):
        if e.get("to") in in_deg:
            in_deg[e["to"]] += 1
    for n in nodes:
        if n.get("type") in TERMINAL_TYPES and in_deg.get(n["id"], 0) == 0:
            problems.append(f'terminal node {n["id"]} has no inlet (dangling terminal)')
    # --- route mode: dependencies must flow forward between stages ---
    if spec.get("mode") == "route":
        # every stage should declare a milestone and an output; inputs must be
        # outputs of an earlier stage (progression, not a flat list)
        st_meta = spec.get("stage_meta") or {}
        stage_order = list(spec.get("stages") or [])
        produced = set()
        for st in stage_order:
            meta = st_meta.get(st, {})
            if not meta.get("milestone"):
                problems.append(f'stage "{st}" lacks a milestone')
            if not meta.get("output"):
                problems.append(f'stage "{st}" lacks an output')
            for inp in meta.get("inputs", []):
                if inp not in produced:
                    problems.append(f'stage "{st}" input "{inp}" is not produced by an earlier stage')
            produced |= set(meta.get("output") if isinstance(meta.get("output"), list) else [meta.get("output")])
        pos = {st: i for i, st in enumerate(stage_order)}
        for e in spec.get("edges", []):
            a = next((n for n in nodes if n["id"] == e.get("from")), None)
            b = next((n for n in nodes if n["id"] == e.get("to")), None)
            if a and b and stage_order:
                if pos.get(a.get("stage"), -1) > pos.get(b.get("stage"), -1):
                    problems.append(f'route dependency {e["from"]}->{e["to"]} goes backward across stages')
    # --- split/merge bookkeeping (task direction 3): declared splits/merges must match topology ---
    out_deg = {i: 0 for i in ids_set}
    for e in spec.get("edges", []):
        if e.get("from") in out_deg:
            out_deg[e["from"]] += 1
    splits = {i for i, d in out_deg.items() if d > 1}
    merges = {i for i, d in in_deg.items() if d > 1}
    for n in nodes:
        declared = n.get("junction")
        actual = ("split" if n["id"] in splits else "") + ("merge" if n["id"] in merges else "")
        if declared and declared not in actual:
            problems.append(f'node {n["id"]} declared junction "{declared}" but topology is "{actual or "plain"}"')
        if not declared and actual and n.get("type") not in TERMINAL_TYPES:
            # implicit split/merge is allowed but recorded so the legend can explain it
            pass
    used = ({n.get("type", "step") for n in nodes} |
            {e.get("kind", "flows") for e in spec.get("edges", [])})
    for item in spec.get("legend", []):
        if item.get("kind") not in used:
            problems.append(f'legend kind not used: {item.get("kind")}')
    rects, _ = _layout(spec)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            if a in rects and b in rects and _overlap(rects[a], rects[b]):
                problems.append(f'overlapping nodes {a},{b}')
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
    # exported PDF fonts must be embedded (pdffonts when available)
    font_check = {"checked": False}
    pdf_path = out_prefix + ".pdf"
    if shutil.which("pdffonts") and os.path.isfile(pdf_path):
        try:
            out = subprocess.run(["pdffonts", pdf_path], capture_output=True, text=True, timeout=60).stdout
            lines = [l for l in out.splitlines()[2:] if l.strip()]
            ne = [l.split()[0] for l in lines if l.strip().split()[-1:] == ["no"] or " no " in (" " + " ".join(l.split()) + " ")]
            font_check = {"checked": True, "n_fonts": len(lines), "not_embedded": ne}
            if ne:
                problems.append(f"PDF has non-embedded fonts: {ne}")
        except Exception as exc:
            font_check = {"checked": False, "error": str(exc)}
    report = {"ok": not problems, "problems": problems, "parallel_branches": parallel,
              "splits": sorted(splits), "merges": sorted(merges), "export_font_check": font_check,
              "n_nodes": len(nodes),
              "n_edges": len(spec.get("edges", [])), "svg_text_is_editable": editable,
              "font_used": spec.get("font_used"), "files": files}
    with open(out_prefix + "_check.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    return report


def edit_svg_text(source_svg, edits, out_svg):
    source_svg, out_svg = str(source_svg), str(out_svg)
    for _, item in ET.iterparse(source_svg, events=("start-ns",)):
        ET.register_namespace(item[0], item[1])
    tree = ET.parse(source_svg); root = tree.getroot()
    by_id = {e.get("id"): e for e in root.iter() if e.get("id")}
    before = set(by_id); records = []
    for eid, new in edits.items():
        t = by_id.get(eid)
        if t is None:
            raise ValueError(f"element not found: {eid}")
        tn = ([t] if t.tag.rsplit("}", 1)[-1] == "text" else
              [e for e in t.iter() if e.tag.rsplit("}", 1)[-1] == "text"])
        if not tn:
            raise ValueError(f"no editable text: {eid}")
        old = "".join(tn[0].itertext())
        tn[0].text = str(new)
        for extra in tn[1:]:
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
    spec = build_spec("synthetic_demo", "Synthetic process flow (interface example)", mode="flow")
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
    spec["legend"] = [{"kind": "reactor", "label": "Reactor"}, {"kind": "pump", "label": "Pump"},
                      {"kind": "flows", "label": "Material flow"}, {"kind": "recycle", "label": "Recycle"},
                      {"kind": "waste", "label": "Waste outlet"}]
    draw(spec, "/tmp/apparatus_demo")
    rep = verify(spec, "/tmp/apparatus_demo")
    assert rep["ok"], rep
    rec = edit_svg_text("/tmp/apparatus_demo.svg", {"text_rx": "Reactor edited"}, "/tmp/apparatus_demo_edited.svg")
    print(json.dumps({"verify": rep["ok"], "editable": rep["svg_text_is_editable"], "edits": len(rec)}))
    print("self-test OK")
