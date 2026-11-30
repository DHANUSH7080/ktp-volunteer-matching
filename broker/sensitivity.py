"""Two checks on the limits of the approach.

1. Sensitivity: the weights and discounts are judgement calls, not measured
   values. Sweep each one and show where the shortlist would change, so it is
   clear which parts of the ranking are robust and which depend on a number.
2. Paraphrases: how many expected concepts the hand-built concept map
   recognises in wordings it was not built from.
"""

from __future__ import annotations

import json
from typing import List

from .data import DATA, load_volunteer
from .engine import Settings, match_all, shortlist
from .taxonomy import Taxonomy

SHORT = {
    "Digital access buddy": "Buddy", "Form-filling volunteer": "Forms", "Digital skills facilitator": "Facilitator",
    "Youth reading mentor": "Reading", "Food parcel packer": "Parcels", "Conversation partner": "Conversation",
    "Community café host": "Café",
}


def _top(case, opps, tax, s, changes=None) -> str:
    v = load_volunteer(case, changes)
    return " > ".join(SHORT.get(m.opp.title, m.opp.title) for m in shortlist(match_all(v, opps, tax, s), s))


def _sweep(title: str, values: List[float], make, opps, tax) -> List[str]:
    lines = [title]
    for case in ("A", "B"):
        prev = None
        for x in values:
            s, changes = make(x)
            t = _top(case, opps, tax, s, changes)
            mark = "" if prev is None or t == prev else "   <-- changes here"
            lines.append(f"  case {case}  {x:4.2f}  {t}{mark}")
            prev = t
    return lines


def report(tax: Taxonomy, opps) -> str:
    out = ["SENSITIVITY: which parts of the ranking depend on a chosen number", ""]
    grid = [round(0.1 * i, 2) for i in range(2, 11)]
    out += _sweep("Discount for a missing record fact (default 0.80):", grid,
                  lambda x: (Settings(discount_data_gap=x), None), opps, tax)
    out.append("")
    out += _sweep("Discount for an unconfirmed eligibility check (default 0.50):", grid,
                  lambda x: (Settings(discount_eligibility=x), None), opps, tax)
    out.append("")
    out += _sweep("Weight on one-to-one (digital = 1 - this; default 0.60):", [0.3, 0.4, 0.5, 0.6, 0.7, 0.8],
                  lambda x: (Settings(), {"weights": {"one_to_one": x, "digital_support": round(1 - x, 2)}}), opps, tax)
    out.append("")
    out.append("Read: positions that never change are robust to these choices; a '<--' marks a decision boundary")
    out.append("that should be set with coordinators and volunteers, not by the developer.")
    return "\n".join(out)


def paraphrase_report(tax: Taxonomy) -> str:
    items = json.loads((DATA / "paraphrases.json").read_text(encoding="utf-8"))["items"]
    rows, hit, total = [], 0, 0
    for it in items:
        found = [c for c, _ in tax.find(it["text"])]
        # a concept counts as recognised if it, or something narrower than it, was found
        ok = [e for e in it["expect"] if any(f == e or e in tax.ancestors(f) for f in found)]
        hit += len(ok)
        total += len(it["expect"])
        missed = [e for e in it["expect"] if e not in ok]
        rows.append(f"  {'OK  ' if not missed else 'MISS'}  {it['text']}"
                    + (f"\n        missed: {', '.join(missed)}" if missed else ""))
    head = (f"PARAPHRASE TEST: {hit}/{total} expected concepts recognised ({100 * hit / total:.0f}%) "
            "in wordings the concept map was not built from")
    return "\n".join([head] + rows + [
        "", "Read: the concept map handles the supplied records but misses many new phrasings. This is the main",
        "argument for a learned similarity model as a *suggestion* layer, with a person approving new links."])
