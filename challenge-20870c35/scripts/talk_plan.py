"""Audience- and duration-aware academic talk organisation.

Turns source material into a talk plan that is explicitly constrained by
report goal, audience and time budget before any slide is built:

  goal        -> checkable objective that fixes slide count, time and claim strength
  audience    -> prior knowledge / concerns / likely challenges drive background
                 ratio, term explanation depth and evidence depth
  time budget -> per-slide seconds allocated by narrative role; total is checked
                 against the slot so page count and talking time cannot drift apart
  narrative   -> question-method-results-conclusion backbone with per-role pacing,
                 not a section-by-section copy of the paper
  key message -> one claim per slide with an evidence-strength tag bound to source
  Q&A         -> anticipated questions (mechanism/data/controls/limitations) each
                 bound to a citable slide or backup slide with consistent wording

Rendering reuses the proven template-faithful deck builder. Requires python-pptx.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from pptx import Presentation
from pptx.util import Pt, Inches

COVER_HINTS = ("title slide", "cover", "封面")
BODY_HINTS = ("title and content", "content", "title + content", "正文", "内容")
SECTION_HINTS = ("section", "divider", "章节")
MIN_BODY_PT = 12
MAX_BULLETS = 6

# seconds per slide by narrative role (talking time, excluding Q&A)
ROLE_SECONDS = {"cover": 20, "background": 60, "gap": 60, "method": 90, "results": 90,
                "discussion": 75, "limitations": 60, "conclusion": 60, "section": 15,
                "backup": 0}
ROLE_ORDER = ["background", "gap", "method", "results", "discussion", "limitations", "conclusion"]

AUDIENCE_PROFILES = {
    "group_meeting": {"background_ratio": 0.25, "term_depth": "high", "evidence_depth": "medium",
                      "focus": "method detail and progress risks"},
    "defense": {"background_ratio": 0.15, "term_depth": "low", "evidence_depth": "high",
                "focus": "novelty, boundaries and what was actually proven"},
    "review_panel": {"background_ratio": 0.10, "term_depth": "low", "evidence_depth": "high",
                     "focus": "conclusions and evidence strength"},
    "collaborators": {"background_ratio": 0.30, "term_depth": "high", "evidence_depth": "medium",
                      "focus": "interfaces, data availability and next steps"},
    "conference": {"background_ratio": 0.12, "term_depth": "low", "evidence_depth": "high",
                   "focus": "one takeaway and why it matters"},
}

GOAL_RULES = {
    # objective -> (min_roles that must be present, strength_cap)
    "convince novelty": ({"gap", "method", "results", "conclusion"}, "strong"),
    "show progress": ({"background", "method", "results", "discussion"}, "moderate"),
    "justify conclusion": ({"method", "results", "limitations", "conclusion"}, "strong"),
    "share update": ({"background", "method", "results"}, "moderate"),
}

QUESTION_KINDS = ("mechanism", "data", "controls", "limitations")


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


# --------------------------- key message tool -------------------------------
_NUM = re.compile(r"\d+(?:\.\d+)?\s?%?")
_REF = re.compile(r"(Fig\.?\s*\d+|Table\s*\d+|Eq\.?\s*\d+|图\s*\d+|表\s*\d+)")


def make_claim(paragraph, max_chars=110):
    """Compress a source paragraph into one speakable claim.

    Deterministic and conservative: keeps the numbers and figure/table refs that
    appear in the source (never invents or rounds them), prefers the sentence
    that carries a result marker, and truncates on a clause boundary. Returns the
    claim plus the preserved tokens so they can be checked against the source.
    """
    text = " ".join((paragraph or "").split())
    if not text:
        raise ValueError("empty paragraph")
    sents = re.split(r"(?<=[.!?。！？])\s+", text)
    markers = ("we show", "we find", "results show", "significantly", "improved", "outperform",
               "表明", "显示", "提升", "显著", "优于")
    ranked = sorted(sents, key=lambda x: -sum(m in x.lower() for m in markers))
    pick = ranked[0] if ranked else text
    if len(pick) > max_chars:
        cut = pick[:max_chars]
        cut = cut.rsplit(" ", 1)[0] if " " in cut else cut
        pick = cut.rstrip(",;，；") + " …"
    return {"claim": pick, "numbers": _NUM.findall(text), "refs": _REF.findall(text),
            "claim_numbers": _NUM.findall(pick), "claim_refs": _REF.findall(pick)}


def check_claim_fidelity(claim_info, paragraph):
    """Claim numbers/refs must be a subset of the source's; nothing invented."""
    norm = lambda t: {x.replace(" ", "") for x in _NUM.findall(t)}
    src_n, src_r = norm(paragraph or ""), set(_REF.findall(paragraph or ""))
    bad_n = [n for n in claim_info.get("claim_numbers", []) if n.replace(" ", "") not in src_n]
    bad_r = [r for r in claim_info.get("claim_refs", []) if r not in src_r]
    return {"ok": not bad_n and not bad_r, "invented_numbers": bad_n, "invented_refs": bad_r}


# ------------------------------- plan ----------------------------------------
def build_plan(case_id, title, goal, audience, duration_min, source="paper"):
    if goal not in GOAL_RULES:
        raise ValueError(f"unknown goal '{goal}'; choose from {sorted(GOAL_RULES)}")
    if audience not in AUDIENCE_PROFILES:
        raise ValueError(f"unknown audience '{audience}'; choose from {sorted(AUDIENCE_PROFILES)}")
    prof = AUDIENCE_PROFILES[audience]
    return {"case_id": case_id, "title": title, "goal": goal, "audience": audience,
            "duration_min": duration_min, "source": source,
            "objective": {"objective": goal, "required_roles": sorted(GOAL_RULES[goal][0]),
                          "strength_cap": GOAL_RULES[goal][1]},
            "audience_profile": prof, "sections": [], "qa": [], "backup": [],
            # what the audience already knows / does not know, stated explicitly so
            # background depth is a decision rather than a default
            "audience_knowledge": {"already_knows": [], "does_not_know": []},
            "cuts": []}


def plan_slide_count(duration_min, audience, qa_min=3, buffer_ratio=0.1):
    """Derive a slide budget from the slot so page count and time cannot drift apart."""
    talk_sec = max(0.0, (duration_min - qa_min) * 60 * (1 - buffer_ratio))
    prof = AUDIENCE_PROFILES.get(audience, AUDIENCE_PROFILES["conference"])
    # expected seconds per content slide weighted by audience background ratio
    bg = prof["background_ratio"]
    avg = bg * ROLE_SECONDS["background"] + (1 - bg) * (ROLE_SECONDS["method"] + ROLE_SECONDS["results"]) / 2
    n_content = max(2, int(talk_sec // avg))
    return {"talk_seconds": talk_sec, "avg_seconds_per_slide": avg,
            "content_slides": n_content, "total_with_cover": n_content + 1}


def declare_knowledge(plan, already_knows=None, does_not_know=None):
    """State audience prior knowledge. Background sections must cover items in
    does_not_know; items in already_knows must not be re-explained (verify checks)."""
    plan["audience_knowledge"]["already_knows"] = list(already_knows or [])
    plan["audience_knowledge"]["does_not_know"] = list(does_not_know or [])
    return plan["audience_knowledge"]


def record_cut(plan, item, reason):
    """Record content deliberately left out and why, so the plan shows selection
    rather than everything the source contained."""
    plan["cuts"].append({"item": item, "reason": reason})
    return plan["cuts"]


def _knowledge_overlap(text, terms):
    t = (text or "").lower()
    return [k for k in terms if k.lower() in t]


def add_section(plan, role, title, claim, bullets, anchor, evidence="moderate",
                refs=None, notes=None, seconds=None):
    if role not in ROLE_ORDER:
        raise ValueError(f"role must be one of {ROLE_ORDER}")
    if evidence not in ("strong", "moderate", "weak"):
        raise ValueError("evidence must be strong|moderate|weak")
    cap = plan["objective"]["strength_cap"]
    order = {"weak": 0, "moderate": 1, "strong": 2}
    if order[evidence] > order[cap]:
        raise ValueError(f"evidence '{evidence}' exceeds goal strength cap '{cap}'")
    # Evidence strength must be backed by a citable quantitative artefact, not asserted.
    has_quant_ref = any(r.get("kind") in ("table", "figure", "equation", "data") for r in (refs or []))
    if evidence == "strong" and not has_quant_ref:
        raise ValueError("evidence 'strong' requires a table/figure/equation/data ref; "
                         "use 'moderate' or attach the quantitative source")
    # Audience depth profile drives what the slide must carry.
    prof = plan["audience_profile"]
    n_terms = sum(1 for b in bullets if isinstance(b, dict) and b.get("term"))
    if prof["term_depth"] == "high" and n_terms == 0:
        plan.setdefault("warnings", []).append(
            f"audience '{plan['audience']}' needs term explanations; section '{title}' defines none")
    if prof["evidence_depth"] == "high" and not has_quant_ref and role in ("results", "method"):
        plan.setdefault("warnings", []).append(
            f"audience '{plan['audience']}' expects quantitative evidence; section '{title}' has no table/figure ref")
    if not anchor:
        raise ValueError("section needs a source anchor")
    if len(bullets) > MAX_BULLETS:
        raise ValueError(f"too many bullets ({len(bullets)} > {MAX_BULLETS}); split the slide")
    for b in bullets:
        if not (b.get("source") if isinstance(b, dict) else False):
            raise ValueError("every bullet needs a source")
    plan["sections"].append({"role": role, "title": title, "claim": claim,
                             "bullets": bullets, "anchor": anchor, "evidence": evidence,
                             "refs": refs or [], "notes": notes or "",
                             "seconds": seconds or ROLE_SECONDS.get(role, 60)})
    return plan


def add_question(plan, kind, question, answer_points, cite_slide, backup=False):
    if kind not in QUESTION_KINDS:
        raise ValueError(f"kind must be one of {QUESTION_KINDS}")
    if not answer_points or not cite_slide:
        raise ValueError("question needs answer points and a citable slide")
    # Answer wording must stay consistent with the cited slide's claim/numbers:
    # any number in the answer has to appear on that slide (no new figures in Q&A).
    cited = None
    if 1 <= cite_slide - 1 <= len(plan["sections"]):
        cited = plan["sections"][cite_slide - 2] if cite_slide >= 2 else None
    if cited is not None:
        slide_text = " ".join([cited["claim"]] + [b["text"] for b in cited["bullets"]])
        # Compare only quantitative numbers: figure/table ids (Table 1, Fig.2) are
        # legitimate in answers and are checked separately against the slide refs.
        strip = lambda t: _REF.sub(" ", t)
        norm = lambda t: {x.replace(" ", "") for x in _NUM.findall(t)}
        src_n = norm(slide_text)
        ans_n = norm(strip(" ".join(answer_points)))
        invented = [n for n in ans_n if n not in src_n]
        src_refs = {r.get("id") for r in cited.get("refs", [])}
        bad_refs = [r for r in _REF.findall(" ".join(answer_points))
                    if not any(r.replace(" ", "") in str(i).replace(" ", "") for i in src_refs)]
        if invented:
            raise ValueError(f"Q&A answer introduces numbers {invented} absent from cited slide {cite_slide}; "
                             "keep wording consistent with the slide")
        if bad_refs:
            raise ValueError(f"Q&A answer cites {bad_refs} not referenced on slide {cite_slide}")
    entry = {"kind": kind, "question": question, "answer_points": answer_points,
             "cite_slide": cite_slide, "backup": backup}
    (plan["backup"] if backup else plan["qa"]).append(entry)
    return plan


# ------------------------------ validation -----------------------------------
def check_plan(plan):
    problems = []
    report_warnings = []
    roles = [s["role"] for s in plan["sections"]]
    for r in plan["objective"]["required_roles"]:
        if r not in roles:
            problems.append(f"goal '{plan['goal']}' requires role '{r}' but it is missing")
    budget = plan_slide_count(plan["duration_min"], plan["audience"])
    if len(roles) > budget["content_slides"] + 2:
        problems.append(f"{len(roles)} content slides exceed time budget {budget['content_slides']} "
                        f"for {plan['duration_min']} min")
    total_sec = sum(s["seconds"] for s in plan["sections"]) + ROLE_SECONDS["cover"]
    slot_sec = plan["duration_min"] * 60 * 0.9  # leave ~10% buffer
    if total_sec > slot_sec:
        problems.append(f"planned {total_sec}s exceeds slot {slot_sec:.0f}s")
    if total_sec < slot_sec * 0.6:
        problems.append(f"planned {total_sec}s fills only {total_sec / slot_sec:.0%} of the slot; "
                        "content is too thin for the allotted time")
    # audience knowledge: items the audience already knows must not be re-taught in
    # background; items they do not know must be covered somewhere
    know = plan.get("audience_knowledge") or {}
    _txt = lambda bs: " ".join((b.get("text", "") if isinstance(b, dict) else str(b)) for b in bs)
    bg_text = " ".join(_txt(sec_["bullets"]) for sec_ in plan["sections"] if sec_["role"] in ("background", "gap"))
    # claims and titles are page content too, not only bullets
    all_text = " ".join(_txt(sec_["bullets"]) + " " + sec_.get("claim", "") + " " + sec_.get("title", "")
                        for sec_ in plan["sections"])
    retaught = _knowledge_overlap(bg_text, know.get("already_knows", []))
    if retaught:
        problems.append(f"background re-explains what the audience already knows: {retaught}")
    uncovered = [k for k in know.get("does_not_know", []) if k.lower() not in all_text.lower()]
    if uncovered:
        problems.append(f"audience lacks but plan never covers: {uncovered}")
    if not plan.get("cuts"):
        report_warnings.append("no content cuts recorded: selection is not documented")
    prof = plan["audience_profile"]
    bg_roles = [s for s in plan["sections"] if s["role"] in ("background", "gap")]
    bg_sec = sum(s["seconds"] for s in bg_roles)
    content_sec = sum(s["seconds"] for s in plan["sections"]) or 1
    if bg_sec / content_sec > prof["background_ratio"] + 0.15:
        problems.append(f"background share {bg_sec / content_sec:.2f} too high for audience "
                        f"'{plan['audience']}' (target ~{prof['background_ratio']})")
    if not plan["qa"]:
        problems.append("no Q&A preparation")
    else:
        kinds = {q["kind"] for q in plan["qa"]}
        for k in ("data", "limitations"):
            if k not in kinds:
                problems.append(f"Q&A lacks '{k}' questions")
    n_main = len(plan["sections"]) + 1
    for q in plan["qa"] + plan["backup"]:
        if not (1 <= q["cite_slide"] <= n_main + len(plan["backup"])):
            problems.append(f"Q&A cites slide {q['cite_slide']} outside deck")
    for s in plan["sections"]:
        if not s["claim"]:
            problems.append(f"section '{s['title']}' lacks a single claim")
    problems += list(plan.get("warnings", []))
    return {"ok": not problems, "problems": problems, "warnings": report_warnings,
            "time_budget": budget, "slot_fill": round(total_sec / slot_sec, 2),
            "audience_knowledge": know, "cuts": plan.get("cuts", []),
            "planned_seconds": total_sec, "slot_seconds": round(slot_sec),
            "background_share": round(bg_sec / content_sec, 3)}


# ------------------------------- deck ----------------------------------------
def build_deck(plan, out_path, template=None, body_pt=18, title_pt=None):
    prs = Presentation(template) if template else Presentation()
    if template is None:
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)
    lineage = []
    cover = prs.slides.add_slide(_pick_layout(prs, "cover"))
    _write_placeholder(cover, "title", plan.get("title", ""), title_pt or 32)
    sub = f'{plan["audience"]} · {plan["goal"]} · {plan["duration_min"]} min'
    if _write_placeholder(cover, "subtitle", sub, body_pt) is None:
        _write_placeholder(cover, "body", sub, body_pt)
    lineage.append({"slide": 1, "role": "cover", "layout": cover.slide_layout.name,
                    "seconds": ROLE_SECONDS["cover"]})
    for s in plan["sections"]:
        slide = prs.slides.add_slide(_pick_layout(prs, "body"))
        title = f'{s["title"]}  [{s["evidence"]}]'
        _write_placeholder(slide, "title", title, title_pt or 24)
        _write_placeholder(slide, "body", [b["text"] for b in s["bullets"]], body_pt)
        notes = f'Claim: {s["claim"]}\nEvidence: {s["evidence"]}\nAnchor: {s["anchor"]}\nTime: {s["seconds"]}s'
        if s["notes"]:
            notes += f"\n{s['notes']}"
        slide.notes_slide.notes_text_frame.text = notes
        lineage.append({"slide": len(prs.slides), "role": s["role"], "layout": slide.slide_layout.name,
                        "claim": s["claim"], "evidence": s["evidence"], "anchor": s["anchor"],
                        "refs": s["refs"], "seconds": s["seconds"]})
    for i, q in enumerate(plan.get("backup", [])):
        slide = prs.slides.add_slide(_pick_layout(prs, "body"))
        _write_placeholder(slide, "title", f'Backup: {q["kind"]}', title_pt or 24)
        _write_placeholder(slide, "body", [q["question"]] + list(q["answer_points"]), body_pt)
        lineage.append({"slide": len(prs.slides), "role": "backup", "layout": slide.slide_layout.name,
                        "question": q["question"], "seconds": 0})
    # appendix: time budget bar (seconds per page against the slot) and the
    # selection record, so reviewer and speaker see the plan behind the deck
    if plan.get("show_appendix", True):
        slide = prs.slides.add_slide(_pick_layout(prs, "body"))
        _write_placeholder(slide, "title", "Appendix: time budget and selection", title_pt or 24)
        slot = plan["duration_min"] * 60 * 0.9
        rows = [f'Cover: {ROLE_SECONDS["cover"]}s']
        for sec_ in plan["sections"]:
            rows.append(f'{sec_["title"]}: {sec_["seconds"]}s ({sec_["seconds"] / slot:.0%} of slot)')
        rows.append(f'Total {sum(s_["seconds"] for s_ in plan["sections"]) + ROLE_SECONDS["cover"]}s / slot {slot:.0f}s')
        cuts = plan.get("cuts", [])
        rows.append("Left out: " + ("; ".join(f'{c["item"]} ({c["reason"]})' for c in cuts) if cuts else "nothing recorded"))
        _write_placeholder(slide, "body", rows, 12)
        slide.notes_slide.notes_text_frame.text = (
            "Timing appendix: each page's planned seconds against the slot; "
            "content deliberately left out is listed with its reason.")
        lineage.append({"slide": len(prs.slides), "role": "appendix", "layout": slide.slide_layout.name, "seconds": 0})
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_path))
    with open(str(out_path) + ".plan.json", "w", encoding="utf-8") as f:
        json.dump({"plan": plan, "slides": lineage}, f, ensure_ascii=False, indent=2)
    return out_path


def verify_deck(deck_path, plan, template=None, body_pt=18):
    prs = Presentation(deck_path)
    problems = []
    report_warnings = []
    tpl_layouts = {l.name for l in Presentation(template).slide_layouts} if template else None
    for i, slide in enumerate(prs.slides):
        if tpl_layouts is not None and slide.slide_layout.name not in tpl_layouts:
            problems.append(f"slide {i + 1} layout not in template")
        if i > 0 and body_pt < MIN_BODY_PT:
            problems.append(f"slide {i + 1} body font below {MIN_BODY_PT}pt")
    for i, s in enumerate(plan["sections"]):
        slide = prs.slides[i + 1]
        if not slide.has_notes_slide or not slide.notes_slide.notes_text_frame.text.strip():
            problems.append(f"slide {i + 2} lacks speaker notes")
    # merge plan-level checks (time budget, audience knowledge, Q&A, cuts) so the
    # deck verdict covers the plan, not only fonts and notes
    plan_report = check_plan(plan)
    problems += plan_report["problems"]
    report_warnings += plan_report.get("warnings", [])
    report = {"ok": not problems, "problems": problems, "warnings": report_warnings,
              "n_slides": len(prs.slides),
              "slot_fill": plan_report.get("slot_fill"),
              "audience_knowledge": plan_report.get("audience_knowledge"),
              "cuts": plan_report.get("cuts")}
    with open(str(deck_path) + ".check.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    return report


if __name__ == "__main__":
    plan = build_plan("synthetic_demo", "Synthetic talk (interface example)",
                      "convince novelty", "defense", 10, "synthetic")
    add_section(plan, "gap", "Gap", "Prior work has not addressed X",
                [{"text": "X is unaddressed in prior benchmarks", "source": "synthetic §1"}], "synthetic §1", "strong",
                refs=[{"kind": "table", "id": "Table S1", "anchor": "synthetic p.2"}])
    add_section(plan, "method", "Method", "We propose Y",
                [{"text": "Y does Z", "source": "synthetic §2"}], "synthetic §2", "strong",
                refs=[{"kind": "figure", "id": "Fig.1", "anchor": "synthetic p.3"}])
    add_section(plan, "results", "Results", "Y improves metric",
                [{"text": "Metric up 42", "source": "synthetic Table 1"}], "synthetic Table 1", "strong",
                refs=[{"kind": "table", "id": "Table 1", "anchor": "synthetic p.3"}])
    add_section(plan, "conclusion", "Conclusion", "Y is a novel step",
                [{"text": "Novelty and limit", "source": "synthetic §5"}], "synthetic §5", "moderate")
    # cover is slide 1, so sections start at slide 2: gap=2, method=3, results=4, conclusion=5
    add_question(plan, "data", "Is the gain significant?", ["See Table 1 CI"], 4)
    add_question(plan, "limitations", "Does it hold on other data?", ["Tested one dataset"], 5)
    rep = check_plan(plan)
    assert rep["ok"], rep
    build_deck(plan, "/tmp/talk_plan.pptx")
    drep = verify_deck("/tmp/talk_plan.pptx", plan)
    assert drep["ok"], drep
    print(json.dumps({"plan_ok": rep["ok"], "planned_s": rep["planned_seconds"],
                      "slot_s": rep["slot_seconds"], "deck_ok": drep["ok"], "slides": drep["n_slides"]}))
    print("self-test OK")
