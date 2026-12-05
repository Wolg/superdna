"""Render every skin and run its page script under node, then check what it drew.

These checks look at the DOM the page actually builds, not at the template's source
text, so a refactor that keeps the right strings but breaks the logic still fails.
Skipped when node is not installed: the project itself needs only Python.
"""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

import sheets  # noqa: E402
from generate_report import SKINS, generate_report, main, skin_css  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
NODE = shutil.which("node")
XSS = '<img src=x onerror="window.pwned=1">'

RESULTS = {
    "meta": {"format": "myheritage", "called": 12345, "no_calls": 10},
    "findings": {
        "traits": [
            {"rsid": "rs713598", "gene": "TAS2R38", "trait": "Bitter taste " + XSS,
             "stakes": "low", "genotype": "GG", "summary": "Tastes PTC " + XSS,
             "effect": "notable"},
            {"rsid": "rs3827760", "gene": "EDAR", "trait": "Hair form", "stakes": "low",
             "genotype": "GG", "summary": "Thick hair", "effect": "notable"},
        ],
        "immunity": [
            {"rsid": "rs3135388", "gene": "HLA-DRB1*15:01 tag",
             "trait": "Multiple sclerosis HLA association", "stakes": "moderate",
             "genotype": "AG", "summary": "One *15:01 tag", "effect": "notable",
             "citations": [{"label": "bad link", "url": "javascript:alert(1)"}]},
        ],
        "nutrition": [
            {"rsid": "rs2231142", "gene": "ABCG2 (Q141K)", "trait": "Uric acid & gout tendency",
             "stakes": "low", "genotype": "GT", "summary": "Higher uric acid", "effect": "notable"},
        ],
        "deep_pgx": [
            {"rsid": "rs2231142", "gene": "ABCG2", "trait": "Allopurinol dosing",
             "stakes": "moderate", "genotype": "GT", "summary": "Dose adjustment",
             "effect": "notable", "action": "prescriber"},
        ],
        "pharmacogenomics": [
            {"rsid": "rs4244285", "gene": "CYP2C19*2", "trait": "CYP2C19", "stakes": "moderate",
             "genotype": "AG", "summary": "Reduced function", "effect": "notable",
             "action": "prescriber",
             "citations": [{"label": "CPIC", "url": "https://cpicpgx.org"}]},
        ],
    },
    "not_covered": [],
    "gated_available": ["alzheimers"],
    "origins": {
        "y_haplogroup": {"haplogroup": "R1a", "chain": ["R1a"], "support": [],
                         "conflicts": [], "ancestral_confirmed": [], "confidence": "high",
                         "story": "steppe"},
        "mt_haplogroup": {"haplogroup": None, "reason": "no mitochondrial markers"},
        "admixture": {"proportions": {"EUR": '1"><img src=x onerror=alert(1)>'},
                      "markers_used": 31, "note": "n"},
    },
}

OPEN_IDS = ("stats-root", "perks-root", "data-root", "emblem-root", "med-cover")


@unittest.skipUnless(NODE, "node is not installed")
class TestRenderedSkins(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.dom = {}
        mapping = sheets.load_mapping()
        for name in SKINS:
            skin = sheets.load_skin(name)
            out = os.path.join(cls.tmp, name + ".html")
            generate_report(RESULTS, None, out, template_path=os.path.join(
                HERE, "..", "template", "sheet_template.html"),
                stats=sheets.score_skin(RESULTS, skin, mapping), css=skin_css(name))
            run = subprocess.run([NODE, os.path.join(HERE, "dom_run.js"), out],
                                 capture_output=True, text=True, timeout=30)
            if run.returncode:
                raise AssertionError(f"{name}: page script failed\n{run.stderr}")
            cls.dom[name] = json.loads(run.stdout)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_every_skin_draws_every_stat(self):
        for name, dom in self.dom.items():
            with self.subTest(skin=name):
                skin = sheets.load_skin(name)
                html = dom["stats-root"]["innerHTML"]
                for stat in skin["stats"].values():
                    self.assertIn(stat["label"], html)

    def test_the_title_comes_from_the_skin(self):
        for name, dom in self.dom.items():
            with self.subTest(skin=name):
                self.assertEqual(dom["__title"], sheets.load_skin(name)["title"])

    def test_a_moderate_stakes_finding_never_reaches_the_open_sheet(self):
        for _, dom in self.dom.items():
            with self.subTest(skin=_):
                for el in OPEN_IDS:
                    self.assertNotIn("rs3135388", dom.get(el, {}).get("innerHTML", ""), el)
                    self.assertNotIn("sclerosis", dom.get(el, {}).get("innerHTML", ""), el)

    def test_a_moderate_stakes_finding_waits_behind_the_reveal(self):
        for _, dom in self.dom.items():
            with self.subTest(skin=_):
                self.assertTrue(dom["med-root"]["hidden"])
                self.assertIn("Multiple sclerosis HLA association", dom["med-root"]["innerHTML"])
                self.assertIn("Show this result to whoever prescribes for you",
                              dom["med-root"]["innerHTML"])

    def test_a_position_flagged_anywhere_stays_off_the_open_sheet(self):
        for name, dom in self.dom.items():
            with self.subTest(skin=name):
                for el in OPEN_IDS:
                    self.assertNotIn("rs2231142", dom.get(el, {}).get("innerHTML", ""), el)
                self.assertIn("Uric acid &amp; gout tendency", dom["med-root"]["innerHTML"])
                self.assertIn("Allopurinol dosing", dom["med-root"]["innerHTML"])

    def test_user_text_is_escaped_everywhere(self):
        for _, dom in self.dom.items():
            with self.subTest(skin=_):
                for el, state in dom.items():
                    if isinstance(state, dict):
                        self.assertNotIn("<img", state["innerHTML"], el)

    def test_a_non_http_citation_is_not_linked(self):
        for _, dom in self.dom.items():
            with self.subTest(skin=_):
                med = dom["med-root"]["innerHTML"]
                self.assertNotIn("javascript:", med)
                self.assertIn('href="https://cpicpgx.org"', med)

    def test_a_bad_admixture_value_draws_nothing(self):
        for _, dom in self.dom.items():
            with self.subTest(skin=_):
                self.assertEqual(dom.get("admixture", {}).get("innerHTML", ""), "")


@unittest.skipUnless(NODE, "node is not installed")
class TestHarness(unittest.TestCase):
    def test_a_missing_render_target_fails_the_page_as_a_browser_would(self):
        """Guards the harness itself: it must not invent elements the page lacks."""
        tmp = tempfile.mkdtemp()
        try:
            src = os.path.join(HERE, "..", "template", "sheet_template.html")
            with open(src, encoding="utf-8") as f:
                broken = f.read().replace('<div id="stats-root"></div>', "")
            template = os.path.join(tmp, "broken.html")
            with open(template, "w", encoding="utf-8") as f:
                f.write(broken)
            skin = sheets.load_skin("terminal")
            out = os.path.join(tmp, "out.html")
            generate_report(RESULTS, None, out, template_path=template,
                            stats=sheets.score_skin(RESULTS, skin, sheets.load_mapping()))
            run = subprocess.run([NODE, os.path.join(HERE, "dom_run.js"), out],
                                 capture_output=True, text=True, timeout=30)
            self.assertNotEqual(run.returncode, 0)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


@unittest.skipUnless(NODE, "node is not installed")
class TestRenderedMonograph(unittest.TestCase):
    def test_the_main_report_escapes_admixture_and_citations(self):
        tmp = tempfile.mkdtemp()
        try:
            results_path = os.path.join(tmp, "r.json")
            with open(results_path, "w", encoding="utf-8") as f:
                json.dump(RESULTS, f)
            out = os.path.join(tmp, "report.html")
            with contextlib.redirect_stdout(io.StringIO()):
                main([results_path, "--out", out])
            run = subprocess.run([NODE, os.path.join(HERE, "dom_run.js"), out],
                                 capture_output=True, text=True, timeout=30)
            self.assertEqual(run.returncode, 0, run.stderr)
            dom = json.loads(run.stdout)
            self.assertFalse(dom["rules-note"]["hidden"], "rule-written summaries not disclosed")
            self.assertTrue(dom["intro"]["textContent"].startswith("This report reads"))
            for el, state in dom.items():
                if isinstance(state, dict):
                    self.assertNotIn("<img", state["innerHTML"], el)
                    self.assertNotIn("javascript:", state["innerHTML"], el)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
