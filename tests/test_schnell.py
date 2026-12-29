"""start.py --schnell: nur neu rechnen, KEIN Download und kein Verbindungstest. Komplett ohne Internet."""
import io
import socket
import sys
import unittest
from contextlib import redirect_stdout
from unittest import mock

import numpy as np

import hilfe
import daten
import start
from test_daten import MitTempCache


def kein_netz(*a, **k):
    raise AssertionError("--schnell darf nicht ins Internet")


class TestSchnell(MitTempCache):
    def setUp(self):
        super().setUp()
        self.uni = {"anlagen": [{"ticker": x, "name": x, "klasse": "aktien"} for x in ("AAA", "BBB", "CCC")]}
        for ziel, name, wert in [(daten, "lade_universum", lambda: self.uni),
                                 (daten.urllib.request, "urlopen", kein_netz),
                                 (socket, "create_connection", kein_netz),
                                 (daten, "netz_pruefen", kein_netz),
                                 (start, "FORTSCHRITT_DATEI", self.tmp + "/fortschritt.json"),
                                 (start.firmen, "ZAHLEN_DATEI", self.tmp + "/zahlen.json")]:  # echte ausgabe/ nicht überschreiben
            p = mock.patch.object(ziel, name, wert)
            p.start()
            self.addCleanup(p.stop)
        t = hilfe.werktage("2024-01-01", "2024-04-01")
        for x in list(daten.HILFSREIHEN) + ["AAA", "BBB", "CCC"]:
            self.schreibe_cache(x, t, np.linspace(10, 20, len(t)), abgerufen="2024-04-01")
        daten.schreib_json(daten.STATUS_DATEI, {"geladen": ["AAA"], "fehlgeschlagen": [], "offline": False})

    def test_kurse_aus_speicher_ohne_netz(self):
        aus = io.StringIO()
        with redirect_stdout(aus):
            vorhanden = start.kurse_aus_speicher()
        self.assertEqual(vorhanden, ["AAA", "BBB", "CCC"])
        self.assertTrue(daten.ist_offline(), "Offline-Schalter an: jeder Abruf bricht sofort ab")
        text = aus.getvalue()
        self.assertIn("KEIN Download", text)
        self.assertIn("geladen am 2024-04-01", text)
        status = daten.lies_json(daten.STATUS_DATEI)
        self.assertEqual(status["schnell"]["kurse_von"], "2024-04-01")
        self.assertEqual(status["geladen"], ["AAA"], "alter Status bleibt erhalten")
        with self.assertRaises(RuntimeError):                  # versehentlicher Abruf: sofort Fehler, kein Netz
            daten.hole_url("https://example.invalid/x")

    def test_verschiedene_tage_und_fehlende_kurse(self):
        t = hilfe.werktage("2024-01-01", "2024-03-01")
        self.schreibe_cache("BBB", t, np.linspace(10, 20, len(t)), abgerufen="2024-03-01")
        self.uni["anlagen"].append({"ticker": "DDD", "name": "DDD", "klasse": "aktien"})
        aus = io.StringIO()
        with redirect_stdout(aus):
            start.kurse_aus_speicher()
        self.assertIn("zwischen 2024-03-01 und 2024-04-01", aus.getvalue())
        self.assertIn("DDD", aus.getvalue())
        self.assertEqual(daten.lies_json(daten.STATUS_DATEI)["schnell"]["ohne_kurse"], ["DDD"])

    def test_zu_wenig_kurse_bricht_sauber_ab(self):
        self.uni["anlagen"] = [{"ticker": "XXX", "name": "XXX", "klasse": "aktien"}]
        with redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
            start.kurse_aus_speicher()

    def test_main_schnell_ruft_keinen_download(self):
        schritte = {n: mock.Mock() for n in ("risiko", "szenarien", "lernen", "bewertung", "backtest", "empfehlung", "laender",
                                             "investition", "lq", "zukunft", "firmen_zahlen", "firmen_seite", "ergebnis")}
        with mock.patch.object(sys, "argv", ["start.py", "--schnell", "--neu"]), \
                mock.patch.object(daten, "main", side_effect=AssertionError("daten.main darf nicht laufen")), \
                mock.patch.object(start.risiko, "main", schritte["risiko"]), \
                mock.patch.object(start.szenarien, "main", schritte["szenarien"]), \
                mock.patch.object(start.lernen, "falls_faellig", schritte["lernen"]), \
                mock.patch.object(start.bewertung, "main", schritte["bewertung"]), \
                mock.patch.object(start.backtest, "main", schritte["backtest"]), \
                mock.patch.object(start.empfehlung, "main", schritte["empfehlung"]), \
                mock.patch.object(start.laender, "main", schritte["laender"]), \
                mock.patch.object(start.bereich_investition, "main", schritte["investition"]), \
                mock.patch.object(start.bereich_lq, "main", schritte["lq"]), \
                mock.patch.object(start.bereich_zukunft, "main", schritte["zukunft"]), \
                mock.patch.object(start.firmen, "zahlen_laden", schritte["firmen_zahlen"]), \
                mock.patch.object(start.firmen_seite, "main", schritte["firmen_seite"]), \
                mock.patch.object(start.ergebnis, "main", schritte["ergebnis"]), \
                redirect_stdout(io.StringIO()) as aus:
            code = start.main()
        self.assertEqual(code, 0, aus.getvalue())
        schritte["firmen_zahlen"].assert_called_once_with(offline=True)   # Schnell-Modus: nur Speicher, Liste bleibt
        for name, m in schritte.items():
            self.assertEqual(m.call_count, 1, name)
        schritte["laender"].assert_called_once_with(["--offline"])   # Schnell-Modus: kein Download
        for n in ("investition", "lq", "zukunft"):
            schritte[n].assert_called_once_with(["--offline"])
        self.assertIn("es gilt --schnell", aus.getvalue())
        self.assertIn("Schnell-Modus", aus.getvalue())

    def test_laender_fehler_bricht_nicht_ab(self):
        """Länder-Radar ist freiwillig: auch SystemExit stoppt den Lauf nicht."""
        mocks = {n: mock.Mock() for n in ("risiko", "szenarien", "lernen", "bewertung", "backtest", "empfehlung",
                                          "investition", "lq", "zukunft", "firmen_zahlen", "firmen_seite", "ergebnis")}
        with mock.patch.object(sys, "argv", ["start.py", "--schnell"]), \
                mock.patch.object(start, "kurse_aus_speicher", mock.Mock()), \
                mock.patch.object(start.risiko, "main", mocks["risiko"]), \
                mock.patch.object(start.szenarien, "main", mocks["szenarien"]), \
                mock.patch.object(start.lernen, "falls_faellig", mocks["lernen"]), \
                mock.patch.object(start.bewertung, "main", mocks["bewertung"]), \
                mock.patch.object(start.backtest, "main", mocks["backtest"]), \
                mock.patch.object(start.empfehlung, "main", mocks["empfehlung"]), \
                mock.patch.object(start.laender, "main", side_effect=SystemExit("keine Karte")), \
                mock.patch.object(start.bereich_investition, "main", mocks["investition"]), \
                mock.patch.object(start.bereich_lq, "main", mocks["lq"]), \
                mock.patch.object(start.bereich_zukunft, "main", mocks["zukunft"]), \
                mock.patch.object(start.firmen, "zahlen_laden", mocks["firmen_zahlen"]), \
                mock.patch.object(start.firmen_seite, "main", mocks["firmen_seite"]), \
                mock.patch.object(start.ergebnis, "main", mocks["ergebnis"]), \
                redirect_stdout(io.StringIO()) as aus:
            code = start.main()
        self.assertEqual(code, 0, aus.getvalue())
        self.assertIn("'Länder-Radar' wird übersprungen", aus.getvalue())

    def test_bericht_nennt_schnell_modus(self):
        import empfehlung
        band = empfehlung.offline_banner({"offline": True, "schnell": {"kurse_von": "2024-04-01", "kurse_bis": "2024-04-01"}})
        self.assertIn("SCHNELL-MODUS", band)
        self.assertIn("01.04.2024", band)
        self.assertNotIn("OFFLINE", band)
        self.assertIn("OFFLINE", empfehlung.offline_banner({"offline": True}))
        self.assertEqual(empfehlung.offline_banner({"offline": False}), "")


if __name__ == "__main__":
    unittest.main()
