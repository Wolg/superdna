"""Skill scoring for the Skyrim-styled report.

Seven skills are derived from the user's genotypes and three are rolled, on the
game's 15-100 scale. Skills are grouped into the three schools the game uses, and
the Guardian Stone is chosen from the derived skills only — never from ancestry.
Which markers feed which skill is an arbitrary convention chosen to make a game
work, and the report says so.

The rules about what may score at all live in sheets.py.
"""
import os

import sheets
from sheets import (EXCLUDED_CATEGORIES, MARKERS_DIR, PRIOR,  # noqa: F401  (re-exported)
                    SCORED_CATEGORIES)

DERIVED = ("two_handed", "heavy_armor", "archery", "restoration", "alteration",
           "alchemy", "light_armor")
ROLLED = ("illusion", "enchanting", "speech")

# The game's own grouping, so a player recognises the sheet.
SCHOOLS = {
    "warrior": ("two_handed", "heavy_armor", "archery"),
    "mage": ("restoration", "alteration", "illusion", "enchanting"),
    "thief": ("alchemy", "light_armor", "speech"),
}
SCHOOL_ORDER = ("warrior", "mage", "thief")
STONE = {"warrior": "The Warrior Stone", "mage": "The Mage Stone",
         "thief": "The Thief Stone"}

LABELS = {
    "two_handed": "Two-Handed", "heavy_armor": "Heavy Armor", "archery": "Archery",
    "restoration": "Restoration", "alteration": "Alteration", "alchemy": "Alchemy",
    "light_armor": "Light Armor", "illusion": "Illusion", "enchanting": "Enchanting",
    "speech": "Speech",
}

# Skyrim skills run 15-100. Everything sits at MID until markers say otherwise.
FLOOR, CEIL, MID = 15, 100, 57
SPAN = 43

MAPPING_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                            "data", "skyrim_skills.json")


def load_mapping(path=MAPPING_PATH):
    return sheets.load_json(path)


def _stone(stats):
    """The Guardian Stone, chosen by the strongest school.

    Rolled skills are excluded: a stone picked by a dice roll would be a dice roll.
    Ties break on SCHOOL_ORDER so the result is deterministic.
    """
    best, best_avg = None, None
    for school in SCHOOL_ORDER:
        derived = [stats[s]["value"] for s in SCHOOLS[school]
                   if stats[s]["mode"] == "derived"]
        if not derived:
            continue
        avg = sum(derived) / len(derived)
        if best_avg is None or avg > best_avg:
            best, best_avg = school, avg
    if best is None:
        return None
    return {"school": best, "name": STONE[best],
            "skills": [s for s in SCHOOLS[best] if stats[s]["mode"] == "derived"]}


def score(results, mapping, markers_dir=MARKERS_DIR):
    """Compute skills, receipts and the Guardian Stone from a results dict."""
    raw, receipts = sheets.tally(results, mapping, DERIVED, markers_dir=markers_dir)

    stats = {}
    for name in DERIVED:
        entry = raw[name]
        value = max(FLOOR, min(CEIL, MID + sheets.round_half_away(SPAN * entry["offset"])))
        stats[name] = {"value": value, "mode": "derived", "label": LABELS[name],
                       "markers": entry["markers"], "signal": entry["signal"]}

    # Rolled skills stay mid-range: an invented number should not look like a
    # standout result in either direction.
    rolls = sheets.roll_ints(sheets.scored_findings(results, markers_dir), ROLLED)
    for name, chunk in rolls.items():
        stats[name] = {"value": 40 + chunk % 36, "mode": "rolled", "label": LABELS[name]}

    return {"schools": [{"name": s, "skills": list(SCHOOLS[s])} for s in SCHOOL_ORDER],
            "order": [s for school in SCHOOL_ORDER for s in SCHOOLS[school]],
            "stats": stats, "receipts": receipts, "stone": _stone(stats),
            "scale": {"floor": FLOOR, "ceil": CEIL}}
