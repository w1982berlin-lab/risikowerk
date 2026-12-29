import unittest

import hilfe  # noqa: F401  (Pfad zum Projekt)
import firmen_signal as sg
import ergebnis as eg


def rec(werte, ausblick=None, analysten=None, gesamt=2):
    keys = [k for k in sg.PUNKTE_BEREICHE if k not in ("ausblick", "analysten")]
    b = {k: {"bewertung": w} for k, w in zip(keys, werte)}
    b["ausblick"] = {"bewertung": ausblick}
    b["analysten"] = {"bewertung": analysten}
    b["gesamturteil"] = {"bewertung": gesamt}
    return {"bereiche": b}


def firma(t, werte, land="US", region="USA", status="geprueft", wert=100.0, **kw):
    return {"ticker": t, "name": t, "land": land, "region": region, "status": status, "rec": rec(werte, **kw), "_w": wert}


class TestPunkte(unittest.TestCase):
    def test_mittel_ohne_gesamturteil(self):
        r = rec([1] * 8, ausblick=1, analysten=-1, gesamt=-2)
        self.assertAlmostEqual(sg.firmen_punkte(r), 0.8)        # (8 + 1 − 1) / 10, Gesamturteil zählt nicht

    def test_zu_wenige_bereiche(self):
        self.assertIsNone(sg.firmen_punkte(rec([1] * 5, ausblick=1, analysten=None)))   # 6 < 8
        self.assertIsNotNone(sg.firmen_punkte(rec([1] * 7, ausblick=1)))                 # genau 8

    def test_ungueltige_werte_zaehlen_nicht(self):
        r = rec([1, 1, 1, 1, 1, 1, True, "2", 5], ausblick=None)
        self.assertIsNone(sg.firmen_punkte(r))                   # nur 6 gültige

    def test_ausblick(self):
        self.assertEqual(sg.ausblick_wert(rec([], ausblick=2, analysten=0)), 1)
        self.assertIsNone(sg.ausblick_wert(rec([])))

    def test_wort(self):
        self.assertEqual(sg.wort(0.5), "gesund")
        self.assertEqual(sg.wort(0.49), "gemischt")
        self.assertEqual(sg.wort(-0.5), "schwach")
        self.assertEqual(sg.wort(None), "keine Daten")
        self.assertEqual(sg.wort(0.7, "ausblick"), "eher positiv")


class TestBerechne(unittest.TestCase):
    def daten(self, n=sg.MIN_FIRMEN):
        fs = [firma(f"U{i}", [1] * 8, wert=300.0, ausblick=1) for i in range(n - 2)]
        fs.append(firma("CN1", [-1] * 8, land="CN", region="Asien-Pazifik", wert=100.0, ausblick=-1))
        fs.append(firma("DE1", [0] * 8, land="DE", region="Europa", wert=100.0, ausblick=0))
        fs.append(firma("OFF", [-2] * 8, status="ungeprueft", wert=1e6, ausblick=-2))   # zählt nicht
        return fs

    def test_gewichtet_und_getrennt(self):
        s = sg.berechne(self.daten(), lambda f: f["_w"])
        self.assertTrue(s["genug"])
        self.assertEqual(s["geprueft"], sg.MIN_FIRMEN)
        n_us = sg.MIN_FIRMEN - 2
        erw = (n_us * 300 * 1 + 100 * -1 + 100 * 0) / (n_us * 300 + 200)
        self.assertAlmostEqual(s["investition"]["gesamt"], round(erw, 3))
        self.assertEqual(s["investition"]["schwellen"], -1)
        self.assertEqual(s["investition"]["n_schwellen"], 1)
        self.assertEqual(s["staerkste"][0]["punkte"], 1)
        self.assertEqual(s["schwaechste"][0]["ticker"], "CN1")

    def test_abdeckung_mit_ungeprueften(self):
        s = sg.berechne(self.daten(), lambda f: f["_w"])
        self.assertLess(s["abdeckung_wert"], 0.01)              # die ungeprüfte Riesen-Firma zählt nur im Nenner

    def test_regionen(self):
        s = sg.berechne(self.daten(), lambda f: f["_w"])
        r = {x["region"]: x for x in s["zukunft"]["regionen"]}
        self.assertEqual(r["USA"]["positiv"], sg.MIN_FIRMEN - 2)
        self.assertEqual(r["Asien-Pazifik"]["negativ"], 1)
        self.assertEqual(r["Europa"]["neutral"], 1)
        self.assertEqual(r["Europa"]["anteil_positiv"], 0)

    def test_zu_wenige(self):
        s = sg.berechne(self.daten()[:5], lambda f: f["_w"])
        self.assertFalse(s["genug"])
        self.assertIn("zu wenig", eg.firmen_signal_inv_html(s))
        self.assertIn("zu wenig", eg.firmen_signal_zk_html(s))

    def test_html(self):
        s = sg.berechne(self.daten(), lambda f: f["_w"])
        h = eg.firmen_signal_inv_html(s)
        self.assertIn("Gesundheit der großen Firmen", h)
        self.assertIn("nur Anzeige", h)
        self.assertIn("Industrieländer", h)
        z = eg.firmen_signal_zk_html(s)
        self.assertIn("Asien-Pazifik", z)
        self.assertIn("1 negativ", z)
        self.assertEqual(eg.firmen_signal_zk_html(None), "")
        self.assertIn("noch nicht da", eg.firmen_signal_inv_html(None))

    def test_leer(self):
        s = sg.berechne([], lambda f: None)
        self.assertFalse(s["genug"])
        self.assertIsNone(s["investition"]["gesamt"])
        self.assertIsNone(s["abdeckung_wert"])


if __name__ == "__main__":
    unittest.main()


class TestSchwacheQuellen(unittest.TestCase):
    def test_bereich_nur_schwach_zaehlt_nicht(self):
        r = rec([1] * 8, ausblick=1, analysten=2)
        r["bereiche"]["analysten"]["quellen"] = [{"url": "https://www.ad-hoc-news.de/x", "titel": "x"},
                                                 {"url": "https://www.theglobeandmail.com/y", "titel": "TipRanks: Buy"}]
        self.assertAlmostEqual(sg.firmen_punkte(r), 1.0)          # analysten (+2) fällt weg: 9 × 1 / 9
        r["bereiche"]["analysten"]["quellen"].append({"url": "https://www.reuters.com/z", "titel": "z"})
        self.assertAlmostEqual(sg.firmen_punkte(r), 1.1)          # mit einer guten Quelle zählt er wieder

    def test_schwache_quelle(self):
        self.assertTrue(sg.schwache_quelle("https://simplywall.st/a"))
        self.assertFalse(sg.schwache_quelle("https://www.sec.gov/a", "8-K"))
        self.assertFalse(sg.nur_schwach({"quellen": []}))
