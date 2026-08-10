"""Merge the report template with results JSON and Claude-written narrative JSON
into a single self-contained HTML file."""
import json
import os
import time

_TEMPLATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "template", "report_template.html")

# Stamped into the report's provenance block so a page can be traced to the code
# that produced it.
VERSION = "1.1.0-dev"


def _js_json(obj):
    """JSON safe to embed inside a <script> block."""
    return json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")


def generate_report(results, narrative, out_path, template_path=_TEMPLATE):
    with open(template_path, encoding="utf-8") as f:
        html = f.read()
    html = html.replace("/*__RESULTS_JSON__*/null", _js_json(results))
    html = html.replace("/*__NARRATIVE_JSON__*/null", _js_json(narrative or {}))
    html = html.replace("__GENERATED__", time.strftime("%B %d, %Y"))
    html = html.replace("__VERSION__", VERSION)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html)
    return out_path


def main(argv=None):
    import argparse
    import sys

    ap = argparse.ArgumentParser(description="Generate the HTML report")
    ap.add_argument("results_json")
    ap.add_argument("--narrative", help="optional narrative JSON file")
    ap.add_argument("--out", default="reports/report.html")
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
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    path = generate_report(results, narrative, args.out)
    print(f"report written to {path}")


if __name__ == "__main__":
    main()
