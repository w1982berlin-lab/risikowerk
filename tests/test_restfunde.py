"""Restfunde der Code-Prüfung (22.12.2026):
1. Zeitmaschine sagt, wenn die gültigen Einstellungen auf ihren eigenen Zeiträumen gelernt wurden (nur Anzeige).
2. Paket-Stresstest: fehlende Schätzung einer Anlage zählt nicht als 0 % Verlust, sondern „unvollständig“.
3. Vorsichts-Satz zur 5-Jahres-Simulation kommt aus den Daten (nicht fest „v. a. Gold“).
4. Paket-Anzeige verträgt VaR/CVaR = None.
Ohne Internet, nur erfundene Zahlen."""
import copy
import os
import unittest

import numpy as np

import hilfe
import backtest
import daten
import empfehlung
import lernen

ALT = {"absicherung": 25, "diversifikation": 15, "eng_abzug": 8, "recherche": 10, "rendite_pro_risiko": 40,
       "trend": 10, "trend_deckel": 0.7, "waehrung_abzug": 10}
NEU = dict(ALT, rendite_pro_risiko=30, diversifikation=20, trend_deckel=0.5)
NEU2 = dict(NEU, eng_abzug=12)
TRAINING = {"von": "2018-01-01", "bis": "2022-04-01", "anzahl": 18}
BESTAETIGUNG = {"von": "2023-04-01", "bis": "2025-10-01", "anzahl": 11}
ABSTAND = ["2022-07-01", "2022-10-01", "2023-01-01"]


def profil_mit(param):
    p = {"score_gewichte": {"rendite_pro_risiko": 40, "absicherung": 25, "diversifikation": 15, "trend": 10,
                            "recherche": 10},
         "waehrungsregel": {"abzug_punkte": 10}, "konzentration": {"abzug_punkte_eng": 8},
         "rueckblick": {"trend_deckel": 0.7}, "monte_carlo": {"startbetrag_eur": 10000}}
    return lernen.profil_mit(p, param)


def eintrag(entscheidung, alt, neu, zeit="16:08", zurueck=None):
    e = {"datum": "2026-12-22", "zeit": zeit, "entscheidung": entscheidung, "alt": alt, "neu": neu,
         "training": dict(TRAINING), "bestaetigung": dict(BESTAETIGUNG), "sicherheitsabstand": list(ABSTAND)}
    if zurueck:
        e["zurueckgenommen"] = {"datum": "2026-12-22", "zeit": zurueck}
    return e


class TestLernHerkunft(unittest.TestCase):
    def test_ohne_historie_kein_hinweis(self):
        self.assertIsNone(backtest.lern_herkunft(profil_mit(ALT), []))

    def test_nur_behalten_kein_hinweis(self):
        self.assertIsNone(backtest.lern_herkunft(profil_mit(ALT), [eintrag("behalten", ALT, ALT, "14:02")]))

    def test_wirksame_uebernahme_gibt_hinweis(self):
        h = backtest.lern_herkunft(profil_mit(NEU), [eintrag("behalten", ALT, ALT, "14:02"), eintrag("uebernommen", ALT, NEU)])
        self.assertIsNotNone(h)
        self.assertEqual(h["gelernt_bis"], "2025-10-01")
        self.assertEqual(h["satz"], "Diese Einstellungen wurden auf den Zeiträumen bis 01.10.2025 gelernt – dort sieht "
                                    "das Ergebnis besser aus, als es in Wirklichkeit wäre. Ehrlich ist nur der Teil danach.")
        self.assertEqual({b["art"] for b in h["bereiche"]}, {"training", "bestaetigung"})
        self.assertEqual(h["sicherheitsabstand"], ABSTAND)
        self.assertEqual(h["zeit"], "16:08")

    def test_zurueckgenommen_kein_hinweis(self):
        hist = [eintrag("uebernommen", ALT, NEU), eintrag("zurueckgenommen", NEU, ALT, "16:55", zurueck="16:08")]
        self.assertIsNone(backtest.lern_herkunft(profil_mit(ALT), hist))

    def test_von_hand_geaendert_kein_hinweis(self):
        self.assertIsNone(backtest.lern_herkunft(profil_mit(dict(NEU, trend=15, rendite_pro_risiko=25)),
                                                 [eintrag("uebernommen", ALT, NEU)]))

    def test_zuruecknahme_der_zweiten_laesst_erste_gelten(self):
        erste = eintrag("uebernommen", ALT, NEU, "10:00")
        zweite = eintrag("uebernommen", NEU, NEU2, "12:00")
        zweite["bestaetigung"] = {"von": "2023-07-01", "bis": "2026-01-01", "anzahl": 11}
        hist = [erste, zweite, eintrag("zurueckgenommen", NEU2, NEU, "13:00", zurueck="12:00")]
        h = backtest.lern_herkunft(profil_mit(NEU), hist)
        self.assertIsNotNone(h)
        self.assertEqual(h["zeit"], "10:00")
        self.assertEqual(h["gelernt_bis"], "2025-10-01")      # nicht die Zeiträume der zurückgenommenen
        self.assertEqual(h["ehrlich_ab"], "2026-10-01", "erst nach Ende des letzten gelernten 12-Monats-Zeitraums")

    def test_rolle_je_stichtag(self):
        h = backtest.lern_herkunft(profil_mit(NEU), [eintrag("uebernommen", ALT, NEU)])
        self.assertEqual(backtest.lern_rolle(h, "2018-01-01"), "training")
        self.assertEqual(backtest.lern_rolle(h, "2022-04-01"), "training")
        self.assertEqual(backtest.lern_rolle(h, "2022-10-01"), "abstand")
        self.assertEqual(backtest.lern_rolle(h, "2024-01-01"), "bestaetigung")
        self.assertIsNone(backtest.lern_rolle(h, "2026-01-01"))
        self.assertIsNone(backtest.lern_rolle(None, "2018-01-01"))

    @unittest.skipUnless(os.path.exists(lernen.HISTORIE), "lernen/historie.jsonl fehlt")
    def test_echte_historie_heute_kein_hinweis(self):
        """Stand 22.12.2026: die letzte Übernahme (16:08) ist zurückgenommen -> kein Hinweis."""
        hist = lernen.historie_lesen()
        letzte = next((x for x in reversed(hist) if x.get("entscheidung") in ("uebernommen", "zurueckgenommen")), None)
        if letzte is None or letzte["entscheidung"] != "zurueckgenommen":
            self.skipTest("Historie hat sich geändert")
        self.assertIsNone(backtest.lern_herkunft(daten.lade_profil(), hist))


def falsche_pruefung(stichtage):
    """Kleines Prüf-Ergebnis (wie pruefung.json) mit erfundenen Renditen."""
    rng = np.random.default_rng(7)
    perioden = []
    for s in stichtage:
        r = {k: float(rng.normal(0.05, 0.1)) for k in backtest.STRATEGIEN}
        perioden.append({"stichtag": s, "ende": str(backtest.monat_plus(s, 12)), "gueltig": True, "rendite": r,
                         "max_verlust": {k: -0.1 for k in backtest.STRATEGIEN},
                         "picks": [{"ticker": "IWDA.AS", "name": "Welt", "klasse": "aktien", "anteil": 50},
                                   {"ticker": "EXHE.DE", "name": "Bund", "klasse": "anleihen", "anteil": 35},
                                   {"ticker": "4GLD.DE", "name": "Gold", "klasse": "gold", "anteil": 15}],
                         "klassen_mischung": 5})
    return {"stand": "2026-12-22", "strategien": backtest.STRATEGIEN, "vergleiche": backtest.VERGLEICHE,
            "hinweise": ["Test"], "kette": None, "perioden": perioden,
            "zusammenfassung": backtest.zusammenfassung(perioden),
            "einstellungen": {"erster_stichtag": stichtage[0], "letzter_stichtag": stichtage[-1], "halte_monate": 12,
                              "sicherer_zins": "Test", "kurse_bis": "2026-12-21"}}


class TestZeitmaschineAnzeige(unittest.TestCase):
    STICHTAGE = [str(s) for s in backtest.stichtage("2018-01-01", "2026-04-01", 3)]

    def setUp(self):
        self.pr = falsche_pruefung(self.STICHTAGE)
        self.herkunft = backtest.lern_herkunft(profil_mit(NEU), [eintrag("uebernommen", ALT, NEU)])

    def test_hinweis_und_schraffur(self):
        html = empfehlung.pruefung_html(self.pr, profil_mit(NEU), self.herkunft)
        self.assertIn(empfehlung.e(self.herkunft["satz"]), html)
        n_gelernt = sum(1 for s in self.STICHTAGE if backtest.lern_rolle(self.herkunft, s) in ("training", "bestaetigung"))
        self.assertEqual(n_gelernt, 18 + 11)
        # je Vergleich ein Streifen mit schraffierten Kästchen + je gelernte Karte im Zeitstrahl
        self.assertEqual(html.count('class="qkarte gelernt"'), n_gelernt)
        self.assertEqual(html.count(' gelernt" data-tip='), n_gelernt * len(backtest.VERGLEICHE))
        # Starts 01.01. und 01.04.2026 überschneiden sich noch mit dem letzten gelernten Zeitraum
        # (01.10.2025 + 12 Monate) -> noch kein ehrlicher Teil (Fund Code-Prüfung 2)
        self.assertIn("Einen ehrlichen Teil danach gibt es noch nicht", html)

    def test_ehrlich_erst_nach_ende_des_gelernten(self):
        tage = self.STICHTAGE + ["2026-07-01", "2026-10-01"]
        html = empfehlung.pruefung_html(falsche_pruefung(tage), profil_mit(NEU), self.herkunft)
        self.assertIn("Der ehrliche Teil danach: 1 Test-Zeitraum (ab Start 01.10.2026)", html)

    def test_ohne_ehrlichen_teil(self):
        pr = falsche_pruefung([s for s in self.STICHTAGE if s <= "2025-10-01"])
        html = empfehlung.pruefung_html(pr, profil_mit(NEU), self.herkunft)
        self.assertIn("Einen ehrlichen Teil danach gibt es noch nicht", html)

    def test_ohne_herkunft_nichts_markiert(self):
        html = empfehlung.pruefung_html(self.pr, profil_mit(ALT), None)
        self.assertNotIn("lernwarn", html)
        self.assertNotIn("gelernt", html)

    def test_zahlen_gleich_mit_und_ohne_hinweis(self):
        """Nur Anzeige: Urteil und Trefferquoten bleiben gleich."""
        g1, s1 = empfehlung.pruefung_urteil(self.pr)
        empfehlung.pruefung_html(self.pr, profil_mit(NEU), self.herkunft)
        self.assertEqual((g1, s1), empfehlung.pruefung_urteil(self.pr))


SZ = {"anlagen": {
    "A": {"hypothetisch": {"Aktien -35 %": -0.35, "Krypto -70 %": -0.02, "Zinsen +2 %-Punkte": 0.01}},
    "B": {"hypothetisch": {"Aktien -35 %": -0.05, "Krypto -70 %": None, "Zinsen +2 %-Punkte": -0.08}},
    "C": {"hypothetisch": {"Aktien -35 %": 0.02, "Krypto -70 %": -0.01, "Zinsen +2 %-Punkte": -0.01}},
}}


class TestPaketStresstest(unittest.TestCase):
    def test_fehlende_schaetzung_macht_unvollstaendig(self):
        hypo, fehlt = empfehlung.paket_hypothetisch(["A", "B", "C"], np.array([0.5, 0.3, 0.2]), SZ)
        self.assertIsNone(hypo["Krypto -70 %"])                      # nicht 0,5×(−0,02) + 0 + …
        self.assertEqual(fehlt, {"Krypto -70 %": ["B"]})
        self.assertAlmostEqual(hypo["Aktien -35 %"], 0.5 * -0.35 + 0.3 * -0.05 + 0.2 * 0.02)
        self.assertAlmostEqual(hypo["Zinsen +2 %-Punkte"], 0.5 * 0.01 + 0.3 * -0.08 + 0.2 * -0.01)

    def test_szenario_fehlt_bei_erster_anlage(self):
        sz = copy.deepcopy(SZ)
        del sz["anlagen"]["A"]["hypothetisch"]["Zinsen +2 %-Punkte"]
        hypo, fehlt = empfehlung.paket_hypothetisch(["A", "B", "C"], np.array([0.5, 0.3, 0.2]), sz)
        self.assertIsNone(hypo["Zinsen +2 %-Punkte"])
        self.assertEqual(fehlt["Zinsen +2 %-Punkte"], ["A"])

    def test_schlimmstes_ohne_unvollstaendige(self):
        import szenarien
        hypo, _ = empfehlung.paket_hypothetisch(["A", "B", "C"], np.array([0.5, 0.3, 0.2]), SZ)
        s = szenarien.schlimmstes({}, hypo)
        self.assertEqual(s["name"], "Aktien -35 %")


def paket_ohne_var():
    k = {"vola_pa": 0.1, "max_drawdown": -0.2, "drawdown_hoch": "2020-02-19", "drawdown_tief": "2020-03-23",
         "rendite_pa": 0.06, "sharpe": 0.4, "var95_1t": None, "cvar95_1t": None, "var95_1m": None, "cvar95_1m": None,
         "datenjahre": 0.05, "start": "2026-11-20", "ende": "2026-12-12"}
    hypo, fehlt = empfehlung.paket_hypothetisch(["A", "B", "C"], np.array([0.5, 0.3, 0.2]), SZ)
    return {"kennzahlen": k, "monte_carlo": None, "historisch": {"Corona-Crash": None}, "hypothetisch": hypo,
            "hypothetisch_fehlt": fehlt, "schlimmstes": None}


class TestPaketAnzeigeRobust(unittest.TestCase):
    def test_var_none_und_unvollstaendig(self):
        kz = {"korrelation": {"ticker": ["A", "B", "C"], "matrix": [[1, 0.1, 0.2], [0.1, 1, 0.3], [0.2, 0.3, 1]]}}
        html = empfehlung.paket_html(paket_ohne_var(), ["A", "B", "C"], [50, 30, 20], kz, profil_mit(ALT))
        self.assertIn("Schlechter Tag", html)
        self.assertRegex(html, r"Schlechter Monat.*?<b>–</b>")
        self.assertIn("unvollständig: keine Schätzung für B", html)

    def test_minus(self):
        self.assertIsNone(empfehlung.minus(None))
        self.assertEqual(empfehlung.minus(0.03), -0.03)


def kz_mit(werte):
    return {"anlagen": {t: {"name": f"Anlage {t}", "rendite_5j": r5, "rendite_pa": r10, "datenjahre": j}
                        for t, (r5, r10, j) in werte.items()}}


class TestSimulationVorsicht(unittest.TestCase):
    def test_letzte_5_jahre_besser_nennt_treiber(self):
        kz = kz_mit({"A": (0.10, 0.10, 10), "B": (0.00, 0.00, 10), "C": (0.20, 0.08, 10)})
        s = empfehlung.simulation_vorsicht(["A", "B", "C"], [50, 30, 20], kz)
        self.assertIn("besser als der lange Schnitt", s)
        self.assertIn("v. a. Anlage C", s)
        self.assertIn("eher zu optimistisch", s)

    def test_letzte_5_jahre_schwaecher(self):
        kz = kz_mit({"A": (0.02, 0.08, 10), "B": (0.0, 0.01, 10), "C": (0.03, 0.05, 10)})
        s = empfehlung.simulation_vorsicht(["A", "B", "C"], [50, 30, 20], kz)
        self.assertIn("schwächer", s)
        self.assertNotIn("optimistisch", s)

    def test_aehnlich_ohne_gold_behauptung(self):
        kz = kz_mit({"A": (0.11, 0.119, 10), "B": (-0.008, -0.001, 10), "C": (0.163, 0.120, 10)})
        s = empfehlung.simulation_vorsicht(["A", "B", "C"], [56, 31, 13], kz)
        self.assertIn("ähnlich", s)
        self.assertNotIn("Gold", s)

    def test_fehlende_zahl_nur_allgemein(self):
        kz = kz_mit({"A": (None, 0.1, 10), "B": (0.0, 0.0, 10), "C": (0.1, 0.1, 10)})
        s = empfehlung.simulation_vorsicht(["A", "B", "C"], [50, 30, 20], kz)
        self.assertEqual(s, "Die Simulation würfelt nur aus der Vergangenheit – keine Garantie.")

    def test_kurze_daten_werden_genannt(self):
        kz = kz_mit({"A": (0.1, 0.1, 6.2), "B": (0.0, 0.0, 10), "C": (0.1, 0.1, 10)})
        self.assertIn("6–10 Jahre", empfehlung.simulation_vorsicht(["A", "B", "C"], [50, 30, 20], kz))


if __name__ == "__main__":
    unittest.main()
