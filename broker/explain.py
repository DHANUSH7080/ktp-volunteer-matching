"""Two explanations for every result, built only from the checks and fit parts.

The volunteer gets a plain sentence: why it suits them and what is still open.
The coordinator gets the constraint table and a list of what to check.
No text is generated that is not backed by a check or a fit part.
"""

from __future__ import annotations

from typing import List

from .model import ELIGIBILITY, FAIL, PASS, UNKNOWN, Match


def _what_fits(m: Match) -> str:
    good = [fp.explanation for fp in m.fit_parts if fp.score > 0]
    bad = [fp.explanation for fp in m.fit_parts if fp.score == 0]
    s = ""
    if good:
        s += "Matches what you asked for: " + "; ".join(good) + "."
    if bad:
        s += (" " if s else "") + "Doesn't match: " + "; ".join(bad) + "."
    return s


def volunteer_reason(m: Match) -> str:
    if m.status == "excluded":
        return "Not suitable because it is " + "; ".join(c.detail for c in m.failures) + "."
    parts = [_what_fits(m)]
    feasible = [c.detail for c in m.checks if c.outcome == PASS and c.name in ("availability", "location")]
    if feasible:
        parts.append("Works for you: " + "; ".join(feasible) + ".")
    for c in m.unknowns:
        if c.uncertainty == ELIGIBILITY:
            parts.append("Still to confirm: it " + c.detail + ". The coordinator will help you check this before you start.")
        else:
            parts.append("Still to confirm: " + c.detail + ". The coordinator will find this out.")
    return " ".join(p for p in parts if p)


def coordinator_checks(m: Match) -> List[str]:
    """Concrete actions for the coordinator, one per unresolved fact."""
    actions = []
    for c in m.unknowns:
        if c.name == "location":
            actions.append(f"Ask the organisation for the venue location of '{m.opp.title}' and confirm it is within the volunteer's travel limit.")
        elif c.name == "availability":
            actions.append(f"Confirm the exact session time for '{m.opp.title}'.")
        elif c.name == "safeguarding_clearance":
            wf = m.opp.facts.get("workforce_hint")
            wf_txt = f"{wf.value} workforce" if wf else "the right workforce"
            actions.append(
                f"Safeguarding for '{m.opp.title}': check the volunteer's existing DBS certificate covers {wf_txt} at the level "
                "this role needs. If it is on the DBS Update Service and the level and workforce match, do a status check with "
                "the volunteer's consent; otherwise start a new application. Do not refer until this is resolved.")
        else:
            actions.append(f"Resolve '{c.name}' for '{m.opp.title}': {c.detail}.")
    return actions


def check_table(m: Match) -> List[List[str]]:
    rows = []
    for c in m.checks:
        rows.append([c.name, c.outcome, c.detail])
    return rows


def symbol(outcome: str) -> str:
    return {PASS: "PASS", FAIL: "FAIL", UNKNOWN: "UNKNOWN"}[outcome]
