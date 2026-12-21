"""agenten/log.py – schreibt gültiges JSONL, lehnt unbekannten Status ab.
Schreibt nur in eine Temp-Datei, nie ins echte Logbuch."""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import hilfe

LOG_PY = os.path.join(hilfe.PROJEKT, "agenten", "log.py")


def lade_log_modul():
    spec = importlib.util.spec_from_file_location("agenten_log_test", LOG_PY)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


class TestLogbuch(unittest.TestCase):
    def setUp(self):
        self.log = lade_log_modul()
        self.tmp = tempfile.mkdtemp(prefix="rw_log_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.datei = os.path.join(self.tmp, "logbuch.jsonl")
        p = mock.patch.object(self.log, "DATEI", self.datei)
        p.start()
        self.addCleanup(p.stop)

    def zeilen(self):
        with open(self.datei, encoding="utf-8") as f:
            return [json.loads(z) for z in f.read().splitlines()]

    def test_gueltiges_jsonl(self):
        self.log.schreibe("Test-Abteilung", "Qualität", "schritt", "Prüfe Äpfel \"und\" Zeilen\numbruch")
        self.log.schreibe("Skeptiker-1", "Faktenprüfer", "quelle", "ok", "https://example.org/a")
        z = self.zeilen()
        self.assertEqual(len(z), 2)
        self.assertEqual(z[0]["rolle"], "Qualität")
        self.assertEqual(z[0]["text"], "Prüfe Äpfel \"und\" Zeilen\numbruch")
        self.assertEqual(z[1]["url"], "https://example.org/a")
        for e in z:
            self.assertEqual(set(e), {"zeit", "agent", "rolle", "status", "text", "url"})
            self.assertRegex(e["zeit"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$")
        with open(self.datei, encoding="utf-8") as f:
            self.assertEqual(f.read().count("\n"), 2)                # eine Zeile je Eintrag

    def test_alle_erlaubten_status(self):
        for s in sorted(self.log.STATUS):
            self.log.schreibe("A", "R", s, "x")
        self.assertEqual(sorted(e["status"] for e in self.zeilen()), sorted(self.log.STATUS))
        self.assertTrue({"schritt", "warnung", "fehler", "fertig"} <= self.log.STATUS)

    def test_unbekannter_status_abgelehnt(self):
        for s in ("erledigt", "", "FERTIG", None):
            with self.subTest(status=s):
                with self.assertRaises(SystemExit):
                    self.log.schreibe("A", "R", s, "x")
        self.assertFalse(os.path.exists(self.datei))

    def test_rueckgabe_und_feste_zeit(self):
        e = self.log.schreibe("A", "R", "fertig", "x", zeit="2026-12-21T10:00:00")
        self.assertEqual(e["zeit"], "2026-12-21T10:00:00")
        self.assertEqual(self.zeilen()[0], e)

    def test_aufruf_ohne_argumente_fehlercode(self):
        r = subprocess.run([sys.executable, LOG_PY], capture_output=True, timeout=20)
        self.assertEqual(r.returncode, 1)

    def test_aufruf_mit_falschem_status_fehlercode(self):
        r = subprocess.run([sys.executable, LOG_PY, "A", "R", "quatsch", "x"], capture_output=True, timeout=20)
        self.assertNotEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main()
