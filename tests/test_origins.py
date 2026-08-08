"""Tests for haplogroup assignment (haplogroup.py) and admixture estimation (admixture.py)."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

from admixture import estimate_admixture  # noqa: E402
from haplogroup import assign_y, assign_mt  # noqa: E402
from parse import parse_genome  # noqa: E402

TREE = [
    {"name": "K", "marker": "M9", "rsid": "rs_k", "derived": "G", "parent": None, "support_only": True},
    {"name": "R1a", "marker": "M198", "rsid": "rs_r1a", "derived": "T", "parent": "K", "story": "steppe"},
    {"name": "R1a-M417", "marker": "M417", "rsid": "rs_m417", "derived": "A", "parent": "R1a", "story": "corded ware"},
    {"name": "R1b", "marker": "M343", "rsid": "rs_r1b", "derived": "A", "parent": "K", "story": "west"},
    {"name": "I1", "marker": "M253", "rsid": "rs_i1", "derived": "T", "parent": None, "story": "nordic"},
]


def genome_from(rows):
    lines = ["##fileformat=MyHeritage", "RSID,CHROMOSOME,POSITION,RESULT"]
    lines += ['"%s","%s","%s","%s"' % r for r in rows]
    fd, path = tempfile.mkstemp(suffix=".csv")
    with os.fdopen(fd, "w") as f:
        f.write("\n".join(lines) + "\n")
    return parse_genome(path)


def write_tree(tree):
    fd, path = tempfile.mkstemp(suffix=".json")
    with os.fdopen(fd, "w") as f:
        json.dump(tree, f)
    return path


class TestYHaplogroup(unittest.TestCase):
    def test_assigns_deepest_derived_node(self):
        g = genome_from([
            ("rs_k", "Y", "1", "GG"),
            ("rs_r1a", "Y", "2", "TT"),
            ("rs_m417", "Y", "3", "AA"),
            ("rs_r1b", "Y", "4", "CC"),
            ("rs_i1", "Y", "5", "CC"),
        ])
        result = assign_y(g, write_tree(TREE))
        self.assertEqual(result["haplogroup"], "R1a-M417")
        self.assertEqual(result["confidence"], "high")
        self.assertIn("R1a", result["chain"])

    def test_support_only_node_never_assigned(self):
        g = genome_from([("rs_k", "Y", "1", "GG")])
        result = assign_y(g, write_tree(TREE))
        self.assertIsNone(result["haplogroup"])

    def test_conflicting_derived_calls_lower_confidence(self):
        g = genome_from([
            ("rs_r1a", "Y", "2", "TT"),
            ("rs_i1", "Y", "5", "TT"),
        ])
        result = assign_y(g, write_tree(TREE))
        self.assertEqual(result["confidence"], "low")
        self.assertTrue(result["conflicts"])

    def test_female_genome_reports_unavailable(self):
        g = genome_from([("rs1", "1", "100", "AA")])
        result = assign_y(g, write_tree(TREE))
        self.assertIsNone(result["haplogroup"])
        self.assertIn("no Y", result["reason"])


class TestMtHaplogroup(unittest.TestCase):
    def test_no_mt_markers_reports_unavailable(self):
        g = genome_from([("rs1", "1", "100", "AA")])
        result = assign_mt(g, write_tree([]))
        self.assertIsNone(result["haplogroup"])
        self.assertIn("mitochondrial", result["reason"])


class TestAdmixture(unittest.TestCase):
    def make_panel(self, markers):
        fd, path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w") as f:
            json.dump({"populations": {"A": "PopA", "B": "PopB"}, "markers": markers}, f)
        return path

    def test_pure_population_detected(self):
        markers = [
            {"rsid": "rs%d" % i, "allele": "A", "freq": {"A": 0.99, "B": 0.01}}
            for i in range(20)
        ]
        g = genome_from([("rs%d" % i, "1", str(i), "AA") for i in range(20)])
        result = estimate_admixture(g, self.make_panel(markers))
        self.assertGreater(result["proportions"]["A"], 0.9)
        self.assertEqual(result["markers_used"], 20)

    def test_mixed_ancestry_detected(self):
        markers = [
            {"rsid": "rs%d" % i, "allele": "A", "freq": {"A": 0.99, "B": 0.01}}
            for i in range(40)
        ]
        # heterozygous everywhere: one chromosome set matches A, the other B
        g = genome_from([("rs%d" % i, "1", str(i), "AG") for i in range(40)])
        result = estimate_admixture(g, self.make_panel(markers))
        self.assertGreater(result["proportions"]["A"], 0.3)
        self.assertGreater(result["proportions"]["B"], 0.3)

    def test_markers_missing_from_genome_are_skipped(self):
        markers = [
            {"rsid": "rs0", "allele": "A", "freq": {"A": 0.99, "B": 0.01}},
            {"rsid": "rs_absent", "allele": "A", "freq": {"A": 0.99, "B": 0.01}},
        ]
        g = genome_from([("rs0", "1", "1", "AA")])
        result = estimate_admixture(g, self.make_panel(markers))
        self.assertEqual(result["markers_used"], 1)


if __name__ == "__main__":
    unittest.main()
