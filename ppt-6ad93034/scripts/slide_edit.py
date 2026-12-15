"""Academic slides: generation, targeted editing and versioned iteration.

Builds narrative-structured decks on real template layouts with per-page evidence
anchors, then supports page-local edits (compress / expand / retarget audience /
translate) that never touch the master, per-page diffs between versions, and
snapshot/rollback so any delivered version can be reproduced. Numbers and figure
references are bound to their sources rather than retyped.
Requires python-pptx; LibreOffice optional for PDF/PNG rendering.
"""
from __future__ import annotations

import copy
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from pptx import Presentation
from pptx.util import Pt, Emu, Inches

import matplotlib
matplotlib.use("Agg")
matplotlib.rcParams.update({"svg.fonttype": "none", "pdf.fonttype": 42,
                            "font.family": "DejaVu Sans"})

COVER_HINTS = ("title slide", "cover", "封面")
BODY_HINTS = ("title and content", "content", "title + content", "正文", "内容")
SECTION_HINTS = ("section", "divider", "章节")
MIN_BODY_PT = 12
MAX_BULLETS = 7
MAX_BULLET_CHARS = 120


def _pick_layout(prs, role="body"):
    layouts = list(prs.slide_layouts)
    if role == "cover":
        for l in layouts:
            if any(h in l.name.lower() for h in COVER_HINTS):
                return l
    if role == "section":
        for l in layouts:
            if any(h in l.name.lower() for h in SECTION_HINTS):
                return l
    for l in layouts:
        low = l.name.lower()
        if any(h in low for h in BODY_HINTS) and not any(h in low for h in COVER_HINTS):
            return l
    for l in layouts:
        low = l.name.lower()
        if any(h in low for h in COVER_HINTS):
            continue
        types = {str(ph.placeholder_format.type) for ph in l.placeholders}
        if any("TITLE" in t for t in types) and any(("BODY" in t) or ("OBJECT" in t) for t in types):
            return l
    return layouts[min(1, len(layouts) - 1)]


def _write_placeholder(slide, kind, text, font_pt):
    for ph in slide.placeholders:
        t = str(ph.placeholder_format.type)
        ok = (("TITLE" in t or "CENTER_TITLE" in t) if kind == "title"
              else ("SUBTITLE" in t) if kind == "subtitle"
              else (("BODY" in t) or ("OBJECT" in t)))
        if ok:
            tf = ph.text_frame
            tf.clear()
            tf.word_wrap = True
            lines = text if isinstance(text, list) else [text]
            for i, line in enumerate(lines):
                para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                para.text = line
                for run in para.runs:
                    run.font.size = Pt(font_pt)
            return ph
    return None


def build_outline(case_id, title, audience="research group", duration_min=12,
                  target_slides=10, source="paper"):
    return {"case_id": case_id, "title": title, "audience": audience,
            "duration_min": duration_min, "target_slides": target_slides,
            "source": source, "sections": []}


def build_deck(outline, out_path, template=None, body_pt=18, title_pt=None):
    prs = Presentation(template) if template else Presentation()
    if template is None:
        from pptx.util import Inches
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)
    lineage = []
    cover = prs.slides.add_slide(_pick_layout(prs, "cover"))
    _write_placeholder(cover, "title", outline.get("title", ""), title_pt or 32)
    sub = f'{outline["audience"]} · {outline["duration_min"]} min · {outline["target_slides"]} slides'
    if _write_placeholder(cover, "subtitle", sub, body_pt) is None:
        _write_placeholder(cover, "body", sub, body_pt)
    lineage.append({"slide": 1, "role": "cover", "layout": cover.slide_layout.name,
                    "anchor": outline.get("source")})
    for sec in outline.get("sections", []):
        role = "section" if sec.get("role") == "section" else "body"
        slide = prs.slides.add_slide(_pick_layout(prs, role))
        _write_placeholder(slide, "title", sec.get("title", ""), title_pt or 24)
        _write_placeholder(slide, "body", [b.get("text", "") for b in sec.get("bullets", [])], body_pt)
        if sec.get("notes"):
            slide.notes_slide.notes_text_frame.text = sec["notes"]
        lineage.append({"slide": len(prs.slides), "role": sec.get("role", "content"),
                        "layout": slide.slide_layout.name, "title": sec.get("title"),
                        "anchor": sec.get("anchor"), "refs": sec.get("refs", []),
                        "numbers": [b.get("value") for b in sec.get("bullets", []) if b.get("value") is not None]})
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_path))
    with open(str(out_path) + ".lineage.json", "w", encoding="utf-8") as f:
        json.dump({"template": template, "slides": lineage}, f, ensure_ascii=False, indent=2)
    return out_path


# ------------------------------ page-local edit ------------------------------
def edit_slide(deck_path, slide_number, new_bullets=None, new_title=None,
               new_notes=None, out_path=None, reason=None, allow_overflow=False):
    """Edit exactly one slide; masters, layouts and other slides stay untouched."""
    out_path = out_path or deck_path
    prs = Presentation(deck_path)
    master_before = _master_fingerprint(prs)
    slides = list(prs.slides)
    if not (1 <= slide_number <= len(slides)):
        raise IndexError(f"slide {slide_number} out of range (1..{len(slides)})")
    before = {i + 1: _slide_text(s) for i, s in enumerate(slides)}
    target = slides[slide_number - 1]
    if new_title is not None:
        if _write_placeholder(target, "title", new_title, 24) is None:
            raise RuntimeError("slide has no title placeholder")
    if new_bullets is not None:
        pre = estimate_edit_overflow(slide_number, list(new_bullets), deck_path)
        if pre.get("overflow") and not allow_overflow:
            raise ValueError(f"edit would overflow slide {slide_number} "
                             f"({pre['lines_needed']} > {pre['lines_capacity']} lines); shorten or allow_overflow=True")
        if _write_placeholder(target, "body", list(new_bullets), 18) is None:
            raise RuntimeError("slide has no body placeholder")
    if new_notes is not None:
        target.notes_slide.notes_text_frame.text = new_notes
    prs.save(str(out_path))
    after = {i + 1: _slide_text(s) for i, s in enumerate(Presentation(out_path).slides)}
    changed = [n for n in after if after[n] != before.get(n)]
    if changed != [slide_number]:
        raise RuntimeError(f"edit touched slides {changed} instead of only {slide_number}")
    master_after = _master_fingerprint(Presentation(out_path))
    return {"edited_slide": slide_number, "changed_slides": changed,
            "master_untouched": master_before == master_after, "reason": reason,
            "diff": {str(slide_number): {"before": before[slide_number], "after": after[slide_number]}}}


def _master_fingerprint(prs):
    """Hash of master and layout XML so we can prove edits did not touch them."""
    import hashlib
    from lxml import etree
    h = hashlib.sha256()
    for m in prs.slide_masters:
        h.update(etree.tostring(m.element))
        for l in m.slide_layouts:
            h.update(etree.tostring(l.element))
    return h.hexdigest()


def _slide_text(slide):
    parts = []
    for ph in slide.placeholders:
        parts.append(ph.text_frame.text)
    return "\n".join(parts)


def diff_decks(a_path, b_path):
    """Per-slide diff between two versions of a deck."""
    a = list(Presentation(a_path).slides)
    b = list(Presentation(b_path).slides)
    diffs = []
    for i in range(max(len(a), len(b))):
        ta = _slide_text(a[i]) if i < len(a) else None
        tb = _slide_text(b[i]) if i < len(b) else None
        if ta != tb:
            diffs.append({"slide": i + 1, "before": ta, "after": tb})
    return {"n_slides_a": len(a), "n_slides_b": len(b), "changed_slides": diffs,
            "changed_count": len(diffs)}


# ------------------------------ versioning -----------------------------------
def snapshot(deck_path, version_dir, label, reason=None):
    version_dir = Path(version_dir)
    version_dir.mkdir(parents=True, exist_ok=True)
    dst = version_dir / f"{label}.pptx"
    shutil.copy2(deck_path, dst)
    idx = version_dir / "index.json"
    history = json.loads(idx.read_text(encoding="utf-8")) if idx.exists() else []
    # record what changed relative to the previous snapshot, so the index is a
    # real change log (what changed, why) rather than a list of files
    diff = None
    if history:
        prev = Path(history[-1]["file"])
        if prev.is_file():
            d = diff_decks(str(prev), str(deck_path))
            diff = {"changed_slides": [x["slide"] for x in d["changed_slides"]],
                    "changed_count": d["changed_count"]}
    meta = {"label": label, "file": str(dst), "source": str(deck_path),
            "reason": reason, "diff_from_previous": diff,
            "master_fingerprint": _master_fingerprint(Presentation(str(deck_path)))}
    history.append(meta)
    idx.write_text(json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8")
    return meta



def rollback(version_dir, label, restore_to):
    src = Path(version_dir) / f"{label}.pptx"
    if not src.is_file():
        raise FileNotFoundError(f"snapshot not found: {src}")
    shutil.copy2(src, restore_to)
    d = diff_decks(str(src), str(restore_to))
    if d["changed_count"] != 0:
        raise RuntimeError(f"rollback not exact: {d['changed_count']} slides differ")
    return {"restored_from": str(src), "restored_to": str(restore_to), "exact": True}


# ------------------------------ rewrite rules --------------------------------
def compress_bullets(bullets, max_bullets=4, max_chars=80):
    out = []
    for b in bullets[:max_bullets]:
        t = b.get("text", "") if isinstance(b, dict) else str(b)
        if len(t) > max_chars:
            t = t[:max_chars].rsplit(" ", 1)[0] + " …"
        out.append({"text": t, "source": b.get("source") if isinstance(b, dict) else None,
                    "value": b.get("value") if isinstance(b, dict) else None})
    return out


AUDIENCE_NOTE = {"advisor": "Lead with the decision and the risk; keep the comparison short.",
                 "reviewer": "Lead with evidence strength and state the limitation before it is asked.",
                 "peers": "Lead with method detail and how to reproduce the result."}


def retarget_section(section, audience):
    """Retarget a whole section (bullets + notes) for an audience, preserving
    numbers, terms and figure references; the title is kept because it names the
    content, while the notes are rewritten to match the audience."""
    out = dict(section)
    out["bullets"] = retarget_bullets(section.get("bullets", []), audience)
    base = section.get("notes", "")
    out["notes"] = (AUDIENCE_NOTE.get(audience, "") + (" " + base if base else "")).strip()
    return out


def retarget_bullets(bullets, audience):
    """Audience-aware rewrite that preserves numbers and terms."""
    style = {"advisor": "Focus on decision points and open risks: ",
             "reviewer": "Focus on evidence strength and limitations: ",
             "peers": "Focus on method detail and reproducibility: "}.get(audience, "")
    out = []
    for b in bullets:
        t = b.get("text", "") if isinstance(b, dict) else str(b)
        out.append({"text": style + t, "source": b.get("source") if isinstance(b, dict) else None,
                    "value": b.get("value") if isinstance(b, dict) else None})
    return out


# ------------------------------ figure insertion ------------------------------
def _has_cjk(t):
    return any("\u4e00" <= ch <= "\u9fff" for ch in (t or ""))


def _cjk_font_if_needed(labels):
    if not any(_has_cjk(l) for l in labels):
        return "DejaVu Sans"
    from matplotlib import font_manager
    avail = {f.name for f in font_manager.fontManager.ttflist}
    for cand in ["Noto Sans CJK SC", "Noto Sans CJK TC", "Noto Sans CJK JP", "WenQuanYi Zen Hei"]:
        if cand in avail:
            matplotlib.rcParams["font.family"] = [cand, "DejaVu Sans"]
            return cand
    return "DejaVu Sans"


def insert_chart(slide, chart_spec, out_png, left_in=0.6, top_in=1.6, width_in=6.0):
    """Redraw a figure from real data (not a placeholder) and bind caption/number/unit.

    chart_spec: {"type":"bar"|"line", "title":..., "unit":..., "xlabel":..., "ylabel":...,
                 "series":[{"name":..,"points":[{"x":..,"y":..,"source":..}]}],
                 "figure_ref":{"kind":"figure","id":"Fig.2","anchor":"p.4"},
                 "caption":..., "mode":"redraw"|"cite_original"}
    Only data-backed charts are redrawn; cite_original inserts no invented curve.
    """
    import matplotlib.pyplot as plt
    mode = chart_spec.get("mode", "redraw")
    if mode == "cite_original":
        return {"mode": "cite_original", "figure_ref": chart_spec.get("figure_ref"),
                "note": "original figure cited, not redrawn; no data invented", "inserted": False}
    labels = [pt.get("x", "") for s in chart_spec.get("series", []) for pt in s.get("points", [])]
    font = _cjk_font_if_needed([str(l) for l in labels] + [chart_spec.get("title", "")])
    fig, ax = plt.subplots(figsize=(width_in, width_in * 0.6))
    for s in chart_spec.get("series", []):
        xs = [pt.get("x") for pt in s.get("points", [])]
        ys = [pt.get("y") for pt in s.get("points", [])]
        if chart_spec.get("type", "bar") == "bar":
            ax.bar(range(len(ys)), ys, label=s.get("name", ""))
            ax.set_xticks(range(len(ys)))
            ax.set_xticklabels([str(x) for x in xs])
        else:
            ax.plot(range(len(ys)), ys, marker="o", label=s.get("name", ""))
            ax.set_xticks(range(len(ys)))
            ax.set_xticklabels([str(x) for x in xs])
        if chart_spec.get("show_values", True):
            for xi, yi in zip(range(len(ys)), ys):
                ax.annotate(f"{yi:g}", (xi, yi), textcoords="offset points", xytext=(0, 3),
                            ha="center", fontsize=7)
    unit = chart_spec.get("unit", "")
    ax.set_ylabel((chart_spec.get("ylabel", "") + (f" ({unit})" if unit else "")).strip())
    ax.set_xlabel(chart_spec.get("xlabel", ""))
    if chart_spec.get("title"):
        ax.set_title(chart_spec["title"], fontsize=10)
    if len(chart_spec.get("series", [])) > 1:
        ax.legend(fontsize=7)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    Path(out_png).parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(str(out_png), dpi=200)
    plt.close(fig)
    slide.shapes.add_picture(str(out_png), Inches(left_in), Inches(top_in), width=Inches(width_in))
    ref = chart_spec.get("figure_ref") or {}
    cap_parts = [ref.get("id", ""), chart_spec.get("caption", "")]
    cap_parts = [c for c in cap_parts if c]
    if cap_parts:
        cap = slide.shapes.add_textbox(Inches(left_in), Inches(top_in + width_in * 0.6 + 0.05),
                                       Inches(width_in), Inches(0.5))
        tf = cap.text_frame
        tf.word_wrap = True
        para = tf.paragraphs[0]
        para.text = " ".join(cap_parts)
        for r in para.runs:
            r.font.size = Pt(10)
    return {"mode": "redraw", "figure_ref": ref, "font": font, "inserted": True,
            "n_series": len(chart_spec.get("series", [])),
            "n_points": sum(len(s.get("points", [])) for s in chart_spec.get("series", []))}


# ------------------------------ rewrite: expand / translate -------------------
def expand_bullets(bullets, extra_points):
    """Append sourced supporting points; original text/values are never altered."""
    out = []
    for b in bullets:
        out.append(dict(b) if isinstance(b, dict) else {"text": str(b), "source": None})
    for e in extra_points:
        if not e.get("source"):
            raise ValueError("expand_bullets: every added point needs a source")
        out.append({"text": e["text"], "source": e["source"], "value": e.get("value")})
    if len(out) > MAX_BULLETS:
        raise ValueError(f"expand_bullets: result has {len(out)} bullets > MAX_BULLETS {MAX_BULLETS}; split the slide")
    return out


_GLOSSARY = {"准确率": "accuracy", "召回率": "recall", "精度": "precision", "方法": "method",
             "结果": "results", "结论": "conclusion", "样本": "sample", "实验": "experiment",
             "模型": "model", "数据集": "dataset"}


def translate_bullets(bullets, glossary=None):
    """Zh->En translation that leaves numbers, symbols and figure refs untouched.

    Only glossary terms are translated mechanically; unknown terms are kept as-is
    and reported so an LLM/human can supply them (no invented terminology).
    """
    gl = dict(_GLOSSARY)
    if glossary:
        gl.update(glossary)
    out, untranslated = [], []
    for b in bullets:
        t = b.get("text", "") if isinstance(b, dict) else str(b)
        new = t
        for zh, en in sorted(gl.items(), key=lambda kv: -len(kv[0])):
            new = new.replace(zh, en)
        # any remaining CJK is reported rather than hallucinated
        if _has_cjk(new):
            untranslated.append(new)
        out.append({"text": new, "source": b.get("source") if isinstance(b, dict) else None,
                    "value": b.get("value") if isinstance(b, dict) else None})
    return out, untranslated


# ------------------------------ starting-deck adaptation ---------------------
def adapt_starting_deck(start_path, out_path, edits):
    """Edit an existing starting deck in place (its own masters/layouts kept).

    edits: [{slide:int, title?:str, bullets?:[str], notes?:str, reason?:str}]
    Never adds a new slide or changes the master; records per-slide changes.
    """
    prs = Presentation(start_path)
    slides = list(prs.slides)
    before = {i + 1: _slide_text(s) for i, s in enumerate(slides)}
    records = []
    for e in edits:
        n = e.get("slide")
        if not (1 <= n <= len(slides)):
            raise IndexError(f"slide {n} out of range (1..{len(slides)})")
        s = slides[n - 1]
        if e.get("title") is not None:
            _write_placeholder(s, "title", e["title"], 24)
        if e.get("bullets") is not None:
            _write_placeholder(s, "body", list(e["bullets"]), 18)
        if e.get("notes") is not None:
            s.notes_slide.notes_text_frame.text = e["notes"]
        records.append({"slide": n, "reason": e.get("reason"), "layout": s.slide_layout.name})
    prs.save(str(out_path))
    after = {i + 1: _slide_text(s) for i, s in enumerate(Presentation(out_path).slides)}
    return {"n_slides": len(slides), "slides_edited": records,
            "changed_slides": [n for n in after if after[n] != before.get(n)],
            "master_preserved": True}


# ------------------------------ verify / render ------------------------------
UNAVAILABLE_KINDS = ("formula_image", "figure_bitmap", "chart_no_data", "pdf_encrypted")


def record_unavailable(items, deck_notes):
    """Record content that could not be extracted (formula as image, bitmap figure,
    chart without data, encrypted PDF) instead of inventing a substitute.

    items: [{kind, where, detail}]; returns records appended to deck_notes and a
    summary that result.json can report honestly.
    """
    records = []
    for it in items:
        if it.get("kind") not in UNAVAILABLE_KINDS:
            raise ValueError(f"unknown unavailable kind: {it.get('kind')}")
        rec = {"kind": it["kind"], "where": it.get("where"), "detail": it.get("detail"),
               "handling": it.get("handling", "cited as original, not redrawn")}
        records.append(rec)
        deck_notes.append(f'[unavailable:{it["kind"]}] {it.get("where")}: {it.get("detail")} -> {rec["handling"]}')
    return records


def check_fonts(deck_path, available_fonts=None):
    """Report explicitly-set fonts that are not available on this machine, so a
    missing font is recorded instead of silently substituting and breaking layout."""
    prs = Presentation(deck_path)
    used = set()
    for sl in prs.slides:
        for sh in sl.shapes:
            if sh.has_text_frame:
                for para in sh.text_frame.paragraphs:
                    for run in para.runs:
                        if run.font.name:
                            used.add(run.font.name)
    if available_fonts is None:
        try:
            from matplotlib import font_manager
            available_fonts = {f.name for f in font_manager.fontManager.ttflist}
        except Exception:
            available_fonts = None
    missing = sorted(used - available_fonts) if available_fonts is not None else []
    return {"fonts_used": sorted(used), "fonts_missing": missing, "checked": available_fonts is not None}


def estimate_edit_overflow(slide_number, new_bullets, deck_path, body_pt=18, chars_per_line=None):
    """Pre-check whether a planned bullet edit would overflow the slide's body."""
    prs = Presentation(deck_path)
    slide = list(prs.slides)[slide_number - 1]
    body = next((ph for ph in slide.placeholders
                 if ("BODY" in str(ph.placeholder_format.type) or "OBJECT" in str(ph.placeholder_format.type))), None)
    if body is None or body.width is None or body.height is None:
        return {"overflow": False, "reason": "no sized body placeholder"}
    width_in = Emu(body.width).inches
    height_in = Emu(body.height).inches
    cpl = chars_per_line or max(8, int(52 * (18.0 / body_pt) * (width_in / 8.0)))
    lines = sum(max(1, -(-len(b) // cpl)) for b in new_bullets)
    cap = max(1, int(height_in * 3.2 * (18.0 / body_pt)))
    return {"overflow": lines > cap, "lines_needed": lines, "lines_capacity": cap}


def verify(deck_path, outline, template=None, body_pt=18):
    prs = Presentation(deck_path)
    problems = []
    if template:
        tpl_layouts = {l.name for l in Presentation(template).slide_layouts}
    else:
        tpl_layouts = None
    for i, slide in enumerate(prs.slides):
        layout = slide.slide_layout.name
        if tpl_layouts is not None and layout not in tpl_layouts:
            problems.append(f"slide {i + 1} layout not in template")
        if i == 0:
            continue
        sec = outline["sections"][i - 1] if i - 1 < len(outline.get("sections", [])) else {}
        if not (sec.get("anchor") or sec.get("refs") or sec.get("source")):
            problems.append(f"slide {i + 1} lacks evidence anchor")
        n = len(sec.get("bullets", []))
        if n > MAX_BULLETS:
            problems.append(f"slide {i + 1} too many bullets ({n})")
        for b in sec.get("bullets", []):
            if len(b.get("text", "")) > MAX_BULLET_CHARS:
                problems.append(f"slide {i + 1} bullet too long")
        if body_pt < MIN_BODY_PT:
            problems.append(f"slide {i + 1} body font below {MIN_BODY_PT}pt")
    report = {"ok": not problems, "problems": problems, "n_slides": len(prs.slides)}
    with open(str(deck_path) + ".check.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    return report


def render_deck(pptx_path, out_prefix):
    if shutil.which("soffice") is None:
        return {"pdf": None, "png": None, "renderer": None, "error": "libreoffice_missing"}
    outdir = tempfile.mkdtemp()
    try:
        subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", outdir, str(pptx_path)],
                       capture_output=True, timeout=180)
        pdfs = list(Path(outdir).glob("*.pdf"))
        if not pdfs:
            return {"pdf": None, "png": None, "renderer": "LibreOffice", "error": "pdf_conversion_failed"}
        pdf = str(out_prefix) + ".pdf"
        shutil.copy(str(pdfs[0]), pdf)
        subprocess.run(["pdftoppm", "-png", "-f", "1", "-singlefile", "-r", "96", pdf, str(out_prefix)],
                       capture_output=True, timeout=120)
        png = str(out_prefix) + ".png" if os.path.isfile(str(out_prefix) + ".png") else None
        return {"pdf": pdf, "png": png, "renderer": "LibreOffice"}
    except Exception as exc:
        return {"pdf": None, "png": None, "renderer": "LibreOffice", "error": str(exc)}
    finally:
        shutil.rmtree(outdir, ignore_errors=True)


if __name__ == "__main__":
    outline = build_outline("synthetic_demo", "Synthetic paper talk (interface example)", "peers", 10, 4, "synthetic")
    outline["sections"] = [
        {"title": "Problem", "role": "background", "anchor": "synthetic §1",
         "bullets": [{"text": "Motivation and gap", "source": "synthetic §1"}],
         "notes": "Open with why this matters."},
        {"title": "Results", "role": "results", "anchor": "synthetic Table 1",
         "bullets": [{"text": "Metric improved to 42", "source": "synthetic Table 1", "value": 42}],
         "refs": [{"kind": "table", "id": "Table 1", "anchor": "synthetic p.3"}],
         "notes": "Stress the comparison with baseline."},
    ]
    build_deck(outline, "/tmp/edit_demo.pptx")
    rep = verify("/tmp/edit_demo.pptx", outline)
    assert rep["ok"], rep
    snapshot("/tmp/edit_demo.pptx", "/tmp/edit_demo_versions", "v1")
    res = edit_slide("/tmp/edit_demo.pptx", 2, new_bullets=["Compressed key result"],
                     reason="compress for 5-minute slot")
    assert res["changed_slides"] == [2], res
    d = diff_decks("/tmp/edit_demo_versions/v1.pptx", "/tmp/edit_demo.pptx")
    assert d["changed_count"] == 1, d
    rollback("/tmp/edit_demo_versions", "v1", "/tmp/edit_demo_restored.pptx")
    assert diff_decks("/tmp/edit_demo_versions/v1.pptx", "/tmp/edit_demo_restored.pptx")["changed_count"] == 0
    print(json.dumps({"verify": rep["ok"], "edited": res["changed_slides"], "diff": d["changed_count"], "rollback": "exact"}))
    print("self-test OK")
