"""Battle cards and duels.

Cards are made by the sheet page itself (run under node), so these tests check the
card a real user would send, not a hand-built one.
"""
import base64
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

import duel  # noqa: E402
import sheets  # noqa: E402
from generate_report import SHEET_TEMPLATE, generate_report, skin_css  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
NODE = shutil.which("node")
DUEL_TEMPLATE = os.path.join(HERE, "..", "template", "duel_template.html")


def _results(genotype):
    """Results that differ only in one low-stakes genotype, so two people differ."""
    return {
        "meta": {"format": "23andme", "called": 600000, "no_calls": 0},
        "findings": {
            "traits": [{"rsid": "rs713598", "gene": "TAS2R38", "trait": "Bitter taste",
                        "stakes": "low", "genotype": genotype, "summary": "s",
                        "effect": "typical"}],
            "health": [{"rsid": "rs429358", "gene": "APOE", "trait": "SECRET-HEALTH",
                        "stakes": "high", "genotype": "CT", "summary": "SECRET",
                        "effect": "notable"}],
        },
        "not_covered": [], "gated_available": [], "origins": {},
    }


def _decode(code):
    body = code[len("SDNA1."):]
    return json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))


def _encode(card):
    raw = base64.urlsafe_b64encode(json.dumps(card).encode()).decode().rstrip("=")
    return "SDNA1." + raw


@unittest.skipUnless(NODE, "node is not installed")
class TestCardsFromRealSheets(unittest.TestCase):
    """Builds cards by running each skin's sheet page and pressing its card builder."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.cards = {}
        mapping = sheets.load_mapping()
        for skin_name in ("tabletop", "starship"):
            skin = sheets.load_skin(skin_name)
            for person, genotype in (("Ana", "GG"), ("Ben", "CC")):
                out = os.path.join(cls.tmp, f"{skin_name}-{person}.html")
                results = _results(genotype)
                generate_report(results, None, out, template_path=SHEET_TEMPLATE,
                                stats=sheets.score_skin(results, skin, mapping),
                                css=skin_css(skin_name))
                with open(out, "a", encoding="utf-8") as f:
                    f.write('<script>document.getElementById("card-code").textContent = '
                            f'window.superdnaBuildCard({json.dumps(person)});</script>')
                run = subprocess.run([NODE, os.path.join(HERE, "dom_run.js"), out],
                                     capture_output=True, text=True, timeout=30)
                if run.returncode:
                    raise AssertionError(run.stderr)
                cls.cards[(skin_name, person)] = json.loads(run.stdout)["card-code"]["textContent"]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_a_card_holds_only_the_declared_fields(self):
        for key, code in self.cards.items():
            with self.subTest(card=key):
                card = _decode(code)
                self.assertEqual(set(card), {"v", "k", "n", "e", "f", "c", "s"})
                self.assertEqual(card["n"], key[1])
                self.assertEqual(card["k"], key[0])

    def test_a_card_never_carries_genotypes_rsids_or_medical_text(self):
        for key, code in self.cards.items():
            with self.subTest(card=key):
                text = json.dumps(_decode(code))
                for forbidden in ("rs713598", "rs429358", "TAS2R38", "APOE", "SECRET",
                                  "\"GG\"", "\"CC\"", "\"CT\""):
                    self.assertNotIn(forbidden, text)

    def test_card_stats_match_the_sheet(self):
        skin = sheets.load_skin("tabletop")
        stats = sheets.score_skin(_results("GG"), skin, sheets.load_mapping())
        card = _decode(self.cards[("tabletop", "Ana")])
        self.assertEqual({s[0]: s[2] for s in card["s"]},
                         {k: v["value"] for k, v in stats["stats"].items()})
        self.assertEqual({s[0] for s in card["s"] if s[3] == "r"},
                         {k for k, v in stats["stats"].items() if v["mode"] == "rolled"})

    def test_python_accepts_real_cards_and_pairs_same_skins_only(self):
        a = duel.decode_card(self.cards[("tabletop", "Ana")])
        b = duel.decode_card(self.cards[("tabletop", "Ben")])
        duel.check_pair(a, b)
        with self.assertRaisesRegex(ValueError, "different skins"):
            duel.check_pair(a, duel.decode_card(self.cards[("starship", "Ben")]))

    def test_the_sheet_refuses_an_empty_or_long_nickname(self):
        skin = sheets.load_skin("tabletop")
        out = os.path.join(self.tmp, "names.html")
        generate_report(_results("GG"), None, out, template_path=SHEET_TEMPLATE,
                        stats=sheets.score_skin(_results("GG"), skin, sheets.load_mapping()),
                        css=skin_css("tabletop"))
        probe = ('<script>const r = [];'
                 'for (const n of ["", "   ", "x".repeat(25)]) {'
                 ' try { window.superdnaBuildCard(n); r.push("made"); } catch (e) { r.push("refused"); } }'
                 'document.getElementById("card-code").textContent = r.join(",");</script>')
        with open(out, "a", encoding="utf-8") as f:
            f.write(probe)
        run = subprocess.run([NODE, os.path.join(HERE, "dom_run.js"), out],
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(json.loads(run.stdout)["card-code"]["textContent"],
                         "refused,refused,refused")


class TestPythonCardChecks(unittest.TestCase):
    def setUp(self):
        self.card = {"v": 1, "k": "tabletop", "n": "Ana", "e": "Ranger", "f": 3, "c": 18,
                     "s": [["str", "Strength", 11, "d"], ["cha", "Charisma", 9, "r"]]}

    def test_a_well_formed_card_decodes(self):
        self.assertEqual(duel.decode_card(_encode(self.card)), self.card)

    def test_malformed_cards_are_refused(self):
        bad = {
            "wrong prefix": "XYZ1.abc",
            "not base64 json": "SDNA1.@@@@",
            "too long": "SDNA1." + "A" * 5000,
        }
        breakages = {
            "extra field": lambda c: c.__setitem__("rsid", "rs1"),
            "value above scale": lambda c: c["s"][0].__setitem__(2, 19),
            "unknown mode": lambda c: c["s"][0].__setitem__(3, "x"),
            "duplicate stat": lambda c: c["s"].append(["str", "Strength", 10, "d"]),
            "long name": lambda c: c.__setitem__("n", "x" * 25),
            "flat scale": lambda c: c.__setitem__("c", 3),
            "nan value": lambda c: c["s"][0].__setitem__(2, float("nan")),
            "no stats": lambda c: c.__setitem__("s", []),
            "wrong version": lambda c: c.__setitem__("v", 2),
        }
        for label, breakage in breakages.items():
            card = copy.deepcopy(self.card)
            breakage(card)
            bad[label] = "SDNA1." + base64.urlsafe_b64encode(
                json.dumps(card, allow_nan=True).encode()).decode().rstrip("=")
        for label, code in bad.items():
            with self.subTest(case=label):
                with self.assertRaises(ValueError):
                    duel.decode_card(code)

    def test_write_duel_injects_both_cards_and_refuses_a_self_duel(self):
        tmp = tempfile.mkdtemp()
        try:
            a = _encode(self.card)
            b = _encode(dict(self.card, n="Ben"))
            out = duel.write_duel(a, b, os.path.join(tmp, "duel.html"))
            html = open(out, encoding="utf-8").read()
            self.assertIn(a, html)
            self.assertIn(b, html)
            self.assertNotIn("/*__DUEL_CARDS__*/", html)
            with self.assertRaisesRegex(ValueError, "same card"):
                duel.write_duel(a, a, os.path.join(tmp, "self.html"))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


@unittest.skipUnless(NODE, "node is not installed")
class TestDuelLogic(unittest.TestCase):
    """Drives the duel page's own logic (window.SuperdnaDuel) under node."""

    A = {"v": 1, "k": "tabletop", "n": "Ana", "e": "Ranger", "f": 3, "c": 18,
         "s": [["str", "Strength", 11, "d"], ["dex", "Dexterity", 12, "d"],
               ["con", "Constitution", 10, "d"], ["int", "Intelligence", 9, "r"],
               ["wis", "Wisdom", 13, "d"], ["cha", "Charisma", 12, "r"]]}
    B = dict(A, n="Ben", e="Fighter", s=[[k, l, v + d, m] for (k, l, v, m), d in
                                         zip(A["s"], (2, -1, 0, 1, -2, 0))])

    def js(self, expr, template=DUEL_TEMPLATE):
        run = subprocess.run([NODE, os.path.join(HERE, "duel_run.js"), template, expr],
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def play(self, first, second, rematch=0):
        return self.js(
            "(() => { const D = window.SuperdnaDuel;"
            f" const a = D.decodeCard({json.dumps(_encode(first))});"
            f" const b = D.decodeCard({json.dumps(_encode(second))});"
            f" D.sameSheet(a, b); return D.play(a, b, {rematch}); }})()")

    def test_a_duel_is_best_of_five_and_ends_at_three(self):
        result = self.play(self.A, self.B)
        self.assertIn(3, result["score"])
        self.assertLessEqual(len(result["rounds"]), 5)
        self.assertEqual(sum(result["score"]), len(result["rounds"]))
        self.assertEqual(result["winner"], "a" if result["score"][0] == 3 else "b")

    def test_the_same_cards_give_the_same_fight(self):
        self.assertEqual(self.play(self.A, self.B), self.play(self.A, self.B))

    def test_order_does_not_change_the_fight(self):
        ab, ba = self.play(self.A, self.B), self.play(self.B, self.A)
        winner_ab = (self.A if ab["winner"] == "a" else self.B)["n"]
        winner_ba = (self.B if ba["winner"] == "a" else self.A)["n"]
        self.assertEqual(winner_ab, winner_ba)
        self.assertEqual(len(ab["rounds"]), len(ba["rounds"]))
        for x, y in zip(ab["rounds"], ba["rounds"]):
            self.assertEqual(x["key"], y["key"])
            self.assertEqual(x["a"], y["b"])

    def test_rematches_reseed_the_dice(self):
        fights = [json.dumps(self.play(self.A, self.B, r)["rounds"]) for r in range(6)]
        self.assertGreater(len(set(fights)), 1)

    def test_no_round_is_left_tied_and_rolls_are_d20(self):
        for r in range(10):
            for round_ in self.play(self.A, self.B, r)["rounds"]:
                a, b = round_["a"], round_["b"]
                self.assertNotEqual(a["roll"] + a["bonus"], b["roll"] + b["bonus"])
                for side in (a, b):
                    self.assertTrue(1 <= side["roll"] <= 20)
                    self.assertTrue(-4 <= side["bonus"] <= 4)

    def test_bonus_maps_the_scale_to_plus_minus_four(self):
        out = self.js("(() => { const D = window.SuperdnaDuel; const c = {floor: 0, ceil: 100};"
                      " return [D.bonus(c, 0), D.bonus(c, 50), D.bonus(c, 100)]; })()")
        self.assertEqual(out, [-4, 0, 4])

    def test_the_page_and_python_refuse_the_same_cards(self):
        invalid_utf8 = "SDNA1." + base64.urlsafe_b64encode(
            b'{"v":1,"k":"tabletop","n":"\xff\xfe","f":3,"c":18,"s":[["str","S",10,"d"]]}'
        ).decode().rstrip("=")
        huge = "SDNA1." + base64.urlsafe_b64encode(
            ('{"v":1,"k":"tabletop","n":"A","f":3,"c":1' + "0" * 400
             + ',"s":[["str","S",10,"d"]]}').encode()).decode().rstrip("=")
        cases = {
            "wrong prefix": "XYZ1.abc",
            "long name": _encode(dict(self.A, n="x" * 25)),
            "value above scale": _encode(dict(self.A, s=[["str", "Strength", 99, "d"]])),
            "wrong version": _encode(dict(self.A, v=2)),
            "boolean version": _encode(dict(self.A, v=True)),
            "hidden extra field": _encode(dict(self.A, medical={"rs429358": "CT"})),
            "huge scale": _encode(dict(self.A, f=-10**308, c=10**308,
                                       s=[["str", "S", 10**308, "d"]])),
            "huge integer literal": huge,
            "fractional value": _encode(dict(self.A, s=[["str", "S", 10.5, "d"]])),
            "13 emoji name": _encode(dict(self.A, n="\U0001F600" * 13)),
            "bidi override name": _encode(dict(self.A, n="Ana\u202e21")),
            "zero-width name": _encode(dict(self.A, n="\u200b")),
            "invalid utf-8": invalid_utf8,
        }
        for label, code in cases.items():
            with self.subTest(case=label):
                with self.assertRaises(ValueError):
                    duel.decode_card(code)
                verdict = self.js("(() => { try { window.SuperdnaDuel.decodeCard("
                                  f"{json.dumps(code)}); return 'accepted'; }}"
                                  " catch (e) { return 'refused'; } })()")
                self.assertEqual(verdict, "refused")

    def test_the_page_and_python_accept_the_same_edge_cases(self):
        cases = {"12 emoji name": dict(self.A, n="\U0001F600" * 12),
                 "whole float value": dict(self.A, s=[["str", "S", 10.0, "d"]]),
                 "no emblem": dict(self.A, e=None)}
        for label, card in cases.items():
            with self.subTest(case=label):
                code = _encode(card)
                duel.decode_card(code)
                verdict = self.js("(() => { try { window.SuperdnaDuel.decodeCard("
                                  f"{json.dumps(code)}); return 'accepted'; }}"
                                  " catch (e) { return e.message; } })()")
                self.assertEqual(verdict, "accepted")

    def test_a_shared_card_is_rebuilt_from_its_checked_fields(self):
        genuine = _encode(self.A)
        rebuilt = self.js(f"window.SuperdnaDuel.decodeCard({json.dumps(genuine)}).code")
        self.assertEqual(_decode(rebuilt), self.A)

    def test_comma_joined_keys_do_not_pass_as_the_same_stats(self):
        one = dict(self.A, s=[["a,b", "AB", 10, "d"]])
        two = dict(self.A, n="Ben", s=[["a", "A", 10, "d"], ["b", "B", 10, "d"]])
        verdict = self.js("(() => { const D = window.SuperdnaDuel; try { D.sameSheet("
                          f"D.decodeCard({json.dumps(_encode(one))}),"
                          f" D.decodeCard({json.dumps(_encode(two))})); return 'paired'; }}"
                          " catch (e) { return e.message; } })()")
        self.assertIn("don't share the same stats", verdict)
        with self.assertRaises(ValueError):
            duel.check_pair(duel.decode_card(_encode(one)), duel.decode_card(_encode(two)))

    def test_the_page_refuses_cards_from_different_skins(self):
        other = dict(self.B, k="starship")
        verdict = self.js("(() => { const D = window.SuperdnaDuel; try { D.sameSheet("
                          f"D.decodeCard({json.dumps(_encode(self.A))}),"
                          f" D.decodeCard({json.dumps(_encode(other))})); return 'paired'; }}"
                          " catch (e) { return e.message; } })()")
        self.assertIn("different skins", verdict)


class TestDuelPage(unittest.TestCase):
    def test_the_page_never_writes_html_from_a_card(self):
        with open(DUEL_TEMPLATE, encoding="utf-8") as f:
            html = f.read()
        self.assertNotIn("innerHTML", html)
        self.assertNotIn("insertAdjacentHTML", html)
        self.assertNotIn("document.write", html)


if __name__ == "__main__":
    unittest.main()
