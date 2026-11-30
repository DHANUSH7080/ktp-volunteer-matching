"""Plain-text report used by the CLI (and reused by the Streamlit page)."""

from __future__ import annotations

import textwrap
from typing import List, Optional

from . import baselines
from .clarify import questions, relaxations
from .engine import Settings, match_all, shortlist
from .explain import check_table, coordinator_checks, volunteer_reason
from .model import Opportunity, Volunteer
from .taxonomy import Taxonomy

W = 100


def _wrap(text: str, indent: str = "    ") -> str:
    return textwrap.fill(text, W, initial_indent=indent, subsequent_indent=indent)


def table(rows: List[List[str]], headers: List[str]) -> str:
    cols = list(zip(*([headers] + rows))) if rows else [[h] for h in headers]
    widths = [max(len(str(x)) for x in c) for c in cols]
    line = "  ".join(h.ljust(w) for h, w in zip(headers, widths))
    sep = "  ".join("-" * w for w in widths)
    body = ["  ".join(str(x).ljust(w) for x, w in zip(r, widths)) for r in rows]
    return "\n".join([line, sep] + body)


def render(vol: Volunteer, opps: List[Opportunity], tax: Taxonomy, s: Settings,
           trace: bool = False, compare: bool = False, query: Optional[str] = None) -> str:
    out: List[str] = []
    matches = match_all(vol, opps, tax, s)
    top = shortlist(matches, s)

    out.append("=" * W)
    out.append(vol.label)
    out.append("=" * W)
    out.append(_wrap(f'Input: "{vol.statement}"', ""))
    out.append("")
    out.append("How the input was read (requirements first, then preferences):")
    rows = []
    for name in ("availability", "online_ok", "in_person_ok", "max_travel_miles", "safeguarding_clearance"):
        f = vol.facts[name]
        val = f.value
        if name == "availability" and isinstance(val, list):
            val = _slots(val)
        rows.append(["hard limit" if name != "safeguarding_clearance" else "fact (status)", name, str(val),
                     f.provenance, f.source[:60]])
    for p in vol.preferences:
        rows.append(["preference", p.concept, f"weight {p.weight:g}", "volunteer", p.quote[:60]])
    out.append(table(rows, ["type", "field", "value", "source", "words"]))
    if vol.assumptions:
        out.append("Assumptions made:")
        out += [f"  - {a}" for a in vol.assumptions]

    out.append("")
    out.append(f"SHORTLIST (up to {s.top_n}):")
    if not top:
        out.append("  No role is both feasible and a reasonable fit. See the reasons below.")
    for m in top:
        out.append(f"  {m.rank}. {m.opp.title}  --  {m.label}  "
                   f"(fit {m.fit:.2f} x confidence {m.confidence:.2f} = {m.score:.2f})")
        out.append(_wrap("For the volunteer: " + volunteer_reason(m), "     "))
        for a in coordinator_checks(m):
            out.append(_wrap("Coordinator to check: " + a, "     "))
    if top and not any(m.status == "confirmed" and m.fit_band == "strong" for m in top):
        out.append(_wrap("Note: none of these is both confirmed and a strong fit. The first result depends on a "
                         "fact we do not have yet.", "  "))

    out.append("")
    out.append("NOT RECOMMENDED, AND WHY:")
    for m in matches:
        if m in top:
            continue
        if m.status == "excluded":
            why = "; ".join(c.detail for c in m.failures)
        elif m.fit_band == "weak":
            why = f"feasible, but fit {m.fit:.2f} is below the {s.min_fit:g} threshold ({_parts(m)})"
        else:
            why = f"ranked {m.rank}: {m.label.lower()} (score {m.score:.2f}); {volunteer_reason(m)}"
        out.append(_wrap(f"- {m.opp.title}: {why}", "  "))

    qs = questions(vol, opps, tax, s)
    out.append("")
    out.append("BEST NEXT QUESTIONS (the answers that would change this shortlist most):")
    if not qs:
        out.append("  None: no open question would change the shortlist.")
    for i, q in enumerate(qs, 1):
        out.append(_wrap(f"{i}. Ask the {q.ask_who}: {q.question}", "  "))
        out.append(_wrap(f"If yes -> {', '.join(q.if_yes)}.  If no -> {', '.join(q.if_no)}.", "     "))

    rel = relaxations(vol, opps, tax, s)
    if rel:
        out.append("")
        out.append("NEAR MISSES (excluded by one of the volunteer's own limits; for discussion, not to push):")
        for r in rel:
            out.append(f"  - If the volunteer could {r.change}: {r.opp_title} would be '{r.resulting_label}' (fit {r.fit:.2f}).")

    if trace:
        out.append("")
        out.append("FULL TRACE (every role, every check):")
        for m in matches:
            out.append(f"  [{m.status.upper()}] {m.opp.title}: fit {m.fit:.2f}, confidence {m.confidence:.2f}")
            for r in check_table(m):
                out.append(f"      {r[1]:8} {r[0]:24} {r[2]}")
            for fp in m.fit_parts:
                out.append(f"      fit {fp.score:.1f} x w{fp.weight:g}  {fp.concept:16} {fp.explanation}")
            out.append(f"      record facts: " + "; ".join(
                f"{k}={f.value!r} ({f.provenance})" for k, f in m.opp.facts.items() if k != "concepts"))
            out.append(f"      tags: {m.opp.facts['concepts'].source}")

    if compare:
        out.append("")
        out.append(compare_baselines(vol, opps, tax, s, query))
    return "\n".join(out)


def _slots(slots: List[str]) -> str:
    """['MondayEvening', 'TuesdayEvening'] -> 'Mon, Tue evening'."""
    by_period = {}
    for sl in slots:
        for p in ("Morning", "Afternoon", "Evening"):
            if sl.endswith(p):
                by_period.setdefault(p.lower(), []).append(sl[:-len(p)])
    order = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    return "; ".join(", ".join(d[:3] for d in sorted(ds, key=order.index)) + " " + p
                     for p, ds in by_period.items()) or "none"


def _parts(m) -> str:
    return "; ".join(fp.explanation for fp in m.fit_parts)


def compare_baselines(vol: Volunteer, opps: List[Opportunity], tax: Taxonomy, s: Settings,
                      query: Optional[str] = None) -> str:
    query = query or baselines.DEFAULT_QUERY
    ours = shortlist(match_all(vol, opps, tax, s), s)
    kw = baselines.keyword_search(opps, query, s.top_n)
    strict = baselines.filter_only(opps, vol, keep_missing=False, top_n=s.top_n)
    lenient = baselines.filter_only(opps, vol, keep_missing=True, top_n=s.top_n)
    n = max(len(ours), len(kw), len(strict), len(lenient), 1)
    rows = []
    for i in range(n):
        rows.append([
            str(i + 1),
            f"{ours[i].opp.title} ({ours[i].label})" if i < len(ours) else "-",
            f"{kw[i][0]} [{kw[i][2]}]" if i < len(kw) else "-",
            f"{strict[i][0]} ({strict[i][1]})" if i < len(strict) else "-",
            f"{lenient[i][0]} ({lenient[i][1]})" if i < len(lenient) else "-",
        ])
    return ("COMPARISON WITH SIMPLER APPROACHES (keyword query: '" + query + "'):\n"
            + table(rows, ["#", "This prototype", "Keyword search", "Filter only (drop unknown)",
                           "Filter only (keep unknown)"]))
