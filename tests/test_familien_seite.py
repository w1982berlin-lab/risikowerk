import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import familien_seite as fa
import personen_seite as ps
from tests.test_personen_seite import inv


class TestFamilien(unittest.TestCase):
    def test_liste(self):
        gruppen, familien = fa.lade()
        self.assertEqual(len(familien), 123)
        self.assertEqual(len({f["id"] for f in familien}), 123)
        self.assertEqual(sorted(f["platz"] for f in familien if "platz" in f), list(range(1, 101)))
        self.assertTrue(all(f["gruppe"] in gruppen for f in familien))
        personen = {p["id"] for p in ps.lade()[1]}
        self.assertTrue({f["person"] for f in familien if "person" in f} <= personen)

    def test_vermoegen_text(self):
        self.assertEqual(ps.vermoegen_text({"vermoegen_mrd_usd": [90, 100]}), "90–100 Mrd. $")
        self.assertEqual(ps.vermoegen_text({"vermoegen_mrd_usd": [12.5]}), "12,5 Mrd. $")
        self.assertEqual(ps.vermoegen_text({}), "")

    def test_seite(self):
        a = {"id": "a", "name": "A<b>", "gruppe": "g", "bekannt_fuer": "x<i>", "vermoegen_mrd_usd": [90, 100],
             "rec": ps.pruefe({"rolle": "R", "investitionen": [inv()], "ziele": []})}
        b = {"id": "b", "name": "B", "gruppe": "g", "bekannt_fuer": "y", "vermoegen_mrd_usd": None, "rec": None}
        s = fa.baue_seite({"g": "Gruppe"}, [a, b], dt.date(2026, 12, 30))
        self.assertNotIn("A<b>", s)
        self.assertNotIn("x<i>", s)
        for t in ("Familien-Radar", "90–100 Mrd. $", "nicht nachgeprüft", "Recherche läuft", "Jede Familie genau"):
            self.assertIn(t, s)
        self.assertIn('<a href="familien.html" aria-current="page">', s)
        self.assertNotIn("Zahl = Personen", s)
        self.assertLess(s.index('id="grafiken"'), s.index('id="uebersicht"'))


if __name__ == "__main__":
    unittest.main()
