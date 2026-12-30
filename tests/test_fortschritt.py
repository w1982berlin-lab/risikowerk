"""start.py schreibt ausgabe/fortschritt.json für die Agenten-Zentrale (Fortschrittsbalken).
Alle Schritte sind Mocks – kein Internet, keine echte Rechnung."""
import io
import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

import hilfe  # noqa: F401  (Pfad zum Projektordner)
import daten
import start
from test_daten import MitTempCache

NAMEN = ["Kurse aus Speicher", "Kennzahlen", "Szenarien", "Recherche prüfen", "Lern-Abteilung",
         "Bewertung", "Prüf-Abteilung", "Empfehlungen", "Länder-Radar", "Investition 23", "Lebensqualität 23",
         "Zukunft 23", "Firmen-Zahlen", "Firmen-Radar", "Personen-Radar", "Familien-Radar", "Leben 1950–2033", "Länger leben", "Ergebnisse"]


class TestFortschritt(MitTempCache):
    def setUp(self):
        super().setUp()
        self.datei = os.path.join(self.tmp, "fortschritt.json")
        p = mock.patch.object(start, "FORTSCHRITT_DATEI", self.datei)
        p.start()
        self.addCleanup(p.stop)
        # start.main löscht bei kaputter Prüf-Abteilung backtest.DATEI – nie die echte ausgabe/pruefung.json
        self.pruefung = os.path.join(self.tmp, "pruefung.json")
        q = mock.patch.object(start.backtest, "DATEI", self.pruefung)
        q.start()
        self.addCleanup(q.stop)
        # Firmen-Zahlen liest/schreibt firmen/zahlen.json – im Test nur ein Temp-Pfad
        z = mock.patch.object(start.firmen, "ZAHLEN_DATEI", os.path.join(self.tmp, "zahlen.json"))
        z.start()
        self.addCleanup(z.stop)

    def lauf(self, argv=("start.py", "--schnell"), **ueber):
        """start.main mit Mocks; ueber = {mock-name: side_effect}. Liefert (code, ausgabe, json)."""
        m = {n: mock.Mock(side_effect=ueber.get(n)) for n in
             ("laden", "risiko", "szenarien", "lernen", "bewertung", "backtest", "empfehlung", "laender",
              "investition", "lq", "zukunft", "firmen_zahlen", "firmen_seite", "personen_seite", "familien_seite", "leben", "laenger", "ergebnis")}
        self.mocks = m
        for modul in (start.leben, start.laenger):          # Python erlaubt höchstens 20 Blöcke in einem „with“
            p = mock.patch.object(modul, "main", m[modul.__name__])
            p.start()
            self.addCleanup(p.stop)
        with mock.patch.object(sys, "argv", list(argv)), \
                mock.patch.object(start, "kurse_aus_speicher", m["laden"]), \
                mock.patch.object(start.daten, "main", m["laden"]), \
                mock.patch.object(start.risiko, "main", m["risiko"]), \
                mock.patch.object(start.szenarien, "main", m["szenarien"]), \
                mock.patch.object(start.lernen, "falls_faellig", m["lernen"]), \
                mock.patch.object(start.bewertung, "main", m["bewertung"]), \
                mock.patch.object(start.backtest, "main", m["backtest"]), \
                mock.patch.object(start.empfehlung, "main", m["empfehlung"]), \
                mock.patch.object(start.laender, "main", m["laender"]), \
                mock.patch.object(start.bereich_investition, "main", m["investition"]), \
                mock.patch.object(start.bereich_lq, "main", m["lq"]), \
                mock.patch.object(start.bereich_zukunft, "main", m["zukunft"]), \
                mock.patch.object(start.firmen, "zahlen_laden", m["firmen_zahlen"]), \
                mock.patch.object(start.firmen_seite, "main", m["firmen_seite"]), \
                mock.patch.object(start.personen_seite, "main", m["personen_seite"]), \
                mock.patch.object(start.familien_seite, "main", m["familien_seite"]), \
                mock.patch.object(start.ergebnis, "main", m["ergebnis"]), \
                redirect_stdout(io.StringIO()) as aus, redirect_stderr(io.StringIO()):
            code = start.main()
        return code, aus.getvalue(), daten.lies_json(self.datei)

    def status(self, fs):
        return {s["name"]: s["status"] for s in fs["schritte"]}

    def test_alles_ok_datei_wird_geschrieben(self):
        code, aus, fs = self.lauf()
        self.assertEqual(code, 0, aus)
        self.assertIsNotNone(fs, "fortschritt.json fehlt")
        self.assertEqual([s["name"] for s in fs["schritte"]], NAMEN, "Namen kommen aus der Liste in start.main")
        self.assertEqual([s["nr"] for s in fs["schritte"]], list(range(1, len(NAMEN) + 1)))
        self.assertEqual(set(self.status(fs).values()), {"fertig"})
        self.assertTrue(fs["fertig"])
        self.assertEqual(fs["ergebnis"], "ok")
        self.assertEqual(fs["modus"], "schnell")
        self.assertIsNone(fs["aktuell"])
        self.assertIsInstance(fs["gesamt_s"], float)
        self.assertTrue(fs["start"] and fs["ende"])
        for s in fs["schritte"]:
            self.assertIsInstance(s["dauer_s"], float, s["name"])
            self.assertTrue(s["start"] and s["ende"], s["name"])
        self.assertFalse(os.path.exists(self.datei + ".tmp"), "atomar: keine Reste")

    def test_konsole_zeigt_dieselbe_nummer_wie_die_zentrale(self):
        code, aus, fs = self.lauf()
        self.assertEqual(code, 0, aus)
        for s in fs["schritte"]:
            self.assertIn(f"[{s['nr']}/{len(fs['schritte'])}] ", aus, s["name"])
        self.assertNotIn("/7]", aus, "alte feste Nummern aus den Modulen")

    def test_normaler_modus_heisst_kurse_laden(self):
        code, aus, fs = self.lauf(argv=("start.py",))
        self.assertEqual(code, 0, aus)
        self.assertEqual(fs["modus"], "normal")
        self.assertEqual(fs["schritte"][0]["name"], "Kurse laden")

    def test_waehrend_des_laufs_steht_laeuft_drin(self):
        gesehen = {}

        def bewertung_schaut_nach():
            fs = daten.lies_json(self.datei)
            gesehen.update(status=self.status(fs), aktuell=fs["aktuell"], fertig=fs["fertig"])

        code, aus, fs = self.lauf(bewertung=bewertung_schaut_nach)
        self.assertEqual(code, 0, aus)
        self.assertEqual(gesehen["aktuell"], "Bewertung")
        self.assertFalse(gesehen["fertig"])
        self.assertEqual(gesehen["status"]["Bewertung"], "laeuft")
        self.assertEqual(gesehen["status"]["Szenarien"], "fertig")
        self.assertEqual(gesehen["status"]["Empfehlungen"], "wartet")

    def test_freiwilliger_schritt_mit_fehler_wird_uebersprungen(self):
        with open(self.pruefung, "w", encoding="utf-8") as f:
            f.write("{}")                              # altes Ergebnis, das weg muss
        code, aus, fs = self.lauf(backtest=ValueError("kaputt"), laender=SystemExit("keine Karte"))
        self.assertEqual(code, 0, aus)
        self.assertFalse(os.path.exists(self.pruefung), "veraltetes Prüf-Ergebnis muss gelöscht werden")
        st = self.status(fs)
        self.assertEqual(st["Prüf-Abteilung"], "uebersprungen")
        self.assertEqual(st["Länder-Radar"], "uebersprungen")
        self.assertEqual(st["Empfehlungen"], "fertig")
        hinweis = {s["name"]: s["hinweis"] for s in fs["schritte"]}
        self.assertIn("kaputt", hinweis["Prüf-Abteilung"])
        self.assertIn("keine Karte", hinweis["Länder-Radar"])
        self.assertEqual(fs["ergebnis"], "ok")
        self.assertTrue(fs["fertig"])

    def test_drei_saeulen_und_ergebnisse_sind_freiwillig(self):
        code, aus, fs = self.lauf(investition=ValueError("kein Paket"), lq=SystemExit("kein Speicher"),
                                  zukunft=RuntimeError("IMF fehlt"), ergebnis=ValueError("Seite kaputt"),
                                  firmen_zahlen=SystemExit("liste fehlt"), firmen_seite=RuntimeError("kaputt"),
                                  personen_seite=RuntimeError("kaputt"), familien_seite=RuntimeError("kaputt"), leben=RuntimeError("kaputt"), laenger=RuntimeError("kaputt"))
        self.assertEqual(code, 0, aus)
        st = self.status(fs)
        for n in ("Investition 23", "Lebensqualität 23", "Zukunft 23", "Firmen-Zahlen", "Firmen-Radar", "Personen-Radar", "Familien-Radar", "Leben 1950–2033", "Länger leben",
                  "Ergebnisse"):
            self.assertEqual(st[n], "uebersprungen", n)
        self.assertEqual(fs["ergebnis"], "ok")
        self.assertIn("FERTIG", aus)

    def test_saeulen_im_schnell_modus_offline(self):
        code, aus, fs = self.lauf()
        self.assertEqual(code, 0, aus)
        for n in ("investition", "lq", "zukunft"):
            self.mocks[n].assert_called_once_with(["--offline"])
        self.mocks["ergebnis"].assert_called_once_with()
        self.mocks["firmen_zahlen"].assert_called_once_with(offline=True)   # Schnell-Modus: nur Speicher
        self.mocks["firmen_seite"].assert_called_once_with()
        nr = {s["name"]: s["nr"] for s in fs["schritte"]}
        self.assertEqual([nr[n] for n in NAMEN[-11:]], [9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19],
                         "nach dem Länder-Radar, Firmen vor den Ergebnissen, Ergebnisse zuletzt")
        self.assertEqual(NAMEN[-1], "Ergebnisse")

    def test_normaler_modus_firmen_zahlen_online(self):
        code, aus, fs = self.lauf(argv=("start.py",))
        self.assertEqual(code, 0, aus)
        self.mocks["firmen_zahlen"].assert_called_once_with(offline=False)

    def test_firmen_zahlen_behaelt_bessere_alte_datei(self):
        """Speicher-Lauf mit weniger Werten überschreibt die vorhandene firmen/zahlen.json nicht."""
        alt = {"stand": "alt", "abdeckung": {"werte": {"a": {"mit_wert": 10}, "b": {"mit_wert": 5}}}}
        daten.schreib_json(start.firmen.ZAHLEN_DATEI, alt)

        def schlechter(offline):
            neu = {"stand": "neu", "abdeckung": {"werte": {"a": {"mit_wert": 3}}}}
            daten.schreib_json(start.firmen.ZAHLEN_DATEI, neu)
            return neu

        with mock.patch.object(start.firmen, "zahlen_laden", side_effect=schlechter), redirect_stdout(io.StringIO()) as aus:
            start.firmen_zahlen(True)
        self.assertEqual(daten.lies_json(start.firmen.ZAHLEN_DATEI)["stand"], "alt")
        self.assertIn("bleibt", aus.getvalue())

        def besser(offline):
            neu = {"stand": "neu", "abdeckung": {"werte": {"a": {"mit_wert": 20}}}}
            daten.schreib_json(start.firmen.ZAHLEN_DATEI, neu)
            return neu

        with mock.patch.object(start.firmen, "zahlen_laden", side_effect=besser), redirect_stdout(io.StringIO()):
            start.firmen_zahlen(True)
        self.assertEqual(daten.lies_json(start.firmen.ZAHLEN_DATEI)["stand"], "neu")
        self.assertFalse(daten.ist_offline(), "Netz-Schalter wieder wie vorher")

    def test_pflichtschritt_mit_fehler_bricht_ab(self):
        code, aus, fs = self.lauf(bewertung=RuntimeError("Rechenfehler"))
        self.assertEqual(code, 1)
        st = self.status(fs)
        self.assertEqual(st["Bewertung"], "fehler")
        self.assertEqual(st["Lern-Abteilung"], "fertig")
        self.assertEqual(st["Empfehlungen"], "wartet", "nach dem Abbruch läuft nichts mehr")
        self.assertIn("Rechenfehler", fs["schritte"][5]["hinweis"])
        self.assertTrue(fs["fertig"])
        self.assertEqual(fs["ergebnis"], "abbruch")
        self.mocks["empfehlung"].assert_not_called()

    def test_abbruch_mit_systemexit(self):
        code, aus, fs = self.lauf(laden=SystemExit("Zu wenige gespeicherte Kurse"))
        self.assertEqual(code, 1)
        self.assertEqual(fs["schritte"][0]["status"], "fehler")
        self.assertIn("Zu wenige", fs["schritte"][0]["hinweis"])
        self.assertEqual(fs["ergebnis"], "abbruch")

    def test_strg_c_hinterlaesst_kein_laeuft(self):
        with self.assertRaises(KeyboardInterrupt):
            self.lauf(szenarien=KeyboardInterrupt())
        fs = daten.lies_json(self.datei)
        self.assertEqual(fs["schritte"][2]["status"], "fehler")
        self.assertEqual(fs["ergebnis"], "abbruch")
        self.assertNotIn("laeuft", self.status(fs).values())

    def test_schreibfehler_stoppt_den_lauf_nicht(self):
        echt = daten.schreib_json

        def schreib(pfad, inhalt):
            if pfad.endswith("fortschritt.json"):
                raise PermissionError("Datei gesperrt")
            return echt(pfad, inhalt)

        with mock.patch.object(start.daten, "schreib_json", side_effect=schreib):
            code, aus, fs = self.lauf()
        self.assertEqual(code, 0, aus)
        self.assertIsNone(fs)
        self.assertEqual(aus.count("konnte nicht gespeichert werden"), 1, "Hinweis nur einmal")
        self.assertIn("FERTIG", aus)
        for name, m in self.mocks.items():
            self.assertEqual(m.call_count, 1, name)

    def test_kurzer_schreibfehler_wird_wiederholt(self):
        """Windows: os.replace scheitert kurz, solange live.py die Datei liest – zweiter Versuch klappt."""
        echt = daten.schreib_json
        fehler = {"n": 0}

        def schreib(pfad, inhalt):
            if pfad.endswith("fortschritt.json") and fehler["n"] == 0:
                fehler["n"] += 1
                raise PermissionError("kurz gesperrt")
            return echt(pfad, inhalt)

        with mock.patch.object(start.daten, "schreib_json", side_effect=schreib):
            code, aus, fs = self.lauf()
        self.assertEqual(code, 0, aus)
        self.assertNotIn("konnte nicht gespeichert werden", aus)
        self.assertEqual(fs["ergebnis"], "ok")

    def test_ordner_fehlt_wird_angelegt(self):
        start.FORTSCHRITT_DATEI = os.path.join(self.tmp, "neu", "fortschritt.json")
        code, aus, fs = self.lauf()
        self.assertEqual(code, 0, aus)
        self.assertTrue(daten.lies_json(start.FORTSCHRITT_DATEI)["fertig"])


if __name__ == "__main__":
    unittest.main()
