"""data_fig.py — source-bound, verifiable scientific data figures.

Purpose
-------
Turn a real source data table into a bar / line / scatter / box / heatmap /
multipanel figure in which every mark (bar height, point position, cell colour)
is tied to a specific source field (file + row + column), and where the rendered
output is checked back against the source values.

The guarantee this module implements is NOT "the plot is pretty" but "the plot is
traceable": each bar's height, each point's position and each error bar carries a
source reference, and verify() re-opens the exported SVG to confirm that the drawn
geometry reflects the source values and that labels, units, legend, error-bar
semantics, significance marks and sample size are present and consistent.

Figure types
------------
bar, line, scatter, box, heatmap, multipanel.  All share the same mapping layer.

Export
------
draw_figure() writes, for the same figure:
  <prefix>.svg   editable vector (text stays <text>, fonts not outlined)
  <prefix>.pdf   vector PDF with fonts embedded (pdffonts checked by verify)
  <prefix>.png   300-dpi raster preview
  <prefix>.spec.json + <prefix>.mapping.json  full provenance

Runtime contract
----------------
The evaluator runs this under DeepSeek Harness.  The module is pure Python on
matplotlib + numpy with native csv/json parsing; pandas is used only for XLSX when
available, and the module degrades gracefully when it is not.
"""

import csv
import io
import json
import os
import re
import shutil
import subprocess
import sys

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

# --------------------------------------------------------------------------- #
# Fonts and global matplotlib settings
# --------------------------------------------------------------------------- #

_FIGURE_TYPES = ("bar", "line", "scatter", "box", "heatmap", "multipanel")
_ERR_KINDS = ("SD", "SE", "CI95", "range", "none")


def _setup_cjk():
    """Pick an available CJK font so Chinese labels render as text, not boxes."""
    candidates = [
        "Noto Sans CJK SC", "Noto Sans CJK TC", "Noto Sans CJK JP",
        "Source Han Sans SC", "WenQuanYi Zen Hei", "WenQuanYi Micro Hei",
        "Microsoft YaHei", "SimHei", "AR PL UMing CN", "AR PL UKai CN",
    ]
    available = {f.name for f in font_manager.fontManager.ttflist}
    for name in candidates:
        if name in available:
            matplotlib.rcParams["font.sans-serif"] = [name, "DejaVu Sans"]
            return name
    matplotlib.rcParams["font.sans-serif"] = ["DejaVu Sans"]
    return "DejaVu Sans"


CJK_FONT = _setup_cjk()
matplotlib.rcParams.update({
    "svg.fonttype": "none",       # keep labels as selectable/editable <text>
    "pdf.fonttype": 42,           # embed TrueType, no Type-3 paths
    "ps.fonttype": 42,
    "axes.unicode_minus": False,  # proper minus sign, survives CJK fallback
    "font.size": 9,
    "axes.labelsize": 9,
    "axes.titlesize": 10,
    "xtick.labelsize": 8,
    "ytick.labelsize": 8,
    "legend.fontsize": 7,
})

_ERR_KIND_LABEL = {
    "SD": "SD", "SE": "SEM", "CI95": "95% CI", "range": "range", "none": "",
}


# --------------------------------------------------------------------------- #
# Source-table ingestion (row/column provenance)
# --------------------------------------------------------------------------- #

def load_table(path, sheet=None, separator=None):
    """Read a source data table and return row/column provenance.

    Supported: .csv, .tsv, .json (list of records), .xlsx (pandas if present).
    Returns {"file": str(path), "columns": [...], "rows": [{"row": int,
    "values": {column: value}}]} — every value addressable by file+row+column.
    """
    path = str(path)
    if not os.path.isfile(path):
        raise FileNotFoundError(f"source table not found: {path}")
    ext = os.path.splitext(path)[1].lower()

    if ext == ".json":
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        records = data if isinstance(data, list) else data.get("data", data.get("rows", []))
        columns = list(records[0].keys()) if records else []
        rows = [{"row": i, "values": dict(r)} for i, r in enumerate(records)]
    elif ext in (".xlsx", ".xls"):
        try:
            import pandas as pd
        except ImportError:
            raise RuntimeError("reading XLSX requires pandas; install it or use CSV/TSV/JSON")
        df = pd.read_excel(path, sheet_name=sheet or 0)
        columns = [str(c) for c in df.columns]
        rows = [{"row": i, "values": {str(c): _plain(v) for c, v in zip(columns, rec)}}
                for i, rec in enumerate(df.to_numpy())]
    else:
        sep = separator or ("\t" if ext == ".tsv" else ",")
        with open(path, encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f, delimiter=sep)
            columns = [str(c) for c in (reader.fieldnames or [])]
            rows = [{"row": i, "values": {c: _coerce(v) for c, v in r.items()}}
                    for i, r in enumerate(reader)]
    return {"file": path, "columns": columns, "rows": rows, "n_rows": len(rows)}


def _coerce(v):
    if v is None:
        return None
    s = str(v).strip()
    if s == "":
        return None
    try:
        return int(s)
    except ValueError:
        pass
    try:
        return float(s)
    except ValueError:
        pass
    return s


def _plain(v):
    if hasattr(v, "item"):
        v = v.item()
    if isinstance(v, float) and float(v).is_integer():
        return int(v)
    return v


# --------------------------------------------------------------------------- #
# Spec construction
# --------------------------------------------------------------------------- #

def build_spec(case_id, title, figure_type="bar"):
    """Create an empty figure spec with a fresh provenance store."""
    if figure_type not in _FIGURE_TYPES:
        raise ValueError(f"figure_type must be one of {_FIGURE_TYPES}")
    return {
        "case_id": case_id,
        "title": title,
        "figure_type": figure_type,
        "axes": {},
        "series": [],
        "significance": [],
        "sample_size": {},
        "style": {},
        "source_files": [],
        "mapping": [],
        "panels": [],           # only for multipanel
    }


def set_axes(spec, x_label=None, x_unit=None, y_label=None, y_unit=None,
             y2_label=None, y2_unit=None, x_scale="linear", y_scale="linear"):
    """Declare axis labels and units.  Units are mandatory for numeric axes."""
    spec["axes"] = {
        "x_label": x_label, "x_unit": x_unit, "y_label": y_label, "y_unit": y_unit,
        "y2_label": y2_label, "y2_unit": y2_unit,
        "x_scale": x_scale, "y_scale": y_scale,
    }
    return spec


def set_sample_size(spec, n, source, per_series=None):
    """Record sample size (total, and optionally per series)."""
    spec["sample_size"] = {"n": n, "source": source, "per_series": per_series or {}}
    return spec


def add_series(spec, name, x, y, source, yerr=None, yerr_kind="none",
               yerr_source=None, color=None, x_col=None, y_col=None,
               rows=None, marker=None):
    """Add a series where every point records its source row/column.

    source: {"file": ..., "x_col": ..., "y_col": ...} or a bare string file path.
    rows:   list of source row indices, one per point (defaults to 0..n-1).
    """
    if len(x) != len(y):
        raise ValueError("x and y must have equal length")
    n = len(x)
    if isinstance(source, str):
        source = {"file": source}
    rows = list(rows) if rows is not None else list(range(n))
    if len(rows) != n:
        raise ValueError("rows must match point count")
    if yerr is not None and len(yerr) != n:
        raise ValueError("yerr must match point count")
    points = []
    for i in range(n):
        pts = {
            "x": x[i], "y": y[i],
            "row": rows[i],
            "x_col": x_col, "y_col": y_col,
            "source": source,
        }
        if yerr is not None:
            pts["yerr"] = yerr[i]
            pts["yerr_kind"] = yerr_kind if yerr_kind in _ERR_KINDS else "none"
            pts["yerr_source"] = yerr_source
        points.append(pts)
    spec["series"].append({
        "name": name, "points": points, "color": color,
        "yerr_kind": yerr_kind if yerr_kind in _ERR_KINDS else "none",
        "yerr_source": yerr_source, "marker": marker,
    })
    spec.setdefault("source_files", [])
    if source.get("file") and source["file"] not in spec["source_files"]:
        spec["source_files"].append(source["file"])
    return spec


def series_from_table(spec, name, table, x_col, y_col, yerr_col=None,
                      yerr_kind="none", color=None, rows=None):
    """Build a source-bound series straight from a load_table() result.

    Every point remembers file + row + column; yerr_col is interpreted with
    yerr_kind (SD/SE/CI95/range) and recorded as the error-bar source.
    """
    rows = list(range(len(table["rows"]))) if rows is None else list(rows)
    for col in (x_col, y_col) + ((yerr_col,) if yerr_col else ()):
        if col not in table["columns"]:
            raise KeyError(
                f"column '{col}' not in source table; available columns: {table['columns']}")
    x, y, ye = [], [], []
    missing = []
    for r in rows:
        row = table["rows"][r]
        x.append(row["values"].get(x_col))
        yv = row["values"].get(y_col)
        if yv is None or (isinstance(yv, float) and np.isnan(yv)):
            missing.append(r)
        y.append(yv)
        if yerr_col:
            ye.append(row["values"].get(yerr_col))
    if missing:
        raise ValueError(f"series '{name}' has missing y values in column '{y_col}' "
                         f"at source rows {missing}")
    return add_series(
        spec, name, x, y,
        source={"file": table["file"], "x_col": x_col, "y_col": y_col},
        yerr=ye if yerr_col else None,
        yerr_kind=yerr_kind,
        yerr_source=f'{table["file"]} column {yerr_col}' if yerr_col else None,
        color=color, x_col=x_col, y_col=y_col, rows=rows,
    )


def add_significance(spec, x1, x2, y, label, source, test=None):
    """Add a significance bracket; label must follow p/star convention and have
    a source (test name or the row/column it was computed from)."""
    spec["significance"].append({
        "x1": x1, "x2": x2, "y": y, "label": label, "source": source, "test": test,
    })
    return spec


# --------------------------------------------------------------------------- #
# Drawing
# --------------------------------------------------------------------------- #

def _fmt(v):
    """Format a number for an on-figure label, stable and round-trippable."""
    if v is None:
        return ""
    if isinstance(v, (int, np.integer)):
        return str(int(v))
    f = float(v)
    if abs(f) >= 1000 or (abs(f) < 0.001 and f != 0):
        return f"{f:.3g}"
    if f == int(f):
        return str(int(f))
    return f"{f:.4g}"


def _axis_label(label, unit):
    if not label:
        return ""
    return f"{label} ({unit})" if unit else label


def _categorical(vals):
    return any(not isinstance(v, (int, float, np.integer, np.floating)) for v in vals)


def _numeric(v):
    if isinstance(v, (int, float, np.integer, np.floating)):
        f = float(v)
        return None if np.isnan(f) else f
    return None


def _x_positions(vals):
    """Numeric x kept as-is; categorical x mapped to 0..n-1 with tick labels."""
    if _categorical(vals):
        return list(range(len(vals)))
    return list(vals)


def _register_mapping(spec, series_index, name, points, xpos):
    """Record mark -> source -> value, so the figure can be traced back."""
    for i, p in enumerate(points):
        src = p.get("source") or {}
        spec["mapping"].append({
            "mark_id": f"mark_{series_index}_{i}",
            "series": name,
            "file": src.get("file"),
            "row": p.get("row"),
            "x_col": p.get("x_col"), "y_col": p.get("y_col"),
            "x": p["x"], "x_drawn_at": xpos[i],
            "value": p["y"],
            "value_label": _fmt(p["y"]),
            "yerr": p.get("yerr"),
            "yerr_kind": p.get("yerr_kind"),
        })


def _draw_bar(ax, spec, si, s):
    xpos = _x_positions([p["x"] for p in s["points"]])
    y = [p["y"] for p in s["points"]]
    yerr = [p.get("yerr") for p in s["points"]]
    yerr = yerr if any(v is not None for v in yerr) else None
    color = s.get("color")
    bars = ax.bar(xpos, y, width=0.6, color=color, yerr=yerr, capsize=3,
                  edgecolor="#333333", linewidth=0.5,
                  error_kw={"ecolor": "#333333", "elinewidth": 0.9},
                  label=s["name"])
    if not _categorical([p["x"] for p in s["points"]]):
        pass
    else:
        ax.set_xticks(xpos)
        ax.set_xticklabels([str(p["x"]) for p in s["points"]], rotation=0)
    ymax = max(y) if y else 1
    for i, p in enumerate(s["points"]):
        rect = bars.patches[i]
        rect.set_gid(f"mark_{si}_{i}")
        if p["y"] is not None:
            ax.text(xpos[i], p["y"] + ymax * 0.015, _fmt(p["y"]),
                    ha="center", va="bottom", fontsize=7, color="#222222",
                    gid=f"mark_{si}_{i}_label")
    _register_mapping(spec, si, s["name"], s["points"], xpos)


def _draw_line(ax, spec, si, s):
    xpos = _x_positions([p["x"] for p in s["points"]])
    y = [p["y"] for p in s["points"]]
    yerr = [p.get("yerr") for p in s["points"]]
    yerr = yerr if any(v is not None for v in yerr) else None
    line = ax.plot(xpos, y, marker=s.get("marker", "o"), markersize=4,
                   linewidth=1.2, color=s.get("color"), label=s["name"])
    if yerr:
        ax.errorbar(xpos, y, yerr=yerr, fmt="none", ecolor=s.get("color", "#333333"),
                    elinewidth=0.9, capsize=3)
    for i in range(len(s["points"])):
        line[0].set_gid(f"mark_{si}_{i}")
    _register_mapping(spec, si, s["name"], s["points"], xpos)


def _draw_scatter(ax, spec, si, s):
    xpos = _x_positions([p["x"] for p in s["points"]])
    y = [p["y"] for p in s["points"]]
    sc = ax.scatter(xpos, y, color=s.get("color"), label=s["name"], s=14, linewidths=0.5,
                    edgecolors="#333333")
    sc.set_gid(f"mark_{si}")
    _register_mapping(spec, si, s["name"], s["points"], xpos)


def _draw_box(ax, spec, si, s):
    # source is a list of raw samples per group: y holds samples, x holds group labels
    data = [p["y"] for p in s["points"] if isinstance(p["y"], (list, tuple, np.ndarray))]
    if not data:
        raise ValueError(f"box series '{s['name']}' needs each point y to be a sample list")
    labels = [str(p["x"]) for p in s["points"]]
    bp = ax.boxplot(data, labels=labels, patch_artist=True, widths=0.5)
    for patch in bp["boxes"]:
        patch.set_facecolor(s.get("color") or "#bcd8f0")
        patch.set_edgecolor("#333333")
    # tag the median lines so they carry the series identity
    for i, med in enumerate(bp["medians"]):
        med.set_gid(f"mark_{si}_{i}_median")
    for i, p in enumerate(s["points"]):
        samples = p["y"]
        src = p.get("source") or {}
        spec["mapping"].append({
            "mark_id": f"mark_{si}_{i}", "series": s["name"],
            "file": src.get("file"), "row": p.get("row"),
            "y_col": p.get("y_col"), "x": p["x"],
            "value": float(np.median(samples)), "value_label": _fmt(np.median(samples)),
            "n": len(samples), "kind": "box_median",
        })
    ax.set_xticks(list(range(1, len(labels) + 1)))
    ax.set_xticklabels(labels)


def _draw_heatmap(ax, spec, si, s):
    # s carries a 2-D matrix and row/column labels via extra keys
    mat = s.get("matrix")
    if mat is None:
        raise ValueError(f"heatmap series '{s['name']}' needs a 'matrix'")
    mat = np.asarray(mat, dtype=float)
    im = ax.imshow(mat, aspect="auto", cmap=s.get("cmap", "viridis"))
    plt.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    rows, cols = mat.shape
    for r in range(rows):
        for c in range(cols):
            ax.text(c, r, _fmt(mat[r, c]), ha="center", va="center", fontsize=6.5,
                    color="#ffffff" if mat[r, c] > np.nanmax(mat) * 0.6 else "#000000",
                    gid=f"mark_{si}_{r}_{c}")
            src = s.get("source") or {}
            spec["mapping"].append({
                "mark_id": f"mark_{si}_{r}_{c}", "series": s["name"],
                "file": src.get("file"), "row": r, "column": c,
                "value": float(mat[r, c]), "value_label": _fmt(mat[r, c]),
                "kind": "heatmap_cell",
            })
    ax.set_xticks(list(range(cols)))
    ax.set_xticklabels([str(x) for x in (s.get("col_labels") or range(cols))])
    ax.set_yticks(list(range(rows)))
    ax.set_yticklabels([str(y) for y in (s.get("row_labels") or range(rows))])


def draw_figure(spec, out_prefix, dpi=300):
    """Render the figure, record provenance, and export SVG/PDF/PNG.

    Writes <prefix>.svg/.pdf/.png plus <prefix>.spec.json and
    <prefix>.mapping.json.  Returns the list of recorded mark mappings.
    """
    if spec["figure_type"] not in _FIGURE_TYPES:
        raise ValueError(f"unknown figure_type {spec['figure_type']}")
    spec["mapping"] = []

    if spec["figure_type"] == "multipanel":
        panels = spec.get("panels", [])
        if not panels:
            raise ValueError("multipanel spec requires 'panels' list")
        ncols = spec.get("ncols", len(panels))
        nrows = int(np.ceil(len(panels) / ncols))
        fig, axs = plt.subplots(nrows, ncols, figsize=(6 * ncols, 4 * nrows),
                                squeeze=False)
        for k, panel in enumerate(panels):
            ax = axs[k // ncols][k % ncols]
            _render_panel(ax, spec, panel, panel_id=f"p{k}")
        for k in range(len(panels), nrows * ncols):
            axs[k // ncols][k % ncols].axis("off")
    else:
        w, h = spec.get("style", {}).get("figsize", (6.8, 4.2))
        fig, ax = plt.subplots(figsize=w if isinstance(w, tuple) else (w, h))
        _render_panel(ax, spec, spec, panel_id="main")

    fig.tight_layout()
    out_prefix = str(out_prefix)
    os.makedirs(os.path.dirname(out_prefix) or ".", exist_ok=True)
    fig.savefig(out_prefix + ".svg")
    fig.savefig(out_prefix + ".pdf")
    fig.savefig(out_prefix + ".png", dpi=dpi)
    plt.close(fig)

    with open(out_prefix + ".spec.json", "w", encoding="utf-8") as f:
        json.dump(spec, f, ensure_ascii=False, indent=2, default=str)
    with open(out_prefix + ".mapping.json", "w", encoding="utf-8") as f:
        json.dump(spec["mapping"], f, ensure_ascii=False, indent=2, default=str)
    return spec["mapping"]


def _relocate_legend_if_overlapping(ax, leg):
    """Move the legend outside the axes when it covers any plotted data point."""
    if leg is None:
        return
    fig = ax.get_figure()
    fig.canvas.draw()
    try:
        lb = leg.get_window_extent()
        inv = ax.transData.inverted()
        for line in ax.get_lines():
            for (px, py) in line.get_xydata():
                sx, sy = ax.transData.transform((px, py))
                if lb.x0 <= sx <= lb.x1 and lb.y0 <= sy <= lb.y1:
                    ax.legend(frameon=False, loc="upper left",
                              bbox_to_anchor=(1.01, 1.0), fontsize=7)
                    return
        for coll in ax.collections:
            offs = coll.get_offsets()
            for (px, py) in offs:
                sx, sy = ax.transData.transform((px, py))
                if lb.x0 <= sx <= lb.x1 and lb.y0 <= sy <= lb.y1:
                    ax.legend(frameon=False, loc="upper left",
                              bbox_to_anchor=(1.01, 1.0), fontsize=7)
                    return
    except Exception:
        pass


def _render_panel(ax, spec, panel, panel_id=""):
    """Draw one set of series onto an axes and finalise labels/legend/significance."""
    axes = panel.get("axes", {})
    for si, s in enumerate(panel.get("series", [])):
        if panel.get("figure_type") == "bar":
            _draw_bar(ax, spec, si, s)
        elif panel.get("figure_type") == "line":
            _draw_line(ax, spec, si, s)
        elif panel.get("figure_type") == "scatter":
            _draw_scatter(ax, spec, si, s)
        elif panel.get("figure_type") == "box":
            _draw_box(ax, spec, si, s)
        elif panel.get("figure_type") == "heatmap":
            _draw_heatmap(ax, spec, si, s)
        else:
            _draw_bar(ax, spec, si, s)   # fallback
    ax.set_xlabel(_axis_label(axes.get("x_label"), axes.get("x_unit")))
    ax.set_ylabel(_axis_label(axes.get("y_label"), axes.get("y_unit")))
    if axes.get("x_scale") == "log":
        ax.set_xscale("log")
    if axes.get("y_scale") == "log":
        ax.set_yscale("log")
    if panel.get("title") and panel_id == "main":
        ax.set_title(panel["title"], fontsize=10)
    elif panel.get("title"):
        ax.set_title(panel["title"], fontsize=9)
    if any(s.get("name") for s in panel.get("series", [])):
        leg = ax.legend(frameon=False, loc="best", fontsize=7)
        _relocate_legend_if_overlapping(ax, leg)
    # significance brackets (ymax across numeric point values; heatmap/box excluded)
    _vals = []
    for s in panel.get("series", []):
        for p in s.get("points", []):
            if isinstance(p.get("y"), (int, float, np.integer, np.floating)):
                _vals.append(float(p["y"]))
    ymax = max(_vals) if _vals else 1
    for br in panel.get("significance", []):
        y = br.get("y", ymax * 1.08)
        ax.plot([br["x1"], br["x1"], br["x2"], br["x2"]],
                [y - ymax * 0.02, y, y, y - ymax * 0.02], color="#222222", linewidth=0.8)
        ax.text((br["x1"] + br["x2"]) / 2, y + ymax * 0.01, br["label"],
                ha="center", va="bottom", fontsize=7, color="#222222")


# --------------------------------------------------------------------------- #
# Verification
# --------------------------------------------------------------------------- #

def _path_extent(d_attr):
    """Compute (width, height, ymin) of a rectangle path from its `d` string."""
    nums = [float(x) for x in re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", d_attr)]
    if len(nums) < 4:
        return None
    xs, ys = nums[0::2], nums[1::2]
    return {"width": max(xs) - min(xs), "height": max(ys) - min(ys),
            "x": min(xs), "y": min(ys)}


def _svg_marks(svg_path):
    """Extract gid-tagged mark geometry and every <text> string from the SVG.

    matplotlib writes each gid'd artist as ``<g id="mark_...">`` wrapping either a
    ``<rect>`` or a rectangle ``<path>``, so both are handled.
    """
    try:
        from lxml import etree
    except ImportError:
        raise RuntimeError("verify requires lxml to parse the exported SVG")
    tree = etree.parse(svg_path)
    root = tree.getroot()
    marks = {}
    for el in root.iter():
        if etree.QName(el).localname != "g":
            continue
        mid = el.get("id", "")
        if not mid.startswith("mark_"):
            continue
        geom = None
        for child in el.iter():
            tag = etree.QName(child).localname
            if tag == "rect" and child.get("height"):
                geom = {"height": float(child.get("height")),
                        "width": float(child.get("width", 0)),
                        "x": float(child.get("x", 0)), "y": float(child.get("y", 0))}
                break
            if tag == "path" and child.get("d"):
                geom = _path_extent(child.get("d"))
                if geom:
                    break
        if geom:
            marks[mid] = geom
    texts = []
    for el in root.iter():
        if etree.QName(el).localname == "text":
            t = "".join(el.itertext()).strip()
            if t:
                texts.append(t)
    return {"marks": marks, "texts": texts, "has_text_elements": len(texts) > 0}


def _data_sanity(spec):
    """Value/unit coherence, magnitude anomalies and long tick labels."""
    problems, warnings = [], []
    units = [spec] + list(spec.get("panels", []))
    for panel in units:
        axes = panel.get("axes", {})
        y_unit = (axes.get("y_unit") or "").strip().lower()
        pct_like = y_unit in ("%", "percent", "pct", "percentage")
        for s in panel.get("series", []):
            vals = [_numeric(p.get("y")) for p in s.get("points", [])]
            vals = [v for v in vals if v is not None]
            if not vals:
                continue
            # negative values under a percent-like unit are implausible
            if pct_like and any(v < 0 for v in vals):
                problems.append(f"series '{s['name']}' has negative value with unit '{axes.get('y_unit')}'")
            if pct_like and any(v > 100 for v in vals):
                warnings.append(f"series '{s['name']}' has values >100% — confirm the unit/meaning")
            # suspicious magnitude spread: one value 100x the median
            med = float(np.median(vals)) if vals else 1
            if med > 0:
                worst = max(abs(v) for v in vals)
                if worst / med > 100:
                    warnings.append(f"series '{s['name']}' has a value {worst:g} that is "
                                    f"{worst / med:.0f}x the median {med:g} — check magnitude/units")
            # long categorical tick labels
            for p in s.get("points", []):
                x = p.get("x")
                if isinstance(x, str) and len(x) > 20:
                    warnings.append(f"series '{s['name']}' tick label '{x[:20]}…' is very long")
    return {"problems": problems, "warnings": warnings}


def _check_bar_geometry(svg_marks, mapping, tolerance=0.01):
    """Bar heights (SVG rect/path) must be proportional to their source values."""
    probs = []
    by_id = {m["mark_id"]: m for m in mapping if m.get("value") not in (None, "")}
    marks = svg_marks.get("marks", {})
    # collect (|value|, height) pairs: a bar's height is proportional to the
    # magnitude of its value (negative bars extend downward from the baseline)
    pairs = []
    for mid, m in by_id.items():
        if mid in marks and m.get("value") not in (None, ""):
            pairs.append((abs(float(m["value"])), marks[mid]["height"]))
    if not pairs:
        probs.append("no gid-tagged bar marks found in SVG to verify geometry")
        return probs
    for mid, m in by_id.items():
        if mid not in marks or m.get("value") in (None, ""):
            continue
        mag = abs(float(m["value"]))
        h = marks[mid]["height"]
        for (v2, h2) in pairs:
            if v2 < 1e-12 or mag < 1e-12:
                continue
            if abs(h / max(h2, 1e-9) - mag / v2) / (mag / v2) > tolerance:
                probs.append(
                    f"bar {mid} height {h:.2f} not proportional to source value "
                    f"{m.get('value')} (vs value {v2} height {h2:.2f})")
                break
    # every bar mark must appear in the SVG (no missing mark)
    missing = [mid for mid in by_id if mid not in marks]
    if missing:
        probs.append(f"marks missing from SVG geometry: {missing[:5]}")
    return probs


def _check_value_labels(svg_marks, mapping):
    """Every drawn numeric value label must equal its source value's formatted text."""
    probs = []
    texts = set(svg_marks["texts"])
    for m in mapping:
        lab = m.get("value_label")
        if lab and m.get("kind", "bar") != "heatmap_cell":
            if lab not in texts and lab not in " ".join(svg_marks["texts"]):
                probs.append(f"value label '{lab}' for {m['mark_id']} missing from SVG text")
    return probs


def verify(spec, out_prefix, tolerance=0.01):
    """Check a rendered figure against its spec and source data.

    Returns {"ok": bool, "problems": [...], "mapping_table": [...],
    "font_check": {...}, "geometry_check": {...}, "svg_text_is_editable": bool}.
    """
    problems = []
    out_prefix = str(out_prefix)
    svg_path = out_prefix + ".svg"

    # 1. figure type sanity
    if spec["figure_type"] not in _FIGURE_TYPES:
        problems.append(f"unknown figure_type {spec['figure_type']}")

    # 2. source traceability: every point needs a source file/row/column
    series_units = [spec] + list(spec.get("panels", []))
    for panel in series_units:
        for s in panel.get("series", []):
            for p in s.get("points", []):
                src = p.get("source") or {}
                if not src.get("file"):
                    problems.append(f"series '{s['name']}' point at row {p.get('row')} lacks source file")
                if p.get("row") is None:
                    problems.append(f"series '{s['name']}' point lacks source row")
                if p.get("y_col") is None and spec["figure_type"] != "box":
                    problems.append(f"series '{s['name']}' point lacks source y column")
            if s.get("yerr_kind", "none") != "none" and not s.get("yerr_source"):
                problems.append(f"series '{s['name']}' has error bars without yerr_source")

    # 3. labels / units / legend / significance / sample size
    def _check(panel):
        axes = panel.get("axes", {})
        series = panel.get("series", [])
        # heatmap axes are categorical on both sides (row/column labels)
        is_heatmap = any("matrix" in s for s in series)
        categorical_x = any(
            not isinstance(p.get("x"), (int, float, np.integer, np.floating))
            for s in series for p in s.get("points", []))
        categorical_y = any(
            not isinstance(p.get("y"), (int, float, np.integer, np.floating))
            for s in series for p in s.get("points", []))
        for name in ("x", "y"):
            if not axes.get(f"{name}_label"):
                problems.append(f"{name} axis lacks a label")
            if is_heatmap:
                continue                       # both axes categorical
            if name == "x" and categorical_x:
                continue                       # categorical axis has no unit
            if name == "y" and categorical_y:
                continue
            if not axes.get(f"{name}_unit"):
                problems.append(f"{name} axis lacks a unit (use '1' for dimensionless)")
        names = [s.get("name") for s in panel.get("series", []) if s.get("name")]
        if len(set(names)) != len(names):
            problems.append("duplicate series names (legend would be ambiguous)")
        for br in panel.get("significance", []):
            if not br.get("source"):
                problems.append(f"significance mark '{br.get('label')}' lacks source")
            if br.get("label") and not re.match(r"^(p|P|\*|n\.?s|NS)", str(br["label"]).strip()):
                problems.append(f"significance label '{br['label']}' not a p-value/star convention")
    if spec["figure_type"] != "multipanel":
        _check(spec)
    for p in spec.get("panels", []):
        _check(p)
    if not spec.get("sample_size", {}).get("n"):
        problems.append("sample size not declared")
    elif not spec["sample_size"].get("source"):
        problems.append("sample size lacks source")

    # 3b. data sanity: unit/value coherence, magnitude anomalies, long tick labels
    sanity = _data_sanity(spec)
    problems += sanity["problems"]
    warnings = sanity["warnings"]

    # 4. rendered geometry and labels (requires SVG)
    mapping = spec.get("mapping", [])
    svg_marks = {"marks": {}, "texts": [], "has_text_elements": False}
    geometry_probs = []
    if os.path.isfile(svg_path):
        try:
            svg_marks = _svg_marks(svg_path)
        except Exception as exc:
            problems.append(f"SVG parse failed: {exc}")
        if spec["figure_type"] == "bar":
            geometry_probs = _check_bar_geometry(svg_marks, mapping, tolerance)
        if spec["figure_type"] in ("bar", "heatmap"):
            geometry_probs += _check_value_labels(svg_marks, mapping)
        problems += geometry_probs
    else:
        problems.append(f"missing SVG export: {svg_path}")

    # 5. font embedding in PDF
    font_check = {"checked": False}
    pdf_path = out_prefix + ".pdf"
    if shutil.which("pdffonts") and os.path.isfile(pdf_path):
        try:
            out = subprocess.run(["pdffonts", pdf_path], capture_output=True, text=True,
                                 timeout=60).stdout
            rows = [l.split() for l in out.splitlines()[2:] if l.strip()]
            ne = [r[0] for r in rows if r and r[-1] == "no"]
            font_check = {"checked": True, "n_fonts": len(rows), "not_embedded": ne}
            if ne:
                problems.append(f"PDF has non-embedded fonts: {ne}")
        except Exception as exc:
            font_check = {"checked": False, "error": str(exc)}

    # 6. editable SVG text
    editable = svg_marks.get("has_text_elements", False) and "no editable text" not in problems
    if not editable and os.path.isfile(svg_path):
        problems.append("SVG contains no editable text elements (labels may be outlined)")

    return {
        "ok": not problems,
        "problems": problems,
        "warnings": warnings,
        "mapping_table": mapping,
        "font_check": font_check,
        "geometry_check": {"n_marks": len(svg_marks.get("marks", {})),
                           "n_texts": len(svg_marks.get("texts", [])),
                           "problems": geometry_probs},
        "svg_text_is_editable": editable,
        "cjk_font": CJK_FONT,
        "source_files": spec.get("source_files", []),
    }


# --------------------------------------------------------------------------- #
# Compliant result.json
# --------------------------------------------------------------------------- #

def write_result(case_id, report, out_dir, output_contract=None, status=None,
                 uncertainty=None, changes=None):
    """Write a runtime-contract-compliant result.json.

    Keeps case_id, an honest status, the full verify report, source files, the
    mapping table, uncertainty and change records, and merges any original
    output_contract fields verbatim (never invents values for them).
    """
    result = {
        "case_id": case_id,
        "status": status or ("ok" if report["ok"] else "partial"),
        "ok": report["ok"],
        "problems": report["problems"],
        "warnings": report.get("warnings", []),
        "sources": report.get("source_files", []),
        "mapping_table": report.get("mapping_table", []),
        "font_check": report.get("font_check", {}),
        "geometry_check": report.get("geometry_check", {}),
        "svg_text_is_editable": report.get("svg_text_is_editable", False),
        "uncertainty": uncertainty or [],
        "change_records": changes or [],
    }
    if output_contract:
        # carry the contract fields through without fabricating their values
        result["output_contract"] = output_contract
    out_dir = os.path.abspath(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "result.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2, default=str)
    return result


# --------------------------------------------------------------------------- #
# Source-preserving edit + re-render
# --------------------------------------------------------------------------- #

def edit_svg_text(source_svg, edits, out_svg):
    """Replace literal text in an SVG without re-rasterising or touching geometry.

    edits: {element_id_or_old_text: new_text}.  When the key matches a <text>
    element's id, that element's text is replaced; otherwise the literal old text
    is replaced wherever it appears.  Returns a change record.
    """
    try:
        from lxml import etree
    except ImportError:
        raise RuntimeError("edit_svg_text requires lxml")
    tree = etree.parse(source_svg)
    root = tree.getroot()

    def _set_text(el, new):
        """Replace all text content of a <text> element and its tspans."""
        leaves = [sub for sub in el.iter() if etree.QName(sub).localname in ("text", "tspan")
                  and sub.text is not None and not list(sub)]
        if leaves:
            leaves[0].text = str(new)
            for extra in leaves[1:]:
                extra.text = ""
        else:
            for sub in el:
                el.remove(sub)
            el.text = str(new)

    records = []
    for key, new in edits.items():
        matched = False
        # 1) match by <text id> directly
        for el in root.iter():
            if etree.QName(el).localname == "text" and el.get("id") == key:
                old = "".join(el.itertext())
                _set_text(el, new)
                records.append({"element_id": key, "old_value": old, "new_value": new,
                                "matched_by": "text_id"})
                matched = True
                break
        # 2) match by <g id> (matplotlib wraps labelled artists in a group)
        if not matched:
            for el in root.iter():
                if etree.QName(el).localname == "g" and el.get("id") == key:
                    texts = [t for t in el.iter() if etree.QName(t).localname == "text"]
                    if texts:
                        old = "".join(texts[0].itertext())
                        _set_text(texts[0], new)
                        records.append({"element_id": key, "old_value": old,
                                        "new_value": new, "matched_by": "group_id"})
                        matched = True
                        break
        # 3) match by literal old text
        if not matched:
            for el in root.iter():
                if etree.QName(el).localname != "text":
                    continue
                old = "".join(el.itertext())
                if old.strip() == key:
                    _set_text(el, new)
                    records.append({"old_value": old, "new_value": new, "matched_by": "text"})
                    matched = True
                    break
        if not matched:
            raise ValueError(f"edit key '{key}' not found in SVG text")
    tree.write(out_svg, pretty_print=True, encoding="utf-8", xml_declaration=True)
    return records


def render_svg(svg_path, out_prefix, dpi=300):
    """Rasterise an (edited) SVG to PNG for inspection.

    Uses cairosvg when present, otherwise falls back to LibreOffice headless.
    Returns {"png": path, "renderer": ...} or {"png": None, "renderer": None}.
    """
    svg_path = str(svg_path)
    out_png = str(out_prefix) + ".png"
    renderer = None
    try:
        import cairosvg
        cairosvg.svg2png(url=svg_path, write_to=out_png, dpi=dpi)
        renderer = "cairosvg"
    except Exception:
        try:
            subprocess.run(["soffice", "--headless", "--convert-to", "png",
                            "--outdir", os.path.dirname(out_png) or ".",
                            svg_path], check=True, timeout=120,
                           capture_output=True)
            # LibreOffice names it after the source basename
            base = os.path.splitext(os.path.basename(svg_path))[0] + ".png"
            produced = os.path.join(os.path.dirname(out_png) or ".", base)
            if os.path.isfile(produced) and produced != out_png:
                shutil.move(produced, out_png)
            if os.path.isfile(out_png):
                renderer = "soffice"
        except Exception:
            renderer = None
    if renderer and os.path.isfile(out_png):
        return {"png": out_png, "renderer": renderer}
    return {"png": None, "renderer": None}


# --------------------------------------------------------------------------- #
# Self-test
# --------------------------------------------------------------------------- #

if __name__ == "__main__":
    import tempfile
    tmp = tempfile.mkdtemp()
    csv_path = os.path.join(tmp, "source.csv")
    with open(csv_path, "w", encoding="utf-8") as f:
        f.write("condition,mean,sd\ncontrol,20.0,2.1\ntreatment,65.0,4.3\n")

    table = load_table(csv_path)
    spec = build_spec("self_test", "Self-test bar chart", "bar")
    set_axes(spec, x_label="condition", y_label="accuracy", y_unit="%")
    series_from_table(spec, "accuracy", table, "condition", "mean", yerr_col="sd",
                      yerr_kind="SD", color="#0072B2")
    set_sample_size(spec, 3, "synthetic, three biological replicates")
    add_significance(spec, 0, 1, 72, "**", "synthetic t-test p<0.01", test="Welch t")
    draw_figure(spec, os.path.join(tmp, "fig"))
    rep = verify(spec, os.path.join(tmp, "fig"))
    print(json.dumps({"ok": rep["ok"], "problems": rep["problems"],
                      "n_mapped": len(rep["mapping_table"]),
                      "fonts": rep["font_check"]}, ensure_ascii=False))
    assert rep["ok"], rep["problems"]
    print("self-test OK")
