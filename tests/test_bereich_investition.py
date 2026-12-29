"""Investition in 23 Bereichen (bereich_investition.py) – Ampel mit Richtung und Toleranz, fehlende Werte,
alle 23 Bereiche genau einmal, jede Zahl mit Quelle. Synthetisch und ohne Internet; ein Test liest die echten
Dateien in ausgabe/ und wird übersprungen, wenn sie fehlen."""
import datetime as dt
import os
import unittest

import numpy as np

import hilfe  # noqa: F401  (Projektpfad)
import bereich_investition as bi
import daten
import risiko

HEUTE = dt.date(2026, 12, 28)
B, A, S = bi.BESSER, bi.AEHNLICH, bi.SCHLECHTER


# ---------------------------------------------------------------- synthetische Dateien

def kennz(rendite, vola, mdd, sharpe, extra=None):
    k = {"rendite_pa": rendite, "rendite_5j": rendite - 0.01, "vola_pa": vola, "sharpe": sharpe,
         "sharpe_5j": sharpe - 0.1, "sortino": sharpe * 1.4, "max_drawdown": mdd, "risikofrei": 0.01,
         "risikofrei_info": "Euro-Zins 3 Monate (Euribor, EZB), Durchschnitt", "var95_1m": vola / 3,
         "cvar95_1m": vola / 2, "start": "2016-12-22", "ende": "2026-12-22", "datenjahre": 10.0,
         "drawdown_hoch": "2020-02-19", "drawdown_tief": "2020-03-23"}
    k.update(extra or {})
    return k


def synth_quellen():
    emp = {"stand": "2026-12-28",
           "empfehlungen": [{"ticker": "IWDA.AS", "anteil_prozent": 40, "kaufbar_eu": True},
                            {"ticker": "EXHE.DE", "anteil_prozent": 40, "kaufbar_eu": True},
                            {"ticker": "4GLD.DE", "anteil_prozent": 20, "kaufbar_eu": True}],
           "paket": {"kennzahlen": kennz(0.074, 0.073, -0.16, 0.89),
                     "historisch": {"Corona-Crash": {"veraenderung": -0.16, "tiefpunkt": -0.16},
                                    "Zinsschock 2022": {"veraenderung": -0.07, "tiefpunkt": -0.09}}}}
    tk = ["IWDA.AS", "EXHE.DE", "4GLD.DE", "EUNH.DE"]
    kz = {"stand": "2026-12-22",
          "anlagen": {"IWDA.AS": dict(kennz(0.119, 0.152, -0.336, 0.72), name="MSCI World", kaufbar_eu=True),
                      "EUNH.DE": {"kaufbar_eu": True}},
          "korrelation": {"ticker": tk, "matrix": [[1.0, 0.30, -0.03, 0.35], [0.30, 1.0, 0.22, 0.90],
                                                   [-0.03, 0.22, 1.0, 0.25], [0.35, 0.90, 0.25, 1.0]]}}
    sz = {"definition": {"historisch": [{"name": "Corona-Crash", "von": "2020-02-19", "bis": "2020-03-23"},
                                        {"name": "Zinsschock 2022", "von": "2022-01-01", "bis": "2022-10-31"}]},
          "anlagen": {"IWDA.AS": {"historisch": {"Corona-Crash": {"veraenderung": -0.34, "tiefpunkt": -0.34},
                                                 "Zinsschock 2022": {"veraenderung": -0.08, "tiefpunkt": -0.16}}}}}
    perioden = []
    for i in range(32):          # risikowerk > welt in 11, > 60/40 in 19 Zeiträumen
        perioden.append({"gueltig": True, "rendite": {"risikowerk": 0.10 if i < 11 else 0.02,
                                                      "welt": 0.05 if i < 11 else 0.10,
                                                      "sechzig_vierzig": 0.01 if i < 19 else 0.20}})
    perioden.append({"gueltig": False, "rendite": {"risikowerk": 9, "welt": 0, "sechzig_vierzig": 0}})
    strat = {s: {"mittel": m, "anteil_plus": p, "schlechtester": w, "schlechtester_stichtag": "2022-01-01"}
             for s, m, p, w in (("risikowerk", 0.09, 0.84, -0.28), ("welt", 0.134, 0.81, -0.135),
                                ("sechzig_vierzig", 0.08, 0.81, -0.155))}
    pr = {"einstellungen": {"vergleich_welt": "IWDA.AS", "vergleich_anleihen": "EUNH.DE", "anteil_aktien_60_40": 60},
          "zusammenfassung": {"anzahl": 32, "strategien": strat,
                              "trefferquote": {"welt": {"besser": 11, "von": 32},
                                               "sechzig_vierzig": {"besser": 19, "von": 32}}},
          "kette": {"kennzahlen": {"risikowerk": {"sharpe": 0.71}, "welt": {"sharpe": 0.68},
                                   "sechzig_vierzig": {"sharpe": 0.62}}},
          "perioden": perioden}
    kosten = {"ter": {"IWDA.AS": {"ter_prozent": 0.20, "quelle_url": "https://x.test/1"},
                      "EXHE.DE": {"ter_prozent": 0.10, "quelle_url": "https://x.test/2"},
                      "4GLD.DE": {"ter_prozent": 0.0, "verwahrentgelt_prozent_pro_jahr": 0.30},
                      "EUNH.DE": {"ter_prozent": 0.07}},
              "euro_anteil": {"regel": "nur reine Euro-Anlagen",
                              "bausteine": {"IWDA.AS": {"euro_prozent": 0}, "EXHE.DE": {"euro_prozent": 100},
                                            "4GLD.DE": {"euro_prozent": 0}, "EUNH.DE": {"euro_prozent": 100}}}}
    return {"emp": emp, "kz": kz, "sz": sz, "pr": pr, "kosten": kosten}


def synth_kurse():
    """Vier Reihen ab 2016 mit einem Absturz im März 2020 (Aktien) – genug für alle Rechnungen."""
    tage = hilfe.werktage("2016-12-22", "2026-12-23")
    kurse = {}
    for nr, (t, mu, sigma, crash) in enumerate((("IWDA.AS", 0.0004, 0.009, 0.35), ("EXHE.DE", 0.0, 0.002, 0.02),
                                                ("4GLD.DE", 0.0004, 0.009, 0.05), ("EUNH.DE", 0.0, 0.003, 0.04))):
        r = hilfe.zufalls_renditen(len(tage) - 1, seed=10 + nr, mu=mu, sigma=sigma)
        i0 = int(np.searchsorted(tage, np.datetime64("2020-02-20")))
        r[i0:i0 + 20] = (1 - crash) ** (1 / 20) - 1
        kurse[t] = {"tage": tage, "preise": hilfe.preise_aus_renditen(r), "waehrung_original": "EUR"}
    return kurse


HICP = {f"{j:04d}-{m:02d}": 100.0 * 1.02 ** ((j - 2015) + (m - 1) / 12) for j in range(2014, 2027)
        for m in range(1, 13) if (j, m) <= (2026, 11)}


def bereich(erg, key):
    return next(b for b in erg["bereiche"] if b["key"] == key)


# ---------------------------------------------------------------- Ampel

class TestAmpel(unittest.TestCase):
    T = {"absolut": 0.005, "relativ": 0.05}

    def test_richtung_mehr_und_weniger(self):
        self.assertEqual(bi.ampel(0.10, 0.05, "mehr_besser", self.T), B)
        self.assertEqual(bi.ampel(0.05, 0.10, "mehr_besser", self.T), S)
        self.assertEqual(bi.ampel(0.07, 0.15, "weniger_besser", self.T), B)
        self.assertEqual(bi.ampel(0.15, 0.07, "weniger_besser", self.T), S)
        # Verluste negativ gespeichert: näher an 0 ist besser
        self.assertEqual(bi.ampel(-0.16, -0.34, "mehr_besser", self.T), B)

    def test_toleranz_absolut(self):
        self.assertEqual(bi.ampel(0.020, 0.024, "mehr_besser", self.T), A)      # 0,4 Punkte < 0,5
        self.assertEqual(bi.ampel(0.020, 0.026, "mehr_besser", self.T), S)      # 0,6 Punkte > 0,5
        self.assertEqual(bi.ampel(0.020, 0.025, "mehr_besser", self.T), A)      # Grenze zählt als ähnlich

    def test_toleranz_relativ_bei_grossen_werten(self):
        # 5 % von 0,30 = 1,5 Punkte > 0,5 Punkte absolut -> 0,29 gegen 0,30 ähnlich, 0,28 nicht
        self.assertEqual(bi.ampel(0.29, 0.30, "mehr_besser", self.T), A)
        self.assertEqual(bi.ampel(0.28, 0.30, "mehr_besser", self.T), S)
        self.assertAlmostEqual(bi.toleranz_wert(self.T, 0.28, -0.30), 0.015)

    def test_none_und_bool(self):
        self.assertIsNone(bi.ampel(None, 0.1, "mehr_besser", self.T))
        self.assertIsNone(bi.ampel(0.1, None, "weniger_besser", self.T))
        self.assertIsNone(bi.ampel(float("nan"), 0.1, "mehr_besser", self.T))
        self.assertEqual(bi.ampel(True, True, "ja_besser", None), A)
        self.assertEqual(bi.ampel(True, False, "ja_besser", None), B)
        self.assertEqual(bi.ampel(False, True, "ja_besser", None), S)
        self.assertIsNone(bi.ampel(None, True, "ja_besser", None))
        with self.assertRaises(ValueError):
            bi.ampel(1, 2, "irgendwas", self.T)

    def test_untergrenze_nur_eindeutige_urteile(self):
        T = {"absolut": 10, "relativ": 0.0}
        # Paket noch nicht erholt (mindestens 300 Tage) gegen 100 Tage -> sicher schlechter
        self.assertEqual(bi.ampel(300, 100, "weniger_besser", T, a_untergrenze=True), S)
        # Paket mindestens 50 Tage gegen 100 -> offen
        self.assertIsNone(bi.ampel(50, 100, "weniger_besser", T, a_untergrenze=True))
        # Vergleich noch nicht erholt (mindestens 300) gegen Paket 100 -> Paket sicher besser
        self.assertEqual(bi.ampel(100, 300, "weniger_besser", T, b_untergrenze=True), B)
        self.assertIsNone(bi.ampel(100, 50, "weniger_besser", T, b_untergrenze=True))
        self.assertIsNone(bi.ampel(100, 300, "weniger_besser", T, a_untergrenze=True, b_untergrenze=True))


# ---------------------------------------------------------------- Bausteine

class TestBausteine(unittest.TestCase):

    def test_hol_mit_ticker_punkt(self):
        d = {"anlagen": {"IWDA.AS": {"rendite_pa": 0.1}}, "a": {"b": 1}}
        self.assertEqual(bi.hol(d, "anlagen.IWDA.AS.rendite_pa"), 0.1)
        self.assertEqual(bi.hol(d, "a.b"), 1)
        self.assertIsNone(bi.hol(d, "anlagen.XYZ.rendite_pa"))
        self.assertIsNone(bi.hol(None, "a"))

    def test_erholung(self):
        tage = hilfe.werktage("2020-01-01", "2020-02-01")
        p = np.array([100, 110, 90, 80, 95, 105, 111, 112] + [112] * (len(tage) - 8), dtype=float)
        e = bi.erholung(tage, p)
        self.assertTrue(e["erholt"])
        self.assertEqual(e["handelstage"], 3)          # Tief Index 3 -> Index 6 (111 ≥ 110)
        self.assertEqual(e["tief"], str(tage[3]))
        self.assertEqual(e["wieder_hoch"], str(tage[6]))
        nicht = bi.erholung(tage[:6], p[:6])
        self.assertFalse(nicht["erholt"])
        self.assertEqual(nicht["handelstage"], 2)       # bisher: Index 3 -> letzter Index 5
        self.assertIsNone(nicht["wieder_hoch"])
        gerade = bi.erholung(tage[:4], np.array([1.0, 2.0, 3.0, 4.0]))
        self.assertEqual(gerade["handelstage"], 0)

    def test_schlechteste_12m_rollend(self):
        tage = np.arange(np.datetime64("2020-01-01"), np.datetime64("2022-01-01"))
        p = np.where(tage < np.datetime64("2021-01-01"), 100.0, 70.0)
        self.assertAlmostEqual(bi.schlechteste_12m_rollend(tage, p), -0.30)
        self.assertIsNone(bi.schlechteste_12m_rollend(tage[:100], p[:100]))

    def test_inflation(self):
        i = bi.inflation_pa(HICP, "2026-12-22", 10.0)
        self.assertEqual(i["end_monat"], "2026-11")     # Dezember noch nicht veröffentlicht
        self.assertEqual(i["start_monat"], "2016-11")
        self.assertAlmostEqual(i["inflation_pa"], 0.02, places=10)
        self.assertIsNone(bi.inflation_pa({}, "2026-12-22", 10))
        self.assertIsNone(bi.inflation_pa(HICP, "2026-12-22", 30))   # so weit zurück keine Werte

    def test_mischung_wie_paket(self):
        kurse = synth_kurse()
        t, w = bi.mischung(kurse, {"IWDA.AS": 0.6, "EUNH.DE": 0.4})
        self.assertEqual(w[0], 1.0)
        r_a = kurse["IWDA.AS"]["preise"][1:] / kurse["IWDA.AS"]["preise"][:-1] - 1
        r_b = kurse["EUNH.DE"]["preise"][1:] / kurse["EUNH.DE"]["preise"][:-1] - 1
        np.testing.assert_allclose(w[1:] / w[:-1] - 1, 0.6 * r_a + 0.4 * r_b)
        self.assertIsNone(bi.mischung(kurse, {"FEHLT": 1.0}))

    def test_anzeige(self):
        self.assertEqual(bi.anzeige(-0.2808, "prozent"), "−28,1 %")
        self.assertEqual(bi.anzeige(0.0012, "prozent2"), "0,12 %")
        self.assertEqual(bi.anzeige(11, "anzahl", 32), "11 von 32")
        self.assertEqual(bi.anzeige(None, "zahl"), "keine Daten")
        self.assertEqual(bi.anzeige(120, "tage", untergrenze=True), "mehr als 120 Handelstage")
        self.assertEqual(bi.anzeige(True, "janein"), "ja")


# ---------------------------------------------------------------- Zusammenbau

class TestBaue(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.quellen = synth_quellen()
        with risiko.zins_vorgeladen(None):      # kein Zins-Speicher nötig (Annahme 2 %)
            cls.serien = bi.serien_rechnen(synth_kurse(), bi.paket_gewichte(cls.quellen["emp"]),
                                           bi.vergleich_6040(cls.quellen["pr"]),
                                           cls.quellen["sz"]["definition"]["historisch"])
        cls.erg = bi.baue(cls.quellen, cls.serien, HICP, {"info": "speicher"}, heute=HEUTE)

    def pruefe_schema(self, erg):
        ids = [b["id"] for b in erg["bereiche"]]
        self.assertEqual(sorted(ids), list(range(1, 24)))           # alle 23, jeder genau einmal
        self.assertEqual(len(set(b["key"] for b in erg["bereiche"])), 23)
        for b in erg["bereiche"]:
            self.assertIn(b["gruppe"], bi.GRUPPEN)
            self.assertIn(b["richtung"], ("mehr_besser", "weniger_besser", "ja_besser"))
            self.assertTrue(b["name"] and b["einheit"] and b["toleranz"]["text"])
            for s in bi.SPALTEN:
                self.assertIn(s, b)
                if b[s] is not None:                                    # jede Zahl hat eine Quelle
                    qq = b["quelle"].get(s)
                    self.assertTrue(qq and qq.get("datei") and qq.get("feld"), (b["id"], s))
                else:                                                   # jede Lücke ist erklärt
                    self.assertTrue(b["hinweis"], (b["id"], s))
            for s in ("msci_world", "sechzig_vierzig"):
                self.assertIn(b[f"ampel_{s}"], (B, A, S, None))
        self.assertEqual(sum(erg["zusammenfassung"]["msci_world"].values()), 23)
        self.assertEqual([b["gruppe"] for b in sorted(erg["bereiche"], key=lambda x: x["id"])],
                         ["Ertrag"] * 7 + ["Risiko"] * 8 + ["Krisen"] * 3 + ["Aufbau"] * 5)

    def test_schema(self):
        self.pruefe_schema(self.erg)

    def test_werte_aus_dateien(self):
        self.assertAlmostEqual(bereich(self.erg, "ertrag_10j")["paket"], 0.074)
        self.assertAlmostEqual(bereich(self.erg, "ertrag_10j")["msci_world"], 0.119)
        self.assertEqual(bereich(self.erg, "ertrag_10j")["ampel_msci_world"], S)
        self.assertAlmostEqual(bereich(self.erg, "schwankung")["msci_world"], 0.152)
        self.assertEqual(bereich(self.erg, "schwankung")["ampel_msci_world"], B)   # weniger Schwankung
        self.assertAlmostEqual(bereich(self.erg, "var95_1m")["paket"], -0.073 / 3)  # Verlust negativ
        self.assertEqual(bereich(self.erg, "groesster_absturz")["ampel_msci_world"], B)
        self.assertAlmostEqual(bereich(self.erg, "mehrertrag_zins")["paket"], 0.064)
        self.assertAlmostEqual(bereich(self.erg, "krise_corona")["msci_world"], -0.34)

    def test_trefferquoten_mit_bezug_haelfte(self):
        b5, b6 = bereich(self.erg, "besser_als_welt"), bereich(self.erg, "besser_als_6040")
        self.assertEqual((b5["paket"], b5["von"]), (11, 32))
        self.assertIsNone(b5["msci_world"])
        self.assertEqual(b5["ampel_msci_world_bezug"], 16)
        self.assertEqual(b5["ampel_msci_world"], S)                  # 11 < 16 - 1
        self.assertEqual(b5["sechzig_vierzig"], 13)                  # 60/40 > Welt nur in Zeiträumen 19..31
        self.assertEqual(b6["msci_world"], 19)                       # Welt > 60/40 in Zeiträumen 0..18
        self.assertEqual(b6["paket"], 19)
        self.assertEqual(b6["ampel_sechzig_vierzig"], B)             # 19 > 16 + 1
        self.assertEqual(b6["anzeige"]["paket"], "19 von 32")
        self.assertEqual(self.erg["pruefung"]["trefferquote_nachgezaehlt"]["welt"], [11, 11])
        self.assertEqual(self.erg["pruefung"]["trefferquote_nachgezaehlt"]["sechzig_vierzig"], [19, 19])

    def test_kosten_streuung_euro_kaufbar(self):
        k = bereich(self.erg, "kosten")
        self.assertAlmostEqual(k["paket"], 0.0012)
        self.assertAlmostEqual(k["msci_world"], 0.0020)
        self.assertAlmostEqual(k["sechzig_vierzig"], 0.6 * 0.002 + 0.4 * 0.0007)
        self.assertEqual(k["ampel_msci_world"], B)
        self.assertIn("Verwahrentgelt", k["hinweis"])
        s = bereich(self.erg, "streuung")
        w = {(0, 1): 0.16, (0, 2): 0.08, (1, 2): 0.08}
        r = {(0, 1): 0.30, (0, 2): -0.03, (1, 2): 0.22}
        self.assertAlmostEqual(s["paket"], sum(w[x] * r[x] for x in w) / sum(w.values()))
        self.assertAlmostEqual(s["sechzig_vierzig"], 0.35)
        self.assertIsNone(s["msci_world"])
        self.assertIsNone(s["ampel_msci_world"])
        e = bereich(self.erg, "euro_anteil")
        self.assertEqual((e["paket"], e["msci_world"], e["sechzig_vierzig"]), (0.4, 0.0, 0.4))
        self.assertEqual(bereich(self.erg, "kaufbar")["ampel_msci_world"], A)

    def test_neu_gerechnet_aus_kursen(self):
        for key in ("ertrag_10j", "schwankung", "sharpe", "krise_corona", "ertrag_real"):
            b = bereich(self.erg, key)
            self.assertIsNotNone(b["sechzig_vierzig"], key)
            self.assertEqual(b["quelle"]["sechzig_vierzig"]["datei"], bi.F_KURSE)
        e = bereich(self.erg, "erholung")
        for s in bi.SPALTEN:
            self.assertIsInstance(e[s], int)
        self.assertIsNone(bereich(self.erg, "krise_2008")["paket"])   # keine Kurse aus 2008
        self.assertIn("2008", bereich(self.erg, "krise_2008")["hinweis"])
        real = bereich(self.erg, "ertrag_real")
        self.assertAlmostEqual(real["paket"], 1.074 / 1.02 - 1, places=6)

    def test_alles_fehlt(self):
        erg = bi.baue({}, None, None, None, heute=HEUTE)
        self.pruefe_schema(erg)
        for b in erg["bereiche"]:
            for s in ("msci_world", "sechzig_vierzig"):
                self.assertIsNone(b[f"ampel_{s}"], b["key"])
        self.assertEqual(erg["zusammenfassung"]["sechzig_vierzig"]["ohne"], 23)
        self.assertTrue(erg["inflation"].get("fehlt"))

    def test_teilweise_fehlend(self):
        q = synth_quellen()
        del q["kz"]["anlagen"]["IWDA.AS"]["rendite_5j"]
        q["kosten"]["ter"].pop("EXHE.DE")
        erg = bi.baue(q, None, HICP, heute=HEUTE)
        self.pruefe_schema(erg)
        b2 = bereich(erg, "ertrag_5j")
        self.assertIsNone(b2["msci_world"])
        self.assertIsNone(b2["ampel_msci_world"])
        self.assertIn("anlagen.IWDA.AS.rendite_5j", b2["hinweis"])
        k = bereich(erg, "kosten")
        self.assertIsNone(k["paket"])
        self.assertIn("EXHE.DE", k["hinweis"])
        self.assertIsNotNone(k["msci_world"])
        self.assertIn("Kurs-Speicher fehlt", bereich(erg, "schwankung")["hinweis"])


# ---------------------------------------------------------------- echte Dateien

_DATEIEN = [os.path.join(hilfe.AUSGABE, f) for f in ("empfehlung.json", "kennzahlen.json", "szenarien.json",
                                                     "pruefung.json")] + [bi.KOSTEN_DATEI]


@unittest.skipUnless(all(os.path.exists(p) for p in _DATEIEN), "ausgabe/*.json oder recherche/kosten.json fehlt")
class TestEchteDateien(unittest.TestCase):

    def test_echte_dateien(self):
        quellen = bi.lade_quellen()
        hicp = (daten.lies_json(bi.HICP_CACHE) or {}).get("daten")
        erg = bi.baue(quellen, None, hicp, heute=HEUTE)
        TestBaue.pruefe_schema(self, erg)
        pk = quellen["emp"]["paket"]["kennzahlen"]
        self.assertAlmostEqual(bereich(erg, "ertrag_10j")["paket"], pk["rendite_pa"])
        self.assertAlmostEqual(bereich(erg, "sharpe")["paket"], pk["sharpe"])
        tq = quellen["pr"]["zusammenfassung"]["trefferquote"]
        self.assertEqual(bereich(erg, "besser_als_welt")["paket"], tq["welt"]["besser"])
        self.assertEqual(bereich(erg, "besser_als_6040")["paket"], tq["sechzig_vierzig"]["besser"])
        self.assertEqual(erg["pruefung"]["trefferquote_nachgezaehlt"]["welt"][0], tq["welt"]["besser"])
        k = bereich(erg, "kosten")
        self.assertTrue(0 < k["paket"] < 0.01 and 0 < k["msci_world"] < 0.01)
        for s in bi.SPALTEN:
            v = bereich(erg, "groesster_absturz")[s]
            self.assertTrue(v is None or -1 <= v <= 0)

    @unittest.skipUnless(os.path.exists(bi.DATEI), "ausgabe/investition23.json fehlt (erst bereich_investition.py)")
    def test_geschriebene_datei(self):
        erg = daten.lies_json(bi.DATEI)
        TestBaue.pruefe_schema(self, erg)
        for s in ("paket", "msci_world"):
            if s in erg["pruefung"]:
                self.assertTrue(erg["pruefung"][s]["passt"], s)


if __name__ == "__main__":
    unittest.main()
