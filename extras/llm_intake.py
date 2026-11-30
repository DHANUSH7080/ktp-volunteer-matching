"""OPTIONAL. Not needed to run or assess the prototype.

Shows where a language model could fit: reading a volunteer's free text into
the SAME structured profile the rule-based reader produces, with a grounding
check. The model never sees the opportunities and never ranks anything.

Guardrails:
  * the output must fit the profile schema (unknown keys/values are dropped);
  * every value must quote words that appear verbatim in the input, otherwise
    it is rejected and reported, so a model cannot invent a fact;
  * the result is shown to a person before it is used.

    pip install anthropic
    set ANTHROPIC_API_KEY=...
    python extras/llm_intake.py "I'd like to help one to one ..."
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from broker.data import load_opportunities, load_taxonomy, volunteer_from_raw  # noqa: E402
from broker.engine import Settings, match_all, shortlist  # noqa: E402

CLEARANCE = {"verified", "held_validity_unknown", "none", "not_stated"}

PROMPT = """Read the volunteer's statement and return ONLY a JSON object with any of these keys you can support
from the text, each as {{"value": ..., "quote": "<exact words copied from the statement>"}}:
  availability (e.g. "weekday evenings"), online_ok (true/false), in_person_ok (true/false),
  max_travel_miles (number), safeguarding_clearance (one of {clearance}),
and "preferences": a list of {{"concept": <one of {concepts}>, "weight": 0.6 for a main wish or 0.4 for
'ideally'/'if possible', "quote": "<exact words>"}}.
Separate hard limits ('can only', "can't") from wishes ('I'd like', 'ideally'). If something is not stated,
leave the key out. Never infer facts that are not in the text.

Statement: {statement}"""


def llm_parse(statement: str, tax) -> tuple:
    import anthropic  # imported here so the rest of the project never needs it

    client = anthropic.Anthropic()
    msg = client.messages.create(
        model=os.environ.get("BROKER_MODEL", "claude-sonnet-5-5"),
        max_tokens=800,
        messages=[{"role": "user", "content": PROMPT.format(
            statement=statement, clearance=sorted(CLEARANCE), concepts=sorted(tax.concepts))}],
    )
    text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
    data = json.loads(text[text.find("{"): text.rfind("}") + 1])
    return ground(data, statement, tax)


def ground(data: dict, statement: str, tax) -> tuple:
    """Keep only schema-valid values whose quote really appears in the statement."""
    norm = " ".join(statement.lower().split())
    kept, rejected = {"statement": statement, "label": "LLM-read input", "preferences": []}, []

    def quoted(item):
        q = " ".join(str(item.get("quote", "")).lower().split())
        return bool(q) and q in norm

    for key in ("availability", "online_ok", "in_person_ok", "max_travel_miles", "safeguarding_clearance"):
        if key not in data:
            continue
        item = data[key]
        if not isinstance(item, dict) or not quoted(item):
            rejected.append(f"{key}: quote not found in the statement")
        elif key == "safeguarding_clearance" and item.get("value") not in CLEARANCE:
            rejected.append(f"{key}: value {item.get('value')!r} not allowed")
        else:
            kept[key] = {"value": item["value"], "quote": item["quote"]}
    for p in data.get("preferences", []):
        if p.get("concept") in tax.concepts and quoted(p):
            kept["preferences"].append({"concept": p["concept"], "weight": float(p.get("weight", 0.5)),
                                        "quote": p["quote"]})
        else:
            rejected.append(f"preference {p.get('concept')!r}: unknown concept or quote not found")
    return kept, rejected


if __name__ == "__main__":
    tax = load_taxonomy()
    profile, rejected = llm_parse(" ".join(sys.argv[1:]), tax)
    print(json.dumps(profile, indent=2))
    if rejected:
        print("Rejected (not grounded in the text):", *rejected, sep="\n  - ")
    s = Settings()
    for m in shortlist(match_all(volunteer_from_raw(profile), load_opportunities(tax), tax, s), s):
        print(f"{m.rank}. {m.opp.title} - {m.label}")
