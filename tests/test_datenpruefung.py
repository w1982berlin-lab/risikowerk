"""Daten-Prüfung (daten.pruefe_reihe): nur eindeutige Fehler werden bereinigt, echte Crashs bleiben.

Synthetische Reihen ohne Internet; zusätzlich Prüfungen mit den echten Kursen in cache/kurse
(werden übersprungen, wenn der Cache fehlt – er liegt nicht im Repo)."""
import os
import shutil
import tempfile
import unittest
from unittest import mock

import numpy as np

import hilfe
import daten
import empfehlung


_EINSTELLUNGEN = daten.pruef_einstellungen


def standard():
    """Einstellungen ohne profil.json (feste Werte aus daten.PRUEF_STANDARD)."""
    return _EINSTELLUNGEN({})


def reihe(n=300, seed=1, start="2020-01-01"):
    tage = hilfe.werktage(start, "2030-01-01")[: n + 1]
    return tage, hilfe.preise_aus_renditen(hilfe.zufalls_renditen(n, seed))


class TestAusreisser(unittest.TestCase):
    def test_isolierter_spike_wird_entfernt(self):
        tage, p = reihe()
        p = p.copy()
        p[100] *= 1.30                                     # ein Tag +30 %, am Folgetag wieder normal
        t2, p2, funde = daten.pruefe_reihe("X", tage, p, "aktien", standard())
        self.assertEqual(len(t2), len(tage) - 1)
        self.assertNotIn(tage[100], t2)
        self.assertEqual([(f["art"], f["aktion"], f["tag"]) for f in funde], [("spike", "entfernt", str(tage[100]))])
        np.testing.assert_allclose(p2, np.delete(p, 100))

    def test_spike_nach_unten_im_wechselkurs(self):
        tage, p = reihe()
        p = p * 0.001 + 1.2                               # ruhige Devisenreihe um 1,2
        p[50] *= 0.96                                      # −4 % und zurück
        t2, _, funde = daten.pruefe_reihe(daten.FX_TICKER, tage, p, "devisen", standard())
        self.assertNotIn(tage[50], t2)
        self.assertEqual(funde[0]["art"], "spike")

    def test_echter_crash_ohne_ruecksprung_bleibt(self):
        tage, p = reihe()
        r = np.diff(p) / p[:-1]
        r[99] = -0.35                                      # Absturz −35 % ...
        r[100] = 0.05                                      # ... danach nur +5 % (kein voller Rücksprung)
        p = hilfe.preise_aus_renditen(r)
        t2, p2, funde = daten.pruefe_reihe("X", tage, p, "aktien", standard())
        np.testing.assert_array_equal(t2, tage)
        np.testing.assert_allclose(p2, p)
        self.assertEqual([f["aktion"] for f in funde], ["behalten"])

    def test_krypto_absturz_mit_teilweiser_erholung_bleibt(self):
        # wie Bitcoin 12./13.03.2020: −37 %, dann +12 % (zu wenig Rücksprung, und unter der Krypto-Grenze)
        tage = hilfe.kalendertage("2020-01-01", "2020-12-31")
        r = hilfe.zufalls_renditen(len(tage) - 1, 3, sigma=0.03)
        r[70], r[71] = -0.37, 0.12
        p = hilfe.preise_aus_renditen(r)
        t2, p2, _ = daten.pruefe_reihe("BTCX", tage, p, "krypto", standard())
        np.testing.assert_array_equal(t2, tage)
        np.testing.assert_allclose(p2, p)

    def test_spike_mit_ruecksprung_bleibt_wenn_partner_mitgeht(self):
        # Sprung und Rücksprung, aber die Parallelreihe hat dasselbe gemacht -> echt (z. B. Markt-Panik)
        tage, p = reihe()
        _, q = reihe(seed=2)
        p, q = p.copy(), q.copy()
        p[100] *= 0.80
        q[100] *= 0.85
        t2, p2, funde = daten.pruefe_reihe("X", tage, p, "aktien", standard(), {"P": (tage, q)})
        np.testing.assert_array_equal(t2, tage)
        self.assertEqual(funde[0]["aktion"], "behalten (echt)")
        self.assertIn("P", funde[0]["grund"])

    def test_partner_mit_endenden_daten_zaehlt_nicht(self):
        # Partner-Daten hören vor dem Sprung auf (alter Cache): kein "Partner +0,0 %" aus fortgeschriebenen Kursen
        tage, p = reihe()
        _, q = reihe(seed=2)
        p = p.copy()
        p[100] *= 0.80
        t2, _, funde = daten.pruefe_reihe("X", tage, p, "immobilien", standard(), {"P": (tage[:90], q[:90])})
        self.assertEqual(funde[0]["aktion"], "entfernt")
        self.assertIn("kein Partner mit Daten", funde[0]["grund"])

    def test_ruecksprung_nach_langer_luecke_ist_kein_spike(self):
        # Sprung, dann 3 Wochen keine Kurse, dann zurück: das ist kein eindeutiger Ein-Tages-Fehler
        tage, p = reihe()
        p = p.copy()
        p[100] *= 1.30
        tage = np.r_[tage[:101], tage[101:] + np.timedelta64(21, "D")]
        t2, _, funde = daten.pruefe_reihe("X", tage, p, "aktien", standard())
        np.testing.assert_array_equal(t2, tage)
        self.assertNotIn("entfernt", [f["aktion"] for f in funde])

    def test_unsortierte_reihe_kommt_immer_sortiert_zurueck(self):
        tage, p = reihe()
        ordnung = np.arange(len(tage))
        ordnung[[5, 6]] = [6, 5]
        t2, p2, funde = daten.pruefe_reihe("X", tage[ordnung], p[ordnung], "aktien", standard())
        np.testing.assert_array_equal(t2, tage)
        np.testing.assert_allclose(p2, p)

    def test_ausnahme_in_profil_wird_nie_entfernt(self):
        tage, p = reihe()
        p = p.copy()
        p[100] *= 1.30
        e = standard()
        e["ausnahmen"] = [{"ticker": "X", "tag": str(tage[100]), "grund": "Test"}]
        t2, _, funde = daten.pruefe_reihe("X", tage, p, "aktien", e)
        np.testing.assert_array_equal(t2, tage)
        self.assertIn("Ausnahme", funde[0]["aktion"])

    def test_niveau_sprung_ohne_gegenstueck_wird_nur_gemeldet(self):
        tage, p = reihe()
        _, q = reihe(seed=2)
        p = p.copy()
        p[150:] *= 0.75                                    # bleibender Sprung −25 %, Partner ruhig
        t2, p2, funde = daten.pruefe_reihe("X", tage, p, "aktien", standard(), {"P": (tage, q)})
        np.testing.assert_array_equal(t2, tage)
        np.testing.assert_allclose(p2, p)
        self.assertEqual([(f["art"], f["aktion"]) for f in funde], [("niveau_sprung", "gemeldet")])


class TestFuellwerte(unittest.TestCase):
    def test_fuellwerte_am_anfang_werden_abgeschnitten(self):
        tage, p = reihe()
        p = p.copy()
        p[:9] = 16.99                                      # 9 gleiche Kurse am Anfang (wie IWDA.AS 2009)
        t2, p2, funde = daten.pruefe_reihe("X", tage, p, "aktien", standard())
        self.assertEqual(t2[0], tage[8])                   # der letzte Füllkurs bleibt als Startwert
        np.testing.assert_allclose(p2, p[8:])
        self.assertEqual(funde[0]["art"], "fuellwerte_anfang")

    def test_wenige_gleiche_kurse_am_anfang_bleiben(self):
        tage, p = reihe()
        p = p.copy()
        p[:4] = p[0]                                       # unter der Mindestzahl (5)
        t2, _, funde = daten.pruefe_reihe("X", tage, p, "aktien", standard())
        np.testing.assert_array_equal(t2, tage)
        self.assertEqual(funde, [])

    def test_ganz_konstante_reihe_bleibt(self):
        tage = hilfe.werktage("2024-01-01", "2024-03-01")
        p = np.full(len(tage), 42.0)
        t2, p2, _ = daten.pruefe_reihe("X", tage, p, "aktien", standard())
        np.testing.assert_array_equal(t2, tage)
        np.testing.assert_allclose(p2, p)

    def test_fuellwerte_in_der_mitte_nur_gemeldet(self):
        tage, p = reihe()
        p = p.copy()
        p[200:206] = p[200]
        t2, _, funde = daten.pruefe_reihe("X", tage, p, "aktien", standard())
        np.testing.assert_array_equal(t2, tage)
        self.assertEqual([(f["art"], f["aktion"]) for f in funde], [("fuellwerte_mitte", "gemeldet")])


class TestOhneAuffaelligkeiten(unittest.TestCase):
    def test_saubere_reihe_bleibt_unveraendert(self):
        tage, p = reihe(n=2000, seed=7)
        t2, p2, funde = daten.pruefe_reihe("X", tage, p, "aktien", standard())
        self.assertIs(t2, tage)
        self.assertIs(p2, p)
        self.assertEqual(funde, [])

    def test_ausgeschaltet_aendert_nichts(self):
        tage, p = reihe()
        p = p.copy()
        p[100] *= 1.30
        e = standard()
        e["aktiv"] = False
        t2, p2, funde = daten.pruefe_reihe("X", tage, p, "aktien", e)
        self.assertIs(t2, tage)
        self.assertEqual(funde, [])

    def test_doppelte_tage_letzter_wert_gilt(self):
        tage = np.array(["2024-01-02", "2024-01-03", "2024-01-03", "2024-01-04"], dtype="datetime64[D]")
        p = np.array([1.0, 2.0, 2.1, 2.2])
        t2, p2, funde = daten.pruefe_reihe("X", tage, p, "aktien", standard())
        self.assertEqual(len(t2), 3)
        np.testing.assert_allclose(p2, [1.0, 2.1, 2.2])
        self.assertEqual(funde[0]["art"], "doppelt")


class TestBestaetigteSpruenge(unittest.TestCase):
    def setUp(self):
        tage, p = reihe()
        self.tage, self.p = tage, p.copy()
        self.p[:120] *= 1.32                               # Kurse vor Tag 120 in falscher Einheit
        self.tag = str(tage[120])

    def einst(self, **eintrag):
        e = standard()
        e["bestaetigte_spruenge"] = [dict({"ticker": "X", "tag": self.tag, "beleg": "Test"}, **eintrag)]
        return e

    def test_anfang_abschneiden(self):
        t2, p2, funde = daten.pruefe_reihe("X", self.tage, self.p, "aktien", self.einst(aktion="anfang_abschneiden"))
        self.assertEqual(str(t2[0]), self.tag)
        self.assertEqual(len(t2), len(self.tage) - 120)
        self.assertTrue(funde[0]["aktion"].startswith("abgeschnitten"))

    def test_angleichen(self):
        t2, p2, funde = daten.pruefe_reihe("X", self.tage, self.p, "aktien", self.einst(aktion="angleichen", rendite=-0.01))
        np.testing.assert_array_equal(t2, self.tage)
        self.assertAlmostEqual(p2[120] / p2[119] - 1, -0.01)
        np.testing.assert_allclose(p2[120:], self.p[120:])            # ab dem Tag unverändert
        r_alt, r_neu = np.diff(self.p[:120]) / self.p[:119], np.diff(p2[:120]) / p2[:119]
        np.testing.assert_allclose(r_neu, r_alt)                      # davor nur skaliert
        self.assertTrue(funde[0]["aktion"].startswith("angeglichen"))

    def test_eintrag_mit_kaputtem_datum_wird_gemeldet(self):
        t2, _, funde = daten.pruefe_reihe("X", self.tage, self.p, "aktien",
                                          self.einst(tag="01.01.2020/20", aktion="anfang_abschneiden"))
        np.testing.assert_array_equal(t2, self.tage)
        self.assertTrue(any("ungültig" in f["grund"] and "Datum" in f["grund"] for f in funde), funde)

    def test_eintrag_mit_unbekannter_aktion_wird_gemeldet(self):
        t2, _, funde = daten.pruefe_reihe("X", self.tage, self.p, "aktien", self.einst(aktion="anfang_abschneide"))
        np.testing.assert_array_equal(t2, self.tage)
        self.assertTrue(any("unbekannte aktion" in f["grund"] for f in funde), funde)

    def test_eintrag_ohne_sprung_greift_nicht(self):
        tage, p = reihe()
        e = standard()
        e["bestaetigte_spruenge"] = [{"ticker": "X", "tag": str(tage[120]), "aktion": "anfang_abschneiden"}]
        t2, _, funde = daten.pruefe_reihe("X", tage, p, "aktien", e)
        np.testing.assert_array_equal(t2, tage)
        self.assertIn("greift nicht", funde[0]["grund"])


class TestLadenBleibtSynchron(unittest.TestCase):
    """lade_kurse_eur mit Temp-Cache: fx_tag / preise_fx_roh müssen nach dem Entfernen zu tage passen."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="rw_dp_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        kurs = os.path.join(self.tmp, "kurse")
        os.makedirs(kurs)
        uni = {"anlagen": [{"ticker": "USDX", "name": "Dollar", "klasse": "aktien"},
                           {"ticker": "EURX", "name": "Euro", "klasse": "aktien"}]}
        for ziel, wert in [("KURS_CACHE", kurs), ("lade_universum", lambda: uni),
                           ("pruef_einstellungen", lambda profil=None: standard())]:
            p = mock.patch.object(daten, ziel, wert)
            p.start()
            self.addCleanup(p.stop)
        self.tage = hilfe.werktage("2015-01-01", "2025-06-01")
        n = len(self.tage)
        fx = 1.1 * hilfe.preise_aus_renditen(hilfe.zufalls_renditen(n - 1, 11, mu=0, sigma=0.004), start=1.0)
        self.fx_spike, self.usd_spike = 1000, 1500
        fx[self.fx_spike] *= 1.15                          # Fantasiewert im Wechselkurs (wie Yahoo 08.12.2008)
        usd = hilfe.preise_aus_renditen(hilfe.zufalls_renditen(n - 1, 12))
        usd[self.usd_spike] *= 0.7                         # Ausreißer in der Dollar-Anlage
        eur = hilfe.preise_aus_renditen(hilfe.zufalls_renditen(n - 1, 13))
        for t, w, cur in [("EURUSD=X", fx, "USD"), ("USDX", usd, "USD"), ("EURX", eur, "EUR")]:
            daten.schreib_json(daten.cache_pfad(t), {"ticker": t, "waehrung": cur, "abgerufen": "2025-06-01",
                                                     "daten": [[str(d), float(v)] for d, v in zip(self.tage, w)]})

    def pruefe(self, k):
        self.assertEqual(len(k["tage"]), len(k["preise"]))
        self.assertEqual(len(k["fx_tag"]), len(k["tage"]))
        self.assertEqual(len(k["preise_fx_roh"]), len(k["tage"]))
        self.assertTrue(np.all(k["tage"][1:] > k["tage"][:-1]))
        self.assertTrue(np.all(k["fx_tag"] >= k["tage"]))
        self.assertNotIn(self.tage[self.usd_spike], k["tage"])
        self.assertNotIn(self.tage[self.fx_spike], k["fx_tag"])        # der kaputte Wechselkurs wird nie benutzt
        r = np.diff(k["preise"]) / k["preise"][:-1]
        self.assertLess(np.abs(r).max(), 0.10)                         # keine Scheinsprünge mehr in Euro

    def test_ganze_reihe(self):
        kurse, _ = daten.lade_kurse_eur(rueckblick_jahre=None)
        self.pruefe(kurse["USDX"])
        self.assertEqual(len(kurse["USDX"]["tage"]), len(self.tage) - 1)
        np.testing.assert_array_equal(kurse["EURX"]["tage"], self.tage)   # Euro-Reihe ohne Fund unverändert

    def test_mit_rueckblick(self):
        kurse, _ = daten.lade_kurse_eur(rueckblick_jahre=5)
        k = kurse["USDX"]
        self.assertEqual(len(k["fx_tag"]), len(k["tage"]))
        self.assertEqual(len(k["preise_fx_roh"]), len(k["tage"]))
        voll, _ = daten.lade_kurse_eur(rueckblick_jahre=None)
        sel = np.isin(voll["USDX"]["tage"], k["tage"])                    # gleiche Auswahl wie die volle Reihe
        np.testing.assert_array_equal(voll["USDX"]["fx_tag"][sel], k["fx_tag"])
        np.testing.assert_allclose(voll["USDX"]["preise_fx_roh"][sel], k["preise_fx_roh"])

    def test_teilmenge_gleich_wie_alle(self):
        alle, _ = daten.lade_kurse_eur(rueckblick_jahre=None)
        eine, _ = daten.lade_kurse_eur({"USDX"}, rueckblick_jahre=None)
        np.testing.assert_allclose(eine["USDX"]["preise"], alle["USDX"]["preise"])

    def test_bericht_datei_und_status(self):
        status = os.path.join(self.tmp, "status.json")
        with mock.patch.object(daten, "STATUS_DATEI", status), mock.patch.object(daten, "AUSGABE", self.tmp):
            kurz, funde = daten.datenpruefung_schreiben()
        self.assertEqual(kurz["bereinigt"], 2)
        self.assertEqual(kurz["bereinigt_ticker"], ["EURUSD=X", "USDX"])
        datei = daten.lies_json(os.path.join(self.tmp, "datenpruefung.json"))
        self.assertEqual(len(datei["funde"]), len(funde))
        self.assertEqual(set(datei["funde"][0]), {"ticker", "tag", "art", "wert", "aktion", "grund"})
        self.assertEqual(daten.lies_json(status)["datenpruefung"]["bereinigt"], 2)


class TestLuecken(unittest.TestCase):
    def test_luecke_der_ganzen_boerse_und_einer_reihe(self):
        tage = hilfe.werktage("2026-11-02", "2026-12-23")
        p = np.ones(len(tage))
        weg = np.isin(tage, np.array(["2026-12-18", "2026-12-21"], dtype="datetime64[D]"))
        einzel = tage != np.datetime64("2026-12-09")
        reihen = {"A.DE": (tage[~weg], p[~weg]), "B.DE": (tage[~weg & einzel], p[~weg & einzel]),
                  "C.DE": (tage[~weg], p[~weg]), "US1": (tage, p), "US2": (tage, p)}
        funde = daten.luecken_funde(reihen)
        gruppe = [f for f in funde if f["ticker"] == "alle .DE"]
        self.assertEqual([(f["tag"], f["wert"]) for f in gruppe], [("2026-12-18", 2.0)])
        self.assertIn(("B.DE", "2026-12-09"), [(f["ticker"], f["tag"]) for f in funde])
        self.assertTrue(all(f["aktion"] == "gemeldet" for f in funde))

    def test_feiertage_werden_nicht_gemeldet(self):
        tage = hilfe.werktage("2026-03-02", "2026-05-29")
        feiertage = np.array(["2026-04-03", "2026-04-06", "2026-05-01", "2026-05-25"], dtype="datetime64[D]")
        eu = tage[~np.isin(tage, feiertage)]
        reihen = {"A.DE": (eu, np.ones(len(eu))), "B.DE": (eu, np.ones(len(eu))), "US1": (tage, np.ones(len(tage)))}
        self.assertEqual(daten.luecken_funde(reihen), [])

    def test_ostern(self):
        self.assertEqual(str(daten._ostern(2026)), "2026-04-05")
        self.assertEqual(str(daten._ostern(2008)), "2008-03-23")


class TestDashboardZeile(unittest.TestCase):
    def test_hinweis_im_ausfall_bereich(self):
        status = {"datenpruefung": {"aktiv": True, "bereinigt": 11, "zu_pruefen": 5, "bereinigt_ticker": ["EURUSD=X", "VNA.DE"]}}
        html = empfehlung.ausfall_html(status, {"uebersprungen": []}, {"anlagen": {}}, [], 0.9)
        self.assertIn("Daten-Prüfung: 11 eindeutige Datenfehler", html)
        self.assertIn("EURUSD=X, VNA.DE", html)
        self.assertIn("Keine Ausfälle", html)
        self.assertNotIn("Daten-Prüfung", empfehlung.ausfall_html({}, {"uebersprungen": []}, {"anlagen": {}}, [], 0.9))


ECHT = os.path.isfile(daten.cache_pfad("EURUSD=X")) and os.path.isfile(daten.cache_pfad("BTC-USD"))


@unittest.skipUnless(ECHT, "echter Kurs-Cache fehlt (cache/kurse liegt nicht im Repo)")
class TestEchteDaten(unittest.TestCase):
    """Mit den echten Yahoo-Kursen: Crashs bleiben, entfernt wird nur Eindeutiges."""

    @classmethod
    def setUpClass(cls):
        cls.kurse, _ = daten.lade_kurse_eur(rueckblick_jahre=None)
        cls.funde = daten.datenpruefung()

    def rendite(self, t, tag):
        k = self.kurse[t]
        i = int(np.searchsorted(k["tage"], np.datetime64(tag)))
        self.assertEqual(str(k["tage"][i]), tag, f"{t}: Kurstag {tag} fehlt")
        return k["preise"][i] / k["preise"][i - 1] - 1

    def test_echte_crashs_bleiben(self):
        faelle = [("BTC-USD", "2020-03-12", -0.30), ("ETH-USD", "2020-03-12", -0.35),
                  ("SOL-USD", "2022-11-09", -0.35), ("SOL-USD", "2021-05-19", -0.30),
                  ("SPY", "2020-03-16", -0.09), ("URTH", "2020-03-16", -0.09), ("QQQ", "2020-03-16", -0.10),
                  ("EXS1.DE", "2020-03-12", -0.11), ("REET", "2020-03-16", -0.15), ("VNQ", "2008-12-01", -0.18)]
        for t, tag, grenze in faelle:
            if t in self.kurse:
                with self.subTest(t=t, tag=tag):
                    self.assertLess(self.rendite(t, tag), grenze)

    def test_corona_absturz_im_drawdown(self):
        import risiko
        for t in ("SPY", "IWDA.AS", "BTC-USD"):
            k = self.kurse.get(t)
            if k is None:
                continue
            m = (k["tage"] >= np.datetime64("2020-02-01")) & (k["tage"] <= np.datetime64("2020-04-30"))
            dd = risiko.max_drawdown(k["tage"][m], k["preise"][m])[0]
            self.assertLess(dd, -0.25, t)

    def test_entfernt_wird_nur_im_wechselkurs(self):
        entfernt = [f for f in self.funde if f["aktion"] == "entfernt"]
        self.assertTrue(all(f["ticker"] == daten.FX_TICKER for f in entfernt), entfernt)
        self.assertTrue(all(f["art"] == "spike" for f in entfernt))

    def test_dollar_anlagen_ohne_scheinsturz_2008(self):
        # vorher: TLT 05.12.2008 −16 %, 08.12.2008 +15 % in Euro (falscher EURUSD vom 08.12.2008)
        for t in ("TLT", "IEF", "AGG", "GLD"):
            with self.subTest(t=t):
                self.assertGreater(self.rendite(t, "2008-12-05"), -0.08)

    def test_fx_tag_synchron(self):
        for t, k in self.kurse.items():
            if "fx_tag" in k:
                with self.subTest(t=t):
                    self.assertEqual(len(k["fx_tag"]), len(k["tage"]))
                    self.assertEqual(len(k["preise_fx_roh"]), len(k["tage"]))


if __name__ == "__main__":
    unittest.main()
