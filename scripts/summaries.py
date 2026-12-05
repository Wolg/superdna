"""Rule-based summaries for a report that has no written narrative.

With Claude Code, the report's title, intro, category blurbs and origins paragraph
are written by the model from the extracted findings. Everywhere else (the plain
CLI, the browser version) those slots would be empty. This module fills them with
fixed sentences built from counts and the findings' own trait names, so a reader can
still take in a section at a glance.

The sentences report what is in the findings and nothing more. They never
interpret, rank or reassure, and a finding with an `action` is only ever pointed
to: the report itself renders the fixed action sentence next to it.
"""

CATEGORY_NAMES = {
    "traits": "traits", "nutrition": "nutrition", "fitness": "fitness", "sleep": "sleep",
    "psychology": "mind", "pain": "pain", "skin": "skin", "senses": "vision and hearing",
    "immunity": "immunity", "detox": "xenobiotic metabolism", "longevity": "longevity",
    "hormones": "hormones", "pharmacogenomics": "medications", "health": "health",
    "carrier": "carrier status", "deep_health": "deep health scan",
    "deep_pgx": "extended drug response",
}

# Category order matches the report, so "spread across" lists read top to bottom.
ORDER = tuple(CATEGORY_NAMES)

POPULATIONS = {"EUR": "European", "AFR": "African", "EAS": "East Asian",
               "SAS": "South Asian", "AMR": "Admixed American"}

MAX_NAMED = 4

PROVIDERS = {"myheritage": "MyHeritage", "23andme": "23andMe", "ancestry": "AncestryDNA",
             "ftdna": "FamilyTreeDNA", "livingdna": "LivingDNA"}

_WORDS = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
          "ten", "eleven", "twelve")


def _lead(n, noun):
    """A count that starts a sentence: a word up to twelve, as prose style asks."""
    word = _WORDS[n] if n < len(_WORDS) else str(n)
    return f"{word[:1].upper()}{word[1:]} {noun if n == 1 else noun + 's'}"


def _plural(n, one, many=None):
    return f"{n} {one if n == 1 else (many or one + 's')}"


def _join(items):
    items = list(items)
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def _named(findings):
    """Up to MAX_NAMED trait names, lower-cased mid-sentence, with a remainder count."""
    names = []
    for f in findings:
        trait = (f.get("trait") or f.get("gene") or f.get("rsid") or "").strip()
        trait = trait.replace(" (weak evidence)", "")
        if trait and trait not in names:
            names.append(trait[0].lower() + trait[1:] if not trait[:2].isupper() else trait)
    shown = names[:MAX_NAMED]
    if len(names) > MAX_NAMED:
        shown.append(_plural(len(names) - MAX_NAMED, "other"))
    return _join(shown)


def category_blurb(category, findings):
    if not findings:
        return ""
    n = len(findings)
    notable = [f for f in findings if f.get("effect") == "notable"]
    carriers = [f for f in findings if f.get("effect") == "carrier"]
    actionable = [f for f in findings if f.get("action")]

    if not notable and not carriers:
        text = ("Your one marker here came back typical." if n == 1
                else f"All {n} markers here came back typical.")
    else:
        parts = []
        if notable:
            parts.append(f"{_plural(len(notable), 'stands', 'stand')} out: {_named(notable)}")
        if carriers:
            parts.append(f"{_plural(len(carriers), 'is a carrier result', 'are carrier results')}"
                         f" ({_named(carriers)})")
        rest = n - len(notable) - len(carriers)
        text = f"Of {_plural(n, 'marker')} read here, " + "; ".join(parts) + "."
        if rest:
            text += " The rest are typical."
    if actionable:
        text += (f" {_plural(len(actionable), 'result comes', 'results come')} with a next step,"
                 " marked below.")
    if category == "psychology":
        text += " Evidence in this section is weak, so read it lightly."
    if category == "carrier" and carriers:
        text += " Carrier results matter only for family planning."
    return text


def intro(results):
    findings = results.get("findings", {})
    meta = results.get("meta", {})
    total = sum(len(v) for v in findings.values())
    notable_cats = [c for c in ORDER if any(f.get("effect") == "notable"
                                            for f in findings.get(c, []))]
    n_notable = sum(1 for v in findings.values() for f in v if f.get("effect") == "notable")
    actionable = [c for c in ORDER if any(f.get("action") for f in findings.get(c, []))]

    called = meta.get("called") or 0
    fmt = PROVIDERS.get(meta.get("format"), "raw DNA")
    text = (f"This report reads {called:,} positions from your {fmt} file and interprets "
            f"{_plural(total, 'curated marker')} among them.")
    if n_notable:
        text += (f" {_lead(n_notable, 'finding')} came back notable, in "
                 f"{_join(CATEGORY_NAMES[c] for c in notable_cats)}.")
    else:
        text += " Every one of them came back typical."
    if actionable:
        text += (" Start with " + _join(CATEGORY_NAMES[c] for c in actionable) + ": "
                 + ("it holds" if len(actionable) == 1 else "they hold")
                 + " the results that come with a next step.")
    return text


def origins(results):
    o = results.get("origins") or {}
    y = (o.get("y_haplogroup") or {}).get("haplogroup")
    mt = (o.get("mt_haplogroup") or {}).get("haplogroup")
    lines = []
    if y and mt:
        lines.append(f"Your paternal line falls in haplogroup {y} and your maternal line in {mt}.")
    elif y:
        lines.append(f"Your paternal line falls in haplogroup {y}.")
    elif mt:
        lines.append(f"Your maternal line falls in haplogroup {mt}.")

    adm = o.get("admixture") or {}
    props = {}
    for k, v in (adm.get("proportions") or {}).items():
        try:
            v = float(v)
        except (TypeError, ValueError):
            continue
        if k in POPULATIONS and v > 0:
            props[k] = v
    if props:
        ranked = sorted(props.items(), key=lambda kv: -kv[1])
        top, share = ranked[0]
        main = f"Your ancestry estimate is {round(share * 100)}% {POPULATIONS[top]}"
        others = [f"{POPULATIONS[k]} {round(v * 100)}%" for k, v in ranked[1:]
                  if round(v * 100) >= 1]
        main += (", with " + _join(others) + "." if others else ".")
        caveat = (f" It is a continental-scale estimate from "
                  f"{_plural(int(adm.get('markers_used') or 0), 'marker')}")
        caveat += ", so treat the small shares as rough." if others else "."
        lines.append(main + caveat)
    return " ".join(lines)


def complete(results, narrative=None):
    """Fill every narrative slot a written narrative left empty.

    Written text always wins, field by field and category by category. The result
    records which source each slot came from, so the page can say so.
    """
    out = dict(narrative or {})
    filled = []
    if not out.get("intro"):
        out["intro"] = intro(results)
        filled.append("intro")
    if not out.get("origins"):
        text = origins(results)
        if text:
            out["origins"] = text
            filled.append("origins")
    cats = dict(out.get("categories") or {})
    for cat, findings in (results.get("findings") or {}).items():
        if not cats.get(cat) and isinstance(findings, list):
            text = category_blurb(cat, findings)
            if text:
                cats[cat] = text
                filled.append(f"categories.{cat}")
    out["categories"] = cats
    if filled:
        out["generated_by_rules"] = filled
    return out
