"""Tests for the terminal report — stat scoring, the marker mapping, and rendering.

The safety tests come first because they are the reason this feature is allowed to
exist: nothing medical may ever be turned into a game score.
"""
import glob
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

import sheets  # noqa: E402
import terminal_stats as ts  # noqa: E402
from generate_report import THEMES, VERSION, generate_report  # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
MARKERS = os.path.join(ROOT, "data", "markers")
TEMPLATE = THEMES["terminal"]


def _marker_index():
    """rsid -> (category, set-of-genotype-keys) across the whole curated panel."""
    index = {}
    for path in sorted(glob.glob(os.path.join(MARKERS, "*.json"))):
        category = os.path.basename(path)[:-5]
        with open(path, encoding="utf-8") as f:
            for marker in json.load(f):
                if "rsid" in marker:
                    index[marker["rsid"]] = (category, set(marker.get("genotypes", {})))
    return index


def _results(findings, **meta):
    base = {"format": "myheritage", "called": 100, "no_calls": 1,
            "has_y": False, "has_mt": False, "sex_inference": "unknown"}
    base.update(meta)
    return {"meta": base, "findings": findings, "not_covered": [], "gated_available": [],
            "origins": {"y_haplogroup": {"haplogroup": None, "reason": "n/a"},
                        "mt_haplogroup": {"haplogroup": None, "reason": "n/a"},
                        "admixture": {"proportions": {}, "markers_used": 0, "note": ""}}}


class TestMappingSafety(unittest.TestCase):
    """The mapping file must never reach into medical territory."""

    def setUp(self):
        self.mapping = ts.load_mapping()
        self.index = _marker_index()

    def test_no_excluded_category_is_mapped(self):
        offenders = [rsid for rsid in self.mapping
                     if self.index.get(rsid, ("", set()))[0] in ts.EXCLUDED_CATEGORIES]
        self.assertEqual(offenders, [], f"medical/psychology markers mapped: {offenders}")

    def test_every_mapped_rsid_exists_in_the_panel(self):
        unknown = sorted(set(self.mapping) - set(self.index))
        self.assertEqual(unknown, [], f"mapped rsids absent from data/markers: {unknown}")

    def test_genotype_keys_match_the_marker_definitions(self):
        for rsid, entry in self.mapping.items():
            declared = self.index[rsid][1]
            self.assertEqual(set(entry["d"]), declared,
                             f"{rsid} delta keys do not match its marker genotypes")

    def test_every_stat_assignment_is_a_derived_stat(self):
        for rsid, entry in self.mapping.items():
            self.assertIn(entry["stat"], ts.DERIVED, f"{rsid} maps to a non-derived stat")

    def test_every_scoreable_marker_is_mapped(self):
        """A marker with no home scores nothing and vanishes from the receipts."""
        excluded = sheets.excluded_rsids(MARKERS)
        scoreable = {r for r, (c, _) in self.index.items()
                     if c in ts.SCORED_CATEGORIES and r not in excluded}
        self.assertEqual(sorted(scoreable - set(self.mapping)), [])

    def test_scored_and_excluded_categories_do_not_overlap(self):
        self.assertEqual(set(ts.SCORED_CATEGORIES) & set(ts.EXCLUDED_CATEGORIES), set())


class TestScoringSafety(unittest.TestCase):
    """Even a mis-written mapping must not be able to score a medical finding."""

    MAP = {"rsX": {"stat": "strength", "d": {"AA": 1}}}

    def test_excluded_category_findings_never_contribute(self):
        results = _results({"health": [{"rsid": "rsX", "genotype": "AA", "gene": "G",
                                        "trait": "T", "effect": "notable"}]})
        out = ts.score(results, self.MAP, markers_dir=MARKERS)
        self.assertEqual(out["stats"]["strength"]["markers"], 0)
        self.assertEqual(out["stats"]["strength"]["value"], 5)

    def test_psychology_findings_never_contribute(self):
        results = _results({"psychology": [{"rsid": "rsX", "genotype": "AA", "gene": "G",
                                            "trait": "T", "effect": "notable"}]})
        out = ts.score(results, self.MAP, markers_dir=MARKERS)
        self.assertEqual(out["stats"]["strength"]["markers"], 0)

    def test_a_finding_carrying_an_action_never_contributes(self):
        results = _results({"traits": [{"rsid": "rsX", "genotype": "AA", "gene": "G",
                                        "trait": "T", "effect": "notable",
                                        "action": "prescriber"}]})
        out = ts.score(results, self.MAP, markers_dir=MARKERS)
        self.assertEqual(out["stats"]["strength"]["markers"], 0)


class TestScoring(unittest.TestCase):
    def _synthetic(self, n, delta):
        mapping = {f"rs{i}": {"stat": "agility", "d": {"AA": delta}} for i in range(n)}
        findings = {"traits": [{"rsid": f"rs{i}", "genotype": "AA", "gene": "G",
                                "trait": "T", "effect": "typical"} for i in range(n)]}
        return ts.score(_results(findings), mapping, markers_dir=MARKERS)

    def test_a_large_consistently_positive_pool_reaches_the_top(self):
        self.assertEqual(self._synthetic(40, 1)["stats"]["agility"]["value"], 10)

    def test_a_large_consistently_negative_pool_reaches_the_bottom(self):
        self.assertEqual(self._synthetic(40, -1)["stats"]["agility"]["value"], 1)

    def test_a_thin_pool_stays_near_the_middle(self):
        """Two markers agreeing is not a verdict, and must not read as one."""
        value = self._synthetic(2, 1)["stats"]["agility"]["value"]
        self.assertLessEqual(value, 8)
        self.assertGreater(value, 5)

    def test_no_signal_scores_the_midpoint(self):
        out = self._synthetic(6, 0)
        self.assertEqual(out["stats"]["agility"]["value"], 5)
        self.assertEqual(out["stats"]["agility"]["signal"], 0)

    def test_uncovered_markers_shrink_the_pool_rather_than_scoring_zero(self):
        mapping = {"rsA": {"stat": "agility", "d": {"AA": 1}},
                   "rsB": {"stat": "agility", "d": {"AA": 1}}}
        findings = {"traits": [{"rsid": "rsA", "genotype": "AA", "gene": "G",
                                "trait": "T", "effect": "typical"}]}
        out = ts.score(_results(findings), mapping, markers_dir=MARKERS)
        self.assertEqual(out["stats"]["agility"]["markers"], 1)
        receipts = {r["rsid"]: r for r in out["receipts"]["agility"]}
        self.assertIsNone(receipts["rsB"]["genotype"])
        self.assertIsNone(receipts["rsB"]["delta"])

    def test_an_unknown_genotype_scores_nothing(self):
        mapping = {"rsA": {"stat": "agility", "d": {"AA": 1}}}
        findings = {"traits": [{"rsid": "rsA", "genotype": "CC", "gene": "G",
                                "trait": "T", "effect": "typical"}]}
        out = ts.score(_results(findings), mapping, markers_dir=MARKERS)
        self.assertEqual(out["stats"]["agility"]["signal"], 0)

    def test_scoring_is_deterministic(self):
        results = _results({"traits": [{"rsid": "rs12913832", "genotype": "GG", "gene": "G",
                                        "trait": "T", "effect": "notable"}]})
        mapping = ts.load_mapping()
        first = ts.score(results, mapping, markers_dir=MARKERS)
        second = ts.score(results, mapping, markers_dir=MARKERS)
        self.assertEqual(first, second)

    def test_rolled_stats_survive_a_change_of_gated_topics(self):
        """Opting into APOE must not silently reroll someone's charisma."""
        findings = {"traits": [{"rsid": "rs12913832", "genotype": "GG", "gene": "G",
                                "trait": "T", "effect": "notable"}]}
        mapping = ts.load_mapping()
        without = ts.score(_results(findings), mapping, markers_dir=MARKERS)
        with_gated = dict(findings)
        with_gated["health"] = [{"rsid": "rs429358", "genotype": "CT", "gene": "APOE",
                                 "trait": "APOE", "effect": "notable", "stakes": "high"}]
        after = ts.score(_results(with_gated), mapping, markers_dir=MARKERS)
        for stat in ts.ROLLED:
            self.assertEqual(without["stats"][stat]["value"], after["stats"][stat]["value"])

    def test_rolled_stats_are_labelled_and_in_range(self):
        out = ts.score(_results({}), {}, markers_dir=MARKERS)
        for stat in ts.ROLLED:
            self.assertEqual(out["stats"][stat]["mode"], "rolled")
            self.assertIn(out["stats"][stat]["value"], range(1, 11))
            self.assertNotIn("markers", out["stats"][stat])

    def test_every_stat_in_the_display_order_is_produced(self):
        out = ts.score(_results({}), {}, markers_dir=MARKERS)
        self.assertEqual(set(out["order"]), set(out["stats"]))
        self.assertEqual(set(out["order"]), set(ts.DERIVED) | set(ts.ROLLED))


class TestTemplate(unittest.TestCase):
    """Static guarantees about the template itself."""

    def setUp(self):
        with open(TEMPLATE, encoding="utf-8") as f:
            self.html = f.read()

    def test_open_categories_exclude_everything_medical(self):
        block = self.html.split("const OPEN_CATEGORIES = [")[1].split("]")[0]
        for category in ("health", "pharmacogenomics", "carrier", "deep_health", "deep_pgx"):
            self.assertNotIn(f'"{category}"', block,
                             f"{category} is rendered as a perk")

    def test_unrecognised_categories_fall_through_to_the_medical_tab(self):
        """A category added later must land in MED, not in the game."""
        self.assertIn("OPEN_CATEGORIES.indexOf(c) < 0", self.html)

    def test_the_fixed_action_sentences_are_present_verbatim(self):
        self.assertIn("Show this result to whoever prescribes for you, "
                      "before the relevant drug is started.", self.html)
        self.assertIn("This warrants a conversation with a clinician or genetic counsellor",
                      self.html)

    def test_the_medical_section_starts_hidden(self):
        self.assertIn('<div id="med-root" hidden>', self.html)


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
        self.out = os.path.join(self.tmp, "terminal.html")
        self.stats = ts.score(self.RESULTS, ts.load_mapping(), markers_dir=MARKERS)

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

    def test_stats_are_injected(self):
        self.assertIn('"strength"', self._render())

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

    def test_cli_generates_a_terminal_report(self):
        import contextlib
        import io
        from generate_report import main
        results_path = os.path.join(self.tmp, "results.json")
        with open(results_path, "w", encoding="utf-8") as f:
            json.dump(self.RESULTS, f)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            main([results_path, "--theme", "terminal", "--out", self.out])
        with open(self.out, encoding="utf-8") as f:
            html = f.read()
        self.assertIn('"strength"', html)
        self.assertNotIn("__STATS_JSON__", html)

    def test_cli_default_theme_is_still_the_monograph(self):
        import contextlib
        import io
        from generate_report import main
        results_path = os.path.join(self.tmp, "results.json")
        with open(results_path, "w", encoding="utf-8") as f:
            json.dump(self.RESULTS, f)
        with contextlib.redirect_stdout(io.StringIO()):
            main([results_path, "--out", self.out])
        with open(self.out, encoding="utf-8") as f:
            html = f.read()
        self.assertIn("Your genome, annotated", html)


if __name__ == "__main__":
    unittest.main()
