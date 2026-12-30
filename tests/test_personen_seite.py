import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import personen_seite as ps

Q = {"url": "https://www.sec.gov/x", "titel": "13F", "datum": "2026-11-14"}


def inv(**kw):
    return {"name": "Apple", "ticker": "AAPL", "bereich": "technik", "art": "aktie", "land": "US", "ueber": "Fonds",
            "betrag": 1_500_000_000, "waehrung": "USD", "aktion": "gehalten", "text": "Satz", "quelle": Q, **kw}


def person(name, invs, ziele=()):
    return {"id": name, "name": name, "gruppe": "g", "rec": ps.pruefe({"rolle": "R", "investitionen": invs, "ziele": list(ziele)})}


class TestPersonen(unittest.TestCase):
    def test_pruefe_wirft_falsches_weg(self):
        r = ps.pruefe({"investitionen": [inv(), inv(bereich="quatsch"), inv(quelle=None), "x"],
                       "ziele": [{"was": "Ziel", "bereich": "klima", "jahr": 2030, "quelle": Q}, {"was": "ohne Quelle", "bereich": "klima"}]})
        self.assertEqual((len(r["investitionen"]), len(r["ziele"]), r["verworfen"]), (1, 1, 4))
        self.assertFalse(r["geprueft"])

    def test_zusammen_zaehlt_personen(self):
        z = ps.zusammen([person("A", [inv(aktion="neu"), inv(name="MSFT", ticker="MSFT")]), person("B", [inv(aktion="reduziert")]),
                         person("C", [inv(aktion="verkauft")]), {"id": "d", "name": "D", "gruppe": "g", "rec": None}])
        self.assertEqual(z["bereiche"], [("technik", ["A", "B"])])            # C hat verkauft
        self.assertEqual((z["kauf"]["technik"], z["verkauf"]["technik"]), (1, 2))
        self.assertEqual(z["gemeinsam"], [("Apple", ["A", "B"])])

    def test_wette_gegen_ist_keine_investition(self):
        z = ps.zusammen([person("A", [inv(name="Wette gegen Palantir", ticker="PLTR", aktion="neu")]),
                         person("B", [inv(name="Alphabet A", ticker="GOOGL"), inv(name="Verkaufs-Optionen auf Öl", ticker="XLE")]),
                         person("C", [inv(name="Alphabet C", ticker="GOOG")])])
        self.assertEqual(z["bereiche"], [("technik", ["B", "C"])])
        self.assertEqual(sum(z["kauf"].values()), 0)
        self.assertEqual([v for _, v in z["gemeinsam"]], [["B", "C"]])        # GOOG und GOOGL sind eine Firma

    def test_interessen_punkte(self):
        personen = [person(f"P{i}", [inv(aktion="neu" if i < 10 else "verkauft")]) for i in range(20)]
        r = ps.interessen(personen, [["KI-Chips"], ["Krebs-Medikamente"], ["KI-Cloud"], ["Impfstoffe"]])
        self.assertEqual(r[0], {"name": "KI + Technik", "personen": 50, "firmen": 50, "punkte": 50})
        self.assertEqual(ps.interessen(personen[:5], [["KI"]]), [])           # zu wenig Personen

    def test_themen_namen_gibt_es(self):
        firmen_themen = {n for n, _ in ps.fs.THEMEN}
        for _, f, p in ps.GEMEINSAM:
            self.assertTrue(f <= firmen_themen and p <= set(ps.BEREICH))

    def test_betrag(self):
        self.assertEqual(ps.betrag_text({"betrag": 1_500_000_000, "waehrung": "USD"}), "1,5 Mrd. USD")
        self.assertEqual(ps.betrag_text({"betrag": 2_000_000, "waehrung": "EUR"}), "2 Mio. EUR")
        self.assertEqual(ps.betrag_text({"betrag": 5000, "waehrung": "EUR"}), "5.000 EUR")

    def test_seite_escaped_und_grafik_zuerst(self):
        s = ps.baue_seite({"g": "Gruppe"}, [person("A", [inv(name="<b>x")]), {"id": "d", "name": "D", "gruppe": "g", "rec": None}], dt.date(2026, 12, 29))
        self.assertNotIn("<b>x", s)
        self.assertIn("Recherche läuft", s)
        self.assertLess(s.index('id="grafiken"'), s.index('id="uebersicht"'))
        self.assertLess(s.index('id="uebersicht"'), s.index('id="personen"'))
        self.assertLess(s.index("Gemeinsame Interessen"), s.index("Wo investieren sie?"))

    def test_liste(self):
        gruppen, personen = ps.lade()
        self.assertEqual(len(personen), len({p["id"] for p in personen}))
        self.assertTrue(all(p["gruppe"] in gruppen for p in personen))


if __name__ == "__main__":
    unittest.main()
