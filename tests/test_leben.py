import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import ergebnis
import leben

HEUTE = dt.date(2026, 12, 30)
CSV = "Entity,Code,Year,Wert,Wert (Projected)\nWorld,,1949,1,\nWorld,,1950,46.4,\nWorld,,2023,73.2,\nWorld,,2024,,73.3\nWorld,,2033,,74.8\nWorld,,2050,,80\nGermany,DEU,1950,66.8,\nMars,,1950,5,\n"


class TestLeben(unittest.TestCase):
    def test_auswerten(self):
        r = leben.auswerten(CSV, (0, 1))
        self.assertEqual(r["Welt"], {"werte": {1950: 46.4, 2023: 73.2, 2024: 73.3, 2033: 74.8}, "vorschau_ab": 2024})
        self.assertIsNone(r["Deutschland"]["vorschau_ab"])
        self.assertNotIn("Europa", r)                       # nichts wird aufgefüllt

    def test_wert_und_zahl(self):
        r = {"x": leben.auswerten(CSV, (0, 1))}
        self.assertEqual(leben.wert(r, "x", "Welt", 2026), (73.3, 2024))
        self.assertEqual(leben.wert(r, "x", "Deutschland", 2026), (None, None))     # 1950 ist nicht „heute“
        self.assertEqual(leben.wert(r, "x", "Deutschland", 2033), (None, None))
        self.assertEqual([leben.zahl(1335.27), leben.zahl(2.09, 1), leben.zahl(None)], ["1.335", "2,1", "–"])

    def test_echte_daten_sind_vollstaendig_und_plausibel(self):
        r = leben.lade()["reihen"]
        for o, *_ in leben.ORTE:
            for k in ("alter", "je_rentner", "menschen"):
                self.assertEqual(set(r[k][o]["werte"]), set(range(1950, 2034)), (k, o))
                self.assertEqual(r[k][o]["vorschau_ab"], 2024)
            self.assertTrue(all(25 < w < 95 for w in r["alter"][o]["werte"].values()))
        self.assertTrue(2 < r["je_rentner"]["Deutschland"]["werte"][2033] < 2.3)

    def test_seite_und_erste_seite_zeigen_dieselben_zahlen(self):
        d = leben.lade()
        kz = leben.kennzahlen(d["reihen"], 2026)
        block, seite = leben.sektion_html(d, HEUTE), leben.baue_seite(d, HEUTE)
        self.assertIn(kz, block)
        self.assertIn(kz, seite)
        self.assertIn('href="leben.html" aria-current="page"', seite)
        start = ergebnis.baue_seite(None, None, None, None, welt=block)
        self.assertLess(start.index('id="leben"'), start.index('class="hero"'))
        for s in (block, seite):
            self.assertNotIn("nan", s.replace("Finan", "").replace("finan", ""))
            self.assertIn("Vorhersage der UN", s)


if __name__ == "__main__":
    unittest.main()
