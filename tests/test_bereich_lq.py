"""Lebensqualität in 23 Bereichen (bereich_lq.py): Perzentil-Punkte, 18er-Regel, fehlende Werte, Schema –
alles ohne Internet. Ein Test liest den echten Speicher und wird übersprungen, wenn er fehlt."""
import datetime as dt
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

import hilfe  # noqa: F401  (Projektpfad)
import bereich_lq as lq
import daten
import laender

HEUTE = dt.date(2026, 12, 28)


# ---------------------------------------------------------------- synthetische Quellen

def _q(d, text="test"):
    return {"daten": d, "info": "speicher", "abgerufen": "2026-12-27", "url": "https://example.org/api", "text": text}


def synth_quellen(ohne=(), jahr="2025"):
    """Alle Quellen aller Bereiche, jedes Land mit eigenem Wert (Index i). `ohne`: Länder ohne jede Zahl."""
    quellen = {}
    laender_ok = [(i, x) for i, x in enumerate(laender.LAENDER) if x[0] not in ohne]
    for b in lq.BEREICHE:
        for kand in b["kandidaten"]:
            s = lq.schluessel_von(kand)
            if s is None or s in quellen:
                continue
            art = kand[0]
            if art in ("eurostat", "radar"):
                dims = dict(kand[2]) if art == "radar" else {}
                zeit = "2026-S1" if kand[1] == "nrg_pc_204" else ("2026-10" if kand[1] == "une_m" else jahr)
                quellen[s] = _q([{"geo": x[2], "zeit": zeit, "wert": 10.0 + i, "status": "", "dims": dims}
                                 for i, x in laender_ok])
            elif art == "ons":
                quellen[s] = _q({"zeit": "2026-10", "wert": 4.0})
            elif art == "weltbank":
                quellen[s] = _q({x[0]: {"zeit": "2024", "wert": 1.0 + i} for i, x in laender_ok})
            elif art == "cckp":
                quellen[s] = _q({"version": "4.09",
                                 "werte": {x[0]: {"zeit": "1991-2020", "wert": 5.0 + i} for i, x in laender_ok}})
    return quellen


def synth_recherche(ohne=()):
    aus = {}
    for i, x in enumerate(laender.LAENDER):
        if x[0] in ohne:
            continue
        aus[x[0]] = {"steuern": {"mwst_standard_prozent": 17.0 + i % 9, "stand": "2026", "quellen_idx": [0]},
                     "quellen": [{"titel": "Amt", "url": f"https://example.org/{x[0]}", "datum": "2026-06-30"}],
                     "geprueft_von_skeptiker": True}
    return aus


# ---------------------------------------------------------------- Tests

class TestPerzentil(unittest.TestCase):
    def test_mehr_ist_besser(self):
        p = lq.perzentil_punkte({"A": 1, "B": 2, "C": 3, "D": 4, "E": 5}, "hoch_gut")
        self.assertEqual(p, {"A": 0.0, "B": 25.0, "C": 50.0, "D": 75.0, "E": 100.0})

    def test_weniger_ist_besser_dreht_um(self):
        p = lq.perzentil_punkte({"A": 1, "B": 2, "C": 3, "D": 4, "E": 5}, "niedrig_gut")
        self.assertEqual(p["A"], 100.0)
        self.assertEqual(p["E"], 0.0)

    def test_gleichstand_bekommt_mittelrang(self):
        p = lq.perzentil_punkte({"A": 1, "B": 2, "C": 2, "D": 3, "E": 4}, "hoch_gut")
        self.assertEqual(p["B"], p["C"])
        self.assertEqual(p["B"], 100 * (1 + 0.5) / 4)

    def test_fehlende_bleiben_null_und_zaehlen_nicht(self):
        p = lq.perzentil_punkte({"A": 1, "B": None, "C": 3, "D": 4, "E": 5, "F": 6, "G": float("nan")}, "hoch_gut")
        self.assertIsNone(p["B"])
        self.assertIsNone(p["G"])
        self.assertEqual(p["A"], 0.0)      # Rang nur unter den 5 Ländern mit Daten
        self.assertEqual(p["F"], 100.0)

    def test_zu_wenige_laender_keine_punkte(self):
        p = lq.perzentil_punkte({"A": 1, "B": 2, "C": 3, "D": 4}, "hoch_gut")
        self.assertTrue(all(v is None for v in p.values()))

    def test_bool_ist_keine_zahl(self):
        p = lq.perzentil_punkte({"A": True, "B": 2, "C": 3, "D": 4, "E": 5, "F": 6}, "hoch_gut")
        self.assertIsNone(p["A"])


class TestSaeule(unittest.TestCase):
    def test_18_von_23_reicht(self):
        punkte = [50.0] * 17 + [80.0] + [None] * 5
        p, n = lq.saeulen_punkte(punkte)
        self.assertEqual(n, 18)
        self.assertAlmostEqual(p, round((50 * 17 + 80) / 18, 1))

    def test_17_von_23_zu_wenig(self):
        p, n = lq.saeulen_punkte([50.0] * 17 + [None] * 6)
        self.assertIsNone(p)
        self.assertEqual(n, 17)

    def test_23_bereiche_und_formel(self):
        self.assertEqual(len(lq.BEREICHE), 23)
        self.assertEqual([b["nr"] for b in lq.BEREICHE], list(range(1, 24)))
        self.assertEqual(len({b["key"] for b in lq.BEREICHE}), 23)
        for b in lq.BEREICHE:
            self.assertIn(b["richtung"], lq.RICHTUNG_TEXT)
            self.assertTrue(b["kandidaten"] and b["einheit"] and b["hilfe"])


class TestBereichWert(unittest.TestCase):
    def test_eurostat_wert_mit_quelle_und_jahr(self):
        z = lq.bereich_wert(synth_quellen(), lq.BZ["gini"], "DE", heute=HEUTE)
        self.assertIsNotNone(z["wert"])
        self.assertEqual((z["quelle"], z["datensatz"], z["jahr"], z["periode"]), ("Eurostat", "ilc_di12", 2025, "2025"))
        self.assertEqual(z["richtung"], "niedrig_gut")
        self.assertEqual(z["einheit"], lq.BZ["gini"]["einheit"])

    def test_fehlender_wert_bleibt_null_mit_grund(self):
        z = lq.bereich_wert(synth_quellen(ohne=("CH",)), lq.BZ["gini"], "CH", heute=HEUTE)
        self.assertIsNone(z["wert"])
        self.assertIn("kein Wert", z["grund"])

    def test_quelle_nicht_geladen(self):
        z = lq.bereich_wert({}, lq.BZ["gini"], "DE", heute=HEUTE)
        self.assertIsNone(z["wert"])
        self.assertTrue(z["grund"])

    def test_wert_ohne_jahr_wird_verworfen(self):
        q = synth_quellen()
        q["lq23_eurostat_ilc_di12"]["daten"] = [{"geo": "DE", "zeit": "", "wert": 30.0, "status": "", "dims": {}}]
        z = lq.bereich_wert(q, lq.BZ["gini"], "DE", heute=HEUTE)
        self.assertIsNone(z["wert"])

    def test_zu_alter_wert_zaehlt_nicht(self):
        q = synth_quellen(jahr="2018")
        z = lq.bereich_wert(q, lq.BZ["gini"], "DE", heute=HEUTE)
        self.assertIsNone(z["wert"])
        self.assertIn("2018", z["grund"])

    def test_klimanormal_ist_nicht_zu_alt(self):
        z = lq.bereich_wert(synth_quellen(), lq.BZ["klima"], "DE", heute=dt.date(2040, 1, 1))
        self.assertIsNotNone(z["wert"])
        self.assertEqual(z["periode"], "1991-2020")

    def test_veraltete_vorrang_quelle_verliert(self):
        q = synth_quellen()
        q["eurostat_lebenserw"]["daten"] = [{"geo": "UK", "zeit": "2018", "wert": 81.0, "status": "", "dims": {}}]
        z = lq.bereich_wert(q, lq.BZ["lebenserwartung"], "GB", heute=HEUTE)
        self.assertEqual(z["datensatz"], "SP.DYN.LE00.IN")
        self.assertEqual(z["jahr"], 2024)

    def test_ons_nur_fuer_grossbritannien(self):
        q = synth_quellen(ohne=("GB",))
        z = lq.bereich_wert(q, lq.BZ["arbeitslosigkeit"], "GB", heute=HEUTE)
        self.assertEqual(z["quelle"], "ONS (britisches Statistikamt)")
        z = lq.bereich_wert(q, lq.BZ["arbeitslosigkeit"], "DE", heute=HEUTE)
        self.assertEqual(z["datensatz"], "une_rt_m")

    def test_radar_filter_waehlt_lebensmittel(self):
        q = synth_quellen()
        q["eurostat_ppp"]["daten"] = [
            {"geo": "DE", "zeit": "2025", "wert": 99.0, "status": "", "dims": {"ppp_cat18": "E011"}},
            {"geo": "DE", "zeit": "2025", "wert": 102.0, "status": "", "dims": {"ppp_cat18": "A0101"}}]
        self.assertEqual(lq.bereich_wert(q, lq.BZ["lebensmittel_preise"], "DE", heute=HEUTE)["wert"], 102.0)

    def test_eurostat_status_wird_mitgegeben(self):
        q = synth_quellen()
        q["lq23_eurostat_ilc_di12"]["daten"][0]["status"] = "p"
        geo = q["lq23_eurostat_ilc_di12"]["daten"][0]["geo"]
        iso = laender.ES_ZU_ISO[geo]
        z = lq.bereich_wert(q, lq.BZ["gini"], iso, heute=HEUTE)
        self.assertEqual((z["status"], z["status_text"]), ("p", "vorläufig"))


class TestRecherche(unittest.TestCase):
    def test_gepruefte_mwst_mit_quelle(self):
        z = lq.bereich_wert({}, lq.BZ["mwst"], "DE", synth_recherche(), HEUTE)
        self.assertIsNotNone(z["wert"])
        self.assertEqual(z["jahr"], 2026)
        self.assertTrue(z["seite"].startswith("https://"))

    def test_ungepruefte_mwst_zaehlt_nicht(self):
        r = synth_recherche()
        r["DE"]["geprueft_von_skeptiker"] = False
        self.assertIsNone(lq.bereich_wert({}, lq.BZ["mwst"], "DE", r, HEUTE)["wert"])

    def test_mwst_ohne_quelle_zaehlt_nicht(self):
        r = synth_recherche()
        r["DE"]["steuern"]["quellen_idx"] = []
        self.assertIsNone(lq.bereich_wert({}, lq.BZ["mwst"], "DE", r, HEUTE)["wert"])


class TestParser(unittest.TestCase):
    def test_cckp(self):
        roh = {"data": {x[3]: {"1991-07": 5.0 + i} for i, x in enumerate(laender.LAENDER)} | {"USA": {"1991-07": 1}}}
        w = lq.cckp_werte(roh)
        self.assertEqual(len(w), 30)
        self.assertEqual(w["AT"], {"zeit": "1991-2020", "wert": 5.0})

    def test_cckp_leer(self):
        with self.assertRaises(ValueError):
            lq.cckp_werte({"data": []})

    def test_eindeutig(self):
        e = [{"dims": {"sex": "T"}}, {"dims": {"sex": "M"}}]
        with self.assertRaises(ValueError):
            lq.eindeutig(e)
        self.assertEqual(lq.eindeutig(e[:1]), e[:1])

    def test_eurostat_url_ohne_schluessel_und_mit_allen_laendern(self):
        url = lq._eurostat_url("ilc_di12", {"age": "TOTAL"}, "jahr", HEUTE)
        self.assertIn("ilc_di12?", url)
        self.assertIn("sinceTimePeriod=2018", url)
        self.assertEqual(url.count("geo="), 30)
        self.assertIn("geo=EL", url)
        self.assertIn("geo=UK", url)
        self.assertIn("lastTimePeriod=8", lq._eurostat_url("nrg_pc_204", {}, 8, HEUTE))


class TestGanzeSaeule(unittest.TestCase):
    def setUp(self):
        self.lq = lq.baue_lq(synth_quellen(ohne=("GB",)), synth_recherche(ohne=("GB",)), HEUTE)

    def test_schema_und_json(self):
        d = json.loads(json.dumps(self.lq, ensure_ascii=False))
        for feld in ("version", "titel", "formel", "bereiche", "laender", "rangliste", "quellen", "hinweis"):
            self.assertIn(feld, d)
        self.assertEqual(len(d["bereiche"]), 23)
        self.assertEqual(set(d["laender"]), set(laender.ISO2))
        self.assertIn("Rang", d["formel"]["bereich"])
        self.assertEqual(d["formel"]["mindestens_bereiche"], 18)
        for b in d["bereiche"]:
            for feld in ("nr", "key", "name", "richtung", "richtung_text", "einheit", "laender_mit_daten", "quellen"):
                self.assertIn(feld, b)
            self.assertNotIn("kandidaten", b)

    def test_nie_ein_wert_ohne_quelle_und_jahr(self):
        for iso, e in self.lq["laender"].items():
            self.assertEqual(len(e["werte"]), 23)
            for key, z in e["werte"].items():
                self.assertEqual(z["richtung"], lq.BZ[key]["richtung"])
                if z["wert"] is None:
                    self.assertIsNone(z.get("punkte"))
                    self.assertTrue(z.get("grund"), (iso, key))
                else:
                    for feld in ("quelle", "datensatz", "periode", "jahr", "einheit"):
                        self.assertTrue(z.get(feld), (iso, key, feld))
                    self.assertIsInstance(z["jahr"], int)
                    self.assertTrue(0 <= z["punkte"] <= 100)

    def test_land_ohne_daten_bekommt_keine_punkte(self):
        gb = self.lq["laender"]["GB"]
        self.assertIsNone(gb["punkte"])
        self.assertIsNone(gb["rang"])
        self.assertEqual(gb["grund"], f"zu wenig Daten ({gb['bereiche_mit_punkten']}/23)")
        self.assertLess(gb["bereiche_mit_punkten"], 18)
        self.assertNotIn("GB", self.lq["rangliste"])

    def test_andere_laender_haben_punkte_und_rang(self):
        for iso in laender.ISO2:
            if iso == "GB":
                continue
            e = self.lq["laender"][iso]
            self.assertEqual(e["bereiche_mit_daten"], 23)
            self.assertIsNotNone(e["punkte"])
            self.assertGreaterEqual(e["rang"], 1)
        self.assertEqual(len(self.lq["rangliste"]), 29)
        erster = self.lq["laender"][self.lq["rangliste"][0]]
        self.assertEqual(erster["rang"], 1)

    def test_richtung_in_den_punkten(self):
        # synthetisch: Wert steigt mit der Listen-Position -> bei "mehr = besser" hat das letzte Land 100
        e = self.lq["laender"]
        self.assertEqual(e["NO"]["werte"]["netto_lohn"]["punkte"], 100.0)
        self.assertEqual(e["NO"]["werte"]["gini"]["punkte"], 0.0)
        self.assertEqual(e["AT"]["werte"]["gini"]["punkte"], 100.0)

    def test_bereichs_quellen_nennen_laender(self):
        for b in self.lq["bereiche"]:
            gezaehlt = sum(len(g["laender"]) for g in b["quellen"])
            self.assertEqual(gezaehlt, b["laender_mit_daten"], b["key"])

    def test_17_bereiche_reichen_nicht(self):
        q = synth_quellen()
        # Deutschland verliert 6 Eurostat-Bereiche -> 17/23
        weg = ["lq23_eurostat_ilc_di12", "lq23_eurostat_ilc_peps01n", "lq23_eurostat_ilc_lvho05a",
               "lq23_eurostat_ilc_lvho07a", "lq23_eurostat_tespm110", "lq23_eurostat_tepsr_sp210"]
        for s in weg:
            q[s]["daten"] = [e for e in q[s]["daten"] if e["geo"] != "DE"]
        d = lq.baue_lq(q, synth_recherche(), HEUTE)["laender"]["DE"]
        self.assertEqual(d["bereiche_mit_daten"], 17)
        self.assertIsNone(d["punkte"])
        self.assertEqual(d["grund"], "zu wenig Daten (17/23)")
        q[weg[0]]["daten"].append({"geo": "DE", "zeit": "2025", "wert": 30.0, "status": "", "dims": {}})
        self.assertIsNotNone(lq.baue_lq(q, synth_recherche(), HEUTE)["laender"]["DE"]["punkte"])


class TestOffline(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        daten.setze_offline(False)
        self.addCleanup(daten.setze_offline, False)

    def test_offline_ohne_speicher_alles_null_ohne_netz(self):
        ziel = os.path.join(self.tmp, "laender", "lq23.json")
        with mock.patch.object(laender, "CACHE_L", os.path.join(self.tmp, "cache")), \
                mock.patch.object(laender, "RECHERCHE_L", os.path.join(self.tmp, "rech")), \
                mock.patch.object(lq, "LQ_DATEI", ziel), \
                mock.patch.object(daten.urllib.request, "urlopen", side_effect=AssertionError("kein Netz!")), \
                mock.patch("builtins.print"):
            self.assertEqual(lq.main(["--offline"]), 0)
        d = daten.lies_json(ziel)
        self.assertTrue(d["offline"])
        for e in d["laender"].values():
            self.assertIsNone(e["punkte"])
            self.assertTrue(all(z["wert"] is None for z in e["werte"].values()))

    def test_offline_nutzt_alten_speicher(self):
        cache = os.path.join(self.tmp, "cache")
        roh = [{"geo": x[2], "zeit": "2025", "wert": 20.0 + i, "status": "", "dims": {}}
               for i, x in enumerate(laender.LAENDER)]
        daten.schreib_json(os.path.join(cache, "lq23_eurostat_ilc_di12.json"),
                           {"abgerufen": "2026-01-01", "url": "https://example.org", "daten": roh})
        daten.setze_offline(True)
        with mock.patch.object(laender, "CACHE_L", cache), \
                mock.patch.object(daten.urllib.request, "urlopen", side_effect=AssertionError("kein Netz!")):
            q = lq.hole_quellen(heute=HEUTE)
        self.assertIn("alter Speicher", q["lq23_eurostat_ilc_di12"]["info"])
        z = lq.bereich_wert(q, lq.BZ["gini"], "AT", heute=HEUTE)
        self.assertEqual(z["wert"], 20.0)


ECHT = os.path.join(laender.CACHE_L, "lq23_eurostat_earn_nt_net.json")


@unittest.skipUnless(os.path.exists(ECHT), "echter Speicher fehlt (cache/ liegt nicht im Repo, erst bereich_lq.py)")
class TestEchterSpeicher(unittest.TestCase):
    def setUp(self):
        daten.setze_offline(True)
        self.addCleanup(daten.setze_offline, False)
        with mock.patch.object(daten.urllib.request, "urlopen", side_effect=AssertionError("kein Netz!")):
            self.quellen = lq.hole_quellen()
        recherche, _ = laender.lade_recherche_laender()
        self.lq = lq.baue_lq(self.quellen, recherche)

    def test_jede_zahl_hat_quelle_und_jahr(self):
        for iso, e in self.lq["laender"].items():
            for key, z in e["werte"].items():
                if z["wert"] is not None:
                    self.assertTrue(z["quelle"] and z["datensatz"] and z["periode"], (iso, key))
                    self.assertIsInstance(z["jahr"], int)

    def test_plausible_bereiche(self):
        grenzen = {"lebenserwartung": (70, 90), "mwst": (0, 30), "gigabit": (0, 100), "zufriedenheit": (4, 10),
                   "gini": (15, 50), "klima": (-5, 25), "strompreis": (0.03, 1.0), "arbeitsstunden": (25, 50),
                   "rente": (0.2, 1.2), "korruption": (-2.5, 2.5)}
        for iso, e in self.lq["laender"].items():
            for key, (lo, hi) in grenzen.items():
                w = e["werte"][key]["wert"]
                if w is not None:
                    self.assertTrue(lo <= w <= hi, (iso, key, w))

    def test_deutschland_hat_genug_daten(self):
        de = self.lq["laender"]["DE"]
        self.assertGreaterEqual(de["bereiche_mit_daten"], 18)
        self.assertIsNotNone(de["punkte"])
        self.assertEqual(de["werte"]["mwst"]["wert"], 19.0)


if __name__ == "__main__":
    unittest.main()
