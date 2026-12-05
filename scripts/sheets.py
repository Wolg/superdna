"""Scoring engine for the game-styled sheets ("skins").

Scoring happens in two layers. data/aptitudes.json routes each curated marker into
one of seven aptitudes with a per-genotype delta; that mapping is shared by every
skin. A skin (template/skins/<name>.json) then names its own stats and says which
aptitudes feed each one, or that a stat is rolled. A new skin is a JSON file and a
stylesheet: it cannot change which markers score or how, only what they are called.

What must never differ between skins is which findings are allowed to score at all,
so that filtering lives here and nowhere else:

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

"""
import hashlib
import json
import math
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
APTITUDE_MAP = os.path.join(_DATA, "aptitudes.json")
SKINS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "template", "skins")

# Every skin must route each of these into exactly one derived stat, so no marker
# is dropped by one skin or counted twice by another.
APTITUDES = ("might", "hide", "senses", "immunity", "vitality", "metabolism", "rhythm")
APTITUDE_LABELS = {
    "might": "muscle, hormones, connective tissue", "hide": "skin and pigment",
    "senses": "vision, hearing, chemosenses", "immunity": "immune signalling",
    "vitality": "ageing and repair", "metabolism": "nutrition and detox",
    "rhythm": "sleep, circadian rhythm, pain",
}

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
    excluded = excluded_rsids(markers_dir) | flagged_rsids(results)
    out = {}
    for category in SCORED_CATEGORIES:
        for finding in results.get("findings", {}).get(category, []):
            rsid = finding.get("rsid")
            if (rsid and rsid not in excluded and not finding.get("action")
                    and finding.get("stakes", "low") == "low"):
                out[rsid] = finding
    return out


def flagged_rsids(results):
    """rsids that carry a medical finding anywhere in the results.

    One position can be both a low-stakes curated trait and, say, a deep-mode
    drug-response finding (ABCG2 is gout tendency and allopurinol dosing). Judging
    findings one at a time would put that genotype on the open sheet, so a position
    flagged once is withheld everywhere. The sheet template applies the same rule.
    """
    flagged = set()
    for findings in results.get("findings", {}).values():
        for f in findings if isinstance(findings, list) else []:
            if isinstance(f, dict) and f.get("rsid") and (
                    f.get("stakes", "low") != "low" or f.get("action")):
                flagged.add(f["rsid"])
    return flagged


def round_half_away(value):
    """Deterministic rounding — Python's banker's rounding surprises at .5."""
    return int(value + 0.5) if value >= 0 else -int(-value + 0.5)


def tally(results, mapping, attributes, markers_dir=MARKERS_DIR, key="aptitude"):
    """Per-attribute signal and receipts.

    Returns (raw, receipts). Each raw entry carries `offset`, a normalised
    displacement in roughly [-1, 1] that the calling theme scales to its own range.
    An attribute with no signal, or with signal that cancels out, sits at 0.
    """
    findings = scored_findings(results, markers_dir)
    labels = marker_labels(markers_dir)
    excluded = excluded_rsids(markers_dir) | flagged_rsids(results)

    receipts = {name: [] for name in attributes}
    raw = {name: {"up": 0, "down": 0, "markers": 0} for name in attributes}

    for rsid, entry in sorted(mapping.items()):
        name = entry.get(key)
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
    # One hash per name, so a skin can roll any number of stats and renaming one
    # stat never rerolls the others.
    return {name: int.from_bytes(
                hashlib.sha256(f"{seed}\n#{name}".encode("utf-8")).digest()[:4], "big")
            for name in names}


# ── skins ──────────────────────────────────────────────────────────────────────

def load_mapping(path=APTITUDE_MAP):
    return load_json(path)


def skin_names(skins_dir=SKINS_DIR):
    if not os.path.isdir(skins_dir):
        return []
    return sorted(n[:-5] for n in os.listdir(skins_dir) if n.endswith(".json"))


def load_skin(name, skins_dir=SKINS_DIR):
    skin = load_json(os.path.join(skins_dir, name + ".json"))
    problems = validate_skin(skin)
    if problems:
        raise ValueError(f"skin {name!r} is invalid: " + "; ".join(problems))
    return skin


def validate_skin(skin):
    """Every structural rule a skin must keep. Returns a list of problems.

    A skin that passes here must score and render without error, so anything
    score_skin or the template reads unguarded is checked here first.
    """
    try:
        return _validate_skin(skin)
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        return [f"malformed skin: {exc!r}"]


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _validate_skin(skin):
    problems = []
    if not isinstance(skin, dict):
        return ["a skin must be a JSON object"]
    for field in ("name", "title"):
        if not isinstance(skin.get(field), str) or not skin[field]:
            problems.append(f"missing {field}")
    stats = skin.get("stats", {})
    if not isinstance(stats, dict) or not stats:
        return problems + ["stats must be a non-empty object"]
    for key, stat in stats.items():
        if not isinstance(stat, dict) or not isinstance(stat.get("label"), str) or not stat["label"]:
            problems.append(f"{key} needs a label")
    groups = skin.get("groups", [])
    group_keys = [g.get("key") if isinstance(g, dict) else None for g in groups]
    if not groups or any(not isinstance(k, str) or not k for k in group_keys) \
            or len(group_keys) != len(set(group_keys)):
        problems.append("every group needs a unique key")
    if any(not isinstance(g, dict) or not isinstance(g.get("stats"), list) for g in groups):
        return problems + ["every group needs a stats list"]
    if problems:
        return problems
    grouped = [k for g in skin.get("groups", []) for k in g.get("stats", [])]
    if sorted(grouped) != sorted(stats) or len(grouped) != len(set(grouped)):
        problems.append("every stat must appear in exactly one group")
    fed = []
    for key, stat in stats.items():
        if stat.get("rolled"):
            if stat.get("from"):
                problems.append(f"{key} is rolled but also names aptitudes")
            continue
        if not stat.get("from"):
            problems.append(f"{key} is neither rolled nor fed by an aptitude")
        fed.extend(stat.get("from", []))
    if sorted(fed) != sorted(APTITUDES):
        problems.append("derived stats must use every aptitude exactly once")
    scale = skin.get("scale", {})
    rolled_range = skin.get("rolled_range")
    if not all(_is_num(scale.get(k)) for k in ("floor", "mid", "ceil")) \
            or not (scale["floor"] <= scale["mid"] <= scale["ceil"]) \
            or scale["floor"] == scale["ceil"]:
        problems.append("scale must be numbers with floor <= mid <= ceil and floor < ceil")
    elif not (isinstance(rolled_range, list) and len(rolled_range) == 2
              and all(isinstance(v, int) and not isinstance(v, bool) for v in rolled_range)
              and scale["floor"] <= rolled_range[0] <= rolled_range[1] <= scale["ceil"]):
        problems.append("rolled_range must be two integers inside the scale")
    if "spread" in skin and not (_is_num(skin["spread"]) and skin["spread"] > 0):
        # A zero or negative spread would flatten or invert every derived stat.
        problems.append("spread must be a positive number")
    emblem = skin.get("emblem")
    if emblem:
        keys = [g["key"] for g in skin.get("groups", [])] if emblem.get("by") == "group" \
            else [k for k, v in stats.items() if not v.get("rolled")]
        names = emblem.get("names")
        if not isinstance(names, dict) or not all(
                isinstance(v, str) and v for v in names.values()):
            return problems + ["emblem names must map each candidate to a non-empty string"]
        missing = [k for k in keys if k not in names]
        if emblem.get("by") not in ("group", "stat") or missing:
            problems.append("emblem needs by=group|stat and a name for every candidate")
    return problems


def _emblem(skin, stats):
    """The skin's emblem (a star, a class, a station), chosen from derived stats only.

    A rolled stat never counts: an emblem picked by a dice roll would be a dice roll.
    Ties break on the skin's own order so the result is deterministic.
    """
    rule = skin.get("emblem")
    if not rule:
        return None
    if rule["by"] == "group":
        candidates = [(g["key"], [k for k in g["stats"] if stats[k]["mode"] == "derived"])
                      for g in skin["groups"]]
    else:
        candidates = [(k, [k]) for g in skin["groups"] for k in g["stats"]
                      if stats[k]["mode"] == "derived"]
    best, best_score = None, None
    for key, members in candidates:
        if not members:
            continue
        score = sum(_normalised(skin, stats[k]["value"]) for k in members) / len(members)
        if best_score is None or score > best_score:
            best, best_key, best_score = members, key, score
    if best is None:
        return None
    return {"key": best_key, "name": rule["names"][best_key], "stats": best}


def _normalised(skin, value):
    scale = skin["scale"]
    return (value - scale["floor"]) / max(1, scale["ceil"] - scale["floor"])


def score_skin(results, skin, mapping, markers_dir=MARKERS_DIR):
    """Stats, receipts and emblem for one skin, plus the presentation it needs."""
    raw, receipts = tally(results, mapping, APTITUDES, markers_dir=markers_dir)
    scale = skin["scale"]
    spread = skin.get("spread", min(scale["mid"] - scale["floor"], scale["ceil"] - scale["mid"]))

    stats, stat_receipts = {}, {}
    rolled = [k for g in skin["groups"] for k in g["stats"] if skin["stats"][k].get("rolled")]
    for group in skin["groups"]:
        for key in group["stats"]:
            spec = skin["stats"][key]
            if spec.get("rolled"):
                continue
            up = sum(raw[a]["up"] for a in spec["from"])
            down = sum(raw[a]["down"] for a in spec["from"])
            signal = up + down
            offset = (up - down) / (signal + 2 * PRIOR)
            value = scale["mid"] + round_half_away(spread * offset)
            stats[key] = {"value": max(scale["floor"], min(scale["ceil"], value)),
                          "mode": "derived", "label": spec["label"],
                          "markers": sum(raw[a]["markers"] for a in spec["from"]),
                          "signal": signal,
                          "aptitudes": [APTITUDE_LABELS[a] for a in spec["from"]]}
            stat_receipts[key] = [r for a in spec["from"] for r in receipts[a]]

    # Rolled stats stay mid-range: an invented number should not look like a
    # standout result in either direction.
    lo, hi = skin["rolled_range"]
    for key, chunk in roll_ints(scored_findings(results, markers_dir), rolled).items():
        stats[key] = {"value": lo + chunk % (hi - lo + 1), "mode": "rolled",
                      "label": skin["stats"][key]["label"]}

    presentation = {k: skin[k] for k in ("name", "title", "words", "meter", "modifier", "unit")
                    if k in skin}
    presentation["emblem_heading"] = (skin.get("emblem") or {}).get("heading")
    presentation["emblem_blurb"] = (skin.get("emblem") or {}).get("blurb")
    return {"skin": presentation, "scale": scale,
            "groups": [{"key": g["key"], "label": g.get("label", ""), "stats": g["stats"]}
                       for g in skin["groups"]],
            "stats": stats, "receipts": stat_receipts, "emblem": _emblem(skin, stats)}
