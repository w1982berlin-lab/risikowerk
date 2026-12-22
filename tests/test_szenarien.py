"""szenarien.py – Stresstests, Sensitivität und Monte-Carlo."""
import math
import unittest

import numpy as np

import hilfe
import szenarien


def corona_reihe():
    """Werktage 2019–2021: 100 bis 19.02.2020, Tief 60 am 16.03., 66 am 23.03., danach 90."""
    t = hilfe.werktage("2019-01-01", "2022-01-01")
    p = np.full(len(t), 100.0)
    p[t > np.datetime64("2020-02-19")] = 80.0
    p[t == np.datetime64("2020-03-16")] = 60.0
    p[t == np.datetime64("2020-03-23")] = 66.0
    p[t > np.datetime64("2020-03-23")] = 90.0
    return t, p


class TestHistorischerTest(unittest.TestCase):
    def test_bekannter_verlust_im_fenster(self):
        t, p = corona_reihe()
        e = szenarien.historischer_test(t, p, "2020-02-19", "2020-03-23")
        self.assertAlmostEqual(e["veraenderung"], -0.34, places=12)
        self.assertAlmostEqual(e["tiefpunkt"], -0.40, places=12)

    def test_start_am_wochenende_nimmt_letzten_kurs_davor(self):
        t = hilfe.werktage("2019-01-01", "2021-01-01")
        p = np.full(len(t), 100.0)
        p[t >= np.datetime64("2020-02-24")] = 50.0       # ab Montag halbiert
        e = szenarien.historischer_test(t, p, "2020-02-22", "2020-03-02")   # Sa -> Fr 21.02.
        self.assertAlmostEqual(e["veraenderung"], -0.5)

    def test_daten_beginnen_zu_spaet(self):
        t, p = corona_reihe()
        m = t >= np.datetime64("2020-03-01")
        self.assertIsNone(szenarien.historischer_test(t[m], p[m], "2020-02-19", "2020-03-23"))

    def test_daten_enden_zu_frueh(self):
        t, p = corona_reihe()
        m = t <= np.datetime64("2020-03-10")
        self.assertIsNone(szenarien.historischer_test(t[m], p[m], "2020-02-19", "2020-03-23"))

    def test_start_bis_5_tage_nach_fensterbeginn_erlaubt(self):
        t, p = corona_reihe()
        m = t >= np.datetime64("2020-02-21")
        e = szenarien.historischer_test(t[m], p[m], "2020-02-19", "2020-03-23")
        self.assertIsNotNone(e)
        self.assertAlmostEqual(e["veraenderung"], 66 / 80 - 1)

    def test_tiefpunkt_nie_ueber_veraenderung(self):
        t = hilfe.werktage("2019-01-01", "2023-01-01")
        p = hilfe.preise_aus_renditen(hilfe.zufalls_renditen(len(t) - 1, seed=9))
        e = szenarien.historischer_test(t, p, "2022-01-01", "2022-10-31")
        self.assertLessEqual(e["tiefpunkt"], e["veraenderung"])
        self.assertLessEqual(e["tiefpunkt"], 0.0)


class TestSensitivitaet(unittest.TestCase):
    def setUp(self):
        self.t = (np.datetime64("2015-01-05") + 7 * np.arange(200)).astype("datetime64[D]")  # Montage
        self.rf = hilfe.zufalls_renditen(199, seed=31, mu=0.001, sigma=0.03)
        self.f = hilfe.preise_aus_renditen(self.rf)

    def test_gleich_und_doppelt(self):
        self.assertAlmostEqual(szenarien.sensitivitaet(self.t, self.f, self.t, self.f), 1.0, places=12)
        a = hilfe.preise_aus_renditen(2 * self.rf)
        self.assertAlmostEqual(szenarien.sensitivitaet(self.t, a, self.t, self.f), 2.0, places=12)

    def test_zins_als_differenz(self):
        zins = np.cumsum(np.r_[3.0, hilfe.zufalls_renditen(199, seed=32, mu=0, sigma=0.05)])
        a = hilfe.preise_aus_renditen(-0.07 * np.diff(zins))      # -7 % je Zinspunkt
        s = szenarien.sensitivitaet(self.t, a, self.t, zins, als_rendite=False)
        self.assertAlmostEqual(s, -0.07, places=12)

    def test_zu_wenige_wochen(self):
        self.assertIsNone(szenarien.sensitivitaet(self.t[:50], self.f[:50], self.t[:50], self.f[:50]))

    def test_faktor_ohne_bewegung(self):
        self.assertIsNone(szenarien.sensitivitaet(self.t, self.f, self.t, np.full(200, 5.0)))


class TestMonteCarlo(unittest.TestCase):
    def setUp(self):
        self.lr = hilfe.zufalls_renditen(1260, seed=41, mu=0.0003, sigma=0.012)

    def test_perzentile_geordnet(self):
        m = szenarien.monte_carlo(self.lr, 1260, pfade=2000, seed=1)
        self.assertLess(m["p5"], m["p50"])
        self.assertLess(m["p50"], m["p95"])
        self.assertGreater(m["p5"], 0)
        self.assertTrue(0 <= m["verlust_wahrscheinlichkeit"] <= 1)
        self.assertTrue(-1 < m["rueckgang_median"] <= 0)
        self.assertEqual((m["pfade"], m["schritte"]), (2000, 1260))

    def test_faecher_geordnet_und_laenge(self):
        m = szenarien.monte_carlo(self.lr, 1260, pfade=1000, seed=1, punkte=61)
        f = m["faecher"]
        for q in ("p5", "p25", "p50", "p75", "p95", "anteil_jahr"):
            self.assertEqual(len(f[q]), 61, q)
        for i in range(61):
            self.assertLessEqual(f["p5"][i], f["p25"][i])
            self.assertLessEqual(f["p25"][i], f["p50"][i])
            self.assertLessEqual(f["p50"][i], f["p75"][i])
            self.assertLessEqual(f["p75"][i], f["p95"][i])
        self.assertEqual(f["anteil_jahr"][-1], 1.0)

    def test_reproduzierbar_mit_seed(self):
        a = szenarien.monte_carlo(self.lr, 500, pfade=1000, seed=7)
        b = szenarien.monte_carlo(self.lr, 500, pfade=1000, seed=7)
        c = szenarien.monte_carlo(self.lr, 500, pfade=1000, seed=8)
        self.assertEqual(a, b)
        self.assertNotEqual(a["p50"], c["p50"])

    def test_null_schwankung(self):
        lr = np.full(300, 0.0004)
        m = szenarien.monte_carlo(lr, 1000, pfade=500, seed=3)
        erwartet = math.exp(0.0004 * 1000)
        for q in ("p5", "p50", "p95"):
            self.assertAlmostEqual(m[q], erwartet, delta=1e-4)
        self.assertEqual(m["verlust_wahrscheinlichkeit"], 0.0)
        self.assertAlmostEqual(m["rueckgang_median"], 0.0, places=6)

    def test_nur_verluste(self):
        m = szenarien.monte_carlo(np.full(300, -0.001), 250, pfade=200, seed=3)
        self.assertEqual(m["verlust_wahrscheinlichkeit"], 1.0)
        self.assertAlmostEqual(m["p50"], math.exp(-0.25), delta=1e-4)
        self.assertAlmostEqual(m["rueckgang_median"], math.exp(-0.25) - 1, delta=1e-4)

    def test_zu_kurze_reihe_none(self):
        self.assertIsNone(szenarien.monte_carlo(np.zeros(59), 100, block=20))

    def test_nan_werden_ignoriert(self):
        lr = self.lr.copy()
        lr[::50] = np.nan
        m = szenarien.monte_carlo(lr, 300, pfade=300, seed=1)
        self.assertTrue(all(math.isfinite(m[q]) for q in ("p5", "p50", "p95")))


class TestSchlimmstes(unittest.TestCase):
    def test_kleinster_wert_gewinnt(self):
        hist = {"Corona": {"veraenderung": -0.1, "tiefpunkt": -0.3}, "Zins": None}
        hypo = {"Aktien -35 %": -0.25, "Krypto -70 %": None}
        self.assertEqual(szenarien.schlimmstes(hist, hypo), {"name": "Corona", "wert": -0.3})
        hypo["Aktien -35 %"] = -0.5
        self.assertEqual(szenarien.schlimmstes(hist, hypo)["name"], "Aktien -35 %")

    def test_nichts_vorhanden(self):
        self.assertIsNone(szenarien.schlimmstes({"a": None}, {"b": None}))


if __name__ == "__main__":
    unittest.main()


class TestMainOhneMonteCarlo(unittest.TestCase):
    """Regressionstest (Fehler vom 21.12.2026): szenarien.main() darf nicht abbrechen,
    wenn monte_carlo() für eine Anlage None liefert (zu wenig Kurse)."""

    def test_main_laeuft_ohne_monte_carlo_durch(self):
        from unittest import mock
        tage = np.arange(np.datetime64("2024-01-01"), np.datetime64("2024-03-01"))   # nur 60 Tage
        preise = np.linspace(100, 110, len(tage))
        profil = {"szenarien": {"historisch": [{"name": "Test", "von": "2024-01-10", "bis": "2024-01-20"}],
                                "hypothetisch": {"aktien_crash": -0.35, "krypto_crash": -0.7,
                                                 "zins_anstieg_prozentpunkte": 2}},
                  "monte_carlo": {"jahre": 5, "pfade": 100, "blocklaenge_tage": 20, "zufallszahl_start": 1}}
        kz = {"anlagen": {"AAA": {"beta": 1.0, "handelstage_pro_jahr": 252}}}
        geschrieben = {}
        with mock.patch.object(szenarien.daten, "lade_profil", lambda: profil), \
                mock.patch.object(szenarien.daten, "lies_json", lambda pfad: kz), \
                mock.patch.object(szenarien.daten, "lade_kurse_eur",
                                  lambda *a, **k: ({"AAA": {"tage": tage, "preise": preise}}, [])), \
                mock.patch.object(szenarien.daten, "lade_reihe", lambda t: None), \
                mock.patch.object(szenarien.daten, "schreib_json",
                                  lambda pfad, inhalt: geschrieben.update(inhalt=inhalt)), \
                mock.patch.object(szenarien, "monte_carlo", lambda *a, **k: None), \
                mock.patch("builtins.print") as ausgabe:
            out = szenarien.main()
        self.assertIsNone(out["anlagen"]["AAA"]["monte_carlo"])
        self.assertIn("inhalt", geschrieben)
        self.assertTrue(any("zu wenig Daten" in str(c) for c in ausgabe.call_args_list))
