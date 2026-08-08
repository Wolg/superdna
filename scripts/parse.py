"""Parse consumer DNA array exports into a normalized genome representation.

Supported: MyHeritage, 23andMe, AncestryDNA, FamilyTreeDNA, LivingDNA.
All formats normalize to rsID -> (chromosome, position, genotype) with:
  - alleles uppercased and sorted (heterozygous AG == GA)
  - hemizygous Y/MT calls collapsed to a single allele
  - no-calls ("--", "0 0") counted but not stored
"""
import csv
import io

ANCESTRY_CHROM = {"23": "X", "24": "Y", "25": "X", "26": "MT"}
SNIFF_LINES = 40


class Genome:
    def __init__(self, fmt, markers, no_calls, y_total):
        self.format = fmt
        self._markers = markers  # rsid -> (chrom, pos, genotype)
        self._no_calls = no_calls
        self._y_total = y_total

    def genotype(self, rsid):
        entry = self._markers.get(rsid)
        return entry[2] if entry else None

    def chromosome(self, rsid):
        entry = self._markers.get(rsid)
        return entry[0] if entry else None

    def position(self, rsid):
        entry = self._markers.get(rsid)
        if not entry:
            return None
        try:
            return int(entry[1])
        except ValueError:
            return None

    def stats(self):
        chroms = {c for c, _, _ in self._markers.values()}
        y_called = sum(1 for c, _, _ in self._markers.values() if c == "Y")
        male = self._y_total > 0 and y_called / self._y_total >= 0.5
        return {
            "format": self.format,
            "called": len(self._markers),
            "no_calls": self._no_calls,
            "has_y": "Y" in chroms,
            "has_mt": "MT" in chroms,
            "sex_inference": "male" if male else "female",
        }


def _is_no_call(genotype):
    return not genotype or any(ch in "-0?" for ch in genotype)


def _normalize(chrom, genotype):
    genotype = genotype.strip().upper()
    if len(genotype) == 2:
        if chrom in ("Y", "MT") and genotype[0] == genotype[1]:
            return genotype[0]
        return "".join(sorted(genotype))
    return genotype


def _detect_format(head):
    joined = "\n".join(head)
    if "##fileformat=MyHeritage" in joined:
        return "myheritage"
    if "23andMe" in joined:
        return "23andme"
    if "AncestryDNA" in joined or "\tallele1\tallele2" in joined:
        return "ancestry"
    if "Living DNA" in joined:
        return "livingdna"
    for line in head:
        if line.startswith("#"):
            continue
        if line.strip().upper() == "RSID,CHROMOSOME,POSITION,RESULT":
            return "ftdna"
        break
    raise ValueError("Unrecognized DNA file format")


def _iter_rows(fmt, f):
    """Yield (rsid, chrom, pos, raw_genotype) from data lines."""
    if fmt in ("myheritage", "ftdna"):
        for row in csv.reader(_data_lines(f)):
            if len(row) >= 4 and row[0].upper() != "RSID":
                yield row[0], row[1], row[2], row[3]
    else:
        for line in _data_lines(f):
            row = line.rstrip("\n").split("\t")
            if len(row) < 4 or row[0] == "rsid":
                continue
            if fmt == "ancestry":
                if len(row) < 5:
                    continue
                chrom = ANCESTRY_CHROM.get(row[1], row[1])
                yield row[0], chrom, row[2], row[3] + row[4]
            else:
                yield row[0], row[1], row[2], row[3]


def _data_lines(f):
    for line in f:
        if line.startswith("#") or not line.strip():
            continue
        yield line


def parse_genome(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        head = [next(f, "") for _ in range(SNIFF_LINES)]
    fmt = _detect_format(head)

    markers = {}
    no_calls = 0
    y_total = 0
    with open(path, encoding="utf-8", errors="replace") as f:
        for rsid, chrom, pos, raw in _iter_rows(fmt, f):
            chrom = chrom.strip().strip('"').upper()
            if chrom == "Y":
                y_total += 1
            if _is_no_call(raw.strip().strip('"')):
                no_calls += 1
                continue
            markers[rsid] = (chrom, pos, _normalize(chrom, raw))
    return Genome(fmt, markers, no_calls, y_total)
