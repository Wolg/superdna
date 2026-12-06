# superDNA 🧬

**Read the rest of your DNA test, on your own machine.** superDNA is a
[Claude Code](https://claude.com/claude-code) skill (with a plain-Python CLI underneath)
that takes the raw data file your testing company already lets you download and builds a
single-file HTML report from it: deep ancestry with the migration story behind your paternal
line, physical traits, nutrition, sleep, medication response, and — only if you explicitly
opt in — high-stakes health findings.

Everything runs on your machine with plain Python — the file you download from your
testing company never goes anywhere, and the finished report is a single HTML file
that works offline.

**[See the live demo](https://superdna.wolg.dev)**: the full report and all four game
skins, built from a fictional genome, so you can see what you'd get before installing.

![Report hero, dark theme](docs/report-hero-dark.jpg)

*The bundled demo report — a fictional genome. Your own report is built the same way,
locally, with a personalized narrative.*

## Contents

- [Install and run](#install-and-run) — start here
  - [As a Claude Code skill](#as-a-claude-code-skill)
  - [CLI only, without Claude](#cli-only-without-claude)
  - [With mise](#with-mise-optional)
  - [Deep mode](#deep-mode-optional)
- [Supported input, and where to get your file](#supported-input)
  - [Getting your raw data file](#getting-your-raw-data-file)
- [Why this exists](#why-this-exists)
- [What's in the report](#whats-in-the-report)
- [Game-styled sheets](#game-styled-sheets)
  - [Duels with friends](#duels-with-friends)
- [Privacy model](#privacy-model)
- [How the analysis works](#how-the-analysis-works)
- [Honest limitations](#honest-limitations)
- [Contributing a marker](#contributing-a-marker)
- [Contributing a skin](#contributing-a-skin)
- [Development](#development)
- [Roadmap](#roadmap)
- [Attribution and license](#attribution-and-license)

## Install and run

### As a Claude Code skill

```bash
git clone https://github.com/Wolg/superdna ~/.claude/skills/superdna
```

Then tell Claude Code: *"analyze my DNA file ~/Downloads/MyHeritage_raw_dna_data.csv"*.
Claude parses the file locally with the bundled scripts, asks which (if any) high-stakes
topics you want included, writes a personalized narrative from the extracted findings,
and opens your report.

### CLI only, without Claude

Nothing here needs Claude, an account, or an API key. The report you get is the same one,
except that the opening paragraph and the short summary at the top of each section are
written by fixed rules from your findings instead of by Claude. They count and name what
stands out ("Of 10 markers read here, 2 stand out: lactose tolerance and vitamin D
levels") without interpreting it, and the report says that they were generated.

```bash
git clone https://github.com/Wolg/superdna && cd superdna
python3 scripts/analyze.py data/sample_genome.csv --out reports/results.json
python3 scripts/generate_report.py reports/results.json --out reports/report.html
open reports/report.html          # xdg-open on Linux
```

Swap `data/sample_genome.csv` for your own raw export when you're ready — the bundled one
is a fictional genome so you can see the output first. High-stakes topics stay hidden
unless you ask for them:

```bash
python3 scripts/analyze.py <your-file> --out reports/results.json \
  --gated alzheimers,parkinsons,hereditary-cancer
```

### With mise (optional)

If you use [mise](https://mise.jdx.dev), the repo's `mise.toml` pins Python (and Node,
which only the page-rendering tests use) and gives the common commands short names:

```bash
mise install                          # Python 3.13 and Node 22 for this folder
mise run demo                         # report from the fictional sample genome
mise run analyze ~/Downloads/your_file.zip
mise run report                       # reports/report.html
mise run report --theme tabletop      # or terminal, fantasy, starship
mise run test
```

`mise tasks` lists them all. Each one is a plain `python3` command underneath, so nothing
depends on mise.

### Deep mode (optional)

A one-time download of ClinVar and PharmGKB (~300MB) builds a local SQLite index and adds
genotype-matched drug annotations to your report:

```bash
python3 scripts/setup_deep.py     # then re-run analyze.py
```

Requires Python 3 and nothing else. Both databases are downloaded *to* your machine; your
data never travels the other way.

## Why this exists

If you took a DNA test years ago, you probably got an ethnicity breakdown and not much
else. The traits, wellness and health reports were a separate purchase, and in some cases
they no longer exist to buy — AncestryDNA retired its health product, and companies get
acquired or shut down while your data sits with them.

Here's the thing: the lab work was already done. The chip that produced your ethnicity
estimate measured hundreds of thousands of positions in one pass, including the ones behind
those paid reports. They're sitting in the raw data file your provider lets you download
today. What you were being sold was the interpretation — and interpretation comes from
public science: ClinVar, PharmGKB, the GWAS Catalog, 1000 Genomes, dbSNP.

superDNA brings that public science to your file, on your own machine, instead of shipping
your genome to someone's server. It reads what your test already measured and explains it,
with a citation on every claim. It is not a clinically validated health report and does not
pretend to be — see [honest limitations](#honest-limitations) below.

## What's in the report

| Section | What's in it |
|---|---|
| **Origins** | Y-haplogroup from a curated marker tree (with confidence + evidence shown), continental admixture vs 1000 Genomes, honest "unavailable" when your chip lacks the data |
| **Karyotype plate** | Every interpreted marker drawn at its true position on your chromosomes (hover for details) |
| **Traits · Nutrition · Fitness · Sleep · Mind · Pain · Skin · Vision & hearing · Immunity · Xenobiotic metabolism · Longevity · Hormones** | 140+ curated markers, each with your genotype, a plain-language summary, and a citation. Findings that change what someone should do — drug metabolism, clotting, carrier states — carry one fixed next-step sentence; everything else does not |
| **Medications** | CYP2C19/CYP2C9/VKORC1/SLCO1B1/TPMT/DPYD-class variants — the section a prescriber might actually care about |
| **Health & carrier status** | Common-variant predispositions and carrier findings, clearly bounded |
| **Consent-gated topics** | APOE (Alzheimer's), LRRK2 (Parkinson's), BRCA founder variants, and the deep ClinVar scan render **only** after per-topic opt-in — withheld inside the analyzer, not hidden by CSS |
| **Deep mode** (optional) | One-time ~300MB download builds a local SQLite index of ClinVar (~137k pathogenic variants) + PharmGKB; adds genotype-matched drug annotations with a signal-vs-reassurance classifier so you get 10 cards that matter, not 93 that don't |

![Karyotype plate, light theme](docs/report-karyotype-light.jpg)

## Game-styled sheets

The same analysis can also be drawn as a game character sheet. These are generated only
when you ask for one, and four skins ship with the project:

| Skin | Look | Stats |
|---|---|---|
| `terminal` | green phosphor field terminal | seven attributes on 1–10, and a field designation |
| `fantasy` | candlelit ledger | ten skills in three paths on 5–100, and a guiding star |
| `tabletop` | pen-and-paper record | six ability scores on 3–18 with modifiers, and a class |
| `starship` | bridge diagnostic | nine ship systems as percentages, and a duty station |

```bash
python3 scripts/generate_report.py reports/results.json \
  --theme tabletop --out reports/tabletop.html
```

Most stats are computed from your low-stakes markers, and each one expands to show
every genotype that fed it, including the markers your chip turned out not to carry.
The rest, such as charisma, luck and comms, have no genetic basis anyone could honestly
claim, so they are rolled from a hash of your results and labelled as rolled. The same
file always rolls the same sheet. Scores are damped toward the middle when few markers
carry any signal, so a thin result reads as thin rather than as a verdict.

Every skin scores from the same place. `data/aptitudes.json` routes each marker into
one of seven aptitudes, and a skin only decides what those aptitudes are called and
how they are grouped, so two skins never disagree about what a genotype means.

Health, drug-response and carrier findings are never scored and never become perks,
and neither are the handful of disease-association markers that sit in otherwise
low-stakes categories, such as the multiple-sclerosis and celiac HLA tags. All of them
live in a medical tab that starts collapsed and renders them the same way the main
report does, so showing someone your character sheet does not show them your medical
findings.

Markers whose main signal is ancestry, such as the ancestry panel, EDAR, ALDH2, lactase
persistence, the Duffy antigen and MC1R, are never scored either, and they do not seed
the rolls, so no sheet rewards one population's common genotype over another's. The
markers that do score still differ somewhat in frequency between populations, as
nearly every variant does, so treat the numbers as a game rather than a comparison.
Your lineage is reported as measured rather than translated into a fantasy race.

### Duels with friends

Two people with sheets of the same skin can fight. Under "Duel a friend", each sheet's
"Make a battle card" button produces a short code holding a nickname, the skin, the
emblem, and each stat's name and number. It holds no genotypes, no rsIDs and nothing
from the medical tab. Send your card as a link, your friend adds theirs, and the duel
page plays best of five rounds. Each round both players roll a d20 and add a bonus of at most ±4 from
the stat in play, so the dice decide most of it. The dice are seeded from both cards,
so both of you see the same fight, and a rematch reseeds them.

Duels run at [superdna.wolg.dev/duel](https://superdna.wolg.dev/duel/), or offline:

```bash
python3 scripts/duel.py SDNA1.… SDNA1.… --out reports/duel.html
```

Cards are not signed, so anyone can edit their numbers. Treat it as a game between
friends, not a measurement of anyone.

## Supported input

| Source | Format | Status |
|---|---|---|
| MyHeritage | CSV raw export | ✅ |
| 23andMe | TXT raw export | ✅ |
| AncestryDNA | TXT raw export | ✅ |
| FamilyTreeDNA | CSV raw export | ✅ |
| LivingDNA | TXT raw export | ✅ |
| WGS VCF (Nebula, Dante, …) | VCF | 🔜 v1.1 |

You can use the file exactly as it downloads: superDNA reads the `.zip` or `.gz` your
provider sends, so there's no need to unpack it first.

### Getting your raw data file

Every major testing company lets you download your raw data for free. Menus move
around, so each provider's own help page is linked in case the steps below have changed.

- **MyHeritage.** Open the DNA menu, choose **Manage DNA kits**, click the three dots
  next to your kit and choose **Download**. Results have to be ready, and only the kit's
  manager can download it. It works from a computer or an Android phone, not an iPhone.
  You get a `.zip`. ([MyHeritage help](https://www.myheritage.com/help/en/articles/12851869-how-do-i-download-my-raw-dna-data-file-from-myheritage))
- **23andMe.** Open **Settings**, find **23andMe Data**, and request a download of your
  raw data. 23andMe emails you when the file is ready. That can be quick, but it can also
  take several days or, by some accounts, a few weeks, so request it early. You get a
  `.zip`. ([23andMe help](https://customercare.23andme.com/hc/en-us/articles/115004310067-Navigating-Your-Raw-Data))
- **AncestryDNA.** Open **DNA**, then your test's **Settings**, and choose **Download DNA
  Data**. Ancestry emails you a confirmation link, which expires after a few days, and
  the link starts the download. You get a `.zip`. ([Ancestry help](https://help-redir.ancestry.com/hc/en-ca/articles/53933317283603-Downloading-DNA-Data))
- **FamilyTreeDNA.** Under **Autosomal DNA** (Family Finder), open **Download Raw Data**
  and choose the **Build 37 concatenated** file. You get a `.csv.gz`, which superDNA
  reads as it is, so you don't need a tool to unpack it. ([FamilyTreeDNA guide](https://www.familytreedna.com/learn/user-guide/family-finder-myftdna/download-raw-data-page))
- **Living DNA.** Sign in at my.livingdna.com, open your profile, accept the consent
  notice for raw data, and download the **autosomal** raw data. ([Living DNA help](https://support.livingdna.com/hc/en-us/articles/360011384960))

Keep the file somewhere private. Once it is on your computer, the company's security no
longer covers it, and it is the most personal file you own.

If you're buying a test today: a **30x whole-genome sequence** (Nebula Genomics,
Dante Labs, Sequencing.com) beats any chip — it reads every position instead of a
preselected ~0.02%.

## Privacy model

- Raw file → parsed by local Python (stdlib only). It never leaves your machine.
- Using the Claude Code skill: Claude sees **only the extracted findings** (a few hundred
  marker genotypes + computed summaries), which transit the Claude API like any
  conversation text. The skill's own rules forbid Claude from reading the raw file.
  If even that is too much, use the CLI path — then nothing touches any network.
- Deep mode downloads public databases *to* you; your data never flows the other way.
- Gated findings (APOE etc.) are withheld by `analyze.py` itself unless consented —
  they never reach the report generator, the narrative, or Claude.
- The generated report is inert HTML — it loads nothing from the network and phones nothing home.

## How the analysis works

1. **Parse & normalize** — five array dialects → one rsID→genotype map. Alleles sorted,
   hemizygous Y/MT collapsed, no-calls dropped, automatic strand-complement fallback
   (arrays report the dbSNP plus strand; literature often doesn't).
2. **Curated core** — 142 markers as JSON data files with per-marker citations
   (PubMed / PharmGKB / OMIM / SNPedia), plus-strand genotype tables calibrated against
   real chip output, and evidence-honesty labels ("weak evidence" categories say so).
3. **Origins** — Y-tree walk over ancestral/derived states (Ensembl-verified alleles)
   with hierarchical consistency checks; supervised EM admixture over 31
   ancestry-informative markers against 1000 Genomes superpopulation frequencies.
4. **Deep mode** — local SQLite of ClinVar pathogenic SNVs + PharmGKB level 1A–2B
   clinical annotations, matched to your exact genotypes; PharmGKB's comparative
   reassurance text ("decreased, but not absent, risk…") is classified apart from
   actionable signal so the report stays readable.
5. **Report** — a designed single-file template + results JSON + (optionally) a
   Claude-written narrative. Every report opens with a methodology section linking its
   public sources, and every card links its citation.

## Honest limitations

- Consumer chips are unreliable for **rare** variants — false-positive rates up to ~40%
  in that class. Anything concerning needs a clinical-grade confirmation. The report
  repeats this wherever it matters.
- Admixture from 31 markers is continental-scale; your provider's estimate is finer.
- MyHeritage exports contain no mitochondrial markers (maternal haplogroup honestly
  reported unavailable). CYP2D6 copy number, HLA typing, and repeat expansions are
  beyond any array.
- Weak-evidence categories (psychology, some fitness/sleep markers) are labeled as such
  in the data files and rendered with that framing.
- **Nothing here is medical advice.**

## Contributing a marker

Most contributions touch exactly one file. Pick the category in `data/markers/`, add an
entry, run the tests, open a pull request:

```json
{
  "rsid": "rs4988235",
  "gene": "MCM6/LCT",
  "trait": "Lactose tolerance",
  "stakes": "low",
  "genotypes": {
    "AA": {"summary": "Lactase persistent — can digest milk as an adult", "effect": "typical"},
    "AG": {"summary": "Lactase persistent (one copy is sufficient)", "effect": "typical"},
    "GG": {"summary": "Likely lactose intolerant as an adult (lactase non-persistent)", "effect": "notable"}
  },
  "citations": [{"label": "Enattah 2002, PMID 11788828", "url": "https://pubmed.ncbi.nlm.nih.gov/11788828/"}]
}
```

A few house rules, all in service of the report being trustworthy:

- **Write genotypes on the plus strand** as dbSNP reports them. The analyzer tries the
  complement automatically, so you don't need both, but getting the primary orientation
  right keeps ambiguous A/T and C/G markers correct.
- **Every marker cites something** — a PubMed ID, PharmGKB, or OMIM for preference. A
  SNPedia page is accepted as a starting point, but a marker resting only on one is by
  definition weak evidence and must be labelled as such. (A chunk of the existing corpus
  is in exactly this position and is being re-cited; new markers should not add to it.)
- **Say when the evidence is thin.** Put "(weak evidence)" in the trait name and hedge the
  summary. A confident sentence about a shaky association is the main way tools like this
  mislead people. Where a professional body has published a position against a test,
  cite that alongside the marker rather than dropping the marker.
- **Describe, don't prescribe.** A summary says what a genotype is associated with. It
  never names a dose, a substitute drug, or something to eat, avoid or take; where there
  is a real next step, that's the `action` field's fixed sentence. On weak-evidence
  markers, frame outcomes as associations ("some studies link it to…"), never as facts
  about the person. `tests/test_marker_wording.py` checks both.
- **Set `stakes` honestly.** Use `"high"` plus a `gate_topic` for anything life-altering
  (neurodegenerative risk, hereditary cancer); those stay behind the consent gate.
- **Add `action` only where there is a real next step**, on the genotype that produces it
  and never on a typical result. One value, chosen for the single most important thing the
  person should do: `"prescriber"` (matters when someone writes a prescription — drug
  metabolism, clotting risk before estrogen or surgery), `"counselor"` (warrants a
  professional conversation and a confirmatory test), `"planning"` (carrier states relevant
  to family planning). The report renders one fixed sentence per value; a flag on a
  reassuring result is how the signal becomes noise.

Add `"sex_limit": "female"` or `"male"` for markers that only apply to one sex.

## Contributing a skin

A skin is two files in `template/skins/`: a JSON definition and a stylesheet. Copy one
of the existing four and change it. The JSON names the stats, groups them, sets the
scale, and says which of the seven aptitudes feed each derived stat:

```json
"stats": {
  "str": { "label": "Strength", "from": ["might"] },
  "cha": { "label": "Charisma", "rolled": true }
}
```

Every aptitude (`might`, `hide`, `senses`, `immunity`, `vitality`, `metabolism`,
`rhythm`) must feed exactly one derived stat, and the tests check that. A skin cannot
change which markers score or what a genotype is worth, so the safety rules hold for
any skin. The stylesheet sets the page's colour variables and adds its own decoration;
the layout, the medical tab and all escaping live in `template/sheet_template.html` and
are shared. Please make skins your own rather than copying a particular game's names
or artwork.

## Development

```bash
python3 -m unittest discover -s tests   # full suite, stdlib only
```

Built test-first throughout. The layout:

```
SKILL.md                  # orchestration instructions for Claude Code
scripts/                  # parse, analyze, haplogroup, admixture, setup_deep, generate_report
data/markers/*.json       # the curated core — add markers here (citation required)
data/haplotree_y.json     # Y-haplogroup tree (Ensembl-verified derived alleles)
data/aim_panel.json       # admixture panel (1000G frequencies, rebuild via build_aim_panel.py)
data/aptitudes.json       # marker -> aptitude routing shared by every game-styled skin
template/report_template.html
template/sheet_template.html, template/skins/   # game-styled sheets
tests/                    # tests/dom_run.js runs page scripts under node when available
```

## Roadmap

- **v1.1**: WGS VCF input (build 38, honest hom-ref/no-call semantics), GWAS Catalog in
  deep mode, mtDNA haplogroup tree content, more curated markers.

## Attribution and license

MIT. Marker selection adapted in part from
[shmlkv/dna-claude-analysis](https://github.com/shmlkv/dna-claude-analysis) (MIT) — thanks!
Data sources: [ClinVar](https://www.ncbi.nlm.nih.gov/clinvar/) (public domain),
[PharmGKB](https://www.pharmgkb.org/) (downloaded by each user, not redistributed),
[1000 Genomes via Ensembl](https://rest.ensembl.org/), [dbSNP](https://www.ncbi.nlm.nih.gov/snp/),
[ISOGG](https://isogg.org/tree/). The bundled `data/sample_genome.csv` is synthetic — no
real person's data ships with this repo.
