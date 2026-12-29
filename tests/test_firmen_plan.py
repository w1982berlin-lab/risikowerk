import datetime as dt
import json
import os
import shutil
import tempfile
import unittest

import hilfe  # noqa: F401  (Pfad zum Projekt)
import firmen_plan as fp

Q = {"url": "https://example.com/ir", "titel": "IR", "datum": "2026-11-01"}
HEUTE = dt.date(2026, 12, 29)


def plan(**kw):
    p = {"ticker": "X", "stand": "2026-12-29", "ziele": [], "geld": [], "termine": [], "standorte": [],
         "skeptiker": {"geprueft": False}}
    p.update(kw)
    return p


class TestPruefe(unittest.TestCase):
    def test_gueltig(self):
        r = fp.pruefe(plan(
            ziele=[{"was": "Umsatz 100 Mrd.", "kategorie": "umsatz", "zieljahr": 2030, "status": "auf_kurs", "quelle": Q}],
            geld=[{"art": "investitionen", "betrag": 5_000_000_000, "waehrung": "usd", "jahr": 2027, "quelle": Q}],
            termine=[{"datum": "2027-01-28", "art": "zahlen", "was": "Q4", "quelle": Q}],
            standorte=[{"land": "DE", "ort": "Berlin", "art": "werk", "betrag": 1_000_000, "waehrung": "EUR",
                        "status": "im_bau", "quelle": Q}]), HEUTE)
        self.assertEqual(len(r["ziele"]), 1)
        self.assertEqual(r["geld"][0]["waehrung"], "USD")
        self.assertTrue(r["termine"][0]["genau"])
        self.assertEqual(r["standorte"][0]["status"], "im_bau")
        self.assertEqual(r["verworfen"], 0)

    def test_falsches_faellt_weg(self):
        r = fp.pruefe(plan(
            ziele=[{"was": "A", "kategorie": "quatsch", "zieljahr": 2030, "quelle": Q},          # Kategorie
                   {"was": "B", "kategorie": "ki", "zieljahr": "2030", "quelle": Q},             # Jahr als Text
                   {"was": "C", "kategorie": "ki", "zieljahr": 2030},                            # keine Quelle
                   {"was": "D", "kategorie": "ki", "zieljahr": 2030,
                    "quelle": {"url": "https://news.google.com/rss/x", "datum": "2026-11-01"}},   # Weiterleitung
                   {"was": "E", "kategorie": "ki", "zieljahr": 2030, "status": "super", "quelle": Q}],
            geld=[{"art": "investitionen", "betrag": "5 Mrd.", "waehrung": "USD", "quelle": Q},
                  {"art": "investitionen", "betrag": 5.5, "waehrung": "USD", "quelle": Q}],
            standorte=[{"land": "Deutschland", "art": "werk", "quelle": Q}]), HEUTE)
        self.assertEqual([z["was"] for z in r["ziele"]], ["E"])
        self.assertEqual(r["ziele"][0]["status"], "unklar")                   # unbekannter Status -> unklar
        self.assertEqual(r["geld"], [])
        self.assertEqual(r["standorte"], [])
        self.assertEqual(r["verworfen"], 7)

    def test_kein_dict(self):
        self.assertIsNone(fp.pruefe([1, 2]))


class TestZusammen(unittest.TestCase):
    def setUp(self):
        self.firmen = [{"ticker": "A", "name": "Alpha", "branche_de": "IT"},
                       {"ticker": "B", "name": "Beta", "branche_de": "Energie"}]
        self.plaene = {
            "A": fp.pruefe(plan(
                ziele=[{"was": "x", "kategorie": "ki", "zieljahr": 2028, "status": "auf_kurs", "quelle": Q},
                       {"was": "y", "kategorie": "klima", "zieljahr": 2050, "status": "hinten", "quelle": Q}],
                geld=[{"art": "investitionen", "betrag": 200, "waehrung": "USD", "jahr": 2028, "quelle": Q},
                      {"art": "investitionen", "betrag": 100, "waehrung": "USD", "jahr": 2027, "quelle": Q},
                      {"art": "rueckkauf", "betrag": 50, "waehrung": "JPY", "jahr": 2027, "quelle": Q}],
                termine=[{"datum": "2027-01-28", "art": "zahlen", "was": "Q4", "quelle": Q},
                         {"datum": "2026-12-01", "art": "zahlen", "was": "alt", "quelle": Q},
                         {"datum": "2027-09-01", "art": "zahlen", "was": "zu spät", "quelle": Q}],
                standorte=[{"land": "DE", "art": "werk", "betrag": 80, "waehrung": "EUR", "quelle": Q},
                           {"land": "US", "art": "rechenzentrum", "quelle": Q}]), HEUTE),
            "B": fp.pruefe(plan(
                ziele=[{"was": "z", "kategorie": "gewinn", "zieljahr": 2028, "status": "erreicht", "quelle": Q}],
                standorte=[{"land": "DE", "art": "energie", "quelle": Q}]), HEUTE),
        }
        self.z = fp.zusammen(self.firmen, self.plaene, {"EUR": 1.0, "USD": 2.0}, HEUTE)

    def test_ziele_je_jahr(self):
        j = self.z["ziele"]["jahre"]
        self.assertEqual(j[2028], {"auf_kurs": 1, "erreicht": 1})
        self.assertEqual(j[2036], {"hinten": 1})                              # 2050 -> „später“
        self.assertEqual(self.z["ziele"]["anzahl"], 3)

    def test_firmenkauf_getrennt_und_alle_gezaehlt(self):
        kauf = [{"art": "firmenkauf", "betrag": b, "waehrung": "USD", "jahr": 2027, "quelle": Q} for b in (100, 300)]
        inv = [{"art": "investitionen", "betrag": 100, "waehrung": "USD", "jahr": 2027, "quelle": Q}]
        pl = {"A": fp.pruefe(plan(geld=kauf + inv), HEUTE)}
        g = fp.zusammen([{"ticker": "A", "name": "A", "branche": "Tech"}], pl, {"USD": 2.0}, HEUTE)["geld"]
        self.assertEqual(g["art"]["firmenkauf"], 200)
        self.assertEqual(g["art"]["investitionen"], 50)
        self.assertEqual(sum(w for _, w in g["branche"]), 50)

    def test_zeitraum_vorbei(self):
        faelle = {"Geschäftsjahr 2026": True, "4. Quartal 2026": True, "Rest von 2026 (Q4)": True,
                  "Geschäftsjahr 2026 (April 2026 - März 2027)": False, "Geschäftsjahr 2027": False,
                  "5 Jahre ab April 2025": False, None: False}
        for zr, soll in faelle.items():
            self.assertEqual(fp.zeitraum_vorbei({"zeitraum": zr}, HEUTE), soll, zr)

    def test_altes_jahr_zaehlt_nicht(self):
        alt = {"art": "investitionen", "betrag": 900, "waehrung": "USD", "jahr": 2026,
               "zeitraum": "Geschäftsjahr 2026", "quelle": Q}
        neu = {"art": "investitionen", "betrag": 100, "waehrung": "USD", "jahr": 2027, "quelle": Q}
        pl = {"A": fp.pruefe(plan(geld=[alt, neu]), HEUTE)}
        g = fp.zusammen([{"ticker": "A", "name": "A", "branche": "Tech"}], pl, {"USD": 2.0}, HEUTE)["geld"]
        self.assertEqual(g["art"]["investitionen"], 50)
        self.assertEqual([x["eur"] for x in g["vorbei"]], [450])
        self.assertIn("Nicht mitgezählt", fp.grafik_geld(g))

    def test_geld_naechstes_jahr_und_eur(self):
        g = self.z["geld"]
        self.assertEqual(g["art"]["investitionen"], 50)                       # 2027: 100 USD / 2,0
        self.assertNotIn("rueckkauf", g["art"])                               # JPY ohne Kurs
        self.assertEqual(g["ohne_kurs"], 1)
        self.assertEqual(g["branche"], [("IT", 50)])

    def test_termine_fenster(self):
        t = self.z["termine"]
        self.assertEqual(t["anzahl"], 1)
        self.assertEqual(len(t["monate"]), 6)
        self.assertEqual((t["monate"][0]["jahr"], t["monate"][0]["monat"]), (2027, 1))   # Dez. fast vorbei -> ab Jan.
        self.assertEqual(t["monate"][0]["liste"][0]["name"], "Alpha")

    def test_standorte(self):
        L = self.z["standorte"]["laender"]
        self.assertEqual(L[0]["land"], "DE")
        self.assertEqual(L[0]["anzahl"], 2)
        self.assertEqual(L[0]["eur"], 80)
        self.assertEqual(L[0]["firmen"], ["Alpha", "Beta"])

    def test_html(self):
        h = fp.sektion_html(self.z, lambda i: {"DE": "Deutschland"}.get(i, i))
        for t in ("Ziel-Fahrplan", "Geld-Plan", "Termine", "Neue Standorte", "Deutschland", "später", "keine Anlageberatung"):
            self.assertIn(t, h)
        leer = fp.zusammen(self.firmen, {}, {"EUR": 1.0}, HEUTE)
        self.assertIn("Noch keine Ziele", fp.sektion_html(leer))
        self.assertIn("Pläne folgen", fp.firma_html(None, {}))
        self.assertIn("2028", fp.firma_html(self.plaene["A"], {"EUR": 1.0, "USD": 2.0}))

    def test_lade_aus_ordner(self):
        d = tempfile.mkdtemp()
        try:
            with open(os.path.join(d, "SAP_DE.json"), "w", encoding="utf-8") as f:
                json.dump(plan(ziele=[{"was": "x", "kategorie": "ki", "zieljahr": 2030, "quelle": Q}]), f)
            with open(os.path.join(d, "KAPUTT.json"), "w", encoding="utf-8") as f:
                f.write("{kaputt")
            r = fp.lade(["SAP.DE", "KAPUTT", "FEHLT"], d, HEUTE)
            self.assertEqual(list(r), ["SAP.DE"])
        finally:
            shutil.rmtree(d)

    def test_mrd(self):
        self.assertEqual(fp.mrd(2.5e9), "2,5 Mrd. €")
        self.assertEqual(fp.mrd(None), "–")


if __name__ == "__main__":
    unittest.main()
