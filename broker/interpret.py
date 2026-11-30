"""Turn record text and volunteer input into facts, each tagged with where it came from.

Rules are numbered so explanations and the written note can cite them.

R1  'Wed evening' -> slot WednesdayEvening (same day x period grid as the ODI
    volunteering standard's time slots). Normalisation only.
R2  'daytime' -> Morning or Afternoon. The record does not say which.
R3  A distance means in person (stated in the candidate pack).
R4  'distance not recorded' -> distance is MISSING (never guessed).
R5  'None listed' -> no extra requirement, as the record claims. This is the
    record's claim, not a confirmed absence; it is shown as such.
R6  'Verified safeguarding clearance' -> requirement safeguarding_clearance
    (maps to the ODI standard's DBSCheck requirement value).
R7  'young' / 'children' / 'youth' in the role -> likely child workforce.
    Used only to word the question to the volunteer, never to decide a match.
R8  'weekday' -> Monday to Friday (assumption A1: Friday evening counts).
R9  Activities and format come from the role title and description, via the
    concept graph. These are derived tags, not record fields.
"""

from __future__ import annotations

import re
from typing import Dict, List

from .model import (ASSUMED, DERIVED, MISSING, NORMALISED, RECORD, VOLUNTEER,
                    Fact, Opportunity)
from .taxonomy import Taxonomy

DAYS = {
    "mon": "Monday", "monday": "Monday", "tue": "Tuesday", "tues": "Tuesday", "tuesday": "Tuesday",
    "wed": "Wednesday", "wednesday": "Wednesday", "thu": "Thursday", "thur": "Thursday",
    "thurs": "Thursday", "thursday": "Thursday", "fri": "Friday", "friday": "Friday",
    "sat": "Saturday", "saturday": "Saturday", "sun": "Sunday", "sunday": "Sunday",
}
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
WEEKEND = ["Saturday", "Sunday"]
PERIODS = {
    "morning": ["Morning"], "mornings": ["Morning"],
    "afternoon": ["Afternoon"], "afternoons": ["Afternoon"],
    "evening": ["Evening"], "evenings": ["Evening"],
    "daytime": ["Morning", "Afternoon"], "day": ["Morning", "Afternoon"], "days": ["Morning", "Afternoon"],
}


# ------------------------------------------------------------------ records
def interpret_record(rec: dict, tax: Taxonomy) -> Opportunity:
    opp = Opportunity(
        id=rec["id"], title=rec["title"], involves=rec["involves"],
        when_where=rec["when_where"], requirement_text=rec["requirement"],
    )
    parts = [p.strip() for p in re.split(r"\s*[·•|]\s*", rec["when_where"], maxsplit=1)]
    when, where = parts[0], (parts[1] if len(parts) > 1 else "")
    _interpret_when(opp, when)
    _interpret_where(opp, where)
    _interpret_requirement(opp, rec["requirement"])
    _interpret_activity(opp, tax)
    return opp


def _interpret_when(opp: Opportunity, when: str) -> None:
    words = re.findall(r"[a-z]+", when.lower())
    days = [DAYS[w] for w in words if w in DAYS]
    periods = [p for w in words if w in PERIODS for p in PERIODS[w]]
    if not days or not periods:
        opp.facts["slots"] = Fact("slots", None, MISSING, f"could not read a day and time from '{when}'")
        return
    slots = [d + p for d in days for p in periods]
    if "daytime" in words or "day" in words:
        opp.facts["slots"] = Fact("slots", slots, DERIVED, f"R2: '{when}' could be morning or afternoon")
    else:
        opp.facts["slots"] = Fact("slots", slots, NORMALISED, f"R1: '{when}'")


def _interpret_where(opp: Opportunity, where: str) -> None:
    w = where.lower()
    miles = re.search(r"(\d+(?:\.\d+)?)\s*miles?", w)
    if "online" in w and "in person" not in w:
        opp.facts["mode"] = Fact("mode", "online", RECORD, f"'{where}'")
        opp.facts["distance_miles"] = Fact("distance_miles", None, RECORD, "not applicable (online)")
    elif miles:
        opp.facts["mode"] = Fact("mode", "in_person", DERIVED, "R3: a distance is given, so in person")
        opp.facts["distance_miles"] = Fact("distance_miles", float(miles.group(1)), RECORD, f"'{where}'")
    elif "in person" in w:
        opp.facts["mode"] = Fact("mode", "in_person", RECORD, f"'{where}'")
        opp.facts["distance_miles"] = Fact("distance_miles", None, MISSING, "R4: 'distance not recorded'")
    else:
        opp.facts["mode"] = Fact("mode", None, MISSING, f"no mode in '{where}'")
        opp.facts["distance_miles"] = Fact("distance_miles", None, MISSING, f"no distance in '{where}'")


def _interpret_requirement(opp: Opportunity, text: str) -> None:
    t = text.lower().strip()
    if t in ("none listed", "none", ""):
        opp.facts["requirements"] = Fact(
            "requirements", [], RECORD,
            "R5: 'None listed' - the record lists no extra requirement (record's claim, not a confirmed absence)")
        return
    reqs: List[str] = []
    if "safeguarding" in t or "dbs" in t:
        reqs.append("safeguarding_clearance")
    if not reqs:
        reqs.append("unrecognised:" + text)
    opp.facts["requirements"] = Fact("requirements", reqs, RECORD, f"R6: '{text}'")
    role_text = (opp.title + " " + opp.involves).lower()
    if any(k in role_text for k in ("young", "youth", "child", "children", "pupil")):
        opp.facts["workforce_hint"] = Fact(
            "workforce_hint", "child", DERIVED, "R7: role mentions young people (used only to word the question)")
    elif "adult" in role_text:
        opp.facts["workforce_hint"] = Fact(
            "workforce_hint", "adult", DERIVED, "R7: role mentions adults (used only to word the question)")


def _interpret_activity(opp: Opportunity, tax: Taxonomy) -> None:
    found = tax.find(opp.title + ". " + opp.involves)
    acts = [c for c, _ in found if tax.facet(c) == "activity"]
    fmts = [c for c, _ in found if tax.facet(c) == "format"]
    phrases = ", ".join(f"'{p}'->{c}" for c, p in found)
    opp.facts["concepts"] = Fact("concepts", acts + fmts, DERIVED, f"R9: {phrases or 'no known phrases'}")
    opp.facts["format"] = Fact(
        "format", fmts[0] if fmts else None, DERIVED if fmts else MISSING,
        "R9: from the description" if fmts else "the description does not say whether it is one to one or group")


# ----------------------------------------------------------------- volunteer
def expand_availability(text: str) -> Dict[str, object]:
    """'weekday evenings' -> list of slots, plus any assumption made."""
    words = re.findall(r"[a-z]+", text.lower())
    days: List[str] = []
    assumptions: List[str] = []
    for w in words:
        if w in ("weekday", "weekdays"):
            days += WEEKDAYS
            assumptions.append("A1 (R8): 'weekday' means Monday to Friday, so Friday evening counts.")
        elif w in ("weekend", "weekends"):
            days += WEEKEND
        elif w in DAYS:
            days.append(DAYS[w])
        elif w in ("any", "anytime", "everyday"):
            days += WEEKDAYS + WEEKEND
    periods = [p for w in words if w in PERIODS for p in PERIODS[w]] or ["Morning", "Afternoon", "Evening"]
    if not days:
        days = WEEKDAYS + WEEKEND
    slots = sorted({d + p for d in days for p in periods})
    return {"slots": slots, "assumptions": assumptions}


def volunteer_fact(name: str, value, quote: str, provenance: str = VOLUNTEER) -> Fact:
    return Fact(name, value, provenance, quote)
