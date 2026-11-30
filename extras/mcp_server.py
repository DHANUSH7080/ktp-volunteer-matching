"""OPTIONAL. Not needed to run or assess the prototype.

Exposes the matcher as a tool that a conversational assistant can call (Model
Context Protocol). This is the KTP's intended split: the conversation gathers
and clarifies the volunteer's needs; the matching itself stays in this
deterministic, testable engine. The assistant receives the shortlist, the
reasons, and the next questions - it does not decide eligibility.

    pip install mcp
    python extras/mcp_server.py        (stdio server; register it in an MCP client)
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mcp.server.fastmcp import FastMCP  # noqa: E402

from broker.clarify import questions  # noqa: E402
from broker.data import load_opportunities, load_taxonomy, volunteer_from_raw  # noqa: E402
from broker.engine import Settings, match_all, shortlist  # noqa: E402
from broker.explain import coordinator_checks, volunteer_reason  # noqa: E402

mcp = FastMCP("volunteer-matcher")
TAX = load_taxonomy()


@mcp.tool()
def find_volunteering_matches(
    availability: str,
    online_ok: bool | None = None,
    in_person_ok: bool = True,
    max_travel_miles: float | None = None,
    safeguarding_clearance: str = "not_stated",
    wants_one_to_one: float = 0.0,
    wants_digital_support: float = 0.0,
) -> dict:
    """Return up to three volunteering roles with reasons, open checks and the best next questions.

    availability: e.g. 'weekday evenings'. safeguarding_clearance: verified | held_validity_unknown | none |
    not_stated. wants_*: preference weights 0-1 (0 = not mentioned). Only pass facts the person actually stated.
    """
    prefs = [{"concept": c, "weight": w, "quote": "from conversation"}
             for c, w in (("one_to_one", wants_one_to_one), ("digital_support", wants_digital_support)) if w > 0]
    raw = {
        "label": "conversation",
        "availability": {"value": availability, "quote": "from conversation"},
        "online_ok": {"value": online_ok, "quote": "from conversation"},
        "in_person_ok": {"value": in_person_ok, "quote": "from conversation"},
        "max_travel_miles": {"value": max_travel_miles, "quote": "from conversation"},
        "safeguarding_clearance": {"value": safeguarding_clearance, "quote": "from conversation"},
        "preferences": prefs,
    }
    vol, opps, s = volunteer_from_raw(raw), load_opportunities(TAX), Settings()
    return {
        "shortlist": [{"rank": m.rank, "role": m.opp.title, "label": m.label, "reason": volunteer_reason(m),
                       "coordinator_checks": coordinator_checks(m)}
                      for m in shortlist(match_all(vol, opps, TAX, s), s)],
        "next_questions": [{"ask": q.ask_who, "question": q.question} for q in questions(vol, opps, TAX, s)],
        "assumptions": vol.assumptions,
    }


if __name__ == "__main__":
    mcp.run()
