"""Guards on the curated text itself.

Summaries describe what a genotype is associated with. The next step, where there is
one, is the report's fixed action sentence, so a summary must never tell the reader
what to take, avoid or change, and never suggest a dose or a substitute.
"""
import glob
import json
import os
import re
import unittest

MARKERS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "markers")

PRESCRIPTIVE = re.compile(
    r"\b(should|avoid|never start|reason to|worth (testing|mentioning|discussing before)"
    r"|lower dose|higher dose|dose reduction|doses? (usually|need|can be|are)"
    r"|other (statins|drugs|doses) (are )?available|switch to|take (a|an|more|less)"
    r"|intake matters)\b",
    re.I)
WEAK = re.compile(r"weak|contested", re.I)
# Outcome words that need a hedge ("associated", "some studies", ...) on weak evidence.
OUTCOME = re.compile(r"\b(better|edge|advantage|superior|more prone|less prone)\b", re.I)
HEDGE = re.compile(r"associat|some (studies|cohorts)|reported|linked|small|inconsistent", re.I)


def _summaries():
    for path in sorted(glob.glob(os.path.join(MARKERS, "*.json"))):
        with open(path, encoding="utf-8") as f:
            for marker in json.load(f):
                for genotype, interp in marker.get("genotypes", {}).items():
                    yield (os.path.basename(path), marker, genotype, interp.get("summary", ""))


class TestMarkerWording(unittest.TestCase):
    def test_no_summary_prescribes_a_dose_substitute_or_lifestyle_change(self):
        offenders = [f"{f} {m.get('gene')} {g}: {s}" for f, m, g, s in _summaries()
                     if PRESCRIPTIVE.search(s)]
        self.assertEqual(offenders, [])

    def test_weak_evidence_outcomes_are_hedged(self):
        offenders = [f"{f} {m.get('gene')} {g}: {s}" for f, m, g, s in _summaries()
                     if WEAK.search(m.get("trait", "")) and OUTCOME.search(s)
                     and not HEDGE.search(s)]
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
