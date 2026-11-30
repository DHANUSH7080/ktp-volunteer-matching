"""Read a volunteer's own words into the structured profile, sentence by sentence.

Deliberately simple and rule-based (no model, no API key). Its job is to show
the requirement/preference split explicitly:

  hard limit   <- 'can only', "can't", 'cannot', 'no longer', 'must', 'not able'
  preference   <- "I'd like", 'I would like', 'prefer', 'enjoy', 'ideally', 'if possible'
  unknown fact <- "don't know", 'not sure', 'unsure'

Every extracted value keeps the exact words it came from. Sentences it cannot
read are returned as 'not understood' so a person can confirm them; nothing is
guessed. A language model could replace this reader later (see
extras/llm_intake.py), but only behind the same schema and quote check.
"""

from __future__ import annotations

import re
from typing import Dict, List, Tuple

from .taxonomy import Taxonomy, normalise

NUM_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
             "nine": 9, "ten": 10, "half a": 0.5}
PREF_CUES = ("i'd like", "i would like", "prefer", "i enjoy", "i love", "ideally", "if possible", "keen to")
SOFT_CUES = ("ideally", "if possible", "would be nice", "bonus")
TIME_WORDS = r"(weekday|weekdays|weekend|weekends|monday|tuesday|wednesday|thursday|friday|saturday|sunday|mornings?|afternoons?|evenings?|daytime)"


def _sentences(text: str) -> List[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]


def parse_statement(text: str, tax: Taxonomy) -> Tuple[dict, List[str]]:
    """Return (raw profile in cases.json shape, list of sentences not understood)."""
    raw: Dict[str, object] = {"label": "Free-text input", "statement": text, "preferences": []}
    not_understood: List[str] = []
    for sent in _sentences(text):
        low = normalise(sent)
        used = False

        # --- availability
        if re.search(TIME_WORDS, low) and re.search(r"(only|can|available|free|volunteer on)", low):
            times = " ".join(re.findall(TIME_WORDS, low))
            raw["availability"] = {"value": times, "quote": sent}
            used = True

        # --- online
        if "online" in low:
            if re.search(r"(no longer|can't|cannot|not able to|unable to|don't want to)\b.*online|not online|in person only", low):
                raw["online_ok"] = {"value": False, "quote": sent}
                used = True
            elif re.search(r"online (is )?(fine|ok|okay|good|works)|happy (to work|with) online|can (do|volunteer) online", low):
                raw["online_ok"] = {"value": True, "quote": sent}
                used = True
        if re.search(r"(only|just) online|online only|can't (travel|go out|leave)", low) and "more than" not in low:
            raw["in_person_ok"] = {"value": False, "quote": sent}
            used = True

        # --- travel limit
        m = re.search(r"(?:more than|over|beyond|up to|within|max(?:imum)?(?: of)?)\s+(\d+(?:\.\d+)?|"
                      + "|".join(NUM_WORDS) + r")\s*(?:miles?|mi)\b", low)
        if m:
            n = m.group(1)
            raw["max_travel_miles"] = {"value": float(NUM_WORDS.get(n, n) if n in NUM_WORDS else n), "quote": sent}
            raw.setdefault("in_person_ok", {"value": True, "quote": sent})
            used = True

        # --- safeguarding / DBS
        if re.search(r"safeguarding|dbs|background check|clearance", low):
            if re.search(r"don't know|do not know|not sure|unsure|no idea", low):
                val = "held_validity_unknown" if re.search(r"\bmy\b|i have|i hold", low) else "not_stated"
            elif re.search(r"(don't|do not) have|no (dbs|clearance)|never had", low):
                val = "none"
            elif re.search(r"valid|verified|current|update service", low):
                val = "verified"
            else:
                val = "held_validity_unknown"
            raw["safeguarding_clearance"] = {"value": val, "quote": sent}
            used = True

        # --- preferences (only in sentences with a preference cue)
        if any(c in low for c in PREF_CUES):
            for clause in re.split(r",|;|\bbut\b", sent):
                cl = normalise(clause)
                soft = any(c in cl for c in SOFT_CUES)
                for cid, phrase in tax.find(cl):
                    if any(p["concept"] == cid for p in raw["preferences"]):
                        continue
                    raw["preferences"].append({"concept": cid, "weight": 0.4 if soft else 0.6,
                                               "quote": clause.strip(), "matched": phrase})
                    used = True
        if not used:
            not_understood.append(sent)
    return raw, not_understood
