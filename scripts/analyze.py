"""Interpret a parsed genome against the curated marker files.

Consent gating is enforced HERE, not at display time: markers with
stakes == "high" are omitted from the results entirely unless their
gate_topic is in `gated_topics`. The orchestrator learns which topics
exist via `gated_available` without seeing their findings.
"""
import glob
import json
import os

COMPLEMENT = str.maketrans("ACGT", "TGCA")

# ClinVar review status -> evidence tier. setup_deep.py already excludes anything
# below two stars at index build, so only these reach a finding.
_REVIEW_TIER = {
    "practice guideline": "established",
    "reviewed by expert panel": "established",
    "criteria provided, multiple submitters, no conflicts": "suggestive",
}


def _zygosity(genotype, alt):
    """Copy count for a ClinVar alt allele, plus the sentence that explains it.

    ClinVar's variant_summary carries no inheritance mode, so one copy cannot be
    resolved to "carrier" or "affected" here: for a recessive condition it means
    carrier, for a dominant one it can be the finding itself. State the count and
    say plainly that which case applies needs a professional to determine.
    """
    copies = genotype.count(alt)
    if len(genotype) == 1:
        return "one copy (hemizygous)", (
            "One copy, on a chromosome you carry a single copy of.")
    if copies >= 2:
        return "two copies", (
            "Two copies detected. For a recessive condition that is the affected "
            "genotype; confirm before drawing any conclusion.")
    return "one copy", (
        "One copy detected. For a recessive condition one copy means carrier, not "
        "affected; for a dominant one it can be the finding itself. Which applies "
        "here needs a clinician or genetic counsellor to determine.")


def _interp_for(marker, genotype):
    """Direct genotype lookup, then strand-complement fallback.

    The fallback only fires when the direct key is absent, so ambiguous
    A/T and C/G SNPs (where both orientations produce valid keys) always
    resolve via the direct plus-strand key.
    """
    table = marker["genotypes"]
    if genotype in table:
        return table[genotype]
    flipped = "+".join(
        "".join(sorted(part.translate(COMPLEMENT))) for part in genotype.split("+")
    )
    return table.get(flipped)


def _lookup(genome, marker):
    """Return (rsid_label, genotype_key) for a simple or combo marker; None if uncovered."""
    if "combo" in marker:
        genotypes = [genome.genotype(r) for r in marker["combo"]]
        if any(g is None for g in genotypes):
            return "+".join(marker["combo"]), None
        return "+".join(marker["combo"]), "+".join(genotypes)
    return marker["rsid"], genome.genotype(marker["rsid"])


DEFAULT_PGX_LEVELS = frozenset({"1A", "1B"})


def analyze_genome(genome, markers_dir, gated_topics=frozenset(), deep_db=None,
                   pgx_levels=DEFAULT_PGX_LEVELS):
    findings = {}
    not_covered = []
    gated_available = set()

    for path in sorted(glob.glob(os.path.join(markers_dir, "*.json"))):
        category = os.path.splitext(os.path.basename(path))[0]
        with open(path, encoding="utf-8") as f:
            markers = json.load(f)

        sex = genome.stats()["sex_inference"]
        for marker in markers:
            if marker.get("sex_limit") and marker["sex_limit"] != sex:
                continue
            gated = marker.get("stakes") == "high"
            if gated and marker.get("gate_topic") not in gated_topics:
                gated_available.add(marker.get("gate_topic"))
                continue

            rsid, genotype = _lookup(genome, marker)
            if genotype is None:
                not_covered.append(rsid)
                continue

            interp = _interp_for(marker, genotype)
            locus = marker["combo"][0] if "combo" in marker else rsid
            finding = {
                "rsid": rsid,
                "chrom": genome.chromosome(locus),
                "pos": genome.position(locus),
                "gene": marker.get("gene"),
                "trait": marker.get("trait"),
                "stakes": marker.get("stakes", "low"),
                "genotype": genotype,
                "summary": interp["summary"] if interp else "Genotype not in curated table",
                "effect": interp["effect"] if interp else "uninterpreted",
                "action": interp.get("action") if interp else None,
                "citations": marker.get("citations", []),
            }
            findings.setdefault(category, []).append(finding)

    results = {
        "meta": genome.stats(),
        "findings": findings,
        "not_covered": not_covered,
    }
    if deep_db and os.path.exists(deep_db):
        _deep_annotate(genome, deep_db, gated_topics, findings, gated_available,
                       pgx_levels, results)
    results["gated_available"] = sorted(gated_available)
    return results


_PGX_SIGNAL_PHRASES = (
    "may require", "lower dose", "higher dose", "dose reduction", "dose increase",
    "increased risk", "increased likelihood", "increased exposure",
    "increased concentrations", "increased response", "increased severity",
    "decreased response", "decreased efficacy", "reduced response",
    "poor metabolizer", "intermediate metabolizer", "ultrarapid", "rapid metabolizer",
    "contraindicated", "likely ineffective", "should not be", "is not recommended",
)


def _pgx_has_signal(text):
    """True when the annotation tells THIS genotype something actionable or directional.

    PharmGKB genotype rows are comparative; non-carriers get reassurance text like
    'decreased, but not absent, risk ... as compared to [carriers]', which must not
    become a card. Drugs from collapsed rows still appear in the normals line.
    """
    lower = text.lower()
    return any(phrase in lower for phrase in _PGX_SIGNAL_PHRASES)


def _deep_annotate(genome, deep_db, gated_topics, findings, gated_available,
                   pgx_levels, results):
    """Annotate against the local ClinVar/PharmGKB cache (deep mode).

    ClinVar pathogenic hits are gated as one topic ("deep-health") because
    array-typed rare variants have high false-positive rates and some hits
    are life-altering; PharmGKB drug-response annotations are not gated.
    """
    import sqlite3

    conn = sqlite3.connect(deep_db)
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if not {"clinvar", "pgx"} <= tables:
        conn.close()  # half-built cache (setup still running) — act as if absent
        return

    if "deep-health" not in gated_topics:
        gated_available.add("deep-health")
    else:
        for rsid, gene, condition, significance, review, alt in conn.execute(
                "SELECT rsid, gene, condition, significance, review, alt FROM clinvar"):
            genotype = genome.genotype(rsid)
            if not genotype or not alt or alt not in genotype:
                continue
            zygosity, zyg_note = _zygosity(genotype, alt)
            findings.setdefault("deep_health", []).append({
                "rsid": rsid,
                "chrom": genome.chromosome(rsid),
                "pos": genome.position(rsid),
                "gene": gene,
                "trait": f"{gene}: ClinVar {significance.lower()}",
                "stakes": "high",
                "genotype": genotype,
                "zygosity": zygosity,
                "evidence": _REVIEW_TIER.get(review, "suggestive"),
                "summary": f"{condition}. {zyg_note} Up to ~40% of rare-variant array calls "
                           "are false positives; clinical confirmation is required before "
                           "any conclusion.",
                "effect": "notable",
                "citations": [{"label": f"ClinVar {rsid}",
                               "url": f"https://www.ncbi.nlm.nih.gov/clinvar/?term={rsid}"}],
            })

    # one row per (rsid, drug): informative text beats reassurance, then higher evidence
    best = {}
    for rsid, genotype_key, level, drugs, phenotype, text, url in conn.execute(
            "SELECT rsid, genotype, level, drugs, phenotype, text, url FROM pgx ORDER BY level, drugs"):
        if level not in pgx_levels:
            continue
        genotype = genome.genotype(rsid)
        if genotype != genotype_key:
            continue
        key = (rsid, drugs)
        candidate = (not _pgx_has_signal(text), level, drugs, text, url, genotype)
        if key not in best or candidate[:2] < best[key][:2]:
            best[key] = candidate

    normals = set()
    for (rsid, drugs), (unremarkable, level, _, text, url, genotype) in sorted(best.items()):
        if unremarkable:
            normals.update(d.strip() for d in drugs.split(";") if d.strip())
            continue
        findings.setdefault("deep_pgx", []).append({
            "rsid": rsid,
            "chrom": genome.chromosome(rsid),
            "pos": genome.position(rsid),
            "gene": drugs,
            "trait": f"{drugs} response (PharmGKB level {level})",
            "stakes": "moderate",
            "genotype": genotype,
            "summary": text,
            "effect": "notable" if level in ("1A", "1B") else "typical",
            "citations": [{"label": f"PharmGKB {level}", "url": url}],
        })
    if "deep_pgx" in findings:
        findings["deep_pgx"].sort(key=lambda f: (f["citations"][0]["label"], f["gene"]))
        # a drug flagged by any real finding must not also be listed as "no unusual response"
        flagged = {d.strip() for f in findings["deep_pgx"] for d in f["gene"].split(";")}
        normals -= flagged
    results["deep_pgx_normals"] = sorted(normals)
    conn.close()


SUPPORTED_FORMATS = "MyHeritage, 23andMe, AncestryDNA, FamilyTreeDNA, LivingDNA"


def _known_gate_topics(markers_dir):
    topics = {"deep-health"}
    for path in glob.glob(os.path.join(markers_dir, "*.json")):
        try:
            with open(path, encoding="utf-8") as f:
                for marker in json.load(f):
                    if marker.get("gate_topic"):
                        topics.add(marker["gate_topic"])
        except (OSError, ValueError):
            continue
    return topics


def main(argv=None):
    import argparse
    import sys

    from parse import UnreadableFile, parse_genome

    default_markers = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "markers")
    ap = argparse.ArgumentParser(description="Analyze a raw DNA file against curated markers")
    ap.add_argument("genome_file")
    ap.add_argument("--markers", default=default_markers)
    ap.add_argument("--gated", default="", help="comma-separated consented gate topics")
    ap.add_argument("--pgx-levels", default="1A,1B",
                    help="PharmGKB evidence levels to include (e.g. 1A,1B,2A,2B)")
    ap.add_argument("--out", default="results.json")
    args = ap.parse_args(argv)

    gated = {t.strip() for t in args.gated.split(",") if t.strip()}
    unknown = gated - _known_gate_topics(args.markers)
    if unknown:
        print(f"warning: unknown gate topic(s) ignored: {', '.join(sorted(unknown))} "
              f"(known: {', '.join(sorted(_known_gate_topics(args.markers)))})", file=sys.stderr)

    levels = frozenset(l.strip().upper() for l in args.pgx_levels.split(",") if l.strip())

    def fail(message):
        print(f"error: {message}", file=sys.stderr)
        sys.exit(1)

    if not os.path.exists(args.genome_file):
        fail(f"file not found: {args.genome_file}")
    if os.path.getsize(args.genome_file) == 0:
        fail(f"{args.genome_file} is empty — download it again from your testing company")
    try:
        genome = parse_genome(args.genome_file)
    except UnreadableFile as exc:
        fail(f"{args.genome_file}: {exc}")
    except ValueError:
        fail(f"unrecognized DNA file format. Supported raw exports: {SUPPORTED_FORMATS}. "
             "A .zip or .gz straight from the provider is fine.")

    deep_db = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cache", "deep.sqlite")
    results = analyze_genome(genome, args.markers, gated_topics=gated, deep_db=deep_db,
                             pgx_levels=levels)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)

    from admixture import estimate_admixture
    from haplogroup import assign_mt, assign_y

    data_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")
    results["origins"] = {
        "y_haplogroup": assign_y(genome, os.path.join(data_dir, "haplotree_y.json")),
        "mt_haplogroup": assign_mt(genome, os.path.join(data_dir, "haplotree_mt.json")),
        "admixture": estimate_admixture(genome, os.path.join(data_dir, "aim_panel.json")),
    }
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=1)

    # stdout is what the orchestrating model reads: findings, no raw data
    print(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
