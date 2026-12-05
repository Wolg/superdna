"""Tests for the shared scoring engine and for every themed sheet registered with it.

The safety checks here loop over generate_report.STAT_MODULES, so a theme added later
is covered the moment it is registered.
"""
import glob
import importlib
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

import sheets  # noqa: E402
from generate_report import STAT_MODULES  # noqa: E402

MARKERS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "markers")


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


def _results(findings):
    return {"meta": {"format": "myheritage", "called": 100, "no_calls": 1},
            "findings": findings, "not_covered": [], "gated_available": [],
            "origins": {}}


class TestEveryThemedSheet(unittest.TestCase):
    """Invariants every theme must satisfy, whatever its attributes are called."""

    def setUp(self):
        self.index = _marker_index()
        self.themes = {name: importlib.import_module(mod)
                       for name, mod in STAT_MODULES.items()}

    def test_there_is_at_least_one_registered_theme(self):
        self.assertTrue(self.themes)

    def test_no_mapping_reaches_into_an_excluded_category(self):
        for name, module in self.themes.items():
            with self.subTest(theme=name):
                offenders = [rsid for rsid in module.load_mapping()
                             if self.index.get(rsid, ("", set()))[0] in sheets.EXCLUDED_CATEGORIES]
                self.assertEqual(offenders, [], f"{name} maps medical markers: {offenders}")

    def test_every_mapped_rsid_exists_in_the_panel(self):
        for name, module in self.themes.items():
            with self.subTest(theme=name):
                unknown = sorted(set(module.load_mapping()) - set(self.index))
                self.assertEqual(unknown, [])

    def test_genotype_keys_match_the_marker_definitions(self):
        for name, module in self.themes.items():
            for rsid, entry in module.load_mapping().items():
                with self.subTest(theme=name, rsid=rsid):
                    self.assertEqual(set(entry["d"]), self.index[rsid][1])

    def test_every_attribute_assignment_is_a_derived_attribute(self):
        for name, module in self.themes.items():
            for rsid, entry in module.load_mapping().items():
                with self.subTest(theme=name, rsid=rsid):
                    self.assertIn(entry["stat"], module.DERIVED)

    def test_every_scoreable_marker_is_mapped(self):
        excluded = sheets.excluded_rsids(MARKERS)
        scoreable = {r for r, (c, _) in self.index.items()
                     if c in sheets.SCORED_CATEGORIES and r not in excluded}
        for name, module in self.themes.items():
            with self.subTest(theme=name):
                self.assertEqual(sorted(scoreable - set(module.load_mapping())), [])

    def test_no_mapping_names_an_excluded_marker(self):
        """Disease loci and ancestry markers stay out of the data files too, not just the code."""
        excluded = sheets.excluded_rsids(MARKERS)
        for name, module in self.themes.items():
            with self.subTest(theme=name):
                self.assertEqual(sorted(set(module.load_mapping()) & excluded), [])

    def test_derived_and_rolled_attributes_do_not_overlap(self):
        for name, module in self.themes.items():
            with self.subTest(theme=name):
                self.assertEqual(set(module.DERIVED) & set(module.ROLLED), set())

    def test_every_attribute_is_produced_and_ordered(self):
        for name, module in self.themes.items():
            with self.subTest(theme=name):
                out = module.score(_results({}), module.load_mapping(), markers_dir=MARKERS)
                self.assertEqual(set(out["order"]), set(out["stats"]))
                self.assertEqual(set(out["order"]),
                                 set(module.DERIVED) | set(module.ROLLED))

    def test_medical_findings_cannot_score_in_any_theme(self):
        """Even a mis-written mapping must not turn a health finding into a number."""
        for name, module in self.themes.items():
            attribute = module.DERIVED[0]
            mapping = {"rsX": {"stat": attribute, "d": {"AA": 1}}}
            for category in ("health", "pharmacogenomics", "carrier", "psychology"):
                with self.subTest(theme=name, category=category):
                    results = _results({category: [{"rsid": "rsX", "genotype": "AA",
                                                    "gene": "G", "trait": "T",
                                                    "effect": "notable"}]})
                    out = module.score(results, mapping, markers_dir=MARKERS)
                    self.assertEqual(out["stats"][attribute]["markers"], 0)

    def test_findings_carrying_an_action_cannot_score_in_any_theme(self):
        for name, module in self.themes.items():
            attribute = module.DERIVED[0]
            mapping = {"rsX": {"stat": attribute, "d": {"AA": 1}}}
            results = _results({"traits": [{"rsid": "rsX", "genotype": "AA", "gene": "G",
                                            "trait": "T", "effect": "notable",
                                            "action": "prescriber"}]})
            with self.subTest(theme=name):
                out = module.score(results, mapping, markers_dir=MARKERS)
                self.assertEqual(out["stats"][attribute]["markers"], 0)

    def test_rolled_attributes_survive_a_change_of_gated_topics(self):
        base = {"traits": [{"rsid": "rs12913832", "genotype": "GG", "gene": "G",
                            "trait": "T", "effect": "notable"}]}
        gated = dict(base, health=[{"rsid": "rs429358", "genotype": "CT", "gene": "APOE",
                                    "trait": "APOE", "effect": "notable", "stakes": "high"}])
        for name, module in self.themes.items():
            mapping = module.load_mapping()
            before = module.score(_results(base), mapping, markers_dir=MARKERS)
            after = module.score(_results(gated), mapping, markers_dir=MARKERS)
            for attribute in module.ROLLED:
                with self.subTest(theme=name, attribute=attribute):
                    self.assertEqual(before["stats"][attribute]["value"],
                                     after["stats"][attribute]["value"])


class TestThemedTemplates(unittest.TestCase):
    """Static guarantees every themed template must keep."""

    def setUp(self):
        from generate_report import THEMES
        self.pages = {}
        for name in STAT_MODULES:
            with open(THEMES[name], encoding="utf-8") as f:
                self.pages[name] = f.read()

    def test_only_low_stakes_findings_reach_the_open_sheet(self):
        for name, html in self.pages.items():
            with self.subTest(theme=name):
                self.assertIn('const isLow = (f) => (f.stakes || "low") === "low";', html)
                self.assertIn("findings[c] = list.filter(isLow);", html)
                self.assertIn("const medCategories = Object.keys(medFindings);", html)

    def test_admixture_proportions_are_coerced_to_numbers(self):
        for name, html in self.pages.items():
            with self.subTest(theme=name):
                self.assertNotIn("${props[p]}", html)

    def test_citation_links_are_restricted_to_http(self):
        for name, html in self.pages.items():
            with self.subTest(theme=name):
                self.assertIn("/^https?:\\/\\//i.test(f.citations[0].url", html)


class TestEngine(unittest.TestCase):
    def test_scored_and_excluded_categories_do_not_overlap(self):
        self.assertEqual(set(sheets.SCORED_CATEGORIES) & set(sheets.EXCLUDED_CATEGORIES), set())

    def test_round_half_away_is_symmetric(self):
        self.assertEqual(sheets.round_half_away(2.5), 3)
        self.assertEqual(sheets.round_half_away(-2.5), -3)
        self.assertEqual(sheets.round_half_away(0), 0)

    def test_no_signal_gives_a_zero_offset(self):
        mapping = {f"rs{i}": {"stat": "a", "d": {"AA": 0}} for i in range(4)}
        findings = {"traits": [{"rsid": f"rs{i}", "genotype": "AA"} for i in range(4)]}
        raw, _ = sheets.tally(_results(findings), mapping, ("a",), markers_dir=MARKERS)
        self.assertEqual(raw["a"]["offset"], 0)
        self.assertEqual(raw["a"]["signal"], 0)

    def test_cancelling_signal_gives_a_zero_offset(self):
        mapping = {"rsA": {"stat": "a", "d": {"AA": 1}}, "rsB": {"stat": "a", "d": {"AA": -1}}}
        findings = {"traits": [{"rsid": "rsA", "genotype": "AA"},
                               {"rsid": "rsB", "genotype": "AA"}]}
        raw, _ = sheets.tally(_results(findings), mapping, ("a",), markers_dir=MARKERS)
        self.assertEqual(raw["a"]["offset"], 0)
        self.assertEqual(raw["a"]["signal"], 2)

    def test_a_thin_pool_is_damped_relative_to_a_deep_one(self):
        def offset(n):
            mapping = {f"rs{i}": {"stat": "a", "d": {"AA": 1}} for i in range(n)}
            findings = {"traits": [{"rsid": f"rs{i}", "genotype": "AA"} for i in range(n)]}
            raw, _ = sheets.tally(_results(findings), mapping, ("a",), markers_dir=MARKERS)
            return raw["a"]["offset"]
        self.assertLess(offset(2), offset(10))
        self.assertLess(offset(10), offset(40))
        self.assertLess(offset(40), 1.0)

    def test_uncovered_markers_shrink_the_pool_rather_than_scoring_zero(self):
        mapping = {"rsA": {"stat": "a", "d": {"AA": 1}}, "rsB": {"stat": "a", "d": {"AA": 1}}}
        findings = {"traits": [{"rsid": "rsA", "genotype": "AA"}]}
        raw, receipts = sheets.tally(_results(findings), mapping, ("a",), markers_dir=MARKERS)
        self.assertEqual(raw["a"]["markers"], 1)
        absent = [r for r in receipts["a"] if r["rsid"] == "rsB"][0]
        self.assertIsNone(absent["genotype"])
        self.assertIsNone(absent["delta"])

    def test_an_unknown_genotype_contributes_nothing(self):
        mapping = {"rsA": {"stat": "a", "d": {"AA": 1}}}
        findings = {"traits": [{"rsid": "rsA", "genotype": "CC"}]}
        raw, _ = sheets.tally(_results(findings), mapping, ("a",), markers_dir=MARKERS)
        self.assertEqual(raw["a"]["signal"], 0)

    def test_moderate_stakes_findings_never_score_or_get_a_receipt(self):
        # rs3135388 is an MS-risk HLA tag filed under immunity, a scored category.
        mapping = {"rs3135388": {"stat": "a", "d": {"AG": -1, "GG": 1, "AA": -1}}}
        findings = {"immunity": [{"rsid": "rs3135388", "genotype": "AG",
                                  "stakes": "moderate"}]}
        raw, receipts = sheets.tally(_results(findings), mapping, ("a",), markers_dir=MARKERS)
        self.assertEqual(raw["a"]["signal"], 0)
        self.assertEqual(receipts["a"], [])

    def test_a_finding_marked_moderate_is_not_eligible_even_in_an_open_category(self):
        findings = {"traits": [{"rsid": "rsX", "genotype": "AA", "stakes": "moderate"}]}
        self.assertEqual(sheets.scored_findings(_results(findings)), {})

    def test_ancestry_informative_markers_never_score(self):
        for rsid, genotype in (("rs3827760", "GG"), ("rs2814778", "CC"), ("rs671", "GG")):
            with self.subTest(rsid=rsid):
                mapping = {rsid: {"stat": "a", "d": {genotype: 1}}}
                findings = {"traits": [{"rsid": rsid, "genotype": genotype, "stakes": "low"}]}
                raw, receipts = sheets.tally(_results(findings), mapping, ("a",),
                                             markers_dir=MARKERS)
                self.assertEqual(raw["a"]["signal"], 0)
                self.assertEqual(receipts["a"], [])

    def test_a_strand_complemented_call_scores_like_the_direct_one(self):
        mapping = {"rsA": {"stat": "a", "d": {"GG": 1, "AG": 0, "AA": -1}}}
        def signal(genotype):
            findings = {"traits": [{"rsid": "rsA", "genotype": genotype}]}
            raw, _ = sheets.tally(_results(findings), mapping, ("a",), markers_dir=MARKERS)
            return raw["a"]["up"] - raw["a"]["down"]
        self.assertEqual(signal("CC"), signal("GG"))
        self.assertEqual(signal("TT"), signal("AA"))
        self.assertEqual(signal("CT"), signal("AG"))

    def test_an_ambiguous_snp_resolves_on_its_direct_key(self):
        # A/T: both orientations are valid keys, so the complement must not fire.
        self.assertEqual(sheets.genotype_delta({"AA": 1, "TT": -1}, "AA"), 1)

    def test_ancestry_markers_do_not_seed_the_rolls(self):
        base = {"traits": [{"rsid": "rs713598", "genotype": "CG", "stakes": "low"}]}
        def rolls(edar):
            findings = {"traits": base["traits"] +
                        [{"rsid": "rs3827760", "genotype": edar, "stakes": "low"}]}
            return sheets.roll_ints(sheets.scored_findings(_results(findings), MARKERS), ("x",))
        self.assertEqual(rolls("AA"), rolls("GG"))

    def test_rolled_stats_ignore_ancestry_markers_in_every_theme(self):
        base = [{"rsid": "rs713598", "genotype": "CG", "stakes": "low"}]
        for name, module in self.__class__.themes().items():
            with self.subTest(theme=name):
                def rolled(edar):
                    findings = {"traits": base + [{"rsid": "rs3827760", "genotype": edar,
                                                   "stakes": "low"}]}
                    stats = module.score(_results(findings), module.load_mapping(),
                                         markers_dir=MARKERS)["stats"]
                    return {k: v["value"] for k, v in stats.items() if v["mode"] == "rolled"}
                self.assertEqual(rolled("AA"), rolled("GG"))

    @staticmethod
    def themes():
        return {name: importlib.import_module(mod) for name, mod in STAT_MODULES.items()}

    def test_rolls_are_stable_for_identical_genotypes(self):
        findings = {"rsA": {"genotype": "AA"}, "rsB": {"genotype": "CT"}}
        self.assertEqual(sheets.roll_ints(findings, ("x", "y")),
                         sheets.roll_ints(dict(findings), ("x", "y")))

    def test_rolls_differ_for_different_genotypes(self):
        a = sheets.roll_ints({"rsA": {"genotype": "AA"}}, ("x",))
        b = sheets.roll_ints({"rsA": {"genotype": "GG"}}, ("x",))
        self.assertNotEqual(a["x"], b["x"])


if __name__ == "__main__":
    unittest.main()
