"""Zukunft in 23 Bereichen (bereich_zukunft.py) – synthetisch und ohne Internet,
plus ein Test mit dem echten Speicher (wird übersprungen, wenn der Speicher fehlt)."""
import datetime as dt
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

import hilfe  # noqa: F401  (Projektpfad)
import daten
import laender
import bereich_zukunft as bz

HEUTE = dt.date(2026, 12, 28)


# ---------------------------------------------------------------- synthetische Quellen

def imf_quelle(werte_je_land):
    """{iso2: {jahr: wert}} -> Quelle wie aus hole_quellen()."""
    return {"daten": werte_je_land, "info": "speicher", "abgerufen": "2026-12-28", "url": "https://imf.test",
            "text": "IMF"}


def eurostat_quelle(eintraege):
    return {"daten": eintraege, "info": "speicher", "abgerufen": "2026-12-28", "url": "https://es.test",
            "text": "Eurostat"}


def es_eintrag(iso, zeit, wert, dims, status=""):
    geo = next(x[2] for x in laender.LAENDER if x[0] == iso)
    return {"geo": geo, "zeit": str(zeit), "wert": wert, "status": status, "dims": dict(dims)}


def volle_quellen(laender_liste=None, ohne=()):
    """Für jedes Land und jeden amtlichen Bereich ein Wert (verschieden je Land)."""
    laender_liste = laender_liste or laender.ISO2
    q = {}
    for b in bz.BEREICHE:
        if "imf" in b:
            code = b["imf"][0]
            q[f"zukunft_imf_{code}"] = imf_quelle(
                {iso: {str(j): 1.0 + i * 0.1 + (j - 2025) * 0.01 for j in range(2025, 2031)}
                 for i, iso in enumerate(laender_liste) if (b["key"], iso) not in ohne})
        if "eurostat" in b:
            ds, filt, rechnung = b["eurostat"]
            eintraege = []
            for i, iso in enumerate(laender_liste):
                if (b["key"], iso) in ohne:
                    continue
                if rechnung.startswith("projektion"):
                    eintraege.append(es_eintrag(iso, 2025, 100.0 + i, filt))
                    eintraege.append(es_eintrag(iso, 2050, 90.0 + 2 * i, filt))
                else:
                    eintraege.append(es_eintrag(iso, 2024, 10.0 + i, filt))
            q[f"zukunft_eurostat_{ds}"] = eurostat_quelle(eintraege)
    q["zukunft_imf_indikatoren"] = {"daten": {c: {"source": "World Economic Outlook (October 2026)"}
                                              for c in ("NGDP_RPCH", "PCPIPCH", "LUR", "GGXWDG_NGDP",
                                                        "GGXCNL_NGDP", "BCA_NGDPD", "PPPPC")},
                                    "info": "speicher", "abgerufen": "2026-12-28", "url": "u", "text": "t"}
    return q


def recherche(iso, stab=4, ausblick=1, frieden=3, zaehlt=True, stand="2026-12-20"):
    return {"iso2": iso, "stand": stand, "veraltet": False, "geprueft_von_skeptiker": zaehlt, "zaehlt": zaehlt,
            "bewertung": {"politische_stabilitaet": stab, "wirtschaftsausblick": ausblick,
                          "sozialer_frieden": frieden}}


def alle_recherchen():
    return {iso: recherche(iso, stab=1 + i % 5, ausblick=-2 + i % 5, frieden=1 + (i * 2) % 5)
            for i, iso in enumerate(laender.ISO2)}


EMPFEHLUNG = {
    "stand": "2026-12-28", "profil": "Lang, mittel",
    "empfehlungen": [{"ticker": "A", "name": "Aktien", "anteil_prozent": 60},
                     {"ticker": "B", "name": "Gold", "anteil_prozent": 40}],
    "paket": {"monte_carlo": {"p5": 0.9, "p50": 1.4, "p95": 2.0, "verlust_wahrscheinlichkeit": 0.08,
                              "pfade": 5000, "basis_von": "2021-12-22"},
              "schlimmstes": {"name": "Corona-Crash", "wert": -0.2},
              "historisch": {"Corona-Crash": {"veraenderung": -0.18, "tiefpunkt": -0.2}},
              "hypothetisch": {"Aktien -35 %": -0.15}},
}
SZENARIEN = {"monte_carlo_einstellungen": {"jahre": 5, "startbetrag_eur": 10000},
             "anlagen": {"IWDA.AS": {"monte_carlo": {"p5": 1.0, "p50": 1.6, "verlust_wahrscheinlichkeit": 0.05}}}}


# ---------------------------------------------------------------- Punkte

class TestRangPunkte(unittest.TestCase):

    def test_mehr_ist_besser(self):
        p = bz.rang_punkte({"A": 1.0, "B": 2.0, "C": 3.0}, "hoch_gut")
        self.assertEqual(p, {"A": 0.0, "B": 50.0, "C": 100.0})

    def test_weniger_ist_besser_dreht_um(self):
        p = bz.rang_punkte({"A": 1.0, "B": 2.0, "C": 3.0}, "niedrig_gut")
        self.assertEqual(p, {"A": 100.0, "B": 50.0, "C": 0.0})

    def test_gleichstand_mittlerer_rang(self):
        p = bz.rang_punkte({"A": 1.0, "B": 2.0, "C": 2.0, "D": 3.0}, "hoch_gut")
        self.assertEqual(p["B"], p["C"])
        self.assertAlmostEqual(p["B"], 50.0)
        self.assertEqual((p["A"], p["D"]), (0.0, 100.0))

    def test_null_bleibt_null_und_zaehlt_nicht_mit(self):
        p = bz.rang_punkte({"A": 1.0, "B": None, "C": 3.0}, "hoch_gut")
        self.assertIsNone(p["B"])
        self.assertEqual((p["A"], p["C"]), (0.0, 100.0), "n = Länder MIT Daten")

    def test_nur_ein_land_mit_daten(self):
        self.assertEqual(bz.rang_punkte({"A": 5.0, "B": None}, "hoch_gut"), {"A": 50.0, "B": None})

    def test_keine_daten(self):
        self.assertEqual(bz.rang_punkte({"A": None}, "hoch_gut"), {"A": None})

    def test_inflation_naehe_zu_2_prozent(self):
        p = bz.rang_punkte({"defl": -0.5, "zwei": 2.0, "knapp": 2.4, "hoch": 6.0, "tief": 1.0}, "nahe_2")
        self.assertEqual(p["zwei"], 100.0)
        self.assertEqual(p["hoch"], 0.0, "6 % ist am weitesten weg")
        self.assertGreater(p["knapp"], p["tief"], "2,4 % (0,4 weg) besser als 1,0 % (1,0 weg)")
        self.assertGreater(p["tief"], p["defl"], "Deflation ist schlecht")

    def test_inflation_symmetrisch(self):
        p = bz.rang_punkte({"a": 1.5, "b": 2.5, "c": 5.0}, "nahe_2")
        self.assertEqual(p["a"], p["b"])

    def test_bool_ist_keine_zahl(self):
        self.assertIsNone(bz.rang_punkte({"A": True, "B": 1.0}, "hoch_gut")["A"])

    def test_unbekannte_richtung(self):
        with self.assertRaises(ValueError):
            bz.rang_punkte({"A": 1.0}, "seitwaerts")


class TestSchwelle(unittest.TestCase):

    def zellen(self, n_mit):
        z = {}
        for i, b in enumerate(bz.LAND_BEREICHE):
            z[b["key"]] = {"wert": 1.0 if i < n_mit else None, "punkte": 60.0 if i < n_mit else None}
        return z

    def test_genau_15_reicht(self):
        score, n, grund = bz.land_score(self.zellen(15))
        self.assertEqual((score, n, grund), (60.0, 15, None))

    def test_14_ist_zu_wenig(self):
        score, n, grund = bz.land_score(self.zellen(14))
        self.assertIsNone(score)
        self.assertEqual(n, 14)
        self.assertIn("14/19", grund)

    def test_geldanlage_zaehlt_nicht_fuer_laender(self):
        z = self.zellen(14)
        for b in bz.PAKET_BEREICHE:
            z[b["key"]] = {"wert": 1.0, "punkte": 100.0}
        self.assertIsNone(bz.land_score(z)[0])

    def test_mittelwert(self):
        z = self.zellen(16)
        z[bz.LAND_BEREICHE[0]["key"]]["punkte"] = 0.0
        self.assertAlmostEqual(bz.land_score(z)[0], round((15 * 60.0) / 16, 1))


# ---------------------------------------------------------------- Bereiche aus den Quellen

class TestBereiche(unittest.TestCase):

    def test_23_bereiche_19_plus_4(self):
        self.assertEqual([b["nr"] for b in bz.BEREICHE], list(range(1, 24)))
        self.assertEqual(len(bz.LAND_BEREICHE), 19)
        self.assertEqual(len(bz.PAKET_BEREICHE), 4)
        self.assertEqual(bz.B["inflation"]["richtung"], "nahe_2")
        self.assertEqual(bz.MINDESTENS, 15)

    def test_imf_mittel_ziel_und_wachstum(self):
        q = {"zukunft_imf_NGDP_RPCH": imf_quelle({"DE": {"2027": 1.0, "2028": 2.0, "2029": 3.0, "2030": 4.0}}),
             "zukunft_imf_LUR": imf_quelle({"DE": {"2029": 3.5, "2030": 3.1}}),
             "zukunft_imf_PPPPC": imf_quelle({"DE": {"2025": 100.0, "2030": 120.0}})}
        w = bz._imf_wert(q, bz.B["wachstum"], "DE")
        self.assertEqual((w["wert"], w["periode"], w["code"]), (2.5, "Ø 2027–2030", "NGDP_RPCH"))
        self.assertTrue(w["prognose"])
        self.assertEqual(bz._imf_wert(q, bz.B["arbeitslosigkeit"], "DE")["wert"], 3.1)
        self.assertAlmostEqual(bz._imf_wert(q, bz.B["wohlstand"], "DE")["wert"], 20.0)

    def test_imf_fehlendes_jahr_wird_null_nicht_geschaetzt(self):
        q = {"zukunft_imf_NGDP_RPCH": imf_quelle({"DE": {"2027": 1.0, "2028": 2.0, "2030": 4.0}})}
        w = bz._imf_wert(q, bz.B["wachstum"], "DE")
        self.assertIsNone(w["wert"])
        self.assertIn("nicht alle Jahre", w["grund"])

    def test_imf_reihen_parser(self):
        roh = {"values": {"LUR": {"DEU": {"2023": 3.0, "2030": 2.9, "x": 1}, "USA": {"2030": 4.0},
                                  "FRA": {"2030": None}}}}
        aus = bz.imf_reihen(roh, "LUR")
        self.assertEqual(aus, {"DE": {"2030": 2.9}}, "nur 30 Länder, nur ab 2024, keine None")
        with self.assertRaises(ValueError):
            bz.imf_reihen({"values": {}}, "LUR")

    def test_eurostat_projektion_aenderung(self):
        filt = bz.B["bevoelkerung"]["eurostat"][1]
        q = {"zukunft_eurostat_proj_23np": eurostat_quelle([es_eintrag("DE", 2025, 80.0, filt),
                                                             es_eintrag("DE", 2050, 76.0, filt)])}
        w = bz._amtlich_wert(q, bz.B["bevoelkerung"], "DE", HEUTE)
        self.assertAlmostEqual(w["wert"], -5.0)
        self.assertIn("2025–2050", w["periode"])

    def test_eurostat_zu_alt_wird_null(self):
        filt = bz.B["hochschule"]["eurostat"][1]
        q = {"zukunft_eurostat_edat_lfse_03": eurostat_quelle([es_eintrag("GB", 2019, 50.0, filt)])}
        w = bz._amtlich_wert(q, bz.B["hochschule"], "GB", HEUTE)
        self.assertIsNone(w["wert"])
        self.assertIn("zu alt", w["grund"])

    def test_eurostat_status_wird_weitergegeben(self):
        filt = bz.B["forschung"]["eurostat"][1]
        q = {"zukunft_eurostat_rd_e_gerdtot": eurostat_quelle([es_eintrag("DE", 2025, 3.1, filt, "p")])}
        w = bz._amtlich_wert(q, bz.B["forschung"], "DE", HEUTE)
        self.assertEqual((w["status"], w["status_text"]), ("p", "vorläufig"))

    def test_eurostat_falscher_filter_zaehlt_nicht(self):
        q = {"zukunft_eurostat_rd_e_gerdtot": eurostat_quelle(
            [es_eintrag("DE", 2025, 0.5, {"sectperf": "GOV", "unit": "PC_GDP"})])}
        self.assertIsNone(bz._amtlich_wert(q, bz.B["forschung"], "DE", HEUTE)["wert"])

    def test_weltbank_nur_als_ersatz(self):
        filt = bz.B["geburtenrate"]["eurostat"][1]
        q = {"zukunft_eurostat_tps00199": eurostat_quelle([es_eintrag("DE", 2024, 1.35, filt)]),
             "zukunft_weltbank_SP.DYN.TFRT.IN": eurostat_quelle({"DE": {"zeit": "2024", "wert": 1.4},
                                                                 "GB": {"zeit": "2024", "wert": 1.55}})}
        de = bz._amtlich_wert(q, bz.B["geburtenrate"], "DE", HEUTE)
        gb = bz._amtlich_wert(q, bz.B["geburtenrate"], "GB", HEUTE)
        self.assertEqual((de["wert"], de["quelle"]), (1.35, "Eurostat tps00199"))
        self.assertEqual((gb["wert"], gb["quelle"]), (1.55, "Weltbank SP.DYN.TFRT.IN"))
        self.assertIn("Ersatz-Quelle", gb["hinweis"])

    def test_bereich_ohne_weltbank_bleibt_null(self):
        q = {"zukunft_eurostat_tps00019": eurostat_quelle([])}
        w = bz._amtlich_wert(q, bz.B["zuwanderung"], "GB", HEUTE)
        self.assertIsNone(w["wert"])
        self.assertEqual(w["quelle"], "Eurostat tps00019")

    def test_quelle_nicht_erreichbar(self):
        q = {"zukunft_imf_LUR": {"daten": None, "info": "nicht erreichbar (offline)"}}
        w = bz._imf_wert(q, bz.B["arbeitslosigkeit"], "DE")
        self.assertIsNone(w["wert"])
        self.assertIn("nicht erreichbar", w["grund"])


class TestKI(unittest.TestCase):

    def test_ki_markiert_mit_datum(self):
        w = bz._ki_wert({"DE": recherche("DE", stab=4)}, bz.B["ki_stabilitaet"], "DE")
        self.assertEqual(w["wert"], 4.0)
        self.assertTrue(w["ki"])
        self.assertEqual(w["art"], "ki")
        self.assertEqual(w["ki_hinweis"], "KI-Einschätzung, keine amtliche Zahl")
        self.assertIn("keine amtliche Zahl", w["quelle"])
        self.assertEqual((w["recherche_stand"], w["periode"]), ("2026-12-20", "2026-12-20"))

    def test_nicht_geprueft_zaehlt_nicht(self):
        w = bz._ki_wert({"DE": recherche("DE", zaehlt=False)}, bz.B["ki_frieden"], "DE")
        self.assertIsNone(w["wert"])
        self.assertTrue(w["ki"])
        self.assertIn("Skeptiker", w["grund"])

    def test_fehlende_datei(self):
        w = bz._ki_wert({}, bz.B["ki_ausblick"], "DE")
        self.assertIsNone(w["wert"])
        self.assertEqual(w["ki_hinweis"], bz.KI_HINWEIS)

    def test_null_feld_bleibt_null(self):
        r = recherche("DE")
        r["bewertung"]["wirtschaftsausblick"] = None
        self.assertIsNone(bz._ki_wert({"DE": r}, bz.B["ki_ausblick"], "DE")["wert"])


class TestGeldanlage(unittest.TestCase):

    def test_werte_aus_paket(self):
        g = bz.baue_geldanlage(EMPFEHLUNG, SZENARIEN)
        b = g["bereiche"]
        self.assertEqual(b["paket_mittel"]["wert"], 1.4)
        self.assertEqual(b["paket_mittel"]["euro_aus_start"], 14000)
        self.assertEqual(b["paket_schlecht"]["wert"], 0.9)
        self.assertEqual(b["paket_verlust"]["wert"], 8.0)
        self.assertEqual(b["paket_stress"]["wert"], -20.0)
        self.assertEqual(b["paket_stress"]["szenario"], "Corona-Crash")
        self.assertEqual(b["paket_mittel"]["vergleich_msci_world"]["wert"], 1.6)
        self.assertEqual(g["fehlt"], [])
        self.assertEqual([t["ticker"] for t in g["paket"]], ["A", "B"])
        for z in b.values():
            self.assertIsNone(z["punkte"], "keine Länder-Punkte für das Paket")

    def test_nichts_gespeichert_nichts_gerechnet(self):
        g = bz.baue_geldanlage({"stand": "2026-12-28", "paket": {}}, None)
        self.assertTrue(all(z["wert"] is None for z in g["bereiche"].values()))
        self.assertEqual({f["bereich"] for f in g["fehlt"]}, {20, 21, 22, 23})
        self.assertIn("monte_carlo.p50", g["bereiche"]["paket_mittel"]["grund"])

    def test_kaputte_datei(self):
        g = bz.baue_geldanlage(None, "kaputt")
        self.assertEqual(len(g["fehlt"]), 4)


# ---------------------------------------------------------------- Gesamtergebnis

class TestGesamt(unittest.TestCase):

    def setUp(self):
        daten.setze_offline(False)
        self.addCleanup(daten.setze_offline, False)

    def pruefe_schema(self, erg):
        for k in ("titel", "formel", "bereiche", "laender", "rangliste", "unter_schwelle", "geldanlage",
                  "quellen", "datenstand", "mindestens"):
            self.assertIn(k, erg)
        self.assertEqual(len(erg["bereiche"]), 23)
        self.assertEqual(set(erg["laender"]), set(laender.ISO2))
        for teil in ("punkte", "inflation", "land"):
            self.assertTrue(erg["formel"][teil])
        for iso, l in erg["laender"].items():
            self.assertEqual(set(l["bereiche"]), {b["key"] for b in bz.LAND_BEREICHE})
            for key, z in l["bereiche"].items():
                for feld in ("wert", "punkte", "quelle", "code", "periode", "einheit", "richtung", "art"):
                    self.assertIn(feld, z, f"{iso}/{key}: {feld}")
                if z["wert"] is not None:
                    self.assertTrue(z["quelle"] and z["periode"], f"{iso}/{key}: Wert ohne Quelle/Zeitraum")
                    self.assertIsNotNone(z["punkte"])
                    self.assertTrue(0 <= z["punkte"] <= 100)
                else:
                    self.assertIsNone(z["punkte"])
                    self.assertTrue(z.get("grund"), f"{iso}/{key}: null ohne Grund")
                if bz.B[key]["art"] == "ki":
                    self.assertTrue(z["ki"])
                    self.assertEqual(z["ki_hinweis"], bz.KI_HINWEIS)
                else:
                    self.assertNotIn("ki", z)
        for z in erg["geldanlage"]["bereiche"].values():
            if z["wert"] is not None:
                self.assertTrue(z["quelle"] and z["periode"])
        json.dumps(erg, allow_nan=False)      # gültiges JSON, kein NaN

    def test_voll(self):
        erg = bz.baue_zukunft(volle_quellen(), alle_recherchen(), EMPFEHLUNG, SZENARIEN, HEUTE)
        self.pruefe_schema(erg)
        self.assertEqual(len(erg["rangliste"]), 30)
        self.assertEqual(erg["unter_schwelle"], {})
        for b in erg["bereiche"][:19]:
            self.assertEqual(b["mit_daten"], 30, b["key"])
        punkte = [erg["laender"][i]["zukunft_punkte"] for i in erg["rangliste"]]
        self.assertEqual(punkte, sorted(punkte, reverse=True))

    def test_luecken_bleiben_null_und_schwelle(self):
        # GB: 5 amtliche Bereiche fehlen -> 14/19 -> kein Zukunfts-Wert; DE: 1 fehlt -> 18/19 -> Wert
        fehlen = {(k, "GB") for k in ("bevoelkerung", "alterung", "digital", "hochschule", "zuwanderung")}
        fehlen.add(("forschung", "DE"))
        erg = bz.baue_zukunft(volle_quellen(ohne=fehlen), alle_recherchen(), EMPFEHLUNG, SZENARIEN, HEUTE)
        self.pruefe_schema(erg)
        gb, de = erg["laender"]["GB"], erg["laender"]["DE"]
        self.assertIsNone(gb["zukunft_punkte"])
        self.assertEqual(gb["anzahl_mit_daten"], 14)
        self.assertIn("14/19", gb["grund"])
        self.assertEqual(erg["unter_schwelle"], {"GB": 14})
        self.assertNotIn("GB", erg["rangliste"])
        self.assertIsNone(de["bereiche"]["forschung"]["wert"])
        self.assertIsNone(de["bereiche"]["forschung"]["punkte"])
        self.assertEqual(de["anzahl_mit_daten"], 18)
        self.assertIsNotNone(de["zukunft_punkte"])
        info = {b["key"]: b for b in erg["bereiche"]}
        self.assertEqual(info["forschung"]["mit_daten"], 29)

    def test_ohne_jede_quelle(self):
        erg = bz.baue_zukunft({}, {}, None, None, HEUTE)
        self.pruefe_schema(erg)
        self.assertEqual(erg["rangliste"], [])
        self.assertEqual(len(erg["unter_schwelle"]), 30)

    def test_offline_nimmt_alten_speicher(self):
        tmp = tempfile.mkdtemp(prefix="rw_zukunft_")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        with mock.patch.object(laender, "CACHE_L", tmp):
            pfad = os.path.join(tmp, "zukunft_imf_LUR.json")
            daten.schreib_json(pfad, {"abgerufen": "2026-01-01", "url": "u", "daten": {"DE": {"2030": 3.0}}})
            daten.setze_offline(True)
            d, info, abgerufen, _ = laender.mit_speicher("zukunft_imf_LUR", lambda: 1 / 0, heute=HEUTE)
            self.assertEqual(d, {"DE": {"2030": 3.0}})
            self.assertIn("alter Speicher", info)
            d2, info2, _, _ = laender.mit_speicher("zukunft_imf_GIBTESNICHT", lambda: 1 / 0, heute=HEUTE)
            self.assertIsNone(d2)

    def test_auftraege_ohne_personendaten(self):
        for s, _, _ in bz.auftraege(HEUTE):
            self.assertTrue(s.startswith("zukunft_"), s)
        urls = [bz.eurostat_url(*b["eurostat"], HEUTE) for b in bz.BEREICHE if "eurostat" in b]
        for u in urls:
            self.assertTrue(u.startswith("https://ec.europa.eu/eurostat/"))
            self.assertIn("geo=DE", u)
        self.assertIn("time=2050", bz.eurostat_url(*bz.B["bevoelkerung"]["eurostat"], HEUTE))


# ---------------------------------------------------------------- echter Speicher

def _speicher_da():
    return all(os.path.exists(os.path.join(laender.CACHE_L, s + ".json")) for s, _, _ in bz.auftraege(HEUTE))


@unittest.skipUnless(_speicher_da(), "Speicher cache/laender/zukunft_*.json fehlt (erst python bereich_zukunft.py)")
class TestEchterSpeicher(unittest.TestCase):

    def setUp(self):
        daten.setze_offline(True)
        self.addCleanup(daten.setze_offline, False)

    def test_aus_speicher_plausibel(self):
        quellen = bz.hole_quellen(heute=laender.heute_datum())
        rech, _ = laender.lade_recherche_laender()
        erg = bz.baue_zukunft(quellen, rech, daten.lies_json(bz.EMPFEHLUNG_DATEI),
                              daten.lies_json(bz.SZENARIEN_DATEI))
        TestGesamt.pruefe_schema(self, erg)
        info = {b["key"]: b for b in erg["bereiche"]}
        for key in ("wachstum", "inflation", "arbeitslosigkeit", "schulden", "haushalt", "leistungsbilanz"):
            self.assertGreaterEqual(info[key]["mit_daten"], 28, key)
        de = erg["laender"]["DE"]["bereiche"]
        self.assertTrue(-3 < de["wachstum"]["wert"] < 6)
        self.assertTrue(-1 < de["inflation"]["wert"] < 10)
        self.assertTrue(20 < de["schulden"]["wert"] < 150)
        self.assertTrue(0.8 < de["geburtenrate"]["wert"] < 2.5)
        self.assertIn("World Economic Outlook", de["wachstum"]["quelle"])
        self.assertGreaterEqual(len(erg["rangliste"]), 20)


if __name__ == "__main__":
    unittest.main()
