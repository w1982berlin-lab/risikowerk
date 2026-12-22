"""daten.py – Cache, Yahoo-Auswertung, Euro-Umrechnung, Ausfälle. Komplett ohne Internet."""
import datetime as dt
import io
import os
import shutil
import tempfile
import unittest
import urllib.error
import urllib.parse
from unittest import mock

import numpy as np

import hilfe
import daten


def yahoo_roh(tage, preise, waehrung="USD", adj=True, offset=0):
    """Baut eine Antwort im Format der Yahoo-Chart-API."""
    ts = [int(dt.datetime.fromisoformat(str(d)).replace(tzinfo=dt.timezone.utc).timestamp()) + 14 * 3600
          for d in tage]
    ind = {"quote": [{"close": list(preise)}]}
    if adj:
        ind["adjclose"] = [{"adjclose": list(preise)}]
    return {"chart": {"result": [{"meta": {"currency": waehrung, "shortName": "Test", "gmtoffset": offset},
                                  "timestamp": ts, "indicators": ind}], "error": None}}


def cache_eintrag(ticker, tage, preise, waehrung, abgerufen):
    return {"ticker": ticker, "waehrung": waehrung, "abgerufen": abgerufen, "quelle": "Test",
            "daten": [[str(d), float(p)] for d, p in zip(tage, preise)]}


class MitTempCache(unittest.TestCase):
    """Alle Pfade in daten.py zeigen auf einen Temp-Ordner; Pausen und Internet sind abgeschaltet."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="rw_test_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        kurs = os.path.join(self.tmp, "kurse")
        os.makedirs(kurs)
        for name, wert in [("CACHE", self.tmp), ("KURS_CACHE", kurs),
                           ("STATUS_DATEI", os.path.join(self.tmp, "status.json")),
                           ("PAUSE_SEK", 0)]:
            p = mock.patch.object(daten, name, wert)
            p.start()
            self.addCleanup(p.stop)
        self.schlaf = mock.patch.object(daten.time, "sleep")
        self.schlaf_mock = self.schlaf.start()
        self.addCleanup(self.schlaf.stop)

        # Netz-Schalter: Tests prüfen nie das echte Internet; Zustand vor/nach jedem Test zurücksetzen
        p = mock.patch.object(daten, "netz_pruefen", lambda *a, **k: True)
        p.start()
        self.addCleanup(p.stop)
        daten.setze_offline(False)
        self.addCleanup(daten.setze_offline, False)

        def kein_netz(*a, **k):
            raise AssertionError("Test darf nicht ins Internet")
        p = mock.patch.object(daten.urllib.request, "urlopen", kein_netz)
        p.start()
        self.addCleanup(p.stop)

    def schreibe_cache(self, ticker, tage, preise, waehrung="USD", abgerufen=None):
        daten.schreib_json(daten.cache_pfad(ticker),
                           cache_eintrag(ticker, tage, preise, waehrung, abgerufen or daten.heute()))


class TestHilfen(MitTempCache):
    def test_json_lesen_schreiben(self):
        pfad = os.path.join(self.tmp, "a", "b.json")
        daten.schreib_json(pfad, {"ä": [1, 2]})
        self.assertEqual(daten.lies_json(pfad), {"ä": [1, 2]})
        self.assertFalse(os.path.exists(pfad + ".tmp"))

    def test_json_kaputt_oder_fehlt(self):
        pfad = os.path.join(self.tmp, "kaputt.json")
        with open(pfad, "w", encoding="utf-8") as f:
            f.write("{nicht json")
        self.assertEqual(daten.lies_json(pfad, "std"), "std")
        self.assertIsNone(daten.lies_json(os.path.join(self.tmp, "fehlt.json")))

    def test_cache_pfad_sicher(self):
        for t in ("^IRX", "EURUSD=X", "../../boese", "a/b\\c"):
            p = daten.cache_pfad(t)
            self.assertEqual(os.path.dirname(p), daten.KURS_CACHE, t)
        self.assertTrue(daten.cache_pfad("^IRX").endswith("_IRX.json"))

    def test_kurs_am_wochenende_und_davor(self):
        t = np.array(["2024-01-05", "2024-01-08"], dtype="datetime64[D]")    # Fr, Mo
        w = np.array([1.1, 1.2])
        ziel = np.array(["2024-01-04", "2024-01-05", "2024-01-06", "2024-01-07", "2024-01-08", "2024-01-09"],
                        dtype="datetime64[D]")
        out = daten.kurs_am(t, w, ziel)
        self.assertTrue(np.isnan(out[0]))
        np.testing.assert_allclose(out[1:], [1.1, 1.1, 1.1, 1.2, 1.2])


class TestHoleUrl(MitTempCache):
    def test_404_sofort_abbrechen(self):
        aufrufe = []
        fehler = urllib.error.HTTPError("u", 404, "Not Found", {}, io.BytesIO(b""))
        self.addCleanup(fehler.close)

        def urlopen(*a, **k):
            aufrufe.append(1)
            raise fehler
        with mock.patch.object(daten.urllib.request, "urlopen", urlopen):
            with self.assertRaisesRegex(RuntimeError, "HTTP 404"):
                daten.hole_url("https://example.invalid/x")
        self.assertEqual(len(aufrufe), 1)
        self.schlaf_mock.assert_not_called()

    def test_netzfehler_mehrere_versuche(self):
        aufrufe = []

        def urlopen(*a, **k):
            aufrufe.append(1)
            raise urllib.error.URLError("offline")
        with mock.patch.object(daten.urllib.request, "urlopen", urlopen), mock.patch("builtins.print"):
            with self.assertRaisesRegex(RuntimeError, "offline"):
                daten.hole_url("https://example.invalid/x", versuche=3)
        self.assertEqual(len(aufrufe), 3)
        self.assertEqual(self.schlaf_mock.call_count, 2)        # keine Pause nach dem letzten


class TestYahooAuswerten(unittest.TestCase):
    def test_gueltig(self):
        t = hilfe.werktage("2024-01-01", "2024-03-01")
        p = np.linspace(100, 120, len(t))
        e = daten.yahoo_auswerten(yahoo_roh(t, p), "TEST")
        self.assertEqual(e["waehrung"], "USD")
        self.assertEqual(len(e["daten"]), len(t))
        self.assertEqual(e["daten"][0], (str(t[0]), 100.0))
        self.assertIn("adjclose", e["quelle"])

    def test_devisen_sommerzeit_kein_tag_zu_frueh(self):
        """EURUSD=X: Sommerkurse sind auf 23:00 UTC am Vortag gestempelt, gmtoffset (Winter) = 0."""
        t = hilfe.werktage("2024-06-03", "2024-08-30")          # nur Mo–Fr, Sommerzeit
        ts = [int(dt.datetime.fromisoformat(str(d)).replace(tzinfo=dt.timezone.utc).timestamp()) - 3600
              for d in t]                                       # 00:00 London (BST) = 23:00 UTC Vortag
        roh = {"chart": {"result": [{"meta": {"currency": "USD", "gmtoffset": 0}, "timestamp": ts,
                                     "indicators": {"quote": [{"close": [1.1] * len(t)}]}}], "error": None}}
        e = daten.yahoo_auswerten(roh, "EURUSD=X")
        self.assertEqual([d for d, _ in e["daten"]], [str(d) for d in t])
        # US-Börse: Sitzungsbeginn 13:30 UTC, gmtoffset -4 h -> derselbe Tag
        roh2 = yahoo_roh(t, np.ones(len(t)), offset=-4 * 3600)
        self.assertEqual([d for d, _ in daten.yahoo_auswerten(roh2, "SPY")["daten"]], [str(d) for d in t])

    def test_spaet_abends_kein_datum_von_morgen(self):
        """Fund Code-Prüfung 2: Krypto heute 21:30 UTC + 3 h Puffer wäre sonst 'morgen'."""
        t = hilfe.werktage("2024-01-01", "2024-03-01")
        roh = yahoo_roh(t, np.linspace(1, 2, len(t)))
        letzter = int(dt.datetime(2024, 2, 29, 21, 30, tzinfo=dt.timezone.utc).timestamp())
        roh["chart"]["result"][0]["timestamp"][-1] = letzter        # laufender Tag, später Stempel
        with mock.patch.object(daten, "heute", return_value="2024-02-29"):
            e = daten.yahoo_auswerten(roh, "BTC-USD")
        self.assertEqual(e["daten"][-1][0], "2024-02-29")
        self.assertTrue(all(d <= "2024-02-29" for d, _ in e["daten"]))

    def test_ungueltige_kurse_werden_entfernt(self):
        t = hilfe.werktage("2024-01-01", "2024-03-01")
        p = list(np.linspace(100, 120, len(t)))
        p[3], p[4], p[5] = None, -1.0, float("nan")
        e = daten.yahoo_auswerten(yahoo_roh(t, p), "TEST")
        self.assertEqual(len(e["daten"]), len(t) - 3)
        self.assertTrue(all(x > 0 for _, x in e["daten"]))
        tage = [d for d, _ in e["daten"]]
        self.assertEqual(tage, sorted(tage))

    def test_ohne_adjclose_close(self):
        t = hilfe.werktage("2024-01-01", "2024-03-01")
        e = daten.yahoo_auswerten(yahoo_roh(t, np.full(len(t), 5.0), adj=False), "TEST")
        self.assertIn("(close)", e["quelle"])

    def test_zu_wenige_und_fehler(self):
        t = hilfe.werktage("2024-01-01", "2024-01-20")
        with self.assertRaisesRegex(RuntimeError, "zu wenige"):
            daten.yahoo_auswerten(yahoo_roh(t, np.ones(len(t))), "T")
        with self.assertRaisesRegex(RuntimeError, "No data found"):
            daten.yahoo_auswerten({"chart": {"result": None, "error": {"description": "No data found"}}}, "T")
        for roh in (None, {}, {"chart": {}}):
            with self.assertRaises(RuntimeError):
                daten.yahoo_auswerten(roh, "T")


class TestCacheLogik(MitTempCache):
    def setUp(self):
        super().setUp()
        self.t = hilfe.werktage("2024-01-01", "2024-04-01")
        self.p = np.linspace(100, 110, len(self.t))
        self.abrufe = []

        def hole(url, versuche=daten.VERSUCHE):
            self.abrufe.append(url)
            return yahoo_roh(self.t, self.p * 2)
        p = mock.patch.object(daten, "hole_url", hole)
        p.start()
        self.addCleanup(p.stop)

    def test_frischer_cache_ohne_abruf(self):
        self.schreibe_cache("AAA", self.t, self.p)
        e, info = daten.lade_yahoo("AAA")
        self.assertEqual(info, "cache")
        self.assertEqual(self.abrufe, [])
        self.assertEqual(e["daten"][0][1], 100.0)

    def test_alter_cache_wird_erneuert(self):
        self.schreibe_cache("AAA", self.t, self.p, abgerufen="2000-01-01")
        e, info = daten.lade_yahoo("AAA")
        self.assertEqual(info, "neu")
        self.assertEqual(len(self.abrufe), 1)
        gespeichert = daten.lies_json(daten.cache_pfad("AAA"))
        self.assertEqual(gespeichert["abgerufen"], daten.heute())
        self.assertEqual(gespeichert["daten"][0][1], 200.0)

    def test_erzwingen_trotz_frischem_cache(self):
        self.schreibe_cache("AAA", self.t, self.p)
        _, info = daten.lade_yahoo("AAA", erzwingen=True)
        self.assertEqual(info, "neu")

    def test_abruf_scheitert_alter_cache_wird_genutzt(self):
        self.schreibe_cache("AAA", self.t, self.p, abgerufen="2000-01-01")
        with mock.patch.object(daten, "hole_url", side_effect=RuntimeError("HTTP 500")):
            e, info = daten.lade_yahoo("AAA")
        self.assertTrue(info.startswith("alt-cache"))
        self.assertIn("HTTP 500", info)
        self.assertEqual(e["abgerufen"], "2000-01-01")

    def test_abruf_scheitert_ohne_cache_fehler(self):
        with mock.patch.object(daten, "hole_url", side_effect=RuntimeError("HTTP 404")):
            with self.assertRaises(RuntimeError):
                daten.lade_yahoo("NEU")


class TestEuroUmrechnung(MitTempCache):
    def setUp(self):
        super().setUp()
        self.uni = {"anlagen": [{"ticker": "USDX", "name": "Dollar-Aktie", "klasse": "aktien"},
                                {"ticker": "BTCX", "name": "Krypto", "klasse": "krypto"},
                                {"ticker": "EURX", "name": "Euro-ETF", "klasse": "aktien"},
                                {"ticker": "GBPX", "name": "Pfund", "klasse": "aktien"},
                                {"ticker": "FEHLT", "name": "ohne Daten", "klasse": "gold"}]}
        p = mock.patch.object(daten, "lade_universum", lambda: self.uni)
        p.start()
        self.addCleanup(p.stop)
        # Wechselkurs nur an Werktagen ab 03.01.2024: 1 € = 1,25 $, ab 15.01. 1 € = 1,10 $
        self.fx_t = hilfe.werktage("2024-01-03", "2024-02-01")
        self.fx_w = np.where(self.fx_t >= np.datetime64("2024-01-15"), 1.10, 1.25)
        self.schreibe_cache("EURUSD=X", self.fx_t, self.fx_w, "USD")
        self.kal = hilfe.kalendertage("2024-01-01", "2024-02-01")
        self.wt = hilfe.werktage("2024-01-01", "2024-02-01")
        self.schreibe_cache("USDX", self.wt, np.full(len(self.wt), 110.0), "USD")
        self.schreibe_cache("BTCX", self.kal, np.full(len(self.kal), 55000.0), "USD")
        self.schreibe_cache("EURX", self.wt, np.full(len(self.wt), 42.0), "EUR")
        self.schreibe_cache("GBPX", self.wt, np.full(len(self.wt), 7.0), "GBP")

    def test_umrechnung_und_uebersprungene(self):
        kurse, ueb = daten.lade_kurse_eur()
        self.assertEqual(set(kurse), {"USDX", "BTCX", "EURX"})
        gruende = {u["ticker"]: u["grund"] for u in ueb}
        self.assertIn("GBP", gruende["GBPX"])
        self.assertIn("keine Kursdaten", gruende["FEHLT"])

        u = kurse["USDX"]
        self.assertEqual(u["waehrung_original"], "USD")
        self.assertEqual(str(u["tage"][0]), "2024-01-03")          # vor erstem Wechselkurs weg
        # Abendkurs: der neue Kurs vom Mo 15.01. früh gilt schon für den Abend von Fr 12.01.
        vorher = u["tage"] < np.datetime64("2024-01-12")
        np.testing.assert_allclose(u["preise"][vorher], 110 / 1.25)
        np.testing.assert_allclose(u["preise"][~vorher], 110 / 1.10)

        e = kurse["EURX"]
        self.assertEqual(len(e["tage"]), len(self.wt))
        np.testing.assert_allclose(e["preise"], 42.0)

    def test_krypto_wochenende_nutzt_freitagskurs(self):
        kurse, _ = daten.lade_kurse_eur()
        b = kurse["BTCX"]
        self.assertIn(np.datetime64("2024-01-13"), b["tage"])      # Samstag bleibt drin
        i_sa = int(np.where(b["tage"] == np.datetime64("2024-01-13"))[0][0])
        i_so = int(np.where(b["tage"] == np.datetime64("2024-01-14"))[0][0])
        self.assertAlmostEqual(b["preise"][i_sa - 2], 55000 / 1.25)   # Do 11.01. abends
        self.assertAlmostEqual(b["preise"][i_sa], 55000 / 1.10)       # Freitag-Abendkurs (= Mo früh)
        self.assertAlmostEqual(b["preise"][i_so], 55000 / 1.10)
        self.assertAlmostEqual(b["preise"][i_so + 1], 55000 / 1.10)
        self.assertTrue(np.all(np.isfinite(b["preise"])))

    def test_nur_ticker_filter(self):
        kurse, ueb = daten.lade_kurse_eur({"EURX"})
        self.assertEqual(list(kurse), ["EURX"])
        self.assertEqual(ueb, [])

    def test_ohne_wechselkurs_dollar_anlagen_uebersprungen(self):
        os.remove(daten.cache_pfad("EURUSD=X"))
        kurse, ueb = daten.lade_kurse_eur()
        self.assertEqual(set(kurse), {"EURX"})
        gruende = {u["ticker"]: u["grund"] for u in ueb}
        self.assertIn("Wechselkurs", gruende["USDX"])
        self.assertIn("Wechselkurs", gruende["BTCX"])

    def test_dollar_kurse_kennen_herkunft_des_wechselkurses(self):
        kurse, _ = daten.lade_kurse_eur()
        u = kurse["USDX"]
        fr = int(np.where(u["tage"] == np.datetime64("2024-01-12"))[0][0])
        self.assertEqual(str(u["fx_tag"][fr]), "2024-01-15")             # Freitag-Abend = Mo früh
        self.assertAlmostEqual(u["preise"][fr], 110 / 1.10)
        self.assertAlmostEqual(u["preise_fx_roh"][fr], 110 / 1.25)       # mit dem Fr-Kurs selbst
        do = fr - 1
        self.assertEqual(str(u["fx_tag"][do]), "2024-01-12")
        self.assertEqual(len(u["fx_tag"]), len(u["tage"]))
        self.assertNotIn("fx_tag", kurse["EURX"])

    def test_devisen_abend(self):
        t = np.array(["2024-01-11", "2024-01-12", "2024-01-15", "2024-01-30", "2024-01-31"], dtype="datetime64[D]")
        w = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
        # Do <- Fr, Fr <- Mo (3 Tage), Mo bleibt (Lücke 15 Tage), 30. <- 31., letzter Tag bleibt
        np.testing.assert_allclose(daten.devisen_abend(t, w), [2.0, 3.0, 3.0, 5.0, 5.0])
        np.testing.assert_allclose(daten.devisen_abend(t[:1], w[:1]), [1.0])

    def test_lade_reihe(self):
        t, w = daten.lade_reihe("EURUSD=X")
        self.assertEqual(len(t), len(self.fx_t))
        self.assertIsNone(daten.lade_reihe("GIBTSNICHT"))


EZB_CSV = ("KEY,FREQ,TIME_PERIOD,OBS_VALUE\n"
           + "".join(f"FM.M,M,2023-{m:02d},{m / 10}\n" for m in range(1, 13))
           + "FM.M,M,2024-01,\n"                       # leerer Wert -> übersprungen
           + "FM.M,M,kaputt,1.0\n"
           + "".join(f"FM.M,M,2024-{m:02d},-0.5\n" for m in range(2, 13))
           + "FM.M,M,2025-01,-0.4\n")


class TestEuroZins(MitTempCache):
    def test_auswerten_datum_am_monatsende(self):
        r = daten.ezb_auswerten(EZB_CSV)
        self.assertEqual(r[0], ("2023-01-31", 0.1))
        self.assertEqual(r[1][0], "2023-02-28")
        self.assertEqual(r[12], ("2024-02-29", -0.5))            # Schaltjahr, negativer Zins erlaubt
        self.assertNotIn("2024-01-31", dict(r))
        self.assertEqual(len(r), 24)
        self.assertEqual(r[-1], ("2025-01-31", -0.4))

    def test_zu_wenige_werte(self):
        with self.assertRaises(RuntimeError):
            daten.ezb_auswerten("TIME_PERIOD,OBS_VALUE\n2024-01,3.0\n")

    def test_laden_cache_und_ausfall(self):
        with mock.patch.object(daten, "hole_url", lambda url, versuche=3, als_text=False: EZB_CSV):
            e, info = daten.lade_ezb_zins()
        self.assertEqual(info, "neu")
        self.assertEqual(daten.lade_reihe(daten.EURO_ZINS)[1][0], 0.1)
        e, info = daten.lade_ezb_zins()                         # gleicher Tag -> Cache, kein Abruf
        self.assertEqual(info, "cache")
        alt = daten.lies_json(daten.cache_pfad(daten.EURO_ZINS))
        alt["abgerufen"] = "2000-01-01"
        daten.schreib_json(daten.cache_pfad(daten.EURO_ZINS), alt)
        with mock.patch.object(daten, "hole_url", side_effect=RuntimeError("HTTP 503")):
            e, info = daten.lade_ezb_zins()
        self.assertTrue(info.startswith("alt-cache"))
        os.remove(daten.cache_pfad(daten.EURO_ZINS))
        with mock.patch.object(daten, "hole_url", side_effect=RuntimeError("HTTP 503")):
            with self.assertRaises(RuntimeError):
                daten.lade_ezb_zins()


class TestKuerzen(unittest.TestCase):
    def test_bis_und_jahre(self):
        t = hilfe.kalendertage("2010-01-01", "2021-01-01")
        p = np.arange(len(t), dtype=float)
        t2, p2 = daten.kuerzen(t, p, "2020-06-30", 10)
        self.assertEqual(str(t2[-1]), "2020-06-30")
        self.assertEqual(str(t2[0]), str(np.datetime64("2020-06-30") - np.timedelta64(3652, "D")))
        t3, _ = daten.kuerzen(t, p, "2015-01-01")
        self.assertEqual(str(t3[0]), "2010-01-01")
        self.assertEqual(str(t3[-1]), "2015-01-01")


class TestMainMitAusfall(MitTempCache):
    """Ein Ticker scheitert -> wird übersprungen und protokolliert, kein Absturz."""

    def setUp(self):
        super().setUp()
        uni = {"anlagen": [{"ticker": t, "name": t, "klasse": "aktien"} for t in ("AAA", "BBB", "CCC", "KAPUTT")]}
        ezb = {"daten": [["2024-01-31", 3.9]], "abgerufen": daten.heute()}
        for name, wert in [("lade_universum", lambda: uni), ("lade_coingecko", lambda: None),
                           ("lade_ezb_zins", lambda erzwingen=False: (ezb, "cache"))]:
            p = mock.patch.object(daten, name, wert)
            p.start()
            self.addCleanup(p.stop)
        t = hilfe.werktage("2024-01-01", "2024-04-01")

        def hole(url, versuche=daten.VERSUCHE):
            ticker = urllib.parse.unquote(url.split("/chart/")[1].split("?")[0])
            if ticker == "KAPUTT":
                raise RuntimeError("HTTP 404")
            return yahoo_roh(t, np.linspace(10, 20, len(t)))
        p = mock.patch.object(daten, "hole_url", hole)
        p.start()
        self.addCleanup(p.stop)

    def test_ausfall_wird_uebersprungen(self):
        with mock.patch("builtins.print"):
            geladen, fehl = daten.main()
        self.assertEqual([f["ticker"] for f in fehl], ["KAPUTT"])
        self.assertIn("404", fehl[0]["grund"])
        self.assertEqual(set(geladen), set(daten.HILFSREIHEN) | {"AAA", "BBB", "CCC"})
        status = daten.lies_json(daten.STATUS_DATEI)
        self.assertEqual(status["fehlgeschlagen"][0]["ticker"], "KAPUTT")
        self.assertTrue(os.path.exists(daten.cache_pfad("^IRX")))

    def test_zu_wenige_kurse_bricht_sauber_ab(self):
        with mock.patch.object(daten, "hole_url", side_effect=RuntimeError("offline")), \
                mock.patch("builtins.print"):
            with self.assertRaises(SystemExit):
                daten.main()


if __name__ == "__main__":
    unittest.main()
