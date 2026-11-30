"""Intelligent brokering prototype: Gate -> Fit -> Rank -> Explain -> Clarify.

Standard library only, so it runs on any Python 3.9+ with no installs.
"""

from .engine import Settings, match_all, shortlist  # noqa: F401
from .data import load_opportunities, load_volunteer, load_taxonomy  # noqa: F401
