"""Phase 7b: Kaufbarkeit (PRIIPs/KID) und Rendite bis Fälligkeit bei Anleihen.

- universum.json: jede Anlage hat domizil / kaufbar_eu / kaufbar_hinweis (passend zur ISIN)
- Regel: nicht kaufbare Anlagen werden nie empfohlen, bleiben aber in Tabellen und Abteilungen sichtbar
- Feld rendite_bis_faelligkeit in recherche/anleihen.json wird vorsichtig geprüft
- Prüf-Abteilung (Zeitmaschine) nutzt die heutige Rendite bis Fälligkeit nie (kein Blick in die Zukunft)
Komplett ohne Internet: erfundene Kurse, erfundener Zins, Recherche-Dateien im Temp-Ordner."""
import copy
import datetime as dt
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

import numpy as np

import hilfe
import backtest
import bewertung
import daten
import empfehlung
from test_backtest import MitTestZins, STICHTAG

HEUTE = dt.date.today()
URL = "https://www.ishares.com/de/privatanleger/de/produkte/251778/"


def profil_ab_2012(profil):
    """Zeitmaschine über die erfundenen Kurse (2005–2019): Stichtage ab 2012, Vergleiche = erfundene ETFs."""
    p = copy.deepcopy(profil)
    p["pruefung"].update(erster_stichtag="2012-01-01", vergleich_welt="AKT1", vergleich_anleihen="ANL1")
    return p


class TestUniversum(unittest.TestCase):
    """Die echte universum.json: Pflichtfelder vollständig und in sich stimmig."""

    def setUp(self):
        with open(os.path.join(hilfe.PROJEKT, "universum.json"), encoding="utf-8") as f:
            self.anlagen = json.load(f)["anlagen"]

    def test_alle_haben_domizil_und_kaufbarkeit(self):
        for a in self.anlagen:
            with self.subTest(a["ticker"]):
                self.assertIsInstance(a.get("domizil"), str)
                self.assertTrue(a["domizil"].strip())
                self.assertIsInstance(a.get("kaufbar_eu"), bool)          # echtes true/false, kein Text
                self.assertIsInstance(a.get("kaufbar_hinweis"), str)
                self.assertGreater(len(a["kaufbar_hinweis"].strip()), 10)

    def test_isin_passt_zum_domizil(self):
        for a in self.anlagen:
            if a.get("isin"):
                with self.subTest(a["ticker"]):
                    self.assertRegex(a["isin"], r"^[A-Z]{2}[A-Z0-9]{9}\d$")
                    self.assertEqual(a["isin"][:2], a["domizil"])

    def test_us_fonds_nicht_kaufbar_ucits_kaufbar(self):
        for a in self.anlagen:
            with self.subTest(a["ticker"]):
                if a["domizil"] == "US":
                    self.assertFalse(a["kaufbar_eu"])
                if a["domizil"] in ("IE", "DE", "LU", "NL"):
                    self.assertTrue(a["kaufbar_eu"])
        krypto = [a for a in self.anlagen if a["klasse"] == "krypto"]
        self.assertTrue(krypto and all(a["kaufbar_eu"] for a in krypto))
        self.assertTrue(all("MiCA" in a["kaufbar_hinweis"] for a in krypto))

    def test_jede_klasse_hat_kaufbare_anlagen(self):
        for kl in bewertung.KLASSEN:
            with self.subTest(kl):
                self.assertTrue(any(a["kaufbar_eu"] for a in self.anlagen if a["klasse"] == kl))

    def test_vergleichs_etf_der_pruefung_ist_kaufbar(self):
        p = daten.lade_profil()["pruefung"]
        kaufbar = {a["ticker"]: a["kaufbar_eu"] for a in self.anlagen}
        self.assertTrue(kaufbar[p["vergleich_welt"]])
        self.assertTrue(kaufbar[p["vergleich_anleihen"]])


class MitKaufbarkeit(MitTestZins):
    """Synthetische Welt (7 Anlagen) – der beste Aktien-ETF ist 'nicht kaufbar'."""

    def setUp(self):
        super().setUp()
        self.recherche = {k: bewertung.leere_recherche(k) for k in bewertung.KLASSEN}
        kz0 = backtest.kennzahlen_am(self.kurse, self.uni, STICHTAG)
        erg0, rl0 = bewertung.bewerte(kz0, self.profil, self.recherche)
        bw0 = {"anlagen": erg0, "rangliste": rl0, "recherche": self.recherche}
        self.ohne_regel = empfehlung.paket_waehlen(bw0, kz0, self.profil)[0]
        # der gewählte Aktien-Titel wird "nicht kaufbar" (z. B. ein US-ETF)
        self.gesperrt = next(t for t in self.ohne_regel if erg0[t]["klasse"] == "aktien")
        for a in self.uni["anlagen"]:
            a.update(domizil="IE", kaufbar_eu=True, kaufbar_hinweis="UCITS")
            if a["ticker"] == self.gesperrt:
                a.update(domizil="US", kaufbar_eu=False, kaufbar_hinweis="US-Fonds ohne Basisinformationsblatt")
        self.kz = backtest.kennzahlen_am(self.kurse, self.uni, STICHTAG)
        self.ergebnis, self.rangliste = bewertung.bewerte(self.kz, self.profil, self.recherche)
        self.bw = {"anlagen": self.ergebnis, "rangliste": self.rangliste, "recherche": self.recherche}


class TestKaufbarkeitsRegel(MitKaufbarkeit):
    def test_nicht_kaufbar_wird_nie_empfohlen(self):
        g, w, *_ = empfehlung.paket_waehlen(self.bw, self.kz, self.profil)
        self.assertNotIn(self.gesperrt, g)
        self.assertEqual(len(g), 3)
        self.assertEqual(sum(w), 100)
        self.assertIn("aktien", {self.ergebnis[t]["klasse"] for t in g})   # Ersatz aus derselben Klasse

    def test_bleibt_in_der_bewertung_sichtbar(self):
        b = self.ergebnis[self.gesperrt]
        self.assertIn(self.gesperrt, self.rangliste)
        self.assertTrue(b["nur_vergleich"])
        self.assertFalse(b["kaufbar_eu"])
        self.assertEqual(b["domizil"], "US")
        self.assertIsNotNone(b["score"])

    def test_regel_aus_profil_abschaltbar(self):
        p = copy.deepcopy(self.profil)
        p["kaufbarkeit"]["nur_kaufbare_empfehlen"] = False
        erg, rl = bewertung.bewerte(self.kz, p, self.recherche)
        self.assertFalse(erg[self.gesperrt]["nur_vergleich"])
        g = empfehlung.paket_waehlen({"anlagen": erg, "rangliste": rl, "recherche": self.recherche}, self.kz, p)[0]
        self.assertEqual(g, self.ohne_regel)
        self.assertTrue(bewertung.nur_kaufbare_empfehlen({}))                   # Standard: an

    def test_abteilungen_podest_nur_kaufbare_rest_als_vergleich(self):
        ab = bewertung.abteilungen(self.ergebnis, self.rangliste, self.recherche)
        akt = ab[0]
        self.assertNotIn(self.gesperrt, [p["ticker"] for p in akt["top3"]])
        self.assertNotIn(self.gesperrt, [p["ticker"] for p in akt["je_klasse"]["aktien"]])
        vgl = akt["vergleich"]["aktien"]
        self.assertEqual([p["ticker"] for p in vgl], [self.gesperrt])
        self.assertFalse(vgl[0]["kaufbar_eu"])
        self.assertTrue(any(a["art"] == "kaufbar" for a in vgl[0]["abzuege"]))
        self.assertEqual(akt["anzahl_bewertet"], 2)                              # gezählt wird weiter alles

    def test_tipp_auf_nicht_kaufbare_wirkt_nicht(self):
        rech = copy.deepcopy(self.recherche)
        rech["aktien"]["abteilungs_empfehlung"] = {"ticker": self.gesperrt, "begruendung": "x", "vertrauen": 5,
                                                   "gegenargumente": [], "zaehlt": True}
        bw = dict(self.bw, recherche=rech)
        p = copy.deepcopy(self.profil)
        p.setdefault("abteilungen", {})["gleichstand_punkte"] = 100
        g = empfehlung.paket_waehlen(bw, self.kz, p)[0]
        self.assertNotIn(self.gesperrt, g)
        tipp = bewertung.abteilungen(self.ergebnis, self.rangliste, rech)[0]["abteilungs_empfehlungen"][0]
        self.assertTrue(tipp["nur_vergleich"])
        self.assertIsNone(tipp["platz_in_klasse"])

    def test_html_badges_und_graue_zeile(self):
        g, w, final, *_ = empfehlung.paket_waehlen(self.bw, self.kz, self.profil)
        tab = empfehlung.tabelle_html(self.kz, self.bw, g)
        self.assertIn("nicht in der EU kaufbar", tab)
        self.assertIn('class="vgl"', tab)
        self.assertIn("VERGLEICH", tab)
        self.assertIn('class="kb ja"', tab)
        ab = bewertung.abteilungen(self.ergebnis, self.rangliste, self.recherche)
        html = empfehlung.abteilungen_html(ab, g, w, final, self.bw, self.profil)
        self.assertIn("Zum Vergleich", html)
        self.assertIn(self.gesperrt, html)
        self.assertIn("kaufbar", html)
        regeln = empfehlung.regel_saetze(self.profil)
        self.assertIn("in der EU kaufen", regeln)
        self.assertIn("Rendite bis Fälligkeit", regeln)

    def test_badge_texte(self):
        self.assertIn("kaufbar", empfehlung.kauf_badge({"kaufbar_eu": True}))
        self.assertIn("nicht in der EU kaufbar", empfehlung.kauf_badge({"kaufbar_eu": False}))
        self.assertIn("Fondssitz: USA", empfehlung.kauf_badge({"kaufbar_eu": False, "domizil": "US"}))
        self.assertNotIn("data-tip", empfehlung.kauf_badge({"kaufbar_eu": True}, tip=False))

    def test_zeitmaschine_waehlt_nie_nicht_kaufbare(self):
        perioden = backtest.perioden_rechnen(self.kurse, self.uni, profil_ab_2012(self.profil), np.datetime64("2019-01-01"))
        self.assertGreater(len(perioden), 10)
        for p in perioden:
            self.assertNotIn(self.gesperrt, [x["ticker"] for x in p["picks"]])
        a = backtest.auswahl_am(self.kurse, self.uni, self.profil, STICHTAG, kz=self.kz)
        self.assertIn(self.gesperrt, a["geeignet"])
        self.assertNotIn(self.gesperrt, a["empfehlbar"])
        mischung = backtest.vergleichs_gewichte(a, self.profil["pruefung"], self.kurse, self.uni)["mischung"]
        self.assertNotIn(self.gesperrt, mischung)
        self.assertAlmostEqual(sum(mischung.values()), 1.0)


class TestRenditeBisFaelligkeitEinlesen(unittest.TestCase):
    """Feld 'rendite_bis_faelligkeit' in recherche/anleihen.json – kaputt/alt/ungeprüft -> ignoriert."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="rw_ytm_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        p = mock.patch.object(daten, "RECHERCHE", self.tmp)
        p.start()
        self.addCleanup(p.stop)

    def lade(self, ytm, klasse="anleihen", skeptiker=True):
        inhalt = {"klasse": klasse, "stand": HEUTE.isoformat(),
                  "anlagen": [{"ticker": "EXHE.DE", "stimmung": 0, "begruendung": "x", "rendite_bis_faelligkeit": ytm}],
                  "quellen": [{"titel": "iShares", "url": URL, "datum": HEUTE.isoformat()}],
                  "geprueft_von_skeptiker": skeptiker}
        with open(os.path.join(self.tmp, f"{klasse}.json"), "w", encoding="utf-8") as f:
            json.dump(inhalt, f)
        r = bewertung.lade_recherche(klasse, {"anlagen": []})
        return r["anlagen"]["EXHE.DE"].get("rendite_bis_faelligkeit"), r["warnungen"]

    def gut(self, **x):
        d = {"wert": 3.43, "stand": (HEUTE - dt.timedelta(days=4)).isoformat(), "quelle_url": URL}
        d.update(x)
        return d

    def test_gueltig(self):
        y, w = self.lade(self.gut())
        self.assertEqual(y, {"wert": 3.43, "stand": (HEUTE - dt.timedelta(days=4)).isoformat(), "quelle_url": URL})
        self.assertEqual(w, [])

    def test_grenzen_des_erlaubten(self):
        for wert in (0, 15, 0.0, 15.0):
            self.assertIsNotNone(self.lade(self.gut(wert=wert))[0], wert)
        self.assertIsNotNone(self.lade(self.gut(stand=(HEUTE - dt.timedelta(days=45)).isoformat()))[0])
        self.assertIsNotNone(self.lade(self.gut(stand=HEUTE.isoformat()))[0])

    def test_ohne_feld_keine_warnung(self):
        y, w = self.lade(None)
        self.assertIsNone(y)
        self.assertEqual(w, [])

    def ignoriert(self, ytm, text, **kw):
        y, w = self.lade(ytm, **kw)
        self.assertIsNone(y)
        self.assertTrue(any("Rendite bis Fälligkeit" in x and "ignoriert" in x and text in x for x in w), w)

    def test_kaputte_werte(self):
        self.ignoriert("3,43 %", "kein Objekt")
        self.ignoriert([3.43], "kein Objekt")
        for wert in ("3.43", True, None, float("nan"), float("inf")):
            self.ignoriert(self.gut(wert=wert), "keine Zahl")
        for wert in (-0.01, 15.01, 343):
            self.ignoriert(self.gut(wert=wert), "nicht zwischen")

    def test_datum(self):
        self.ignoriert(self.gut(stand=(HEUTE - dt.timedelta(days=46)).isoformat()), "Tage alt")
        self.ignoriert(self.gut(stand=(HEUTE + dt.timedelta(days=1)).isoformat()), "Zukunft")
        for stand in ("18.12.2026", "", None, "2026-13-01", 20261218):
            self.ignoriert(self.gut(stand=stand), "Datum")

    def test_quelle(self):
        for url in (None, "", "www.ishares.com", "ftp://x", "https://mit leerzeichen"):
            self.ignoriert(self.gut(quelle_url=url), "Quelle")

    def test_nur_mit_skeptiker(self):
        self.ignoriert(self.gut(), "Skeptiker", skeptiker=False)

    def test_nur_fuer_anleihen(self):
        self.ignoriert(self.gut(), "nur für Anleihen", klasse="aktien")

    def test_echte_anleihen_datei_ohne_warnung(self):
        with mock.patch.object(daten, "RECHERCHE", os.path.join(hilfe.PROJEKT, "recherche")):
            r = bewertung.lade_recherche("anleihen")
        self.assertFalse([w for w in r["warnungen"] if "Rendite bis Fälligkeit" in w and "Tage alt" not in w])


class TestZinsTest(MitTestZins):
    """bewerte(): Anleihe mit schwacher Vergangenheit, aber guter heutiger Rendite bis Fälligkeit."""

    def setUp(self):
        super().setUp()
        self.kz = backtest.kennzahlen_am(self.kurse, self.uni, STICHTAG)
        z = self.kz["anlagen"]["ANL1"]
        z["rendite_pa"] = z["risikofrei"] - 0.01                 # Vergangenheit: unter dem sicheren Zins
        self.zins_heute = z["risikofrei_aktuell"]
        self.assertIsNotNone(self.zins_heute)

    def recherche(self, wert):
        rech = {k: bewertung.leere_recherche(k) for k in bewertung.KLASSEN}
        if wert is not None:
            rech["anleihen"]["anlagen"]["ANL1"] = {
                "stimmung": 0, "begruendung": "", "risiken": [], "chancen": [],
                "rendite_bis_faelligkeit": {"wert": wert, "stand": HEUTE.isoformat(), "quelle_url": URL}}
        return rech

    def test_risikofrei_aktuell_ist_letzter_bekannter_wert(self):
        tage, werte, _ = self.zins
        ende = np.datetime64(self.kz["anlagen"]["ANL1"]["ende"], "D")
        i = int(np.searchsorted(tage, ende, side="right")) - 1   # letzter Wert am oder vor dem letzten Kurs
        self.assertAlmostEqual(self.zins_heute, werte[i] / 100)

    def test_ohne_rendite_zaehlt_die_vergangenheit(self):
        erg, _ = bewertung.bewerte(self.kz, self.profil, self.recherche(None))
        self.assertTrue(erg["ANL1"]["unter_sicherem_zins"])
        self.assertEqual(erg["ANL1"]["zins_test"]["basis"], "vergangenheit")

    def test_rendite_ueber_dem_heutigen_zins(self):
        erg, _ = bewertung.bewerte(self.kz, self.profil, self.recherche(self.zins_heute * 100 + 0.5))
        b = erg["ANL1"]
        self.assertFalse(b["unter_sicherem_zins"])
        self.assertEqual(b["zins_test"]["basis"], "rendite_bis_faelligkeit")
        self.assertAlmostEqual(b["zins_test"]["zins"], self.zins_heute)
        self.assertIn("Rendite bis Fälligkeit heute", bewertung.zins_test_text(b))

    def test_rendite_unter_dem_heutigen_zins(self):
        erg, _ = bewertung.bewerte(self.kz, self.profil, self.recherche(max(0.0, self.zins_heute * 100 - 0.3)))
        self.assertTrue(erg["ANL1"]["unter_sicherem_zins"])

    def test_nicht_in_euro_oder_regel_aus_oder_keine_anleihe(self):
        rech = self.recherche(9.0)
        kz = copy.deepcopy(self.kz)
        kz["anlagen"]["ANL1"]["waehrung_original"] = "USD"
        self.assertTrue(bewertung.bewerte(kz, self.profil, rech)[0]["ANL1"]["unter_sicherem_zins"])
        p = copy.deepcopy(self.profil)
        p["filter"]["anleihen_rendite_bis_faelligkeit_nutzen"] = False
        self.assertTrue(bewertung.bewerte(self.kz, p, rech)[0]["ANL1"]["unter_sicherem_zins"])
        kz = copy.deepcopy(self.kz)
        kz["anlagen"]["ANL1"]["klasse"] = "gold"
        self.assertEqual(bewertung.zins_test(kz["anlagen"]["ANL1"], rech["anleihen"]["anlagen"]["ANL1"], self.profil)["basis"],
                         "vergangenheit")


class TestZeitmaschineOhneZukunftsRendite(MitTestZins):
    """Die Prüf-Abteilung darf die HEUTIGE Rendite bis Fälligkeit nie benutzen."""

    def setUp(self):
        super().setUp()
        self.tmp = tempfile.mkdtemp(prefix="rw_ytm_bt_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        inhalt = {"klasse": "anleihen", "stand": HEUTE.isoformat(), "geprueft_von_skeptiker": True,
                  "quellen": [{"titel": "iShares", "url": URL, "datum": HEUTE.isoformat()}],
                  "anlagen": [{"ticker": t, "stimmung": 0, "begruendung": "x",
                               "rendite_bis_faelligkeit": {"wert": w, "stand": HEUTE.isoformat(), "quelle_url": URL}}
                              for t, w in (("ANL1", 14.9), ("ANL2", 0.0))]}
        with open(os.path.join(self.tmp, "anleihen.json"), "w", encoding="utf-8") as f:
            json.dump(inhalt, f)

    def test_ergebnis_gleich_mit_und_ohne_rendite_datei(self):
        heute = np.datetime64("2019-01-01")
        profil = profil_ab_2012(self.profil)
        ohne = backtest.perioden_rechnen(self.kurse, self.uni, profil, heute)
        self.assertGreater(len(ohne), 10)
        with mock.patch.object(daten, "RECHERCHE", self.tmp):
            self.assertIn("rendite_bis_faelligkeit", bewertung.lade_recherche("anleihen")["anlagen"]["ANL1"])  # Datei wirkt
            mit = backtest.perioden_rechnen(self.kurse, self.uni, profil, heute)
        self.assertEqual([(p["stichtag"], p["picks"], p["rendite"]) for p in ohne],
                         [(p["stichtag"], p["picks"], p["rendite"]) for p in mit])

    def test_bewertung_im_backtest_nur_mit_vergangenheit(self):
        gesehen = []
        echt = bewertung.bewerte

        def spion(kz, profil, recherche, sz=None):
            erg, rl = echt(kz, profil, recherche, sz)
            gesehen.append((recherche, erg))
            return erg, rl
        with mock.patch.object(daten, "RECHERCHE", self.tmp), mock.patch.object(bewertung, "bewerte", spion):
            backtest.auswahl_am(self.kurse, self.uni, self.profil, STICHTAG)
        self.assertEqual(len(gesehen), 1)
        recherche, erg = gesehen[0]
        self.assertTrue(all(not r["anlagen"] for r in recherche.values()))       # keine Recherche, keine Rendite
        self.assertTrue(all(e["zins_test"]["basis"] == "vergangenheit" for e in erg.values()))

    def test_echter_lauf_wuerde_die_rendite_nutzen(self):
        """Gegenprobe: dieselbe Datei wirkt im echten Lauf – sonst bewiese der Test oben nichts."""
        kz = backtest.kennzahlen_am(self.kurse, self.uni, STICHTAG)
        with mock.patch.object(daten, "RECHERCHE", self.tmp):
            rech = {k: bewertung.lade_recherche(k, self.uni) for k in bewertung.KLASSEN}
        erg, _ = bewertung.bewerte(kz, self.profil, rech)
        self.assertEqual(erg["ANL1"]["zins_test"]["basis"], "rendite_bis_faelligkeit")
        self.assertTrue(erg["ANL2"]["unter_sicherem_zins"])                     # 0 % < heutiger Zins


if __name__ == "__main__":
    unittest.main()
