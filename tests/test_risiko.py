"""risiko.py – Kennzahlen gegen von Hand gerechnete Werte."""
import math
import unittest
from unittest import mock

import numpy as np

import hilfe
import daten
import risiko


class MitFestemZins(unittest.TestCase):
    """Kein Zugriff auf den echten Cache: ^IRX fehlt -> risikofrei = 2 %."""

    def setUp(self):
        p = mock.patch.object(daten, "lade_reihe", lambda ticker: None)
        p.start()
        self.addCleanup(p.stop)


class TestGrundbausteine(unittest.TestCase):
    def test_jahre_und_perioden_kalender(self):
        t = hilfe.kalendertage("2020-01-01", "2021-01-01")       # 366 Tage (Schaltjahr)
        self.assertAlmostEqual(risiko.jahre(t), 365 / 365.25, places=12)
        self.assertAlmostEqual(risiko.perioden_pro_jahr(t), 365.25, places=9)

    def test_perioden_werktage(self):
        t = hilfe.werktage("2015-01-01", "2025-01-01")
        self.assertTrue(255 < risiko.perioden_pro_jahr(t) < 265)

    def test_perioden_ein_tag(self):
        t = np.array(["2020-01-01"], dtype="datetime64[D]")
        self.assertEqual(risiko.perioden_pro_jahr(t), 252.0)

    def test_tagesrenditen(self):
        np.testing.assert_allclose(risiko.tagesrenditen(np.array([100.0, 110.0, 99.0])), [0.1, -0.1])

    def test_wochenschluessel_montag_bis_sonntag(self):
        t = hilfe.kalendertage("2024-01-01", "2024-01-15")        # 2024-01-01 = Montag
        s = risiko.periode_schluessel(t, "W")
        self.assertEqual(len(set(s[:7])), 1)
        self.assertEqual(len(set(s[7:14])), 1)
        self.assertNotEqual(s[6], s[7])

    def test_periodenkurse_letzter_kurs_im_monat(self):
        t = hilfe.kalendertage("2024-01-01", "2024-03-01")
        p = np.arange(len(t), dtype=float)
        s, q = risiko.periodenkurse(t, p, "M")
        self.assertEqual(len(s), 2)
        self.assertEqual(q.tolist(), [30.0, 59.0])               # 31.01. und 29.02.


class TestCAGRundSchwankung(MitFestemZins):
    def test_konstantes_wachstum_10_prozent(self):
        t = hilfe.kalendertage()
        c = math.log(1.10) / 365.25
        p = 100 * np.exp(c * np.arange(len(t)))
        k = risiko.kennzahlen(t, p)
        self.assertAlmostEqual(k["rendite_pa"], 0.10, places=9)
        self.assertLess(k["vola_pa"], 1e-10)
        self.assertAlmostEqual(k["max_drawdown"], 0.0, places=12)
        self.assertAlmostEqual(k["momentum_12m"], math.exp(c * 365) - 1, places=9)
        self.assertAlmostEqual(k["rendite_5j"], 0.10, places=6)
        self.assertEqual(k["risikofrei"], 0.02)

    def test_konstanter_kurs(self):
        t = hilfe.kalendertage("2018-01-01", "2024-01-01")
        p = np.full(len(t), 100.0)
        k = risiko.kennzahlen(t, p)
        self.assertEqual(k["rendite_pa"], 0.0)
        self.assertEqual(k["vola_pa"], 0.0)
        self.assertEqual(k["sharpe"], 0.0)
        self.assertEqual(k["sortino"], 0.0)
        self.assertEqual(k["max_drawdown"], 0.0)
        self.assertEqual(k["trend_200"], 0.0)

    # Regressionstest: Fehler am 2026-12-21 von der Test-Abteilung gefunden und behoben.
    def test_sharpe_bei_null_schwankung_nicht_riesig(self):
        t = hilfe.kalendertage()
        p = 100 * np.exp(math.log(1.10) / 365.25 * np.arange(len(t)))
        k = risiko.kennzahlen(t, p)
        self.assertLess(abs(k["sharpe"]), 1e3)
        self.assertLess(abs(k["sharpe_5j"]), 1e3)

    def test_abwechselnd_plus2_minus1(self):
        """Renditen +2 %, -1 %, +2 %, ... -> Schwankung, Sortino, Sharpe von Hand."""
        m = 2000                                              # Anzahl Renditen (gerade)
        r = np.tile([0.02, -0.01], m // 2)
        p = hilfe.preise_aus_renditen(r)
        t = hilfe.kalendertage("2015-01-01")[: m + 1]
        k = risiko.kennzahlen(t, p)
        ppy = 365.25
        # Mittelwert 0,005, Abweichung je ±0,015 -> Varianz (ddof=1) = m*0,015² / (m-1)
        vola = math.sqrt(m * 0.015 ** 2 / (m - 1)) * math.sqrt(ppy)
        unten = math.sqrt(0.5 * 0.01 ** 2) * math.sqrt(ppy)    # Hälfte der Tage -1 %
        cagr = (1.02 * 0.99) ** (m / 2 / (m / ppy)) - 1
        self.assertAlmostEqual(k["handelstage_pro_jahr"], 365.2, places=1)
        self.assertAlmostEqual(k["vola_pa"], vola, places=12)
        self.assertAlmostEqual(k["rendite_pa"], cagr, places=9)
        self.assertAlmostEqual(k["sortino"], (cagr - 0.02) / unten, places=9)
        self.assertAlmostEqual(k["sharpe"], (cagr - 0.02) / vola, places=9)
        self.assertAlmostEqual(k["var95_1t"], 0.01, places=12)
        self.assertAlmostEqual(k["cvar95_1t"], 0.01, places=12)

    def test_kurzer_zeitraum_ohne_5_jahres_werte(self):
        t = hilfe.kalendertage("2022-01-01", "2024-01-01")
        p = hilfe.preise_aus_renditen(hilfe.zufalls_renditen(len(t) - 1, seed=3))
        k = risiko.kennzahlen(t, p)
        for f in ("rendite_5j", "vola_5j", "sharpe_5j", "sortino_5j", "max_drawdown_5j"):
            self.assertIsNone(k[f], f)
        self.assertAlmostEqual(k["datenjahre"], 2.0, places=2)


class TestDrawdown(unittest.TestCase):
    def test_bekannter_absturz_50_prozent(self):
        t = hilfe.kalendertage("2020-01-01", "2020-07-20")[:201]
        p = np.concatenate([np.linspace(100, 200, 101),          # Index 0..100 hoch auf 200
                            np.linspace(200, 100, 51)[1:],        # Index 101..150 runter auf 100
                            np.linspace(100, 150, 51)[1:]])       # Index 151..200 auf 150
        mdd, hoch, tief, jetzt = risiko.max_drawdown(t, p)
        self.assertAlmostEqual(mdd, -0.5, places=12)
        self.assertEqual(hoch, str(t[100]))
        self.assertEqual(tief, str(t[150]))
        self.assertAlmostEqual(jetzt, 150 / 200 - 1, places=12)

    def test_nur_steigend(self):
        t = hilfe.kalendertage("2020-01-01", "2020-02-01")
        mdd, hoch, tief, jetzt = risiko.max_drawdown(t, np.linspace(1, 2, len(t)))
        self.assertEqual(mdd, 0.0)
        self.assertEqual(jetzt, 0.0)

    def test_groesster_von_zwei_rueckgaengen(self):
        t = hilfe.kalendertage("2020-01-01", "2020-01-08")
        p = np.array([100, 80, 120, 60, 90, 130, 125], dtype=float)
        mdd, hoch, tief, jetzt = risiko.max_drawdown(t, p)
        self.assertAlmostEqual(mdd, -0.5)
        self.assertEqual((hoch, tief), (str(t[2]), str(t[3])))


class TestVaRCVaR(unittest.TestCase):
    def test_bekannte_verteilung(self):
        r = np.arange(-50, 50) / 1000.0                       # -5,0 % ... +4,9 %
        var, cvar = risiko.var_cvar(r)
        # 5-%-Quantil linear: Position 0,05*99 = 4,95 -> -0,046 + 0,95*0,001
        self.assertAlmostEqual(var, 0.04505, places=12)
        self.assertAlmostEqual(cvar, 0.048, places=12)        # Mittel von -5,0..-4,6 %
        self.assertGreaterEqual(cvar, var)

    def test_zu_wenige_werte(self):
        self.assertEqual(risiko.var_cvar(np.zeros(19)), (None, None))

    def test_cvar_nie_kleiner_als_var(self):
        r = hilfe.zufalls_renditen(1000, seed=7)
        var, cvar = risiko.var_cvar(r)
        self.assertGreater(var, 0)
        self.assertGreaterEqual(cvar, var)


class TestBeta(unittest.TestCase):
    def setUp(self):
        self.m = hilfe.zufalls_renditen(500, seed=11)

    def test_gleich_doppelt_gegenlaeufig(self):
        self.assertAlmostEqual(risiko.beta(self.m, self.m), 1.0, places=12)
        self.assertAlmostEqual(risiko.beta(2 * self.m, self.m), 2.0, places=12)
        self.assertAlmostEqual(risiko.beta(-self.m, self.m), -1.0, places=12)

    def test_markt_ohne_schwankung(self):
        self.assertIsNone(risiko.beta(self.m, np.zeros(500)))

    # Regressionstest: Fehler am 2026-12-21 von der Test-Abteilung gefunden und behoben.
    def test_markt_ohne_schwankung_rundungsrauschen(self):
        self.assertIsNone(risiko.beta(self.m, np.full(500, 0.001)))

    def test_zu_kurz(self):
        self.assertIsNone(risiko.beta(self.m[:19], self.m[:19]))


class TestBetaUndKorrelationUeberKurse(MitFestemZins):
    def test_beta_gleiche_reihe_ist_1(self):
        t = hilfe.werktage("2016-01-01", "2024-01-01")
        p = hilfe.preise_aus_renditen(hilfe.zufalls_renditen(len(t) - 1, seed=5))
        k = risiko.kennzahlen(t, p, markt=(t, p))
        self.assertAlmostEqual(k["beta"], 1.0, places=12)

    def test_beta_krypto_kalender_gegen_boerse(self):
        """Anlage an 7 Tagen (Wochenende ohne Bewegung), Markt an 5 Tagen mit gleichen
        Werktagskursen -> Wochenrenditen identisch -> Beta genau 1."""
        t5 = hilfe.werktage("2016-01-04", "2024-01-01")         # beginnt Montag
        p5 = hilfe.preise_aus_renditen(hilfe.zufalls_renditen(len(t5) - 1, seed=6))
        t7 = hilfe.kalendertage("2016-01-04", "2024-01-01")
        p7 = daten.kurs_am(t5, p5, t7)                         # Sa/So = Freitagskurs
        k = risiko.kennzahlen(t7, p7, markt=(t5, p5))
        self.assertIsNotNone(k["beta"])
        self.assertAlmostEqual(k["beta"], 1.0, places=9)

    def _kurse(self, renditen_je_ticker, anzahl=120):
        t = hilfe.monatsanfaenge("2010-01", anzahl)
        return {n: {"tage": t, "preise": hilfe.preise_aus_renditen(r)[:anzahl]}
                for n, r in renditen_je_ticker.items()}

    def test_korrelation_gleich_gegen_unabhaengig(self):
        a = hilfe.zufalls_renditen(119, seed=21, mu=0.005, sigma=0.04)
        b = hilfe.zufalls_renditen(119, seed=22, mu=0.005, sigma=0.04)
        kurse = self._kurse({"A": a, "GLEICH": a, "GEGEN": -a, "DOPPELT": 2 * a, "UNAB": b})
        tk = ["A", "GLEICH", "GEGEN", "DOPPELT", "UNAB"]
        m = risiko.korrelationsmatrix(kurse, tk)
        for i in range(len(tk)):
            self.assertEqual(m[i][i], 1.0)
            for k in range(len(tk)):
                self.assertEqual(m[i][k], m[k][i])
        self.assertAlmostEqual(m[0][1], 1.0, places=4)
        self.assertAlmostEqual(m[0][2], -1.0, places=4)
        self.assertAlmostEqual(m[0][3], 1.0, places=4)
        self.assertLess(abs(m[0][4]), 0.3)

    def test_korrelation_zu_kurz_ist_none(self):
        a = hilfe.zufalls_renditen(30, seed=1, sigma=0.04)
        kurse = self._kurse({"A": a, "B": -a}, anzahl=20)       # 19 Monatsrenditen < 24
        m = risiko.korrelationsmatrix(kurse, ["A", "B"])
        self.assertIsNone(m[0][1])

    def test_gemeinsame_renditen_nur_ueberlappung(self):
        t1 = hilfe.monatsanfaenge("2010-01", 60)
        t2 = hilfe.monatsanfaenge("2012-01", 60)
        s, rr = risiko.gemeinsame_renditen([(t1, np.arange(1, 61.0)), (t2, np.arange(1, 61.0))], "M")
        self.assertEqual(rr.shape, (35, 2))                     # 36 gemeinsame Monate


class TestTrend(MitFestemZins):
    def test_trend_200_tage_linie(self):
        t = hilfe.kalendertage("2020-01-01", "2021-01-01")[:300]
        p = np.full(300, 100.0)
        p[-1] = 110.0
        k = risiko.kennzahlen(t, p)
        self.assertAlmostEqual(k["trend_200"], 110 / ((199 * 100 + 110) / 200) - 1, places=12)

    def test_trend_none_unter_200_kursen(self):
        t = hilfe.kalendertage("2020-01-01", "2020-07-01")[:150]
        k = risiko.kennzahlen(t, np.linspace(100, 120, 150))
        self.assertIsNone(k["trend_200"])
        self.assertIsNone(k["momentum_12m"])

    def test_kurs_vor(self):
        t = hilfe.werktage("2024-01-01", "2024-03-01")
        p = np.arange(len(t), dtype=float)
        # 10 Tage vor dem letzten Werktag (29.02.) = 19.02. (Montag)
        self.assertEqual(risiko.kurs_vor(t, p, 10), float(np.where(t == np.datetime64("2024-02-19"))[0][0]))
        self.assertIsNone(risiko.kurs_vor(t, p, 1000))


class TestRisikofreierZins(unittest.TestCase):
    def test_durchschnitt_aus_irx(self):
        t = hilfe.werktage("2020-01-01", "2021-01-01")
        w = np.full(len(t), 5.0)
        with mock.patch.object(daten, "lade_reihe", lambda ticker: (t, w)):
            rf, info = risiko.risikofreier_zins(t[0], t[-1])
        self.assertAlmostEqual(rf, 0.05)
        self.assertIn("Durchschnitt", info)

    def test_ohne_irx_annahme_2_prozent(self):
        with mock.patch.object(daten, "lade_reihe", lambda ticker: None):
            rf, info = risiko.risikofreier_zins(np.datetime64("2020-01-01"), np.datetime64("2021-01-01"))
        self.assertEqual(rf, 0.02)


if __name__ == "__main__":
    unittest.main()
