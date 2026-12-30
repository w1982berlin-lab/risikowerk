import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import ergebnis
import forschung
import personen_seite


class TestForschung(unittest.TestCase):
    def test_stil_ist_ueberall_das_letzte(self):
        for s in (ergebnis.baue_seite(None, None, None, None), personen_seite.baue_seite({}, [])):
            self.assertTrue(s.split("</style>")[0].endswith(forschung.STIL))

    def test_feste_seiten_haben_den_aktuellen_stil(self):
        for name in forschung.FESTE_SEITEN:
            with open(os.path.join(forschung.HIER, name), encoding="utf-8") as f:
                s = f.read()
            self.assertEqual(forschung.mit_stil(s), s, f"{name}: bitte „python forschung.py“ starten")

    def test_von_10(self):
        self.assertEqual([forschung.von_10(x) for x in (0, 4, 45, 61, 100)], [0, 0, 5, 6, 10])

    def test_rangliste(self):
        s = forschung.rangliste([("<KI>", [68.4, 75.0, 3.0], 48.8)], [("Firmen", "#111"), ("Neu", "#222"), ("Klein", "#333")])
        self.assertIn("&lt;KI&gt;", s)
        self.assertIn("Firmen: 7 von 10", s)
        self.assertIn("Neu: 8 von 10", s)
        self.assertIn("Klein: fast keine", s)

    def test_jahrestabelle(self):
        s = forschung.jahrestabelle([2027, 2028], [("<A>", [80, 0]), ("B", [2, 5])])
        self.assertIn("&lt;A&gt;", s)
        self.assertIn("background:#0f766e;color:#fff\">80", s)      # größter Wert = volle Farbe
        self.assertIn("color:#1b1f27\">2<", s)                      # helles Feld = dunkle Schrift
        self.assertIn(">–<", s)
        self.assertIn("<table>", forschung.jahrestabelle([2027], []))

    def test_menue_ist_auf_jeder_seite_vollstaendig(self):
        seiten = [ergebnis.baue_seite(None, None, None, None), personen_seite.baue_seite({}, [])]
        for name in forschung.FESTE_SEITEN:
            with open(os.path.join(forschung.HIER, name), encoding="utf-8") as f:
                seiten.append(f.read())
        for s in seiten:
            for ziel in ("start", "bericht", "laender", "firmen", "personen", "familien", "leben", "laenger", "zentrale", "erklaerung"):
                self.assertRegex(s.split("<body")[1], rf'href="[^"]*{ziel}\.html"')

    def test_jedes_thema_hat_bild_und_erklaerung(self):
        self.assertEqual(set(forschung.BILD), set(forschung.EINFACH))
        self.assertTrue({n for n, _, _ in personen_seite.GEMEINSAM} <= set(forschung.BILD))


if __name__ == "__main__":
    unittest.main()
