import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import laenger

HEUTE = dt.date(2026, 12, 30)


class TestLaenger(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = laenger.lade()

    def test_kohorten_sind_plausibel(self):
        k = self.d["kohorten"]["alter"]
        for g in "mw":
            self.assertEqual(set(k[g]), {str(j) for j in range(96)})
            for j, x in k[g].items():
                n, m, h = x["alt"]
                self.assertTrue(int(j) < n <= m <= h < 105, (g, j))
        self.assertTrue(all(k["w"][str(j)]["alt"][1] > k["m"][str(j)]["alt"][1] for j in range(96)))

    def test_reihen(self):
        r = self.d["reihen"]
        for o in ("Welt", "Europa", "Deutschland"):
            self.assertEqual(set(r["alter"][o]["werte"]), set(range(2000, 2051)))
        self.assertTrue(all(2000 in r[k]["Deutschland"]["werte"] for k in laenger.QUELLEN))

    def test_jede_forschung_ist_vollstaendig(self):
        titel = set()
        for g in self.d["forschung"]["gruppen"]:
            for s in g["studien"]:
                self.assertTrue(s["url"].startswith("https://") and s["ergebnis"] and s["wer"], s["titel"])
                self.assertIn(s["stufe"], laenger.STUFEN)
                self.assertTrue(2000 <= s["jahr"] <= 2026)
                titel.add((g["name"], s["titel"]))
        self.assertEqual(len(titel), sum(len(g["studien"]) for g in self.d["forschung"]["gruppen"]))

    def test_tierversuche_sind_als_solche_markiert(self):
        for g in self.d["forschung"]["gruppen"]:
            for s in g["studien"]:
                if s["wer"].endswith(("Mäuse", "Hunde", "Affen")) and "Menschen" not in s["wer"]:
                    self.assertEqual(s["stufe"], "t", s["titel"])

    def test_seite_und_erste_seite_zeigen_dieselben_zahlen(self):
        kz = laenger.kennzahlen(self.d, 2026)
        block, seite = laenger.sektion_html(self.d, HEUTE), laenger.baue_seite(self.d, HEUTE)
        for s in (block, seite):
            self.assertIn(kz, s)
            self.assertIn("keine medizinische Beratung", s)
        self.assertIn('href="laenger.html" aria-current="page"', seite)


if __name__ == "__main__":
    unittest.main()
