"""Build data/aim_panel.json: ancestry-informative markers with 1000 Genomes
superpopulation allele frequencies fetched from the Ensembl REST API.

Maintainer tool - end users never run this; the generated panel ships with
the skill. Re-run to refresh: python3 scripts/build_aim_panel.py
"""
import json
import os
import sys
import time
import urllib.request

AIMS = [
    "rs7554936", "rs2814778", "rs798443", "rs1876482", "rs1834619",
    "rs3827760", "rs260690", "rs10497191", "rs12498138", "rs7657799",
    "rs870347", "rs16891982", "rs12203592", "rs4959270", "rs3823159",
    "rs917115", "rs1462906", "rs2196051", "rs1042602", "rs1335873",
    "rs2166624", "rs717091", "rs3784230", "rs1800414", "rs1129038",
    "rs12913832", "rs1426654", "rs2593595", "rs4471745", "rs11652805",
    "rs4891825",
]

POPS = {
    "1000GENOMES:phase_3:EUR": "EUR",
    "1000GENOMES:phase_3:AFR": "AFR",
    "1000GENOMES:phase_3:EAS": "EAS",
    "1000GENOMES:phase_3:SAS": "SAS",
    "1000GENOMES:phase_3:AMR": "AMR",
}


def fetch(rsid):
    url = f"https://rest.ensembl.org/variation/human/{rsid}?pops=1;content-type=application/json"
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.load(r)


def main():
    panel = []
    for rsid in AIMS:
        try:
            data = fetch(rsid)
        except Exception as e:
            print(f"{rsid}: FAILED {e}", file=sys.stderr)
            continue
        freqs = {}
        alleles = set()
        for p in data.get("populations", []):
            pop = POPS.get(p["population"])
            if pop:
                freqs.setdefault(pop, {})[p["allele"]] = p["frequency"]
                alleles.add(p["allele"])
        if len(freqs) < 5:
            print(f"{rsid}: skipped (missing populations)", file=sys.stderr)
            continue
        # store frequency of one designated allele per population
        target = sorted(alleles)[0]
        panel.append({
            "rsid": rsid,
            "allele": target,
            "freq": {pop: round(freqs[pop].get(target, 0.0), 4) for pop in sorted(freqs)},
        })
        print(f"{rsid}: ok ({target})", file=sys.stderr)
        time.sleep(0.1)

    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "aim_panel.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump({
            "source": "1000 Genomes phase 3 via Ensembl REST API",
            "url": "https://rest.ensembl.org/",
            "populations": {
                "EUR": "European", "AFR": "African", "EAS": "East Asian",
                "SAS": "South Asian", "AMR": "Admixed American",
            },
            "markers": panel,
        }, f, indent=1)
    print(f"wrote {len(panel)} markers to {out}", file=sys.stderr)


if __name__ == "__main__":
    main()
