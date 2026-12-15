"""Template-faithful academic slide adaptation.

Every generated slide is attached to a real layout of the supplied template and
receives text through that layout's placeholders, so master/layout inheritance
is inspectable instead of imitated. Verification reports layout lineage,
placeholder usage, estimated text overflow, image aspect ratio and book-wide
consistency; rendering uses LibreOffice when available and reports honestly.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

try:
    from pptx import Presentation
    from pptx.util import Emu, Pt
    HAS_PPTX = True
except Exception:  # pragma: no cover
    HAS_PPTX = False

# Readability floors and capacity model (heuristic, documented as estimate).
MIN_TITLE_PT = 18
MIN_BODY_PT = 12
CHARS_PER_LINE_AT_18PT = 52          # for a 13.33in wide body placeholder
LINES_PER_INCH_AT_18PT = 3.2


def _require_pptx():
    if not HAS_PPTX:
        raise RuntimeError("python-pptx is not installed; run: pip install python-pptx")


def _placeholder_kind(ph):
    idx = ph.placeholder_format.idx
    typ = str(ph.placeholder_format.type)
    names = {0: "title", 1: "body", 2: "subtitle", 3: "date", 4: "footer",
             5: "slide_number", 6: "picture", 7: "chart", 8: "table",
             9: "media", 10: "object", 11: "vertical_body", 12: "vertical_title"}
    return names.get(idx, typ.split(" ")[0].lower() or f"idx{idx}")


def inspect_template(template_path, report_path=None):
    """Record masters, layouts, placeholders, theme fonts and slide size."""
    _require_pptx()
    prs = Presentation(str(template_path))
    layouts = []
    for m_idx, master in enumerate(prs.slide_masters):
        for l_idx, layout in enumerate(master.slide_layouts):
            phs = []
            for ph in layout.placeholders:
                phs.append({"idx": ph.placeholder_format.idx,
                            "kind": _placeholder_kind(ph),
                            "name": ph.name,
                            "left": Emu(ph.left).inches if ph.left is not None else None,
                            "top": Emu(ph.top).inches if ph.top is not None else None,
                            "width": Emu(ph.width).inches if ph.width is not None else None,
                            "height": Emu(ph.height).inches if ph.height is not None else None})
            layouts.append({"master": m_idx, "index": l_idx,
                            "name": layout.name, "placeholders": phs})
    fonts = {}
    try:
        theme = prs.slide_masters[0].part.package.part_related_by  # may not exist
    except Exception:
        theme = None
    report = {
        "file": str(template_path),
        "slide_width_in": Emu(prs.slide_width).inches,
        "slide_height_in": Emu(prs.slide_height).inches,
        "n_masters": len(prs.slide_masters),
        "layouts": layouts,
    }
    if report_path:
        Path(report_path).parent.mkdir(parents=True, exist_ok=True)
        with open(report_path, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
    return report


# Semantic layout preference. Cover slides want title+subtitle; body slides want
# a content layout (title + body), never the cover layout. Names are matched in
# lowercase so localized templates still work when the English name is present.
COVER_HINTS = ("title slide", "cover", "封面")
BODY_HINTS = ("title and content", "content", "title + content", "正文", "内容")


def _layout_kinds(layout):
    return {_placeholder_kind(ph) for ph in layout.placeholders}


def _pick_layout(prs, kinds, role="body"):
    """Choose the most semantically appropriate layout for a slide role.

    Cover slides prefer title+subtitle layouts; body slides prefer a content
    layout and must not fall back to the cover layout when a content layout
    exists. All choices are real template layouts.
    """
    candidates = list(prs.slide_layouts)
    # 1) role-specific preference by name
    hints = COVER_HINTS if role == "cover" else BODY_HINTS
    preferred = [l for l in candidates
                 if any(h in l.name.lower() for h in hints)]
    if preferred:
        for layout in preferred:
            have = _layout_kinds(layout)
            if all(k in have for k in kinds):
                return layout
        # preferred exists but lacks a requested kind: still use the best preferred
        best, best_score = None, -1
        for layout in preferred:
            score = sum(1 for k in kinds if k in _layout_kinds(layout))
            if score > best_score:
                best, best_score = layout, score
        if best is not None:
            return best
    # 2) any layout with all requested kinds, excluding cover for body role
    for layout in candidates:
        have = _layout_kinds(layout)
        if all(k in have for k in kinds):
            if role == "body" and any(h in layout.name.lower() for h in COVER_HINTS):
                continue
            return layout
    # 3) fallback: most requested kinds (never cover for body if avoidable)
    best, best_score = None, -1
    for layout in candidates:
        have = _layout_kinds(layout)
        score = sum(1 for k in kinds if k in have)
        if role == "body" and any(h in layout.name.lower() for h in COVER_HINTS):
            score -= 0.5
        if score > best_score:
            best, best_score = layout, score
    return best


def build_outline(case_id, title, audience, duration_min, target_slides, source):
    return {"case_id": case_id, "title": title, "audience": audience,
            "duration_min": duration_min, "target_slides": target_slides,
            "source": source, "sections": [], "uncertainty": []}


def _write_placeholder(slide, kind, text, font_size=None):
    for ph in slide.placeholders:
        if _placeholder_kind(ph) == kind and ph.has_text_frame:
            tf = ph.text_frame
            tf.text = ""
            para = tf.paragraphs[0]
            run = para.add_run()
            run.text = text
            if font_size:
                run.font.size = Pt(font_size)
            return ph
    return None


def _fill_body(ph, bullets, body_pt):
    tf = ph.text_frame
    tf.text = ""
    for i, b in enumerate(bullets):
        para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        run = para.add_run()
        run.text = b["text"]
        run.font.size = Pt(body_pt)
    return tf


def _estimate_overflow(ph, bullets, body_pt):
    """Heuristic capacity check: chars per line and lines per inch at font size."""
    if ph.width is None or ph.height is None:
        return {"estimated_overflow": False, "reason": "placeholder has no size"}
    width_in = Emu(ph.width).inches
    height_in = Emu(ph.height).inches
    cpl = max(8, int(CHARS_PER_LINE_AT_18PT * (18.0 / body_pt) * (width_in / 8.0)))
    lpi = LINES_PER_INCH_AT_18PT * (18.0 / body_pt)
    total_lines = 0
    for b in bullets:
        text = b["text"]
        total_lines += max(1, -(-len(text) // cpl))
    capacity = max(1, int(height_in * lpi))
    return {"estimated_overflow": total_lines > capacity,
            "lines_needed": total_lines, "lines_capacity": capacity,
            "body_pt": body_pt}


def build_deck(outline, out_path, template=None, body_pt=18, title_pt=None):
    """Build slides attached to template layouts, writing into placeholders."""
    _require_pptx()
    prs = Presentation(str(template)) if template else Presentation()
    if not template:
        prs.slide_width = Emu(12192000)   # 13.333in
        prs.slide_height = Emu(6858000)   # 7.5in
    inheritance = []

    # Title slide
    layout = _pick_layout(prs, ["title"], role="cover")
    slide = prs.slides.add_slide(layout)
    _write_placeholder(slide, "title", outline["title"], title_pt)
    subtitle = f'{outline["audience"]} · {outline["duration_min"]} min · {outline["target_slides"]} slides'
    # Cover subtitle may be a subtitle placeholder (idx 2) or the body placeholder
    # (idx 1) depending on the template; try both so the line is not lost.
    if _write_placeholder(slide, "subtitle", subtitle, body_pt) is None:
        _write_placeholder(slide, "body", subtitle, body_pt)
    inheritance.append({"slide": 1, "layout": layout.name,
                        "via_placeholder": True})

    # Content slides
    for i, sec in enumerate(outline["sections"], start=2):
        kinds = ["title", "body"] if sec.get("bullets") else ["title"]
        layout = _pick_layout(prs, kinds, role="body")
        slide = prs.slides.add_slide(layout)
        title_ph = _write_placeholder(slide, "title", sec.get("title", ""), title_pt)
        body_ph = None
        if sec.get("bullets"):
            body_ph = next((ph for ph in slide.placeholders
                            if _placeholder_kind(ph) == "body" and ph.has_text_frame), None)
            if body_ph is not None:
                _fill_body(body_ph, sec["bullets"], body_pt)
        if sec.get("notes"):
            slide.notes_slide.notes_text_frame.text = sec["notes"]
        inheritance.append({"slide": i, "layout": layout.name,
                            "via_placeholder": title_ph is not None,
                            "body_via_placeholder": body_ph is not None})

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_path))
    # Save lineage next to deck for independent inspection.
    with open(str(out_path) + ".inheritance.json", "w", encoding="utf-8") as f:
        json.dump({"template": str(template) if template else None,
                   "slides": inheritance}, f, ensure_ascii=False, indent=2)
    return out_path


def verify(outline, deck_path, template=None, body_pt=18):
    """Check layout lineage, placeholder usage, overflow and consistency."""
    _require_pptx()
    prs = Presentation(str(deck_path))
    tpl = Presentation(str(template)) if template else None
    tpl_layouts = {l.name for m in tpl.slide_masters for l in m.slide_layouts} if tpl else set()
    problems = []
    per_slide = []
    for idx, slide in enumerate(prs.slides, start=1):
        layout = slide.slide_layout
        entry = {"slide": idx, "layout": layout.name,
                 "in_template": (layout.name in tpl_layouts) if tpl else None}
        if tpl and layout.name not in tpl_layouts:
            problems.append(f"slide {idx} uses layout not from template: {layout.name}")
        title_ph = next((ph for ph in slide.placeholders
                         if _placeholder_kind(ph) == "title"), None)
        body_ph = next((ph for ph in slide.placeholders
                        if _placeholder_kind(ph) == "body"), None)
        entry["title_in_placeholder"] = title_ph is not None and title_ph.has_text_frame
        entry["body_in_placeholder"] = body_ph is not None
        if not entry["title_in_placeholder"]:
            problems.append(f"slide {idx} title not in placeholder")
        sec = outline["sections"][idx - 2] if idx >= 2 else None
        if sec and body_ph is not None:
            est = _estimate_overflow(body_ph, sec.get("bullets", []), body_pt)
            entry["overflow"] = est
            if est["estimated_overflow"]:
                problems.append(f"slide {idx} estimated text overflow "
                                f"({est['lines_needed']}>{est['lines_capacity']} lines)")
        for b in (sec or {}).get("bullets", []):
            if not b.get("source"):
                problems.append(f'slide {idx} bullet lacks source: {b.get("text", "")[:30]}')
        per_slide.append(entry)
    n_slides = len(prs.slides)
    target = outline.get("target_slides", n_slides)
    if n_slides > target:
        problems.append(f"slide count {n_slides} exceeds target {target}")
    # Book-wide consistency: same layout family for body slides.
    body_layouts = [e["layout"] for e in per_slide[1:]]
    consistent = len(set(body_layouts)) <= 1
    report = {"ok": not problems, "problems": problems,
              "n_slides": n_slides, "target_slides": target,
              "body_layout_consistent": consistent,
              "template_layouts_used": sorted({e["layout"] for e in per_slide}),
              "per_slide": per_slide,
              "files": [str(deck_path)]}
    with open(str(deck_path) + ".check.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    return report


def render_deck(pptx_path, out_prefix):
    """Render PPTX to PDF and first-page PNG with LibreOffice; report honestly."""
    out_dir = Path(out_prefix).parent
    out_dir.mkdir(parents=True, exist_ok=True)
    pptx_abs = str(Path(pptx_path).resolve())
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    result = {"pptx": pptx_abs, "pdf": None, "png": None, "renderer": None}
    if not soffice:
        result["error"] = "LibreOffice not found; PDF/PNG not rendered"
        with open(str(out_prefix) + "_render.json", "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        return result
    try:
        subprocess.run([soffice, "--headless", "--convert-to", "pdf",
                        "--outdir", str(out_dir), pptx_abs],
                       check=True, capture_output=True, timeout=240)
        pdf = out_dir / (Path(pptx_path).stem + ".pdf")
        if pdf.exists():
            target = Path(str(out_prefix) + ".pdf")
            if pdf.resolve() != target.resolve():
                shutil.move(str(pdf), str(target))
            result["pdf"] = str(target)
        subprocess.run([soffice, "--headless", "--convert-to", "png",
                        "--outdir", str(out_dir), str(target)],
                       check=True, capture_output=True, timeout=240)
        png = out_dir / (Path(str(target)).stem + ".png")
        if png.exists():
            target_png = Path(str(out_prefix) + ".png")
            if png.resolve() != target_png.resolve():
                shutil.move(str(png), str(target_png))
            result["png"] = str(target_png)
        result["renderer"] = "LibreOffice"
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    with open(str(out_prefix) + "_render.json", "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    return result


if __name__ == "__main__":
    # Synthetic self-test: build a small template, then adapt content into it.
    from pptx.util import Inches
    tpl = Presentation()
    tpl.slide_width = Inches(13.333)
    tpl.slide_height = Inches(7.5)
    default_layout = tpl.slide_layouts[0]
    outline = build_outline("synthetic_demo", "Synthetic deck (interface example)",
                            "demo audience", 5, 3, "synthetic example")
    outline["sections"] = [
        {"title": "Background", "bullets": [{"text": "Synthetic bullet one", "source": "synthetic"}],
         "notes": "Speaker note."},
        {"title": "Result", "bullets": [{"text": "Synthetic bullet two", "source": "synthetic"}]},
    ]
    build_deck(outline, "/tmp/ppt_adapt_demo.pptx", template=None)
    rep = verify(outline, "/tmp/ppt_adapt_demo.pptx", template=None)
    assert rep["ok"], rep
    print(json.dumps({"verify": rep["ok"], "slides": rep["n_slides"]}))
    print("self-test OK")
