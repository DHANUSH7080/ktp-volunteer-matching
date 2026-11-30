# Intelligent brokering prototype: TeamKinetic × NTU KTP pre-interview exercise

A small, inspectable matching service that takes a volunteer's input and returns up to three roles, in order, each with a reason. Its logic runs in five stages:

**Gate** (hard limits: PASS / FAIL / UNKNOWN) → **Fit** (preferences, via a concept graph) → **Rank** (fit × confidence) → **Explain** (for the volunteer and the coordinator) → **Clarify** (which question would change the shortlist most).

The core uses **only the Python standard library** (Python 3.9+). You don't need an account, a payment, an API key or any installs.

## Quick start

**See the dashboard (easiest):**
- **Online, nothing to install:** **https://ktp-volunteer-matching.streamlit.app/** (if it has been idle, click "Yes, get this app back up" and wait about 30 seconds)
- **On your computer:** double-click `run_dashboard.bat` (Windows) or run `sh run_dashboard.sh` (macOS/Linux). It installs Streamlit once if needed, then opens the page in your browser. Use the sidebar to switch between Case A and Case B or change any input.

**Command line (no installs, Python 3.9+):**

```bash
python run.py                      # both cases, then what changed from A to B
python -m unittest -v              # 20 tests: expected results, metamorphic tests, safety properties
```

## Run both cases and change the input

| What | Command |
|---|---|
| Case A only / Case B only | `python run.py --case A` · `python run.py --case B` |
| Every check and derived fact | `python run.py --case A --trace` |
| Compare with keyword search and filter-only | `python run.py --case B --compare` |
| Change the travel limit | `python run.py --case B --max-miles 5` (or `none`) |
| Online yes/no, in person yes/no | `python run.py --case A --online no` · `--in-person no` |
| Change availability | `python run.py --case A --availability "Thursday evening"` |
| Change clearance status | `python run.py --case A --clearance verified` (`held_validity_unknown`, `none`, `not_stated`) |
| Change preference weights | `python run.py --case A --weight one_to_one=0.3 --weight digital_support=0.7` |
| Change a record fact ("what if the distance were recorded?") | `python run.py --case B --set form_filling_volunteer.distance_miles=2` |
| Your own words instead of a case | `python run.py --text "I'd like to help one to one with reading. I can only do Thursday evenings. I can't travel more than 2 miles."` |
| Where the ranking depends on a chosen number | `python run.py --sensitivity` |
| Wording test on new phrasings | `python run.py --paraphrases` |
| Machine-readable output | add `--json` |

You can also edit the inputs directly: `data/cases.json` (volunteer), `data/opportunities.json` (records, verbatim from the pack) and `data/taxonomy.json` (concept graph).

**Web dashboard** (same engine): `run_dashboard.bat` / `run_dashboard.sh`, or `pip install -r requirements.txt` then `streamlit run app.py`.

Saved outputs are in `results/`.

## Where to look in the code

| File | What it does |
|---|---|
| `broker/interpret.py` | Turns record text into facts, each tagged *record / normalised / derived / missing*. Rules R1–R9 are listed at the top. |
| `broker/engine.py` | The matching logic: `gate()` (three-valued hard checks), `fit()`, `evaluate()` (status, label, score). Settings are at the top. |
| `broker/taxonomy.py` | Concept graph matching ("online forms *is a kind of* digital support"). |
| `broker/explain.py` | The volunteer sentence and the coordinator checklist, built only from the checks. |
| `broker/clarify.py` | Best next question (simulates each unknown as PASS and as FAIL) and near-miss relaxations. |
| `broker/baselines.py` | Keyword search and filter-only, for comparison. |
| `broker/intake.py` | Rule-based reader for free text: separates hard limits from preferences and keeps the quoted words. |
| `tests/test_matching.py` | All tests. |
| `data/expected.json` | Expected shortlists, **written before the engine was run**. |

## Optional extras (not needed for assessment)

- `extras/llm_intake.py`: a language model reads free text into the same profile. Every value must quote words that appear verbatim in the input, or it is rejected. The model never ranks. It needs `pip install anthropic` and an API key, and has **not** been run with a live key; only its grounding check was tested offline.
- `extras/mcp_server.py`: exposes the matcher as a tool a conversational assistant can call (Model Context Protocol). The conversation gathers needs; the matching stays here. It needs `pip install mcp`.

## Alignment with the ODI volunteering data standard (not an implementation)

| Here | Standard (Volunteering and Social Action Ontology) |
|---|---|
| `slots` such as `WednesdayEvening` | Session `time` (day × period slots) |
| `mode = online` | Role `allowsRemoteParticipation` |
| `requirements = [safeguarding_clearance]` | Role `requirement` (DBS check value in the Requirement taxonomy) |
| concept tags | Role `skill` (Skill taxonomy / ESCO) |
| `distance_miles` | computed from Location `latitude`/`longitude` in a real system |
