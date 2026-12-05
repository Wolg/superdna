"""Tests specific to the Skyrim-styled sheet — schools, the Guardian Stone, rendering.

Mapping safety and shared scoring behaviour are covered for every theme in
tests/test_sheets.py.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

import skyrim_stats as sk  # noqa: E402
from generate_report import THEMES, VERSION, generate_report  # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
MARKERS = os.path.join(ROOT, "data", "markers")
TEMPLATE = THEMES["skyrim"]


def _results(findings):
    return {"meta": {"format": "myheritage", "called": 100, "no_calls": 1},
            "findings": findings, "not_covered": [], "gated_available": [],
            "origins": {}}


def _sheet(*, positive=(), negative=()):
    """A results/mapping pair that pushes the named skills up or down."""
    mapping, calls = {}, []
    for group, delta in ((positive, 1), (negative, -1)):
        for skill in group:
            for i in range(12):
                rsid = f"rs{skill}{i}"
                mapping[rsid] = {"stat": skill, "d": {"AA": delta}}
                calls.append({"rsid": rsid, "genotype": "AA", "gene": "G", "trait": "T"})
    return _results({"traits": calls}), mapping


class TestSchools(unittest.TestCase):
    def test_the_schools_cover_every_skill_exactly_once(self):
        listed = [s for school in sk.SCHOOL_ORDER for s in sk.SCHOOLS[school]]
        self.assertEqual(sorted(listed), sorted(set(sk.DERIVED) | set(sk.ROLLED)))
        self.assertEqual(len(listed), len(set(listed)), "a skill appears in two schools")

    def test_every_skill_has_a_display_label(self):
        for skill in set(sk.DERIVED) | set(sk.ROLLED):
            self.assertIn(skill, sk.LABELS)

    def test_every_school_has_a_stone(self):
        for school in sk.SCHOOL_ORDER:
            self.assertIn(school, sk.STONE)

    def test_each_school_contains_at_least_one_derived_skill(self):
        """A school of nothing but rolled skills could never earn its stone."""
        for school in sk.SCHOOL_ORDER:
            derived = [s for s in sk.SCHOOLS[school] if s in sk.DERIVED]
            self.assertTrue(derived, f"{school} has no derived skill")


class TestScale(unittest.TestCase):
    def test_skills_use_the_games_range(self):
        results, mapping = _sheet(positive=("alchemy",))
        out = sk.score(results, mapping, markers_dir=MARKERS)
        for skill in sk.DERIVED:
            value = out["stats"][skill]["value"]
            self.assertGreaterEqual(value, sk.FLOOR)
            self.assertLessEqual(value, sk.CEIL)

    def test_rolled_skills_stay_mid_range(self):
        """An invented number must not look like a standout in either direction."""
        out = sk.score(_results({}), {}, markers_dir=MARKERS)
        for skill in sk.ROLLED:
            entry = out["stats"][skill]
            self.assertEqual(entry["mode"], "rolled")
            self.assertGreaterEqual(entry["value"], 40)
            self.assertLess(entry["value"], 76)
            self.assertNotIn("markers", entry)

    def test_an_unmeasured_skill_sits_at_the_midpoint(self):
        out = sk.score(_results({}), {}, markers_dir=MARKERS)
        self.assertEqual(out["stats"]["alchemy"]["value"], sk.MID)
        self.assertEqual(out["stats"]["alchemy"]["signal"], 0)

    def test_consistent_signal_moves_a_skill_in_the_right_direction(self):
        results, mapping = _sheet(positive=("alchemy",), negative=("archery",))
        out = sk.score(results, mapping, markers_dir=MARKERS)
        self.assertGreater(out["stats"]["alchemy"]["value"], sk.MID)
        self.assertLess(out["stats"]["archery"]["value"], sk.MID)


class TestGuardianStone(unittest.TestCase):
    def test_the_stone_follows_the_strongest_school(self):
        results, mapping = _sheet(positive=("alchemy", "light_armor"),
                                  negative=("two_handed", "heavy_armor", "archery"))
        out = sk.score(results, mapping, markers_dir=MARKERS)
        self.assertEqual(out["stone"]["school"], "thief")
        self.assertEqual(out["stone"]["name"], "The Thief Stone")

    def test_the_stone_can_land_on_any_school(self):
        results, mapping = _sheet(positive=("two_handed", "heavy_armor", "archery"),
                                  negative=("alchemy", "light_armor"))
        out = sk.score(results, mapping, markers_dir=MARKERS)
        self.assertEqual(out["stone"]["school"], "warrior")

    def test_the_stone_never_names_a_rolled_skill(self):
        """A stone chosen by a dice roll would be a dice roll."""
        out = sk.score(_results({}), sk.load_mapping(), markers_dir=MARKERS)
        for skill in out["stone"]["skills"]:
            self.assertIn(skill, sk.DERIVED)
            self.assertNotIn(skill, sk.ROLLED)

    def test_the_stone_is_deterministic_on_a_tie(self):
        results, mapping = _sheet(positive=())
        first = sk.score(results, mapping, markers_dir=MARKERS)["stone"]
        second = sk.score(results, mapping, markers_dir=MARKERS)["stone"]
        self.assertEqual(first, second)

    def test_the_stone_is_computed_from_skills_not_ancestry(self):
        """Ancestry must never select the stone. Changing it must change nothing."""
        results, mapping = _sheet(positive=("alchemy",))
        plain = sk.score(results, mapping, markers_dir=MARKERS)["stone"]
        results["origins"] = {"admixture": {"proportions": {"EAS": 1.0}, "markers_used": 31},
                              "y_haplogroup": {"haplogroup": "O2", "chain": ["O2"]}}
        shifted = sk.score(results, mapping, markers_dir=MARKERS)["stone"]
        self.assertEqual(plain, shifted)


class TestTemplate(unittest.TestCase):
    def setUp(self):
        with open(TEMPLATE, encoding="utf-8") as f:
            self.html = f.read()
        # Prose in the template wraps across lines; compare against a flattened copy
        # so an assertion does not break the next time a paragraph is reflowed.
        self.flat = " ".join(self.html.split())

    def test_open_categories_exclude_everything_medical(self):
        block = self.html.split("const OPEN_CATEGORIES = [")[1].split("]")[0]
        for category in ("health", "pharmacogenomics", "carrier", "deep_health", "deep_pgx"):
            self.assertNotIn(f'"{category}"', block)

    def test_unrecognised_categories_fall_through_to_the_medical_tab(self):
        self.assertIn("OPEN_CATEGORIES.indexOf(c) < 0", self.html)

    def test_the_fixed_action_sentences_are_present_verbatim(self):
        self.assertIn("Show this result to whoever prescribes for you, "
                      "before the relevant drug is started.", self.html)

    def test_the_medical_section_starts_hidden(self):
        self.assertIn('<div id="med-root" hidden>', self.html)

    def test_no_playable_race_is_named_anywhere(self):
        """Ancestry is reported, never translated into a fantasy race."""
        for race in ("Nord", "Redguard", "Breton", "Imperial", "Dunmer", "Altmer",
                     "Bosmer", "Orsimer", "Khajiit", "Argonian"):
            self.assertNotIn(race, self.html)

    def test_the_bloodline_tab_says_no_race_is_assigned(self):
        self.assertIn("no race, house or province is assigned from it", self.flat)


class TestRendering(unittest.TestCase):
    RESULTS = {
        "meta": {"format": "myheritage", "called": 12345, "no_calls": 10,
                 "has_y": True, "has_mt": False, "sex_inference": "male"},
        "findings": {
            "traits": [{"rsid": "rs12913832", "chrom": "15", "pos": 1, "gene": "HERC2",
                        "trait": "Eye color", "stakes": "low", "genotype": "GG",
                        "summary": "A summary with <angle brackets>", "effect": "notable",
                        "citations": [{"label": "PMID 1", "url": "https://example.org"}]}],
            "pharmacogenomics": [{"rsid": "rs4244285", "chrom": "10", "pos": 2,
                                  "gene": "CYP2C19*2", "trait": "CYP2C19", "stakes": "moderate",
                                  "genotype": "AG", "summary": "Reduced function",
                                  "effect": "notable", "action": "prescriber"}],
        },
        "not_covered": ["rs999"],
        "gated_available": ["alzheimers"],
        "origins": {
            "y_haplogroup": {"haplogroup": "R1a", "marker": "M198", "story": "steppe",
                             "chain": ["R1a"], "support": [], "conflicts": [],
                             "ancestral_confirmed": [], "confidence": "high"},
            "mt_haplogroup": {"haplogroup": None, "reason": "no mitochondrial markers"},
            "admixture": {"proportions": {"EUR": 1.0}, "markers_used": 31, "note": "n"},
        },
    }

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.out = os.path.join(self.tmp, "skyrim.html")
        self.stats = sk.score(self.RESULTS, sk.load_mapping(), markers_dir=MARKERS)

    def _render(self, narrative=None):
        generate_report(self.RESULTS, narrative, self.out,
                        template_path=TEMPLATE, stats=self.stats)
        with open(self.out, encoding="utf-8") as f:
            return f.read()

    def test_no_placeholders_remain(self):
        html = self._render()
        for placeholder in ("__RESULTS_JSON__", "__NARRATIVE_JSON__", "__STATS_JSON__",
                            "__GENERATED__", "__VERSION__"):
            self.assertNotIn(placeholder, html)

    def test_skills_and_stone_are_injected(self):
        html = self._render()
        self.assertIn('"alchemy"', html)
        self.assertIn('"stone"', html)

    def test_page_is_self_contained(self):
        html = self._render()
        for marker in ("http-equiv", 'src="http', 'href="http://', "@import", "fonts.googleapis"):
            self.assertNotIn(marker, html)

    def test_provenance_states_the_page_is_not_a_clinical_result(self):
        html = self._render()
        self.assertIn("Not a clinical laboratory result", html)
        self.assertIn("CLIA", html)
        self.assertIn(VERSION, html)

    def test_the_page_disclaims_the_scores_it_prints(self):
        self.assertIn("game device", self._render())

    def test_script_closing_sequences_escaped(self):
        html = self._render({"title": "A </script> hostile title"})
        self.assertNotIn("A </script> hostile title", html)
        self.assertIn("<\\/script>", html)

    def test_cli_generates_a_skyrim_sheet(self):
        import contextlib
        import io
        from generate_report import main
        results_path = os.path.join(self.tmp, "results.json")
        with open(results_path, "w", encoding="utf-8") as f:
            json.dump(self.RESULTS, f)
        with contextlib.redirect_stdout(io.StringIO()):
            main([results_path, "--theme", "skyrim", "--out", self.out])
        with open(self.out, encoding="utf-8") as f:
            html = f.read()
        self.assertIn('"alchemy"', html)
        self.assertNotIn("__STATS_JSON__", html)


if __name__ == "__main__":
    unittest.main()
