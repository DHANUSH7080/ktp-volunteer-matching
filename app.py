"""Optional web page over the SAME engine as run.py.

    pip install streamlit
    streamlit run app.py

Laid out to be read top to bottom, like the logic itself:
  1. who the volunteer is (must-haves vs nice-to-haves)
  2. the funnel: 7 roles -> possible -> recommended
  3. the recommendations
  4. what to check next
  5. why the other roles were not picked
  6. every role at a glance, and a comparison with simple search
"""

import streamlit as st

from broker.baselines import DEFAULT_QUERY, filter_only, keyword_search
from broker.clarify import questions, relaxations
from broker.data import load_case_raw, load_opportunities, load_taxonomy, volunteer_from_raw
from broker.engine import Settings, match_all, shortlist
from broker.explain import coordinator_checks
from broker.intake import parse_statement
from broker.model import FAIL, PASS, UNKNOWN

st.set_page_config(page_title="Volunteer matching", page_icon="🤝", layout="wide")
tax = load_taxonomy()

ICON = {PASS: "✅", FAIL: "❌", UNKNOWN: "❓"}
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

# =================================================================== SIDEBAR
with st.sidebar:
    st.header("🎛️ Try changing things")
    st.caption("Every change re-runs the same matching logic.")

    mode = st.radio("Volunteer", ["Case A", "Case B", "Type your own"], horizontal=True)
    if mode == "Type your own":
        text = st.text_area("What the volunteer says", load_case_raw("A")["statement"], height=150)
        raw, unread = parse_statement(text, tax)
    else:
        raw, unread = load_case_raw(mode[-1]), []

    def val(key, default):
        return raw.get(key, {}).get("value", default)

    st.subheader("Must-haves")
    online = st.radio("Can volunteer online?", ["Yes", "No", "Not said"], horizontal=True,
                      index={True: 0, False: 1, None: 2}[val("online_ok", None)])
    in_person = st.toggle("Can volunteer in person", value=val("in_person_ok", True))
    has_limit = st.toggle("Has a travel limit", value=val("max_travel_miles", None) is not None)
    miles = st.slider("Furthest they can travel (miles)", 0.5, 10.0, float(val("max_travel_miles", 3) or 3), 0.5,
                      disabled=not has_limit)
    avail = st.text_input("When they're free", val("availability", "weekday evenings"),
                          help="e.g. 'weekday evenings', 'Thursday evening', 'weekends'")
    clear_opts = {"Has one, not sure it's valid": "held_validity_unknown", "Verified": "verified",
                  "Doesn't have one": "none", "Not said": "not_stated"}
    clear_label = st.selectbox("Safeguarding (DBS) clearance", list(clear_opts),
                               index=list(clear_opts.values()).index(val("safeguarding_clearance", "not_stated")))

    if unread:
        st.warning("Not understood (confirm by hand):  \n" + "  \n".join(f"- {u}" for u in unread))

    st.subheader("Nice-to-haves (weights)")
    st.caption("How much each wish matters. 0 = ignore it.")
    prefs = []
    for p in raw.get("preferences", []):
        w = st.slider(tax.label(p["concept"]).capitalize(), 0.0, 1.0, float(p["weight"]), 0.05,
                      key=f"{mode}-{p['concept']}", help=f"From: “{p.get('quote', '')}”")
        prefs.append({**p, "weight": w})
    if not prefs:
        st.caption("No preferences found in the text.")
    have = {p["concept"] for p in prefs}
    extra = st.multiselect("➕ Add another nice-to-have",
                           [c for c in tax.concepts if c not in have],
                           format_func=lambda c: tax.label(c).capitalize(), key=f"{mode}-extra")
    for c in extra:
        w = st.slider(tax.label(c).capitalize(), 0.0, 1.0, 0.3, 0.05, key=f"{mode}-x-{c}")
        prefs.append({"concept": c, "weight": w, "quote": "added on page"})
    prefs = [p for p in prefs if p["weight"] > 0]

    st.subheader("Ranking settings")
    d_gap = st.slider("Score kept when a fact is missing (e.g. distance)", 0.0, 1.0, Settings.discount_data_gap, 0.05,
                      help="Score is multiplied by this. 0.8 = small penalty: one phone call can fix it.")
    d_elig = st.slider("Score kept when a check is unconfirmed (e.g. DBS)", 0.0, 1.0,
                       Settings.discount_eligibility, 0.05,
                       help="0.5 = bigger penalty: a new DBS check can take weeks.")
    min_fit = st.slider("Minimum match to recommend", 0.0, 1.0, Settings.min_fit, 0.05,
                        help="Roles matching less than this are feasible but not recommended.")
    top_n = st.slider("How many roles to show (brief: up to 3)", 1, 3, Settings.top_n)

    st.subheader("What if a record changed?")
    ff = st.selectbox("Form-filling volunteer: distance (miles)", ["not recorded", "1", "2", "3", "4", "6"],
                      help="The advert doesn't record this. Try values to see how the ranking reacts.")

# ================================================================ RUN ENGINE
profile = dict(raw)
profile.update({
    "online_ok": {"value": {"Yes": True, "No": False}.get(online),
                  "quote": raw.get("online_ok", {}).get("quote", "set on page")},
    "in_person_ok": {"value": in_person, "quote": "set on page"},
    "max_travel_miles": {"value": miles if has_limit else None,
                         "quote": raw.get("max_travel_miles", {}).get("quote", "set on page")},
    "availability": {"value": avail, "quote": raw.get("availability", {}).get("quote", avail)},
    "safeguarding_clearance": {"value": clear_opts[clear_label],
                               "quote": raw.get("safeguarding_clearance", {}).get("quote", "set on page")},
    "preferences": prefs,
})
vol = volunteer_from_raw(profile, mode)
overrides = {} if ff == "not recorded" else {"form_filling_volunteer": {"distance_miles": float(ff)}}
opps = load_opportunities(tax, overrides)
s = Settings(top_n=top_n, discount_data_gap=d_gap, discount_eligibility=d_elig, min_fit=min_fit)
matches = match_all(vol, opps, tax, s)
top = shortlist(matches, s)
possible = [m for m in matches if m.status != "excluded"]


def badge(m) -> str:
    if m.status == "excluded":
        return ":red-background[❌ Not possible]"
    if m.fit_band == "weak":
        return ":gray-background[Possible, but not what they want]"
    if m.status == "confirmed":
        return ":green-background[✅ Strong fit]" if m.fit_band == "strong" else ":blue-background[👍 Good option]"
    return ":orange-background[❓ Strong fit, needs a check]" if m.fit_band == "strong" else \
        ":orange-background[❓ Option, needs a check]"


def where(m) -> str:
    mode_, d = m.opp.facts["mode"].value, m.opp.facts["distance_miles"].value
    if mode_ == "online":
        return "💻 Online"
    return f"📍 {d:g} mi" if d is not None else "📍 distance not recorded"


def plain(text: str) -> str:
    """Drop internal rule references from text shown on the page."""
    return text.replace(" (the record's claim, rule R5)", " (as the advert states)")


def when(m) -> str:
    return "🗓️ " + m.opp.when_where.split("·")[0].strip()


# ==================================================================== HEADER
st.title("🤝 Volunteer matching")
st.markdown("**Finds up to 3 volunteering roles that a person can actually do, and says why.**")

steps = st.columns(4)
for col, (icon, title, body) in zip(steps, [
    ("1️⃣", "Read", "Split what the volunteer says into **must-haves** and **nice-to-haves**."),
    ("2️⃣", "Filter", "Drop roles they **can't** do. Keep roles we **can't confirm yet**, flagged ❓."),
    ("3️⃣", "Rank", "Score how well each role matches what they **want**."),
    ("4️⃣", "Explain", "Give a reason, and say **what still needs checking**."),
]):
    with col.container(border=True):
        st.markdown(f"**{icon} {title}**  \n{body}")

st.caption("Legend: ✅ confirmed · ❓ not known yet (needs a check) · ❌ rules it out")
st.divider()

# ===================================================== STEP 1: THE VOLUNTEER
st.header("1️⃣ The volunteer")
st.info(f"💬 \"{vol.statement}\"")
if unread:
    st.warning("Couldn't understand (nothing was guessed): " + " / ".join(unread))

must, nice = st.columns(2)
with must:
    with st.container(border=True):
        st.markdown("#### 🔒 Must-haves")
        st.caption("Roles that break any of these are removed.")
        slots = vol.value("availability") or []
        days = sorted({sl.replace("Morning", "").replace("Afternoon", "").replace("Evening", "") for sl in slots},
                      key=lambda d: DAYS.index(d[:3]) if d[:3] in DAYS else 99)
        periods = sorted({p for sl in slots for p in ("morning", "afternoon", "evening") if sl.lower().endswith(p)})
        st.markdown(f"- 🗓️ **When:** {', '.join(d[:3] for d in days)} — {', '.join(periods)}")
        o = vol.value("online_ok")
        st.markdown(f"- 💻 **Online:** {'yes' if o else 'no' if o is False else 'not said (❓)'}")
        lim = vol.value("max_travel_miles")
        st.markdown(f"- 📍 **In person:** {'no' if vol.value('in_person_ok') is False else (f'up to {lim:g} miles' if lim else 'any distance')}")
        c = vol.value("safeguarding_clearance")
        st.markdown(f"- 🛡️ **DBS clearance:** {[k for k, v in clear_opts.items() if v == c][0].lower()}"
                    + (" (❓)" if c in ("held_validity_unknown", "not_stated") else ""))
with nice:
    with st.container(border=True):
        st.markdown("#### ⭐ Nice-to-haves")
        st.caption("Used to rank the roles that are left.")
        for p in vol.preferences:
            st.markdown(f"- **{tax.label(p.concept).capitalize()}** — importance {p.weight:.0%}")
            st.progress(min(p.weight, 1.0))
        if vol.assumptions:
            st.caption("Assumption: " + " ".join(a.split(": ", 1)[-1] for a in vol.assumptions))

# ======================================================== STEP 2: THE FUNNEL
st.header("2️⃣ From 7 roles to a shortlist")
f1, f2, f3, f4 = st.columns(4)
f1.metric("Roles available", len(matches))
f2.metric("Ruled out ❌", len(matches) - len(possible), help="Break a must-have")
f3.metric("Possible", len(possible), help="Pass every must-have, or can't be confirmed yet")
f4.metric("Recommended", len(top))

# ================================================= STEP 3: RECOMMENDATIONS
st.header("3️⃣ Recommended roles")
if not top:
    st.error("No role is both possible and a reasonable match. See below for why.")
elif not any(m.status == "confirmed" and m.fit_band == "strong" for m in top):
    st.warning("⚠️ None of these is both **confirmed** and a **strong fit**. The top result depends on a fact "
               "we don't have yet.")

cols = st.columns(max(len(top), 1))
for col, m in zip(cols, top):
    with col.container(border=True):
        st.markdown(f"#### #{m.rank} {m.opp.title}")
        st.markdown(badge(m))
        st.caption(f"{m.opp.involves}  \n{when(m)} · {where(m)}")
        st.markdown(f"**Match:** {m.fit:.0%}" + ("" if m.confidence == 1 else f" · **certainty:** {m.confidence:.0%}"))
        st.progress(min(m.score, 1.0), text=f"Overall score {m.score:.2f}")

        st.markdown("**Why it suits them**")
        for fp in m.fit_parts:
            mark = "✔️" if fp.score > 0 else "✖️"
            st.markdown(f"{mark} {fp.explanation}")

        if m.unknowns:
            st.markdown("**Still to confirm**")
            for c in m.unknowns:
                st.markdown(f"❓ {c.detail}")
        else:
            st.markdown("✅ **All must-haves confirmed**")

        with st.expander("All checks & coordinator actions"):
            for c in m.checks:
                st.markdown(f"{ICON[c.outcome]} {plain(c.detail)}")
            for t in coordinator_checks(m):
                st.markdown(f"🔎 {t}")

# ======================================================= STEP 4: NEXT STEPS
st.header("4️⃣ What to check next")
st.caption("Each unknown was tried as YES and as NO. The question whose answer changes the shortlist most comes first.")
qs = questions(vol, opps, tax, s)
if not qs:
    st.success("Nothing to check: no open question would change the shortlist.")
for i, q in enumerate(qs, 1):
    with st.container(border=True):
        st.markdown(f"**{i}. Ask the {q.ask_who}:** {q.question}")
        a, b = st.columns(2)
        a.markdown("If **yes** →  \n" + "  \n".join(f"{n}. {t}" for n, t in enumerate(q.if_yes, 1)) or "nothing")
        b.markdown("If **no** →  \n" + ("  \n".join(f"{n}. {t}" for n, t in enumerate(q.if_no, 1)) or "nothing"))

rel = relaxations(vol, opps, tax, s)
if rel:
    with st.expander("💡 Near misses: roles one limit away"):
        st.caption("For discussion only, not to push the volunteer.")
        for r in rel:
            st.markdown(f"- If they could **{r.change}** → **{r.opp_title}** would be *{r.resulting_label.lower()}*.")

# ======================================================= STEP 5: NOT PICKED
st.header("5️⃣ Why the other roles weren't picked")
for m in matches:
    if m in top:
        continue
    if m.status == "excluded":
        why = "; ".join(c.detail for c in m.failures)
    elif m.fit_band == "weak":
        why = "possible, but doesn't match anything they asked for"
    else:
        why = f"possible (ranked #{m.rank}), but scored lower: " + "; ".join(
            fp.explanation for fp in m.fit_parts) + "".join(f"; {ICON[c.outcome]} {c.detail}" for c in m.unknowns)
    st.markdown(f"{badge(m)} **{m.opp.title}** — {why}")

# ============================================================ STEP 6: DETAIL
st.header("6️⃣ Look closer")
tab1, tab2, tab3 = st.tabs(["📋 All roles at a glance", "⚖️ Compared with simple search", "🔍 How each record was read"])

with tab1:
    rows = []
    for m in matches:
        chk = {c.name: c.outcome for c in m.checks}
        rows.append({
            "Role": m.opp.title,
            "Result": {"excluded": "❌ Ruled out", "confirmed": "✅ Confirmed", "unconfirmed": "❓ Needs check"}[m.status],
            "Rank": f"#{m.rank}" if m.rank else "",
            "Time": ICON[chk["availability"]],
            "Place": ICON[chk["location"]],
            "Requirement": ICON[chk.get("safeguarding_clearance", chk.get("requirements", PASS))],
            "Match": f"{m.fit:.0%}",
            "Score": round(m.score, 2),
        })
    st.dataframe(rows, hide_index=True, width="stretch")
    st.caption("Time / Place / Requirement are the must-have checks. Match is how well it fits the nice-to-haves.")

with tab2:
    q = st.text_input("Keyword search query", DEFAULT_QUERY)
    c1, c2, c3 = st.columns(3)
    with c1.container(border=True):
        st.markdown("**This prototype**")
        for m in top:
            st.markdown(f"{m.rank}. {m.opp.title}  \n{badge(m)}")
    with c2.container(border=True):
        st.markdown("**Keyword search**")
        st.caption("Matches words only. Ignores must-haves.")
        for i, (t, _, h) in enumerate(keyword_search(opps, q), 1):
            st.markdown(f"{i}. {t}  \n:gray[matched: {h}]")
    with c3.container(border=True):
        st.markdown("**Filter by time & distance only**")
        st.caption("Ignores what they want and the DBS requirement. Drops unknown distances.")
        for i, (t, d) in enumerate(filter_only(opps, vol, False), 1):
            st.markdown(f"{i}. {t}  \n:gray[{d}]")

with tab3:
    st.caption("Each fact is labelled with where it came from: **record** (the advert says it), **normalised** "
               "(same fact, tidied), **derived** (worked out by a rule), **missing** (not in the advert).")
    for o in opps:
        with st.expander(o.title):
            st.markdown(f"*Advert:* {o.involves} · {o.when_where} · Requirement: {o.requirement_text}")
            for k, f in o.facts.items():
                st.markdown(f"- **{k}** = `{f.value}` — *{f.provenance}* ({f.source})")
