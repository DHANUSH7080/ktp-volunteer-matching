"""Tests. Run with:  python -m unittest -v

Three kinds:
  1. Expected results, written before the engine existed (data/expected.json).
  2. Metamorphic tests: change one input and check the result moves the way it
     logically must (we cannot know the 'right' ranking, but we can know how it
     must change).
  3. Safety properties checked over many generated volunteers: a role that fails
     a hard constraint is never recommended; an unknown is never shown as confirmed.
"""

import itertools
import json
import unittest

from broker.data import DATA, load_opportunities, load_taxonomy, load_volunteer, volunteer_from_raw, load_case_raw
from broker.engine import Settings, match_all, shortlist
from broker.intake import parse_statement
from broker.model import FAIL, UNKNOWN

TAX = load_taxonomy()
OPPS = load_opportunities(TAX)
S = Settings()


def run(case="A", changes=None, overrides=None, settings=S):
    opps = load_opportunities(TAX, overrides) if overrides else OPPS
    return match_all(load_volunteer(case, changes), opps, TAX, settings)


def by_id(matches):
    return {m.opp.id: m for m in matches}


def top_ids(matches):
    return [m.opp.id for m in shortlist(matches, S)]


class ExpectedResults(unittest.TestCase):
    expected = json.loads((DATA / "expected.json").read_text(encoding="utf-8"))

    def check_case(self, case):
        exp = self.expected[case]
        ms = run(case)
        top = shortlist(ms, S)
        self.assertEqual([m.opp.id for m in top], [e["id"] for e in exp["shortlist"]])
        self.assertEqual([m.status for m in top], [e["status"] for e in exp["shortlist"]])
        excluded = sorted(m.opp.id for m in ms if m.status == "excluded")
        self.assertEqual(excluded, sorted(exp["excluded"]))

    def test_case_a(self):
        self.check_case("A")

    def test_case_b(self):
        self.check_case("B")
        top = shortlist(run("B"), S)
        self.assertFalse(any(m.status == "confirmed" and m.fit_band == "strong" for m in top))


class DifferentWording(unittest.TestCase):
    def test_digital_support_found_without_the_word_digital(self):
        m = by_id(run("A"))["form_filling_volunteer"]
        part = next(p for p in m.fit_parts if p.concept == "digital_support")
        self.assertEqual(part.score, 1.0)
        self.assertIn("online forms", part.explanation)

    def test_individually_means_one_to_one(self):
        for oid in ("digital_access_buddy", "form_filling_volunteer", "conversation_partner"):
            part = next(p for p in by_id(run("A"))[oid].fit_parts if p.concept == "one_to_one")
            self.assertEqual(part.score, 1.0, oid)

    def test_group_conflicts_with_one_to_one(self):
        part = next(p for p in by_id(run("A"))["digital_skills_facilitator"].fit_parts if p.concept == "one_to_one")
        self.assertTrue(part.conflict)


class MissingFacts(unittest.TestCase):
    def test_missing_distance_is_unknown_not_pass_or_fail(self):
        m = by_id(run("B"))["form_filling_volunteer"]
        loc = next(c for c in m.checks if c.name == "location")
        self.assertEqual(loc.outcome, UNKNOWN)
        self.assertEqual(m.status, "unconfirmed")

    def test_unclear_clearance_is_unknown(self):
        m = by_id(run("A"))["youth_reading_mentor"]
        self.assertEqual(next(c for c in m.checks if c.name == "safeguarding_clearance").outcome, UNKNOWN)

    def test_none_listed_is_kept_as_the_records_claim(self):
        f = next(o for o in OPPS if o.id == "digital_access_buddy").facts["requirements"]
        self.assertEqual(f.value, [])
        self.assertEqual(f.provenance, "record")


class Metamorphic(unittest.TestCase):
    def test_removing_online_never_adds_a_role(self):
        a = {m.opp.id for m in run("A") if m.status != "excluded"}
        b = {m.opp.id for m in run("B") if m.status != "excluded"}
        self.assertTrue(b <= a)
        self.assertEqual(a - b, {"digital_access_buddy"})

    def test_removing_online_leaves_in_person_scores_unchanged(self):
        a, b = by_id(run("A")), by_id(run("B"))
        for oid, m in b.items():
            if m.opp.facts["mode"].value == "in_person":
                self.assertEqual(m.score, a[oid].score, oid)

    def test_longer_travel_admits_conversation_partner(self):
        self.assertEqual(by_id(run("B"))["conversation_partner"].status, "excluded")
        self.assertNotEqual(by_id(run("B", {"max_travel_miles": 5}))["conversation_partner"].status, "excluded")

    def test_recorded_distance_resolves_form_filling(self):
        near = by_id(run("B", overrides={"form_filling_volunteer": {"distance_miles": 2.0}}))["form_filling_volunteer"]
        far = by_id(run("B", overrides={"form_filling_volunteer": {"distance_miles": 4.0}}))["form_filling_volunteer"]
        self.assertEqual((near.status, near.label, near.rank), ("confirmed", "Strong fit", 1))
        self.assertEqual(far.status, "excluded")

    def test_verified_clearance_promotes_reading_mentor(self):
        m = by_id(run("A", {"safeguarding_clearance": "verified"}))["youth_reading_mentor"]
        self.assertEqual(m.status, "confirmed")

    def test_no_clearance_excludes_reading_mentor(self):
        self.assertEqual(by_id(run("A", {"safeguarding_clearance": "none"}))["youth_reading_mentor"].status, "excluded")

    def test_weekend_only_volunteer_gets_nothing(self):
        self.assertEqual(top_ids(run("A", {"availability": "weekends"})), [])

    def test_same_input_same_output(self):
        self.assertEqual(top_ids(run("A")), top_ids(run("A")))


class SafetyProperties(unittest.TestCase):
    """Generate many volunteers and check rules that must always hold."""

    def test_over_many_profiles(self):
        grid = itertools.product(
            [True, False, None],                         # online_ok
            [True, False],                               # in_person_ok
            [None, 0.5, 1, 2, 3, 5, 10],                 # max_travel_miles
            ["weekday evenings", "weekends", "Thursday evening", "Tuesday daytime", "any"],
            ["verified", "held_validity_unknown", "none", "not_stated"],
        )
        n = 0
        for online, inperson, miles, avail, clear in grid:
            changes = {"online_ok": online, "in_person_ok": inperson, "max_travel_miles": miles,
                       "availability": avail, "safeguarding_clearance": clear}
            ms = run("A", changes)
            for m in shortlist(ms, S):
                self.assertFalse(any(c.outcome == FAIL for c in m.checks), (changes, m.opp.id))
            for m in ms:
                if any(c.outcome == UNKNOWN for c in m.checks):
                    self.assertNotEqual(m.status, "confirmed", (changes, m.opp.id))
            self.assertLessEqual(len(shortlist(ms, S)), S.top_n)
            n += 1
        self.assertEqual(n, 3 * 2 * 7 * 5 * 4)


class Intake(unittest.TestCase):
    def test_free_text_reads_case_a_like_the_structured_input(self):
        raw = load_case_raw("A")
        parsed, unread = parse_statement(raw["statement"], TAX)
        self.assertEqual(unread, [])
        for key in ("online_ok", "max_travel_miles", "safeguarding_clearance"):
            self.assertEqual(parsed[key]["value"], raw[key]["value"], key)
        self.assertEqual({p["concept"]: p["weight"] for p in parsed["preferences"]},
                         {p["concept"]: p["weight"] for p in raw["preferences"]})
        v1, v2 = volunteer_from_raw(parsed), load_volunteer("A")
        self.assertEqual(top_ids(match_all(v1, OPPS, TAX, S)), top_ids(match_all(v2, OPPS, TAX, S)))

    def test_requirement_vs_preference_cues(self):
        parsed, _ = parse_statement("I can no longer volunteer online. I'd like to help one to one.", TAX)
        self.assertIs(parsed["online_ok"]["value"], False)
        self.assertEqual(parsed["preferences"][0]["concept"], "one_to_one")

    def test_unreadable_sentence_is_reported_not_guessed(self):
        _, unread = parse_statement("I love dogs.", TAX)
        self.assertEqual(unread, ["I love dogs."])


if __name__ == "__main__":
    unittest.main()
