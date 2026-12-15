"""Source-bound, editable single-page graphical abstracts.

Compresses question -> method -> core result -> conclusion into one page with a
deterministic 2x2 reading-order panel grid. Enforces a panel/key-point mapping
(on-figure bullets vs caption-only notes), data-encoding legends with a
colour-vision-friendly palette, unit labels, font-size and overflow checks, and
layered editable SVG + PNG/PDF exports. Existing SVG editable by element ID.
Requires only matplotlib.
"""
from __future__ import annotations

import json
import math
import os
import textwrap
import xml.etree.ElementTree as ET
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
matplotlib.rcParams.update({"svg.fonttype": "none", "pdf.fonttype": 42,
                            "ps.fonttype": 42, "font.family": "DejaVu Sans"})
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle

ROLE_ORDER = ["question", "method", "result", "conclusion"]
# Okabe-Ito colour-vision-friendly palette; length also encodes value so the
# figure remains readable in greyscale.
PALETTE = ["#0072B2", "#E69F00", "#009E73", "#CC79A7",
           "#56B4E9", "#D55E00", "#F0E442", "#000000"]
NODE_STYLE = {"molecule": ("#e8f0fe", "#1f4e79"), "cell": ("#e2efda", "#375623"),
              "material": ("#fff2cc", "#7f6000"), "device": ("#dceefb", "#0b5394"),
              "sample": ("#fce4d6", "#833c00"), "default": ("#fafafa", "#444444")}
EDGE_STYLE = {"causes": ("#c62828", True, "-"), "inhibits": ("#1565c0", True, "-"),
              "binds": ("#6a1b9a", False, "-"), "flows": ("#00838f", True, "-"),
              # association is deliberately dashed + grey: it must never read as a causal arrow
              "associates": ("#757575", False, "--"),
              "correlates": ("#757575", False, "--"),
              "unknown": ("#757575", False, "-")}
MIN_FONT_PT = 7


def _luminance(hex_color):
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def check_greyscale_separation(colors, min_delta=0.18):
    """Colours that encode different categories must stay distinguishable in greyscale.
    Returns pairs whose luminance is too close (would collapse when printed grey)."""
    too_close = []
    cols = [c for c in colors if c and c.startswith("#")]
    for i in range(len(cols)):
        for j in range(i + 1, len(cols)):
            d = abs(_luminance(cols[i]) - _luminance(cols[j]))
            if d < min_delta:
                too_close.append((cols[i], cols[j], round(d, 3)))
    return {"ok": not too_close, "pairs_too_close": too_close}


def build_spec(case_id, title):
    return {"case_id": case_id, "title": title,
            "canvas": {"width_cm": 18.0, "height_cm": 12.0, "dpi": 300, "font_size": 9},
            "panels": [], "legend": [], "notes": []}


def _has_cjk(t):
    return any("一" <= ch <= "鿿" for ch in (t or ""))


def _apply_font(spec):
    texts = [spec.get("title", "")]
    for p in spec.get("panels", []):
        texts.append(p.get("title", ""))
        texts += [k.get("text", "") for k in p.get("key_points", [])]
        texts += [c.get("text", "") for c in p.get("caption_only", [])]
        texts += [n.get("label", "") for n in p.get("nodes", [])]
        texts += [d.get("label", "") for d in p.get("chart", {}).get("data", [])]
    if any(_has_cjk(t) for t in texts):
        from matplotlib import font_manager
        avail = {f.name for f in font_manager.fontManager.ttflist}
        font = next((p for p in ["Noto Sans CJK SC", "Noto Sans CJK TC", "Noto Sans CJK JP",
                                 "WenQuanYi Zen Hei", "Source Han Sans SC"] if p in avail), None)
        if font is None:
            font = next((n for n in sorted(avail) if "CJK" in n or "Hei" in n), None)
        if font:
            matplotlib.rcParams["font.family"] = [font, "DejaVu Sans"]
            spec["font_used"] = font
        else:
            spec["font_used"] = None
    else:
        matplotlib.rcParams["font.family"] = ["DejaVu Sans"]
        spec["font_used"] = "DejaVu Sans"
    return spec.get("font_used")


def _layout_panels(spec):
    """Deterministic 2x2 grid in reading order question->method->result->conclusion."""
    present = [p for p in spec.get("panels", []) if p.get("role") in ROLE_ORDER]
    present.sort(key=lambda p: ROLE_ORDER.index(p["role"]))
    m = 0.04
    cw, ch = (1 - 2 * m) / 2, (1 - 2 * m) / 2
    rects = {}
    for i, p in enumerate(present):
        r, c = divmod(i, 2)
        x = m + c * cw
        y = 1 - m - (r + 1) * ch
        rects[p["id"]] = (x + 0.008, y + 0.008, cw - 0.016, ch - 0.016)
    return rects


def _wrap(text, w_norm, width_cm, fs):
    chars = max(8, int(w_norm * width_cm / (fs * 0.021)))
    return textwrap.wrap(text, width=chars) or [""]


def _draw_panel(ax, p, rect, spec, fs, badge):
    x, y, w, h = rect
    accent = p.get("role") == "conclusion"
    ax.add_patch(Rectangle((x, y), w, h, fc="#ffffff",
                           ec="#c62828" if accent else "#90a4ae",
                           lw=1.6 if accent else 1.0, zorder=1))
    ax.text(x + 0.012, y + h - 0.012, f'{badge}. {p.get("title", p["role"])}',
            ha="left", va="top", fontsize=fs + 2,
            fontweight="bold", color="#b71c1c" if accent else "#263238", zorder=3)
    # key-point bullets (on-figure); caption_only is deliberately NOT drawn
    by = y + h - 0.075
    lines = []
    for k in p.get("key_points", []):
        lines += _wrap("• " + k.get("text", ""), w - 0.03, spec["canvas"]["width_cm"], fs)
    cap = int((h * 0.34) / (fs * 0.0035))
    for ln in lines[:cap]:
        ax.text(x + 0.015, by, ln, ha="left", va="top", fontsize=fs, color="#37474f", zorder=3)
        by -= fs * 0.0035
    # content region: chart or mini schematic
    cx, cy, cw2, ch2 = x + 0.02, y + 0.02, w - 0.04, h * 0.5
    ch = p.get("chart", {})
    if ch.get("data") or ch.get("series"):
        _mini_chart(ax, ch, (cx, cy, cw2, ch2), fs)
    elif p.get("nodes"):
        _mini_schematic(ax, p, (cx, cy, cw2, ch2), fs)


def _mini_chart(ax, chart, rect, fs):
    x, y, w, h = rect
    series = chart.get("series")
    if series:
        # grouped bars: categories on x, one bar per series, legend from series names
        cats = chart.get("categories") or [d.get("label") for d in series[0].get("points", [])]
        ncat, nser = len(cats), len(series)
        vmax = max(pt.get("value", 0) for s in series for pt in s.get("points", [])) or 1
        group_w = w / ncat
        bw = group_w / (nser + 0.6)
        HATCHES = ["", "///", "...", "xxx", "\\\\"]
        for si, s in enumerate(series):
            col = s.get("color", PALETTE[si % len(PALETTE)])
            for ci, pt in enumerate(s.get("points", [])):
                bx = x + ci * group_w + (si + 0.3) * bw
                bh = (pt.get("value", 0) / vmax) * (h * 0.72)
                bar = Rectangle((bx, y + h * 0.16), bw * 0.9, bh, fc=col, ec="#333333", lw=0.5, zorder=2)
                # greyscale fallback: texture distinguishes series when colour collapses
                if si > 0:
                    bar.set_hatch(HATCHES[si % len(HATCHES)])
                ax.add_patch(bar)
                ax.text(bx + bw * 0.45, y + h * 0.16 + bh + 0.006, f'{pt.get("value", 0):g}',
                        ha="center", va="bottom", fontsize=fs - 2, color="#222222", zorder=3)
            sw = Rectangle((x + si * 0.07, y + h * 0.98), 0.012, 0.012, fc=col, ec="#333333", lw=0.4, zorder=3)
            if si > 0:
                sw.set_hatch(HATCHES[si % len(HATCHES)])
            ax.add_patch(sw)
            ax.text(x + si * 0.07 + 0.016, y + h * 0.99, str(s.get("name", f"s{si}")), ha="left", va="top",
                    fontsize=fs - 2, color="#333333", zorder=3)
        for ci, c in enumerate(cats):
            ax.text(x + ci * group_w + group_w / 2, y + h * 0.13, str(c), ha="center", va="top",
                    fontsize=fs - 1, color="#333333", zorder=3)
        unit = chart.get("unit", "")
        if unit:
            ax.text(x, y + h * 0.9, f'({unit})', ha="left", va="top", fontsize=fs - 1, color="#555555", zorder=3)
        return
    data = chart["data"]
    vmax = max([d.get("value", 0) for d in data] + [1e-9])
    n = len(data)
    bw = w / (n * 1.6)
    for i, d in enumerate(data):
        bx = x + (i + 0.3) * (w / n)
        bh = (d.get("value", 0) / vmax) * (h * 0.72)
        col = d.get("color", PALETTE[i % len(PALETTE)])
        ax.add_patch(Rectangle((bx, y + h * 0.16), bw, bh, fc=col, ec="#333333", lw=0.6, zorder=2))
        # hatch the second series so length is not the only greyscale cue
        if d.get("hatch"):
            ax.patches[-1].set_hatch(d["hatch"])
        ax.text(bx + bw / 2, y + h * 0.16 + bh + 0.008, f'{d.get("value", 0):g}',
                ha="center", va="bottom", fontsize=fs - 1, color="#222222", zorder=3)
        ax.text(bx + bw / 2, y + h * 0.13, str(d.get("label", "")), ha="center", va="top",
                fontsize=fs - 1, color="#333333", zorder=3)
    if chart.get("scale_bar"):
        sb = chart["scale_bar"]
        sx, sy, sw = x + w * 0.62, y + h * 0.08, w * 0.25
        ax.plot([sx, sx + sw], [sy, sy], color="#222222", lw=1.6, zorder=3)
        ax.text(sx + sw / 2, sy - 0.012, str(sb), ha="center", va="top", fontsize=fs - 2, color="#222222", zorder=3)
    unit = chart.get("unit", "")
    if unit:
        ax.text(x, y + h * 0.95, f'({unit})', ha="left", va="top", fontsize=fs - 1,
                color="#555555", zorder=3)


def _rect_boundary(r, toward):
    x, y, w, h = r
    cx, cy = x + w / 2, y + h / 2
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


def _mini_schematic(ax, p, rect, fs):
    x, y, w, h = rect
    nodes = p.get("nodes", [])
    rects = {}
    for i, n in enumerate(nodes):
        if "x" in n and "y" in n:
            nx, ny = float(n["x"]), float(n["y"])
        else:
            nx = (i + 0.5) / max(1, len(nodes))
            ny = 0.5
        nw, nh = 0.24, 0.3
        rects[n["id"]] = (x + nx * w - nw * w / 2, y + ny * h - nh * h / 2, nw * w, nh * h)
    for e in p.get("edges", []):
        a, b = e.get("from"), e.get("to")
        if a not in rects or b not in rects:
            continue
        kind = e.get("kind", "causes")
        col, directed, ls = EDGE_STYLE.get(kind, EDGE_STYLE["unknown"])
        ra, rb = rects[a], rects[b]
        ca = (ra[0] + ra[2] / 2, ra[1] + ra[3] / 2)
        cb = (rb[0] + rb[2] / 2, rb[1] + rb[3] / 2)
        start = _rect_boundary(ra, cb)
        end = _rect_boundary(rb, ca)
        ax.add_patch(FancyArrowPatch(start, end, arrowstyle="-|>" if directed else "-",
                                     mutation_scale=9, color=col, lw=1.1, linestyle=ls, zorder=2))
    for n in nodes:
        r = rects[n["id"]]
        fc, ec = NODE_STYLE.get(n.get("type", "default"), NODE_STYLE["default"])
        box = FancyBboxPatch((r[0], r[1]), r[2], r[3], boxstyle="round,pad=0.004,rounding_size=0.01",
                             fc=fc, ec=ec, lw=0.9, zorder=3)
        box.set_gid(f'node_{n["id"]}')
        ax.add_patch(box)
        t = ax.text(r[0] + r[2] / 2, r[1] + r[3] / 2, n.get("label", n["id"]),
                    ha="center", va="center", fontsize=fs - 1, color="#111111", zorder=4)
        t.set_gid(f'text_{n["id"]}')


def _legend(ax, spec):
    handles = []
    for item in spec.get("legend", []):
        kind = item.get("kind", "default")
        label = item.get("label", kind)
        if kind in NODE_STYLE:
            fc, ec = NODE_STYLE[kind]
            handles.append(plt.Line2D([], [], marker="s", linestyle="None",
                                      markerfacecolor=item.get("color", fc),
                                      markeredgecolor=ec, markersize=6, label=label))
        elif kind in EDGE_STYLE:
            col, directed, ls = EDGE_STYLE[kind]
            handles.append(plt.Line2D([], [], color=item.get("color", col), lw=1.3,
                                      linestyle=ls, marker=">" if directed else None,
                                      markersize=4, label=label))
        else:
            handles.append(plt.Line2D([], [], color=item.get("color", "#616161"), lw=1.3, label=label))
    if handles:
        ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, 0.012),
                  ncol=min(5, len(handles)), fontsize=6.5, frameon=False)


def _save(fig, spec, out):
    p = Path(out); p.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(str(p) + ".svg", format="svg")
    fig.savefig(str(p) + ".png", dpi=spec["canvas"].get("dpi", 300))
    fig.savefig(str(p) + ".pdf", format="pdf")
    with open(str(p) + ".spec.json", "w", encoding="utf-8") as f:
        json.dump(spec, f, ensure_ascii=False, indent=2)
    # caption-only notes go to a caption file, never onto the figure
    cap_lines = [f'# Caption notes for {spec.get("case_id", "")}', ""]
    for panel in spec.get("panels", []):
        for c in panel.get("caption_only", []):
            cap_lines.append(f'- [{panel.get("role")}] {c.get("text", "")} (source: {c.get("source", "unspecified")})')
    with open(str(p) + ".caption.md", "w", encoding="utf-8") as f:
        f.write("\n".join(cap_lines) + "\n")
    plt.close(fig)
    return out


def draw(spec, out_prefix):
    _apply_font(spec)
    c = spec.get("canvas", {})
    fig, ax = plt.subplots(figsize=(c.get("width_cm", 18.0) / 2.54,
                                    c.get("height_cm", 12.0) / 2.54))
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
    if spec.get("title"):
        ax.set_title(spec["title"], fontsize=12, pad=6)
    rects = _layout_panels(spec)
    fs = c.get("font_size", 9)
    present = [p for p in spec.get("panels", []) if p.get("role") in ROLE_ORDER]
    present.sort(key=lambda p: ROLE_ORDER.index(p["role"]))
    for i, p in enumerate(present):
        if p["id"] in rects:
            _draw_panel(ax, p, rects[p["id"]], spec, fs, i + 1)
    _legend(ax, spec)
    fig.tight_layout()
    return _save(fig, spec, out_prefix)


def verify(spec, out_prefix):
    problems = []
    panels = spec.get("panels", [])
    roles = [p.get("role") for p in panels]
    for r in ROLE_ORDER:
        if r not in roles:
            problems.append(f'missing reading-order panel: {r}')
    fs = spec.get("canvas", {}).get("font_size", 9)
    if fs < MIN_FONT_PT:
        problems.append(f'font_size {fs} below minimum {MIN_FONT_PT}')
    all_ids = set()
    for p in panels:
        if not p.get("source") and not p.get("key_points"):
            problems.append(f'panel {p.get("id")} lacks source/key_points')
        for k in p.get("key_points", []):
            if not k.get("source"):
                problems.append(f'key_point lacks source in {p.get("id")}')
        for c in p.get("caption_only", []):
            if not c.get("source"):
                problems.append(f'caption_only lacks source in {p.get("id")}')
        ids = [n.get("id") for n in p.get("nodes", [])]
        all_ids.update(ids)
        for n in p.get("nodes", []):
            if not n.get("source"):
                problems.append(f'node {n.get("id")} lacks source')
        for e in p.get("edges", []):
            if e.get("from") not in ids or e.get("to") not in ids:
                problems.append(f'edge unknown node in {p.get("id")}')
            if not e.get("source"):
                problems.append(f'edge lacks source in {p.get("id")}')
        chart = p.get("chart", {})
        if chart.get("data"):
            if not chart.get("unit"):
                problems.append(f'chart in {p.get("id")} lacks unit')
            for d in chart["data"]:
                if not d.get("source"):
                    problems.append(f'chart datum {d.get("label")} lacks source')
        # bullet overflow estimate
        rect = _layout_panels(spec).get(p["id"])
        if rect:
            lines = []
            for k in p.get("key_points", []):
                lines += _wrap("• " + k.get("text", ""), rect[2] - 0.03,
                               spec["canvas"]["width_cm"], fs)
            cap = int((rect[3] * 0.34) / (fs * 0.0035))
            if len(lines) > cap:
                problems.append(f'bullet overflow in {p.get("id")}: {len(lines)} lines > {cap}')
    used = set()
    for p in panels:
        used |= {n.get("type", "default") for n in p.get("nodes", [])}
        used |= {e.get("kind", "causes") for e in p.get("edges", [])}
    for item in spec.get("legend", []):
        if item.get("kind") not in used and item.get("kind") not in NODE_STYLE and item.get("kind") not in EDGE_STYLE:
            problems.append(f'legend kind not used: {item.get("kind")}')
    # causal discipline: association/correlation edges are undirected by definition;
    # a conclusion worded as causation needs a causal edge somewhere in the figure.
    for p in panels:
        for e in p.get("edges", []):
            if e.get("kind") in ("associates", "correlates") and e.get("directed"):
                problems.append(f'edge {e.get("from")}->{e.get("to")} is correlational but marked directed')
    concl = next((p for p in panels if p.get("role") == "conclusion"), None)
    if concl:
        text = " ".join(k.get("text", "") for k in concl.get("key_points", [])).lower()
        causal_words = ("causes", "leads to", "drives", "because", "导致", "引起", "驱动")
        has_causal_edge = any(e.get("kind") in ("causes", "inhibits", "flows")
                              for p in panels for e in p.get("edges", []))
        if any(w in text for w in causal_words) and not has_causal_edge:
            problems.append('conclusion claims causation but no causal edge is drawn (only association?)')
    for p in panels:
        ch = p.get("chart", {})
        if ch and not ch.get("data") and not ch.get("series"):
            problems.append(f'chart in {p.get("id")} has neither data nor series (renders empty)')
    # greyscale readability of the colours actually used in charts
    used_colors = []
    for p in panels:
        ch = p.get("chart", {})
        for s in ch.get("series", []):
            if s.get("color"):
                used_colors.append(s["color"])
        for d in ch.get("data", []):
            if d.get("color"):
                used_colors.append(d["color"])
    grey = check_greyscale_separation(used_colors) if len(used_colors) >= 2 else {"ok": True, "pairs_too_close": []}
    if not grey["ok"]:
        problems.append(f'chart colours collapse in greyscale: {grey["pairs_too_close"]}')
    for p in panels:
        for s in p.get("chart", {}).get("series", []):
            for pt in s.get("points", []):
                if not pt.get("source"):
                    problems.append(f'series point lacks source in {p.get("id")}')
    files = [out_prefix + x for x in (".svg", ".png", ".pdf", ".spec.json", ".caption.md")]
    for f in files:
        if not os.path.isfile(f) or os.path.getsize(f) == 0:
            problems.append(f'missing/empty export {os.path.basename(f)}')
    svg = out_prefix + ".svg"
    editable = False
    if os.path.isfile(svg):
        try:
            root = ET.parse(svg).getroot()
            texts = [e for e in root.iter() if e.tag.rsplit("}", 1)[-1] == "text"]
            editable = bool(texts)
            if not texts:
                problems.append("SVG has no editable text")
        except ET.ParseError as exc:
            problems.append(f'invalid SVG: {exc}')
    import hashlib
    spec_hash = hashlib.sha256(json.dumps(spec, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]
    report = {"ok": not problems, "problems": problems, "n_panels": len(panels),
              "spec_hash": spec_hash, "deterministic_layout": _layout_panels(spec) == _layout_panels(spec),
              "roles": roles, "font_used": spec.get("font_used"),
              "greyscale_check": grey,
              "svg_text_is_editable": editable, "files": files}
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
    spec = build_spec("synthetic_demo", "Synthetic graphical abstract (interface example)")
    spec["panels"] = [
        {"id": "q", "role": "question", "title": "Question",
         "key_points": [{"text": "Does X improve Y?", "source": "synthetic"}],
         "caption_only": [{"text": "Background detail not on figure", "source": "synthetic"}]},
        {"id": "m", "role": "method", "title": "Method",
         "key_points": [{"text": "Approach A then B", "source": "synthetic"}],
         "nodes": [{"id": "a", "label": "A", "type": "sample", "source": "synthetic"},
                   {"id": "b", "label": "B", "type": "device", "source": "synthetic"}],
         "edges": [{"from": "a", "to": "b", "kind": "flows", "source": "synthetic"}]},
        {"id": "r", "role": "result", "title": "Result",
         "key_points": [{"text": "Y increased", "source": "synthetic"}],
         "chart": {"unit": "%", "data": [{"label": "ctrl", "value": 20, "source": "synthetic"},
                                        {"label": "treat", "value": 65, "source": "synthetic"}]}},
        {"id": "c", "role": "conclusion", "title": "Conclusion",
         "key_points": [{"text": "X improves Y", "source": "synthetic"}]},
    ]
    spec["legend"] = [{"kind": "sample", "label": "Sample"}, {"kind": "device", "label": "Device"},
                      {"kind": "flows", "label": "Flow"}]
    draw(spec, "/tmp/ga_demo")
    rep = verify(spec, "/tmp/ga_demo")
    assert rep["ok"], rep
    rec = edit_svg_text("/tmp/ga_demo.svg", {"text_a": "A edited"}, "/tmp/ga_demo_edited.svg")
    print(json.dumps({"verify": rep["ok"], "roles": rep["roles"],
                      "editable": rep["svg_text_is_editable"], "edits": len(rec)}))
    print("self-test OK")
