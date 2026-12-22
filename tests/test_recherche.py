"""Recherche-Einleser (bewertung.lade_recherche) – darf bei kaputten Dateien nie abstürzen.

Bewusst lose gekoppelt: geprüft werden nur die öffentlichen Felder des Ergebnisses
(vorhanden, anlagen[TICKER]["stimmung"], quellen[*]["url"], warnungen).
"""
import datetime as dt
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

import hilfe
import daten
import bewertung


def gueltig(**ueberschreiben):
    r = {
        "klasse": "aktien",
        "stand": dt.date.today().isoformat(),
        "zusammenfassung": "Ruhige Lage.",
        "makro": [{"thema": "Zinsen EZB", "einschaetzung": "stabil", "wirkung": 1}],
        "anlagen": [{"ticker": "urth", "stimmung": 2, "begruendung": "breit gestreut",
                     "risiken": ["Bewertung hoch"], "chancen": ["Gewinne"]},
                    {"ticker": "SPY", "stimmung": -1, "begruendung": "teuer"}],
        "quellen": [{"titel": "EZB", "url": "https://www.ecb.europa.eu/", "datum": "2026-12-01"}],
        "geprueft_von_skeptiker": True,
        "skeptiker_notizen": "ok",
    }
    r.update(ueberschreiben)
    return r


class TestRechercheEinlesen(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="rw_rech_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        p = mock.patch.object(daten, "RECHERCHE", self.tmp)
        p.start()
        self.addCleanup(p.stop)

    def schreibe(self, inhalt, klasse="aktien"):
        with open(os.path.join(self.tmp, f"{klasse}.json"), "w", encoding="utf-8") as f:
            f.write(inhalt if isinstance(inhalt, str) else json.dumps(inhalt))

    def lade(self, klasse="aktien"):
        r = bewertung.lade_recherche(klasse)
        self.assertIsInstance(r, dict)
        self.assertIsInstance(r["anlagen"], dict)
        self.assertIsInstance(r["quellen"], list)
        self.assertIsInstance(r["warnungen"], list)
        return r

    # ------------------------------------------------------------ gültig
    def test_gueltige_datei(self):
        self.schreibe(gueltig())
        r = self.lade()
        self.assertTrue(r["vorhanden"])
        self.assertEqual(r["anlagen"]["URTH"]["stimmung"], 2)      # Ticker in Großbuchstaben
        self.assertEqual(r["anlagen"]["SPY"]["stimmung"], -1)
        self.assertEqual(r["quellen"][0]["url"], "https://www.ecb.europa.eu/")
        self.assertTrue(r["geprueft_von_skeptiker"])
        self.assertEqual(r["warnungen"], [])

    # ------------------------------------------------------------ fehlt / kaputt
    def test_datei_fehlt(self):
        r = self.lade("gold")
        self.assertFalse(r["vorhanden"])
        self.assertEqual(r["anlagen"], {})
        self.assertTrue(r["warnungen"])

    def test_kaputtes_json(self):
        self.schreibe('{"klasse": "aktien", "anlagen": [')
        r = self.lade()
        self.assertFalse(r["vorhanden"])
        self.assertTrue(any("kaputt" in w for w in r["warnungen"]))

    def test_leere_datei_und_falscher_typ_oben(self):
        for inhalt in ("", "[]", "[1, 2]", '"text"', "42", "null"):
            with self.subTest(inhalt=inhalt):
                self.schreibe(inhalt)
                r = self.lade()
                self.assertFalse(r["vorhanden"])

    # ------------------------------------------------------------ Stimmung
    def test_stimmung_ausserhalb_wird_begrenzt(self):
        self.schreibe(gueltig(anlagen=[{"ticker": "A", "stimmung": 7}, {"ticker": "B", "stimmung": -99},
                                       {"ticker": "C", "stimmung": 1.6}]))
        r = self.lade()
        self.assertEqual(r["anlagen"]["A"]["stimmung"], 2)
        self.assertEqual(r["anlagen"]["B"]["stimmung"], -2)
        self.assertEqual(r["anlagen"]["C"]["stimmung"], 2)

    def test_stimmung_unsinn_wird_neutral(self):
        self.schreibe(gueltig(anlagen=[{"ticker": t, "stimmung": s} for t, s in
                                       [("A", "abc"), ("B", None), ("C", "NaN"), ("D", "inf"),
                                        ("E", [1]), ("F", {"x": 1})]] + [{"ticker": "G"}]))
        r = self.lade()
        for t in "ABCDEFG":
            self.assertEqual(r["anlagen"][t]["stimmung"], 0, t)

    def test_ohne_skeptiker_hoechstens_plus_minus_1(self):
        self.schreibe(gueltig(geprueft_von_skeptiker="ja",                       # nur echtes true zählt
                              anlagen=[{"ticker": "A", "stimmung": 2}, {"ticker": "B", "stimmung": -2}]))
        r = self.lade()
        self.assertFalse(r["geprueft_von_skeptiker"])
        self.assertEqual(r["anlagen"]["A"]["stimmung"], 1)
        self.assertEqual(r["anlagen"]["B"]["stimmung"], -1)

    def test_ohne_quellen_stimmung_null(self):
        self.schreibe(gueltig(quellen=[]))
        r = self.lade()
        self.assertEqual(r["anlagen"]["URTH"]["stimmung"], 0)
        self.assertTrue(any("Quellen" in w for w in r["warnungen"]))

    # ------------------------------------------------------------ Adressen
    def test_gefaehrliche_urls_werden_entfernt(self):
        boese = ["javascript:alert(1)", "JavaScript:alert(1)", " javascript:alert(1)",
                 "data:text/html,<script>alert(1)</script>", "vbscript:x", "file:///C:/Windows",
                 "//evil.example/x", "ftp://x.example"]
        self.schreibe(gueltig(quellen=[{"titel": f"Q{i}", "url": u, "datum": "2026-12-01"}
                                       for i, u in enumerate(boese)]
                              + [{"titel": "gut", "url": "  http://ok.example/a  ", "datum": "2026-12-01"}]))
        r = self.lade()
        urls = [q["url"] for q in r["quellen"]]
        for u in urls[:-1]:
            self.assertEqual(u, "")
        self.assertEqual(urls[-1], "http://ok.example/a")
        for q in r["quellen"]:
            self.assertTrue(q["url"] == "" or q["url"].lower().startswith(("http://", "https://")))

    def test_quellen_datum_pruefung(self):
        self.schreibe(gueltig(quellen=[{"titel": "a", "url": "https://a.example", "datum": "2026-02-30"},
                                       {"titel": "b", "url": "https://b.example", "datum": "gestern"},
                                       {"titel": "c", "url": "https://c.example", "datum": "2026-12-01"}]))
        r = self.lade()
        self.assertEqual([q["datum"] for q in r["quellen"]], ["", "", "2026-12-01"])
        self.assertTrue(any("ohne Datum" in w for w in r["warnungen"]))

    # ------------------------------------------------------------ falsche Typen
    def test_falsche_typen_in_listen(self):
        self.schreibe(gueltig(anlagen=[5, "URTH", None, {"ticker": 7, "stimmung": 2}, {"stimmung": 1},
                                       {"ticker": "OK", "stimmung": 1, "risiken": "nur Text", "chancen": 3}],
                              makro=["x", {"thema": 5}, {"thema": "gut", "wirkung": 9}],
                              quellen=[1, "x", {"titel": "nur Titel"}],
                              zusammenfassung=["kein", "text"], stand=12345))
        r = self.lade()
        self.assertEqual(list(r["anlagen"]), ["OK"])
        self.assertEqual(r["anlagen"]["OK"]["risiken"], ["nur Text"])
        self.assertEqual(r["anlagen"]["OK"]["chancen"], [])
        self.assertEqual(len(r["makro"]), 1)
        self.assertEqual(r["makro"][0]["wirkung"], 1)
        self.assertEqual(r["zusammenfassung"], "")
        self.assertEqual(r["stand"], "")

    def test_listenfelder_als_text_oder_objekt(self):
        self.schreibe(gueltig(anlagen={"URTH": {"stimmung": 2}}, makro="Zinsen steigen",
                              quellen={"titel": "x"}))
        r = self.lade()
        self.assertEqual(r["anlagen"], {})

    # Regressionstest: Fehler am 2026-12-21 von der Test-Abteilung gefunden und behoben.
    def test_listenfelder_als_zahl_oder_bool(self):
        for feld, wert in [("anlagen", 5), ("makro", True), ("quellen", 3)]:
            with self.subTest(feld=feld):
                self.schreibe(gueltig(**{feld: wert}))
                self.lade()

    def test_lange_texte_werden_gekuerzt(self):
        self.schreibe(gueltig(zusammenfassung="x" * 50000,
                              anlagen=[{"ticker": "A", "stimmung": 0, "begruendung": "y" * 50000,
                                        "risiken": ["z" * 5000] * 50}]))
        r = self.lade()
        self.assertLessEqual(len(r["zusammenfassung"]), 1300)
        self.assertLessEqual(len(r["anlagen"]["A"]["begruendung"]), 700)
        self.assertLessEqual(len(r["anlagen"]["A"]["risiken"]), 10)
        self.assertTrue(all(len(t) <= 400 for t in r["anlagen"]["A"]["risiken"]))

    def test_falsche_klasse_und_alte_recherche_warnen(self):
        self.schreibe(gueltig(klasse="krypto", stand="2020-01-01"))
        r = self.lade()
        self.assertTrue(any("klasse" in w for w in r["warnungen"]))
        self.assertTrue(any("Tage alt" in w for w in r["warnungen"]))

    def test_echte_recherche_dateien_laden_ohne_absturz(self):
        """Die echten Dateien im Projekt (falls vorhanden) müssen sauber einlesbar sein."""
        echt = os.path.join(hilfe.PROJEKT, "recherche")
        if not os.path.isdir(echt):
            self.skipTest("kein recherche/-Ordner")
        with mock.patch.object(daten, "RECHERCHE", echt):
            for k in bewertung.KLASSEN:
                with self.subTest(klasse=k):
                    r = bewertung.lade_recherche(k)
                    for t, a in r["anlagen"].items():
                        self.assertIn(a["stimmung"], (-2, -1, 0, 1, 2))
                    for q in r["quellen"]:
                        self.assertTrue(q["url"] == "" or q["url"].startswith(("http://", "https://")))


if __name__ == "__main__":
    unittest.main()


class TestCodePruefungFunde(unittest.TestCase):
    """Funde der unabhängigen Code-Prüfung vom 22.12.2026."""

    def test_stimmung_nur_zahlen(self):
        self.assertIsNone(bewertung._ganzzahl(True, -2, 2))
        self.assertIsNone(bewertung._ganzzahl("2", -2, 2))
        self.assertEqual(bewertung._ganzzahl(2.0, -2, 2), 2)
        self.assertEqual(bewertung._ganzzahl(-7, -2, 2), -2)

    def test_json_mit_bom_wird_gelesen(self):
        ordner = tempfile.mkdtemp()
        try:
            pfad = os.path.join(ordner, "bom.json")
            with open(pfad, "wb") as f:
                f.write(b"\xef\xbb\xbf" + json.dumps({"a": 1}).encode("utf-8"))
            self.assertEqual(daten.lies_json(pfad), {"a": 1})
        finally:
            shutil.rmtree(ordner)

