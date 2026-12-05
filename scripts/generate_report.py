"""Merge the report template with results JSON and Claude-written narrative JSON
into a single self-contained HTML file."""
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import sheets  # noqa: E402
import summaries  # noqa: E402

_TEMPLATE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "template")
_TEMPLATE = os.path.join(_TEMPLATE_DIR, "report_template.html")

SHEET_TEMPLATE = os.path.join(_TEMPLATE_DIR, "sheet_template.html")

# The monograph is the report. Every skin in template/skins is a game-styled view of
# the same results, generated only when the user asks for one, and all of them share
# SHEET_TEMPLATE so the medical tab and the escaping exist in one place.
SKINS = tuple(n for n in sheets.skin_names() if n != "monograph")
THEMES = {"monograph": _TEMPLATE, **{name: SHEET_TEMPLATE for name in SKINS}}

# Stamped into the report's provenance block so a page can be traced to the code
# that produced it.
VERSION = "1.1.0-dev"


def _js_json(obj):
    """JSON safe to embed inside a <script> block."""
    return (json.dumps(obj, ensure_ascii=False)
            .replace("</", "<\\/").replace("<!--", "<\\u0021--"))


def skin_css(name, skins_dir=sheets.SKINS_DIR):
    with open(os.path.join(skins_dir, name + ".css"), encoding="utf-8") as f:
        css = f.read()
    if "</" in css:
        raise ValueError(f"skin {name!r} stylesheet may not contain '</'")
    return css


def generate_report(results, narrative, out_path, template_path=_TEMPLATE, stats=None,
                    css=""):
    with open(template_path, encoding="utf-8") as f:
        html = f.read()
    if os.path.abspath(template_path) == os.path.abspath(_TEMPLATE):
        # The monograph always has every narrative slot filled: by Claude when it
        # wrote one, otherwise by fixed rules (see summaries.py).
        narrative = summaries.complete(results, narrative)
    # One pass over the template, so a placeholder that happens to appear inside the
    # user's own data (a narrative quoting one, say) is never substituted a second time.
    values = {
        "/*__RESULTS_JSON__*/null": _js_json(results),
        "/*__NARRATIVE_JSON__*/null": _js_json(narrative or {}),
        "/*__STATS_JSON__*/null": _js_json(stats or {}),
        "/*__SKIN_CSS__*/": css,
        "__GENERATED__": time.strftime("%B %d, %Y"),
        "__VERSION__": VERSION,
    }
    pattern = re.compile("|".join(re.escape(k) for k in values))
    html = pattern.sub(lambda m: values[m.group(0)], html)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html)
    return out_path


def main(argv=None):
    import argparse

    ap = argparse.ArgumentParser(description="Generate the HTML report")
    ap.add_argument("results_json")
    ap.add_argument("--narrative", help="optional narrative JSON file")
    ap.add_argument("--out", default="reports/report.html")
    ap.add_argument("--theme", default="monograph", choices=sorted(THEMES),
                    help="monograph (default), or one of the game-styled views")
    args = ap.parse_args(argv)

    def fail(message):
        print(f"error: {message}", file=sys.stderr)
        sys.exit(1)

    if not os.path.exists(args.results_json):
        fail(f"results file not found: {args.results_json} — run scripts/analyze.py first")
    try:
        with open(args.results_json, encoding="utf-8") as f:
            results = json.load(f)
    except ValueError:
        fail(f"{args.results_json} is not valid JSON — regenerate it with scripts/analyze.py")
    narrative = None
    if args.narrative:
        if not os.path.exists(args.narrative):
            fail(f"narrative file not found: {args.narrative}")
        with open(args.narrative, encoding="utf-8") as f:
            narrative = json.load(f)
    stats, css = None, ""
    if args.theme in SKINS:
        try:
            skin = sheets.load_skin(args.theme)
            stats = sheets.score_skin(results, skin, sheets.load_mapping())
            css = skin_css(args.theme)
        except (OSError, ValueError) as exc:
            fail(f"could not load the {args.theme} skin: {exc}")

    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    path = generate_report(results, narrative, args.out,
                           template_path=THEMES[args.theme], stats=stats, css=css)
    print(f"report written to {path}")


if __name__ == "__main__":
    main()
