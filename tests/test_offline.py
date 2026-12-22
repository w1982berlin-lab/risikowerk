"""Offline-Modus: ohne Internet sofort gespeicherte Kurse statt minutenlanger Wiederholungen."""
import os
import unittest
import urllib.error
import urllib.parse
from unittest import mock

import numpy as np

import hilfe  # noqa: F401  (Projektpfad)
import daten
from test_daten import MitTempCache as DatenTestBasis, yahoo_roh  # noqa: F401


class TestNetzSchalter(DatenTestBasis):

    def test_netz_weg_schaltet_sofort_offline_ohne_wiederholungen(self):
        aufrufe = []

        def urlopen(*a, **k):
            aufrufe.append(1)
            raise urllib.error.URLError("getaddrinfo failed")
        with mock.patch.object(daten.urllib.request, "urlopen", urlopen), \
                mock.patch.object(daten, "netz_pruefen", lambda *a, **k: False):
            with self.assertRaises(RuntimeError) as ctx:
                daten.hole_url("https://example.invalid/x")
        self.assertIn("offline", str(ctx.exception))
        self.assertEqual(len(aufrufe), 1, "kein zweiter Versuch, wenn das Netz ganz weg ist")
        self.assertTrue(daten.ist_offline())
        self.schlaf_mock.assert_not_called()

    def test_offline_weitere_abrufe_gehen_nicht_mehr_ins_netz(self):
        daten.setze_offline()
        with mock.patch.object(daten.urllib.request, "urlopen",
                               side_effect=AssertionError("darf nicht aufgerufen werden")):
            with self.assertRaises(RuntimeError):
                daten.hole_url("https://example.invalid/y")

    def test_server_problem_bei_vorhandenem_netz_wird_weiter_versucht(self):
        aufrufe = []

        def urlopen(*a, **k):
            aufrufe.append(1)
            raise urllib.error.URLError("timed out")
        with mock.patch.object(daten.urllib.request, "urlopen", urlopen), mock.patch("builtins.print"):
            with self.assertRaises(RuntimeError):
                daten.hole_url("https://example.invalid/z", versuche=3)
        self.assertEqual(len(aufrufe), 3)
        self.assertFalse(daten.ist_offline())

    def test_offline_lade_yahoo_nimmt_alten_cache_ohne_pause(self):
        t = hilfe.werktage("2024-01-01", "2024-04-01")
        self.schreibe_cache("AAA", t, np.linspace(10, 20, len(t)), abgerufen="2024-04-01")
        daten.setze_offline()
        e, info = daten.lade_yahoo("AAA")
        self.assertTrue(info.startswith("alt-cache"))
        self.assertIn("offline", info)
        self.assertEqual(len(e["daten"]), len(t))
        self.schlaf_mock.assert_not_called()


class TestMainOffline(DatenTestBasis):

    def setUp(self):
        super().setUp()
        self.uni = {"anlagen": [{"ticker": x, "name": x, "klasse": "aktien"} for x in ("AAA", "BBB", "CCC")]}
        for name, wert in [("lade_universum", lambda: self.uni), ("lade_coingecko", lambda: None)]:
            p = mock.patch.object(daten, name, wert)
            p.start()
            self.addCleanup(p.stop)
        t = hilfe.werktage("2024-01-01", "2024-04-01")
        for x in list(daten.HILFSREIHEN) + ["AAA", "BBB", "CCC"]:
            self.schreibe_cache(x, t, np.linspace(10, 20, len(t)), abgerufen="2024-04-01")
            # Zeitraum passend setzen, damit kein "Langzeit-Neuladen" ausgelöst wird
            e = daten.lies_json(daten.cache_pfad(x)); e["zeitraum"] = daten.ZEITRAUM
            daten.schreib_json(daten.cache_pfad(x), e)
        daten.schreib_json(daten.cache_pfad(daten.EURO_ZINS),
                           {"ticker": daten.EURO_ZINS, "abgerufen": "2024-04-01",
                            "daten": [["2024-01-31", 3.9], ["2024-02-29", 3.9]]})

    def test_main_ohne_internet_nutzt_speicher_und_meldet_offline(self):
        with mock.patch.object(daten, "netz_pruefen", lambda *a, **k: False), \
                mock.patch.object(daten.urllib.request, "urlopen",
                                  side_effect=AssertionError("offline: kein Netzaufruf erlaubt")), \
                mock.patch("builtins.print"):
            geladen, fehl = daten.main()
        self.assertEqual(fehl, [])
        self.assertEqual(set(geladen), set(daten.HILFSREIHEN) | {"AAA", "BBB", "CCC"})
        status = daten.lies_json(daten.STATUS_DATEI)
        self.assertTrue(status["offline"])
        self.assertEqual(len(status["alter_cache_genutzt"]), len(geladen) + 1)  # + Euro-Zins
        self.schlaf_mock.assert_not_called()


if __name__ == "__main__":
    unittest.main()
