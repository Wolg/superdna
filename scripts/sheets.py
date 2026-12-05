"""Shared scoring engine for the game-styled report themes.

Every theme (terminal, skyrim) routes the same curated markers into its own set of
attributes and puts its own numbers on them. What must never differ between themes
is which findings are allowed to score at all, so that filtering lives here and
nowhere else:

1. Only categories in SCORED_CATEGORIES contribute. Health, drug response, carrier
   status, the deep-mode categories and psychology are excluded by construction, so
   a mis-routed rsid in a theme's mapping still cannot score.
2. Only low-stakes markers score, by the marker's own `stakes`. Open categories
   still hold a few moderate-stakes disease loci (an MS or celiac HLA tag), and those
   are medical findings however they are filed.
3. Any finding carrying an `action` is skipped. Nothing a clinician needs to see
   gets turned into a number.
4. Markers that mainly track ancestry never score, so a sheet cannot reward one
   population's common genotype over another's.

Excluded markers are dropped outright, not shown as zero: a receipt row would put
the genotype and trait of a disease locus on the shareable part of the page.

A theme supplies a mapping of rsid -> {"stat": <attribute>, "d": {genotype: delta}}
and receives a normalised offset per attribute, which it scales however it likes.
"""
import hashlib
import json
import os

# Low-stakes categories only. Aggregating these is the synthesis-across-traits that
# SKILL.md permits; aggregating risk loci is the thing it forbids.
SCORED_CATEGORIES = ("traits", "nutrition", "fitness", "sleep", "senses", "skin",
                     "pain", "immunity", "detox", "longevity", "hormones")

# Never scored. psychology is excluded despite being low-stakes: the evidence is too
# weak to put a number on, and "intelligence 3/10" is not a thing this report prints.
EXCLUDED_CATEGORIES = ("psychology", "health", "pharmacogenomics", "carrier",
                       "deep_health", "deep_pgx", "deep_pgx_normals")

# Pseudo-counts added to each side of an attribute. Higher means an attribute needs
# more consistent markers before it leaves the middle of its range.
PRIOR = 2

_DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")
MARKERS_DIR = os.path.join(_DATA, "markers")
AIM_PANEL = os.path.join(_DATA, "aim_panel.json")

# Strongly population-differentiated loci not in the AIM panel. Their genotype
# frequencies differ so much between populations that scoring them would score
# ancestry by proxy.
ANCESTRY_LOCI = frozenset({
    "rs3827760",   # EDAR V370A
    "rs671",       # ALDH2
    "rs1229984",   # ADH1B
    "rs4988235",   # LCT
    "rs2814778",   # Duffy / ACKR1
    "rs333",       # CCR5-delta32
    "rs1805005", "rs1805007", "rs1805008", "rs1805009",   # MC1R
    "rs16891982",  # SLC45A2
    "rs12913832",  # HERC2/OCA2
})

_COMPLEMENT = str.maketrans("ACGT", "TGCA")


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _catalog(markers_dir=MARKERS_DIR):
    """rsid -> marker entry from the curated panels."""
    out = {}
    if not os.path.isdir(markers_dir):
        return out
    for name in sorted(os.listdir(markers_dir)):
        if not name.endswith(".json"):
            continue
        for marker in load_json(os.path.join(markers_dir, name)):
            if "rsid" in marker:
                out[marker["rsid"]] = marker
    return out


def marker_labels(markers_dir=MARKERS_DIR):
    """rsid -> (gene, trait), used to label markers the chip did not call."""
    return {rsid: (m.get("gene", ""), m.get("trait", ""))
            for rsid, m in _catalog(markers_dir).items()}


def ancestry_informative(aim_path=AIM_PANEL):
    """Every rsid that must not score because it tracks ancestry."""
    rsids = set(ANCESTRY_LOCI)
    if os.path.exists(aim_path):
        panel = load_json(aim_path).get("markers", {})
        rsids.update(panel if isinstance(panel, dict) else
                     (m.get("rsid") for m in panel if isinstance(m, dict)))
    return rsids


def excluded_rsids(markers_dir=MARKERS_DIR, aim_path=AIM_PANEL):
    """rsids a mapping may name but that never score and never get a receipt."""
    risky = {rsid for rsid, m in _catalog(markers_dir).items()
             if m.get("stakes", "low") != "low"}
    return risky | ancestry_informative(aim_path)


def genotype_delta(deltas, genotype):
    """Look a genotype up the way analyze.py does: direct key, then strand complement.

    The complement only fires when the direct key is absent, so an ambiguous A/T or
    C/G SNP always resolves via its plus-strand key.
    """
    if genotype in deltas:
        return deltas[genotype]
    flipped = "".join(sorted(genotype.translate(_COMPLEMENT)))
    return deltas.get(flipped, 0)


def scored_findings(results, markers_dir=MARKERS_DIR):
    """Every finding eligible to score or to seed a roll, keyed by rsid.

    The exclusions apply to the roll seed as much as to the derived scores: a rolled
    stat that flips with an ancestry marker is ancestry-derived all the same.
    """
    excluded = excluded_rsids(markers_dir)
    out = {}
    for category in SCORED_CATEGORIES:
        for finding in results.get("findings", {}).get(category, []):
            rsid = finding.get("rsid")
            if (rsid and rsid not in excluded and not finding.get("action")
                    and finding.get("stakes", "low") == "low"):
                out[rsid] = finding
    return out


def round_half_away(value):
    """Deterministic rounding — Python's banker's rounding surprises at .5."""
    return int(value + 0.5) if value >= 0 else -int(-value + 0.5)


def tally(results, mapping, attributes, markers_dir=MARKERS_DIR):
    """Per-attribute signal and receipts.

    Returns (raw, receipts). Each raw entry carries `offset`, a normalised
    displacement in roughly [-1, 1] that the calling theme scales to its own range.
    An attribute with no signal, or with signal that cancels out, sits at 0.
    """
    findings = scored_findings(results, markers_dir)
    labels = marker_labels(markers_dir)
    excluded = excluded_rsids(markers_dir)

    receipts = {name: [] for name in attributes}
    raw = {name: {"up": 0, "down": 0, "markers": 0} for name in attributes}

    for rsid, entry in sorted(mapping.items()):
        name = entry.get("stat")
        if name not in receipts or rsid in excluded:
            continue
        gene, trait = labels.get(rsid, ("", ""))
        finding = findings.get(rsid)
        if finding is None:
            # Called for someone, not for this person. It shrinks the pool rather
            # than counting as a zero, so "N markers" stays truthful.
            receipts[name].append({"rsid": rsid, "gene": gene, "trait": trait,
                                   "genotype": None, "delta": None})
            continue
        genotype = finding.get("genotype", "")
        delta = genotype_delta(entry.get("d", {}), genotype)
        receipts[name].append({"rsid": rsid, "gene": finding.get("gene", gene),
                               "trait": finding.get("trait", trait),
                               "genotype": genotype, "delta": delta})
        raw[name]["markers"] += 1
        if delta > 0:
            raw[name]["up"] += delta
        elif delta < 0:
            raw[name]["down"] += -delta

    for name, entry in raw.items():
        signed = entry["up"] + entry["down"]
        entry["signal"] = signed
        # A displacement from the midpoint, not a raw sum: most genotypes are common
        # and unremarkable, so summing a whole pool would pin everybody at the middle
        # regardless of what it said. PRIOR damps a thin pool, because two markers
        # agreeing is not a verdict and must not read as one.
        entry["offset"] = (entry["up"] - entry["down"]) / (signed + 2 * PRIOR)

    return raw, receipts


def roll_ints(findings, names):
    """One stable pseudo-random integer per name, seeded from the low-stakes genotypes.

    Seeding from the low-stakes subset rather than the whole result means the roll
    survives a re-run with a different --gated set: opting into APOE must not silently
    reroll someone's attributes. The raw genome file is never read.
    """
    seed = "\n".join(f"{rsid}:{f.get('genotype', '')}" for rsid, f in sorted(findings.items()))
    digest = hashlib.sha256(seed.encode("utf-8")).digest()
    return {name: int.from_bytes(digest[i * 4:(i + 1) * 4], "big")
            for i, name in enumerate(names)}
