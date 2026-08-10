"""Tests for scripts/analyze.py — curated-marker interpretation with consent gating."""
import glob
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

from analyze import analyze_genome  # noqa: E402
from parse import parse_genome  # noqa: E402

GENOME_CSV = """\
##fileformat=MyHeritage
RSID,CHROMOSOME,POSITION,RESULT
"rs4988235","2","136608646","TT"
"rs429358","19","45411941","TT"
"rs7412","19","45412079","CT"
"rs762551","15","75041917","AC"
"""

MARKERS = {
    "nutrition": [
        {
            "rsid": "rs4988235",
            "gene": "MCM6/LCT",
            "trait": "Lactose tolerance",
            "stakes": "low",
            "genotypes": {
                "TT": {"summary": "Likely lactose tolerant", "effect": "typical"},
                "CT": {"summary": "Likely lactose tolerant (one copy)", "effect": "typical"},
                "CC": {"summary": "Likely lactose intolerant as adult", "effect": "notable"},
            },
            "citations": [{"label": "PMID 11788828", "url": "https://pubmed.ncbi.nlm.nih.gov/11788828/"}],
        },
        {
            "rsid": "rs182549",
            "gene": "MCM6",
            "trait": "Lactase persistence (secondary)",
            "stakes": "low",
            "genotypes": {"TT": {"summary": "x", "effect": "typical"}},
            "citations": [],
        },
        {
            "rsid": "rs762551",
            "gene": "CYP1A2",
            "trait": "Caffeine metabolism",
            "stakes": "low",
            "genotypes": {
                "AA": {"summary": "Fast metabolizer", "effect": "typical"},
                "AC": {"summary": "Slower metabolizer", "effect": "notable"},
            },
            "citations": [],
        },
    ],
    "health": [
        {
            "combo": ["rs429358", "rs7412"],
            "gene": "APOE",
            "trait": "APOE type (Alzheimer's risk)",
            "stakes": "high",
            "gate_topic": "alzheimers",
            "genotypes": {
                "TT+CT": {"summary": "APOE e2/e3", "effect": "notable"},
                "TT+CC": {"summary": "APOE e3/e3", "effect": "typical"},
            },
            "citations": [],
        },
    ],
}


def make_env():
    tmp = tempfile.mkdtemp()
    genome_path = os.path.join(tmp, "g.csv")
    with open(genome_path, "w") as f:
        f.write(GENOME_CSV)
    markers_dir = os.path.join(tmp, "markers")
    os.mkdir(markers_dir)
    for category, markers in MARKERS.items():
        with open(os.path.join(markers_dir, category + ".json"), "w") as f:
            json.dump(markers, f)
    return parse_genome(genome_path), markers_dir


class TestAnalyze(unittest.TestCase):
    def setUp(self):
        self.genome, self.markers_dir = make_env()

    def test_simple_marker_interpreted(self):
        r = analyze_genome(self.genome, self.markers_dir)
        lactose = [f for f in r["findings"]["nutrition"] if f["rsid"] == "rs4988235"][0]
        self.assertEqual(lactose["genotype"], "TT")
        self.assertEqual(lactose["summary"], "Likely lactose tolerant")
        self.assertEqual(lactose["citations"][0]["label"], "PMID 11788828")

    def test_action_absent_on_a_typical_result(self):
        """A next-step prompt on a reassuring result is how a flag becomes noise."""
        r = analyze_genome(self.genome, self.markers_dir)
        lactose = [f for f in r["findings"]["nutrition"] if f["rsid"] == "rs4988235"][0]
        self.assertEqual(lactose["effect"], "typical")
        self.assertIsNone(lactose["action"])

    def test_action_reaches_the_finding(self):
        markers = json.loads(json.dumps(MARKERS))
        markers["nutrition"][0]["genotypes"]["TT"] = {
            "summary": "x", "effect": "notable", "action": "prescriber"}
        with open(os.path.join(self.markers_dir, "nutrition.json"), "w") as f:
            json.dump(markers["nutrition"], f)
        r = analyze_genome(self.genome, self.markers_dir)
        lactose = [f for f in r["findings"]["nutrition"] if f["rsid"] == "rs4988235"][0]
        self.assertEqual(lactose["action"], "prescriber")

    def test_curated_markers_never_flag_a_typical_genotype(self):
        """Invariant over the shipped corpus, not the fixture."""
        real = os.path.join(os.path.dirname(__file__), "..", "data", "markers")
        for path in glob.glob(os.path.join(real, "*.json")):
            for marker in json.load(open(path, encoding="utf-8")):
                for gt, entry in marker["genotypes"].items():
                    if entry.get("action"):
                        self.assertIn(entry["action"], {"prescriber", "counselor", "planning"})
                        self.assertNotEqual(entry["effect"], "typical",
                                            f"{marker.get('rsid')} {gt}")

    def test_marker_not_on_chip_reported_not_covered(self):
        r = analyze_genome(self.genome, self.markers_dir)
        self.assertIn("rs182549", r["not_covered"])
        traits = [f["rsid"] for f in r["findings"]["nutrition"]]
        self.assertNotIn("rs182549", traits)

    def test_gated_marker_excluded_by_default(self):
        r = analyze_genome(self.genome, self.markers_dir)
        self.assertNotIn("health", r["findings"])
        self.assertEqual(r["gated_available"], ["alzheimers"])

    def test_gated_marker_included_with_consent(self):
        r = analyze_genome(self.genome, self.markers_dir, gated_topics={"alzheimers"})
        apoe = r["findings"]["health"][0]
        self.assertEqual(apoe["genotype"], "TT+CT")
        self.assertEqual(apoe["summary"], "APOE e2/e3")
        self.assertEqual(r["gated_available"], [])

    def test_combo_uses_rsids_order_for_genotype_key(self):
        r = analyze_genome(self.genome, self.markers_dir, gated_topics={"alzheimers"})
        apoe = r["findings"]["health"][0]
        self.assertEqual(apoe["rsid"], "rs429358+rs7412")

    def test_unknown_genotype_reported_honestly(self):
        # rs762551 is AC in genome; drop AC from the table so genotype is unlisted
        markers = json.loads(json.dumps(MARKERS))
        del markers["nutrition"][2]["genotypes"]["AC"]
        tmp = tempfile.mkdtemp()
        with open(os.path.join(tmp, "nutrition.json"), "w") as f:
            json.dump(markers["nutrition"], f)
        r = analyze_genome(self.genome, tmp)
        caffeine = [f for f in r["findings"]["nutrition"] if f["rsid"] == "rs762551"][0]
        self.assertEqual(caffeine["genotype"], "AC")
        self.assertEqual(caffeine["effect"], "uninterpreted")

    def test_strand_complement_fallback(self):
        """A minus-strand file reporting AA must match a table keyed on TT."""
        markers = [
            {
                "rsid": "rs4988235",
                "gene": "MCM6/LCT",
                "trait": "Lactose tolerance",
                "stakes": "low",
                # table keyed on the OPPOSITE strand from the genome's TT
                "genotypes": {"AA": {"summary": "matched via complement", "effect": "typical"}},
                "citations": [],
            }
        ]
        tmp = tempfile.mkdtemp()
        with open(os.path.join(tmp, "nutrition.json"), "w") as f:
            json.dump(markers, f)
        r = analyze_genome(self.genome, tmp)
        lactose = r["findings"]["nutrition"][0]
        self.assertEqual(lactose["summary"], "matched via complement")

    def test_findings_carry_chromosome_and_position(self):
        r = analyze_genome(self.genome, self.markers_dir)
        lactose = [f for f in r["findings"]["nutrition"] if f["rsid"] == "rs4988235"][0]
        self.assertEqual(lactose["chrom"], "2")
        self.assertEqual(lactose["pos"], 136608646)

    def test_sex_limited_marker_skipped_for_other_sex(self):
        """A sex-specific marker (e.g. PCOS risk) must not render for the other sex."""
        markers = [
            {"rsid": "rs4988235", "gene": "X", "trait": "Male-only trait",
             "stakes": "low", "sex_limit": "male",
             "genotypes": {"TT": {"summary": "x", "effect": "typical"}}, "citations": []},
        ]
        tmp = tempfile.mkdtemp()
        with open(os.path.join(tmp, "hormones.json"), "w") as f:
            json.dump(markers, f)
        r = analyze_genome(self.genome, tmp)  # fixture genome has no Y -> female
        self.assertNotIn("hormones", r["findings"])
        self.assertNotIn("rs4988235", r["not_covered"])

    def test_meta_carries_genome_stats(self):
        r = analyze_genome(self.genome, self.markers_dir)
        self.assertEqual(r["meta"]["format"], "myheritage")
        self.assertIn("called", r["meta"])


import contextlib
import io


def run_main(argv):
    """Run analyze.main with captured stdout/stderr; returns (stdout, stderr)."""
    from analyze import main
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        main(argv)
    return out.getvalue(), err.getvalue()


class TestCliRobustness(unittest.TestCase):
    def test_out_directory_created_if_missing(self):
        """Fresh clones have no reports/ dir; --out must create parents."""
        tmp = tempfile.mkdtemp()
        genome_path = os.path.join(tmp, "g.csv")
        with open(genome_path, "w") as f:
            f.write(GENOME_CSV)
        out = os.path.join(tmp, "does", "not", "exist", "results.json")
        run_main([genome_path, "--out", out])
        self.assertTrue(os.path.exists(out))

    def test_missing_file_gives_one_line_error(self):
        with self.assertRaises(SystemExit) as ctx:
            run_main(["/no/such/file.csv", "--out", "/tmp/x.json"])
        self.assertEqual(ctx.exception.code, 1)

    def test_unrecognized_format_names_supported_formats(self):
        tmp = tempfile.mkdtemp()
        bad = os.path.join(tmp, "garbage.txt")
        with open(bad, "w") as f:
            f.write("hello\nworld\n")
        from analyze import main
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit):
                main([bad, "--out", os.path.join(tmp, "r.json")])
        self.assertIn("MyHeritage", err.getvalue())

    def test_empty_file_described_as_empty(self):
        tmp = tempfile.mkdtemp()
        empty = os.path.join(tmp, "empty.csv")
        open(empty, "w").close()
        from analyze import main
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit):
                main([empty, "--out", os.path.join(tmp, "r.json")])
        self.assertIn("empty", err.getvalue().lower())

    def test_unknown_gated_topic_warns(self):
        tmp = tempfile.mkdtemp()
        genome_path = os.path.join(tmp, "g.csv")
        with open(genome_path, "w") as f:
            f.write(GENOME_CSV)
        _, err = run_main([genome_path, "--out", os.path.join(tmp, "r.json"),
                           "--gated", "alzheimer"])  # typo: missing 's'
        self.assertIn("alzheimer", err)
        self.assertIn("unknown", err.lower())


class TestCli(unittest.TestCase):
    def test_main_writes_results_json(self):
        genome, markers_dir = make_env()
        tmp = tempfile.mkdtemp()
        out = os.path.join(tmp, "results.json")
        genome_path = os.path.join(tmp, "g.csv")
        with open(genome_path, "w") as f:
            f.write(GENOME_CSV)
        run_main([genome_path, "--markers", markers_dir, "--out", out])
        with open(out) as f:
            results = json.load(f)
        self.assertIn("findings", results)
        self.assertIn("nutrition", results["findings"])

    def test_main_gated_flag(self):
        genome, markers_dir = make_env()
        tmp = tempfile.mkdtemp()
        out = os.path.join(tmp, "results.json")
        genome_path = os.path.join(tmp, "g.csv")
        with open(genome_path, "w") as f:
            f.write(GENOME_CSV)
        run_main([genome_path, "--markers", markers_dir, "--out", out, "--gated", "alzheimers"])
        with open(out) as f:
            results = json.load(f)
        self.assertIn("health", results["findings"])

    def test_main_includes_origins(self):
        genome, markers_dir = make_env()
        tmp = tempfile.mkdtemp()
        out = os.path.join(tmp, "results.json")
        genome_path = os.path.join(tmp, "g.csv")
        with open(genome_path, "w") as f:
            f.write(GENOME_CSV)
        run_main([genome_path, "--markers", markers_dir, "--out", out])
        with open(out) as f:
            results = json.load(f)
        self.assertIn("origins", results)
        self.assertIn("y_haplogroup", results["origins"])
        self.assertIn("mt_haplogroup", results["origins"])
        self.assertIn("admixture", results["origins"])


if __name__ == "__main__":
    unittest.main()
