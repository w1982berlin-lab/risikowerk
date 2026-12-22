"""backtest.py (Prüf-Abteilung) – kein Blick in die Zukunft, Rendite-Rechnung, Auswertung.
Komplett ohne Internet: erfundene Kurse und ein erfundener Zins."""
import copy
import unittest
from unittest import mock

import numpy as np

import hilfe
import backtest
import daten
import risiko

STICHTAG = np.datetime64("2016-01-01")

# ticker, klasse, Tagesrendite (Mittel), Schwankung, Seed
ANLAGEN = [
    ("AKT1", "aktien", 0.00045, 0.010, 1),
    ("AKT2", "aktien", 0.00035, 0.012, 2),
    ("KRY1", "krypto", 0.00200, 0.050, 3),
    ("IMM1", "immobilien", 0.00020, 0.012, 4),
    ("ANL1", "anleihen", 0.00010, 0.003, 5),
    ("ANL2", "anleihen", 0.00008, 0.004, 6),
    ("GLD1", "gold", 0.00030, 0.009, 7),
]


def synthetische_kurse(von="2005-01-01", bis="2019-01-01"):
    tage = hilfe.werktage(von, bis)
    kurse = {}
    for t, _, mu, sigma, seed in ANLAGEN:
        r = hilfe.zufalls_renditen(len(tage) - 1, seed, mu, sigma)
        kurse[t] = {"tage": tage.copy(), "preise": hilfe.preise_aus_renditen(r), "waehrung_original": "EUR"}
    return kurse


def synthetisches_universum():
    return {"benchmark": "AKT1",
            "anlagen": [{"ticker": t, "name": f"Test {t}", "klasse": k, "region": "Welt"} for t, k, *_ in ANLAGEN]}


def synthetischer_zins(von="2004-01", bis="2019-12"):
    monate = np.arange(np.datetime64(von, "M"), np.datetime64(bis, "M") + np.timedelta64(1, "M"))
    tage = (monate + np.timedelta64(1, "M")).astype("datetime64[D]") - np.timedelta64(1, "D")
    werte = 1.0 + 0.5 * np.sin(np.arange(len(tage)) / 7.0)          # 0,5 .. 1,5 %
    return tage, werte, "Test-Zins"


def nach_stichtag_veraendert(kurse, stichtag, seed=99):
    """Alle Kurse NACH dem Stichtag völlig umwerfen (Crash, Rakete, Zufall) + neue Tage anhängen."""
    neu = copy.deepcopy(kurse)
    rng = np.random.default_rng(seed)
    for nr, (t, k) in enumerate(neu.items()):
        danach = k["tage"] > stichtag
        faktor = [0.05, 12.0, 0.3, 4.0, 0.5, 9.0, 0.01][nr % 7]
        k["preise"][danach] = k["preise"][danach] * faktor * rng.uniform(0.5, 1.5, danach.sum())
        extra = hilfe.werktage("2019-01-01", "2019-03-01")
        k["tage"] = np.r_[k["tage"], extra]
        k["preise"] = np.r_[k["preise"], rng.uniform(1, 1000, len(extra))]
    return neu


class MitTestZins(unittest.TestCase):
    """Rechnet mit einem erfundenen Monatszins statt mit dem echten Cache."""

    def setUp(self):
        self.zins = synthetischer_zins()
        self.enterContext(risiko.zins_vorgeladen(self.zins))
        self.profil = daten.lade_profil()
        self.uni = synthetisches_universum()
        self.kurse = synthetische_kurse()


class TestKeinBlickInDieZukunft(MitTestZins):
    def test_auswahl_ist_vollstaendig(self):
        a = backtest.auswahl_am(self.kurse, self.uni, self.profil, STICHTAG)
        self.assertIsNone(a["fehler"])
        self.assertEqual(len(a["picks"]), 3)
        self.assertEqual(sum(p["anteil"] for p in a["picks"]), 100)
        self.assertEqual(len({p["klasse"] for p in a["picks"]}), 3)

    def test_kurse_nach_stichtag_aendern_nichts(self):
        vorher = backtest.auswahl_am(self.kurse, self.uni, self.profil, STICHTAG)
        anders = nach_stichtag_veraendert(self.kurse, STICHTAG)
        # Kontrolle: die Kurse nach dem Stichtag sind wirklich ganz anders
        self.assertFalse(np.allclose(anders["AKT1"]["preise"][-300:], self.kurse["AKT1"]["preise"][-300:]))
        nachher = backtest.auswahl_am(anders, self.uni, self.profil, STICHTAG)
        self.assertEqual(vorher["picks"], nachher["picks"])          # Ticker, Anteile UND Scores gleich
        self.assertEqual(vorher["geeignet"], nachher["geeignet"])

    def test_zins_nach_stichtag_aendert_nichts(self):
        vorher = backtest.auswahl_am(self.kurse, self.uni, self.profil, STICHTAG)
        t, w, name = self.zins
        w2 = np.where(t > STICHTAG, 25.0, w)                         # Zins nach dem Stichtag: 25 %
        with risiko.zins_vorgeladen((t, w2, name)):
            nachher = backtest.auswahl_am(self.kurse, self.uni, self.profil, STICHTAG)
        self.assertEqual(vorher["picks"], nachher["picks"])

    def test_aenderung_vor_stichtag_wirkt(self):
        """Gegenprobe: Der Test oben ist nicht blind – Kurse VOR dem Stichtag ändern das Ergebnis."""
        vorher = backtest.auswahl_am(self.kurse, self.uni, self.profil, STICHTAG)
        anders = copy.deepcopy(self.kurse)
        k = anders["GLD1"]
        davor = (k["tage"] > STICHTAG - np.timedelta64(400, "D")) & (k["tage"] <= STICHTAG)
        k["preise"][davor] *= np.linspace(1.0, 0.3, davor.sum())    # Gold stürzt im letzten Jahr ab
        nachher = backtest.auswahl_am(anders, self.uni, self.profil, STICHTAG)
        self.assertNotEqual(vorher["picks"], nachher["picks"])

    def test_kurse_am_nur_bis_stichtag_und_10_jahre(self):
        k = backtest.kurse_am(self.kurse, STICHTAG)
        for t, r in k.items():
            self.assertLessEqual(r["tage"][-1], STICHTAG)
            self.assertGreaterEqual(r["tage"][0], r["tage"][-1] - np.timedelta64(3652, "D"))
        # Anlage, die es am Stichtag noch nicht gab, fehlt ganz
        spaet = {"NEU": {"tage": hilfe.werktage("2017-01-01", "2018-01-01"), "preise": np.ones(260),
                         "waehrung_original": "EUR"}}
        self.assertEqual(backtest.kurse_am(spaet, STICHTAG), {})

    def test_gleiche_funktion_wie_normaler_lauf(self):
        """Fenster der Prüf-Abteilung am letzten Kurstag == Fenster von daten.lade_kurse_eur."""
        t, p = self.kurse["AKT1"]["tage"], self.kurse["AKT1"]["preise"]
        k = backtest.kurse_am(self.kurse, t[-1])["AKT1"]
        t2, p2 = daten.kuerzen(t, p, t[-1], daten.RUECKBLICK_JAHRE)
        np.testing.assert_array_equal(k["tage"], t2)
        np.testing.assert_array_equal(k["preise"], p2)


class TestRisikofreierZinsOhneZukunft(unittest.TestCase):
    def test_kurzer_zeitraum_nimmt_letzten_bekannten_wert(self):
        t, w, name = synthetischer_zins()
        with risiko.zins_vorgeladen((t, w, name)):
            rf, info = risiko.risikofreier_zins(np.datetime64("2010-03-05"), np.datetime64("2010-03-20"))
        i = int(np.searchsorted(t, np.datetime64("2010-03-20"), side="right")) - 1
        self.assertEqual(str(t[i]), "2010-02-28")                  # März-Schnitt erst am 31.03. bekannt
        self.assertAlmostEqual(rf, w[i] / 100)
        self.assertNotAlmostEqual(rf, w[-1] / 100)
        self.assertIn("letzter Wert", info)

    def test_durchschnitt_monatlich(self):
        t = np.array(["2020-01-31", "2020-02-29", "2020-03-31", "2020-04-30"], dtype="datetime64[D]")
        w = np.array([1.0, 2.0, 3.0, 50.0])
        with risiko.zins_vorgeladen((t, w, "X")):
            rf, info = risiko.risikofreier_zins(np.datetime64("2020-01-01"), np.datetime64("2020-04-01"))
        self.assertAlmostEqual(rf, 0.02)                            # (1+2+3)/3 %, April noch unbekannt
        self.assertIn("Durchschnitt", info)

    def test_ersatzquelle_wenn_euro_zins_fehlt(self):
        t = hilfe.werktage("2020-01-01", "2021-01-01")
        irx = (t, np.full(len(t), 4.0))
        with mock.patch.object(daten, "lade_reihe", lambda tk: irx if tk == "^IRX" else None), \
                mock.patch.object(risiko, "zins_einstellung", lambda: ("EURIBOR3M", "^IRX")):
            rf, info = risiko.risikofreier_zins(t[0], t[-1])
        self.assertAlmostEqual(rf, 0.04)
        self.assertIn("Ersatz", info)


class TestZeit(unittest.TestCase):
    def test_monat_plus(self):
        self.assertEqual(str(backtest.monat_plus("2018-01-01", 12)), "2019-01-01")
        self.assertEqual(str(backtest.monat_plus("2024-01-31", 1)), "2024-02-29")
        self.assertEqual(str(backtest.monat_plus("2026-12-21", -12)), "2025-12-21")

    def test_stichtage_quartal(self):
        s = backtest.stichtage("2018-01-15", "2018-12-31", 3)
        self.assertEqual([str(x) for x in s], ["2018-01-01", "2018-04-01", "2018-07-01", "2018-10-01"])
        self.assertEqual(backtest.stichtage("2018-05-01", "2018-01-01"), [])


class TestHaltenRechnung(unittest.TestCase):
    def reihe(self, tage, preise):
        return {"tage": np.array(tage, dtype="datetime64[D]"), "preise": np.array(preise, dtype=float),
                "waehrung_original": "EUR"}

    def test_halbe_halbe_ohne_umschichten(self):
        tage = ["2020-01-01", "2020-06-01", "2021-01-01"]
        kurse = {"A": self.reihe(tage, [100, 150, 200]), "B": self.reihe(tage, [50, 25, 25])}
        h = backtest.halten(kurse, {"A": 50, "B": 50}, "2020-01-01", "2021-01-01")
        # 0,5 × 2 + 0,5 × 0,5 = 1,25 -> +25 % (ohne Umschichten: Gewichte driften)
        self.assertAlmostEqual(h["rendite"], 0.25)
        np.testing.assert_allclose(h["wert"], [1.0, 0.5 * 1.5 + 0.5 * 0.5, 1.25])
        self.assertAlmostEqual(h["max_verlust"], 0.0)

    def test_groesster_verlust_im_halten(self):
        tage = ["2020-01-01", "2020-03-01", "2020-06-01", "2021-01-01"]
        kurse = {"A": self.reihe(tage, [100, 120, 90, 110])}
        h = backtest.halten(kurse, {"A": 1}, "2020-01-01", "2021-01-01")
        self.assertAlmostEqual(h["rendite"], 0.10)
        self.assertAlmostEqual(h["max_verlust"], 90 / 120 - 1)

    def test_kauf_zum_letzten_kurs_vor_stichtag(self):
        # Stichtag Sonntag 05.01.2020 -> Kauf zum Freitagskurs 03.01.
        kurse = {"A": self.reihe(["2020-01-02", "2020-01-03", "2020-01-06", "2021-01-04"], [80, 100, 110, 120])}
        h = backtest.halten(kurse, {"A": 1}, "2020-01-05", "2021-01-05")
        self.assertAlmostEqual(h["rendite"], 0.20)
        self.assertEqual(str(h["tage"][0]), "2020-01-05")
        self.assertEqual(str(h["tage"][1]), "2020-01-06")

    def test_wochenende_krypto_mit_boerse(self):
        kal = hilfe.kalendertage("2020-01-01", "2021-01-02")
        wt = hilfe.werktage("2020-01-01", "2021-01-02")
        kurse = {"K": self.reihe(kal, np.linspace(100, 200, len(kal))), "B": self.reihe(wt, np.full(len(wt), 10.0))}
        h = backtest.halten(kurse, {"K": 10, "B": 90}, "2020-01-01", "2021-01-01")
        self.assertEqual(len(h["tage"]), len(kal))                 # Kalender = alle Tage beider Anlagen
        self.assertTrue(np.all(np.isfinite(h["wert"])))
        self.assertEqual(str(kal[-1]), "2021-01-01")                # Krypto am Ende: 200 = doppelt
        self.assertAlmostEqual(h["rendite"], 0.1 * 2.0 + 0.9 * 1.0 - 1)
        i_sa = int(np.where(h["tage"] == np.datetime64("2020-01-04"))[0][0])  # Samstag: Börse = Freitagskurs
        self.assertAlmostEqual(h["wert"][i_sa], 0.1 * np.linspace(100, 200, len(kal))[3] / 100 + 0.9)

    def test_fehlende_kurse_ergeben_none(self):
        tage = ["2020-06-01", "2021-01-01"]
        kurse = {"A": self.reihe(tage, [1, 2]), "B": self.reihe(["2019-01-01", "2020-03-01"], [1, 1])}
        self.assertIsNone(backtest.halten(kurse, {"A": 1}, "2020-01-01", "2021-01-01"))   # gab es noch nicht
        self.assertIsNone(backtest.halten(kurse, {"B": 1}, "2020-01-01", "2021-01-01"))   # Kurse enden zu früh
        self.assertIsNone(backtest.halten(kurse, {"FEHLT": 1}, "2020-01-01", "2021-01-01"))
        self.assertIsNone(backtest.halten(kurse, {}, "2020-01-01", "2021-01-01"))


def periode(stichtag, renditen, pfade=None):
    return {"stichtag": stichtag, "ende": stichtag, "gueltig": True, "rendite": dict(renditen),
            "max_verlust": {s: min(0.0, r) for s, r in renditen.items()}, "_pfad": pfade or {}}


class TestAuswertung(unittest.TestCase):
    def test_trefferquote_und_schlechtester(self):
        p = [periode("2018-01-01", {"risikowerk": 0.10, "welt": 0.05, "mischung": 0.20, "sechzig_vierzig": 0.02}),
             periode("2018-04-01", {"risikowerk": -0.10, "welt": -0.20, "mischung": -0.05, "sechzig_vierzig": -0.15}),
             periode("2018-07-01", {"risikowerk": 0.00, "welt": 0.01, "mischung": 0.00, "sechzig_vierzig": 0.03})]
        p.append(dict(periode("2018-10-01", {"risikowerk": 0.5}), gueltig=False))      # zählt nicht
        z = backtest.zusammenfassung(p)
        self.assertEqual(z["anzahl"], 3)
        self.assertEqual(z["trefferquote"]["welt"]["besser"], 2)
        self.assertEqual(z["trefferquote"]["mischung"]["besser"], 0)   # Gleichstand 0,00 = nicht besser
        self.assertEqual(z["trefferquote"]["sechzig_vierzig"]["besser"], 2)
        self.assertEqual(z["besser_als_alle"]["besser"], 0)
        rw = z["strategien"]["risikowerk"]
        self.assertAlmostEqual(rw["mittel"], 0.0)
        self.assertAlmostEqual(rw["schlechtester"], -0.10)
        self.assertEqual(rw["schlechtester_stichtag"], "2018-04-01")
        self.assertAlmostEqual(rw["anteil_plus"], 1 / 3)

    def test_kette_nur_nicht_ueberlappende_zeitraeume(self):
        def pfad(r, start):
            t0 = np.datetime64(start, "D")
            t = np.array([t0, t0 + np.timedelta64(200, "D"), t0 + np.timedelta64(365, "D")])
            return t, np.array([1.0, 1 + r / 2, 1 + r])
        perioden = []
        for i, (s, r) in enumerate([("2018-01-01", 0.10), ("2018-04-01", 0.50), ("2018-07-01", 0.5),
                                    ("2018-10-01", 0.5), ("2019-01-02", -0.10)]):
            perioden.append(periode(s, {k: r for k in backtest.STRATEGIEN},
                                    {k: pfad(r, s) for k in backtest.STRATEGIEN}))
        k = backtest.kette(perioden, 4)
        self.assertEqual(k["stichtage"], ["2018-01-01", "2019-01-02"])
        t, w = k["kurven"]["risikowerk"]
        self.assertAlmostEqual(w[0], 100.0)
        self.assertAlmostEqual(w[-1], 100 * 1.10 * 0.90)              # 99
        self.assertTrue(np.all(np.diff(t.astype(int)) > 0))           # keine doppelten Tage

    def test_vergleichs_gewichte(self):
        auswahl = {"geeignet": ["A1", "A2", "K1", "G1"],
                   "klassen": {"A1": "aktien", "A2": "aktien", "K1": "krypto", "G1": "gold"}}
        kurse = {"IWDA.AS": {}, "EUNH.DE": {}}
        g = backtest.vergleichs_gewichte(auswahl, {"vergleich_welt": "IWDA.AS", "vergleich_anleihen": "EUNH.DE",
                                                   "anteil_aktien_60_40": 60}, kurse, {"benchmark": "URTH"})
        self.assertEqual(g["welt"], {"IWDA.AS": 1.0})
        self.assertEqual(set(g["sechzig_vierzig"]), {"IWDA.AS", "EUNH.DE"})
        self.assertAlmostEqual(g["sechzig_vierzig"]["IWDA.AS"], 0.6)
        self.assertAlmostEqual(g["sechzig_vierzig"]["EUNH.DE"], 0.4)
        self.assertAlmostEqual(sum(g["mischung"].values()), 1.0)
        self.assertAlmostEqual(g["mischung"]["A1"], 1 / 6)
        self.assertAlmostEqual(g["mischung"]["K1"], 1 / 3)
        # Welt-ETF fehlt -> Benchmark aus universum.json
        g2 = backtest.vergleichs_gewichte(auswahl, {"vergleich_welt": "GIBTSNICHT"}, kurse, {"benchmark": "URTH"})
        self.assertEqual(g2["welt"], {"URTH": 1.0})


class TestKeinSpaeterWechselkurs(unittest.TestCase):
    """Fund Code-Prüfung 2 (22.12.2026): Der Abend-Wechselkurs vom Freitag steht erst Montag früh fest –
    die Auswahl am Stichtag darf ihn nicht kennen."""

    def test_kurse_am_ersetzt_spaete_wechselkurse(self):
        tage = np.array(["2024-01-10", "2024-01-11", "2024-01-12"], dtype="datetime64[D]")
        k = {"USDX": {"tage": tage, "preise": np.array([1.0, 2.0, 3.0]), "waehrung_original": "USD",
                      "fx_tag": np.array(["2024-01-11", "2024-01-12", "2024-01-15"], dtype="datetime64[D]"),
                      "preise_fx_roh": np.array([1.1, 2.2, 3.3])},
             "EURX": {"tage": tage, "preise": np.array([5.0, 6.0, 7.0]), "waehrung_original": "EUR"}}
        a = backtest.kurse_am(k, np.datetime64("2024-01-13"))     # Samstag: Mo-Kurs noch unbekannt
        np.testing.assert_allclose(a["USDX"]["preise"], [1.0, 2.0, 3.3])
        np.testing.assert_allclose(a["EURX"]["preise"], [5.0, 6.0, 7.0])
        b = backtest.kurse_am(k, np.datetime64("2024-01-15"))     # Montag: jetzt bekannt
        np.testing.assert_allclose(b["USDX"]["preise"], [1.0, 2.0, 3.0])
        c = backtest.kurse_am(k, np.datetime64("2024-01-11"))
        np.testing.assert_allclose(c["USDX"]["preise"], [1.0, 2.2])


class TestZwischenspeicher(MitTestZins):
    def test_schluessel_reagiert_auf_aenderungen(self):
        heute = np.datetime64("2019-06-01")
        k1 = backtest.schluessel(self.kurse, self.uni, self.profil, self.zins, heute)
        self.assertEqual(k1, backtest.schluessel(self.kurse, self.uni, self.profil, self.zins, heute))
        anders = copy.deepcopy(self.kurse)
        anders["AKT1"]["preise"][-1] *= 1.0001
        self.assertNotEqual(k1, backtest.schluessel(anders, self.uni, self.profil, self.zins, heute))
        p2 = copy.deepcopy(self.profil)
        p2["score_gewichte"]["trend"] += 1
        self.assertNotEqual(k1, backtest.schluessel(self.kurse, self.uni, p2, self.zins, heute))
        self.assertNotEqual(k1, backtest.schluessel(self.kurse, self.uni, self.profil, self.zins,
                                                    np.datetime64("2019-08-01")))
        with mock.patch.object(daten, "RUECKBLICK_JAHRE", daten.RUECKBLICK_JAHRE - 2):
            self.assertNotEqual(k1, backtest.schluessel(self.kurse, self.uni, self.profil, self.zins, heute),
                                "Rückblick-Jahre gehören in den Fingerabdruck")


class TestGanzePruefung(MitTestZins):
    def test_rechnen_end_zu_end(self):
        profil = copy.deepcopy(self.profil)
        profil["pruefung"] = {"erster_stichtag": "2012-01-01", "abstand_monate": 3, "halte_monate": 12,
                              "vergleich_welt": "AKT1", "vergleich_anleihen": "ANL1", "anteil_aktien_60_40": 60}
        erg = backtest.rechnen(self.kurse, self.uni, profil, np.datetime64("2018-12-31"))
        self.assertEqual(erg["einstellungen"]["erster_stichtag"], "2012-01-01")
        self.assertEqual(erg["einstellungen"]["letzter_stichtag"], "2017-10-01")   # + 12 Monate <= Datenende
        self.assertEqual(len(erg["perioden"]), 24)
        self.assertEqual(erg["zusammenfassung"]["anzahl"], 24)
        self.assertEqual(erg["kette"]["stichtage"], [f"{j}-01-01" for j in range(2012, 2018)])
        for p in erg["perioden"]:
            self.assertEqual(sum(x["anteil"] for x in p["picks"]), 100)
            self.assertNotIn("_pfad", p)
            # Welt-Vergleich = AKT1 allein, von Hand nachgerechnet
            t, pr = self.kurse["AKT1"]["tage"], self.kurse["AKT1"]["preise"]
            a = daten.kurs_am(t, pr, np.array([p["stichtag"], p["ende"]], dtype="datetime64[D]"))
            self.assertAlmostEqual(p["rendite"]["welt"], a[1] / a[0] - 1, places=5)


if __name__ == "__main__":
    unittest.main()
