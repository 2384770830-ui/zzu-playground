"""sci_ppt.py — editable, source-bound academic presentations.

Purpose
-------
Turn a paper (or any source) into an editable .pptx deck whose every slide and
bullet is traceable to a source location, adapted to a fixed audience, duration
and slide count. The deck is built with python-pptx so all text lives in real
text frames (editable, searchable); a rendered PDF (and PNG of slide 1) is
produced for inspection.

Usage (from a task script):
    import sci_ppt
    outline = sci_ppt.build_outline(case_id, title, audience, duration_min,
                                    target_slides, source)
    outline["sections"] = [...]       # fill from the actual source
    sci_ppt.build_deck(outline, "/app/output/deck.pptx")
    sci_ppt.render_deck("/app/output/deck.pptx", "/app/output/deck")
    sci_ppt.verify(outline, "/app/output/deck")
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess

try:
    from pptx import Presentation
    from pptx.util import Inches, Pt
    HAS_PPTX = True
except Exception:  # pragma: no cover - handled at runtime
    HAS_PPTX = False


def build_outline(case_id, title, audience, duration_min, target_slides, source):
    """Return a valid outline scaffold with required metadata."""
    return {
        "case_id": case_id,
        "title": title,
        "audience": audience,
        "duration_min": duration_min,
        "target_slides": target_slides,
        "source": source,
        "sections": [],   # {"title","bullets":[{"text","source"}],"notes"}
        "uncertainty": [],
    }


def _ensure_pptx():
    if not HAS_PPTX:
        raise RuntimeError("python-pptx is not installed. Run: pip install python-pptx")


def build_deck(outline, out_path, template=None):
    """Build an editable deck from `outline`; optionally reuse a template's layouts."""
    _ensure_pptx()
    prs = Presentation(template) if template else Presentation()
    # 16:9
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    title_layout = prs.slide_layouts[0]
    content_layout = prs.slide_layouts[1]

    # Title slide
    s = prs.slides.add_slide(title_layout)
    s.shapes.title.text = outline["title"]
    if s.placeholders[1].has_text_frame:
        meta = (f'{outline["audience"]} · {outline["duration_min"]} min · '
                f'{outline["target_slides"]} slides')
        s.placeholders[1].text = meta

    # Content slides
    for sec in outline["sections"]:
        slide = prs.slides.add_slide(content_layout)
        slide.shapes.title.text = sec.get("title", "")
        body = slide.placeholders[1]
        tf = body.text_frame
        tf.text = ""  # clear placeholder text
        for i, b in enumerate(sec.get("bullets", [])):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.text = b["text"]
            p.level = 0
            for run in p.runs:
                run.font.size = Pt(18)
        if sec.get("notes"):
            slide.notes_slide.notes_text_frame.text = sec["notes"]

    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    prs.save(out_path)
    return out_path


def render_deck(pptx_path, out_prefix):
    """Render PPTX to PDF and a PNG of slide 1 using LibreOffice (office-renderer)."""
    out_dir = os.path.dirname(out_prefix) or "."
    out_dir = os.path.abspath(out_dir)
    pptx_abs = os.path.abspath(pptx_path)
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        raise RuntimeError("LibreOffice (office-renderer) not found for PPTX preview")
    subprocess.run([soffice, "--headless", "--convert-to", "pdf",
                    "--outdir", out_dir, pptx_abs],
                   check=True, capture_output=True, timeout=180)
    pdf_path = os.path.join(out_dir, os.path.splitext(os.path.basename(pptx_path))[0] + ".pdf")
    if os.path.exists(pdf_path):
        dst = out_prefix + ".pdf"
        if os.path.abspath(pdf_path) != os.path.abspath(dst):
            shutil.move(pdf_path, dst)
    # PNG of first page
    subprocess.run([soffice, "--headless", "--convert-to", "png",
                    "--outdir", out_dir, dst],
                   check=True, capture_output=True, timeout=180)
    png_src = os.path.join(out_dir, os.path.splitext(os.path.basename(dst))[0] + ".png")
    if os.path.exists(png_src):
        png_dst = out_prefix + ".png"
        if os.path.abspath(png_src) != os.path.abspath(png_dst):
            shutil.move(png_src, png_dst)
    return out_prefix


def verify(outline, out_prefix):
    """Check slide-count, source coverage and structure; write _check.json."""
    problems = []
    n_bullets = sum(len(s.get("bullets", [])) for s in outline["sections"])
    n_slides = 1 + len(outline["sections"])
    if n_slides > outline["target_slides"]:
        problems.append(f"slide count {n_slides} exceeds target {outline['target_slides']}")
    for si, sec in enumerate(outline["sections"]):
        if not sec.get("title"):
            problems.append(f"section {si} lacks a title")
        for b in sec.get("bullets", []):
            if not b.get("source"):
                problems.append(f'bullet "{b.get("text", "")[:40]}" lacks a source')
    report = {
        "ok": not problems,
        "problems": problems,
        "n_slides": n_slides,
        "n_bullets": n_bullets,
        "target_slides": outline["target_slides"],
        "files": [out_prefix + ".pptx", out_prefix + ".pdf", out_prefix + ".png"],
    }
    with open(out_prefix + "_check.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    return report


if __name__ == "__main__":
    out = build_outline("case_demo", "Demo talk", "grad students", 10, 4, "paper.pdf")
    out["sections"] = [
        {"title": "Background",
         "bullets": [{"text": "Problem statement", "source": "p.1"}]},
        {"title": "Method",
         "bullets": [{"text": "Approach", "source": "p.2"}]},
        {"title": "Results",
         "bullets": [{"text": "Key finding", "source": "p.4"}]},
    ]
    build_deck(out, "/tmp/demo_deck.pptx")
    render_deck("/tmp/demo_deck.pptx", "/tmp/demo_deck")
    print(verify(out, "/tmp/demo_deck"))
    print("self-test OK")
