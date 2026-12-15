"""Paper -> template-faithful academic presentation.

Extracts a paper narrative (question / method / evidence / limitations) into a
page-level outline with per-page claims, figure/table references, paper anchors
and speaker notes that are generated separately from the on-slide text. Every
slide is attached to a real template master/layout (or the starting deck's) and
written into placeholders; verify() checks template lineage, evidence coverage,
bullet density, font floor and notes-vs-text overlap. PDF/PNG rendered with
LibreOffice. Requires python-pptx; LibreOffice optional for rendering.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from pptx import Presentation
from pptx.util import Pt, Inches, Emu

COVER_HINTS = ("title slide", "cover", "封面")
BODY_HINTS = ("title and content", "content", "title + content", "正文", "内容")
SECTION_HINTS = ("section", "divider", "章节")
MIN_TITLE_PT = 18
MIN_BODY_PT = 12
CHARS_PER_LINE_AT_18PT = 52
LINES_PER_INCH_AT_18PT = 3.2

NARRATIVE_ROLES = ["background", "method", "results", "discussion", "limitations", "conclusion"]


# ------------------------------- inspection ---------------------------------
def inspect_template(template_path, report_path=None):
    prs = Presentation(template_path)
    layouts = []
    for li, layout in enumerate(prs.slide_layouts):
        phs = []
        for ph in layout.placeholders:
            phs.append({"idx": ph.placeholder_format.idx, "type": str(ph.placeholder_format.type),
                        "name": ph.name, "left": int(ph.left), "top": int(ph.top),
                        "width": int(ph.width), "height": int(ph.height)})
        layouts.append({"index": li, "name": layout.name, "placeholders": phs})
    report = {"template": str(template_path),
              "slide_width": int(prs.slide_width), "slide_height": int(prs.slide_height),
              "n_layouts": len(layouts), "layouts": layouts}
    if report_path:
        Path(report_path).parent.mkdir(parents=True, exist_ok=True)
        with open(report_path, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
    return report


def _pick_layout(prs, kinds, role="body"):
    """Semantic layout selection: cover slide never reused for body content."""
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
    # fallback: first layout with title+body that is not a cover
    for l in layouts:
        low = l.name.lower()
        if any(h in low for h in COVER_HINTS):
            continue
        types = {str(ph.placeholder_format.type) for ph in l.placeholders}
        if any("TITLE" in t for t in types) and any(("BODY" in t) or ("OBJECT" in t) for t in types):
            return l
    return layouts[min(1, len(layouts) - 1)]


# ------------------------------- outline ------------------------------------
_NUM = re.compile(r"\d+(?:\.\d+)?\s?%?")
_REF = re.compile(r"(Fig\.?\s*\d+[a-z]?|Figure\s*\d+|Table\s*\d+|Eq\.?\s*\d+|图\s*\d+|表\s*\d+)")


def paper_registry(figures=None, tables=None, facts=None):
    """Registry of what actually exists in the paper, extracted by the Agent from
    the source. Used to reject references to non-existent figures and numbers that
    are not in the paper (no rounding from memory, no invented values)."""
    return {"figures": sorted(figures or []), "tables": sorted(tables or []),
            "facts": [str(f) for f in (facts or [])]}


def _norm_num(t):
    return {x.replace(" ", "") for x in _NUM.findall(t or "")}


def check_refs_exist(section, registry):
    """Every figure/table cited on a slide must exist in the paper registry."""
    problems = []
    for r in section.get("refs", []):
        kind, rid = (r.get("kind") or "").lower(), str(r.get("id", "")).strip()
        pool = registry.get("tables" if kind == "table" else "figures", [])
        if pool and rid and not any(rid.replace(" ", "").lower() == x.replace(" ", "").lower() for x in pool):
            problems.append(f'slide "{section.get("title")}" cites {kind} "{rid}" not in paper registry')
    # also scan bullet text for Fig./Table tokens
    for b in section.get("bullets", []):
        for tok in _REF.findall(b.get("text", "")):
            kind = "table" if tok.lower().startswith(("table", "表")) else "figure"
            pool = registry.get("tables" if kind == "table" else "figures", [])
            if pool and not any(tok.replace(" ", "").lower() == x.replace(" ", "").lower() for x in pool):
                problems.append(f'slide "{section.get("title")}" text cites "{tok}" not in paper registry')
    return problems


def check_numbers_in_paper(section, registry):
    """Quantitative numbers on a slide must appear in the paper's fact list.
    Figure/table ids are exempt (checked by check_refs_exist)."""
    facts = registry.get("facts", [])
    if not facts:
        return []
    src = _norm_num(" ".join(facts))
    text = _REF.sub(" ", " ".join(b.get("text", "") for b in section.get("bullets", [])))
    bad = [n for n in _norm_num(text) if n not in src]
    return [f'slide "{section.get("title")}" has number(s) {bad} not found in paper facts'] if bad else []


def check_schematic_vs_data(section):
    """A schematic must not be presented as measured data: slides whose role is
    method/background cannot carry quantitative result claims."""
    if section.get("role") in ("method", "background", "gap") and section.get("presents_as") == "data":
        return [f'slide "{section.get("title")}" presents a schematic as experimental data']
    return []


def paragraph_to_bullets(paragraph, max_bullets=4, max_chars=80, source=None):
    """Turn a dense source paragraph into speakable short bullets.

    Deterministic and conservative: sentences become bullets, long sentences are
    cut at a clause boundary, and every number / figure-table token in the input
    is preserved (never rounded or dropped). Returns bullets plus a report of
    the preserved tokens and anything that had to be truncated.
    """
    text = " ".join((paragraph or "").split())
    if not text:
        raise ValueError("empty paragraph")
    sents = [x.strip() for x in re.split(r"(?<=[.!?。！？])\s+", text) if x.strip()]
    bullets, truncated = [], []
    for sent in sents[:max_bullets]:
        b = sent
        if len(b) > max_chars:
            cut = b[:max_chars]
            cut = cut.rsplit(" ", 1)[0] if " " in cut else cut
            b = cut.rstrip(",;，；") + " …"
            truncated.append(sent[:40])
        bullets.append({"text": b, "source": source})
    preserved = {"numbers": _NUM.findall(text), "refs": _REF.findall(text)}
    return {"bullets": bullets, "n_bullets": len(bullets), "truncated": truncated,
            "preserved_numbers": preserved["numbers"], "preserved_refs": preserved["refs"]}


def check_notes_structure(notes):
    """Speaker notes should carry transition, emphasis and anticipated follow-up,
    not just restate the slide. Returns list of missing aspects."""
    n = (notes or "").lower()
    missing = []
    if not any(k in n for k in ("transition", "then", "next", "move to", "过渡", "接下来", "转入")):
        missing.append("transition")
    if not any(k in n for k in ("emphas", "stress", "highlight", "key point", "强调", "重点", "突出")):
        missing.append("emphasis")
    if not any(k in n for k in ("if asked", "question", "backup", "follow-up", "anticipated", "被问", "追问", "备用")):
        missing.append("anticipated question")
    return missing


def build_outline(case_id, title, audience="research group", duration_min=12,
                  target_slides=10, source="paper"):
    """Return an empty, evidence-first outline to be filled from the paper.

    Sections must be derived from the paper's own contribution narrative, not by
    pasting abstract/body paragraphs in order. Each section: title, claim,
    bullets[{text,source}], refs[{kind:'figure'|'table'|'equation',id,anchor}],
    notes (transition + emphasis + anticipated question), role.
    """
    return {"case_id": case_id, "title": title, "audience": audience,
            "duration_min": duration_min, "target_slides": target_slides, "source": source,
            "sections": [], "notes": []}


def _norm_words(text):
    return set(re.findall(r"[A-Za-z0-9一-鿿]+", (text or "").lower()))


def _notes_overlap(notes, slide_text):
    a, b = _norm_words(notes), _norm_words(slide_text)
    if not a or not b:
        return 0.0
    return len(a & b) / max(1, len(a))


# -------------------------------- build -------------------------------------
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


def _body_pt_for_bullets(bullets, body_pt):
    return max(MIN_BODY_PT, body_pt)


def _insert_figure(slide, image_path, caption=None, box=None):
    """Insert a paper figure into the body area preserving aspect ratio."""
    from PIL import Image
    with Image.open(str(image_path)) as im:
        pw, ph = im.size
    ar = pw / ph
    bx, by, bw, bh = box or (0.8, 1.7, 7.6, 5.0)
    w, h = bw, bw / ar
    if h > bh:
        h, w = bh, bh * ar
    left, top = bx + (bw - w) / 2, by + (bh - h) / 2
    slide.shapes.add_picture(str(image_path), Inches(left), Inches(top), Inches(w), Inches(h))
    if caption:
        tb = slide.shapes.add_textbox(Inches(left), Inches(top + h + 0.05), Inches(w), Inches(0.4))
        r = tb.text_frame.paragraphs[0].add_run(); r.text = caption; r.font.size = Pt(11)
    return {"aspect_ratio": round(ar, 3), "width_in": round(w, 3), "height_in": round(h, 3),
            "stretched": False, "caption": caption}


def _fit_title(slide, text, title_pt, min_pt=14):
    ph = _write_placeholder(slide, "title", text, title_pt)
    if ph is None or ph.width is None:
        return ph, title_pt
    width_in = Emu(ph.width).inches
    pt = title_pt
    while pt > min_pt:
        cpl = max(10, int(52 * (18.0 / pt) * (width_in / 8.0)))
        if len(text) <= cpl * 2:
            break
        pt -= 2
    if pt != title_pt:
        _write_placeholder(slide, "title", text, pt)
    return ph, pt


def build_deck(outline, out_path, template=None, body_pt=18, title_pt=None):
    prs = Presentation(template) if template else Presentation()
    if template is None:
        from pptx.util import Inches
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)
    sections = outline.get("sections", [])
    lineage = []

    cover = prs.slides.add_slide(_pick_layout(prs, ["cover"], role="cover"))
    _write_placeholder(cover, "title", outline.get("title", ""), title_pt or 32)
    subtitle = f'{outline["audience"]} · {outline["duration_min"]} min · {outline["target_slides"]} slides'
    if _write_placeholder(cover, "subtitle", subtitle, body_pt) is None:
        _write_placeholder(cover, "body", subtitle, body_pt)
    lineage.append({"slide": 1, "layout": cover.slide_layout.name, "role": "cover",
                    "in_template": bool(template)})

    target = outline.get("target_slides")
    if target and len(sections) + 1 > target:
        raise ValueError(f"{len(sections) + 1} slides exceed target_slides {target}; merge supporting pages")
    for si, sec in enumerate(sections):
        role = "section" if sec.get("role") == "section" else "body"
        slide = prs.slides.add_slide(_pick_layout(prs, ["body"], role=role))
        _fit_title(slide, sec.get("title", ""), title_pt or 24)
        bp = _body_pt_for_bullets(sec.get("bullets", []), body_pt)
        lines = [b.get("text", "") for b in sec.get("bullets", [])]
        fig_info = None
        if sec.get("image"):
            body_shapes = [ph for ph in slide.placeholders
                           if ("BODY" in str(ph.placeholder_format.type) or "OBJECT" in str(ph.placeholder_format.type))
                           and ph.has_text_frame]
            if body_shapes and lines:
                bph = body_shapes[0]
                bx, by = Emu(bph.left).inches, Emu(bph.top).inches
                bw, bh = Emu(bph.width).inches, Emu(bph.height).inches
                fig_info = _insert_figure(slide, sec["image"], sec.get("caption"), (bx, by, bw * 0.55, bh))
                bph.left = Inches(bx + bw * 0.55 + 0.15); bph.width = Inches(bw * 0.45 - 0.15)
                bph.top = Inches(by)          # keep original top: never drift into the title band
                bph.height = Inches(bh)
                _write_placeholder(slide, "body", lines, bp)
            else:
                fig_info = _insert_figure(slide, sec["image"], sec.get("caption"))
                if lines:
                    _write_placeholder(slide, "body", lines, bp)
        else:
            _write_placeholder(slide, "body", lines, bp)
        notes_text = sec.get("notes", "")
        if notes_text:
            slide.notes_slide.notes_text_frame.text = notes_text
        lineage.append({"slide": len(prs.slides), "layout": slide.slide_layout.name,
                        "role": sec.get("role", "content"), "in_template": bool(template),
                        "title": sec.get("title"), "refs": sec.get("refs", []),
                        "anchor": sec.get("anchor")})

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_path))
    with open(str(out_path) + ".inheritance.json", "w", encoding="utf-8") as f:
        json.dump({"template": template, "slides": lineage}, f, ensure_ascii=False, indent=2)
    return out_path


# -------------------------------- verify ------------------------------------
def verify(outline, deck_path, template=None, body_pt=18):
    prs = Presentation(deck_path)
    problems = []
    report_warnings = []
    per_slide = []
    if template:
        prs_tpl = Presentation(template)
        tpl_layouts = {l.name for l in prs_tpl.slide_layouts}
    else:
        tpl_layouts = None
    sections = outline.get("sections", [])
    for i, slide in enumerate(prs.slides):
        layout = slide.slide_layout.name
        title_txt, body_txt, body_in_ph, title_in_ph = "", "", False, False
        for ph in slide.placeholders:
            t = str(ph.placeholder_format.type)
            if "TITLE" in t or "CENTER_TITLE" in t:
                title_txt = ph.text_frame.text
                title_in_ph = True
            elif ("BODY" in t) or ("OBJECT" in t) or ("SUBTITLE" in t):
                body_txt = ph.text_frame.text
                body_in_ph = True
        if i == 0:
            per_slide.append({"slide": 1, "layout": layout, "title_in_placeholder": title_in_ph,
                              "body_in_placeholder": body_in_ph, "in_template": True})
            continue
        sec = sections[i - 1] if i - 1 < len(sections) else {}
        if tpl_layouts is not None and layout not in tpl_layouts:
            problems.append(f'slide {i + 1} layout not in template: {layout}')
        if not title_in_ph:
            problems.append(f'slide {i + 1} title not in placeholder')
        if sec.get("bullets") and not body_in_ph:
            problems.append(f'slide {i + 1} body not in placeholder')
        if not sec.get("source") and not sec.get("anchor") and not sec.get("refs"):
            problems.append(f'slide {i + 1} lacks paper anchor/refs/source')
        n_bul = len(sec.get("bullets", []))
        if n_bul > 5:
            problems.append(f'slide {i + 1} too many bullets: {n_bul} (max 5 for a speakable page)')
        for b in sec.get("bullets", []):
            if len(b.get("text", "")) > 120:
                problems.append(f'slide {i + 1} bullet too long (overflow risk)')
        if body_pt < MIN_BODY_PT:
            problems.append(f'slide {i + 1} body font {body_pt} < {MIN_BODY_PT}')
        notes = slide.notes_slide.notes_text_frame.text if slide.has_notes_slide else ""
        overlap = _notes_overlap(notes, body_txt + " " + title_txt)
        if sec.get("notes") and overlap > 0.9:
            problems.append(f'slide {i + 1} notes merely repeat slide text (overlap {overlap:.2f})')
        # Geometry sanity: body must not sit above the title band.
        title_ph = next((ph for ph in slide.placeholders if "TITLE" in str(ph.placeholder_format.type)), None)
        body_geom = next((ph for ph in slide.placeholders if ("BODY" in str(ph.placeholder_format.type) or "OBJECT" in str(ph.placeholder_format.type))), None)
        if title_ph is not None and body_geom is not None and title_ph.top is not None and body_geom.top is not None:
            if body_geom.top < title_ph.top + (title_ph.height or 0) - Emu(0):
                problems.append(f'slide {i + 1} body overlaps title band')
        if sec.get("notes"):
            missing = check_notes_structure(notes)
            if missing:
                report_warnings.append(f'slide {i + 1} notes lack: {", ".join(missing)}')
        per_slide.append({"slide": i + 1, "layout": layout, "in_template": True,
                          "title_in_placeholder": title_in_ph, "body_in_placeholder": body_in_ph,
                          "bullets": n_bul, "notes_present": bool(notes),
                          "notes_overlap": round(overlap, 3)})
    registry = outline.get("registry") or {}
    for sec in sections:
        problems += check_refs_exist(sec, registry)
        problems += check_numbers_in_paper(sec, registry)
        problems += check_schematic_vs_data(sec)
    report = {"ok": not problems, "problems": problems, "warnings": report_warnings,
              "n_slides": len(prs.slides),
              "template": template, "per_slide": per_slide}
    with open(str(deck_path) + ".check.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    return report


def render_deck(pptx_path, out_prefix):
    if shutil.which("soffice") is None:
        return {"pdf": None, "png": None, "renderer": None, "error": "libreoffice_missing"}
    outdir = tempfile.mkdtemp()
    try:
        r = subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", outdir, str(pptx_path)],
                           capture_output=True, timeout=180)
        pdfs = list(Path(outdir).glob("*.pdf"))
        pdf = None; png = None
        if pdfs:
            pdf = str(out_prefix) + ".pdf"
            shutil.copy(str(pdfs[0]), pdf)
            r2 = subprocess.run(["pdftoppm", "-png", "-f", "1", "-singlefile", "-r", "96", pdf,
                                 str(out_prefix)], capture_output=True, timeout=120)
            if os.path.isfile(str(out_prefix) + ".png"):
                png = str(out_prefix) + ".png"
        return {"pdf": pdf, "png": png, "renderer": "LibreOffice",
                "returncode": r.returncode}
    except Exception as exc:
        return {"pdf": None, "png": None, "renderer": "LibreOffice", "error": str(exc)}
    finally:
        shutil.rmtree(outdir, ignore_errors=True)


if __name__ == "__main__":
    outline = build_outline("synthetic_demo", "Synthetic paper talk (interface example)",
                            "demo audience", 8, 4, "synthetic example")
    outline["sections"] = [
        {"title": "Problem", "role": "background",
         "bullets": [{"text": "Motivation and gap", "source": "synthetic §1"}],
         "refs": [{"kind": "figure", "id": "Fig.1", "anchor": "synthetic p.1"}],
         "anchor": "synthetic §1", "notes": "Open with why this problem matters; transition to approach."},
        {"title": "Approach", "role": "method",
         "bullets": [{"text": "Key idea of the method", "source": "synthetic §2"}],
         "anchor": "synthetic §2", "notes": "Emphasise the novelty; if asked, refer to Fig.2 for the pipeline."},
        {"title": "Findings", "role": "results",
         "bullets": [{"text": "Main quantitative result", "source": "synthetic Table 1"}],
         "refs": [{"kind": "table", "id": "Table 1", "anchor": "synthetic p.4"}],
         "anchor": "synthetic Table 1", "notes": "Highlight the comparison; do not overclaim beyond Table 1."},
    ]
    path = build_deck(outline, "/tmp/paper_deck.pptx")
    rep = verify(outline, path)
    assert rep["ok"], rep
    print(json.dumps({"verify": rep["ok"], "slides": rep["n_slides"]}))
    print("self-test OK")
