"""Parse consumer DNA array exports into a normalized genome representation.

Supported: MyHeritage, 23andMe, AncestryDNA, FamilyTreeDNA, LivingDNA.
All formats normalize to rsID -> (chromosome, position, genotype) with:
  - alleles uppercased and sorted (heterozygous AG == GA)
  - hemizygous Y/MT calls collapsed to a single allele
  - no-calls ("--", "0 0") counted but not stored

The file can be passed exactly as the provider delivers it: plain text, a .zip
(MyHeritage, 23andMe, AncestryDNA) or a .gz (FamilyTreeDNA). Compression is
recognised by its magic bytes, not the file name.
"""
import csv
import gzip
import io
import re
import zipfile
import zlib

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


# A genotype is one or two alleles: bases, or D/I for deletions and insertions. Any
# other text in that column is not a call, and it must not travel into a report.
_GENOTYPE = re.compile(r"[ACGTDI]{1,2}")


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


class UnreadableFile(ValueError):
    """The file could not be read as text at all: damaged, locked, binary or absurd.

    Its message is written for the person who chose the file, so callers can show
    it as it is. A readable file in an unknown format raises a plain ValueError.
    """


# Real raw exports are 15-40 MB of short lines. These limits are far above that and
# exist so that a hostile or broken download (a tiny .gz that expands to gigabytes, a
# single enormous line) fails fast instead of exhausting memory, which matters most in
# the browser version.
MAX_LINE = 4096
MAX_CHARS = 300 * 1024 * 1024


def _open_text(path):
    """Line-by-line text over the raw data, unwrapping a .zip or .gz download."""
    with open(path, "rb") as f:
        magic = f.read(4)
    if magic[:2] == b"\x1f\x8b":
        return _Lines(gzip.open(path, "rt", encoding="utf-8-sig", errors="replace"))
    if magic == b"PK\x03\x04":
        z = zipfile.ZipFile(path)
        try:
            members = [m for m in z.infolist() if not m.is_dir()
                       and not m.filename.startswith("__MACOSX/")
                       and m.filename.lower().endswith((".csv", ".txt", ".tsv"))]
            if not members:
                raise UnreadableFile("the .zip holds no .csv or .txt file")
            # A provider's download holds one raw file; take the largest in case of
            # extras such as a readme.
            member = max(members, key=lambda m: m.file_size)
            if member.flag_bits & 0x1:
                raise UnreadableFile("the .zip is password-protected; download it again "
                                 "from your testing company")
            if member.file_size > MAX_CHARS:
                raise UnreadableFile("the file inside the .zip is far larger than any raw "
                                 "DNA export")
            raw = z.open(member)
        except BaseException:
            z.close()
            raise
        return _Lines(io.TextIOWrapper(raw, encoding="utf-8-sig", errors="replace"), z)
    return _Lines(open(path, encoding="utf-8-sig", errors="replace"))


class _Lines:
    """Bounded line iteration over a text stream, closing what it came from.

    Lines are read with a length limit, so even a single multi-gigabyte line costs at
    most MAX_LINE characters before it is refused. NUL characters mean binary data,
    such as a tar archive inside a .gz, which must not be read as a genome.
    """

    def __init__(self, stream, *closers):
        self._stream, self._closers, self._total = stream, closers, 0

    def __iter__(self):
        return self

    def __next__(self):
        line = self._stream.readline(MAX_LINE + 1)
        if not line:
            raise StopIteration
        if len(line) > MAX_LINE:
            raise UnreadableFile("a line is far longer than any raw DNA export has")
        if "\x00" in line:
            raise UnreadableFile("the file holds binary data, not a raw DNA export "
                             "(is it an archive inside an archive?)")
        self._total += len(line)
        if self._total > MAX_CHARS:
            raise UnreadableFile("the file is far larger than any raw DNA export")
        return line

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._stream.close()
        for closer in self._closers:
            closer.close()


def parse_genome(path):
    """Parse a raw export; ValueError if it is not one or a compressed copy is damaged."""
    try:
        return _parse(path)
    except (OSError, EOFError, zipfile.BadZipFile, zlib.error, csv.Error,
            NotImplementedError) as exc:
        if isinstance(exc, FileNotFoundError):
            raise
        raise UnreadableFile("the file looks damaged; download it again from your "
                             "testing company") from exc


def _parse(path):
    with _open_text(path) as f:
        head = [next(f, "") for _ in range(SNIFF_LINES)]
    fmt = _detect_format(head)

    markers = {}
    no_calls = 0
    y_total = 0
    with _open_text(path) as f:
        for rsid, chrom, pos, raw in _iter_rows(fmt, f):
            chrom = chrom.strip().strip('"').upper()
            if chrom == "Y":
                y_total += 1
            if _is_no_call(raw.strip().strip('"')):
                no_calls += 1
                continue
            genotype = _normalize(chrom, raw.strip().strip('"'))
            if not _GENOTYPE.fullmatch(genotype):
                no_calls += 1
                continue
            markers[rsid] = (chrom, pos, genotype)
    return Genome(fmt, markers, no_calls, y_total)
