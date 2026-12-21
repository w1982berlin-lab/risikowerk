"""Prüft das Ergebnis des letzten echten Laufs (ausgabe/). Fehlt es, werden die Tests übersprungen."""
import json
import os
import re
import unittest
from html.parser import HTMLParser

import hilfe

EMPFEHLUNG = os.path.join(hilfe.AUSGABE, "empfehlung.json")
KENNZAHLEN = os.path.join(hilfe.AUSGABE, "kennzahlen.json")
BERICHT = os.path.join(hilfe.AUSGABE, "bericht.html")
MAX_KRYPTO = 10
MAX_KORRELATION = 0.9


def lies(pfad):
    with open(pfad, encoding="utf-8") as f:
        return json.load(f)


@unittest.skipUnless(os.path.exists(EMPFEHLUNG), "ausgabe/empfehlung.json fehlt (noch kein Lauf)")
class TestEmpfehlungInvarianten(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = lies(EMPFEHLUNG)
        cls.emp = cls.d["empfehlungen"]

    def test_genau_drei(self):
        self.assertEqual(len(self.emp), 3)

    def test_drei_verschiedene_klassen(self):
        klassen = [e["klasse"] for e in self.emp]
        self.assertEqual(len(set(klassen)), 3, klassen)
        for k in klassen:
            self.assertIn(k, {"aktien", "krypto", "immobilien", "anleihen", "gold"})

    def test_anteile_ganzzahlig_summe_100(self):
        w = [e["anteil_prozent"] for e in self.emp]
        for x in w:
            self.assertIsInstance(x, int)
            self.assertNotIsInstance(x, bool)
            self.assertGreater(x, 0)
        self.assertEqual(sum(w), 100)
        self.assertEqual(self.d.get("summe_prozent", 100), 100)

    def test_krypto_hoechstens_10_prozent(self):
        for e in self.emp:
            if e["klasse"] == "krypto":
                self.assertLessEqual(e["anteil_prozent"], MAX_KRYPTO, e["ticker"])

    def test_keine_ticker_doppelt_und_pflichtfelder(self):
        self.assertEqual(len({e["ticker"] for e in self.emp}), 3)
        for e in self.emp:
            for f in ("ticker", "name", "klasse", "anteil_prozent", "gruende", "gegenargumente"):
                self.assertIn(f, e)
            self.assertTrue(e["gruende"], e["ticker"])
            self.assertTrue(e["gegenargumente"], e["ticker"])

    @unittest.skipUnless(os.path.exists(KENNZAHLEN), "ausgabe/kennzahlen.json fehlt")
    def test_keine_paare_mit_korrelation_ueber_0_9(self):
        kor = lies(KENNZAHLEN)["korrelation"]
        tk, m = kor["ticker"], kor["matrix"]
        t = [e["ticker"] for e in self.emp]
        for i in range(3):
            for k in range(i + 1, 3):
                if t[i] not in tk or t[k] not in tk:
                    continue
                v = m[tk.index(t[i])][tk.index(t[k])]
                if v is not None:
                    self.assertLessEqual(v, MAX_KORRELATION, f"{t[i]} / {t[k]}: {v}")


VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param",
        "source", "track", "wbr"}
LADE_TAGS = {"script", "link", "img", "iframe", "source", "video", "audio", "embed", "object", "image", "use"}


class Pruefer(HTMLParser):
    """Strenger Prüfer: jedes geöffnete Element muss in richtiger Reihenfolge geschlossen werden."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stapel, self.fehler, self.extern, self.text = [], [], [], []

    def _extern_pruefen(self, tag, attrs):
        if tag not in LADE_TAGS:
            return
        for k, v in attrs:
            if k in ("src", "href", "xlink:href", "data") and v:
                if re.match(r"^\s*(https?:)?//", v, re.I):
                    self.extern.append((tag, k, v, self.getpos()))

    def handle_starttag(self, tag, attrs):
        self._extern_pruefen(tag, attrs)
        if tag not in VOID:
            self.stapel.append((tag, self.getpos()))

    def handle_startendtag(self, tag, attrs):
        self._extern_pruefen(tag, attrs)

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        if self.stapel and self.stapel[-1][0] == tag:
            self.stapel.pop()
        else:
            offen = self.stapel[-1] if self.stapel else None
            self.fehler.append(f"</{tag}> in Zeile {self.getpos()[0]}, offen war {offen}")

    def handle_data(self, data):
        self.text.append(data)


@unittest.skipUnless(os.path.exists(BERICHT), "ausgabe/bericht.html fehlt (noch kein Lauf)")
class TestBerichtHtml(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(BERICHT, encoding="utf-8") as f:
            cls.html = f.read()
        cls.p = Pruefer()
        cls.p.feed(cls.html)
        cls.p.close()

    def test_alle_tags_geschlossen(self):
        self.assertEqual(self.p.fehler, [])
        self.assertEqual(self.p.stapel, [], "nicht geschlossen: %s" % self.p.stapel[:5])

    def test_keine_externen_ressourcen(self):
        self.assertEqual(self.p.extern, [])
        self.assertNotRegex(self.html, r"(?i)@import\s+url\(\s*['\"]?https?:")
        self.assertNotRegex(self.html, r"(?i)url\(\s*['\"]?https?://")

    def test_keine_javascript_links(self):
        self.assertNotRegex(self.html, r"(?i)href\s*=\s*['\"]?\s*javascript:")

    def test_hinweis_keine_anlageberatung(self):
        text = " ".join(" ".join(self.p.text).split())
        self.assertIn("keine Anlageberatung", text)
        self.assertIn("keine Garantie", text)

    def test_pruef_abteilung_vorhanden(self):
        self.assertIn('id="pruefung"', self.html)
        if os.path.exists(os.path.join(hilfe.AUSGABE, "pruefung.json")):
            z = lies(os.path.join(hilfe.AUSGABE, "pruefung.json"))["zusammenfassung"]
            self.assertIn(f"In {z['trefferquote']['welt']['besser']} von {z['anzahl']} Test-Zeiträumen", self.html)

    def test_grundgeruest(self):
        self.assertTrue(self.html.lstrip().lower().startswith("<!doctype html"))
        self.assertRegex(self.html, r'(?i)<meta[^>]+charset=["\']?utf-8')
        self.assertIn("<svg", self.html)


if __name__ == "__main__":
    unittest.main()
