"""Tests für live.py: nur freigegebene Dateien, nur localhost."""
import unittest

import hilfe  # noqa: F401  (Projektpfad)
import live


class TestFreigabe(unittest.TestCase):
    def test_erlaubt(self):
        for p in ("/agenten/zentrale.html", "/agenten/logbuch.jsonl?t=123", "/PLAN_24H.md?t=1",
                  "/ausgabe/bericht.html", "/ausgabe/laender.html#DE", "/erklaerung.html", "/ausgabe/start.html",
                  "/agenten/../ausgabe/bericht.html"):
            self.assertTrue(live.erlaubt(p), p)

    def test_verboten(self):
        for p in ("/", "/.git/config", "/profil.json", "/cache/status.json", "/live.py", "/agenten/",
                  "/agenten/log.py", "/agenten/../profil.json", "/ausgabe/../.git/HEAD",
                  "/agenten/%2e%2e/profil.json", "/ausgabe/..%5C..%5Cprofil.json", "/agenten/.versteckt.json",
                  "/C:/Windows/win.ini", "/ausgabe/x.html%00.py"):
            self.assertFalse(live.erlaubt(p), p)

    def test_host(self):
        for h in ("127.0.0.1:8767", "localhost:8765", "LOCALHOST", "127.0.0.1"):
            self.assertTrue(live.host_ok(h), h)
        for h in ("", None, "evil.example:8767", "127.0.0.1.evil.example", "[::1]:8765"):
            self.assertFalse(live.host_ok(h), h)


class TestStartseite(unittest.TestCase):
    def test_ergebnisse_zuerst_sonst_dashboard(self):
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "ausgabe"))
            self.assertEqual(live.startseite(tmp), "/ausgabe/bericht.html")
            open(os.path.join(tmp, "ausgabe", "start.html"), "w").close()
            self.assertEqual(live.startseite(tmp), "/ausgabe/start.html")


if __name__ == "__main__":
    unittest.main()
