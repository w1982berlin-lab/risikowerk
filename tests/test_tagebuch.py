"""tagebuch.py (Empfehlungs-Tagebuch + Bilanz) und die neuen Bericht-Teile (Bilanz, Offline-Hinweis).
Komplett ohne Internet: erfundene Kurse, Tagebuch in einem Temp-Ordner."""
import json
import os
import tempfile
import unittest

import numpy as np

import hilfe
import backtest
import daten
import empfehlung
import tagebuch

PROFIL = {"name": "Test", "score_gewichte": {"a": 1}, "pruefung": {"vergleich_welt": "WELT"}}
PICKS = [{"ticker": "AAA", "name": "Aktie A", "klasse": "aktien", "anteil": 60},
         {"ticker": "BBB", "name": "Anleihe B", "klasse": "anleihen", "anteil": 40}]


def lineare_kurse(von="2026-01-01", bis="2026-06-01"):
    """AAA steigt jeden Tag um 1 (Start 100), BBB bleibt bei 50, WELT fällt jeden Tag um 0,5 (Start 200)."""
    tage = hilfe.kalendertage(von, bis)
    n = np.arange(len(tage), dtype=float)
    return {"AAA": {"tage": tage, "preise": 100 + n, "waehrung_original": "EUR"},
            "BBB": {"tage": tage, "preise": np.full(len(tage), 50.0), "waehrung_original": "EUR"},
            "WELT": {"tage": tage, "preise": 200 - 0.5 * n, "waehrung_original": "EUR"}}


class MitTempTagebuch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.pfad = os.path.join(self.tmp.name, "lernen", "tagebuch.jsonl")
        self.kurse = lineare_kurse()

    def eintrag(self, datum, anteil_a=60):
        picks = [dict(PICKS[0], anteil=anteil_a), dict(PICKS[1], anteil=100 - anteil_a)]
        return tagebuch.eintrag_bauen(datum, PROFIL, picks, self.kurse, {"vola_pa": 0.1, "max_drawdown": -0.2}, "WELT", "10:00")


class TestEinEintragProTag(MitTempTagebuch):
    def test_gleicher_tag_ersetzt(self):
        self.assertEqual(tagebuch.eintragen(self.eintrag("2026-02-01", 60), self.pfad), "neu")
        self.assertEqual(tagebuch.eintragen(self.eintrag("2026-02-01", 70), self.pfad), "ersetzt")
        alle = tagebuch.lies(self.pfad)
        self.assertEqual(len(alle), 1)
        self.assertEqual(alle[0]["empfehlungen"][0]["anteil"], 70)      # die letzte Analyse des Tages zählt
        with open(self.pfad, encoding="utf-8") as f:
            self.assertEqual(len([z for z in f if z.strip()]), 1)

    def test_anderer_tag_kommt_dazu_und_sortiert(self):
        tagebuch.eintragen(self.eintrag("2026-02-03"), self.pfad)
        tagebuch.eintragen(self.eintrag("2026-02-01"), self.pfad)
        self.assertEqual([e["datum"] for e in tagebuch.lies(self.pfad)], ["2026-02-01", "2026-02-03"])

    def test_kaputte_zeilen_werden_uebersprungen(self):
        tagebuch.eintragen(self.eintrag("2026-02-01"), self.pfad)
        with open(self.pfad, "a", encoding="utf-8") as f:
            f.write("{kaputt\n\n[1,2]\n")
        self.assertEqual(len(tagebuch.lies(self.pfad)), 1)
        self.assertEqual(tagebuch.lies(os.path.join(self.tmp.name, "fehlt.jsonl")), [])


class TestEintragInhalt(MitTempTagebuch):
    def test_kurs_am_tag_und_felder(self):
        e = self.eintrag("2026-01-11")
        self.assertEqual(e["empfehlungen"][0]["kurs_eur"], 110.0)        # 10 Tage nach Start
        self.assertEqual(e["empfehlungen"][0]["kurs_datum"], "2026-01-11")
        self.assertEqual(e["vergleich"], {"ticker": "WELT", "kurs_eur": 195.0, "kurs_datum": "2026-01-11"})
        self.assertEqual(e["profil_hash"], tagebuch.profil_hash(PROFIL))
        self.assertEqual(len(e["profil_hash"]), 12)
        self.assertEqual(set(e), {"version", "datum", "zeit", "profil", "profil_hash", "empfehlungen", "paket", "vergleich"})
        self.assertEqual(set(e["empfehlungen"][0]), {"ticker", "name", "klasse", "anteil", "kurs_eur", "kurs_datum"})

    def test_nichts_persoenliches(self):
        text = json.dumps(self.eintrag("2026-01-11"), ensure_ascii=False)
        for verboten in (daten.ORDNER, os.path.expanduser("~"), "startbetrag", "Users", "\\\\"):
            self.assertNotIn(verboten, text)

    def test_wochenende_nimmt_letzten_kurs(self):
        k = lineare_kurse()
        werktag = np.is_busday(k["AAA"]["tage"])
        k["AAA"] = {"tage": k["AAA"]["tage"][werktag], "preise": k["AAA"]["preise"][werktag], "waehrung_original": "EUR"}
        e = tagebuch.eintrag_bauen("2026-01-04", PROFIL, PICKS, k)      # Sonntag
        self.assertEqual(e["empfehlungen"][0]["kurs_datum"], "2026-01-02")    # Freitag
        self.assertNotIn("vergleich", e)


class TestBilanzRechnung(MitTempTagebuch):
    def test_nur_heutiger_eintrag_freundlicher_start(self):
        b = tagebuch.bilanz_rechnen([self.eintrag("2026-05-31")], self.kurse, "WELT", "2026-05-31")
        self.assertEqual(b["status"], "wartet")
        self.assertTrue(b["text"].startswith("Bilanz startet – erste Auswertung in 1 Monat"))
        self.assertEqual(b["naechste_auswertung"], "2026-06-30")
        self.assertEqual(b["zusammenfassung"], {})
        self.assertIsNone(b["eintraege"][0]["bisher"])

    def test_leeres_tagebuch(self):
        b = tagebuch.bilanz_rechnen([], {}, "WELT", "2026-05-31")
        self.assertEqual(b["status"], "leer")
        self.assertEqual(b["eintraege"], [])

    def test_horizonte_und_rendite(self):
        # Kurse bis 2026-05-31: ab 2026-01-31 sind 1 und 3 Monate erreicht, 6 und 12 nicht
        b = tagebuch.bilanz_rechnen([self.eintrag("2026-01-31")], self.kurse, "WELT", "2026-05-31")
        a = b["eintraege"][0]
        self.assertEqual(sorted(a["ergebnisse"]), ["1", "3"])
        self.assertEqual([o["monate"] for o in a["offen"]], [6, 12])
        self.assertEqual(a["offen"][0]["ab"], "2026-07-31")
        r1 = a["ergebnisse"]["1"]
        self.assertEqual(r1["bis"], "2026-02-28")
        # Start 2026-01-31 = Tag 30: AAA 130, WELT 185. Nach 1 Monat (28 Tage): AAA 158, BBB 50 -> 60 % * 158/130 + 40 %
        self.assertAlmostEqual(r1["paket"], 0.6 * 158 / 130 + 0.4 - 1, places=6)
        self.assertAlmostEqual(r1["welt"], (200 - 0.5 * 58) / 185 - 1, places=6)
        self.assertAlmostEqual(r1["vorsprung"], r1["paket"] - r1["welt"], places=5)
        self.assertTrue(r1["besser"])
        self.assertAlmostEqual(r1["paket_max_verlust"], 0.0)
        self.assertLess(r1["welt_max_verlust"], 0)
        r3 = a["ergebnisse"]["3"]                                          # 2026-04-30 = Tag 119
        self.assertAlmostEqual(r3["paket"], 0.6 * 219 / 130 + 0.4 - 1, places=6)
        self.assertEqual(b["status"], "laeuft")
        self.assertEqual(b["zusammenfassung"]["1"]["besser"], 1)
        self.assertEqual(a["bisher"]["bis"], "2026-05-31")

    def test_zusammenfassung_mehrerer_eintraege(self):
        k = self.kurse
        k["AAA"]["preise"] = 100 + 0 * k["AAA"]["preise"]                 # AAA flach
        k["WELT"]["preise"] = 200 + np.arange(len(k["WELT"]["tage"]), dtype=float)   # Welt steigt
        es = [self.eintrag("2026-01-05"), self.eintrag("2026-02-05"), self.eintrag("2026-05-20")]
        b = tagebuch.bilanz_rechnen(es, k, "WELT", "2026-05-31")
        z1 = b["zusammenfassung"]["1"]
        self.assertEqual(z1["anzahl"], 2)                                  # der Mai-Eintrag ist noch keinen Monat alt
        self.assertEqual(z1["besser"], 0)
        self.assertAlmostEqual(z1["paket_mittel"], 0.0, places=9)
        self.assertGreater(z1["welt_mittel"], 0)
        self.assertEqual(b["naechste_auswertung"], "2026-06-20")           # 1 Monat nach dem Mai-Eintrag
        self.assertEqual(b["zusammenfassung"]["3"]["anzahl"], 2)

    def test_eintraege_aus_der_zukunft_werden_ignoriert(self):
        b = tagebuch.bilanz_rechnen([self.eintrag("2026-02-01"), self.eintrag("2026-09-01")], self.kurse, "WELT", "2026-05-31")
        self.assertEqual(b["anzahl_eintraege"], 1)

    def test_fehlende_kurse_nicht_auswertbar(self):
        k = {t: v for t, v in self.kurse.items() if t != "BBB"}
        a = tagebuch.auswerten(self.eintrag("2026-01-31"), k, "WELT")
        self.assertEqual(a["ergebnisse"], {})                              # ohne Kurse kein Horizont „erreicht“
        self.assertEqual(len(a["offen"]), 4)

    def test_gleiche_haltelogik_wie_pruef_abteilung(self):
        e = self.eintrag("2026-01-31")
        a = tagebuch.auswerten(e, self.kurse, "WELT")
        h = backtest.halten(self.kurse, {"AAA": 60, "BBB": 40}, "2026-01-31", backtest.monat_plus("2026-01-31", 3))
        self.assertAlmostEqual(a["ergebnisse"]["3"]["paket"], round(h["rendite"], 6))


class TestBerichtTeile(MitTempTagebuch):
    def test_offline_banner_an(self):
        status = {"offline": True, "alter_cache_genutzt": [{"ticker": "SPY", "stand": "2026-12-21"},
                                                            {"ticker": "GLD", "stand": "2026-12-19"}]}
        html = empfehlung.offline_banner(status)
        self.assertIn("OFFLINE-MODUS", html)
        self.assertIn("Kurse vom 19.12.2026 genutzt", html)               # der älteste Stand
        self.assertIn('role="alert"', html)

    def test_offline_banner_aus(self):
        self.assertEqual(empfehlung.offline_banner({"offline": False, "alter_cache_genutzt": [{"ticker": "X", "stand": "2026-01-01"}]}), "")
        self.assertEqual(empfehlung.offline_banner({}), "")
        self.assertEqual(empfehlung.offline_banner(None), "")

    def test_offline_ohne_liste(self):
        self.assertIn("gespeicherte Kurse genutzt", empfehlung.offline_banner({"offline": True}))

    def test_bilanz_html_leer_wartet_laeuft(self):
        self.assertIn("noch leer", empfehlung.bilanz_html(None))
        b = tagebuch.bilanz_rechnen([self.eintrag("2026-05-31")], self.kurse, "WELT", "2026-05-31")
        html = empfehlung.bilanz_html(b)
        self.assertIn("Bilanz startet – erste Auswertung in 1 Monat", html)
        self.assertIn("30.06.2026", html)
        b = tagebuch.bilanz_rechnen([self.eintrag("2026-01-31")], self.kurse, "WELT", "2026-05-31")
        html = empfehlung.bilanz_html(b)
        self.assertIn("Bisher 2 von 2 Auswertungen besser", html)
        self.assertIn("▲", html)
        self.assertNotIn("<script", html)


if __name__ == "__main__":
    unittest.main()
