"""Minimal synthetic interface demonstration; not a formal case answer.

Plans a 10-minute defense talk from a synthetic goal/audience/duration, derives
the slide budget, compresses a paragraph into a claim and checks its fidelity,
binds evidence strength to a quantitative ref, prepares consistent Q&A, builds
the deck and renders it.
"""
import sys
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_ROOT / "scripts"))
import talk_plan as tp

budget = tp.plan_slide_count(10, "defense")
print({"budget": budget["content_slides"], "talk_seconds": budget["talk_seconds"]})

plan = tp.build_plan("synthetic_demo", "Synthetic defense talk (interface example)",
                     "convince novelty", "defense", 8, "synthetic example")

# paragraph -> one speakable claim, numbers and refs preserved from the source
para = ("Prior benchmarks have not isolated this factor. We show that our method improves "
        "accuracy from 71.3% to 84.9% on the test set (Table 2) across three seeds.")
claim_info = tp.make_claim(para)
print({"claim": claim_info["claim"][:70], "refs": claim_info["claim_refs"],
       "fidelity_ok": tp.check_claim_fidelity(claim_info, para)["ok"]})

tp.add_section(plan, "gap", "Gap", "Prior work has not isolated factor X",
               [{"text": "X unaddressed in prior benchmarks", "source": "synthetic §1"}],
               "synthetic §1", "strong",
               refs=[{"kind": "table", "id": "Table S1", "anchor": "synthetic p.2"}])
tp.add_section(plan, "method", "Method", "We propose Y",
               [{"text": "Y isolates X via Z", "source": "synthetic §2"}], "synthetic §2", "strong",
               refs=[{"kind": "figure", "id": "Fig.1", "anchor": "synthetic p.3"}])
tp.add_section(plan, "results", "Results", claim_info["claim"],
               [{"text": "71.3% -> 84.9% (Table 2)", "source": "synthetic Table 2"}],
               "synthetic Table 2", "strong",
               refs=[{"kind": "table", "id": "Table 2", "anchor": "synthetic p.4"}])
tp.add_section(plan, "conclusion", "Conclusion", "Y is a novel step with stated limits",
               [{"text": "Novelty and limit", "source": "synthetic §5"}], "synthetic §5", "moderate")

# Q&A bound to cited slides; cover is slide 1 so results = slide 4
# audience knowledge declaration and content-selection record drive checks
tp.declare_knowledge(plan, already_knows=["the baseline model"],
                     does_not_know=["isolated factor X"])
tp.record_cut(plan, "ablation on module Z", "not needed for the novelty claim")
tp.add_question(plan, "data", "Is the gain significant?", ["See Table 2, three seeds"], 4)
tp.add_question(plan, "limitations", "Does it hold on other data?", ["Tested one dataset only"], 5)

report = tp.check_plan(plan)
print({"plan_ok": report["ok"], "planned_s": report["planned_seconds"],
       "slot_s": report["slot_seconds"], "bg_share": report["background_share"]})

deck = tp.build_deck(plan, "/tmp/minimal_talk_plan.pptx")
deck_report = tp.verify_deck(deck, plan)
assert deck_report["slot_fill"] is not None and deck_report["cuts"], deck_report
print({"deck_ok": deck_report["ok"], "slides": deck_report["n_slides"]})

# guard rails demonstrated on a deliberately wrong plan
try:
    bad = tp.build_plan("bad", "T", "convince novelty", "defense", 10, "s")
    tp.add_section(bad, "results", "R", "c", [{"text": "x", "source": "s"}], "s", "strong")
except ValueError as exc:
    print({"strong_without_ref_rejected": True})
