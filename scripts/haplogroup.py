"""Y and mtDNA haplogroup assignment from curated SNP trees.

The tree is a list of nodes: {name, marker, rsid, derived, parent, story,
support_only}. Assignment picks the deepest node whose defining SNP shows
the derived allele; other derived nodes off that chain are conflicts.
Support-only nodes (e.g. superclade markers like M9) raise confidence but
are never reported as the haplogroup itself.
"""
import json


def _load(tree_path):
    with open(tree_path, encoding="utf-8") as f:
        return json.load(f)


def _chain(node, by_name):
    chain = [node["name"]]
    while node.get("parent"):
        node = by_name[node["parent"]]
        chain.append(node["name"])
    return chain


def assign_y(genome, tree_path):
    if not genome.stats()["has_y"]:
        return {"haplogroup": None, "reason": "no Y-chromosome markers (expected for females)"}

    tree = _load(tree_path)
    by_name = {n["name"]: n for n in tree}
    derived = []
    ancestral_confirmed = []
    for node in tree:
        genotype = genome.genotype(node["rsid"])
        if genotype is None:
            continue
        if node["derived"] in genotype:
            derived.append(node)
        else:
            ancestral_confirmed.append(node["name"])

    assignable = [n for n in derived if not n.get("support_only")]
    if not assignable:
        return {
            "haplogroup": None,
            "reason": "no derived haplogroup-defining markers found on this chip",
            "ancestral_confirmed": ancestral_confirmed,
        }

    deepest = max(assignable, key=lambda n: len(_chain(n, by_name)))
    chain = _chain(deepest, by_name)
    conflicts = [n["name"] for n in assignable if n["name"] not in chain]
    support = [n["name"] for n in derived if n.get("support_only")]

    if conflicts:
        confidence = "low"
    elif len(chain) + len(support) >= 2 and len(ancestral_confirmed) >= 2:
        confidence = "high"
    else:
        confidence = "medium"

    return {
        "haplogroup": deepest["name"],
        "marker": deepest.get("marker"),
        "story": deepest.get("story", ""),
        "chain": chain,
        "support": support,
        "conflicts": conflicts,
        "ancestral_confirmed": ancestral_confirmed,
        "confidence": confidence,
    }


def assign_mt(genome, tree_path):
    if not genome.stats()["has_mt"]:
        return {
            "haplogroup": None,
            "reason": "this file contains no mitochondrial markers "
                      "(MyHeritage exports omit them; 23andMe files include them)",
        }
    tree = _load(tree_path)
    by_name = {n["name"]: n for n in tree}
    derived = [n for n in tree
               if (g := genome.genotype(n["rsid"])) and n["derived"] in g
               and not n.get("support_only")]
    if not derived:
        return {"haplogroup": None, "reason": "no mitochondrial haplogroup markers matched"}
    deepest = max(derived, key=lambda n: len(_chain(n, by_name)))
    return {
        "haplogroup": deepest["name"],
        "marker": deepest.get("marker"),
        "story": deepest.get("story", ""),
        "chain": _chain(deepest, by_name),
        "confidence": "medium",
    }
