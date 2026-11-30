"""Core data types.

Every piece of information carries its provenance, so the system (and the panel)
can always tell what a record or volunteer actually said from what the system
inferred.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

# Three-valued outcome of a hard-constraint check (Kleene logic).
PASS = "PASS"
FAIL = "FAIL"
UNKNOWN = "UNKNOWN"

# Provenance labels.
RECORD = "record"          # the opportunity record says this, word for word
NORMALISED = "normalised"  # the record says this; only the format was changed (e.g. 'Wed' -> 'Wednesday')
VOLUNTEER = "volunteer"    # the volunteer said this
DERIVED = "derived"        # the system inferred this using a named rule
ASSUMED = "assumed"        # an interpretation choice that could be wrong; listed in the output
MISSING = "missing"        # the record does not contain this fact
OVERRIDE = "override"      # changed by whoever is running the prototype (to test 'what if')

# Kinds of uncertainty. They differ in how costly they are to resolve, which is
# why they are discounted differently when ranking.
DATA_GAP = "data_gap"        # a fact missing from the record; a coordinator can usually find it quickly
ELIGIBILITY = "eligibility"  # a check on the volunteer (e.g. DBS); may need a new application and take weeks


@dataclass
class Fact:
    name: str
    value: Any
    provenance: str
    source: str  # the quoted words, or the rule that produced the value

    def short(self) -> str:
        return f"{self.value!r} [{self.provenance}: {self.source}]"


@dataclass
class Opportunity:
    id: str
    title: str
    involves: str
    when_where: str
    requirement_text: str
    facts: Dict[str, Fact] = field(default_factory=dict)

    def fact(self, name: str) -> Optional[Fact]:
        return self.facts.get(name)


@dataclass
class Preference:
    concept: str
    weight: float
    quote: str


@dataclass
class Volunteer:
    id: str
    label: str
    statement: str
    facts: Dict[str, Fact]
    preferences: List[Preference]
    assumptions: List[str] = field(default_factory=list)

    def value(self, name: str, default: Any = None) -> Any:
        f = self.facts.get(name)
        return default if f is None else f.value


@dataclass
class Check:
    """Result of one hard constraint for one opportunity."""

    name: str              # e.g. "availability", "location", "safeguarding_clearance"
    outcome: str           # PASS / FAIL / UNKNOWN
    detail: str            # human-readable reason
    uncertainty: Optional[str] = None  # DATA_GAP or ELIGIBILITY when outcome is UNKNOWN
    relaxable: Optional[str] = None    # which volunteer input would have to change to turn a FAIL into a PASS


@dataclass
class FitPart:
    concept: str
    weight: float
    score: float
    explanation: str
    conflict: bool = False


@dataclass
class Match:
    opp: Opportunity
    checks: List[Check]
    fit_parts: List[FitPart]
    fit: float
    confidence: float
    score: float
    status: str        # "confirmed" | "unconfirmed" | "excluded"
    fit_band: str      # "strong" | "partial" | "weak"
    label: str
    rank: Optional[int] = None

    @property
    def unknowns(self) -> List[Check]:
        return [c for c in self.checks if c.outcome == UNKNOWN]

    @property
    def failures(self) -> List[Check]:
        return [c for c in self.checks if c.outcome == FAIL]
