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


# ---------------------------------------------------------------- Rausch-Schwelle

def tage(n, von="2018-01-01"):
    return [str((np.datetime64(von, "M") + np.timedelta64(3 * i, "M")).astype("datetime64[D]")) for i in range(n)]


def ueberlappend(monate, n):
    """12-Monats-Werte alle 3 Monate aus Monatswerten -> je 4 Nachbarn überlappen (wie in der Zeitmaschine)."""
    return np.array([monate[3 * i:3 * i + 12].sum() for i in range(n)])


def kuenstlich(n=18, seed=1, drift=0.006):
    """Erfundene Reihe wie lernen.reihe: Ertrag über Zins (überlappend) und größter Verlust je Zeitraum."""
    rng = np.random.default_rng(seed)
    monate = rng.normal(drift, 0.04, 3 * n + 12)
    verlust = []
    for i in range(n):
        pfad = np.cumprod(1 + monate[3 * i:3 * i + 12])
        verlust.append(float(min(0.0, (pfad / np.maximum.accumulate(np.r_[1.0, pfad])[1:] - 1).min())))
    u = ueberlappend(monate, n)
    return {"stichtage": tage(n), "rendite": u + 0.02, "ueber": u, "verlust": np.array(verlust)}


def ziel(x, strafe=1.0):
    """Ziel-Punkte wie lernen.messen (ohne Runden)."""
    return float(lernen.ziel_ziehungen(x, np.arange(len(x["ueber"]))[None, :], strafe)[0])


def kennzahl(x):
    return {"ziel": ziel(x), "schlimmster_absturz": float(x["verlust"].min()), "verlust_mittel": float(x["verlust"].mean())}


E = dict(lernen.STANDARD)


def urteil(alt, neu, e=E, laenge=4, mit_rauschen=True):
    """entscheiden() für Training + Bestätigung aus erfundenen Reihen (alt/neu je {"training", "bestaetigung"})."""
    b = {t: kennzahl(alt[t]) for t in alt}
    k = {t: kennzahl(neu[t]) for t in neu}
    pr = None
    if mit_rauschen:
        pr = {t: lernen.pruefung_eines_tests(alt[t], neu[t], b[t], k[t], e, laenge, seed=[2026, i])
              for i, t in enumerate(("training", "bestaetigung"), start=1)}
    return lernen.entscheiden(b, k, e["schwelle_ziel"], e["toleranz_absturz"], pr)


class TestRauschSchwelle(unittest.TestCase):
    def test_ziehungen_bloecke_und_immer_gleich(self):
        a = lernen.ziehungen_indizes(11, 4, 500, 7)
        self.assertEqual(a.shape, (500, 11))
        np.testing.assert_array_equal(a, lernen.ziehungen_indizes(11, 4, 500, 7))
        self.assertTrue(((a >= 0) & (a < 11)).all())
        for z in a[:50]:                                                   # Blöcke = 4 aufeinanderfolgende Zeiträume
            for s in range(0, 8, 4):
                self.assertTrue(all((z[s + j] - z[s]) % 11 == j for j in range(4)))
        self.assertFalse(np.array_equal(a, lernen.ziehungen_indizes(11, 4, 500, 8)))

    def test_rauschen_deterministisch(self):
        alt, neu = kuenstlich(18, 1), kuenstlich(18, 2)
        r1 = lernen.rauschen(alt, neu, 1.0, 4, 1000, 2026)
        self.assertEqual(r1, lernen.rauschen(alt, neu, 1.0, 4, 1000, 2026))
        self.assertGreater(r1, 0)
        self.assertEqual(lernen.rauschen(alt, alt, 1.0, 4, 1000, 2026), 0.0)          # gleiche Regel -> kein Unterschied
        self.assertIsNone(lernen.rauschen(alt, dict(neu, stichtage=tage(18, "2019-01-01"))))   # andere Stichtage
        p1 = lernen.pruefung_eines_tests(alt, neu, kennzahl(alt), kennzahl(neu), E, 4, seed=5)
        p2 = lernen.pruefung_eines_tests(alt, neu, kennzahl(alt), kennzahl(neu), E, 4, seed=5)
        self.assertEqual(p1, p2)
        json.dumps(p1)                                                     # passt in die Historie
        self.assertAlmostEqual(p1["noetig"], max(E["schwelle_ziel"], E["rauschen_faktor"] * p1["rauschen"]), places=3)

    def test_alte_schwelle_bleibt_mindestwert(self):
        alt = kuenstlich(18, 1)
        neu = dict(alt, ueber=alt["ueber"] + 1e-6)                         # fast kein Rauschen
        p = lernen.pruefung_eines_tests(alt, neu, kennzahl(alt), kennzahl(neu), E, 4, seed=1)
        self.assertEqual(p["noetig"], E["schwelle_ziel"])

    def test_blocklaenge_mindestens_ueberlappung(self):
        e = dict(E, rauschen_blocklaenge=2)
        self.assertEqual(lernen.blocklaenge(e, {"pruefung": {"halte_monate": 12, "abstand_monate": 3}}), 4)
        self.assertEqual(lernen.blocklaenge(dict(E), {"pruefung": {"halte_monate": 12, "abstand_monate": 6}}), 4)
        self.assertEqual(lernen.blocklaenge(dict(E, rauschen_blocklaenge=6), {}), 6)

    def test_jahrgaenge(self):
        for n, groessen in ((11, [4, 4, 3]), (18, [4, 4, 4, 4, 2]), (17, [4, 4, 4, 5]), (8, [4, 4])):
            x = kuenstlich(n, 3)
            j = lernen.jahrgaenge(x, x, 1.0, 4)
            self.assertEqual(j["anzahl"], len(groessen))
            self.assertEqual(j["gleich"], len(groessen))
            self.assertEqual(j["noetig"], len(groessen) // 2 + 1)
            st = x["stichtage"]
            self.assertEqual([st.index(b["bis"]) - st.index(b["von"]) + 1 for b in j["bloecke"]], groessen)
        x = kuenstlich(11, 3)
        besser = dict(x, ueber=x["ueber"] + np.r_[np.zeros(4), np.full(7, 0.02)])
        j = lernen.jahrgaenge(x, besser, 1.0, 4)
        self.assertEqual((j["besser"], j["gleich"], j["schlechter"]), (2, 1, 0))

    def test_reines_rauschen_wird_nicht_uebernommen(self):
        """100 Varianten, die nur Zufall sind (kein echter Vorteil): die alte Regel (+0,05) nimmt viele davon,
        die neue Regel (fast) keine."""
        alt = {"training": kuenstlich(18, 11), "bestaetigung": kuenstlich(11, 12)}
        alt_neu, neu_neu = 0, 0
        for s in range(100):
            rng = np.random.default_rng(1000 + s)
            neu = {}
            for t, x in alt.items():
                n = len(x["ueber"])
                zufall = ueberlappend(rng.normal(0, 0.012, 3 * n + 12), n)          # überlappendes Rauschen, Mittel 0
                neu[t] = dict(x, ueber=x["ueber"] + zufall)
            alt_neu += urteil(alt, neu, mit_rauschen=False)[0]
            neu_neu += urteil(alt, neu)[0]
        self.assertGreaterEqual(alt_neu, 15, "die alte Regel sollte hier oft auf Zufall hereinfallen")
        self.assertLessEqual(neu_neu, 3)

    def test_klare_verbesserung_wird_uebernommen(self):
        alt = {"training": kuenstlich(18, 21), "bestaetigung": kuenstlich(11, 22)}
        neu = {t: dict(x, ueber=x["ueber"] + 0.05, verlust=x["verlust"] + 0.005) for t, x in alt.items()}
        ok, gruende = urteil(alt, neu)
        self.assertTrue(ok, gruende)

    def test_fall_22_12_2026_wird_abgelehnt(self):
        """Echte Zahlen der Lern-Runde vom 22.12.2026 (Bestätigung): Die Variante wählte nur an EINEM von 11 Stichtagen
        etwas anderes – mit weniger Ertrag (17,5 % statt 18,7 %), aber kleinerem Zwischen-Verlust. Weil der Ausreißer
        nach oben fehlte, sank die Streuung, die Ziel-Punkte stiegen von 3,24 auf 3,48. Die alte Regel hat das
        übernommen; die neue nicht (zu klein gegen das Rauschen, nur 1 von 3 Jahrgängen besser)."""
        u_alt = np.array([0.109, 0.110, 0.187, 0.148, 0.088, 0.073, 0.101, 0.115, 0.118, 0.142, 0.075])
        v_alt = np.array([-0.035, -0.033, -0.056, -0.037, -0.067, -0.158, -0.161, -0.087, -0.065, -0.066, -0.063])
        u_neu, v_neu = u_alt.copy(), v_alt.copy()
        u_neu[2], v_neu[2] = 0.175, -0.037
        be_alt = {"stichtage": tage(11, "2023-04-01"), "rendite": u_alt, "ueber": u_alt, "verlust": v_alt}
        be_neu = dict(be_alt, ueber=u_neu, rendite=u_neu, verlust=v_neu)
        tr = kuenstlich(18, 31)
        tr_neu = dict(tr, ueber=tr["ueber"] + 0.05)                        # Training klar besser
        alt, neu = {"training": tr, "bestaetigung": be_alt}, {"training": tr_neu, "bestaetigung": be_neu}
        self.assertGreater(ziel(be_neu) - ziel(be_alt), 0.2)
        self.assertTrue(urteil(alt, neu, mit_rauschen=False)[0])           # alte Regel: übernommen
        ok, gruende = urteil(alt, neu)
        self.assertFalse(ok)
        self.assertEqual({(g["test"], g["art"]) for g in gruende}, {("bestaetigung", "schwelle"), ("bestaetigung", "mehrheit")})
        self.assertIn("Zufall", gruende[0]["text"])

    def test_entscheiden_mit_pruefung(self):
        basis = {"training": m(0.30), "bestaetigung": m(0.50)}
        kand = {"training": m(0.60), "bestaetigung": m(0.74)}
        j_gut = {"besser": 2, "schlechter": 0, "gleich": 1, "anzahl": 3, "noetig": 2, "bloecke": []}
        j_schlecht = dict(j_gut, besser=1, gleich=2)

        def pr(noetig, rauschen, j=j_gut):
            return {"rauschen": rauschen, "noetig": noetig, "faktor": 2.0, "mindest": 0.05, "mehrheit": True, "jahrgaenge": j}
        ok, gr = lernen.entscheiden(basis, kand, 0.05, 0.01, {"training": pr(0.2, 0.1), "bestaetigung": pr(0.2, 0.1)})
        self.assertTrue(ok, gr)
        ok, gr = lernen.entscheiden(basis, kand, 0.05, 0.01, {"training": pr(0.2, 0.1), "bestaetigung": pr(0.32, 0.16)})
        self.assertFalse(ok)
        self.assertEqual([(g["test"], g["art"]) for g in gr], [("bestaetigung", "schwelle")])
        self.assertIn("±0,16", gr[0]["text"])
        ok, gr = lernen.entscheiden(basis, kand, 0.05, 0.01, {"training": pr(0.2, 0.1), "bestaetigung": pr(0.2, 0.1, j_schlecht)})
        self.assertEqual([(g["test"], g["art"]) for g in gr], [("bestaetigung", "mehrheit")])
        ok, gr = lernen.entscheiden(basis, kand, 0.05, 0.01,
                                    {"training": pr(0.2, 0.1), "bestaetigung": dict(pr(0.2, 0.1, j_schlecht), mehrheit=False)})
        self.assertTrue(ok)                                                # Mehrheit abschaltbar
        ok, _ = lernen.entscheiden(basis, kand, 0.5, 0.01, {"training": pr(0.01, 0.005), "bestaetigung": pr(0.01, 0.005)})
        self.assertFalse(ok)                                               # feste Schwelle bleibt Mindestwert

    def test_saetze_mit_rauschen(self):
        alt = {k: 0 for k in lernen.PARAMETER}
        neu = dict(alt, trend_deckel=0.9)
        b = {"training": m(0.36), "bestaetigung": m(0.56)}
        basis = {"training": m(0.30), "bestaetigung": m(0.50)}
        j = {"besser": 1, "schlechter": 0, "gleich": 2, "anzahl": 3, "noetig": 2, "bloecke": []}
        pr = {"bestaetigung": {"rauschen": 0.16, "noetig": 0.32, "faktor": 2.0, "mindest": 0.05, "mehrheit": True, "jahrgaenge": j}}
        s = lernen.satz(False, [{"test": "bestaetigung", "art": "mehrheit", "text": ""}], alt, neu, basis, b, pr)
        self.assertIn("nur in 1 von 3 Jahrgängen", s)
        self.assertIn("dieselben Anlagen", s)
        s = lernen.satz(False, [{"test": "bestaetigung", "art": "schwelle", "text": ""}], alt, neu, basis, b, pr)
        self.assertIn("Zufall um etwa ±0,16", s)
        self.assertTrue(lernen.satz(True, [], alt, neu, basis, b, pr).startswith("Neue Regel übernommen, weil"))


class TestLernrundeRauschen(MitSynthetischerWelt):
    def test_lernrunde_immer_gleich_und_neue_felder(self):
        stumm = lambda *_: None                                            # noqa: E731
        erg1, neu1 = lernen.lernrunde(self.kurse, self.uni, self.profil, self.heute, melde=stumm)
        erg2, neu2 = lernen.lernrunde(self.kurse, self.uni, self.profil, self.heute, melde=stumm)
        for x in (erg1, erg2):
            x.pop("zeit"), x.pop("dauer_sek")
        self.assertEqual(json.dumps(erg1, sort_keys=True), json.dumps(erg2, sort_keys=True))
        self.assertEqual(neu1, neu2)
        r = erg1["regel"]
        for f in ("rauschen_faktor", "rauschen_blocklaenge", "rauschen_ziehungen", "mehrheit_jahre", "schwelle_ziel"):
            self.assertIn(f, r)
        self.assertGreaterEqual(r["rauschen_blocklaenge"], 4)
        if erg1["alt"] != erg1["bester_kandidat"]:
            for t in ("training", "bestaetigung"):
                pr = erg1[t]["rausch_pruefung"]
                self.assertGreaterEqual(pr["noetig"], r["schwelle_ziel"])
                self.assertEqual(erg1["schwelle_rauschen"][t], pr["noetig"])
                self.assertIn("jahrgaenge", pr)
            html = empfehlung.lernen_html([erg1], self.profil)
            self.assertIn("Mehr als Zufall?", html)
            self.assertIn("Jahrgänge besser", html)

    def test_alte_historie_wird_weiter_angezeigt(self):
        """Einträge von vor der Rausch-Schwelle (ohne neue Felder) dürfen das Dashboard nicht stören."""
        erg, _ = lernen.lernrunde(self.kurse, self.uni, self.profil, self.heute, melde=lambda *_: None)
        alt = copy.deepcopy(erg)
        for t in ("training", "bestaetigung"):
            alt[t].pop("rausch_pruefung", None)
        alt.pop("schwelle_rauschen", None)
        alt["regel"] = {k: alt["regel"][k] for k in ("schwelle_ziel", "toleranz_absturz", "strafe_absturz", "ziel", "risiko")}
        html = empfehlung.lernen_html([alt], self.profil)
        self.assertIn("Ab der nächsten Lern-Runde gilt eine strengere Regel", html)
        self.assertNotIn("Mehr als Zufall?", html)
        self.assertIn("Test 2: Bestätigung", html)


# ---------------------------------------------------------------- Zurücknehmen

def nachpruefung_durchgefallen():
    """Wie lernen.nachpruefen für den Fall vom 22.12.2026: Training bestanden, Bestätigung nicht."""
    j_tr = {"besser": 3, "schlechter": 1, "gleich": 1, "anzahl": 5, "noetig": 3, "bloecke": []}
    j_be = {"besser": 1, "schlechter": 0, "gleich": 2, "anzahl": 3, "noetig": 2, "bloecke": []}

    def pr(v, noetig, rauschen, j):
        return {"rauschen": rauschen, "noetig": noetig, "faktor": 2.0, "mindest": 0.05, "mehrheit": True,
                "jahrgaenge": j, "verbesserung": v}
    return {"angenommen": False,
            "pruefpunkte": [{"test": "bestaetigung", "art": "schwelle", "text": "Bestätigung: zu klein"},
                            {"test": "bestaetigung", "art": "mehrheit", "text": "Bestätigung: nur 1 von 3"}],
            "training": {"von": "2018-01-01", "bis": "2022-04-01", "anzahl": 18, "alt": m(-0.07), "kandidat": m(0.14),
                         "rausch_pruefung": pr(0.2023, 0.1547, 0.0774, j_tr)},
            "bestaetigung": {"von": "2023-04-01", "bis": "2025-10-01", "anzahl": 11, "alt": m(3.24), "kandidat": m(3.48),
                             "rausch_pruefung": pr(0.2369, 0.3212, 0.1606, j_be)},
            "sicherheitsabstand": ["2022-07-01", "2022-10-01", "2023-01-01"],
            "regel": {"schwelle_ziel": 0.05, "toleranz_absturz": 0.01, "strafe_absturz": 1.0, "rauschen_faktor": 2.0},
            "schwelle_rauschen": {"training": 0.1547, "bestaetigung": 0.3212}}


class TestZuruecknehmen(unittest.TestCase):
    def setUp(self):
        self.profil = daten.lade_profil()
        heute = lernen.parameter_lesen(self.profil)
        vorher = dict(heute, trend_deckel=0.9 if heute["trend_deckel"] != 0.9 else 0.7)
        self.uebernahme = {"datum": "2026-12-22", "zeit": "16:08", "entscheidung": "uebernommen", "alt": vorher, "neu": heute,
                           "profil_hash_neu": "abc"}
        self.np = nachpruefung_durchgefallen()

    def test_eintrag_und_profil(self):
        jetzt = dt.datetime(2026, 12, 22, 17, 5)
        grund = lernen.grund_zuruecknahme(self.uebernahme, self.np)
        eintrag, neu = lernen.zuruecknehmen(self.uebernahme, grund, self.np, self.profil, jetzt)
        json.dumps(eintrag, ensure_ascii=False)
        self.assertEqual(eintrag["entscheidung"], "zurueckgenommen")
        self.assertEqual((eintrag["datum"], eintrag["zeit"]), ("2026-12-22", "17:05"))
        self.assertEqual(eintrag["alt"], self.uebernahme["neu"])
        self.assertEqual(eintrag["neu"], self.uebernahme["alt"])
        self.assertEqual(eintrag["zurueckgenommen"], {"datum": "2026-12-22", "zeit": "16:08", "profil_hash": "abc"})
        self.assertEqual(lernen.parameter_lesen(neu), self.uebernahme["alt"])
        self.assertTrue(lernen.geschuetztes_gleich(self.profil, neu))      # nur Stellschrauben geändert
        self.assertEqual(neu["lernen"], self.profil["lernen"])
        self.assertEqual(eintrag["bestaetigung"]["rausch_pruefung"]["noetig"], 0.3212)
        self.assertEqual(self.profil, daten.lade_profil())                 # Original unverändert

    def test_grund_mit_zahlen(self):
        g = lernen.grund_zuruecknahme(self.uebernahme, self.np)
        self.assertTrue(g.startswith("Änderung zurückgenommen"))
        for teil in ("22.12.2026, 16:08 Uhr", "+0,24", "+0,32", "±0,16", "1 von 3 Jahrgängen", "dieselben Anlagen",
                     "wieder die Einstellungen von vorher"):
            self.assertIn(teil, g)
        self.assertNotIn("Training", g)                                    # das Training war bestanden

    def test_verweigert_falsches(self):
        with self.assertRaises(ValueError):
            lernen.zuruecknehmen(dict(self.uebernahme, entscheidung="behalten"), "x", self.np, self.profil)
        anders = lernen.profil_mit(self.profil, dict(self.uebernahme["neu"], eng_abzug=4))
        with self.assertRaises(ValueError):
            lernen.zuruecknehmen(self.uebernahme, "x", self.np, anders)

    def test_dashboard_zeigt_zuruecknahme(self):
        eintrag, _ = lernen.zuruecknehmen(self.uebernahme, lernen.grund_zuruecknahme(self.uebernahme, self.np), self.np,
                                          self.profil, dt.datetime(2026, 12, 22, 17, 5))
        alt = dict(self.uebernahme, grund="Neue Regel übernommen, weil …", kandidaten=48,
                   training=self.np["training"], bestaetigung=self.np["bestaetigung"], bester_kandidat=self.uebernahme["neu"])
        html = empfehlung.lernen_html([alt, eintrag], self.profil)
        self.assertIn("Änderung zurückgenommen", html)
        self.assertNotIn("✔ Neue Regel übernommen", html)
        self.assertNotIn("Ab der nächsten Lern-Runde gilt eine strengere Regel", html)
        self.assertIn("1 Lern-Runde, 1 Änderung, davon 1 wieder zurückgenommen", html)
        self.assertIn("wieder gültig (Stand vorher)", html)
        self.assertIn("Nachprüfung der Übernahme", html)
        self.assertIn("✘ nicht bestanden", html)                           # Test 2
        self.assertIn("✔ bestanden", html)                                 # Test 1
        self.assertIn('class="zurueck"', html)                             # gelbes Kästchen im Verlauf
        self.assertIn("16:08 Uhr", html)


class TestNachpruefen(MitSynthetischerWelt):
    def test_gleiche_werte_kein_vorteil_und_immer_gleich(self):
        p = lernen.parameter_lesen(self.profil)
        q = dict(p, trend_deckel=0.9 if p["trend_deckel"] != 0.9 else 0.7)
        a = lernen.nachpruefen(self.kurse, self.uni, self.profil, p, q, self.heute)
        b = lernen.nachpruefen(self.kurse, self.uni, self.profil, p, q, self.heute)
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))
        for t in ("training", "bestaetigung"):
            self.assertIn("rausch_pruefung", a[t])
            self.assertGreaterEqual(a[t]["rausch_pruefung"]["noetig"], 0.05)
        gleich = lernen.nachpruefen(self.kurse, self.uni, self.profil, p, p, self.heute)
        self.assertFalse(gleich["angenommen"])                             # ohne Unterschied keine Übernahme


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

    def test_zuruecknehmen_schreibt_profil_sicherung_und_historie(self):
        vorher = lernen.parameter_lesen(self.profil)
        uebernahme = {"datum": "2026-12-22", "zeit": "16:08", "entscheidung": "uebernommen",
                      "alt": dict(vorher, trend_deckel=0.9 if vorher["trend_deckel"] != 0.9 else 0.7), "neu": vorher}
        lernen.historie_anhaengen(uebernahme, self.historie)
        with mock.patch.object(lernen, "nachpruefen", return_value=nachpruefung_durchgefallen()), \
             mock.patch.object(lernen.daten, "lade_universum", lambda: {}), mock.patch("builtins.print"):
            eintrag = lernen.main_zuruecknehmen()
        with open(self.profil_pfad, encoding="utf-8") as f:
            neu = json.load(f)
        self.assertEqual(lernen.parameter_lesen(neu), uebernahme["alt"])
        self.assertEqual(neu["max_anteil_klasse"], self.profil["max_anteil_klasse"])
        self.assertEqual(len(os.listdir(self.sicherung)), 1)
        h = lernen.historie_lesen(self.historie)
        self.assertEqual([x["entscheidung"] for x in h], ["uebernommen", "zurueckgenommen"])
        self.assertEqual(h[-1]["zeit"], eintrag["zeit"])
        self.assertIn("sicherung", h[-1]["sicherung"])
        # zweiter Aufruf: nichts mehr offen -> nichts passiert
        with mock.patch.object(lernen, "nachpruefen") as np_, mock.patch("builtins.print"):
            self.assertIsNone(lernen.main_zuruecknehmen())
            np_.assert_not_called()
        # Rhythmus: die Zurücknahme zählt als Lern-Termin -> heute keine neue Lern-Runde
        with mock.patch.object(lernen, "main") as haupt, mock.patch("builtins.print"), \
             mock.patch.object(lernen.daten, "heute", lambda: "2026-12-22"):
            lernen.falls_faellig()
            haupt.assert_not_called()

    def test_zuruecknehmen_wenn_uebernahme_haelt(self):
        vorher = lernen.parameter_lesen(self.profil)
        lernen.historie_anhaengen({"datum": "2026-12-22", "entscheidung": "uebernommen", "alt": dict(vorher, eng_abzug=4),
                                   "neu": vorher}, self.historie)
        with mock.patch.object(lernen, "nachpruefen", return_value=dict(nachpruefung_durchgefallen(), angenommen=True,
                                                                        pruefpunkte=[])), \
             mock.patch.object(lernen.daten, "lade_universum", lambda: {}), mock.patch("builtins.print"):
            self.assertIsNone(lernen.main_zuruecknehmen())
        self.assertFalse(os.path.exists(self.sicherung))
        self.assertEqual(len(lernen.historie_lesen(self.historie)), 1)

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
