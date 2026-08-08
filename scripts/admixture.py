"""Supervised admixture estimation from an ancestry-informative-marker panel.

Simple mixture model over reference superpopulations: each observed allele
is drawn from population k with probability pi_k; allele frequencies come
from the panel (1000 Genomes). EM estimates pi. With ~30 AIMs this is
honest at continental resolution only - the report must frame it as such.
"""
import json

_CLAMP = 0.001
_ITERATIONS = 300
_TOLERANCE = 1e-9


def _allele_probs(marker, genotype, pops):
    """Per-allele probability vectors under each population; None if unusable."""
    target = marker["allele"]
    freq = marker["freq"]
    probs = []
    for allele in genotype:
        rows = []
        for pop in pops:
            p = min(max(freq[pop], _CLAMP), 1 - _CLAMP)
            rows.append(p if allele == target else 1 - p)
        probs.append(rows)
    return probs


def estimate_admixture(genome, panel_path):
    with open(panel_path, encoding="utf-8") as f:
        panel = json.load(f)
    pops = sorted(panel["populations"])

    observations = []
    used = 0
    for marker in panel["markers"]:
        genotype = genome.genotype(marker["rsid"])
        if genotype is None:
            continue
        observations.extend(_allele_probs(marker, genotype, pops))
        used += 1

    if not observations:
        return {"proportions": {}, "markers_used": 0}

    k = len(pops)
    pi = [1.0 / k] * k
    for _ in range(_ITERATIONS):
        counts = [0.0] * k
        for row in observations:
            weights = [pi[i] * row[i] for i in range(k)]
            total = sum(weights)
            for i in range(k):
                counts[i] += weights[i] / total
        new_pi = [c / len(observations) for c in counts]
        if max(abs(new_pi[i] - pi[i]) for i in range(k)) < _TOLERANCE:
            pi = new_pi
            break
        pi = new_pi

    proportions = {pops[i]: round(pi[i], 4) for i in range(k) if pi[i] >= 0.005}
    return {
        "proportions": proportions,
        "markers_used": used,
        "note": "continental-scale estimate from a small marker panel; "
                "your testing provider's estimate is finer-grained",
    }
