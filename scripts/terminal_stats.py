"""Attribute scoring for the terminal report.

Four attributes are derived from the user's genotypes; three have no honest genetic
basis and are rolled from a hash of the results instead. The split is visible in the
report: a derived attribute shows its markers, a rolled one says it was rolled.

The rules about what may score at all live in sheets.py and are shared with every
other themed sheet.
"""
import os

import sheets
from sheets import (EXCLUDED_CATEGORIES, MARKERS_DIR, PRIOR,  # noqa: F401  (re-exported)
                    SCORED_CATEGORIES)

DERIVED = ("strength", "perception", "endurance", "agility")
ROLLED = ("charisma", "intelligence", "luck")
STAT_ORDER = ("strength", "perception", "endurance", "charisma",
              "intelligence", "agility", "luck")

MAPPING_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                            "data", "terminal_stats.json")


def load_mapping(path=MAPPING_PATH):
    return sheets.load_json(path)


def score(results, mapping, markers_dir=MARKERS_DIR):
    """Compute attributes and their receipts from an analyze.py results dict."""
    raw, receipts = sheets.tally(results, mapping, DERIVED, markers_dir=markers_dir)

    stats = {}
    for name in DERIVED:
        entry = raw[name]
        # Reaching either end of 1-10 takes many markers agreeing; no signal at all,
        # or signal that cancels out, sits exactly on the midpoint.
        value = max(1, min(10, 5 + sheets.round_half_away(5 * entry["offset"])))
        stats[name] = {"value": value, "mode": "derived",
                       "markers": entry["markers"], "signal": entry["signal"]}

    rolls = sheets.roll_ints(sheets.scored_findings(results, markers_dir), ROLLED)
    for name, chunk in rolls.items():
        stats[name] = {"value": 3 + chunk % 6, "mode": "rolled"}

    return {"order": list(STAT_ORDER), "stats": stats, "receipts": receipts}
