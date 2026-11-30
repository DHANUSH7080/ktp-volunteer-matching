"""Decide what to ask next, by simulating the answers.

For every unresolved fact on a role that could reach the shortlist, run the
matcher twice: once as if the answer were PASS and once as if it were FAIL. The
more the shortlist differs between the two, the more the answer matters, so
that question is asked first. Questions that change nothing are not asked.

When nothing confirmed is a strong fit, also report the smallest change to the
volunteer's own limits that would open a better option ('minimal relaxation').
These are for the coordinator's conversation, not to push the volunteer.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import List, Optional

from .engine import Settings, match_all, shortlist
from .model import ELIGIBILITY, FAIL, PASS, Match, Opportunity, Volunteer
from .taxonomy import Taxonomy


@dataclass
class Question:
    opp_title: str
    check: str
    ask_who: str
    question: str
    impact: int
    if_yes: List[str]
    if_no: List[str]


def _ids(ms: List[Match]) -> List[str]:
    return [m.opp.title for m in ms]


def _impact(a: List[str], b: List[str]) -> int:
    """How different two shortlists are: changed membership + changed positions, top spot counts double."""
    score = len(set(a) ^ set(b))
    score += sum(1 for i in range(min(len(a), len(b))) if a[i] != b[i])
    if (a[:1] != b[:1]):
        score += 2
    return score


def questions(vol: Volunteer, opps: List[Opportunity], tax: Taxonomy, s: Optional[Settings] = None) -> List[Question]:
    s = s or Settings()
    base = match_all(vol, opps, tax, s)
    out: List[Question] = []
    for m in base:
        if m.status != "unconfirmed" or m.fit_band == "weak":
            continue
        for c in m.unknowns:
            yes = _ids(shortlist(match_all(vol, opps, tax, s, {(m.opp.id, c.name): PASS}), s))
            no = _ids(shortlist(match_all(vol, opps, tax, s, {(m.opp.id, c.name): FAIL}), s))
            impact = _impact(yes, no)
            if impact == 0:
                continue
            out.append(Question(m.opp.title, c.name, *_wording(m, c.name, vol), impact=impact, if_yes=yes, if_no=no))
    return sorted(out, key=lambda q: -q.impact)


def _wording(m: Match, check: str, vol: Volunteer):
    if check == "location":
        lim = vol.value("max_travel_miles")
        return ("coordinator", f"How far is the '{m.opp.title}' venue from the volunteer? (limit {lim:g} miles)")
    if check == "safeguarding_clearance":
        wf = m.opp.facts.get("workforce_hint")
        wf_txt = f"the {wf.value} workforce" if wf else "this kind of role"
        return ("volunteer, then coordinator",
                f"What type of DBS check is your certificate (basic, standard or enhanced), does it cover {wf_txt}, "
                "and is it on the DBS Update Service?")
    if check == "availability":
        return ("coordinator", f"What time exactly does '{m.opp.title}' run?")
    return ("coordinator", f"Can you confirm '{check}' for '{m.opp.title}'?")


# ----------------------------------------------------------------- relaxation
@dataclass
class Relaxation:
    opp_title: str
    change: str
    resulting_label: str
    fit: float


def relaxations(vol: Volunteer, opps: List[Opportunity], tax: Taxonomy, s: Optional[Settings] = None) -> List[Relaxation]:
    """Roles excluded by exactly one of the volunteer's own limits, and what change would admit them."""
    s = s or Settings()
    out = []
    for m in match_all(vol, opps, tax, s):
        if m.status != "excluded" or m.fit_band == "weak" or len(m.failures) != 1:
            continue
        c = m.failures[0]
        if not c.relaxable:
            continue
        v2 = copy.deepcopy(vol)
        if c.relaxable == "max_travel_miles":
            new = m.opp.facts["distance_miles"].value
            v2.facts["max_travel_miles"].value = new
            change = f"travel up to {new:g} miles (now {vol.value('max_travel_miles'):g})"
        elif c.relaxable == "online_ok":
            v2.facts["online_ok"].value = True
            change = "volunteer online"
        elif c.relaxable == "in_person_ok":
            v2.facts["in_person_ok"].value = True
            change = "volunteer in person"
        elif c.relaxable == "availability":
            v2.facts["availability"].value = list(v2.facts["availability"].value) + list(m.opp.facts["slots"].value)
            change = "be available at " + ", ".join(m.opp.facts["slots"].value)
        elif c.relaxable == "safeguarding_clearance":
            v2.facts["safeguarding_clearance"].value = "verified"
            change = "obtain verified safeguarding clearance"
        else:
            continue
        after = next(x for x in match_all(v2, opps, tax, s) if x.opp.id == m.opp.id)
        out.append(Relaxation(m.opp.title, change, after.label, after.fit))
    return sorted(out, key=lambda r: -r.fit)
