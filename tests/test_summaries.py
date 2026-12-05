"""Tests for the rule-based summaries that stand in for a written narrative."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

import summaries  # noqa: E402


def _f(trait, effect="typical", **extra):
    return dict({"rsid": "rs" + str(abs(hash(trait)) % 10**6), "trait": trait,
                 "effect": effect}, **extra)


def _results(findings, **origins):
    return {"meta": {"format": "23andme", "called": 600000},
            "findings": findings, "origins": origins}


class TestCategoryBlurb(unittest.TestCase):
    def test_all_typical(self):
        self.assertEqual(summaries.category_blurb("traits", [_f("A"), _f("B")]),
                         "All 2 markers here came back typical.")
        self.assertEqual(summaries.category_blurb("traits", [_f("A")]),
                         "Your one marker here came back typical.")

    def test_notable_traits_are_named_and_the_rest_called_typical(self):
        text = summaries.category_blurb("nutrition", [
            _f("Lactose tolerance", "notable"), _f("Caffeine metabolism speed"),
            _f("Vitamin D levels", "notable")])
        self.assertEqual(text, "Of 3 markers read here, 2 stand out: lactose tolerance and "
                               "vitamin D levels. The rest are typical.")

    def test_long_lists_are_cut_with_a_count(self):
        notable = [_f(f"Trait {i}", "notable") for i in range(7)]
        text = summaries.category_blurb("traits", notable)
        self.assertIn("and 3 others", text)
        self.assertNotIn("trait 5", text)

    def test_acronyms_keep_their_case(self):
        text = summaries.category_blurb("pharmacogenomics",
                                        [_f("CYP2C19 rapid-metabolizer allele", "notable")])
        self.assertIn("CYP2C19 rapid-metabolizer allele", text)

    def test_weak_evidence_tag_is_dropped_from_names(self):
        text = summaries.category_blurb("fitness",
                                        [_f("Aerobic trainability (weak evidence)", "notable")])
        self.assertIn("aerobic trainability.", text)

    def test_actionable_results_are_pointed_to_never_restated(self):
        text = summaries.category_blurb("pharmacogenomics", [
            _f("Clopidogrel response", "notable", action="prescriber", summary="SECRET")])
        self.assertIn("1 result comes with a next step, marked below.", text)
        self.assertNotIn("SECRET", text)

    def test_psychology_is_flagged_as_weak(self):
        self.assertIn("read it lightly", summaries.category_blurb("psychology", [_f("A")]))

    def test_carrier_results_are_framed_for_family_planning(self):
        text = summaries.category_blurb("carrier", [_f("Cystic fibrosis F508del", "carrier")])
        self.assertIn("1 is a carrier result", text)
        self.assertIn("only for family planning", text)

    def test_an_empty_category_gets_nothing(self):
        self.assertEqual(summaries.category_blurb("traits", []), "")


class TestIntroAndOrigins(unittest.TestCase):
    def test_intro_counts_and_points_to_actionable_sections(self):
        text = summaries.intro(_results({
            "nutrition": [_f("A", "notable")],
            "pharmacogenomics": [_f("B", "notable", action="prescriber"), _f("C")],
        }))
        self.assertTrue(text.startswith("This report reads 600,000 positions from your "
                                        "23andMe file and interprets 3 curated markers"))
        self.assertIn("Two findings came back notable, in nutrition and medications.", text)
        self.assertIn("Start with medications: it holds the results that come with a next step.",
                      text)

    def test_intro_when_nothing_is_notable(self):
        text = summaries.intro(_results({"traits": [_f("A")]}))
        self.assertIn("Every one of them came back typical.", text)
        self.assertNotIn("Start with", text)

    def test_unknown_provider_reads_generically(self):
        r = _results({"traits": [_f("A")]})
        r["meta"]["format"] = "something"
        self.assertIn("your raw DNA file", summaries.intro(r))

    def test_origins_names_lines_and_ancestry(self):
        text = summaries.origins(_results({}, y_haplogroup={"haplogroup": "R1a"},
                                          mt_haplogroup={"haplogroup": "H1"},
                                          admixture={"proportions": {"EUR": 0.9, "SAS": 0.1},
                                                     "markers_used": 31}))
        self.assertIn("haplogroup R1a and your maternal line in H1", text)
        self.assertIn("90% European, with South Asian 10%.", text)
        self.assertIn("treat the small shares as rough", text)

    def test_origins_ignores_garbage_proportions(self):
        text = summaries.origins(_results({}, admixture={
            "proportions": {"EUR": "1\"><img>", "XYZ": 0.5}, "markers_used": 3}))
        self.assertEqual(text, "")


class TestComplete(unittest.TestCase):
    def test_written_text_wins_field_by_field(self):
        results = _results({"traits": [_f("A")], "nutrition": [_f("B")]},
                           y_haplogroup={"haplogroup": "I1"})
        written = {"intro": "Mine.", "categories": {"traits": "Written blurb."}}
        out = summaries.complete(results, written)
        self.assertEqual(out["intro"], "Mine.")
        self.assertEqual(out["categories"]["traits"], "Written blurb.")
        self.assertEqual(out["categories"]["nutrition"], "Your one marker here came back typical.")
        self.assertEqual(out["generated_by_rules"], ["origins", "categories.nutrition"])

    def test_a_complete_written_narrative_is_left_alone(self):
        results = _results({"traits": [_f("A")]})
        written = {"intro": "I.", "origins": "O.", "categories": {"traits": "T."}}
        out = summaries.complete(results, written)
        self.assertNotIn("generated_by_rules", out)
        self.assertEqual(out["intro"], "I.")

    def test_the_input_narrative_is_not_mutated(self):
        written = {"categories": {}}
        summaries.complete(_results({"traits": [_f("A")]}), written)
        self.assertEqual(written, {"categories": {}})


if __name__ == "__main__":
    unittest.main()
