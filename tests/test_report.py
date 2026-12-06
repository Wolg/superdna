"""Tests for scripts/generate_report.py — template + results + narrative -> single-file HTML."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

from generate_report import generate_report  # noqa: E402

RESULTS = {
    "meta": {"format": "myheritage", "called": 12345, "no_calls": 10,
             "has_y": True, "has_mt": False, "sex_inference": "male"},
    "findings": {
        "traits": [{"rsid": "rs1", "chrom": "1", "pos": 1000, "gene": "G1",
                    "trait": "Test trait", "stakes": "low", "genotype": "AA",
                    "summary": "A test summary with <angle brackets>", "effect": "notable",
                    "citations": [{"label": "PMID 1", "url": "https://example.org"}]}]
    },
    "not_covered": ["rs999"],
    "gated_available": ["alzheimers"],
    "origins": {
        "y_haplogroup": {"haplogroup": "R1a", "marker": "M198", "story": "steppe",
                          "chain": ["R1a"], "support": [], "conflicts": [],
                          "ancestral_confirmed": ["R1b"], "confidence": "high"},
        "mt_haplogroup": {"haplogroup": None, "reason": "no mitochondrial markers"},
        "admixture": {"proportions": {"EUR": 0.97, "SAS": 0.03}, "markers_used": 31, "note": "n"},
    },
}

NARRATIVE = {
    "title": "A </script> hostile title",
    "intro": "Personal intro.",
    "categories": {"traits": "Trait blurb."},
}


class TestGenerateReport(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.out = os.path.join(self.tmp, "report.html")

    def test_injects_results_and_narrative(self):
        generate_report(RESULTS, NARRATIVE, self.out)
        html = open(self.out, encoding="utf-8").read()
        self.assertIn('"rs1"', html)
        self.assertIn("Personal intro.", html)

    def test_no_placeholders_remain(self):
        generate_report(RESULTS, NARRATIVE, self.out)
        html = open(self.out, encoding="utf-8").read()
        self.assertNotIn("__RESULTS_JSON__", html)
        self.assertNotIn("__NARRATIVE_JSON__", html)
        self.assertNotIn("__GENERATED__", html)
        self.assertNotIn("__VERSION__", html)

    def test_a_placeholder_inside_user_data_is_not_substituted_again(self):
        narrative = dict(NARRATIVE, intro="quoting /*__STATS_JSON__*/null and __VERSION__")
        generate_report(RESULTS, narrative, self.out)
        html = open(self.out, encoding="utf-8").read()
        self.assertIn("quoting /*__STATS_JSON__*/null and __VERSION__", html)

    def test_an_html_comment_opener_in_data_cannot_change_script_parsing(self):
        narrative = dict(NARRATIVE, intro="<!-- <script>")
        generate_report(RESULTS, narrative, self.out)
        html = open(self.out, encoding="utf-8").read()
        self.assertNotIn("<!-- <script>", html)
        self.assertIn("<\\u0021-- <script>", html)

    def test_tooltips_never_write_markup(self):
        """Tooltip text is read back from data attributes, which decode entities, so
        the tooltip must be built with textContent, never innerHTML."""
        template = open(os.path.join(os.path.dirname(__file__), "..", "template",
                                     "report_template.html"), encoding="utf-8").read()
        body = template.split("function showTip(", 1)[1].split("function hideTip", 1)[0]
        self.assertNotIn("innerHTML", body)
        self.assertIn("textContent", body)
        self.assertNotIn("dataset.geno}</", template)

    def test_provenance_states_the_page_is_not_a_clinical_result(self):
        """A clinician handed this page must be able to tell what produced it."""
        from generate_report import VERSION
        generate_report(RESULTS, NARRATIVE, self.out)
        html = open(self.out, encoding="utf-8").read()
        self.assertIn("Not a clinical laboratory result", html)
        self.assertIn("CLIA", html)
        self.assertIn(VERSION, html)

    def test_script_closing_sequences_escaped(self):
        generate_report(RESULTS, NARRATIVE, self.out)
        html = open(self.out, encoding="utf-8").read()
        # the hostile </script> inside injected JSON must not terminate the script block
        self.assertNotIn("A </script> hostile title", html)
        self.assertIn("<\\/script>", html)

    def test_cli_missing_results_file_gives_one_line_error(self):
        import contextlib
        import io
        from generate_report import main
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                main(["/no/such/results.json", "--out", self.out])
        self.assertEqual(ctx.exception.code, 1)
        self.assertIn("results", err.getvalue().lower())

    def test_works_without_narrative(self):
        generate_report(RESULTS, None, self.out)
        html = open(self.out, encoding="utf-8").read()
        self.assertIn('"rs1"', html)

    def test_page_is_self_contained(self):
        generate_report(RESULTS, NARRATIVE, self.out)
        html = open(self.out, encoding="utf-8").read()
        for marker in ("http-equiv", "src=\"http", "href=\"http://", "@import", "fonts.googleapis"):
            self.assertNotIn(marker, html)


if __name__ == "__main__":
    unittest.main()
