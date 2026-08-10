"""Deep mode setup: download ClinVar and PharmGKB, build cache/deep.sqlite.

Everything is downloaded TO the user's machine; nothing is uploaded.
Run once: python3 scripts/setup_deep.py
"""
import csv
import gzip
import io
import os
import sqlite3
import sys
import urllib.request
import zipfile

CLINVAR_URL = "https://ftp.ncbi.nlm.nih.gov/pub/clinvar/tab_delimited/variant_summary.txt.gz"
# api.pharmgkb.org does not resolve on some networks; s3.pgkb.org serves the same files
PHARMGKB_URLS = (
    "https://api.pharmgkb.org/v1/download/file/data/clinicalAnnotations.zip",
    "https://s3.pgkb.org/data/clinicalAnnotations.zip",
)

CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cache")

_KEEP_SIG = ("Pathogenic", "Likely pathogenic", "Pathogenic/Likely pathogenic")
# Two stars and up. Single-submitter assertions are excluded rather than labelled:
# stacked on the ~40% array false-positive rate for rare variants, one unreviewed
# submission produces a "pathogenic" card that no lay reader can weigh correctly.
_KEEP_REVIEW = (
    "practice guideline",
    "reviewed by expert panel",
    "criteria provided, multiple submitters, no conflicts",
)
_KEEP_LEVELS = ("1A", "1B", "2A", "2B")


def load_clinvar(conn, path):
    """Load a variant_summary.txt (optionally .gz) into the clinvar table.

    Keeps GRCh37 single-nucleotide variants with an rsID, pathogenic-class
    significance and at least multi-submitter assertion criteria (2 stars).
    """
    conn.execute("DROP TABLE IF EXISTS clinvar")
    conn.execute("""CREATE TABLE clinvar
        (rsid TEXT, gene TEXT, condition TEXT, significance TEXT,
         review TEXT, ref TEXT, alt TEXT)""")
    opener = gzip.open if path.endswith(".gz") else open
    n = 0
    with opener(path, "rt", encoding="utf-8", errors="replace") as f:
        reader = csv.DictReader(f, delimiter="\t")
        reader.fieldnames = [fn.lstrip("#") for fn in reader.fieldnames]
        for row in reader:
            if row.get("Assembly") != "GRCh37":
                continue
            if row.get("Type") != "single nucleotide variant":
                continue
            rs = row.get("RS# (dbSNP)", "-1")
            if not rs or rs in ("-1", "-"):
                continue
            if row.get("ClinicalSignificance") not in _KEEP_SIG:
                continue
            if row.get("ReviewStatus") not in _KEEP_REVIEW:
                continue
            conn.execute("INSERT INTO clinvar VALUES (?,?,?,?,?,?,?)", (
                "rs" + rs, row.get("GeneSymbol", ""), row.get("PhenotypeList", ""),
                row.get("ClinicalSignificance", ""), row.get("ReviewStatus", ""),
                row.get("ReferenceAlleleVCF", ""), row.get("AlternateAlleleVCF", "")))
            n += 1
    conn.execute("CREATE INDEX IF NOT EXISTS idx_clinvar_rsid ON clinvar(rsid)")
    return n


def load_pgx(conn, annotations_path, alleles_path):
    """Load PharmGKB clinical annotations (levels 1A-2B) joined with per-genotype text."""
    conn.execute("DROP TABLE IF EXISTS pgx")
    conn.execute("""CREATE TABLE pgx
        (rsid TEXT, genotype TEXT, level TEXT, drugs TEXT, phenotype TEXT, text TEXT, url TEXT)""")
    keep = {}
    with open(annotations_path, encoding="utf-8", errors="replace") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            variant = row.get("Variant/Haplotypes", "")
            if not variant.startswith("rs"):
                continue
            if row.get("Level of Evidence") not in _KEEP_LEVELS:
                continue
            keep[row["Clinical Annotation ID"]] = row
    n = 0
    with open(alleles_path, encoding="utf-8", errors="replace") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            ann = keep.get(row.get("Clinical Annotation ID"))
            if not ann:
                continue
            genotype = row.get("Genotype/Allele", "")
            if not (1 <= len(genotype) <= 2 and genotype.isalpha()):
                continue
            conn.execute("INSERT INTO pgx VALUES (?,?,?,?,?,?,?)", (
                ann["Variant/Haplotypes"], "".join(sorted(genotype.upper())),
                ann.get("Level of Evidence", ""), ann.get("Drug(s)", ""),
                ann.get("Phenotype Category", ""), row.get("Annotation Text", ""),
                ann.get("URL", "")))
            n += 1
    conn.execute("CREATE INDEX IF NOT EXISTS idx_pgx_rsid ON pgx(rsid)")
    return n


def _download(url, dest):
    print(f"downloading {url} ...", file=sys.stderr)
    req = urllib.request.Request(url, headers={"User-Agent": "superdna-skill/1.0"})
    with urllib.request.urlopen(req, timeout=120) as r, open(dest, "wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
            print(".", end="", file=sys.stderr, flush=True)
    print(" done", file=sys.stderr)


def main():
    os.makedirs(CACHE, exist_ok=True)
    db_path = os.path.join(CACHE, "deep.sqlite")
    build_path = db_path + ".building"
    if os.path.exists(build_path):
        os.remove(build_path)
    conn = sqlite3.connect(build_path)

    ok = []
    try:
        clinvar_gz = os.path.join(CACHE, "variant_summary.txt.gz")
        if not os.path.exists(clinvar_gz):
            _download(CLINVAR_URL, clinvar_gz)
        n = load_clinvar(conn, clinvar_gz)
        conn.commit()
        print(f"clinvar: {n} pathogenic GRCh37 SNVs indexed", file=sys.stderr)
        ok.append("clinvar")
    except Exception as e:
        print(f"clinvar FAILED ({e}) — continuing without it", file=sys.stderr)

    try:
        pgx_zip = os.path.join(CACHE, "clinicalAnnotations.zip")
        if not os.path.exists(pgx_zip):
            last_err = None
            for url in PHARMGKB_URLS:
                try:
                    _download(url, pgx_zip)
                    break
                except Exception as e:  # noqa: PERF203 — try the mirror
                    last_err = e
            else:
                raise last_err
        with zipfile.ZipFile(pgx_zip) as z:
            ann = os.path.join(CACHE, "clinical_annotations.tsv")
            alleles = os.path.join(CACHE, "clinical_ann_alleles.tsv")
            for member, dest in (("clinical_annotations.tsv", ann), ("clinical_ann_alleles.tsv", alleles)):
                with z.open(member) as src, open(dest, "wb") as out:
                    out.write(src.read())
        n = load_pgx(conn, ann, alleles)
        conn.commit()
        print(f"pharmgkb: {n} genotype-level clinical annotations indexed", file=sys.stderr)
        ok.append("pgx")
    except Exception as e:
        print(f"pharmgkb FAILED ({e}) — continuing without it", file=sys.stderr)

    conn.close()
    if not ok:
        print("nothing succeeded; deep mode not installed", file=sys.stderr)
        sys.exit(1)
    # both tables must exist for the analyzer to accept the DB
    conn = sqlite3.connect(build_path)
    for table, ddl in (("clinvar", "(rsid TEXT, gene TEXT, condition TEXT, significance TEXT, review TEXT, ref TEXT, alt TEXT)"),
                       ("pgx", "(rsid TEXT, genotype TEXT, level TEXT, drugs TEXT, phenotype TEXT, text TEXT, url TEXT)")):
        conn.execute(f"CREATE TABLE IF NOT EXISTS {table} {ddl}")
    conn.commit()
    conn.close()
    os.replace(build_path, db_path)  # atomic: readers never see a half-built DB
    print(f"deep mode ready: {db_path}", file=sys.stderr)


if __name__ == "__main__":
    main()
