"""firmen_seite.py (Firmen-Radar-Seite) und der Firmen-Block der ersten Seite – nur künstliche Dateien im Temp-Ordner."""
import json
import os
import re
import tempfile
import unittest
from unittest import mock

import hilfe  # noqa: F401  (Projektpfad)
import daten
import ergebnis
import firmen_seite as fs

BOESE = '</script><script>alert(1)</script><img src=x onerror=alert(2)>'


def liste_daten():
    firmen = [
        {"rang_quelle": 1, "name": "Alpha Corp", "ticker_yahoo": "ALPH", "land": "US", "land_name": "United States",
         "region": "USA", "branche": "Information Technology", "branche_de": "Informationstechnik",
         "isin": "US0000000001", "grund": "Top 80", "marktkap_usd": 3e12},
        {"rang_quelle": 40, "name": "Beta AG", "ticker_yahoo": "BETA.DE", "land": "DE", "land_name": "Germany",
         "region": "Europa", "branche": "Utilities", "branche_de": "Versorger", "grund": "Quote Region DE"},
        {"rang_quelle": 99, "name": "Gamma Ltd", "ticker_yahoo": "2330.TW", "land": "TW", "land_name": "Taiwan",
         "region": "Asien-Pazifik", "branche": "Real Estate", "branche_de": "Immobilien", "grund": "Quote Branche"},
    ]
    return {"stand": "2026-12-28", "anzahl": 3,
            "quelle": {"name": "Rangliste", "url": "https://companiesmarketcap.com/?download=csv", "abgerufen": "2026-12-28",
                       "zeilen": 3000},
            "einstellungen": {"ziel": 133, "erlaubt": [130, 136], "top_fest": 80, "branche_min": 6,
                              "quoten_region": [{"name": "USA", "minimum": 45}]},
            "zaehlung": {"region": {"USA": 1, "Europa": 1, "Asien-Pazifik": 1},
                         "branche": {"Information Technology": 1, "Utilities": 5, "Real Estate": 2}},
            "protokoll": {"phasen": [{"phase": "Top 80", "anzahl_danach": 80},
                                     {"phase": "Quote Branche Utilities", "minimum": 6, "vorher": 1, "nachher": 5,
                                      "erfuellt": False, "hinweis": "Höchstzahl 136 erreicht – Region vor Branche",
                                      "anzahl_danach": 136}],
                          "schritte": [{"nr": 1, "regel": "Top 80", "name": "Alpha Corp", "rang": 1, "land": "US"}]},
            "firmen": firmen}


def w(wert, einheit="Anteil", **extra):
    d = {"wert": wert, "einheit": einheit, "quelle": "Testquelle", "stand": "2026-12-24", "zeitraum": "Test"}
    d.update(extra)
    return d


def zahlen_daten():
    alpha = {"1": {"werte": {"boersenwert_eur": w(2.8e12, "EUR"), "boersenwert_usd": w(3e12, "USD")}},
             "2": {"werte": {"umsatz": w(4e11, "USD", wert_eur=3.7e11), "umsatz_wachstum_3j_pa": w(0.077)}},
             "3": {"werte": {"gewinn": w(1e11, "USD", wert_eur=9.3e10), "marge": w(0.25)}},
             "4": {"werte": {"netto_schulden": w(-5e10, "USD", wert_eur=-4.6e10), "verschuldungsgrad": w(0.7)}},
             "5": {"werte": {"kurs_1j_eur": w(0.396), "kurs_5j_eur": w(1.12)}},
             "6": {"werte": {"schwankung_5j": w(0.277), "max_absturz_5j": w(-0.367, hoch="2024-12-26", tief="2025-04-08")}},
             "7": {"werte": {"dividendenrendite": w(0.0031)}},
             "8": {"werte": {"kgv": w(38.0)}}}
    beta = {"1": {"werte": {"boersenwert_eur": w(9e10, "EUR")}},
            "5": {"werte": {"kurs_1j_eur": w(-0.12)}},
            "8": {"werte": {"kgv": {"wert": None, "einheit": "Faktor", "quelle": "Test",
                                    "grund": "Verlust in den letzten 12 Monaten – KGV nicht sinnvoll"}}}}
    return {"stand": "2026-12-28", "quellen": {"kurse": "Yahoo Finance Chart-API – https://query1.finance.yahoo.com/v8/x"},
            "definitionen": {"kgv": "Börsenwert / Gewinn"},
            "firmen": {"ALPH": {"bereiche": alpha}, "BETA.DE": {"bereiche": beta}}}


def recherche(ticker, geprueft, urteil=1, interessen=("KI-Assistenten", "Cloud im Ausland"), text="Text.",
              datum="2026-12-20"):
    q = [{"url": "https://example.com/a", "titel": "Bericht - Reuters", "datum": datum}]
    bereiche = {k: {"bewertung": 0, "text": f"{k}: {text}", "quellen": q} for k in fs.BEREICH_NAME}
    bereiche["gesamturteil"]["bewertung"] = urteil
    bereiche["fuehrung"]["text"] = "Kein Chefwechsel gefunden."
    return {"ticker": ticker, "name": ticker, "stand": "2026-12-28", "kurzprofil": "Macht Dinge.",
            "interessen": list(interessen), "bereiche": bereiche,
            "skeptiker": {"geprueft": geprueft, "datum": "2026-12-28" if geprueft else None, "befund": None,
                          "gestrichen": []}}


class MitDateien(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        self.liste = os.path.join(self.tmp, "liste.json")
        self.zahlen = os.path.join(self.tmp, "zahlen.json")
        self.ordner = os.path.join(self.tmp, "recherche")
        os.makedirs(self.ordner)
        daten.schreib_json(self.liste, liste_daten())
        daten.schreib_json(self.zahlen, zahlen_daten())

    def rec(self, ticker, inhalt):
        pfad = os.path.join(self.ordner, fs.datei_name(ticker))
        with open(pfad, "w", encoding="utf-8") as f:
            f.write(inhalt if isinstance(inhalt, str) else json.dumps(inhalt, ensure_ascii=False))

    def lade(self):
        return fs.lade(self.liste, self.zahlen, self.ordner)


class TestFirmenSeite(MitDateien):
    def test_dateiname(self):
        self.assertEqual(fs.datei_name("SAP.DE"), "SAP_DE.json")
        self.assertEqual(fs.datei_name("2330.TW"), "2330_TW.json")
        self.assertEqual(fs.datei_name("BRK-B"), "BRK_B.json")

    def test_ohne_recherche(self):
        d = self.lade()
        self.assertEqual([f["status"] for f in d["firmen"]], ["fehlt"] * 3)
        seite = fs.baue_seite(d)
        self.assertEqual(seite.count('<tr class="fz"'), 3)
        self.assertIn("Recherche läuft – 0 von 3 Firmen fertig", seite)
        self.assertIn("Recherche folgt", seite)
        self.assertIn("Analyse, keine Anlageberatung, keine Garantie", seite)
        self.assertEqual(seite.count('<article class="fd"'), 3)

    def test_zahlen_und_nulls(self):
        seite = fs.baue_seite(self.lade())
        self.assertIn("2,80 Bio. €", seite)
        self.assertIn("+39,6 %", seite)
        self.assertIn("−36,7 %", seite)
        self.assertIn("0,31 %", seite)
        self.assertIn("Verlust in den letzten 12 Monaten", seite)     # Grund der Lücke steht dabei
        self.assertIn('class="nd" title="nicht in firmen/zahlen.json">keine Daten', seite)  # Gamma: gar keine Zahlen
        self.assertIn("Noch keine Zahlen", seite)
        beta = re.search(r'<tr class="fz" data-ticker="BETA.DE".*?</tr>', seite).group(0)
        self.assertIn('data-s-kgv=""', beta, "null sortiert ans Ende")
        self.assertIn("keine Daten", beta)
        self.assertIn("Deutschland", beta, "Ländernamen deutsch")

    def test_mit_geprueft_und_ungeprueft(self):
        self.rec("ALPH", recherche("ALPH", True, urteil=2, datum="2026-12-27"))
        self.rec("BETA.DE", recherche("BETA.DE", False, urteil=-1, interessen=("KI im Marketing", "Strom")))
        self.rec("2330.TW", '{"ticker": "2330.TW", "bereiche": {')          # halb geschrieben
        d = self.lade()
        self.assertEqual([f["status"] for f in d["firmen"]], ["geprueft", "ungeprueft", "unlesbar"])
        k = fs.kurzfassung(d)
        self.assertEqual((k["recherchiert"], k["geprueft"]), (2, 1))
        self.assertEqual(k["urteil"]["positiv"], 1)
        self.assertEqual(k["urteil"]["negativ"], 0, "ungeprüfte zählen nicht beim Urteil")
        self.assertEqual(dict(k["interessen"])["KI"], 2, "Thema KI bei beiden Firmen")
        self.assertEqual(k["neu"][0]["name"], "Alpha Corp", "neueste zuerst")
        self.assertFalse(any(n["bereich"] == "fuehrung" for n in k["neu"]), "„Kein Chefwechsel“ ist keine Änderung")
        seite = fs.baue_seite(d)
        self.assertIn("vom Skeptiker geprüft", seite)
        self.assertIn("noch nicht geprüft", seite)
        self.assertIn('class="bw bw4"', seite)                 # +2 als grüne Pille
        self.assertIn("Reuters", seite)                       # Herausgeber aus dem Titel
        for nr in range(9, 24):
            self.assertIn(f'data-bereich="{nr}"', seite)
        for g in ("Ziele", "Änderungen", "Aktuelle Aktivität", "Risiken", "Zukunft"):
            self.assertIn(f'<h4 class="rgruppe">{g}</h4>', seite)

    def test_bewertung_pruefen(self):
        self.assertEqual([fs.bewertung_ok(x) for x in (2, -2, 0, 1.0, 1.5, 3, True, "1", None)],
                         [2, -2, 0, 1, None, None, None, None, None])

    def test_keine_script_einschleusung(self):
        r = recherche("ALPH", True, text=BOESE, interessen=(BOESE, "KI"))
        r["kurzprofil"] = BOESE
        r["bereiche"]["nachrichten_90t"]["quellen"] = [{"url": "javascript:alert(1)", "titel": BOESE, "datum": "2026-12-27"},
                                                      {"url": 'https://x.example/"onmouseover=alert(1)', "titel": "ok"}]
        self.rec("ALPH", r)
        l = liste_daten()
        l["firmen"][0]["name"] = BOESE
        daten.schreib_json(self.liste, l)
        seite = fs.baue_seite(self.lade())
        self.assertNotIn("<script>alert", seite)
        self.assertNotIn("<img src=x", seite)
        self.assertNotIn('href="javascript:', seite)
        self.assertNotIn('"onmouseover=alert(1)"', seite)
        self.assertEqual(seite.count("<script"), 2, "nur Daten-Block und Programm")
        daten_block = re.search(r'<script type="application/json" id="daten">(.*?)</script>', seite, re.S).group(1)
        self.assertNotIn("<", daten_block)
        json.loads(daten_block)
        start = ergebnis.baue_seite(None, None, None, None, firmen=fs.kurzfassung(self.lade()))
        self.assertNotIn("<script>alert", start)
        self.assertNotIn("<img src=x", start)

    def test_links_und_kopfleiste(self):
        seite = fs.baue_seite(self.lade())
        for l in ('href="start.html"', 'href="bericht.html"', 'href="laender.html"',
                  'href="firmen.html" aria-current="page"', 'href="../erklaerung.html"', 'href="../agenten/zentrale.html"'):
            self.assertIn(l, seite)
        for url in re.findall(r'href="([^"#][^"]*)"', seite):
            self.assertTrue(url.startswith(("https://", "http://")) or not re.match(r"^[a-z]+:", url), url)

    def test_auswahl_regel(self):
        seite = fs.baue_seite(self.lade())
        self.assertIn("Region vor Branche", seite)
        self.assertIn("Versorger (5) und Immobilien (2)", seite)
        self.assertIn("companiesmarketcap.com", seite)
        self.assertIn("141", seite)

    def test_ohne_liste(self):
        seite = fs.baue_seite(fs.lade(os.path.join(self.tmp, "fehlt.json"), os.path.join(self.tmp, "fehlt2.json"),
                                      self.ordner))
        self.assertIn("Firmenliste fehlt", seite)

    def test_main_schreibt_datei(self):
        ziel = os.path.join(self.tmp, "ausgabe", "firmen.html")
        with mock.patch.multiple(fs, DATEI=ziel, LISTE_DATEI=self.liste, ZAHLEN_DATEI=self.zahlen,
                                 RECHERCHE_ORDNER=self.ordner), mock.patch("sys.stdout"):
            self.assertEqual(fs.main(), 0)
        self.assertTrue(os.path.exists(ziel))
        self.assertFalse(os.path.exists(ziel + ".tmp"))


class TestStartSeiteFirmen(MitDateien):
    def test_firmen_block_ohne_recherche(self):
        seite = ergebnis.baue_seite(None, None, None, None, firmen=fs.kurzfassung(self.lade()))
        self.assertIn('id="firmen-kurz"', seite)
        self.assertIn('id="firmen"', seite)
        self.assertIn("Recherche läuft – 0 von 3 Firmen fertig", seite)
        self.assertIn("Alle 3 Firmen ›", seite)
        self.assertIn('href="firmen.html"', seite)
        self.assertIn("Alpha Corp", seite)                      # größte Firmen nach Börsenwert
        self.assertIn('href="firmen.html#f=ALPH"', seite)

    def test_firmen_block_direkt_nach_den_saeulen(self):
        seite = ergebnis.baue_seite(None, None, None, None, firmen=fs.kurzfassung(self.lade()))
        a, b, c = seite.index('class="saeulen"'), seite.index('id="firmen-kurz"'), seite.index('id="investition"')
        self.assertLess(a, b)
        self.assertLess(b, c, "Firmen-Block steht noch oben, vor den 23 Bereichen")
        self.assertIn('href="firmen.html">Firmen-Radar</a>', seite)

    def test_firmen_block_mit_recherche(self):
        self.rec("ALPH", recherche("ALPH", True, urteil=2, datum="2026-12-27"))
        self.rec("BETA.DE", recherche("BETA.DE", True, urteil=-1, datum="2026-12-21"))
        seite = ergebnis.baue_seite(None, None, None, None, firmen=fs.kurzfassung(self.lade()))
        block = seite[seite.index('id="firmen-kurz"'):seite.index('id="investition"')]
        self.assertIn("Was die großen Firmen gerade vorhaben", block)
        self.assertIn('href="firmen.html#q=KI"', block)
        self.assertIn("27.12.2026", block)
        self.assertIn("<b>1</b> positiv", block)
        self.assertIn("<b>1</b> negativ", block)
        self.assertIn("Recherche: <b>2</b> von 3", block)
        self.assertLess(block.index("Alpha Corp"), block.index("Beta AG"), "neueste Nachricht zuerst")
        self.assertIn("Urteil der Agenten", seite)

    def test_ohne_firmen_daten(self):
        seite = ergebnis.baue_seite(None, None, None, None)
        self.assertIn("Firmenliste fehlt", seite)
        self.assertEqual(seite.count("Noch keine Daten"), 6, "die drei Säulen bleiben wie bisher")


if __name__ == "__main__":
    unittest.main()
