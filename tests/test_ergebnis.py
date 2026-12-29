"""ergebnis.py: erste Seite „Ergebnisse“ aus künstlichen Säulen-Dateien (kein Internet, keine echten Dateien)."""
import os
import re
import tempfile
import unittest
from unittest import mock

import hilfe  # noqa: F401  (Projektpfad)
import ergebnis

BOESE = '</script><script>alert(1)</script><img src=x onerror=alert(2)>'
GRUPPEN = ["Ertrag"] * 7 + ["Risiko"] * 8 + ["Krisen"] * 3 + ["Aufbau"] * 5


def inv_daten():
    bereiche = []
    for i in range(1, 24):
        b = {"id": i, "gruppe": GRUPPEN[i - 1], "key": f"inv{i}", "name": f"Invest-Bereich {i}",
             "erklaerung": f"Erklärung {i}", "einheit": "% pro Jahr", "format": "prozent", "richtung": "mehr_besser",
             "toleranz": {"absolut": 0.005, "relativ": 0.05, "text": "±0,5 Prozentpunkte"},
             "paket": 0.05, "msci_world": 0.08, "sechzig_vierzig": 0.04,
             "anzeige": {"paket": "5,0 %", "msci_world": "8,0 %", "sechzig_vierzig": "4,0 %"},
             "ampel_msci_world": "schlechter", "ampel_sechzig_vierzig": "besser",
             "quelle": {"paket": {"datei": "ausgabe/empfehlung.json", "feld": "paket.kennzahlen.x"}}}
        bereiche.append(b)
    bereiche[0]["key"] = "ertrag_10j"
    bereiche[7].update(key="schwankung", richtung="weniger_besser", paket=0.07, msci_world=0.15,
                       anzeige={"paket": "7,0 %", "msci_world": "15,0 %", "sechzig_vierzig": "9,0 %"},
                       ampel_msci_world="besser")
    bereiche[10].update(key="schlechteste_12m", name="Schlechteste 12 Monate", paket=-0.281, msci_world=-0.135,
                        sechzig_vierzig=-0.155, ampel_msci_world="schlechter", ampel_sechzig_vierzig="schlechter",
                        anzeige={"paket": "−28,1 %", "msci_world": "−13,5 %", "sechzig_vierzig": "−15,5 %"},
                        zusatz={"paket": {"rollend_feste_mischung": -0.0944},
                                "msci_world": {"rollend_feste_mischung": -0.1581},
                                "sechzig_vierzig": {"rollend_feste_mischung": -0.1539}})
    bereiche[15].update(key="krise_2008", name="Finanzkrise 2008", paket=None, msci_world=None, sechzig_vierzig=None,
                        anzeige={"paket": "keine Daten", "msci_world": "keine Daten", "sechzig_vierzig": "keine Daten"},
                        ampel_msci_world=None, ampel_sechzig_vierzig=None)
    bereiche[22]["name"] = BOESE
    return {"stand": "2026-12-28", "ampel_regel": "Unterschied ≤ Toleranz -> ähnlich",
            "rueckblick": {"start": "2016-12-22", "ende": "2026-12-22", "kurse_stand": "2026-12-22"},
            "vergleiche": {}, "bereiche": bereiche}


def lq_daten():
    bereiche = [{"nr": i, "key": f"lq{i}", "name": f"LQ-Bereich {i}", "richtung": "hoch_gut", "einheit": "Punkte",
                 "stellen": 1, "hilfe": f"Hilfe {i}",
                 "quellen": [{"quelle": "Eurostat", "datensatz": f"ds{i}", "seite": "https://ec.europa.eu/x"}]}
                for i in range(1, 24)]
    bereiche[0]["key"] = "netto_lohn"
    bereiche[22].update(key="klima", name="Klima (mittlere Temperatur)")
    bereiche[1]["hilfe"] = BOESE

    def land(name, punkte, rang, wert, n=23):
        werte = {b["key"]: {"wert": wert + b["nr"], "periode": "2025", "quelle": "Eurostat", "datensatz": "ds",
                            "seite": "https://ec.europa.eu/x", "art": "eurostat", "punkte": 50.0} for b in bereiche}
        return {"name": name, "punkte": punkte, "rang": rang, "bereiche_mit_daten": n, "werte": werte}

    laender = {"NL": land("Niederlande", 74.4, 1, 10), "DE": land("Deutschland", 46.6, 2, 5),
               "GB": land("Vereinigtes Königreich", None, None, 1, n=10)}
    laender["DE"]["werte"]["lq5"] = {"wert": None, "grund": "kein Wert", "punkte": None}
    laender["DE"]["werte"]["lq3"].update(art="recherche", seite="javascript:alert(1)", quelle=BOESE)
    laender["GB"]["grund"] = "zu wenig Daten (10/23)"
    return {"datenstand": "2026-12-28", "offline": True, "bereiche": bereiche, "laender": laender,
            "rangliste": ["NL", "DE"], "formel": {"bereich": "Rang-Perzentil", "saeule": "Mittelwert"}}


def zk_daten():
    bereiche = [{"nr": i, "key": f"zk{i}", "name": f"ZK-Bereich {i}", "einheit": "%", "richtung": "hoch_gut",
                 "art": "ki" if i in (17, 18, 19) else "amtlich", "gruppe": "land", "hilfe": f"ZK-Hilfe {i}"}
                for i in range(1, 20)]
    geld_keys = ["paket_mittel", "paket_schlecht", "paket_verlust", "paket_stress"]
    for j, k in enumerate(geld_keys, start=20):
        bereiche.append({"nr": j, "key": k, "name": f"Geld {j}", "einheit": "Faktor" if j < 22 else "%",
                         "art": "paket", "gruppe": "geldanlage", "code": f"paket.{k}"})

    def land(name, p):
        return {"name": name, "zukunft_punkte": p, "anzahl_mit_daten": 19,
                "bereiche": {b["key"]: {"wert": 1.5, "punkte": 40.0, "periode": "2030", "prognose": b["nr"] <= 9,
                                        "art": b["art"], "quelle": "IMF", "link": "https://www.imf.org/x"}
                             for b in bereiche if b["gruppe"] == "land"}}

    laender = {"DK": land("Dänemark", 76.5), "DE": land("Deutschland", 43.7)}
    laender["DE"]["bereiche"]["zk8"] = {"wert": None, "punkte": None, "grund": "Eurostat: kein Wert"}
    geld = {"paket_mittel": {"wert": 1.4407, "startbetrag_eur": 10000, "einheit": "Faktor"},
            "paket_schlecht": {"wert": 1.0947, "startbetrag_eur": 10000, "einheit": "Faktor"},
            "paket_verlust": {"wert": None},
            "paket_stress": {"wert": -16.1, "einheit": "%", "szenario": "Corona-Crash",
                             "alle_szenarien_prozent": {"Corona-Crash": -16.1, "Zinsschock 2022": -9.3}}}
    return {"datenstand": "2026-12-28", "bereiche": bereiche, "laender": laender, "rangliste": ["DK", "DE"],
            "formel": {"punkte": "Rang", "land": "Mittel"}, "geldanlage": {"bereiche": geld, "paket": []}}


EMP = {"stand": "2026-12-28", "empfehlungen": [
    {"ticker": "IWDA.AS", "name": "Welt-Aktien", "klasse": "aktien", "anteil_prozent": 40},
    {"ticker": "EXHE.DE", "name": "Pfandbriefe", "klasse": "anleihen", "anteil_prozent": 40},
    {"ticker": "4GLD.DE", "name": "Gold", "klasse": "gold", "anteil_prozent": 20}]}


class TestErgebnisSeite(unittest.TestCase):
    def setUp(self):
        self.seite = ergebnis.baue_seite(inv_daten(), lq_daten(), zk_daten(), EMP)

    def abschnitt(self, anker, bis):
        a = self.seite.index(f'id="{anker}"')
        return self.seite[a:self.seite.index(f'id="{bis}"', a)]

    def test_alle_23_investitions_bereiche(self):
        inv = self.abschnitt("investition", "lebensqualitaet")
        for i in range(1, 24):
            self.assertIn(f'data-bereich="{i}"', inv, i)
        for g in ("Ertrag", "Risiko", "Krisen", "Aufbau"):
            self.assertIn(f'<h3 class="gruppe">{g}', inv)
        self.assertEqual(inv.count("Zeitmaschine (frühere Auswahl)</span>"), 4, "Bereiche 3–6 markiert")

    def test_alle_23_lq_bereiche_je_land(self):
        lq = self.abschnitt("lebensqualitaet", "zukunft")
        de = lq[lq.index('<div class="land-detail" data-land="DE"'):]
        de = de[:de.index('<div class="land-detail"', 10)] if '<div class="land-detail"' in de[10:] else de
        self.assertEqual(de.count('<li class="zeile">'), 23)
        for g in ("Geld", "Arbeit", "Glück + Gesundheit", "Sicherheit + Staat", "Alltag"):
            self.assertIn(f">{g}</h4>", lq)
        self.assertIn(ergebnis.KLIMA_NAME, lq)
        self.assertIn("KI-Recherche", lq, "Mehrwertsteuer aus der Recherche ist markiert")

    def test_zukunft_19_plus_4(self):
        zk = self.abschnitt("zukunft", "quellen")
        de = zk[zk.index('<div class="land-detail" data-land="DE"'):]
        de = de[:min(i for i in (de.find('<div class="land-detail"', 10), de.index('<div class="geld-block">')) if i > 0)]
        self.assertEqual(de.count('<li class="zeile">'), 19)
        self.assertEqual(zk.count('class="kachel geld"'), 4)
        self.assertIn("KI-Einschätzung, keine amtliche Zahl", zk)
        self.assertIn(">Prognose<", zk)
        self.assertIn("14.407 €", zk)

    def test_nulls_sind_keine_daten(self):
        self.assertIn("keine Daten (Kurse erst ab 2009)", self.seite)
        lq = self.abschnitt("lebensqualitaet", "zukunft")
        self.assertIn('class="z-wert leer">keine Daten <small>kein Wert</small>', lq)
        self.assertIn("zu wenig Daten (10/23)", lq)
        zk = self.abschnitt("zukunft", "quellen")
        self.assertIn("keine Daten <small>Eurostat: kein Wert</small>", zk)
        self.assertIn('<span class="wert leer">keine Daten</span>', zk, "Paket-Bereich ohne Wert")
        self.assertNotIn("None", re.sub(r"<script.*?</script>", "", self.seite, flags=re.S))
        self.assertNotIn("nan", re.sub(r"<script.*?</script>", "", self.seite, flags=re.S).lower().replace("nanz", ""))

    def test_keine_script_einschleusung(self):
        self.assertEqual(self.seite.count("<script"), 2, "nur die zwei eigenen Script-Blöcke")
        self.assertNotIn("<img src=x", self.seite)
        self.assertNotIn('href="javascript:', self.seite)
        self.assertIn("&lt;/script&gt;", self.seite)
        daten = re.search(r'<script type="application/json" id="daten">(.*?)</script>', self.seite, re.S).group(1)
        self.assertNotIn("<", daten, "eingebettetes JSON: jedes < als \\u003c")
        self.assertIn("\\u003c/script>", daten)

    def test_bereich_11_hauptwert_ist_feste_mischung(self):
        k = self.seite[self.seite.index('id="inv-11"'):]
        k = k[:k.index("</article>")]
        paket = re.search(r'<div class="k-paket">.*?<span class="wert">(.*?)</span>', k).group(1)
        self.assertEqual(paket, "−9,4 %")
        self.assertIn("−15,8 %", k)
        self.assertIn("−15,4 %", k)
        self.assertIn("Zeitmaschine (frühere Auswahl, auch mit Krypto):</b> Paket −28,1 %", k)
        # Ampel neu mit derselben Toleranz-Regel: −9,4 % gegen −15,8 % / −15,4 % -> besser
        self.assertEqual(k.count('class="amp gut"'), 2)

    def test_ampel_zaehlung_mit_bereich_11(self):
        z = ergebnis.zaehle(ergebnis.invest_bereiche(inv_daten()))
        # 23 Bereiche: 20 schlechter wie gesetzt, Bereich 8 besser, Bereich 11 neu besser, Bereich 16 ohne
        self.assertEqual(z["msci_world"], {"besser": 2, "ähnlich": 0, "schlechter": 20, "ohne": 1})
        self.assertEqual(z["sechzig_vierzig"]["ohne"], 1)
        self.assertIn("<b>2</b> besser", self.seite)

    def test_links_und_kopfleiste(self):
        for l in ('href="start.html" aria-current="page"', 'href="bericht.html"', 'href="laender.html"',
                  'href="../erklaerung.html"', 'href="../agenten/zentrale.html"',
                  'href="#investition"', 'href="#lebensqualitaet"', 'href="#zukunft"'):
            self.assertIn(l, self.seite, l)
        self.assertIn("Analyse, keine Anlageberatung, keine Garantie", self.seite)
        self.assertNotIn("Abteilungen", self.seite, "das Agenten-Team gehört nicht auf die erste Seite")

    def test_deutschland_ist_vorausgewaehlt(self):
        self.assertIn('<option value="DE" selected>', self.seite)
        self.assertRegex(self.seite, r'<div class="land-detail" data-land="DE">')
        self.assertRegex(self.seite, r'<div class="land-detail" data-land="NL" hidden>')

    def test_fehlende_dateien(self):
        seite = ergebnis.baue_seite(None, None, None, None)
        self.assertEqual(seite.count("Noch keine Daten"), 3 + 3)   # drei Karten + drei Abschnitte
        self.assertIn("start.py", seite)

    def test_main_schreibt_datei(self):
        with tempfile.TemporaryDirectory() as tmp:
            pfade = {}
            for name, daten_ in (("INVEST_DATEI", inv_daten()), ("LQ_DATEI", lq_daten()),
                                 ("ZUKUNFT_DATEI", zk_daten()), ("EMP_DATEI", EMP)):
                pfade[name] = os.path.join(tmp, name + ".json")
                ergebnis.daten.schreib_json(pfade[name], daten_)
            ziel = os.path.join(tmp, "ausgabe", "start.html")
            with mock.patch.multiple(ergebnis, DATEI=ziel, **pfade), mock.patch("sys.stdout"):
                self.assertEqual(ergebnis.main(), 0)
            with open(ziel, encoding="utf-8") as f:
                self.assertIn('data-bereich="23"', f.read())
            self.assertFalse(os.path.exists(ziel + ".tmp"))

    def test_zahlen_deutsch(self):
        self.assertEqual(ergebnis.zahl(33630.4, 0), "33.630")
        self.assertEqual(ergebnis.zahl(0.95, 1), "1,0")
        self.assertEqual(ergebnis.zahl(-4.1, 1), "−4,1")
        self.assertEqual(ergebnis.zahl(-0.01, 1), "0,0")
        self.assertEqual(ergebnis.zahl(None), "keine Daten")


if __name__ == "__main__":
    unittest.main()
