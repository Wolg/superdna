"""Tests for deep mode: ClinVar/PharmGKB loaders and analyzer integration."""
import os
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

from analyze import analyze_genome  # noqa: E402
from parse import parse_genome  # noqa: E402
from setup_deep import load_clinvar, load_pgx  # noqa: E402

CLINVAR_TSV = "\t".join([
    "#AlleleID", "Type", "Name", "GeneSymbol", "ClinicalSignificance", "ClinSigSimple",
    "LastEvaluated", "RS# (dbSNP)", "nsv/esv (dbVar)", "RCVaccession", "PhenotypeIDS",
    "PhenotypeList", "Origin", "OriginSimple", "Assembly", "ChromosomeAccession",
    "Chromosome", "Start", "Stop", "ReferenceAllele", "AlternateAllele", "Cytogenetic",
    "ReviewStatus", "NumberSubmitters", "Guidelines", "TestedInGTR", "OtherIDs",
    "SubmitterCategories", "VariationID", "PositionVCF", "ReferenceAlleleVCF",
    "AlternateAlleleVCF", "SomaticClinicalImpact", "SomaticClinicalImpactLastEvaluated",
    "ReviewStatusClinicalImpact", "Oncogenicity", "OncogenicityLastEvaluated",
    "ReviewStatusOncogenicity",
]) + "\n" + "\n".join([
    # pathogenic, GRCh37, criteria met -> kept
    "\t".join(["1", "single nucleotide variant", "n1", "HBB", "Pathogenic", "1", "-",
               "334", "-", "-", "-", "Sickle cell disease", "-", "-", "GRCh37", "-",
               "11", "5248232", "5248232", "T", "A", "-",
               "criteria provided, multiple submitters, no conflicts", "5", "-", "-", "-",
               "3", "9", "5248232", "T", "A", "-", "-", "-", "-", "-", "-"]),
    # benign -> dropped
    "\t".join(["2", "single nucleotide variant", "n2", "GENE2", "Benign", "0", "-",
               "555", "-", "-", "-", "Nothing", "-", "-", "GRCh37", "-",
               "1", "100", "100", "A", "G", "-",
               "criteria provided, multiple submitters, no conflicts", "5", "-", "-", "-",
               "3", "10", "100", "A", "G", "-", "-", "-", "-", "-", "-"]),
    # GRCh38 duplicate row -> dropped (we key on GRCh37)
    "\t".join(["1", "single nucleotide variant", "n1", "HBB", "Pathogenic", "1", "-",
               "334", "-", "-", "-", "Sickle cell disease", "-", "-", "GRCh38", "-",
               "11", "5227002", "5227002", "T", "A", "-",
               "criteria provided, multiple submitters, no conflicts", "5", "-", "-", "-",
               "3", "9", "5227002", "T", "A", "-", "-", "-", "-", "-", "-"]),
    # pathogenic but no rsid -> dropped
    "\t".join(["3", "single nucleotide variant", "n3", "GENE3", "Pathogenic", "1", "-",
               "-1", "-", "-", "-", "Some disease", "-", "-", "GRCh37", "-",
               "2", "200", "200", "C", "T", "-",
               "criteria provided, multiple submitters, no conflicts", "5", "-", "-", "-",
               "3", "11", "200", "C", "T", "-", "-", "-", "-", "-", "-"]),
    # pathogenic, no assertion criteria -> dropped
    "\t".join(["4", "single nucleotide variant", "n4", "GENE4", "Pathogenic", "1", "-",
               "777", "-", "-", "-", "Weak disease", "-", "-", "GRCh37", "-",
               "3", "300", "300", "G", "A", "-",
               "no assertion criteria provided", "1", "-", "-", "-",
               "3", "12", "300", "G", "A", "-", "-", "-", "-", "-", "-"]),
])

PGX_ANN = "\t".join([
    "Clinical Annotation ID", "Variant/Haplotypes", "Gene", "Level of Evidence",
    "Level Override", "Level Modifiers", "Score", "Phenotype Category",
    "PMID Count", "Evidence Count", "Drug(s)", "Phenotype(s)",
    "Latest History Date (YYYY-MM-DD)", "URL", "Specialty Population",
]) + "\n" + "\n".join([
    "\t".join(["981755803", "rs4244285", "CYP2C19", "1A", "", "", "80.0", "Efficacy",
               "10", "20", "clopidogrel", "Cardiovascular Diseases", "2024-01-01",
               "https://www.pharmgkb.org/clinicalAnnotation/981755803", ""]),
    "\t".join(["999", "rs1111", "GENEX", "3", "", "", "1.0", "Other",
               "1", "1", "drugx", "", "2024-01-01", "https://example.org", ""]),
    # duplicate pair for rs4244285+clopidogrel with reassuring text (dedupe target)
    "\t".join(["777", "rs4244285", "CYP2C19", "1A", "", "", "10.0", "Other",
               "1", "1", "clopidogrel", "", "2024-01-01", "https://example.org/777", ""]),
    # level 2A row (excluded by default)
    "\t".join(["555", "rs334", "HBB", "2A", "", "", "5.0", "Toxicity",
               "2", "2", "hydroxyurea", "", "2024-01-01", "https://example.org/555", ""]),
    # normal-function 1A row (collapses into normals list)
    "\t".join(["333", "rs334", "HBB", "1A", "", "", "50.0", "Toxicity",
               "5", "5", "capecitabine", "", "2024-01-01", "https://example.org/333", ""]),
])

PGX_ALLELES = "\t".join([
    "Clinical Annotation ID", "Genotype/Allele", "Annotation Text", "Allele Function",
]) + "\n" + "\n".join([
    "\t".join(["981755803", "AA", "Poor metabolizer; clopidogrel likely ineffective", ""]),
    "\t".join(["981755803", "AG", "Intermediate metabolizer; reduced clopidogrel activation", ""]),
    "\t".join(["981755803", "GG", "Normal metabolizer", ""]),
    "\t".join(["999", "TT", "irrelevant low-level row", ""]),
    "\t".join(["777", "AG", "Both variants are assigned normal function by CPIC. Patients may have standard outcomes.", ""]),
    "\t".join(["555", "AT", "may have increased risk of something (preliminary)", ""]),
    "\t".join(["333", "AT", "Both variants of rs334 are assigned normal function by CPIC. Patients with the AT genotype have standard risk.", ""]),
])

GENOME_CSV = """\
##fileformat=MyHeritage
RSID,CHROMOSOME,POSITION,RESULT
"rs334","11","5248232","AT"
"rs4244285","10","96541616","AG"
"rs999999","1","1","CC"
"""


def build_db(tmp):
    db = os.path.join(tmp, "deep.sqlite")
    conn = sqlite3.connect(db)
    clinvar_path = os.path.join(tmp, "variant_summary.txt")
    with open(clinvar_path, "w") as f:
        f.write(CLINVAR_TSV)
    ann = os.path.join(tmp, "clinical_annotations.tsv")
    alleles = os.path.join(tmp, "clinical_ann_alleles.tsv")
    with open(ann, "w") as f:
        f.write(PGX_ANN)
    with open(alleles, "w") as f:
        f.write(PGX_ALLELES)
    n_clinvar = load_clinvar(conn, clinvar_path)
    n_pgx = load_pgx(conn, ann, alleles)
    conn.commit()
    return db, n_clinvar, n_pgx


class TestLoaders(unittest.TestCase):
    def test_clinvar_filtering(self):
        tmp = tempfile.mkdtemp()
        db, n_clinvar, _ = build_db(tmp)
        self.assertEqual(n_clinvar, 1)
        rows = sqlite3.connect(db).execute("SELECT rsid, gene, alt, condition FROM clinvar").fetchall()
        self.assertEqual(rows, [("rs334", "HBB", "A", "Sickle cell disease")])

    def test_pgx_keeps_high_level_only(self):
        tmp = tempfile.mkdtemp()
        db, _, n_pgx = build_db(tmp)
        rows = sqlite3.connect(db).execute(
            "SELECT rsid, genotype, drugs, level FROM pgx").fetchall()
        self.assertEqual(len(rows), 6)  # level-3 annotation (id 999) dropped
        self.assertTrue(all(r[3] in ("1A", "2A") for r in rows))


class TestPgxSignalClassifier(unittest.TestCase):
    """Real PharmGKB phrasings: reassurance collapses, actionable stays."""

    def test_noncarrier_comparative_reassurance_collapses(self):
        from analyze import _pgx_has_signal
        self.assertFalse(_pgx_has_signal(
            "The T allele is assigned decreased function by CPIC. Patients with the CC "
            "genotype and cancer may have a decreased, but not absent, risk and reduced "
            "severity of drug toxicity as compared to patients with the CT or TT genotype."))

    def test_increased_enzyme_activity_reassurance_collapses(self):
        from analyze import _pgx_has_signal
        self.assertFalse(_pgx_has_signal(
            "Patients with the TT genotype may have increased activity of DPYD as "
            "compared to patients with the AT or AA genotype."))

    def test_dose_change_is_signal(self):
        from analyze import _pgx_has_signal
        self.assertTrue(_pgx_has_signal(
            "Patients with the CG genotype may require a lower dose of warfarin."))

    def test_increased_risk_is_signal(self):
        from analyze import _pgx_has_signal
        self.assertTrue(_pgx_has_signal(
            "Patients with the CT genotype and inflammatory bowel diseases who are "
            "treated with azathioprine may have an increased risk of myelosuppression."))

    def test_metabolizer_status_is_signal(self):
        from analyze import _pgx_has_signal
        self.assertTrue(_pgx_has_signal(
            "Intermediate metabolizer; reduced clopidogrel activation"))


class TestDeepAnalysis(unittest.TestCase):
    def make_genome(self, tmp):
        path = os.path.join(tmp, "g.csv")
        with open(path, "w") as f:
            f.write(GENOME_CSV)
        return parse_genome(path)

    def test_deep_health_gated_by_default(self):
        tmp = tempfile.mkdtemp()
        db, _, _ = build_db(tmp)
        genome = self.make_genome(tmp)
        markers = os.path.join(tmp, "empty_markers")
        os.mkdir(markers)
        r = analyze_genome(genome, markers, deep_db=db)
        self.assertNotIn("deep_health", r["findings"])
        self.assertIn("deep-health", r["gated_available"])

    def test_deep_health_with_consent_flags_alt_carrier(self):
        tmp = tempfile.mkdtemp()
        db, _, _ = build_db(tmp)
        genome = self.make_genome(tmp)
        markers = os.path.join(tmp, "empty_markers")
        os.mkdir(markers)
        r = analyze_genome(genome, markers, gated_topics={"deep-health"}, deep_db=db)
        hits = r["findings"]["deep_health"]
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["rsid"], "rs334")
        self.assertIn("Sickle cell disease", hits[0]["summary"])
        self.assertEqual(hits[0]["genotype"], "AT")

    def test_partial_or_empty_deep_db_is_skipped_gracefully(self):
        """A half-built deep.sqlite (e.g. download in progress) must not crash analysis."""
        tmp = tempfile.mkdtemp()
        empty_db = os.path.join(tmp, "deep.sqlite")
        open(empty_db, "w").close()
        genome = self.make_genome(tmp)
        markers = os.path.join(tmp, "empty_markers")
        os.mkdir(markers)
        r = analyze_genome(genome, markers, deep_db=empty_db)
        self.assertNotIn("deep_health", r["findings"])
        self.assertNotIn("deep_pgx", r["findings"])
        self.assertNotIn("deep-health", r["gated_available"])

    def test_deep_pgx_matches_genotype_ungated(self):
        tmp = tempfile.mkdtemp()
        db, _, _ = build_db(tmp)
        genome = self.make_genome(tmp)
        markers = os.path.join(tmp, "empty_markers")
        os.mkdir(markers)
        r = analyze_genome(genome, markers, deep_db=db)
        hits = r["findings"]["deep_pgx"]
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["genotype"], "AG")
        self.assertIn("Intermediate metabolizer", hits[0]["summary"])

    def test_deep_pgx_excludes_level_2_by_default(self):
        tmp = tempfile.mkdtemp()
        db, _, _ = build_db(tmp)
        genome = self.make_genome(tmp)
        markers = os.path.join(tmp, "empty_markers")
        os.mkdir(markers)
        r = analyze_genome(genome, markers, deep_db=db)
        drugs = [f["gene"] for f in r["findings"]["deep_pgx"]]
        self.assertNotIn("hydroxyurea", drugs)

    def test_deep_pgx_levels_param_widens_coverage(self):
        tmp = tempfile.mkdtemp()
        db, _, _ = build_db(tmp)
        genome = self.make_genome(tmp)
        markers = os.path.join(tmp, "empty_markers")
        os.mkdir(markers)
        r = analyze_genome(genome, markers, deep_db=db,
                           pgx_levels=frozenset({"1A", "1B", "2A", "2B"}))
        drugs = [f["gene"] for f in r["findings"]["deep_pgx"]]
        self.assertIn("hydroxyurea", drugs)

    def test_deep_pgx_dedupes_pair_preferring_signal_over_reassurance(self):
        """Two rows for rs4244285+clopidogrel: the informative one wins, once."""
        tmp = tempfile.mkdtemp()
        db, _, _ = build_db(tmp)
        genome = self.make_genome(tmp)
        markers = os.path.join(tmp, "empty_markers")
        os.mkdir(markers)
        r = analyze_genome(genome, markers, deep_db=db)
        clopi = [f for f in r["findings"]["deep_pgx"] if f["gene"] == "clopidogrel"]
        self.assertEqual(len(clopi), 1)
        self.assertIn("Intermediate metabolizer", clopi[0]["summary"])

    def test_deep_pgx_normal_function_rows_collapse(self):
        tmp = tempfile.mkdtemp()
        db, _, _ = build_db(tmp)
        genome = self.make_genome(tmp)
        markers = os.path.join(tmp, "empty_markers")
        os.mkdir(markers)
        r = analyze_genome(genome, markers, deep_db=db)
        drugs = [f["gene"] for f in r["findings"].get("deep_pgx", [])]
        self.assertNotIn("capecitabine", drugs)
        self.assertIn("capecitabine", r["deep_pgx_normals"])


if __name__ == "__main__":
    unittest.main()
