"""Two simple alternatives to compare against.

1. Keyword search: the words a volunteer might type, matched against title and
   description. No constraints, no synonyms.
2. Filter only: availability + online/distance, sorted by distance. No
   preferences, no requirement checks. Missing distance is handled two ways
   (drop it, or keep it) because a naive system has to pick one silently.
"""

from __future__ import annotations

import re
from typing import List, Tuple

from .engine import _check_availability, _check_location
from .model import PASS, UNKNOWN, Opportunity, Volunteer

STOP = {"a", "an", "the", "to", "and", "or", "of", "on", "in", "with", "for", "i", "my", "people", "help"}
DEFAULT_QUERY = "digital support one to one"


def _tokens(text: str) -> set:
    return {t for t in re.findall(r"[a-z]+", text.lower()) if t not in STOP}


def keyword_search(opps: List[Opportunity], query: str = DEFAULT_QUERY, top_n: int = 3) -> List[Tuple[str, int, str]]:
    q = _tokens(query)
    scored = []
    for o in opps:
        hits = sorted(q & _tokens(o.title + " " + o.involves))
        if hits:
            scored.append((o.title, len(hits), ", ".join(hits)))
    scored.sort(key=lambda t: (-t[1], t[0]))
    return scored[:top_n]


def filter_only(opps: List[Opportunity], vol: Volunteer, keep_missing: bool, top_n: int = 3) -> List[Tuple[str, str]]:
    kept = []
    for o in opps:
        a, l = _check_availability(o, vol), _check_location(o, vol)
        if a.outcome != PASS:
            continue
        if l.outcome == PASS or (l.outcome == UNKNOWN and keep_missing):
            d = o.facts["distance_miles"].value
            kept.append((0.0 if o.facts["mode"].value == "online" else (d if d is not None else 99.0), o.title))
    kept.sort()
    return [(t, "online" if d == 0 else ("distance unknown" if d == 99 else f"{d:g} mi")) for d, t in kept[:top_n]]
