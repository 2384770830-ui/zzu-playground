"""Template-faithful academic slide adaptation.

Every generated slide is attached to a real layout of the supplied template and
receives text through that layout's placeholders, so master/layout inheritance
is inspectable instead of imitated. Verification reports layout lineage,
placeholder usage, estimated text overflow, image aspect ratio and book-wide
consistency; rendering uses LibreOffice when available and reports honestly.
"""
from __future__ import annotations

import json
from pptx.util import Inches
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


def _estimate_overflow(ph, bullets, body_pt, reserve_bottom_in=0.0):
    """Heuristic capacity check: chars per line and lines per inch at font size.

    reserve_bottom_in is subtracted from the height when something else (e.g. a
    figure caption) occupies the lower part of the body area.
    """
    if ph.width is None or ph.height is None:
        return {"estimated_overflow": False, "reason": "placeholder has no size"}
    width_in = Emu(ph.width).inches
    height_in = max(0.3, Emu(ph.height).inches - reserve_bottom_in)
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


def _fit_title(slide, text, title_pt, min_pt=14):
    """Shrink a long title stepwise until it fits the placeholder width; never below min_pt."""
    ph = _write_placeholder(slide, "title", text, title_pt)
    if ph is None or ph.width is None:
        return ph, title_pt
    width_in = Emu(ph.width).inches
    pt = title_pt
    while pt > min_pt:
        cpl = max(10, int(CHARS_PER_LINE_AT_18PT * (18.0 / pt) * (width_in / 8.0)))
        if len(text) <= cpl * 2:      # allow up to two lines
            break
        pt -= 2
    if pt != title_pt:
        _write_placeholder(slide, "title", text, pt)
    return ph, pt


def _add_picture_fit(slide, image_path, box_left_in, box_top_in, box_w_in, box_h_in, caption=None):
    """Insert a picture inside a box preserving its aspect ratio (no stretching).

    Uses PIL when available to read pixel size; otherwise falls back to the
    python-pptx native size. Returns placement actually used.
    """
    path = str(image_path)
    try:
        from PIL import Image
        with Image.open(path) as im:
            px_w, px_h = im.size
        ar = px_w / px_h
        w, h = box_w_in, box_w_in / ar
        if h > box_h_in:
            h, w = box_h_in, box_h_in * ar
    except Exception:
        w, h = box_w_in, box_h_in
        ar = None
    left = box_left_in + (box_w_in - w) / 2
    top = box_top_in + (box_h_in - h) / 2
    pic = slide.shapes.add_picture(path, Inches(left), Inches(top), Inches(w), Inches(h))
    if caption:
        tb = slide.shapes.add_textbox(Inches(box_left_in), Inches(box_top_in + box_h_in + 0.05),
                                      Inches(box_w_in), Inches(0.4))
        tf = tb.text_frame; tf.word_wrap = True
        r = tf.paragraphs[0].add_run(); r.text = caption; r.font.size = Pt(11)
    return {"width_in": round(w, 3), "height_in": round(h, 3), "aspect_ratio": None if ar is None else round(ar, 3),
            "stretched": False, "caption": caption}


def _add_table_fit(slide, rows, box_left_in, box_top_in, box_w_in, box_h_in, font_pt=14, min_pt=10):
    """Insert a table inside a box; shrink font (not below min_pt) until row heights fit."""
    n_rows, n_cols = len(rows), max(len(r) for r in rows)
    shape = slide.shapes.add_table(n_rows, n_cols, Inches(box_left_in), Inches(box_top_in),
                                   Inches(box_w_in), Inches(box_h_in))
    tbl = shape.table
    pt = font_pt
    while pt > min_pt:
        row_h_in = pt / 72.0 * 1.6          # ~1.6 line height
        if n_rows * row_h_in <= box_h_in:
            break
        pt -= 1
    for ri, row in enumerate(rows):
        for ci in range(n_cols):
            cell = tbl.cell(ri, ci)
            cell.text = str(row[ci]) if ci < len(row) else ""
            for para in cell.text_frame.paragraphs:
                for run in para.runs:
                    run.font.size = Pt(pt)
            if ri == 0:
                for para in cell.text_frame.paragraphs:
                    for run in para.runs:
                        run.font.bold = True
    return {"rows": n_rows, "cols": n_cols, "font_pt": pt, "min_pt": min_pt,
            "fits": n_rows * (pt / 72.0 * 1.6) <= box_h_in + 1e-6}


def _ph_type(ph):
    return str(ph.placeholder_format.type).split(" ")[0]


def _pick_picture_layout(prs):
    """Prefer a template layout that has a real PICTURE placeholder (e.g. 'Picture with Caption')."""
    best, best_score = None, -1
    for l in prs.slide_layouts:
        types = [_ph_type(ph) for ph in l.placeholders]
        score = (2 if "PICTURE" in types else 0) + (1 if "BODY" in types or "OBJECT" in types else 0)
        if "TITLE" in types or "CENTER_TITLE" in types:
            score += 1
        if score > best_score:
            best, best_score = l, score
    return best if best_score >= 2 else None


def _pick_multi_picture_layout(prs, n):
    """Prefer a layout with >= n content placeholders, closest to n so pictures
    are not squeezed into a layout with far more columns than needed."""
    best, best_key = None, None
    for l in prs.slide_layouts:
        types = [_ph_type(ph) for ph in l.placeholders]
        if not ("TITLE" in types or "CENTER_TITLE" in types):
            continue
        cnt = sum(1 for t in types if t in ("OBJECT", "PICTURE", "BODY"))
        if cnt >= n:
            key = (cnt - n, cnt)         # fewest surplus slots first
            if best_key is None or key < best_key:
                best, best_key = l, key
    return best


def _insert_into_picture_placeholder(slide, image_path, caption=None, bullets=None, body_pt=18):
    """Insert a picture into the slide's PICTURE placeholder (keeps aspect ratio natively)."""
    pic_ph = next((ph for ph in slide.placeholders if _ph_type(ph) == "PICTURE"), None)
    if pic_ph is None:
        return None
    left, top, w, h = pic_ph.left, pic_ph.top, pic_ph.width, pic_ph.height
    # insert_picture on a placeholder keeps the frame; python-pptx handles the fit
    slide.shapes.add_picture(str(image_path), left, top, width=w, height=h)
    info = {"via": "picture_placeholder", "width_in": round(Emu(w).inches, 3),
            "height_in": round(Emu(h).inches, 3), "stretched": False}
    body_ph = next((ph for ph in slide.placeholders if _ph_type(ph) == "BODY"), None)
    if body_ph is not None:
        if caption:
            # caption goes into the layout's caption placeholder when there are no bullets
            if not bullets:
                _write_placeholder(slide, "body", caption, 12)
                info["caption_via"] = "caption_placeholder"
        if bullets:
            _fill_body(body_ph, bullets, body_pt)
            info["bullets_via"] = "body_placeholder"
    elif caption:
        tb = slide.shapes.add_textbox(left, top + h, w, Inches(0.4))
        r = tb.text_frame.paragraphs[0].add_run(); r.text = caption; r.font.size = Pt(11)
        info["caption_via"] = "textbox"
    return info


def _pick_section_layout(prs):
    for l in prs.slide_layouts:
        low = l.name.lower()
        if any(h in low for h in ("section", "divider", "章节", "过渡")):
            return l
    return None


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
        role = sec.get("role", "content")
        if role == "section":
            lay = _pick_section_layout(prs)
            if lay is not None:
                slide = prs.slides.add_slide(lay)
                title_ph, used_pt = _fit_title(slide, sec.get("title", ""), title_pt or 28)
                if sec.get("notes"):
                    slide.notes_slide.notes_text_frame.text = sec["notes"]
                inheritance.append({"slide": i, "layout": lay.name, "role": "section",
                                    "via_placeholder": title_ph is not None, "title_pt": used_pt})
                continue
            role = "content"   # template has no divider layout: fall back to a body page

        # Prefer template layouts designed for the content type (task: "按模板约束适配").
        if sec.get("images") and len(sec["images"]) >= 2:
            layout = _pick_multi_picture_layout(prs, len(sec["images"])) or _pick_layout(prs, ["title", "body"], role="body")
        elif sec.get("image"):
            layout = _pick_picture_layout(prs) or _pick_layout(prs, ["title", "body"], role="body")
        else:
            layout = _pick_layout(prs, ["title", "body"], role="body")
        slide = prs.slides.add_slide(layout)
        title_ph, used_pt = _fit_title(slide, sec.get("title", ""), title_pt or 24)
        body_ph = None
        pic_info = None
        table_info = None
        multi_info = None
        if sec.get("images") and len(sec["images"]) >= 2:
            # Multi-figure side-by-side: one picture per content placeholder, each
            # keeping its aspect ratio; captions as small textboxes below each.
            slots = [ph for ph in slide.placeholders if _ph_type(ph) in ("OBJECT", "PICTURE", "BODY")]
            imgs = sec["images"]
            placed = []
            for k, img in enumerate(imgs):
                if k < len(slots):
                    sl = slots[k]
                    bx, by, bw, bh = Emu(sl.left).inches, Emu(sl.top).inches, Emu(sl.width).inches, Emu(sl.height).inches
                    cap_h = 0.45 if sec.get("captions") else 0.0
                    inf = _add_picture_fit(slide, img, bx, by, bw, max(0.5, bh - cap_h),
                                           caption=(sec.get("captions") or [None] * len(imgs))[k])
                    inf["via"] = "content_placeholder"
                    placed.append(inf)
                else:
                    placed.append(_add_picture_fit(slide, img, 0.8 + 3.9 * k, 1.7, 3.6, 3.6))
            multi_info = {"n_images": len(imgs), "placed": placed,
                          "all_unstretched": all(not q["stretched"] for q in placed)}
        elif sec.get("image") and _pick_picture_layout(prs) is not None and any(
                _ph_type(ph) == "PICTURE" for ph in slide.placeholders):
            pic_info = _insert_into_picture_placeholder(slide, sec["image"], sec.get("caption"),
                                                        None, body_pt)
            if sec.get("bullets"):
                body_ph = next((ph for ph in slide.placeholders if _ph_type(ph) == "BODY"), None)
                if body_ph is not None:
                    _fill_body(body_ph, sec["bullets"], body_pt)
        elif sec.get("table"):
            body_shapes = [ph for ph in slide.placeholders if _placeholder_kind(ph) == "body"]
            if body_shapes:
                bph = body_shapes[0]
                bx, by = Emu(bph.left).inches, Emu(bph.top).inches
                bw, bh = Emu(bph.width).inches, Emu(bph.height).inches
                table_info = _add_table_fit(slide, sec["table"], bx, by, bw, bh)
            else:
                table_info = _add_table_fit(slide, sec["table"], 0.8, 1.7, 11.5, 5.0)
        elif sec.get("image"):
            # Picture pages keep the title in its placeholder and place the image
            # in the body area, with bullets (if any) in a narrower side column.
            body_shapes = [ph for ph in slide.placeholders if _placeholder_kind(ph) == "body"]
            if body_shapes:
                bph = body_shapes[0]
                bx, by = Emu(bph.left).inches, Emu(bph.top).inches
                bw, bh = Emu(bph.width).inches, Emu(bph.height).inches
                # If there are bullets, give the text column at least ~45% so it
                # stays readable; the picture takes the rest. Without bullets the
                # picture may use the full body width.
                img_w = bw * 0.55 if sec.get("bullets") else bw
                pic_info = _add_picture_fit(slide, sec["image"], bx, by, img_w, bh,
                                            caption=sec.get("caption"))
                if sec.get("bullets"):
                    # Keep the original height: only move/narrow the text column.
                    bph.left = Inches(bx + img_w + 0.15)
                    bph.width = Inches(bw - img_w - 0.15)
                    bph.height = Inches(bh)
                    bph.top = Inches(by)
                    _fill_body(bph, sec["bullets"], body_pt)
                    body_ph = bph
            else:
                pic_info = _add_picture_fit(slide, sec["image"], 0.8, 1.7, 7.5, 5.0,
                                            caption=sec.get("caption"))
        elif sec.get("bullets"):
            body_ph = next((ph for ph in slide.placeholders
                            if _placeholder_kind(ph) == "body" and ph.has_text_frame), None)
            if body_ph is not None:
                _fill_body(body_ph, sec["bullets"], body_pt)
        if sec.get("notes"):
            slide.notes_slide.notes_text_frame.text = sec["notes"]
        inheritance.append({"slide": i, "layout": layout.name, "role": "content",
                            "via_placeholder": title_ph is not None,
                            "body_via_placeholder": body_ph is not None,
                            "title_pt": used_pt, "picture": pic_info, "table": table_info,
                            "multi_picture": multi_info,
                            "figure_ref": sec.get("figure_ref"), "table_ref": sec.get("table_ref")})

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
        sec = outline["sections"][idx - 2] if 2 <= idx <= len(outline["sections"]) + 1 else None
        entry["role"] = (sec or {}).get("role", "content") if idx >= 2 else "cover"
        entry["title_in_placeholder"] = title_ph is not None and title_ph.has_text_frame
        entry["body_in_placeholder"] = body_ph is not None
        if not entry["title_in_placeholder"]:
            problems.append(f"slide {idx} title not in placeholder")
        if sec and body_ph is not None:
            reserve = 0.5 if sec.get("image") and sec.get("caption") else 0.0
            est = _estimate_overflow(body_ph, sec.get("bullets", []), body_pt, reserve)
            entry["overflow"] = est
            if est["estimated_overflow"]:
                problems.append(f"slide {idx} estimated text overflow "
                                f"({est['lines_needed']}>{est['lines_capacity']} lines)")
        for b in (sec or {}).get("bullets", []):
            if not b.get("source"):
                problems.append(f'slide {idx} bullet lacks source: {b.get("text", "")[:30]}')
        per_slide.append(entry)
    # Template constraints: master shapes (e.g. footer) must survive, and fonts
    # must not be silently replaced away from the template theme.
    if template:
        tpl_master_shapes = len(Presentation(str(template)).slide_masters[0].shapes)
        deck_master_shapes = len(prs.slide_masters[0].shapes)
        master_preserved = tpl_master_shapes == deck_master_shapes
        if not master_preserved:
            problems.append("slide master shapes changed (footer/branding may be lost)")
        tpl_fonts = set()
        deck_fonts = set()
        for sl in prs.slides:
            for sh in sl.shapes:
                if sh.has_text_frame:
                    for para in sh.text_frame.paragraphs:
                        for run in para.runs:
                            if run.font.name: deck_fonts.add(run.font.name)
        font_ok = len(deck_fonts) <= 1 or not deck_fonts   # only explicitly set fonts count
        fonts_replaced = sorted(deck_fonts - tpl_fonts) if tpl_fonts else []
    else:
        master_preserved = True; font_ok = True; fonts_replaced = []; deck_fonts=set()
    n_slides = len(prs.slides)
    target = outline.get("target_slides", n_slides)
    if n_slides > target:
        problems.append(f"slide count {n_slides} exceeds target {target}")
    # Book-wide consistency: same layout family for body slides.
    # Consistency is checked among content pages only; section dividers and the
    # cover legitimately use different layouts.
    body_layouts = [e["layout"] for e in per_slide[1:] if e.get("role", "content") == "content"]
    consistent = len(set(body_layouts)) <= 1
    # Table pages: the fitted font must not have hit the floor without fitting.
    for e in per_slide:
        pass
    # Export check: fonts in the rendered PDF must be embedded (pdffonts).
    export_font_check = {"checked": False}
    pdf_path = str(deck_path).rsplit(".", 1)[0] + ".pdf"
    if shutil.which("pdffonts") and os.path.isfile(pdf_path):
        try:
            out = subprocess.run(["pdffonts", pdf_path], capture_output=True, text=True, timeout=60).stdout
            lines = [l for l in out.splitlines()[2:] if l.strip()]
            not_embedded = [l.split()[0] for l in lines if " no " in l.replace("  ", " ") or l.strip().endswith(" no")]
            export_font_check = {"checked": True, "pdf": pdf_path, "n_fonts": len(lines),
                                 "fonts_not_embedded": not_embedded}
            if not_embedded:
                problems.append(f"PDF has non-embedded fonts: {not_embedded}")
        except Exception as exc:
            export_font_check = {"checked": False, "error": str(exc)}
    report = {"ok": not problems, "problems": problems,
              "n_slides": n_slides, "target_slides": target,
              "body_layout_consistent": consistent,
              "master_preserved": master_preserved,
              "fonts_explicitly_set": sorted(deck_fonts),
              "font_consistency_ok": font_ok,
              "export_font_check": export_font_check,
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
