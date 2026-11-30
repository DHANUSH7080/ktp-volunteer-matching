"""Load records, the concept graph and volunteer cases; apply 'what if' overrides."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Dict, List, Optional

from .interpret import expand_availability, interpret_record
from .model import OVERRIDE, VOLUNTEER, Fact, Opportunity, Preference, Volunteer
from .taxonomy import Taxonomy

DATA = Path(__file__).resolve().parent.parent / "data"


def _read(name: str) -> dict:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def load_taxonomy() -> Taxonomy:
    return Taxonomy(_read("taxonomy.json")["concepts"])


def load_records() -> List[dict]:
    return _read("opportunities.json")["records"]


def load_opportunities(tax: Optional[Taxonomy] = None, overrides: Optional[Dict[str, Dict[str, object]]] = None,
                       records: Optional[List[dict]] = None) -> List[Opportunity]:
    """Interpret every record. `overrides` = {opp_id: {fact_name: value}} for 'what if' tests."""
    tax = tax or load_taxonomy()
    opps = [interpret_record(r, tax) for r in (records or load_records())]
    for opp in opps:
        for name, value in (overrides or {}).get(opp.id, {}).items():
            opp.facts[name] = Fact(name, value, OVERRIDE, "changed for this run")
    return opps


def load_case_raw(case_id: str) -> dict:
    cases = _read("cases.json")
    raw = cases[case_id]
    if "extends" in raw:
        base = copy.deepcopy(load_case_raw(raw["extends"]))
        base.update({k: v for k, v in raw.items() if k != "extends"})
        base["statement"] = cases[raw["extends"]]["statement"] + " [Change: " + raw["statement"] + "]"
        raw = base
    return copy.deepcopy(raw)


def volunteer_from_raw(raw: dict, vid: str = "custom") -> Volunteer:
    """Build a Volunteer from the cases.json shape (also produced by broker.intake)."""
    facts: Dict[str, Fact] = {}
    assumptions: List[str] = []

    av = raw.get("availability", {"value": "any", "quote": "(not stated)"})
    exp = expand_availability(av["value"])
    facts["availability"] = Fact("availability", exp["slots"], av.get("provenance", VOLUNTEER),
                                 f"'{av['quote']}' -> {av['value']}")
    assumptions += exp["assumptions"]

    for key, default in (("online_ok", None), ("in_person_ok", True), ("max_travel_miles", None),
                         ("safeguarding_clearance", "not_stated")):
        item = raw.get(key)
        if item is None:
            facts[key] = Fact(key, default, "missing", "not stated by the volunteer")
        else:
            facts[key] = Fact(key, item["value"], item.get("provenance", VOLUNTEER), item.get("quote", ""))
    if facts["online_ok"].value is None:
        assumptions.append("A2: the volunteer did not say whether online is acceptable, so online roles are UNKNOWN.")

    prefs = [Preference(p["concept"], float(p["weight"]), p.get("quote", "")) for p in raw.get("preferences", [])]
    return Volunteer(id=vid, label=raw.get("label", vid), statement=raw.get("statement", ""),
                     facts=facts, preferences=prefs, assumptions=assumptions)


def load_volunteer(case_id: str, changes: Optional[dict] = None) -> Volunteer:
    """Load case A or B. `changes` = {field: value} applied as overrides (e.g. {'max_travel_miles': 5})."""
    raw = load_case_raw(case_id)
    for key, value in (changes or {}).items():
        if key == "preferences":
            raw["preferences"] = value
        elif key == "weights":
            for p in raw.get("preferences", []):
                if p["concept"] in value:
                    p["weight"] = value[p["concept"]]
        else:
            raw[key] = {"value": value, "quote": "changed for this run", "provenance": OVERRIDE}
    return volunteer_from_raw(raw, vid=case_id)
