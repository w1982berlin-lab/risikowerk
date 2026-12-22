"""Fach-Abteilungen: Rangliste je Markt, Feld 'abteilungs_empfehlung' (vorsichtig einlesen) und
Gleichstand-Regel (Tipp wirkt nur bei höchstens 'gleichstand_punkte' Abstand, nur nach Skeptiker-Prüfung).
Komplett ohne Internet: erfundene Kurse, erfundener Zins, Recherche-Dateien im Temp-Ordner."""
import copy
import datetime as dt
import inspect
import json
import os
import re
import shutil
import tempfile
import unittest
from unittest import mock

import numpy as np

import hilfe  # noqa: F401  (Projektpfad)
import backtest
import bewertung
import daten
import empfehlung
from test_backtest import MitTestZins, STICHTAG

UNI = {"anlagen": [{"ticker": "URTH", "klasse": "aktien"}, {"ticker": "SPY", "klasse": "aktien"},
                   {"ticker": "BTC-USD", "klasse": "krypto"}, {"ticker": "EXHE.DE", "klasse": "anleihen"}]}


def datei(**ueberschreiben):
    r = {"klasse": "aktien", "stand": dt.date.today().isoformat(), "zusammenfassung": "ok",
         "anlagen": [{"ticker": "URTH", "stimmung": 1, "begruendung": "breit"}],
         "quellen": [{"titel": "EZB", "url": "https://www.ecb.europa.eu/", "datum": "2026-12-01"}],
         "geprueft_von_skeptiker": True, "skeptiker_notizen": "ok",
         "abteilungs_empfehlung": {"ticker": "urth", "begruendung": "Breit gestreut, Quelle EZB.",
                                   "vertrauen": 4, "gegenargumente": ["Bewertung hoch", "US-Anteil groß"]}}
    r.update(ueberschreiben)
    return r


class TestAbteilungsEmpfehlungEinlesen(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="rw_abt_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        p = mock.patch.object(daten, "RECHERCHE", self.tmp)
        p.start()
        self.addCleanup(p.stop)

    def lade(self, inhalt, klasse="aktien", uni=UNI):
        with open(os.path.join(self.tmp, f"{klasse}.json"), "w", encoding="utf-8") as f:
            json.dump(inhalt, f)
        return bewertung.lade_recherche(klasse, uni)

    def ignoriert(self, tipp, text):
        r = self.lade(datei(abteilungs_empfehlung=tipp))
        self.assertIsNone(r["abteilungs_empfehlung"])
        self.assertTrue(any("Abteilungs-Empfehlung ignoriert" in w and text in w for w in r["warnungen"]), r["warnungen"])
        self.assertEqual(r["anlagen"]["URTH"]["stimmung"], 1, "der Rest der Datei bleibt gültig")

    def test_gueltiger_tipp(self):
        r = self.lade(datei())
        ae = r["abteilungs_empfehlung"]
        self.assertEqual(ae["ticker"], "URTH")                     # Schreibweise wie in universum.json
        self.assertEqual(ae["vertrauen"], 4)
        self.assertEqual(ae["gegenargumente"], ["Bewertung hoch", "US-Anteil groß"])
        self.assertTrue(ae["zaehlt"])
        self.assertEqual(r["warnungen"], [])

    def test_ohne_feld_kein_tipp_und_keine_warnung(self):
        d = datei()
        del d["abteilungs_empfehlung"]
        r = self.lade(d)
        self.assertIsNone(r["abteilungs_empfehlung"])
        self.assertEqual(r["warnungen"], [])

    def test_unbekannter_ticker(self):
        self.ignoriert({"ticker": "GIBTSNICHT", "begruendung": "x", "vertrauen": 3}, "nicht in universum.json")

    def test_ticker_aus_anderer_klasse(self):
        self.ignoriert({"ticker": "BTC-USD", "begruendung": "x", "vertrauen": 3}, "gehört zu krypto")

    def test_falsche_typen(self):
        for tipp, text in [("URTH", "kein Objekt"), (["URTH"], "kein Objekt"), (5, "kein Objekt"),
                           ({"begruendung": "x", "vertrauen": 3}, "Ticker fehlt"),
                           ({"ticker": 7, "begruendung": "x", "vertrauen": 3}, "Ticker fehlt"),
                           ({"ticker": "URTH", "begruendung": "x", "vertrauen": "4"}, "Vertrauen"),
                           ({"ticker": "URTH", "begruendung": "x", "vertrauen": True}, "Vertrauen"),
                           ({"ticker": "URTH", "begruendung": "x", "vertrauen": 0}, "Vertrauen"),
                           ({"ticker": "URTH", "begruendung": "x", "vertrauen": 6}, "Vertrauen"),
                           ({"ticker": "URTH", "begruendung": "x", "vertrauen": 3.5}, "Vertrauen"),
                           ({"ticker": "URTH", "begruendung": "x", "vertrauen": float("nan")}, "Vertrauen"),
                           ({"ticker": "URTH", "begruendung": "x"}, "Vertrauen"),
                           ({"ticker": "URTH", "begruendung": "", "vertrauen": 3}, "Begründung"),
                           ({"ticker": "URTH", "begruendung": ["x"], "vertrauen": 3}, "Begründung"),
                           ({"ticker": "URTH", "begruendung": "x", "vertrauen": 3, "gegenargumente": "nur Text"},
                            "keine Liste")]:
            with self.subTest(tipp=tipp):
                self.ignoriert(tipp, text)

    def test_vertrauen_als_kommazahl_ganz_ist_ok(self):
        r = self.lade(datei(abteilungs_empfehlung={"ticker": "SPY", "begruendung": "x", "vertrauen": 5.0,
                                                   "gegenargumente": ["a", 3, None]}))
        self.assertEqual(r["abteilungs_empfehlung"]["vertrauen"], 5)
        self.assertEqual(r["abteilungs_empfehlung"]["gegenargumente"], ["a"])   # Unsinn in der Liste fällt weg

    def test_ohne_skeptiker_zaehlt_nicht(self):
        r = self.lade(datei(geprueft_von_skeptiker=False))
        self.assertIsNotNone(r["abteilungs_empfehlung"])
        self.assertFalse(r["abteilungs_empfehlung"]["zaehlt"])
        self.assertTrue(any("zählt erst nach Skeptiker" in w for w in r["warnungen"]))
        r = self.lade(datei(geprueft_von_skeptiker="ja"))                      # nur echtes true zählt
        self.assertFalse(r["abteilungs_empfehlung"]["zaehlt"])

    def test_ohne_quellen_zaehlt_nicht(self):
        r = self.lade(datei(quellen=[]))
        self.assertFalse(r["abteilungs_empfehlung"]["zaehlt"])

    def test_universum_unlesbar_nie_absturz(self):
        with mock.patch.object(daten, "lade_universum", side_effect=SystemExit("kaputt")):
            r = self.lade(datei(), uni=None)
        self.assertIsNone(r["abteilungs_empfehlung"])
        self.assertTrue(any("universum.json" in w for w in r["warnungen"]))

    def test_echte_dateien_laden_ohne_absturz(self):
        for k in bewertung.KLASSEN:
            r = bewertung.leere_recherche(k)
            self.assertIn("abteilungs_empfehlung", r)


class MitSynthBewertung(MitTestZins):
    """Bewertung mit erfundenen Kursen (7 Anlagen, 5 Klassen) wie in der Prüf-Abteilung."""

    def setUp(self):
        super().setUp()
        self.kz = backtest.kennzahlen_am(self.kurse, self.uni, STICHTAG)
        self.recherche = {k: bewertung.leere_recherche(k) for k in bewertung.KLASSEN}
        self.ergebnis, self.rangliste = bewertung.bewerte(self.kz, self.profil, self.recherche)

    def bw(self, tipps=None, zaehlt=True):
        rech = copy.deepcopy(self.recherche)
        for kl, t in (tipps or {}).items():
            rech[kl]["abteilungs_empfehlung"] = {"ticker": t, "begruendung": "x", "vertrauen": 3,
                                                 "gegenargumente": [], "zaehlt": zaehlt}
        return {"anlagen": self.ergebnis, "rangliste": self.rangliste, "recherche": rech}

    def profil_mit(self, punkte):
        p = copy.deepcopy(self.profil)
        p.setdefault("abteilungen", {})["gleichstand_punkte"] = punkte
        return p


class TestRanglisteJeAbteilung(MitSynthBewertung):
    def test_top3_je_abteilung_aus_bewertung(self):
        ab = bewertung.abteilungen(self.ergebnis, self.rangliste, self.recherche)
        self.assertEqual([a["name"] for a in ab], ["Aktien & ETFs", "Krypto", "Immobilien", "Anleihen & Gold"])
        self.assertEqual(sorted(k for a in ab for k in a["klassen"]), sorted(bewertung.KLASSEN))
        for a in ab:
            erwartet = [t for t in self.rangliste if self.ergebnis[t]["klasse"] in a["klassen"]][:3]
            self.assertEqual([p["ticker"] for p in a["top3"]], erwartet)
            self.assertEqual([p["platz"] for p in a["top3"]], list(range(1, len(erwartet) + 1)))
            for p in a["top3"]:                                       # kein eigenes Rechnen: Score 1:1 übernommen
                self.assertEqual(p["score"], self.ergebnis[p["ticker"]]["score"])
                self.assertEqual(p["platz_gesamt"], self.ergebnis[p["ticker"]]["platz"])
            scores = [p["score"] for p in a["top3"]]
            self.assertEqual(scores, sorted(scores, reverse=True))
            self.assertEqual(set(a["je_klasse"]), set(a["klassen"]))
        ag = ab[3]
        self.assertEqual([p["ticker"] for p in ag["je_klasse"]["anleihen"]], ["ANL1", "ANL2"])
        self.assertEqual([p["ticker"] for p in ag["je_klasse"]["gold"]], ["GLD1"])

    def test_gruende_und_abzuege(self):
        ab = bewertung.abteilungen(self.ergebnis, self.rangliste, self.recherche)
        akt = {p["ticker"]: p for p in ab[0]["top3"]}
        self.assertTrue(any(a["art"] == "zins" for a in akt["AKT2"]["abzuege"]))   # unter sicherem Zins wird genannt
        for a in ab:
            for p in a["top3"]:
                self.assertLessEqual(len(p["staerken"]), 2)
                self.assertTrue(all(s["note"] > 50 for s in p["staerken"]))

    def test_ausgeschlossene_stehen_nicht_auf_dem_podest(self):
        erg = copy.deepcopy(self.ergebnis)
        erg["KRY1"].update(ausgeschlossen=True, grund="zu kurz")
        rl = [t for t in self.rangliste if t != "KRY1"]
        ab = bewertung.abteilungen(erg, rl, self.recherche)
        self.assertEqual(ab[1]["top3"], [])
        self.assertEqual(ab[1]["ausgeschlossen"], [{"ticker": "KRY1", "grund": "zu kurz"}])

    def test_tipp_erscheint_mit_platz(self):
        ab = bewertung.abteilungen(self.ergebnis, self.rangliste, self.bw({"anleihen": "ANL2"})["recherche"])
        tipp = ab[3]["abteilungs_empfehlungen"][0]
        self.assertEqual((tipp["ticker"], tipp["klasse"], tipp["platz_in_klasse"]), ("ANL2", "anleihen", 2))

    def test_tipp_zeigt_recherche_stand(self):
        """Zahlen im Abteilungs-Text veralten – das Dashboard nennt das Datum des Textes."""
        tipp = {"ticker": "ANL2", "begruendung": "Score 57,0", "vertrauen": 3, "zaehlt": True,
                "recherche_stand": "2026-12-22"}
        html = empfehlung.abteilung_tipp(tipp, {}, 1.0)
        self.assertIn("vom 22.12.2026", html)
        self.assertIn("veraltet", html)
        self.assertNotIn("atstand", empfehlung.abteilung_tipp(dict(tipp, recherche_stand=None), {}, 1.0))

    def test_schreiben(self):
        tmp = tempfile.mkdtemp(prefix="rw_abt_aus_")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        with mock.patch.object(daten, "AUSGABE", tmp):
            ab = bewertung.abteilungen(self.ergebnis, self.rangliste, self.recherche)
            bewertung.schreibe_abteilungen(ab, self.profil_mit(1.5))
            out = daten.lies_json(os.path.join(tmp, "abteilungen.json"))
        self.assertEqual(out["gleichstand_punkte"], 1.5)
        self.assertEqual(len(out["abteilungen"]), 4)


class TestGleichstandRegel(MitSynthBewertung):
    """Ohne Tipp: ANL1 (Anleihen) vor ANL2. ANL2 liegt im Auswahl-Schritt ~17 Punkte zurück."""

    def waehle(self, bw, punkte):
        gewaehlt, final, protokoll, _, _ = empfehlung.auswahl(bw, self.kz, self.profil_mit(punkte))
        return gewaehlt, final, protokoll

    def test_ohne_tipp_entscheidet_der_score(self):
        g, final, _ = self.waehle(self.bw(), 100)
        self.assertIn("ANL1", g)
        self.assertFalse(any(f.get("gleichstand") for f in final.values()))

    def test_tipp_nur_innerhalb_der_schwelle(self):
        g, final, protokoll = self.waehle(self.bw({"anleihen": "ANL2"}), 100)
        self.assertIn("ANL2", g)
        self.assertNotIn("ANL1", g)
        info = final["ANL2"]["gleichstand"]
        self.assertEqual(info["statt"], "ANL1")
        self.assertTrue(any(p.startswith("Gleichstand: ANL2") for p in protokoll))
        abstand = info["abstand"]
        self.assertGreater(abstand, 1)
        g, _, _ = self.waehle(self.bw({"anleihen": "ANL2"}), abstand - 0.02)     # knapp außerhalb: Score gewinnt
        self.assertIn("ANL1", g)
        g, _, _ = self.waehle(self.bw({"anleihen": "ANL2"}), abstand + 0.02)     # knapp innerhalb: Tipp gewinnt
        self.assertIn("ANL2", g)

    def test_standard_schwelle_1_punkt_aendert_hier_nichts(self):
        p = copy.deepcopy(self.profil)
        p.pop("abteilungen", None)
        self.assertEqual(bewertung.gleichstand_punkte(p), 1.0)
        g, _, _, _, _ = empfehlung.auswahl(self.bw({"anleihen": "ANL2"}), self.kz, p)
        self.assertIn("ANL1", g)

    def test_ohne_skeptiker_kein_vorzug(self):
        g, _, _ = self.waehle(self.bw({"anleihen": "ANL2"}, zaehlt=False), 100)
        self.assertIn("ANL1", g)

    def test_regeln_gehen_vor(self):
        # AKT2 verdient weniger als der sichere Zins und AKT1 nicht -> nicht wählbar, auch als Tipp
        self.assertTrue(self.ergebnis["AKT2"]["unter_sicherem_zins"])
        g, _, _ = self.waehle(self.bw({"aktien": "AKT2"}), 100)
        self.assertNotIn("AKT2", g)

    def test_tipp_mit_falscher_klasse_wirkt_nicht(self):
        bw = self.bw()
        bw["recherche"]["aktien"]["abteilungs_empfehlung"] = {"ticker": "ANL2", "zaehlt": True}
        g, _, _ = self.waehle(bw, 100)
        self.assertIn("ANL1", g)

    def test_unsinnige_schwelle(self):
        for v in ["2", None, -1, float("inf"), True]:
            self.assertEqual(bewertung.gleichstand_punkte({"abteilungen": {"gleichstand_punkte": v}}), 1.0)
        self.assertEqual(bewertung.gleichstand_punkte({"abteilungen": {"gleichstand_punkte": 0}}), 0.0)

    def test_paket_bleibt_gueltig(self):
        bw = self.bw({"anleihen": "ANL2"})
        g, w, final, _, _, _ = empfehlung.paket_waehlen(bw, self.kz, self.profil_mit(100))
        self.assertEqual(sum(w), 100)
        self.assertEqual(len({self.ergebnis[t]["klasse"] for t in g}), 3)


class TestPruefAbteilungUnberuehrt(MitSynthBewertung):
    def test_zeitmaschine_liest_keine_recherche(self):
        vorher = backtest.auswahl_am(self.kurse, self.uni, self.profil_mit(100), STICHTAG, kz=self.kz)
        with mock.patch.object(bewertung, "lade_recherche", side_effect=AssertionError("keine Recherche im Backtest")):
            nachher = backtest.auswahl_am(self.kurse, self.uni, self.profil_mit(100), STICHTAG, kz=self.kz)
        self.assertEqual(vorher, nachher)
        self.assertIn("ANL1", [p["ticker"] for p in nachher["picks"]])     # ohne Tipp: wie bisher

    def test_schluessel_deckt_die_regel_ab(self):
        heute = np.datetime64("2019-06-01")
        k1 = backtest.schluessel(self.kurse, self.uni, self.profil_mit(1.0), self.zins, heute)
        k2 = backtest.schluessel(self.kurse, self.uni, self.profil_mit(2.0), self.zins, heute)
        self.assertNotEqual(k1, k2)
        # Die Regel steckt in empfehlung.auswahl – diese Funktion ist Teil des Fingerabdrucks
        self.assertIn("gleichstand", inspect.getsource(empfehlung.auswahl))
        self.assertIn("empfehlung.auswahl", inspect.getsource(backtest.schluessel))


class TestBerichtTeil(MitSynthBewertung):
    def test_html_karten(self):
        bw = self.bw({"anleihen": "ANL2"})
        p = self.profil_mit(100)
        g, w, final, _, _, _ = empfehlung.paket_waehlen(bw, self.kz, p)
        ab = bewertung.abteilungen(bw["anlagen"], bw["rangliste"], bw["recherche"])
        html = empfehlung.abteilungen_html(ab, g, w, final, bw, p)
        self.assertEqual(len(re.findall(r'class="abteil( breit)?"', html)), 4)
        self.assertIn("Gleichstand-Regel angewendet", html)
        self.assertIn("Tipp der Abteilung", html)
        self.assertIn('aria-label="Vertrauen 3 von 5"', html)
        self.assertIn("IM PAKET", html)
        self.assertIn("nicht im Paket", html)                     # Krypto/Immobilien sind nicht dabei
        self.assertIn("Noch keine Ranglisten", empfehlung.abteilungen_html([], g, w, final, bw, p))


if __name__ == "__main__":
    unittest.main()
