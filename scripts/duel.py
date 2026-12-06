"""Write a standalone duel page for two battle cards.

A battle card is the short code a game sheet makes under "Duel a friend". It holds a
nickname, the sheet's skin, its emblem and its stat numbers, and nothing else. This
script checks two cards and writes template/duel_template.html with both filled in,
so the duel also works offline; the dice themselves are rolled by the page, the same
way they are at superdna.wolg.dev/duel/.

    python3 scripts/duel.py SDNA1.... SDNA1.... --out reports/duel.html
"""
import base64
import binascii
import json
import os
import sys
import unicodedata

TEMPLATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "template",
                        "duel_template.html")
PREFIX = "SDNA1."
# These limits and checks mirror decodeCard in template/duel_template.html exactly, so
# a pair this script accepts is a pair the page it writes will play.
MAX_CODE, MAX_NAME, MAX_LABEL, MAX_KEY, MAX_SKIN, MAX_EMBLEM, MAX_STATS = \
    4000, 24, 28, 32, 32, 40, 12
MAX_NUMBER = 10000
CARD_FIELDS = {"v", "k", "n", "e", "f", "c", "s"}


def _int(v):
    """A whole number within bounds, as JavaScript's Number.isInteger sees it."""
    if isinstance(v, bool):
        return False
    if isinstance(v, float):
        if v != v or v in (float("inf"), float("-inf")) or not v.is_integer():
            return False
    elif not isinstance(v, int):
        return False
    return abs(v) <= MAX_NUMBER


def _str(v, limit):
    """Non-empty, within limit counted in UTF-16 units (as JavaScript counts), and free
    of control and formatting characters such as bidi overrides."""
    if not isinstance(v, str) or not v:
        return False
    if len(v.encode("utf-16-le")) // 2 > limit:
        return False
    return not any(unicodedata.category(ch) in ("Cc", "Cf") for ch in v)


def decode_card(code):
    """The card as a dict, or ValueError saying what is wrong with it."""
    code = (code or "").strip()
    if not code.startswith(PREFIX) or len(code) > MAX_CODE:
        raise ValueError(f"not a superdna battle card (codes start with {PREFIX})")
    body = code[len(PREFIX):]
    try:
        card = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)).decode("utf-8"))
    except (binascii.Error, UnicodeDecodeError, ValueError):
        raise ValueError("the card code is damaged; copy it again in full") from None
    ok = (isinstance(card, dict) and set(card) <= CARD_FIELDS
          and type(card.get("v")) is int and card["v"] == 1
          and _str(card.get("k"), MAX_SKIN) and _str(card.get("n"), MAX_NAME)
          and _int(card.get("f")) and _int(card.get("c")) and card["f"] < card["c"]
          and isinstance(card.get("s"), list) and 0 < len(card["s"]) <= MAX_STATS
          and (card.get("e") is None or _str(card.get("e"), MAX_EMBLEM)))
    if not ok:
        raise ValueError("the card is not in a format this version understands")
    keys = set()
    for stat in card["s"]:
        if not (isinstance(stat, list) and len(stat) == 4 and _str(stat[0], MAX_KEY)
                and _str(stat[1], MAX_LABEL) and _int(stat[2])
                and card["f"] <= stat[2] <= card["c"] and stat[3] in ("d", "r")
                and stat[0] not in keys):
            raise ValueError("the card has a stat this version can't read")
        keys.add(stat[0])
    return card


def check_pair(a, b):
    if a["k"] != b["k"]:
        raise ValueError(f"the cards come from different skins ({a['k']} and {b['k']}); "
                         "both players need a card from the same skin")
    if sorted(s[0] for s in a["s"]) != sorted(s[0] for s in b["s"]) \
            or (a["f"], a["c"]) != (b["f"], b["c"]):
        raise ValueError("the cards don't share the same stats")


def write_duel(code_a, code_b, out_path, template_path=TEMPLATE):
    a, b = decode_card(code_a), decode_card(code_b)
    check_pair(a, b)
    if code_a.strip() == code_b.strip():
        raise ValueError("both codes are the same card; each player needs their own")
    with open(template_path, encoding="utf-8") as f:
        html = f.read()
    cards = json.dumps({"a": code_a.strip(), "b": code_b.strip()}).replace("</", "<\\/")
    html = html.replace("/*__DUEL_CARDS__*/null", cards, 1)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html)
    return out_path


def main(argv=None):
    import argparse

    ap = argparse.ArgumentParser(description="Write a duel page for two battle cards")
    ap.add_argument("card_a")
    ap.add_argument("card_b")
    ap.add_argument("--out", default="reports/duel.html")
    args = ap.parse_args(argv)
    try:
        path = write_duel(args.card_a, args.card_b, args.out)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(1)
    print(f"duel written to {path}")


if __name__ == "__main__":
    main()
