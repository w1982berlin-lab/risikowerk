"""lernen.py (Lern-Abteilung) – Abnahme-Regel, Sicherheits-Grenzen, Varianten, Historie.
Komplett ohne Internet: erfundene Kurse und ein erfundener Zins, Dateien nur im Temp-Ordner."""
import copy
import datetime as dt
import json
import os
import tempfile
import unittest
from unittest import mock

import numpy as np

import hilfe  # noqa: F401  (Projektordner in sys.path)
import daten
import empfehlung
import lernen
import risiko
from test_backtest import synthetische_kurse, synthetisches_universum, synthetischer_zins


def m(ziel, absturz=-0.20, verlust=-0.10, n=10):
    return {"anzahl": n, "von": "2018-01-01", "bis": "2020-01-01", "rendite_mittel": 0.05, "sharpe": ziel - absturz,
            "schlimmster_absturz": absturz, "verlust_mittel": verlust, "ziel": ziel}


class TestAbnahmeRegel(unittest.TestCase):
    basis = {"training": m(0.30), "bestaetigung": m(0.50)}

    def test_nur_im_training_besser_wird_abgelehnt(self):
        ok, gruende = lernen.entscheiden(self.basis, {"training": m(0.60), "bestaetigung": m(0.52)})
        self.assertFalse(ok)
        self.assertEqual([(g["test"], g["art"]) for g in gruende], [("bestaetigung", "schwelle")])

    def test_nur_in_bestaetigung_besser_wird_abgelehnt(self):
        ok, gruende = lernen.entscheiden(self.basis, {"training": m(0.31), "bestaetigung": m(0.90)})
        self.assertFalse(ok)
        self.assertEqual(gruende[0]["test"], "training")

    def test_in_beiden_klar_besser_wird_angenommen(self):
        ok, gruende = lernen.entscheiden(self.basis, {"training": m(0.36), "bestaetigung": m(0.56)})
        self.assertTrue(ok, gruende)
        self.assertEqual(gruende, [])

    def test_schwelle_genau_erreicht(self):
        ok, _ = lernen.entscheiden(self.basis, {"training": m(0.35), "bestaetigung": m(0.55)}, schwelle=0.05)
        self.assertTrue(ok)
        ok, _ = lernen.entscheiden(self.basis, {"training": m(0.35), "bestaetigung": m(0.549)}, schwelle=0.05)
        self.assertFalse(ok)

    def test_groesserer_absturz_wird_abgelehnt(self):
        ok, gruende = lernen.entscheiden(self.basis, {"training": m(0.9), "bestaetigung": m(0.9, absturz=-0.25)})
        self.assertFalse(ok)
        self.assertIn(("bestaetigung", "absturz"), [(g["test"], g["art"]) for g in gruende])
        ok, _ = lernen.entscheiden(self.basis, {"training": m(0.9), "bestaetigung": m(0.9, absturz=-0.205)})
        self.assertTrue(ok)                                                # innerhalb der Toleranz (1 %-Punkt)

    def test_groesserer_typischer_verlust_wird_abgelehnt(self):
        ok, gruende = lernen.entscheiden(self.basis, {"training": m(0.9, verlust=-0.13), "bestaetigung": m(0.9)})
        self.assertFalse(ok)
        self.assertIn(("training", "verlust_mittel"), [(g["test"], g["art"]) for g in gruende])

    def test_nicht_rechenbar_wird_abgelehnt(self):
        ok, gruende = lernen.entscheiden(self.basis, {"training": m(0.9), "bestaetigung": None})
        self.assertFalse(ok)
        self.assertEqual(gruende[0]["art"], "fehlt")

    def test_saetze(self):
        alt = {k: 0 for k in lernen.PARAMETER}
        neu = dict(alt, trend_deckel=0.9)
        self.assertIn("keine Variante", lernen.satz(False, [], alt, alt, self.basis, self.basis))
        b = {"training": m(0.36), "bestaetigung": m(0.56)}
        self.assertTrue(lernen.satz(True, [], alt, neu, self.basis, b).startswith("Neue Regel übernommen, weil"))
        s = lernen.satz(False, [{"test": "bestaetigung", "art": "schwelle", "text": ""}], alt, neu, self.basis, b)
        self.assertIn("Verbesserung im zweiten Test nicht hielt", s)
        s = lernen.satz(False, [{"test": "bestaetigung", "art": "absturz", "text": ""}], alt, neu, self.basis, b)
        self.assertIn("größere Verluste", s)


class TestVariantenUndGrenzen(unittest.TestCase):
    def setUp(self):
        self.profil = daten.lade_profil()
        self.basis = lernen.parameter_lesen(self.profil)

    def test_varianten_gueltig_und_eindeutig(self):
        liste = lernen.kandidaten(self.basis, 48, 2026)
        self.assertEqual(len(liste), 48)
        self.assertEqual(liste[0], self.basis)                             # die heutigen Werte sind immer dabei
        self.assertEqual(len({json.dumps(p, sort_keys=True) for p in liste}), 48)
        for p in liste:
            self.assertTrue(lernen.gueltig(p, self.basis), p)
            self.assertEqual(sum(p[k] for k in lernen.GEWICHTE + lernen.FEST), 100)
            self.assertEqual(p["recherche"], self.basis["recherche"])     # Recherche bleibt fest
            for k in lernen.GEWICHTE:
                self.assertIsInstance(p[k], int)
                self.assertLessEqual(abs(p[k] - self.basis[k]), lernen.GEWICHT_MAX_ABWEICHUNG)
                self.assertGreaterEqual(p[k], lernen.GEWICHT_MIN)

    def test_varianten_immer_gleich(self):
        self.assertEqual(lernen.kandidaten(self.basis, 30, 7), lernen.kandidaten(self.basis, 30, 7))

    def test_sicherheits_grenzen_werden_nie_geaendert(self):
        for p in lernen.kandidaten(self.basis, 48, 2026):
            neu = lernen.profil_mit(self.profil, p)
            self.assertTrue(lernen.geschuetztes_gleich(self.profil, neu))
            self.assertEqual(neu["max_anteil_klasse"], self.profil["max_anteil_klasse"])
            self.assertEqual(neu["max_anteil_klasse"]["krypto"], 10)
            self.assertEqual(neu["filter"], self.profil["filter"])
            self.assertEqual(neu["paket_regeln"], self.profil["paket_regeln"])
        self.assertEqual(self.profil, daten.lade_profil())                 # Original unverändert

    def test_waechter_erkennt_verbotene_aenderung(self):
        neu = copy.deepcopy(self.profil)
        neu["max_anteil_klasse"]["krypto"] = 20
        self.assertFalse(lernen.geschuetztes_gleich(self.profil, neu))
        neu = copy.deepcopy(self.profil)
        neu["score_gewichte"]["recherche"] = 5
        self.assertFalse(lernen.geschuetztes_gleich(self.profil, neu))
        neu = copy.deepcopy(self.profil)
        neu["score_gewichte"]["trend"] = 99                                # erlaubte Stellschraube
        self.assertTrue(lernen.geschuetztes_gleich(self.profil, neu))

    def test_gueltig_lehnt_falsches_ab(self):
        b = self.basis
        self.assertFalse(lernen.gueltig(dict(b, trend=b["trend"] + 5), b))                 # Summe 105
        self.assertFalse(lernen.gueltig(dict(b, trend=b["trend"] + 5, recherche=b["recherche"] - 5), b))
        self.assertFalse(lernen.gueltig(dict(b, trend_deckel=1.5), b))
        self.assertFalse(lernen.gueltig(dict(b, waehrung_abzug=-1), b))
        self.assertTrue(lernen.gueltig(dict(b), b))


def perioden_reihe(n=32, von="2018-01-01"):
    out = []
    for i in range(n):
        s = (np.datetime64(von, "M") + np.timedelta64(3 * i, "M")).astype("datetime64[D]")
        e = (np.datetime64(von, "M") + np.timedelta64(3 * i + 12, "M")).astype("datetime64[D]")
        out.append({"stichtag": str(s), "ende": str(e), "rendite": {"risikowerk": 0.01 * i},
                    "max_verlust": {"risikowerk": -0.01 * (i % 5)}})
    return out


class TestAufteilenUndMessen(unittest.TestCase):
    def test_training_vor_bestaetigung_ohne_ueberschneidung(self):
        tr, be, ab = lernen.aufteilen(perioden_reihe(), 0.33)
        self.assertEqual(len(be), 11)
        self.assertEqual(len(tr) + len(be) + len(ab), 32)
        self.assertTrue(all(p["ende"] <= be[0]["stichtag"] for p in tr))  # kein Zeitraum ragt in den 2. Test
        self.assertEqual(len(ab), 3)                                       # 12 Monate Haltezeit / 3 Monate Abstand
        self.assertEqual(tr[-1]["stichtag"], "2022-04-01")
        self.assertEqual(be[0]["stichtag"], "2023-04-01")

    def test_zu_wenige(self):
        tr, be, ab = lernen.aufteilen(perioden_reihe(3))
        self.assertEqual((tr, be), ([], []))

    def test_messen_bekannte_zahlen(self):
        per = perioden_reihe(6)
        with risiko.zins_vorgeladen(None):                                 # kein Zins geladen -> 2 % Annahme
            k = lernen.messen(per, strafe_absturz=1.0)
        r = np.array([0.01 * i for i in range(6)])
        rf = []
        for p in per:
            tage = (np.datetime64(p["ende"]) - np.datetime64(p["stichtag"])).astype(int)
            rf.append(1.02 ** (tage / 365.25) - 1)
        ueber = r - np.array(rf)
        sharpe = ueber.mean() / ueber.std(ddof=1)
        self.assertAlmostEqual(k["sharpe"], round(sharpe, 4))
        self.assertAlmostEqual(k["schlimmster_absturz"], -0.04)
        self.assertAlmostEqual(k["verlust_mittel"], round(-np.mean([0, .01, .02, .03, .04, 0]), 6))
        self.assertAlmostEqual(k["ziel"], round(round(sharpe, 4) - 0.04, 4), places=3)
        self.assertEqual(k["anzahl"], 6)

    def test_messen_lehnt_luecken_ab(self):
        per = perioden_reihe(6)
        per[2]["rendite"] = {}
        with risiko.zins_vorgeladen(None):
            self.assertIsNone(lernen.messen(per))


class MitSynthetischerWelt(unittest.TestCase):
    """Erfundene Kurse 2005..2026, Stichtage ab 2010 -> genug Zeiträume für Training und Bestätigung."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.enterContext(risiko.zins_vorgeladen(synthetischer_zins("2004-01", "2026-12")))
        self.kurse = synthetische_kurse("2005-01-01", "2020-01-01")
        self.uni = synthetisches_universum()
        p = copy.deepcopy(daten.lade_profil())
        p["pruefung"]["erster_stichtag"] = "2010-01-01"
        p["pruefung"]["abstand_monate"] = 6
        p.setdefault("lernen", {})["kandidaten"] = 6
        self.profil = p
        self.heute = np.datetime64("2020-01-01")


class TestLernrunde(MitSynthetischerWelt):
    def test_historie_eintrag_gueltig(self):
        erg, neu = lernen.lernrunde(self.kurse, self.uni, self.profil, self.heute, melde=lambda *_: None)
        json.dumps(erg, ensure_ascii=False)                                # muss als JSON speicherbar sein
        for f in ("datum", "zeit", "entscheidung", "grund", "alt", "neu", "bester_kandidat", "training", "bestaetigung",
                  "kandidaten", "regel", "pruefpunkte", "profil_hash_alt", "profil_hash_neu", "dauer_sek"):
            self.assertIn(f, erg)
        self.assertIn(erg["entscheidung"], {"uebernommen", "behalten"})
        self.assertEqual(erg["kandidaten"], 6)
        for p in (erg["alt"], erg["neu"], erg["bester_kandidat"]):
            self.assertEqual(sum(p[k] for k in lernen.GEWICHTE + lernen.FEST), 100)
        self.assertTrue(lernen.geschuetztes_gleich(self.profil, neu))
        self.assertTrue(erg["training"]["bis"] < erg["bestaetigung"]["von"])
        if erg["entscheidung"] == "behalten":
            self.assertEqual(erg["neu"], erg["alt"])
            self.assertEqual(neu, self.profil)
        else:
            self.assertEqual(erg["neu"], erg["bester_kandidat"])
        self.assertIsInstance(erg["grund"], str)
        self.assertTrue(erg["grund"].startswith(("Neue Regel übernommen", "Nichts geändert")))

    def test_html_zeigt_entscheidung(self):
        erg, _ = lernen.lernrunde(self.kurse, self.uni, self.profil, self.heute, melde=lambda *_: None)
        html = empfehlung.lernen_html([erg], self.profil)
        self.assertIn("Test 1: Training", html)
        self.assertIn("Test 2: Bestätigung", html)
        self.assertIn("Nichts geändert" if erg["entscheidung"] == "behalten" else "Neue Regel übernommen", html)
        self.assertIn("Noch keine Lern-Runde", empfehlung.lernen_html([], self.profil))

    def test_bei_ablehnung_bleibt_profil(self):
        """Ist jede Variante nur im Training besser, wird nichts übernommen."""
        echt = lernen.messen
        zaehler = {"n": 0}

        def manipuliert(perioden, strafe_absturz=1.0, strategie="risikowerk"):
            k = echt(perioden, strafe_absturz, strategie)
            zaehler["n"] += 1
            nr = (zaehler["n"] - 1) // 2                                   # je Variante: Training, dann Bestätigung
            if k and nr > 0:
                k = dict(k, ziel=k["ziel"] + (1.0 if zaehler["n"] % 2 == 1 else -1.0))
            return k
        with mock.patch.object(lernen, "messen", side_effect=manipuliert):
            erg, neu = lernen.lernrunde(self.kurse, self.uni, self.profil, self.heute, melde=lambda *_: None)
        self.assertEqual(erg["entscheidung"], "behalten")
        self.assertEqual(neu, self.profil)
        self.assertIn("bestaetigung", {g["test"] for g in erg["pruefpunkte"]})


class TestDateien(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d = self.tmp.name
        self.profil_pfad = os.path.join(d, "profil.json")
        self.historie = os.path.join(d, "lernen", "historie.jsonl")
        self.sicherung = os.path.join(d, "lernen", "sicherung")
        self.profil = daten.lade_profil()
        with open(self.profil_pfad, "w", encoding="utf-8") as f:
            f.write(json.dumps(self.profil, indent=2, ensure_ascii=False))
        for name, wert in (("PROFIL", self.profil_pfad), ("HISTORIE", self.historie), ("SICHERUNG", self.sicherung)):
            self.enterContext(mock.patch.object(lernen, name, wert))
        self.enterContext(mock.patch.object(lernen.daten, "lade_profil", lambda: copy.deepcopy(self.profil)))
        self.enterContext(mock.patch.object(lernen.daten, "lade_kurse_eur", lambda **_: ({"X": 1}, [])))

    def ergebnis(self, entscheidung):
        alt = lernen.parameter_lesen(self.profil)
        neu = dict(alt, trend_deckel=0.9) if entscheidung == "uebernommen" else alt
        return {"datum": daten.heute(), "entscheidung": entscheidung, "grund": "Test", "alt": alt, "neu": neu,
                "bester_kandidat": dict(alt, trend_deckel=0.9), "aenderungen_bester": {}, "kandidaten": 2, "rechenbar": 2,
                "im_training_klar_besser": 1, "im_training_riskanter": 0,
                "training": {"von": "a", "bis": "b", "anzahl": 1, "alt": m(0.1), "kandidat": m(0.2)},
                "bestaetigung": {"von": "c", "bis": "d", "anzahl": 1, "alt": m(0.1), "kandidat": m(0.2)}}, \
            lernen.profil_mit(self.profil, neu)

    def test_uebernommen_schreibt_profil_sicherung_und_historie(self):
        with mock.patch.object(lernen, "lernrunde", return_value=self.ergebnis("uebernommen")), \
             mock.patch("builtins.print"):
            lernen.main()
        with open(self.profil_pfad, encoding="utf-8") as f:
            neu = json.load(f)
        self.assertEqual(neu["rueckblick"]["trend_deckel"], 0.9)
        self.assertEqual(neu["max_anteil_klasse"], self.profil["max_anteil_klasse"])
        dateien = os.listdir(self.sicherung)
        self.assertEqual(len(dateien), 1)
        with open(os.path.join(self.sicherung, dateien[0]), encoding="utf-8") as f:
            self.assertEqual(json.load(f), self.profil)                    # Sicherung = alte Fassung
        h = lernen.historie_lesen(self.historie)
        self.assertEqual(len(h), 1)
        self.assertEqual(h[0]["entscheidung"], "uebernommen")
        self.assertIn("sicherung", h[0]["sicherung"])

    def test_behalten_aendert_nichts(self):
        with open(self.profil_pfad, encoding="utf-8") as f:
            vorher = f.read()
        with mock.patch.object(lernen, "lernrunde", return_value=self.ergebnis("behalten")), \
             mock.patch("builtins.print"):
            lernen.main()
        with open(self.profil_pfad, encoding="utf-8") as f:
            self.assertEqual(f.read(), vorher)
        self.assertFalse(os.path.exists(self.sicherung))
        self.assertEqual(lernen.historie_lesen(self.historie)[0]["entscheidung"], "behalten")

    def test_trocken_schreibt_nichts(self):
        with mock.patch.object(lernen, "lernrunde", return_value=self.ergebnis("uebernommen")), \
             mock.patch("builtins.print"):
            lernen.main(trocken=True)
        self.assertFalse(os.path.exists(self.historie))
        self.assertFalse(os.path.exists(self.sicherung))

    def test_falls_faellig_nur_nach_abstand(self):
        heute = dt.date.fromisoformat(daten.heute())
        os.makedirs(os.path.dirname(self.historie), exist_ok=True)
        with open(self.historie, "w", encoding="utf-8") as f:
            f.write(json.dumps({"datum": (heute - dt.timedelta(days=2)).isoformat(), "entscheidung": "behalten"}) + "\n")
        with mock.patch.object(lernen, "main") as haupt, mock.patch("builtins.print"):
            lernen.falls_faellig()
            haupt.assert_not_called()
        with open(self.historie, "w", encoding="utf-8") as f:
            f.write(json.dumps({"datum": (heute - dt.timedelta(days=7)).isoformat(), "entscheidung": "behalten"}) + "\n")
        with mock.patch.object(lernen, "main") as haupt, mock.patch("builtins.print"):
            lernen.falls_faellig()
            haupt.assert_called_once()

    def test_falls_faellig_ohne_historie(self):
        with mock.patch.object(lernen, "main") as haupt, mock.patch("builtins.print"):
            lernen.falls_faellig()
            haupt.assert_called_once()

    def test_kaputte_historie_zeilen(self):
        os.makedirs(os.path.dirname(self.historie), exist_ok=True)
        with open(self.historie, "w", encoding="utf-8") as f:
            f.write('{kaputt\n{"datum": "2026-01-01", "entscheidung": "behalten"}\n[]\n')
        self.assertEqual(len(lernen.historie_lesen(self.historie)), 1)


class TestEchtesProfil(unittest.TestCase):
    def test_profil_gewichte_summe_100_und_lern_einstellungen(self):
        p = daten.lade_profil()
        self.assertEqual(sum(p["score_gewichte"].values()), 100)
        e = lernen.einstellungen(p)
        self.assertGreaterEqual(e["abstand_tage"], 1)
        self.assertGreater(e["schwelle_ziel"], 0)
        self.assertEqual(p["max_anteil_klasse"]["krypto"], 10)


if __name__ == "__main__":
    unittest.main()
