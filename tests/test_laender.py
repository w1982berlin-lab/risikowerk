"""Länder-Radar (laender.py): Parser, Speicher-Regel, Recherche-Prüfung, Index, Karte, Seite – alles ohne Internet."""
import datetime as dt
import html.parser
import json
import os
import re
import shutil
import tempfile
import unittest
from unittest import mock

import hilfe  # noqa: F401  (Projektpfad)
import daten
import laender

HEUTE = dt.date(2026, 12, 22)


# ---------------------------------------------------------------- kleine Beispieldaten

def jsonstat(werte, status=None, zeiten=("2025-10", "2025-11"), geos=("DE", "EL", "EU27_2020"), extra=None):
    """Mini-Eurostat-Antwort: Dimensionen freq, unit, [extra], geo, time (wie die echte API)."""
    ids, size, dim = ["freq", "unit"], [1, 1], {"freq": {"category": {"index": {"M": 0}}},
                                                 "unit": {"category": {"index": {"RCH_A": 0}}}}
    if extra:
        name, codes = extra
        ids.append(name)
        size.append(len(codes))
        dim[name] = {"category": {"index": {c: i for i, c in enumerate(codes)}}}
    ids += ["geo", "time"]
    size += [len(geos), len(zeiten)]
    dim["geo"] = {"category": {"index": {g: i for i, g in enumerate(geos)}}}
    dim["time"] = {"category": {"index": {t: i for i, t in enumerate(zeiten)}}}
    d = {"version": "2.0", "class": "dataset", "id": ids, "size": size, "dimension": dim, "value": werte}
    if status is not None:
        d["status"] = status
    return d


def recherche_roh(**aenderung):
    r = {
        "iso2": "DE", "land": "Deutschland", "stand": "2026-12-20",
        "lage_zusammenfassung": "Kurz und einfach.",
        "regierung": {"regierung": "Koalition", "naechste_wahl": "2029", "hinweis": "regulär"},
        "themen": [{"thema": "Haushalt", "einschaetzung": "eng", "wirkung": -1},
                   {"thema": "Export", "einschaetzung": "stabil", "wirkung": 7}],
        "bewertung": {"politische_stabilitaet": 4, "wirtschaftsausblick": 0, "sozialer_frieden": 3,
                      "ki_gesamt": 1, "begruendung": "weil", "vertrauen": 3},
        "steuern": {"mwst_standard_prozent": 19.0, "einkommensteuer_spitze_prozent": 45.0,
                    "koerperschaftsteuer_prozent": 29.9, "stand": "2026", "quellen_idx": [0, 1]},
        "kosten_hinweise": [{"thema": "Miete", "text": "steigt", "quellen_idx": [1]}],
        "risiken": ["R1"], "chancen": ["C1"],
        "quellen": [{"titel": "Amt", "url": "https://example.org/a", "datum": "2026-12-01"},
                    {"titel": "Zeitung", "url": "https://example.org/b", "datum": "2026-12-02"}],
        "geprueft_von_skeptiker": True, "skeptiker_notizen": "ok",
    }
    r.update(aenderung)
    return r


class MitTemp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="rw_laender_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        daten.setze_offline(False)
        self.addCleanup(daten.setze_offline, False)


# ---------------------------------------------------------------- Eurostat

class TestEurostat(unittest.TestCase):

    def test_jsonstat_dict_werte_und_status(self):
        # Reihenfolge der Werte: geo x time -> 0:DE/10, 1:DE/11, 2:EL/10, 3:EL/11, 4:EU/10, 5:EU/11
        roh = jsonstat({"0": 2.5, "1": 2.7, "3": 4.4, "4": 3.6, "5": None}, status={"1": "p"})
        werte = laender.jsonstat_werte(roh)
        self.assertEqual(len(werte), 4, "None wird übersprungen")
        neu = laender.neueste(werte)
        self.assertEqual(neu["DE"]["wert"], 2.7)
        self.assertEqual(neu["DE"]["zeit"], "2025-11")
        self.assertEqual(neu["DE"]["status"], "p")
        self.assertEqual(neu["EL"]["zeit"], "2025-11")
        self.assertEqual(neu["EU27_2020"]["zeit"], "2025-10", "neuester VORHANDENER Wert")
        self.assertNotIn("freq", neu["DE"]["dims"])

    def test_jsonstat_liste_und_weitere_dimension_mit_filter(self):
        # extra Dimension ppp_cat18 mit 2 Codes: Index = cat*6 + geo*2 + time
        werte = [None] * 12
        werte[1], werte[7] = 108.3, 102.0          # E011/DE/11, A0101/DE/11
        roh = jsonstat(werte, extra=("ppp_cat18", ["E011", "A0101"]))
        alle = laender.jsonstat_werte(roh)
        self.assertEqual(laender.neueste(alle, {"ppp_cat18": "E011"})["DE"]["wert"], 108.3)
        self.assertEqual(laender.neueste(alle, {"ppp_cat18": "A0101"})["DE"]["wert"], 102.0)
        self.assertEqual(laender.neueste(alle, {"ppp_cat18": "A0111"}), {})

    def test_fehlerantwort_wirft_mit_text(self):
        roh = {"error": [{"status": 400, "label": "INVALID_QUERY_DIMENSION"}]}
        with self.assertRaises(ValueError) as ctx:
            laender.jsonstat_werte(roh)
        self.assertIn("INVALID_QUERY_DIMENSION", str(ctx.exception))
        for kaputt in (None, [], "x", {"id": ["geo"], "size": [1, 2], "dimension": {}}):
            with self.assertRaises(ValueError):
                laender.jsonstat_werte(kaputt)

    def test_url_nutzt_eurostat_codes(self):
        url = laender.eurostat_url("hicp", HEUTE)
        self.assertIn("prc_hicp_minr?", url)
        for code in ("geo=EL", "geo=UK", "geo=CH", "geo=NO", "geo=EU27_2020", "coicop18=TOTAL", "unit=RCH_A",
                     "lastTimePeriod=6"):
            self.assertIn(code, url)
        self.assertNotIn("geo=GR", url)
        self.assertNotIn("geo=GB", url)
        self.assertIn("sinceTimePeriod=2018", laender.eurostat_url("zufrieden", HEUTE))
        ppp = laender.eurostat_url("ppp", HEUTE)
        for c in ("E011", "A0101", "A0104", "A0111"):
            self.assertIn(f"ppp_cat18={c}", ppp)


# ---------------------------------------------------------------- andere Quellen

class TestAndereQuellen(unittest.TestCase):

    def test_weltbank(self):
        roh = [{"page": 1}, [
            {"country": {"id": "GB"}, "date": "2025", "value": None},
            {"country": {"id": "GB"}, "date": "2024", "value": 81.39},
            {"country": {"id": "GB"}, "date": "2023", "value": 81.0},
            {"country": {"id": "XX"}, "date": "2025", "value": 1.0},
            {"country": {"id": "CH"}, "date": "2024", "value": True},
            "Unsinn"]]
        w = laender.weltbank_werte(roh)
        self.assertEqual(w, {"GB": {"zeit": "2024", "wert": 81.39}})
        with self.assertRaises(ValueError):
            laender.weltbank_werte([{"message": [{"value": "Invalid"}]}])

    def test_imf_ohne_vorhersagen(self):
        roh = {"values": {"GGXWDG_NGDP": {"CHE": {"2024": 40.4, "2025": 40.1, "2026": 38.3},
                                          "NOR": {"2027": 50}, "XYZ": {"2025": 1}}}}
        w = laender.imf_werte(roh, "GGXWDG_NGDP", 2025)
        self.assertEqual(w, {"CH": {"zeit": "2025", "wert": 40.1}})
        with self.assertRaises(ValueError):
            laender.imf_werte({}, "GGXWDG_NGDP", 2025)

    def test_ons_monat_und_dreimonatsfenster(self):
        cpi = {"months": [{"label": "2026 OCT", "value": "3.8"}, {"label": "2026 NOV", "value": "3.6"},
                          {"label": "2026 DEC", "value": ""}]}
        self.assertEqual(laender.ons_wert(cpi), {"zeit": "2026-11", "wert": 3.6, "hinweis": ""})
        une = {"months": [{"label": "2026 JUL-SEP", "value": "4.8"}, {"label": "2026 AUG-OCT", "value": "4.7"},
                          {"label": "2026 NOV-JAN", "value": "4.6"}]}
        w = laender.ons_wert(une)
        self.assertEqual((w["zeit"], w["wert"]), ("2027-01", 4.6), "Fenster über den Jahreswechsel")
        self.assertIn("Nov–Jan", w["hinweis"])
        with self.assertRaises(ValueError):
            laender.ons_wert({"months": [{"label": "kaputt", "value": "1"}]})

    def test_hdr_csv(self):
        zeilen = ["iso3,country,hdi_rank_2025,hdi_2024,hdi_2025,hdi_f_2025"]
        for iso3 in list(laender.ISO3_ZU_ISO)[:12]:
            zeilen.append(f"{iso3},Land,1,0.9,0.95,0.5")
        zeilen.append("DEU,Germany,5,0.962,,0.1")           # 2025 leer -> 2024
        zeilen.append("USA,USA,1,0.9,0.93,0.9")
        w = laender.hdr_werte("\n".join(zeilen))
        self.assertEqual(w["DE"], {"zeit": "2024", "wert": 0.962})
        self.assertEqual(w["AT"], {"zeit": "2025", "wert": 0.95}, "hdi_f_2025 (Frauen) zählt nicht")
        self.assertNotIn("US", w)
        with self.assertRaises(ValueError):
            laender.hdr_werte("iso3,country\nDEU,Germany")

    def test_hdr_adressen_neueste_zuerst(self):
        urls = laender.hdr_kandidaten(HEUTE)
        self.assertIn("2027_HDR/HDR27_", urls[0])
        self.assertTrue(any("2026_HDR/HDR26_Composite_indices_complete_time_series.csv" in u for u in urls))
        self.assertIn("2023-24_HDR/HDR23-24_", urls[-1])


# ---------------------------------------------------------------- Speicher-Regel (7 Tage, offline-fest)

class TestSpeicher(MitTemp):

    def setUp(self):
        super().setUp()
        p = mock.patch.object(laender, "CACHE_L", self.tmp)
        p.start()
        self.addCleanup(p.stop)

    def schreibe(self, abgerufen, d=None):
        daten.schreib_json(os.path.join(self.tmp, "x.json"), {"abgerufen": abgerufen, "url": "u", "daten": d or [1]})

    def test_frischer_speicher_ohne_netz(self):
        self.schreibe("2026-12-20")
        holen = mock.Mock(side_effect=AssertionError("darf nicht laden"))
        d, info, abgerufen, _ = laender.mit_speicher("x", holen, heute=HEUTE)
        self.assertEqual((d, info, abgerufen), ([1], "speicher", "2026-12-20"))

    def test_alter_speicher_wird_erneuert(self):
        self.schreibe("2026-12-10")
        d, info, abgerufen, url = laender.mit_speicher("x", lambda: ([2], "https://neu"), heute=HEUTE)
        self.assertEqual((d, info, abgerufen, url), ([2], "neu", "2026-12-22", "https://neu"))
        self.assertEqual(daten.lies_json(os.path.join(self.tmp, "x.json"))["daten"], [2])

    def test_fehler_nimmt_alten_speicher(self):
        self.schreibe("2025-01-01")

        def kaputt():
            raise RuntimeError(daten.OFFLINE_TEXT)
        d, info, abgerufen, _ = laender.mit_speicher("x", kaputt, heute=HEUTE)
        self.assertEqual(d, [1])
        self.assertIn("alter Speicher vom 2025-01-01", info)

    def test_fehler_ohne_speicher_gibt_none(self):
        def kaputt():
            raise ValueError("keine JSON-stat-Daten")
        d, info, abgerufen, _ = laender.mit_speicher("y", kaputt, heute=HEUTE)
        self.assertIsNone(d)
        self.assertIn("nicht erreichbar", info)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "y.json")), "Fehler wird nicht gespeichert")

    def test_zukunftsdatum_gilt_nicht_als_frisch(self):
        self.schreibe("2027-05-01")
        d, info, _, _ = laender.mit_speicher("x", lambda: ([3], "u"), heute=HEUTE)
        self.assertEqual((d, info), ([3], "neu"))

    def test_offline_ohne_speicher_stuerzt_nicht(self):
        daten.setze_offline()
        with mock.patch.object(daten.urllib.request, "urlopen", side_effect=AssertionError("kein Netz!")):
            q = laender.hole_quellen(heute=HEUTE, parallel=1)
        self.assertTrue(all(v["daten"] is None for v in q.values()))
        st = laender.baue_statistik(q, HEUTE)
        self.assertIsNone(st["laender"]["DE"]["inflation"]["wert"])
        self.assertIn("offline", st["laender"]["DE"]["inflation"]["grund"])


# ---------------------------------------------------------------- Kennzahlen zusammensetzen

def quellen_fixture():
    hicp = [{"geo": "DE", "zeit": "2026-11", "wert": 2.7, "status": "", "dims": {}},
            {"geo": "EU27_2020", "zeit": "2026-11", "wert": 3.7, "status": "", "dims": {}},
            {"geo": "UK", "zeit": "2020-12", "wert": 0.6, "status": "", "dims": {}}]
    lebenserw = [{"geo": "UK", "zeit": "2018", "wert": 81.3, "status": "", "dims": {}},
                 {"geo": "DE", "zeit": "2024", "wert": 81.2, "status": "b", "dims": {}}]
    q = {f"eurostat_{k}": {"daten": [], "info": "speicher", "abgerufen": "2026-12-22", "url": "", "art": "eurostat",
                           "text": k} for k in laender.EUROSTAT}
    q["eurostat_hicp"]["daten"] = hicp
    q["eurostat_lebenserw"]["daten"] = lebenserw
    q["eurostat_schulden"] = {"daten": None, "info": "nicht erreichbar (HTTP 500)", "abgerufen": None, "url": "",
                              "art": "eurostat", "text": "s"}
    q["ons_cpi"] = {"daten": {"zeit": "2026-11", "wert": 3.6, "hinweis": ""}, "info": "neu", "abgerufen": "2026-12-22",
                    "url": "", "art": "ons", "text": "o"}
    q["weltbank_SP.DYN.LE00.IN"] = {"daten": {"GB": {"zeit": "2024", "wert": 81.39}}, "info": "neu",
                                    "abgerufen": "2026-12-21", "url": "", "art": "weltbank", "text": "w"}
    return q


class TestKennzahlen(unittest.TestCase):

    def test_vorrang_und_ersatzquelle(self):
        q = quellen_fixture()
        de = laender.kennzahl(q, laender.KZ["inflation"], "DE")
        self.assertEqual((de["wert"], de["periode"], de["art"]), (2.7, "2026-11", "eurostat"))
        gb = laender.kennzahl(q, laender.KZ["inflation"], "GB")
        self.assertEqual((gb["wert"], gb["art"]), (3.6, "ons"), "Eurostat-Wert von 2020 ist veraltet -> ONS")
        eu = laender.kennzahl(q, laender.KZ["inflation"], laender.EU)
        self.assertEqual(eu["wert"], 3.7)

    def test_veraltete_vorrangquelle_verliert(self):
        q = quellen_fixture()
        gb = laender.kennzahl(q, laender.KZ["lebenserwartung"], "GB")
        self.assertEqual((gb["wert"], gb["periode"], gb["art"]), (81.39, "2024", "weltbank"))
        de = laender.kennzahl(q, laender.KZ["lebenserwartung"], "DE")
        self.assertEqual((de["art"], de["status"]), ("eurostat", "b"))

    def test_fehlender_wert_mit_grund(self):
        q = quellen_fixture()
        w = laender.kennzahl(q, laender.KZ["schulden"], "DE")
        self.assertIsNone(w["wert"])
        self.assertIn("HTTP 500", w["grund"])
        self.assertIn("IMF", w["grund"])

    def test_statistik_hat_alle_laender_und_kennzahlen(self):
        st = laender.baue_statistik(quellen_fixture(), HEUTE)
        self.assertEqual(sorted(st["laender"]), sorted(laender.ISO2))
        for iso in laender.ISO2:
            for k in laender.KZ:
                w = st["laender"][iso][k]
                self.assertTrue(w["wert"] is not None or w.get("grund"), f"{iso}/{k} ohne Wert und ohne Grund")
                if w["wert"] is not None:
                    self.assertTrue(w.get("quelle") and w.get("periode"))
        self.assertEqual(st["datenstand"], "2026-12-22")


# ---------------------------------------------------------------- Lebensqualitäts-Index

class TestLebensqualitaet(unittest.TestCase):

    def test_formel(self):
        idx, teile = laender.lq_index({"zufriedenheit": 7.0, "lebenserwartung": 79.0, "hdi": 0.9}, heute=HEUTE)
        self.assertAlmostEqual(teile["zufriedenheit"], 50.0)
        self.assertAlmostEqual(teile["lebenserwartung"], 50.0)
        self.assertAlmostEqual(teile["hdi"], 50.0)
        self.assertAlmostEqual(idx, 50.0)
        idx, _ = laender.lq_index({"zufriedenheit": 7.5, "lebenserwartung": 86.0, "hdi": 1.0}, heute=HEUTE)
        self.assertAlmostEqual(idx, (200 / 3 + 100 + 100) / 3)

    def test_grenzen_werden_abgeschnitten(self):
        idx, teile = laender.lq_index({"zufriedenheit": 9.9, "lebenserwartung": 60, "hdi": 0.5}, heute=HEUTE)
        self.assertEqual((teile["zufriedenheit"], teile["lebenserwartung"], teile["hdi"]), (100.0, 0.0, 0.0))
        self.assertAlmostEqual(idx, 100 / 3)

    def test_fehlende_und_alte_teile(self):
        idx, teile = laender.lq_index({"zufriedenheit": None, "lebenserwartung": 79.0, "hdi": 0.9}, heute=HEUTE)
        self.assertAlmostEqual(idx, 50.0)
        self.assertEqual(len(teile), 2)
        idx, teile = laender.lq_index({"zufriedenheit": 7.6, "lebenserwartung": 81.4, "hdi": 0.95},
                                      {"zufriedenheit": 2018, "lebenserwartung": 2024, "hdi": 2025}, HEUTE)
        self.assertNotIn("zufriedenheit", teile, "Wert von 2018 ist älter als 5 Jahre")
        idx, _ = laender.lq_index({"hdi": 0.9, "zufriedenheit": "7"}, heute=HEUTE)
        self.assertIsNone(idx, "nur 1 gültiger Teil -> kein Index")


# ---------------------------------------------------------------- Recherche-Dateien

class TestRecherche(MitTemp):

    def test_gueltige_datei(self):
        s, w = laender.pruefe_recherche(recherche_roh(), "DE", HEUTE)
        self.assertEqual(w, [])
        self.assertTrue(s["zaehlt"])
        self.assertEqual(s["bewertung"]["ki_gesamt"], 1)
        self.assertEqual(s["steuern"]["mwst_standard_prozent"], 19.0)
        self.assertEqual(s["themen"][1]["wirkung"], 0, "unbekannte Wirkung -> neutral")
        self.assertFalse(s["veraltet"])

    def test_falsche_typen_und_bereiche(self):
        roh = recherche_roh(bewertung={"politische_stabilitaet": True, "wirtschaftsausblick": 5, "sozialer_frieden": "3",
                                       "ki_gesamt": 1.5, "vertrauen": 3.0, "begruendung": 42},
                            steuern={"mwst_standard_prozent": 120, "einkommensteuer_spitze_prozent": "45",
                                     "koerperschaftsteuer_prozent": -1, "quellen_idx": [0, 9, "1", True]})
        s, w = laender.pruefe_recherche(roh, "DE", HEUTE)
        b = s["bewertung"]
        self.assertEqual((b["politische_stabilitaet"], b["wirtschaftsausblick"], b["sozialer_frieden"], b["ki_gesamt"]),
                         (None, None, None, None))
        self.assertEqual(b["vertrauen"], 3, "3.0 ist eine ganze Zahl")
        self.assertIsNone(b["begruendung"])
        st = s["steuern"]
        self.assertEqual((st["mwst_standard_prozent"], st["einkommensteuer_spitze_prozent"],
                          st["koerperschaftsteuer_prozent"]), (None, None, None))
        self.assertEqual(st["quellen_idx"], [0], "nur gültige Indizes auf vorhandene Quellen")
        self.assertTrue(any("ki_gesamt" in x for x in w))
        self.assertTrue(any("mwst" in x for x in w))

    def test_quellen_idx_kommazahl_wird_ganzzahl(self):
        roh = recherche_roh(kosten_hinweise=[{"thema": "Miete", "text": "x", "quellen_idx": [1.0]}])
        s, _ = laender.pruefe_recherche(roh, "DE", HEUTE)
        idx = s["kosten_hinweise"][0]["quellen_idx"]
        self.assertEqual(idx, [1])
        self.assertIs(type(idx[0]), int)
        laender._quellen_ref(s, idx)          # stürzte vorher mit TypeError ab (Liste[1.0])

    def test_quellen_nur_https_und_index_bleibt_stabil(self):
        roh = recherche_roh(quellen=[{"titel": "unsicher", "url": "http://example.org", "datum": "2026-12-01"},
                                     {"titel": "gut", "url": "https://example.org/b", "datum": "kaputt"},
                                     {"titel": "js", "url": "javascript:alert(1)"}, "Unsinn"],
                            kosten_hinweise=[{"thema": "Miete", "text": "x", "quellen_idx": [0, 1, 2]}])
        s, w = laender.pruefe_recherche(roh, "DE", HEUTE)
        self.assertIsNone(s["quellen"][0])
        self.assertEqual(s["quellen"][1], {"titel": "gut", "url": "https://example.org/b", "datum": None})
        self.assertEqual(s["kosten_hinweise"][0]["quellen_idx"], [1])
        self.assertTrue(s["zaehlt"], "eine gültige Quelle reicht")
        self.assertTrue(any("3 Quelle" in x for x in w))

    def test_ungeprueft_zaehlt_nicht(self):
        for wert in (False, "true", 1, None):
            s, _ = laender.pruefe_recherche(recherche_roh(geprueft_von_skeptiker=wert), "DE", HEUTE)
            self.assertFalse(s["zaehlt"], repr(wert))
        s, w = laender.pruefe_recherche(recherche_roh(quellen=[]), "DE", HEUTE)
        self.assertFalse(s["zaehlt"], "geprüft, aber ohne Quelle")
        self.assertTrue(any("ohne gültige Quelle" in x for x in w))

    def test_datum_iso_und_wahl(self):
        s, w = laender.pruefe_recherche(recherche_roh(stand="2027-03-01"), "DE", HEUTE)
        self.assertIsNone(s["stand"])
        self.assertTrue(any("Zukunft" in x for x in w))
        s, _ = laender.pruefe_recherche(recherche_roh(stand="2026-08-01"), "DE", HEUTE)
        self.assertTrue(s["veraltet"])
        self.assertIsNone(laender.pruefe_recherche(recherche_roh(iso2="FR"), "DE", HEUTE)[0])
        self.assertIsNone(laender.pruefe_recherche(["kein", "objekt"], "DE", HEUTE)[0])
        s, w = laender.pruefe_recherche(recherche_roh(iso2="UK"), "GB", HEUTE)
        self.assertEqual(s["iso2"], "GB", "Eurostat-Schreibweise UK wird zu GB")
        s, w = laender.pruefe_recherche(recherche_roh(regierung={"regierung": "x", "naechste_wahl": "Offen"}), "DE", HEUTE)
        self.assertEqual((s["regierung"]["naechste_wahl"], w), ("offen", []))
        s, w = laender.pruefe_recherche(recherche_roh(regierung={"naechste_wahl": "bald"}), "DE", HEUTE)
        self.assertTrue(any("naechste_wahl" in x for x in w))
        s, _ = laender.pruefe_recherche(recherche_roh(regierung="Text statt Objekt", themen="x", risiken=[1, "ok"]),
                                        "DE", HEUTE)
        self.assertEqual((s["themen"], s["risiken"]), ([], ["ok"]))

    def test_ordner_mit_kaputten_dateien(self):
        def schreib(name, inhalt):
            with open(os.path.join(self.tmp, name), "w", encoding="utf-8") as f:
                f.write(inhalt if isinstance(inhalt, str) else json.dumps(inhalt))
        schreib("DE.json", recherche_roh())
        schreib("FR.json", "{ kaputt")
        schreib("XX.json", recherche_roh(iso2="XX"))
        schreib("IT.json", recherche_roh(iso2="ES"))
        schreib("UK.json", recherche_roh(iso2="GB"))
        schreib("ES.json", "[1, 2]")
        schreib("notiz.txt", "egal")
        erg, warn = laender.lade_recherche_laender(self.tmp, HEUTE)
        self.assertEqual(sorted(erg), ["DE", "GB"])
        self.assertEqual(sorted(warn), ["ES.json", "FR.json", "IT.json", "XX.json"])
        self.assertEqual(laender.lade_recherche_laender(os.path.join(self.tmp, "fehlt"), HEUTE), ({}, {}))


# ---------------------------------------------------------------- Karte

class TestKarte(unittest.TestCase):

    def test_gespeicherte_karte_vollstaendig_und_klein(self):
        self.assertTrue(os.path.exists(laender.KARTE_DATEI), "laender/karte.json gehört ins Projekt")
        self.assertLess(os.path.getsize(laender.KARTE_DATEI), 300 * 1024)
        karte = daten.lies_json(laender.KARTE_DATEI)
        self.assertTrue(laender.karte_ok(karte))
        b, h = (int(x) for x in karte["viewBox"].split()[2:])
        for iso in laender.ISO2:
            k = karte["laender"][iso]
            self.assertRegex(k["d"], r"^M[\d.]+ [\d.]+l")
            x, y = k["mitte"]
            self.assertTrue(0 <= x <= b and 0 <= y <= h, iso)
        self.assertTrue(karte["kontext"].startswith("M"))
        self.assertIn("Natural Earth", karte["quelle"])

    def test_baue_karte_schneidet_und_vereinfacht(self):
        def quadrat(lon, lat, r):
            return [[[lon - r, lat - r], [lon + r, lat - r], [lon + r, lat + r], [lon - r, lat + r], [lon - r, lat - r]]]
        gj = {"features": [
            {"properties": {"ISO_A2_EH": "DE"}, "geometry": {"type": "Polygon", "coordinates": quadrat(10, 51, 2)}},
            {"properties": {"ISO_A2_EH": "AX"}, "geometry": {"type": "Polygon", "coordinates": quadrat(20, 60.2, .3)}},
            {"properties": {"ISO_A2_EH": "RU"}, "geometry": {"type": "MultiPolygon",
                                                             "coordinates": [quadrat(40, 55, 30)]}},
            {"properties": {"ISO_A2_EH": "AU"}, "geometry": {"type": "Polygon", "coordinates": quadrat(135, -25, 5)}},
            {"properties": {"ISO_A2_EH": "XX"}, "geometry": {"type": "Point", "coordinates": [1, 2]}},
        ]}
        k = laender.baue_karte(gj)
        self.assertEqual(sorted(k["laender"]), ["DE", "FI"], "Åland zählt zu Finnland, Australien fällt weg")
        b, h = (int(x) for x in k["viewBox"].split()[2:])
        self.assertTrue(k["kontext"], "Russland als graue Umgebung")
        # Russland-Quadrat ragt über den Rahmen hinaus -> nach dem Zuschneiden liegt alles im Bild
        x = y = 0.0
        for teil in re.findall(r"[Ml][^Mlz]+", k["kontext"]):
            a, c = (float(v) for v in re.findall(r"-?\d*\.?\d+", teil[1:]))
            x, y = (a, c) if teil[0] == "M" else (x + a, y + c)
            self.assertTrue(-0.2 <= x <= b + 0.2 and -0.2 <= y <= h + 0.2)
        self.assertFalse(laender.karte_ok(k), "nur 2 von 30 Ländern")

    def test_projektion_mitte_und_richtung(self):
        self.assertEqual(laender.projiziere(10, 52), (0.0, 0.0))
        ox, oy = laender.projiziere(20, 52)
        nx, ny = laender.projiziere(10, 60)
        self.assertGreater(ox, 0)
        self.assertGreater(ny, 0)


# ---------------------------------------------------------------- Seite

class Pruefer(html.parser.HTMLParser):
    LEER = {"meta", "br", "img", "input", "link", "hr", "area", "base", "col", "source", "wbr"}

    def __init__(self):
        super().__init__()
        self.stapel, self.fehler, self.tags = [], [], []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))
        if tag not in self.LEER:
            self.stapel.append(tag)

    def handle_endtag(self, tag):
        if tag in self.LEER:
            return
        if not self.stapel or self.stapel[-1] != tag:
            self.fehler.append(f"</{tag}> passt nicht (offen: {self.stapel[-3:]})")
            if tag in self.stapel:
                while self.stapel.pop() != tag:
                    pass
        else:
            self.stapel.pop()


class TestSeite(MitTemp):

    def seite(self, recherche=None):
        st = laender.baue_statistik(quellen_fixture(), HEUTE)
        karte = daten.lies_json(laender.KARTE_DATEI)
        return laender.baue_seite(st, recherche or {}, karte, {"XX.json": ["kein Land"]}, HEUTE)

    def test_wohlgeformt_und_eigenstaendig(self):
        boese = recherche_roh(lage_zusammenfassung='<script>alert("x")</script>', risiken=["</script><b>"],
                              quellen=[{"titel": '"><img src=x onerror=alert(1)>', "url": "https://e.org/?a=1&b=<2>"}])
        s, _ = laender.pruefe_recherche(boese, "DE", HEUTE)
        unge, _ = laender.pruefe_recherche(recherche_roh(iso2="FR", geprueft_von_skeptiker=False), "FR", HEUTE)
        text = self.seite({"DE": s, "FR": unge})
        p = Pruefer()
        p.feed(text)
        p.close()
        self.assertEqual(p.fehler, [])
        self.assertEqual(p.stapel, [])
        self.assertNotIn('<script>alert', text)
        self.assertNotIn("<img src=x", text)
        for tag, attrs in p.tags:
            if tag == "script":
                self.assertNotIn("src", attrs, "kein nachgeladenes Skript")
            self.assertNotEqual(tag, "link", "kein externes Stylesheet")
            if tag in ("img", "iframe", "source", "image", "use"):
                self.fail(f"externer Inhalt <{tag}>")
            if tag == "a" and attrs.get("href", "").startswith("http"):
                self.assertTrue(attrs["href"].startswith("https://"))
                self.assertIn("noopener", attrs.get("rel", ""))
        self.assertNotIn("@import", text)
        self.assertNotRegex(text, r"url\(\s*['\"]?https?:")

    def test_kommentar_in_recherche_legt_seite_nicht_lahm(self):
        """Fund Code-Prüfung 2: "<!-- <script" in einem Text änderte, wo der Daten-Block endet."""
        roh = recherche_roh()
        roh["steuern"]["hinweis"] = "nur Bundessatz <!-- <script> Test </script>"
        s, _ = laender.pruefe_recherche(roh, "DE", HEUTE)
        text = self.seite({"DE": s})
        block = re.search(r'<script type="application/json" id="daten">(.*?)</script>', text, re.S).group(1)
        self.assertNotIn("<", block)
        daten_js = json.loads(block)
        self.assertIn("<!-- <script>", json.dumps(daten_js, ensure_ascii=False), "der Text kommt wirklich im Block an")

    def test_inhalt_vollstaendig(self):
        s, _ = laender.pruefe_recherche(recherche_roh(), "DE", HEUTE)
        text = self.seite({"DE": s})
        self.assertIn("Länder-Radar Europa", text)
        for link in ('href="bericht.html"', 'href="../agenten/zentrale.html"', 'href="../erklaerung.html"'):
            self.assertIn(link, text)
        for iso in laender.ISO2:
            self.assertIn(f'<path class="land" data-iso="{iso}"', text)
            self.assertIn(f'id="d-{iso}"', text)
        self.assertEqual(text.count('<tr data-iso='), 60, "zwei Tabellen x 30 Länder")
        daten_js = json.loads(re.search(r'<script type="application/json" id="daten">(.*?)</script>', text, re.S)
                              .group(1).replace("<\\/", "</"))
        self.assertEqual([e["key"] for e in daten_js["ebenen"]], [e["key"] for e in laender.EBENEN])
        ki = next(e for e in daten_js["ebenen"] if e["key"] == "ki_gesamt")
        self.assertEqual(ki["werte"]["DE"], {"v": 1, "t": "+1", "p": "2026-12-20", "q": "KI-Recherche", "u": False})
        self.assertIn("Analyse, keine Anlageberatung".upper(), text.upper())
        self.assertIn("100 = EU-Durchschnitt", text)
        self.assertIn("keine Prognose", text)
        self.assertIn("XX.json: kein Land", text, "Warnungen zu Recherche-Dateien werden gezeigt")
        self.assertIn("Mit KI-Recherche <b>1</b> (davon <b>1</b> Skeptiker-geprüft)", text)

    def test_ungepruefte_recherche_faerbt_die_karte_nicht(self):
        s, _ = laender.pruefe_recherche(recherche_roh(geprueft_von_skeptiker=False), "DE", HEUTE)
        st = laender.baue_statistik(quellen_fixture(), HEUTE)
        ebenen = {e["key"]: e for e in laender._ebenen_daten(st, {"DE": s})}
        for key in ("ki_gesamt", "politische_stabilitaet", "mwst_standard_prozent"):
            self.assertTrue(ebenen[key]["werte"]["DE"]["u"], key)
        text = laender.baue_seite(st, {"DE": s}, daten.lies_json(laender.KARTE_DATEI), heute=HEUTE)
        self.assertIn("⚠ ungeprüft", text)
        self.assertIn('class="ungeprueft"', text)

    def test_schweiz_steuer_hinweis(self):
        s, _ = laender.pruefe_recherche(recherche_roh(iso2="CH"), "CH", HEUTE)
        text = self.seite({"CH": s})
        self.assertIn("nur der Satz des Bundes", text)
        self.assertIn('<sup class="i">ⓘ</sup>', text)

    def test_hauptprogramm_offline_ohne_speicher(self):
        """Ganzer Lauf in einem leeren Temp-Ordner ohne Internet: Seite entsteht trotzdem (mit Lücken)."""
        pfade = {"CACHE_L": os.path.join(self.tmp, "cache"), "RECHERCHE_L": os.path.join(self.tmp, "rech"),
                 "STATISTIK_DATEI": os.path.join(self.tmp, "laender", "statistik.json"),
                 "HTML_DATEI": os.path.join(self.tmp, "ausgabe", "laender.html")}
        with mock.patch.multiple(laender, **pfade), \
                mock.patch.object(daten, "AUSGABE", os.path.join(self.tmp, "ausgabe")), \
                mock.patch.object(daten.urllib.request, "urlopen", side_effect=AssertionError("kein Netz!")), \
                mock.patch("builtins.print"):
            ziel = laender.main(["--offline"])
        self.assertTrue(os.path.exists(ziel))
        with open(ziel, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("● Offline", text)
        self.assertIn("Amtliche Zahlen <b>0/360</b>", text)
        st = daten.lies_json(pfade["STATISTIK_DATEI"])
        self.assertTrue(st["offline"])


class TestFormat(unittest.TestCase):

    def test_deutsche_zahlen(self):
        self.assertEqual(laender.fmt(1234.56, 1), "1.234,6")
        self.assertEqual(laender.fmt(-0.04, 1), "0,0")
        self.assertEqual(laender.fmt(-1.25, 1), "−1,2")
        self.assertEqual(laender.fmt(2, 0, plus=True), "+2")
        self.assertEqual(laender.fmt(None), "–")
        self.assertEqual(laender.periode_text("2026-11"), "Nov 2026")
        self.assertEqual(laender.periode_text("2025"), "2025")
        self.assertEqual(laender.flagge("DE"), "\U0001F1E9\U0001F1EA")


if __name__ == "__main__":
    unittest.main()
