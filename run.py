"""Command-line entry point. Standard library only.

Examples
  python run.py                          both cases, plus what changed between them
  python run.py --case B --compare       case B with the keyword / filter comparison
  python run.py --case A --trace         every role, every check, every derived fact
  python run.py --case B --max-miles 5   change an input
  python run.py --case B --set form_filling_volunteer.distance_miles=2
  python run.py --case A --clearance verified
  python run.py --text "I'd like to help one to one with reading. I can only do Thursday evenings. I can't travel more than 2 miles."
  python run.py --sensitivity            where the ranking would change if the weights/discounts changed
  python run.py --paraphrases            wording test on phrasings the concept map was not built from
"""

from __future__ import annotations

import argparse
import io
import json
import sys

from broker.data import load_opportunities, load_taxonomy, load_volunteer, volunteer_from_raw
from broker.engine import Settings, match_all, shortlist
from broker.intake import parse_statement
from broker.report import render, table

if hasattr(sys.stdout, "buffer"):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")


def _bool(v: str) -> bool:
    return v.lower() in ("y", "yes", "true", "1")


def _value(v: str):
    if v.lower() in ("none", "null", "unknown"):
        return None
    try:
        return float(v)
    except ValueError:
        return v


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Volunteer matching prototype (Gate -> Fit -> Rank -> Explain -> Clarify)")
    p.add_argument("--case", choices=["A", "B"], help="run one case (default: both)")
    p.add_argument("--text", help="free-text volunteer statement instead of a case")
    p.add_argument("--online", type=_bool, help="online acceptable? yes/no")
    p.add_argument("--in-person", type=_bool, help="in person acceptable? yes/no")
    p.add_argument("--max-miles", type=_value, help="travel limit in miles, or 'none'")
    p.add_argument("--availability", help="e.g. 'weekday evenings', 'Thursday evening', 'weekends'")
    p.add_argument("--clearance", choices=["verified", "held_validity_unknown", "none", "not_stated"])
    p.add_argument("--weight", action="append", default=[], metavar="CONCEPT=W", help="e.g. one_to_one=0.5")
    p.add_argument("--set", action="append", default=[], metavar="OPP.FACT=VALUE",
                   help="change a record fact, e.g. form_filling_volunteer.distance_miles=2")
    p.add_argument("--top", type=int, default=3)
    p.add_argument("--discount-data-gap", type=float, default=Settings.discount_data_gap)
    p.add_argument("--discount-eligibility", type=float, default=Settings.discount_eligibility)
    p.add_argument("--min-fit", type=float, default=Settings.min_fit)
    p.add_argument("--trace", action="store_true", help="show every check and derived fact")
    p.add_argument("--compare", action="store_true", help="compare with keyword search and filter-only")
    p.add_argument("--query", help="keyword query for the comparison")
    p.add_argument("--json", action="store_true", help="machine-readable shortlist")
    p.add_argument("--sensitivity", action="store_true")
    p.add_argument("--paraphrases", action="store_true")
    return p


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    tax = load_taxonomy()
    s = Settings(top_n=a.top, discount_data_gap=a.discount_data_gap,
                 discount_eligibility=a.discount_eligibility, min_fit=a.min_fit)

    overrides = {}
    for item in a.set:
        key, val = item.split("=", 1)
        opp_id, fact = key.split(".", 1)
        overrides.setdefault(opp_id, {})[fact] = _value(val)
    opps = load_opportunities(tax, overrides)

    if a.sensitivity:
        from broker.sensitivity import report as sens
        print(sens(tax, opps))
        return 0
    if a.paraphrases:
        from broker.sensitivity import paraphrase_report
        print(paraphrase_report(tax))
        return 0

    changes = {}
    if a.online is not None:
        changes["online_ok"] = a.online
    if a.in_person is not None:
        changes["in_person_ok"] = a.in_person
    if a.max_miles is not None or "--max-miles" in (argv or sys.argv):
        changes["max_travel_miles"] = a.max_miles
    if a.availability:
        changes["availability"] = a.availability
    if a.clearance:
        changes["safeguarding_clearance"] = a.clearance
    if a.weight:
        changes["weights"] = {k: float(v) for k, v in (w.split("=") for w in a.weight)}

    if a.text:
        raw, unread = parse_statement(a.text, tax)
        for k, v in changes.items():
            if k != "weights":
                raw[k] = {"value": v, "quote": "changed for this run", "provenance": "override"}
        vols = [volunteer_from_raw(raw, "text")]
        if unread:
            print("Sentences not understood (please confirm by hand; nothing was guessed):")
            for u in unread:
                print("  -", u)
    else:
        vols = [load_volunteer(c, changes) for c in ([a.case] if a.case else ["A", "B"])]

    if a.json:
        out = {}
        for v in vols:
            out[v.id] = [{"rank": m.rank, "id": m.opp.id, "label": m.label, "status": m.status,
                          "fit": m.fit, "confidence": m.confidence, "score": m.score}
                         for m in shortlist(match_all(v, opps, tax, s), s)]
        print(json.dumps(out, indent=2))
        return 0

    for v in vols:
        print(render(v, opps, tax, s, trace=a.trace, compare=a.compare, query=a.query))
        print()

    if len(vols) == 2:
        print(diff_cases(vols[0], vols[1], opps, tax, s))
    return 0


def diff_cases(va, vb, opps, tax, s) -> str:
    ma = {m.opp.id: m for m in match_all(va, opps, tax, s)}
    mb = {m.opp.id: m for m in match_all(vb, opps, tax, s)}
    rows = []
    for oid in ma:
        x, y = ma[oid], mb[oid]
        ra = f"#{x.rank} {x.label}" if x.rank else x.label
        rb = f"#{y.rank} {y.label}" if y.rank else y.label
        rows.append([x.opp.title, ra, rb, "" if ra == rb else "changed"])
    return "WHAT CHANGED FROM CASE A TO CASE B (same logic, one input changed):\n" + table(
        rows, ["Role", "Case A", "Case B", ""])


if __name__ == "__main__":
    sys.exit(main())
