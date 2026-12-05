"""Tests for the scoring engine, the shared aptitude mapping and every skin.

The skin checks loop over every file in template/skins, so a skin added later is
covered the moment it exists.
"""
import copy
import glob
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

import sheets  # noqa: E402
from generate_report import SKINS, THEMES, skin_css  # noqa: E402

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


def _pushed(aptitude, delta, n=12):
    """A results/mapping pair with n markers all pushing one aptitude the same way."""
    mapping = {f"rs{aptitude}{i}": {"aptitude": aptitude, "d": {"AA": delta}} for i in range(n)}
    calls = [{"rsid": r, "genotype": "AA", "gene": "G", "trait": "T"} for r in mapping]
    return _results({"traits": calls}), mapping


class TestAptitudeMapping(unittest.TestCase):
    """The one mapping every skin scores from."""

    def setUp(self):
        self.index = _marker_index()
        self.mapping = sheets.load_mapping()

    def test_every_entry_names_a_known_aptitude(self):
        for rsid, entry in self.mapping.items():
            with self.subTest(rsid=rsid):
                self.assertIn(entry["aptitude"], sheets.APTITUDES)

    def test_every_aptitude_has_a_label(self):
        self.assertEqual(set(sheets.APTITUDE_LABELS), set(sheets.APTITUDES))

    def test_no_entry_reaches_into_an_excluded_category(self):
        offenders = [r for r in self.mapping
                     if self.index.get(r, ("", set()))[0] in sheets.EXCLUDED_CATEGORIES]
        self.assertEqual(offenders, [])

    def test_every_mapped_rsid_exists_in_the_panel(self):
        self.assertEqual(sorted(set(self.mapping) - set(self.index)), [])

    def test_genotype_keys_match_the_marker_definitions(self):
        for rsid, entry in self.mapping.items():
            with self.subTest(rsid=rsid):
                self.assertEqual(set(entry["d"]), self.index[rsid][1])

    def test_every_scoreable_marker_is_mapped(self):
        excluded = sheets.excluded_rsids(MARKERS)
        scoreable = {r for r, (c, _) in self.index.items()
                     if c in sheets.SCORED_CATEGORIES and r not in excluded}
        self.assertEqual(sorted(scoreable - set(self.mapping)), [])

    def test_no_entry_names_an_excluded_marker(self):
        """Disease loci and ancestry markers stay out of the data file too, not just the code."""
        self.assertEqual(sorted(set(self.mapping) & sheets.excluded_rsids(MARKERS)), [])


class TestEverySkin(unittest.TestCase):
    """Invariants every skin must satisfy, whatever its stats are called."""

    def setUp(self):
        self.mapping = sheets.load_mapping()
        self.skins = {name: sheets.load_skin(name) for name in SKINS}

    def test_the_four_shipped_skins_are_registered(self):
        self.assertTrue({"terminal", "fantasy", "tabletop", "starship"} <= set(SKINS))
        for name in SKINS:
            self.assertIn(name, THEMES)

    def test_every_skin_validates(self):
        for name, skin in self.skins.items():
            with self.subTest(skin=name):
                self.assertEqual(sheets.validate_skin(skin), [])
                self.assertEqual(skin["name"], name)

    def test_every_skin_has_a_stylesheet_that_cannot_close_its_tag(self):
        for name in self.skins:
            with self.subTest(skin=name):
                self.assertNotIn("</", skin_css(name))

    def test_validation_catches_a_dropped_or_doubled_aptitude(self):
        skin = copy.deepcopy(self.skins["terminal"])
        skin["stats"]["might"]["from"] = ["might", "senses"]
        self.assertTrue(sheets.validate_skin(skin))
        skin["stats"]["might"]["from"] = []
        self.assertTrue(sheets.validate_skin(skin))

    def test_validation_catches_a_rolled_range_outside_the_scale(self):
        skin = copy.deepcopy(self.skins["tabletop"])
        skin["rolled_range"] = [1, 20]
        self.assertTrue(sheets.validate_skin(skin))

    def test_validation_catches_what_would_crash_or_invert_scoring(self):
        breakages = {
            "missing label": lambda k: k["stats"]["might"].pop("label"),
            "missing group key": lambda k: k["groups"][0].pop("key"),
            "duplicate group key": lambda k: k["groups"].append(dict(k["groups"][0], stats=[])),
            "negative spread": lambda k: k.__setitem__("spread", -5),
            "zero spread": lambda k: k.__setitem__("spread", 0),
            "string scale": lambda k: k["scale"].__setitem__("mid", "5"),
            "flat scale": lambda k: k.__setitem__("scale", {"floor": 5, "mid": 5, "ceil": 5}),
            "stats not a dict": lambda k: k.__setitem__("stats", []),
            "group stats not a list": lambda k: k["groups"][0].__setitem__("stats", "might"),
            "emblem names a list": lambda k: k["emblem"].__setitem__(
                "names", ["might", "senses", "grit", "reflex"]),
            "emblem names a string": lambda k: k["emblem"].__setitem__("names", "might"),
            "emblem name empty": lambda k: k["emblem"]["names"].__setitem__("might", ""),
            "infinite spread": lambda k: k.__setitem__("spread", float("inf")),
            "infinite ceiling": lambda k: k["scale"].__setitem__("ceil", float("inf")),
            "nan midpoint": lambda k: k["scale"].__setitem__("mid", float("nan")),
        }
        for label, breakage in breakages.items():
            skin = copy.deepcopy(self.skins["terminal"])
            breakage(skin)
            with self.subTest(breakage=label):
                self.assertTrue(sheets.validate_skin(skin))

    def test_a_skin_with_many_rolled_stats_rolls_every_one(self):
        skin = copy.deepcopy(self.skins["terminal"])
        extra = [f"extra{i}" for i in range(12)]
        skin["groups"][0]["stats"] += extra
        skin["stats"].update({k: {"label": k, "rolled": True} for k in extra})
        self.assertEqual(sheets.validate_skin(skin), [])
        lo, _ = skin["rolled_range"]
        values = []
        for i in range(8):
            findings = {"traits": [{"rsid": "rs713598", "genotype": f"G{i}"}]}
            out = sheets.score_skin(_results(findings), skin, self.mapping, markers_dir=MARKERS)
            values.append(out["stats"]["extra11"]["value"])
        self.assertNotEqual(set(values), {lo}, "the last rolled stat is stuck at the minimum")

    def test_every_stat_is_produced_within_its_scale(self):
        for name, skin in self.skins.items():
            for apt_delta in (1, -1):
                for aptitude in sheets.APTITUDES:
                    results, mapping = _pushed(aptitude, apt_delta, n=60)
                    out = sheets.score_skin(results, skin, mapping, markers_dir=MARKERS)
                    with self.subTest(skin=name, aptitude=aptitude, delta=apt_delta):
                        self.assertEqual(set(out["stats"]), set(skin["stats"]))
                        for stat in out["stats"].values():
                            self.assertGreaterEqual(stat["value"], skin["scale"]["floor"])
                            self.assertLessEqual(stat["value"], skin["scale"]["ceil"])

    def test_no_signal_sits_on_the_midpoint(self):
        for name, skin in self.skins.items():
            with self.subTest(skin=name):
                out = sheets.score_skin(_results({}), skin, self.mapping, markers_dir=MARKERS)
                for stat in out["stats"].values():
                    if stat["mode"] == "derived":
                        self.assertEqual(stat["value"], skin["scale"]["mid"])

    def test_consistent_signal_moves_the_right_stat_the_right_way(self):
        for name, skin in self.skins.items():
            fed_by = {a: k for k, v in skin["stats"].items() for a in v.get("from", [])}
            for aptitude in sheets.APTITUDES:
                with self.subTest(skin=name, aptitude=aptitude):
                    results, mapping = _pushed(aptitude, 1)
                    up = sheets.score_skin(results, skin, mapping, markers_dir=MARKERS)
                    results, mapping = _pushed(aptitude, -1)
                    down = sheets.score_skin(results, skin, mapping, markers_dir=MARKERS)
                    stat = fed_by[aptitude]
                    mid = skin["scale"]["mid"]
                    self.assertGreater(up["stats"][stat]["value"], mid)
                    self.assertLess(down["stats"][stat]["value"], mid)

    def test_the_emblem_follows_the_strongest_derived_stats(self):
        for name, skin in self.skins.items():
            if not skin.get("emblem"):
                continue
            fed_by = {a: k for k, v in skin["stats"].items() for a in v.get("from", [])}
            for aptitude in sheets.APTITUDES:
                stat = fed_by[aptitude]
                key = stat if skin["emblem"]["by"] == "stat" else next(
                    g["key"] for g in skin["groups"] if stat in g["stats"])
                if skin["emblem"]["by"] == "group":
                    group = next(g for g in skin["groups"] if g["key"] == key)
                    if len([s for s in group["stats"] if not skin["stats"][s].get("rolled")]) > 1:
                        continue  # one pushed aptitude may not carry a whole group
                results, mapping = _pushed(aptitude, 1, n=60)
                with self.subTest(skin=name, aptitude=aptitude):
                    out = sheets.score_skin(results, skin, mapping, markers_dir=MARKERS)
                    self.assertEqual(out["emblem"]["key"], key)
                    self.assertEqual(out["emblem"]["name"], skin["emblem"]["names"][key])

    def test_the_emblem_never_counts_a_rolled_stat(self):
        for name, skin in self.skins.items():
            if not skin.get("emblem"):
                continue
            with self.subTest(skin=name):
                out = sheets.score_skin(_results({}), skin, self.mapping, markers_dir=MARKERS)
                for k in out["emblem"]["stats"]:
                    self.assertEqual(out["stats"][k]["mode"], "derived")

    def test_medical_findings_cannot_score_in_any_skin(self):
        """Even a mis-written mapping must not turn a health finding into a number."""
        mapping = {"rsX": {"aptitude": "might", "d": {"AA": 1}}}
        for name, skin in self.skins.items():
            fed = next(k for k, v in skin["stats"].items() if "might" in v.get("from", []))
            for category in ("health", "pharmacogenomics", "carrier", "psychology"):
                with self.subTest(skin=name, category=category):
                    results = _results({category: [{"rsid": "rsX", "genotype": "AA",
                                                    "gene": "G", "trait": "T"}]})
                    out = sheets.score_skin(results, skin, mapping, markers_dir=MARKERS)
                    self.assertEqual(out["stats"][fed]["markers"], 0)

    def test_findings_carrying_an_action_cannot_score_in_any_skin(self):
        mapping = {"rsX": {"aptitude": "might", "d": {"AA": 1}}}
        results = _results({"traits": [{"rsid": "rsX", "genotype": "AA", "gene": "G",
                                        "trait": "T", "action": "prescriber"}]})
        for name, skin in self.skins.items():
            fed = next(k for k, v in skin["stats"].items() if "might" in v.get("from", []))
            with self.subTest(skin=name):
                out = sheets.score_skin(results, skin, mapping, markers_dir=MARKERS)
                self.assertEqual(out["stats"][fed]["markers"], 0)

    def test_rolled_stats_survive_a_change_of_gated_topics(self):
        base = {"traits": [{"rsid": "rs713598", "genotype": "GG", "stakes": "low"}]}
        gated = dict(base, health=[{"rsid": "rs429358", "genotype": "CT", "stakes": "high"}])
        for name, skin in self.skins.items():
            before = sheets.score_skin(_results(base), skin, self.mapping, markers_dir=MARKERS)
            after = sheets.score_skin(_results(gated), skin, self.mapping, markers_dir=MARKERS)
            for key, stat in before["stats"].items():
                if stat["mode"] == "rolled":
                    with self.subTest(skin=name, stat=key):
                        self.assertEqual(stat["value"], after["stats"][key]["value"])

    def test_rolled_stats_ignore_ancestry_markers(self):
        base = [{"rsid": "rs713598", "genotype": "CG", "stakes": "low"}]
        for name, skin in self.skins.items():
            def rolled(edar):
                findings = {"traits": base + [{"rsid": "rs3827760", "genotype": edar,
                                               "stakes": "low"}]}
                out = sheets.score_skin(_results(findings), skin, self.mapping,
                                        markers_dir=MARKERS)
                return {k: v["value"] for k, v in out["stats"].items() if v["mode"] == "rolled"}
            with self.subTest(skin=name):
                self.assertEqual(rolled("AA"), rolled("GG"))

    def test_rolled_values_stay_inside_the_rolled_range(self):
        for name, skin in self.skins.items():
            lo, hi = skin["rolled_range"]
            for i in range(30):
                findings = {"traits": [{"rsid": "rs713598", "genotype": f"G{i}"}]}
                out = sheets.score_skin(_results(findings), skin, self.mapping,
                                        markers_dir=MARKERS)
                for key, stat in out["stats"].items():
                    if stat["mode"] == "rolled":
                        with self.subTest(skin=name, stat=key, seed=i):
                            self.assertTrue(lo <= stat["value"] <= hi)


class TestEngine(unittest.TestCase):
    def test_scored_and_excluded_categories_do_not_overlap(self):
        self.assertEqual(set(sheets.SCORED_CATEGORIES) & set(sheets.EXCLUDED_CATEGORIES), set())

    def test_round_half_away_is_symmetric(self):
        self.assertEqual(sheets.round_half_away(2.5), 3)
        self.assertEqual(sheets.round_half_away(-2.5), -3)
        self.assertEqual(sheets.round_half_away(0), 0)

    def test_no_signal_gives_a_zero_offset(self):
        mapping = {f"rs{i}": {"aptitude": "a", "d": {"AA": 0}} for i in range(4)}
        findings = {"traits": [{"rsid": f"rs{i}", "genotype": "AA"} for i in range(4)]}
        raw, _ = sheets.tally(_results(findings), mapping, ("a",), markers_dir=MARKERS)
        self.assertEqual(raw["a"]["offset"], 0)
        self.assertEqual(raw["a"]["signal"], 0)

    def test_cancelling_signal_gives_a_zero_offset(self):
        mapping = {"rsA": {"aptitude": "a", "d": {"AA": 1}}, "rsB": {"aptitude": "a", "d": {"AA": -1}}}
        findings = {"traits": [{"rsid": "rsA", "genotype": "AA"},
                               {"rsid": "rsB", "genotype": "AA"}]}
        raw, _ = sheets.tally(_results(findings), mapping, ("a",), markers_dir=MARKERS)
        self.assertEqual(raw["a"]["offset"], 0)
        self.assertEqual(raw["a"]["signal"], 2)

    def test_a_thin_pool_is_damped_relative_to_a_deep_one(self):
        def offset(n):
            mapping = {f"rs{i}": {"aptitude": "a", "d": {"AA": 1}} for i in range(n)}
            findings = {"traits": [{"rsid": f"rs{i}", "genotype": "AA"} for i in range(n)]}
            raw, _ = sheets.tally(_results(findings), mapping, ("a",), markers_dir=MARKERS)
            return raw["a"]["offset"]
        self.assertLess(offset(2), offset(10))
        self.assertLess(offset(10), offset(40))
        self.assertLess(offset(40), 1.0)

    def test_uncovered_markers_shrink_the_pool_rather_than_scoring_zero(self):
        mapping = {"rsA": {"aptitude": "a", "d": {"AA": 1}}, "rsB": {"aptitude": "a", "d": {"AA": 1}}}
        findings = {"traits": [{"rsid": "rsA", "genotype": "AA"}]}
        raw, receipts = sheets.tally(_results(findings), mapping, ("a",), markers_dir=MARKERS)
        self.assertEqual(raw["a"]["markers"], 1)
        absent = [r for r in receipts["a"] if r["rsid"] == "rsB"][0]
        self.assertIsNone(absent["genotype"])
        self.assertIsNone(absent["delta"])

    def test_an_unknown_genotype_contributes_nothing(self):
        mapping = {"rsA": {"aptitude": "a", "d": {"AA": 1}}}
        findings = {"traits": [{"rsid": "rsA", "genotype": "CC"}]}
        raw, _ = sheets.tally(_results(findings), mapping, ("a",), markers_dir=MARKERS)
        self.assertEqual(raw["a"]["signal"], 0)

    def test_a_position_flagged_anywhere_never_scores_or_gets_a_receipt(self):
        # ABCG2 is a low-stakes gout-tendency trait and also a deep-mode
        # drug-response hit; the second must keep the first off the sheet.
        mapping = {"rs2231142": {"aptitude": "a", "d": {"GT": 1}}}
        findings = {
            "nutrition": [{"rsid": "rs2231142", "genotype": "GT", "stakes": "low"}],
            "deep_pgx": [{"rsid": "rs2231142", "genotype": "GT", "stakes": "moderate"}],
        }
        raw, receipts = sheets.tally(_results(findings), mapping, ("a",), markers_dir=MARKERS)
        self.assertEqual(raw["a"]["signal"], 0)
        self.assertEqual(receipts["a"], [])
        self.assertEqual(sheets.scored_findings(_results(findings), MARKERS), {})

    def test_moderate_stakes_findings_never_score_or_get_a_receipt(self):
        # rs3135388 is an MS-risk HLA tag filed under immunity, a scored category.
        mapping = {"rs3135388": {"aptitude": "a", "d": {"AG": -1, "GG": 1, "AA": -1}}}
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
                mapping = {rsid: {"aptitude": "a", "d": {genotype: 1}}}
                findings = {"traits": [{"rsid": rsid, "genotype": genotype, "stakes": "low"}]}
                raw, receipts = sheets.tally(_results(findings), mapping, ("a",),
                                             markers_dir=MARKERS)
                self.assertEqual(raw["a"]["signal"], 0)
                self.assertEqual(receipts["a"], [])

    def test_a_strand_complemented_call_scores_like_the_direct_one(self):
        mapping = {"rsA": {"aptitude": "a", "d": {"GG": 1, "AG": 0, "AA": -1}}}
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
