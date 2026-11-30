"""Concept graph used to match different wordings of similar activities.

Matching works on concepts, not words. A preference for 'digital support' matches
a role that mentions 'online forms' because the graph says online forms is a kind
of digital support. The path through the graph is returned as the explanation.
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

# Scores for how a preferred concept relates to a concept found in a role.
EXACT = 1.0          # the same concept
NARROWER = 1.0       # the role's concept is a kind of what the volunteer wants
BROADER = 0.7        # the role is more general than what the volunteer wants
SIBLING = 0.5        # both are kinds of the same (non-trivial) parent


def normalise(text: str) -> str:
    text = text.lower().replace("-", " ").replace("’", "'")
    return re.sub(r"\s+", " ", text).strip()


class Taxonomy:
    def __init__(self, concepts: Dict[str, dict]):
        self.concepts = concepts
        # Longest phrases first, so 'online forms' wins over 'forms'.
        self._phrases: List[Tuple[str, str, str]] = sorted(
            (
                (normalise(p), cid, c["facet"])
                for cid, c in concepts.items()
                for p in c.get("phrases", [])
            ),
            key=lambda t: -len(t[0]),
        )

    def label(self, cid: str) -> str:
        return self.concepts.get(cid, {}).get("label", cid)

    def facet(self, cid: str) -> str:
        return self.concepts[cid]["facet"]

    # ---------------------------------------------------------------- finding
    def find(self, text: str) -> List[Tuple[str, str]]:
        """Return (concept_id, matched_phrase) pairs found in the text.

        Within one facet a span of text is used once (longest phrase wins).
        Different facets may share words: 'lead a group session' is both a
        format (group) and an activity (facilitation).
        """
        norm = normalise(text)
        used: Dict[str, List[Tuple[int, int]]] = {}
        found: List[Tuple[str, str]] = []
        for phrase, cid, facet in self._phrases:
            for m in re.finditer(r"(?<![\w])" + re.escape(phrase) + r"(?![\w])", norm):
                spans = used.setdefault(facet, [])
                if any(m.start() < e and s < m.end() for s, e in spans):
                    continue
                spans.append((m.start(), m.end()))
                if all(cid != c for c, _ in found):
                    found.append((cid, phrase))
        return found

    # -------------------------------------------------------------- structure
    def parents(self, cid: str) -> List[str]:
        return list(self.concepts.get(cid, {}).get("broader", []))

    def ancestors(self, cid: str) -> List[str]:
        out, todo = [], self.parents(cid)
        while todo:
            p = todo.pop(0)
            if p not in out:
                out.append(p)
                todo.extend(self.parents(p))
        return out

    def disjoint(self, a: str, b: str) -> bool:
        return b in self.concepts.get(a, {}).get("disjoint", []) or a in self.concepts.get(b, {}).get("disjoint", [])

    def relate(self, wanted: str, offered: str) -> Tuple[float, str, bool]:
        """How well an offered concept satisfies a wanted concept.

        Returns (score, explanation, conflict).
        """
        lw, lo = self.label(wanted), self.label(offered)
        if wanted == offered:
            return EXACT, f"{lo}", False
        if self.disjoint(wanted, offered):
            return 0.0, f"{lo}, not {lw}", True
        if wanted in self.ancestors(offered):
            return NARROWER, f"{lo} is a kind of {lw}", False
        if offered in self.ancestors(wanted):
            return BROADER, f"{lo} is broader than {lw}", False
        shared = set(self.parents(wanted)) & set(self.parents(offered))
        if shared:
            return SIBLING, f"{lo} and {lw} are both {self.label(sorted(shared)[0])}", False
        return 0.0, "", False

    def best_relation(self, wanted: str, offered: List[str]) -> Tuple[float, str, bool, Optional[str]]:
        """Best match of a wanted concept against all concepts a role offers (same facet only)."""
        facet = self.facet(wanted)
        best = (0.0, "", False, None)
        conflict_hit = None
        for o in offered:
            if o not in self.concepts or self.facet(o) != facet:
                continue
            score, why, conflict = self.relate(wanted, o)
            if conflict:
                conflict_hit = (0.0, why, True, o)
            elif score > best[0]:
                best = (score, why, False, o)
        if best[0] == 0.0 and conflict_hit:
            return conflict_hit
        return best
