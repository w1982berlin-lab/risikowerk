import datetime as dt
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import ergebnis
import welt

Q = {"url": "https://www.sec.gov/x", "titel": "T", "datum": None}
HEUTE = dt.date(2026, 12, 30)


def stelle(name, themen=(), ziele=(), geprueft=True):
    return {"name": name, "themen": set(themen), "geprueft": geprueft,
            "ziele": [{"was": w, "jahr": j, "themen": {t}, "quelle": Q} for w, j, t in ziele]}


def abteilung(name, stellen):
    return {"name": name, "seite": name + ".html", "farbe": "#000", "stellen": stellen}


KI, GES = "KI + Technik", "Gesundheit"


class TestWelt(unittest.TestCase):
    def test_jede_abteilung_zaehlt_gleich(self):
        abt = [abteilung("A", [stelle(str(i), [KI]) for i in range(100)]), abteilung("B", [stelle("x"), stelle("y", [GES])])]
        r = {x["thema"]: x for x in welt.interessen(abt)}
        self.assertEqual((r[KI]["prozent"], r[KI]["punkte"]), ([100, 0], 50))
        self.assertEqual(r[GES]["punkte"], 25)

    def test_ziele_nur_naechste_5_jahre_und_jeder_einmal(self):
        abt = [abteilung("A", [stelle("a", ziele=[("x", 2027, KI), ("y", 2027, KI), ("z", 2031, KI), ("alt", 2026, KI), ("spät", 2032, KI), ("o", None, KI)])])]
        r = welt.ziele_5_jahre(abt, HEUTE)
        self.assertEqual(r["jahre"], [2027, 2028, 2029, 2030, 2031])
        self.assertEqual(r["zeilen"], [{"thema": KI, "jahre": [1, 0, 0, 0, 1], "alle": 1}])
        self.assertEqual(r["ohne_jahr"], 1)

    def test_beispiel_geprueft_zuerst(self):
        abt = [abteilung("A", [stelle("neu", ziele=[("10 Werke", 2031, KI)], geprueft=False), stelle("alt", ziele=[("5 Werke", 2028, KI), ("zu spät", 2040, KI)])])]
        self.assertEqual([(b["wer"], b["ziel"]["jahr"]) for b in welt.beispiele(abt, KI, HEUTE)], [("alt", 2028)])

    def test_mensch_und_familie_nur_einmal(self):
        mensch, familie = (stelle(n, ziele=[("5 Werke " + n, 2030, KI)]) | {"wer": "arnault"} for n in ("Bernard", "Familie"))
        abt = [abteilung("Menschen", [mensch]), abteilung("Familien", [familie])]
        self.assertEqual(welt.ziele_5_jahre(abt, HEUTE)["zeilen"][0]["alle"], 1)
        self.assertEqual([b["wer"] for b in welt.beispiele(abt, KI, HEUTE)], ["Bernard"])

    def test_neue_abteilung_kommt_automatisch_dazu(self):
        neu = [stelle(f"S{i}", [KI], [("<b>Ziel", 2030, KI)]) for i in range(welt.MIN_STELLEN)]
        kaputt = mock.Mock(side_effect=ValueError("kaputt"))
        with mock.patch.object(welt, "ABTEILUNGEN", (("Vereine", "v.html", "#123456", lambda: neu), ("Klein", "k.html", "#111", lambda: neu[:3]), ("Defekt", "d.html", "#222", kaputt))), \
                mock.patch("sys.stdout"):
            abt = welt.lade()
        self.assertEqual([a["name"] for a in abt], ["Vereine"])
        s = welt.sektion_html(abt, HEUTE)
        self.assertIn("20 Vereine", s)
        self.assertNotIn("<b>Ziel", s)

    def test_echte_daten_und_themen(self):
        abt = welt.lade()
        self.assertTrue({"Firmen", "Menschen"} <= {a["name"] for a in abt})
        namen = {n for n, _, _ in welt.ps.GEMEINSAM}
        self.assertTrue(all(s["themen"] <= namen | set(welt.EXTRA.values()) for a in abt for s in a["stellen"]))
        self.assertTrue(set(welt.KAT_THEMA.values()) <= namen)

    def test_steht_ganz_oben_auf_der_ersten_seite(self):
        s = ergebnis.baue_seite(None, None, None, None, welt=welt.sektion_html([abteilung("A", [stelle("a", [KI])])], HEUTE))
        self.assertLess(s.index('id="welt"'), s.index('class="hero"'))
        self.assertNotIn('id="welt"', ergebnis.baue_seite(None, None, None, None))


if __name__ == "__main__":
    unittest.main()
