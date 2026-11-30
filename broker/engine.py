"""The matching logic: Gate (hard constraints) -> Fit (preferences) -> Rank.

Order matters. Hard constraints are checked first and can only exclude or flag a
role; they never add to its score. Preferences are scored only for roles that
are not excluded. The final ranking discounts roles whose feasibility is not yet
confirmed, by an amount that reflects how costly the missing fact is to resolve.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from .model import (DATA_GAP, ELIGIBILITY, FAIL, PASS, UNKNOWN, Check, FitPart,
                    Match, Opportunity, Volunteer)
from .taxonomy import Taxonomy

Forced = Dict[Tuple[str, str], str]  # (opp_id, check_name) -> outcome, used by the clarifier


@dataclass
class Settings:
    top_n: int = 3
    # Confidence multiplier per unresolved hard constraint, by kind of uncertainty.
    discount_data_gap: float = 0.8      # e.g. distance not recorded: one call to the organisation
    discount_eligibility: float = 0.5   # e.g. clearance validity unknown: may need a new DBS check
    strong_fit: float = 0.75            # fit >= this is a strong fit
    min_fit: float = 0.25               # below this a role is not recommended, even if feasible


# ===================================================================== GATE
def gate(opp: Opportunity, vol: Volunteer, forced: Optional[Forced] = None) -> List[Check]:
    checks = [_check_availability(opp, vol), _check_location(opp, vol)] + _check_requirements(opp, vol)
    for c in checks:
        key = (opp.id, c.name)
        if forced and key in forced:
            c.outcome = forced[key]
            c.detail += f"  (assumed {c.outcome} for a what-if)"
            if c.outcome != UNKNOWN:
                c.uncertainty = None
    return checks


def _pretty_slot(s: str) -> str:
    for p in ("Morning", "Afternoon", "Evening"):
        if s.endswith(p):
            return f"{s[:-len(p)]} {p.lower()}"
    return s


def _check_availability(opp: Opportunity, vol: Volunteer) -> Check:
    slots = opp.facts["slots"].value
    free = set(vol.value("availability") or [])
    if not slots:
        return Check("availability", UNKNOWN, "the record does not give a usable day/time", DATA_GAP)
    inside = [s for s in slots if s in free]
    when = " or ".join(_pretty_slot(s) for s in slots)
    if len(inside) == len(slots):
        return Check("availability", PASS, f"{when} is within your availability")
    if not inside:
        return Check("availability", FAIL, f"{when} is outside your availability", relaxable="availability")
    return Check("availability", UNKNOWN, f"{when}: only some of these times suit you; the exact time is not recorded",
                 DATA_GAP)


def _miles(d: float) -> str:
    return f"{d:g} mile" + ("" if d == 1 else "s")


def _check_location(opp: Opportunity, vol: Volunteer) -> Check:
    mode = opp.facts["mode"].value
    dist = opp.facts["distance_miles"].value
    online_ok = vol.value("online_ok")
    in_person_ok = vol.value("in_person_ok", True)
    max_miles = vol.value("max_travel_miles")

    if mode == "online":
        if online_ok is True:
            return Check("location", PASS, "online, which you said is fine")
        if online_ok is False:
            return Check("location", FAIL, "online only, and you can't volunteer online", relaxable="online_ok")
        return Check("location", UNKNOWN, "online, and you haven't said whether online suits you", DATA_GAP)

    if mode == "in_person":
        if in_person_ok is False:
            return Check("location", FAIL, "in person, and you can only volunteer online", relaxable="in_person_ok")
        if max_miles is None:
            return Check("location", PASS, "in person; you gave no travel limit")
        if dist is None:
            return Check("location", UNKNOWN,
                         f"in person, but the distance is not recorded, so we can't confirm it is within {max_miles:g} miles",
                         DATA_GAP)
        if dist <= max_miles:
            return Check("location", PASS, f"{_miles(dist)} away, within your {max_miles:g}-mile limit")
        return Check("location", FAIL, f"{_miles(dist)} away, beyond your {max_miles:g}-mile limit",
                     relaxable="max_travel_miles")

    return Check("location", UNKNOWN, "the record does not say whether it is online or in person", DATA_GAP)


def _check_requirements(opp: Opportunity, vol: Volunteer) -> List[Check]:
    out = []
    if not opp.facts["requirements"].value:
        return [Check("requirements", PASS, "no extra requirement listed in the record (the record's claim, rule R5)")]
    for req in opp.facts["requirements"].value:
        if req == "safeguarding_clearance":
            status = vol.value("safeguarding_clearance", "not_stated")
            if status == "verified":
                out.append(Check(req, PASS, "needs verified safeguarding clearance; yours is recorded as verified for this role"))
            elif status == "none":
                out.append(Check(req, FAIL, "needs verified safeguarding clearance; you don't hold one yet",
                                 relaxable="safeguarding_clearance"))
            elif status == "held_validity_unknown":
                out.append(Check(req, UNKNOWN,
                                 "needs verified safeguarding clearance; you hold one but don't know if it is valid for this role",
                                 ELIGIBILITY))
            else:
                out.append(Check(req, UNKNOWN, "needs verified safeguarding clearance; your status is not known",
                                 ELIGIBILITY))
        else:
            out.append(Check("requirement", UNKNOWN, f"requirement not understood by the system: {req}", ELIGIBILITY))
    return out


# ====================================================================== FIT
def fit(opp: Opportunity, vol: Volunteer, tax: Taxonomy) -> Tuple[float, List[FitPart]]:
    offered = opp.facts["concepts"].value
    parts: List[FitPart] = []
    total_w = sum(p.weight for p in vol.preferences) or 1.0
    for p in vol.preferences:
        score, why, conflict, _ = tax.best_relation(p.concept, offered)
        if not why:
            facet = tax.facet(p.concept) if p.concept in tax.concepts else "activity"
            why = ("does not say if it is one to one or group" if facet == "format"
                   else f"no sign of {tax.label(p.concept)}")
        parts.append(FitPart(p.concept, p.weight, score, why, conflict))
    value = sum(fp.weight * fp.score for fp in parts) / total_w
    return round(value, 3), parts


# ===================================================================== RANK
def evaluate(opp: Opportunity, vol: Volunteer, tax: Taxonomy, s: Settings, forced: Optional[Forced] = None) -> Match:
    checks = gate(opp, vol, forced)
    f, parts = fit(opp, vol, tax)
    band = "strong" if f >= s.strong_fit else ("partial" if f >= s.min_fit else "weak")

    if any(c.outcome == FAIL for c in checks):
        status, confidence = "excluded", 0.0
    else:
        confidence = 1.0
        for c in checks:
            if c.outcome == UNKNOWN:
                confidence *= s.discount_eligibility if c.uncertainty == ELIGIBILITY else s.discount_data_gap
        status = "confirmed" if confidence == 1.0 else "unconfirmed"

    label = _label(status, band)
    return Match(opp, checks, parts, f, round(confidence, 3), round(f * confidence, 3), status, band, label)


def _label(status: str, band: str) -> str:
    if status == "excluded":
        return "Excluded"
    if band == "weak":
        return "Available, but not what you asked for"
    if status == "confirmed":
        return "Strong fit" if band == "strong" else "Viable, weaker fit"
    return ("Strong fit, not yet confirmed" if band == "strong" else "Weaker fit, not yet confirmed")


def _sort_key(m: Match):
    dist = m.opp.facts["distance_miles"].value
    return (-m.score, m.status != "confirmed", -m.fit, dist if dist is not None else 99, m.opp.title)


def match_all(vol: Volunteer, opps: List[Opportunity], tax: Taxonomy, s: Optional[Settings] = None,
              forced: Optional[Forced] = None) -> List[Match]:
    """Evaluate every role and return them all, in ranked order (excluded last)."""
    s = s or Settings()
    matches = [evaluate(o, vol, tax, s, forced) for o in opps]
    live = sorted([m for m in matches if m.status != "excluded"], key=_sort_key)
    dead = sorted([m for m in matches if m.status == "excluded"], key=lambda m: (-m.fit, m.opp.title))
    rank = 0
    for m in live:
        if m.fit_band != "weak":
            rank += 1
            m.rank = rank
    return live + dead


def shortlist(matches: List[Match], s: Optional[Settings] = None) -> List[Match]:
    s = s or Settings()
    return [m for m in matches if m.rank is not None and m.rank <= s.top_n]
