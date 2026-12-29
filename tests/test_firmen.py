"""Firmen-Radar F1/F2 (firmen.py): Auswahl-Regel, Kennzahlen, null-Regel, Schema – ohne Internet.
Tests mit echten Daten laufen nur, wenn firmen/liste.json bzw. firmen/zahlen.json schon da sind."""
import datetime as dt
import os
import shutil
import tempfile
import unittest
from unittest import mock

import numpy as np

import hilfe
import daten
import firmen

BRANCHEN = [g for g, _ in firmen.GICS]


def synth_kandidaten(n=1000, seed=7):
    """Erfundene Weltliste: USA dominiert oben, Branchen ungleich verteilt (Immobilien/Versorger selten)."""
    rng = np.random.default_rng(seed)
    regionen = [("USA", "US"), ("Europa", "FR"), ("Europa", "DE"), ("Europa", "GB"), ("Asien-Pazifik", "JP"),
                ("Asien-Pazifik", "CN"), ("Rest der Welt", "CA"), ("Rest der Welt", "SA")]
    gew_reg = np.array([0.55, 0.1, 0.04, 0.06, 0.08, 0.08, 0.05, 0.04])
    gew_br = np.array([0.25, 0.12, 0.18, 0.1, 0.08, 0.1, 0.06, 0.05, 0.02, 0.015, 0.025])
    out = []
    for i in range(n):
        r, land = regionen[rng.choice(len(regionen), p=gew_reg / gew_reg.sum())]
        out.append({"id": f"F{i:03d}", "name": f"Firma {i:03d}", "rang": i + 1, "marktkap_usd": 4e12 / (i + 1),
                    "region": r, "land": land, "branche": BRANCHEN[rng.choice(11, p=gew_br / gew_br.sum())]})
    return out


class AuswahlRegel(unittest.TestCase):
    def setUp(self):
        self.kand = synth_kandidaten()
        self.liste, self.prot = firmen.auswahl(self.kand)

    def zaehl(self, feld, wert, liste=None):
        return sum(1 for f in (liste or self.liste) if f.get(feld) == wert)

    def test_top_fest(self):
        top = firmen.TOP_FEST
        ids = {f["id"] for f in self.liste}
        for k in self.kand[:top]:
            self.assertIn(k["id"], ids)
        self.assertEqual(sum(1 for f in self.liste if f["grund"] == f"Top {top}"), top)

    def test_regionen_quoten(self):
        for name, feld, wert, minimum in firmen.QUOTEN_REGION:
            self.assertGreaterEqual(self.zaehl(feld, wert), minimum, name)

    def test_branchen_quoten(self):
        for b in BRANCHEN:
            self.assertGreaterEqual(self.zaehl("branche", b), firmen.BRANCHE_MIN, b)

    def test_gesamtzahl(self):
        self.assertGreaterEqual(len(self.liste), firmen.MIN_GESAMT)
        if firmen.MAX_GESAMT is not None:
            self.assertLessEqual(len(self.liste), firmen.MAX_GESAMT)

    def test_ohne_obergrenze_alle_quoten_erfuellt(self):
        # Nutzer 28.12.2026: keine Höchstzahl – alle Branchen erreichen ihr Minimum
        self.assertIsNone(firmen.MAX_GESAMT)
        self.assertTrue(all(p["erfuellt"] for p in self.prot["phasen"] if "minimum" in p))

    def test_quote_nimmt_jeweils_die_groesste(self):
        """Jede Quoten-Firma ist die größte noch fehlende ihrer Gruppe: keine größere Firma derselben Region
        bleibt draußen, wenn eine kleinere über die Regionen-Quote hereinkam."""
        drin = {f["id"] for f in self.liste}
        for name, feld, wert, _ in firmen.QUOTEN_REGION:
            quote = [f for f in self.liste if f["grund"] == f"Quote Region {name}"]
            if not quote:
                continue
            kleinste = min(f["marktkap_usd"] for f in quote)
            draussen = [k for k in self.kand if k[feld] == wert and k["id"] not in drin
                        and k["marktkap_usd"] > kleinste]
            self.assertEqual(draussen, [], name)

    def test_de_vor_europa(self):
        de = [s for s in self.prot["schritte"] if s["regel"] == "Quote Region DE"]
        eu = [s for s in self.prot["schritte"] if s["regel"] == "Quote Region Europa"]
        if de and eu:
            self.assertLess(max(s["nr"] for s in de), min(s["nr"] for s in eu))

    def test_region_vor_branche_bei_hoechstzahl(self):
        """Ist die Höchstzahl erreicht, bleibt eine Branchen-Quote offen – die Regionen-Quoten nie."""
        liste, prot = firmen.auswahl(self.kand, max_gesamt=125, ziel=125)
        for name, feld, wert, minimum in firmen.QUOTEN_REGION:
            self.assertGreaterEqual(self.zaehl(feld, wert, liste), minimum, name)
        self.assertLessEqual(len(liste), max(125, len([s for s in prot["schritte"]
                                                         if not s["regel"].startswith("Quote Branche")])))
        offen = [p for p in prot["phasen"] if p["phase"].startswith("Quote Branche") and not p["erfuellt"]]
        self.assertTrue(offen)
        self.assertTrue(all("Region vor Branche" in p.get("hinweis", "") for p in offen))

    def test_reproduzierbar(self):
        import random
        gemischt = list(self.kand)
        random.Random(3).shuffle(gemischt)
        liste2, prot2 = firmen.auswahl(gemischt)
        self.assertEqual([f["id"] for f in liste2], [f["id"] for f in self.liste])
        self.assertEqual(prot2["schritte"], self.prot["schritte"])
        kaps = [f["marktkap_usd"] for f in self.liste]
        self.assertEqual(kaps, sorted(kaps, reverse=True))

    def test_nicht_nutzbare_firma_wird_uebersprungen(self):
        aus = {"F000", "F010"}
        liste, prot = firmen.auswahl(self.kand, pruefen=lambda k: (k["id"] not in aus, "kein Kurs"))
        ids = {f["id"] for f in liste}
        self.assertFalse(ids & aus)
        self.assertEqual(sum(1 for f in liste if f["grund"] == f"Top {firmen.TOP_FEST}"), firmen.TOP_FEST)
        self.assertEqual({a["id"] for a in prot["ausgeschlossen"]}, aus)

    def test_branche_nur_bei_bedarf(self):
        gefragt = []

        def br(k):
            gefragt.append(k["id"])
            return k["branche"]
        liste, _ = firmen.auswahl(self.kand, branche_von=br)
        self.assertEqual(len(gefragt), len(set(gefragt)))      # gemerkt, nicht doppelt
        self.assertLess(len(gefragt), len(self.kand))

    def test_protokoll_vollstaendig(self):
        self.assertEqual(len(self.prot["schritte"]), len(self.liste))
        self.assertEqual([s["nr"] for s in self.prot["schritte"]], list(range(1, len(self.liste) + 1)))


class Hilfen(unittest.TestCase):
    def test_isin_pruefziffer(self):
        for gut in ("US0378331005", "DE0007164600", "JP3633400001", "TW0002330008", "DE0007236101"):
            self.assertTrue(firmen.isin_gueltig(gut), gut)
        for schlecht in ("US0378331006", "DE000716460", "XX", None, "de0007164600"):
            self.assertFalse(firmen.isin_gueltig(schlecht), schlecht)

    def test_isin_zuordnung(self):
        zeilen = [
            {"item": "Q1", "itemLabel": "SAP", "ticker": "SAP", "exLabel": "Frankfurt Stock Exchange",
             "isin": "DE0007164600", "cik": "0001000184"},
            {"item": "Q2", "itemLabel": "Sappi", "ticker": "SAP", "exLabel": "Johannesburg Stock Exchange",
             "isin": "ZAE000006284"},
            {"item": "Q3", "itemLabel": "Toyota", "ticker": "7203", "exLabel": "Tokyo Stock Exchange",
             "isin": "ARDEUT112083"},
            {"item": "Q3", "itemLabel": "Toyota", "ticker": "7203", "exLabel": "Tokyo Stock Exchange",
             "isin": "JP3633400001"},
        ]
        isin, cik, grund = firmen.isin_zuordnen({"ticker_yahoo": "SAP.DE", "name": "SAP", "land": "DE"}, zeilen)
        self.assertEqual((isin, cik, grund), ("DE0007164600", "0001000184", None))
        isin, _, _ = firmen.isin_zuordnen({"ticker_yahoo": "7203.T", "name": "Toyota", "land": "JP"}, zeilen)
        self.assertEqual(isin, "JP3633400001")
        isin, _, grund = firmen.isin_zuordnen({"ticker_yahoo": "BMW.DE", "name": "BMW", "land": "DE"}, zeilen)
        self.assertIsNone(isin)
        self.assertTrue(grund)

    def test_ticker_kandidaten(self):
        self.assertEqual(firmen.ticker_kandidaten("TSM")[0], "2330.TW")
        self.assertEqual(firmen.ticker_kandidaten("ENR.F"), ["ENR.DE", "ENR.F"])
        self.assertEqual(firmen.ticker_kandidaten("AAPL"), ["AAPL"])

    def test_rangliste_csv(self):
        kopf = '"Rank","Name","Symbol","marketcap","price (USD)","country"\n'
        zeilen = "".join(f'"{i}","Firma &amp; Co {i}","T{i}","{1e12 / i}","1.5","Germany"\n' for i in range(1, 600))
        z = firmen.rangliste_auswerten(kopf + zeilen + '"x","kaputt","","","",""\n')
        self.assertEqual(len(z), 599)
        self.assertEqual(z[0]["name"], "Firma & Co 1")
        with self.assertRaises(RuntimeError):
            firmen.rangliste_auswerten(kopf + zeilen.splitlines(True)[0])

    def test_branche_umschluesseln(self):
        d = {"quotes": [{"symbol": "UBER", "sector": "Technology", "industry": "Software—Application"},
                        {"symbol": "X", "sector": "Consumer Defensive", "industry": "Discount Stores"}]}
        self.assertEqual(firmen.branche_aus_suche(d, "UBER")[0], "Industrials")
        self.assertEqual(firmen.branche_aus_suche(d, "X")[0], "Consumer Staples")
        self.assertEqual(firmen.branche_aus_suche(d, "Y"), (None, None, None))


class Kennzahlen(unittest.TestCase):
    def test_kurs_und_risiko(self):
        tage = hilfe.werktage("2020-01-01", "2026-12-24")
        r = hilfe.zufalls_renditen(len(tage) - 1, seed=1, sigma=0.015)
        preise = hilfe.preise_aus_renditen(r)
        kk = firmen.kurs_kennzahlen(tage, preise)
        p1 = preise[np.searchsorted(tage, tage[-1] - np.timedelta64(365, "D"), side="right") - 1]
        self.assertAlmostEqual(kk["kurs_1j"], preise[-1] / p1 - 1)
        self.assertAlmostEqual(kk["kurs_5j_pa"], (1 + kk["kurs_5j"]) ** 0.2 - 1)
        m = tage >= tage[-1] - np.timedelta64(int(365.25 * 5), "D")
        rr = preise[m][1:] / preise[m][:-1] - 1
        ppy = (m.sum() - 1) / (float((tage[m][-1] - tage[m][0]).astype(int)) / 365.25)
        self.assertAlmostEqual(kk["schwankung"], np.std(rr, ddof=1) * np.sqrt(ppy))
        self.assertAlmostEqual(kk["schwankung"], 0.015 * np.sqrt(261), delta=0.02)
        self.assertLess(kk["max_absturz"], 0)
        self.assertTrue(kk["risiko_voll"])

    def test_kurze_reihe(self):
        tage = hilfe.werktage("2026-03-01", "2026-12-24")
        preise = np.linspace(100, 120, len(tage))
        kk = firmen.kurs_kennzahlen(tage, preise)
        self.assertIsNone(kk["kurs_1j"])
        self.assertIsNone(kk["kurs_5j"])
        self.assertIn("grund_risiko", kk)
        self.assertIn("grund", firmen.kurs_kennzahlen(tage[:10], preise[:10]))

    def test_in_eur(self):
        tage = hilfe.werktage("2025-01-01", "2025-03-01")
        preise = np.full(len(tage), 200.0)          # 200 Pence
        fx = (tage, np.full(len(tage), 0.8))          # 0,8 GBP je EUR
        te, pe = firmen.in_eur(tage, preise, "GBp", fx)
        self.assertTrue(np.allclose(pe, 2.0 / 0.8))
        te, pe = firmen.in_eur(tage, preise, "EUR")
        self.assertTrue(np.allclose(pe, 200.0))
        self.assertEqual(firmen.in_eur(tage, preise, "JPY", None), (None, None))

    def test_wachstum(self):
        r = [("2022-12-31", "EUR", 100.0), ("2023-12-31", "EUR", 110.0), ("2024-12-31", "EUR", 121.0),
             ("2025-12-31", "EUR", 133.1)]
        (w, von, bis), grund = firmen.wachstum_pa(r)
        self.assertAlmostEqual(w, 0.1)
        self.assertEqual((von, bis, grund), ("2022-12-31", "2025-12-31", None))
        w, grund = firmen.wachstum_pa(r[1:])
        self.assertIsNone(w)
        self.assertIn("kein Wert", grund)
        w, grund = firmen.wachstum_pa([("2022-12-31", "EUR", -5.0)] + r[1:])
        self.assertIsNone(w)

    def test_dividende(self):
        divs = [["2025-05-10", 1.0], ["2026-05-06", 2.0], ["2026-11-01", 1.0]]
        r, s, n = firmen.dividendenrendite(divs, ["2026-12-23", 100.0])
        self.assertEqual((s, n), (3.0, 2))
        self.assertAlmostEqual(r, 0.03)
        self.assertEqual(firmen.dividendenrendite([], ["2026-12-23", 50.0])[0], 0.0)
        self.assertIsNone(firmen.dividendenrendite(divs, None)[0])

    def test_kgv(self):
        self.assertAlmostEqual(firmen.kgv(1e12, 5e10, 1.0)[0], 20.0)
        self.assertAlmostEqual(firmen.kgv(1e12, 5e11, 0.1)[0], 20.0)       # Gewinn in Fremdwährung
        self.assertIsNone(firmen.kgv(1e12, -1e9, 1.0)[0])
        self.assertIn("Verlust", firmen.kgv(1e12, -1e9, 1.0)[1])
        self.assertIsNone(firmen.kgv(1e12, 1e9, None)[0])

    def test_sec_auswerten(self):
        facts = {"entityName": "X", "facts": {"us-gaap": {
            "Revenues": {"units": {"USD": [
                {"start": "2024-01-01", "end": "2024-12-31", "val": 100, "form": "10-K", "filed": "2025-02-01"},
                {"start": "2024-10-01", "end": "2024-12-31", "val": 30, "form": "10-K", "filed": "2025-02-01"},
                {"start": "2024-01-01", "end": "2024-12-31", "val": 101, "form": "10-K/A", "filed": "2025-05-01"},
                {"start": "2023-01-01", "end": "2023-12-31", "val": 90, "form": "10-Q", "filed": "2024-02-01"}]}},
            "NetIncomeLoss": {"units": {"USD": [
                {"start": "2024-01-01", "end": "2024-12-31", "val": 10, "form": "10-K", "filed": "2025-02-01"}]}},
        }}}
        s = firmen.sec_auswerten(facts)
        self.assertEqual(s["umsatz"], [("2024-12-31", 101.0)])
        self.assertEqual(s["gewinn"], [("2024-12-31", 10.0)])


def fund_roh(**reihen):
    res = []
    for typ, werte in reihen.items():
        res.append({"meta": {"type": [typ]}, typ: [{"asOfDate": d, "currencyCode": w,
                                                    "reportedValue": {"raw": v}} for d, w, v in werte]})
    return {"timeseries": {"result": res}}


class FirmaZahlen(unittest.TestCase):
    def setUp(self):
        tage = hilfe.werktage("2020-06-01", "2026-12-24")
        preise = hilfe.preise_aus_renditen(hilfe.zufalls_renditen(len(tage) - 1, seed=4))
        self.chart = {"daten": [[str(t), float(p)] for t, p in zip(tage, preise)], "waehrung": "USD",
                      "letzter_schluss": [str(tage[-1]), 100.0], "dividenden": [["2026-06-01", 2.0]]}
        self.fx = {"USD": (tage, np.full(len(tage), 1.25)), "JPY": (tage, np.full(len(tage), 160.0))}
        self.f = {"ticker_yahoo": "XYZ", "symbol_quelle": "XYZ", "name": "XYZ", "land": "US",
                  "branche": "Industrials", "marktkap_usd": 1e12, "marktkap_datum": "2026-12-28"}

    def schema_pruefen(self, b):
        self.assertEqual(sorted(b), [str(i) for i in range(1, 9)])
        for nr, teil in b.items():
            for k, v in teil["werte"].items():
                with self.subTest(bereich=nr, wert=k):
                    self.assertIn("quelle", v)
                    self.assertTrue(v["quelle"])
                    self.assertIn("einheit", v)
                    if v["wert"] is None:
                        self.assertTrue(v.get("grund"))
                    else:
                        self.assertTrue(v.get("stand"))
                        self.assertTrue(np.isfinite(v["wert"]))

    def test_alles_da(self):
        fund = fund_roh(
            annualOperatingRevenue=[("2022-12-31", "USD", 100.0), ("2023-12-31", "USD", 110.0),
                                    ("2024-12-31", "USD", 121.0), ("2025-12-31", "USD", 133.1)],
            annualNetIncomeCommonStockholders=[("2025-12-31", "USD", 13.31)],
            trailingNetIncomeCommonStockholders=[("2026-09-30", "USD", 5e10)],
            quarterlyTotalDebt=[("2026-09-30", "USD", 50.0)],
            quarterlyCashAndCashEquivalents=[("2026-09-30", "USD", 20.0)],
            quarterlyStockholdersEquity=[("2026-09-30", "USD", 100.0)])
        b = firmen.firma_zahlen(self.f, self.chart, fund, self.fx, abg={"fund": "2026-12-28", "chart": "2026-12-28"})
        self.schema_pruefen(b)
        w = {k: v["wert"] for t in b.values() for k, v in t["werte"].items()}
        self.assertAlmostEqual(w["umsatz_wachstum_3j_pa"], 0.1)
        self.assertAlmostEqual(w["marge"], 0.1)
        self.assertAlmostEqual(w["netto_schulden"], 30.0)
        self.assertAlmostEqual(w["verschuldungsgrad"], 0.5)
        self.assertAlmostEqual(w["kgv"], 20.0)
        self.assertAlmostEqual(w["dividendenrendite"], 0.02)
        self.assertAlmostEqual(w["boersenwert_eur"], 1e12 / 1.25)
        self.assertIsNotNone(w["kurs_5j_eur"])

    def test_nichts_da_gibt_null_mit_grund(self):
        b = firmen.firma_zahlen(self.f, None, {"fehler": "keine Bilanzzahlen bei Yahoo"}, {})
        self.schema_pruefen(b)
        for nr in "2345678":
            for v in b[nr]["werte"].values():
                self.assertIsNone(v["wert"])
        self.assertEqual(b["2"]["werte"]["umsatz"]["grund"], "keine Bilanzzahlen bei Yahoo")

    def test_fremdwaehrung_und_verlust(self):
        fund = fund_roh(trailingNetIncome=[("2026-09-30", "JPY", -1e9)],
                        annualOperatingRevenue=[("2025-03-31", "JPY", 1e12)])
        b = firmen.firma_zahlen(self.f, self.chart, fund, self.fx)
        self.schema_pruefen(b)
        self.assertIsNone(b["8"]["werte"]["kgv"]["wert"])
        self.assertIn("Verlust", b["8"]["werte"]["kgv"]["grund"])
        u = b["2"]["werte"]["umsatz"]
        self.assertEqual(u["einheit"], "JPY")
        self.assertAlmostEqual(u["wert_eur"], 1e12 / 160.0)
        self.assertIsNone(b["2"]["werte"]["umsatz_wachstum_3j_pa"]["wert"])

    def test_sec_ersatz_und_gegenprobe(self):
        sec = {"umsatz": [("2025-12-31", 200.0)], "gewinn": [("2025-12-31", 20.0)]}
        b = firmen.firma_zahlen(self.f, self.chart, {"fehler": "keine Bilanzzahlen bei Yahoo"}, self.fx, sec)
        self.assertEqual(b["2"]["werte"]["umsatz"]["wert"], 200.0)
        self.assertTrue(b["2"]["werte"]["umsatz"]["quelle"].startswith(firmen.Q_SEC))
        self.assertAlmostEqual(b["3"]["werte"]["marge"]["wert"], 0.1)
        # gleiches Geschäftsjahr: SEC (amtlich) vorrangig, Yahoo nur Gegenprobe
        fund = fund_roh(annualOperatingRevenue=[("2025-12-31", "USD", 250.0)])
        b = firmen.firma_zahlen(self.f, self.chart, fund, self.fx, sec)
        u = b["2"]["werte"]["umsatz"]
        self.assertEqual(u["wert"], 200.0)
        self.assertAlmostEqual(u["gegenprobe"]["abweichung"], 200 / 250 - 1)
        self.assertIn("weichen", u["hinweis"])
        # Yahoo hat schon ein neueres Geschäftsjahr -> Yahoo vorrangig
        fund = fund_roh(annualOperatingRevenue=[("2025-12-31", "USD", 205.0), ("2026-09-30", "USD", 220.0)])
        b = firmen.firma_zahlen(self.f, self.chart, fund, self.fx, sec)
        self.assertEqual(b["2"]["werte"]["umsatz"]["wert"], 220.0)
        self.assertTrue(b["2"]["werte"]["umsatz"]["quelle"].startswith(firmen.Q_YAHOO_FUND))

    def test_veraltete_zahlen_werden_null(self):
        fund = fund_roh(annualOperatingRevenue=[("2023-10-31", "USD", 100.0)],
                        quarterlyTotalDebt=[("2022-12-31", "USD", 5.0)])
        b = firmen.firma_zahlen(self.f, self.chart, fund, self.fx)
        self.assertIsNone(b["2"]["werte"]["umsatz"]["wert"])
        self.assertIn("veraltet", b["2"]["werte"]["umsatz"]["grund"])
        self.assertIsNone(b["4"]["werte"]["schulden_gesamt"]["wert"])
        self.assertIn("veraltet", b["4"]["werte"]["schulden_gesamt"]["grund"])

    def test_abdeckung(self):
        b_voll = firmen.firma_zahlen(self.f, self.chart, None, self.fx)
        ab = firmen.abdeckung({"A": {"bereiche": b_voll}})
        self.assertEqual(ab["bereiche"]["1"], {"voll": 1, "von": 1})
        self.assertEqual(ab["bereiche"]["2"]["voll"], 0)
        self.assertEqual(ab["bereiche"]["5"]["voll"], 1)


class Speicher(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.p = mock.patch.object(firmen, "CACHE_F", self.tmp)
        self.p.start()
        daten.setze_offline(False)

    def tearDown(self):
        self.p.stop()
        daten.setze_offline(False)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_offline_nur_speicher(self):
        d, info, _, _ = firmen.speicher("x", "a", lambda: self.fail("kein Netz im Offline-Modus"), offline=True)
        self.assertIsNone(d)
        firmen.speicher("x", "a", lambda: ({"v": 1}, "u"))
        d, info, _, _ = firmen.speicher("x", "a", lambda: self.fail("frisch -> Speicher"), offline=True)
        self.assertEqual((d, info), ({"v": 1}, "speicher"))

    def test_endgueltiger_fehler_wird_gemerkt(self):
        def kaputt():
            raise RuntimeError("HTTP 404")
        d, _, _, _ = firmen.speicher("x", "b", kaputt)
        self.assertEqual(d, {"fehler": "HTTP 404"})
        d, info, _, _ = firmen.speicher("x", "b", kaputt, offline=True)
        self.assertEqual(d, {"fehler": "HTTP 404"})

    def test_netzfehler_wird_nicht_gemerkt(self):
        def weg():
            raise RuntimeError(daten.OFFLINE_TEXT)
        d, _, _, _ = firmen.speicher("x", "c", weg)
        self.assertIsNone(d)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "x", "c.json")))


@unittest.skipUnless(os.path.exists(firmen.LISTE_DATEI), "firmen/liste.json fehlt – erst `python firmen.py liste`")
class EchteListe(unittest.TestCase):
    def setUp(self):
        self.l = daten.lies_json(firmen.LISTE_DATEI)

    def test_regel_erfuellt(self):
        f = self.l["firmen"]
        self.assertGreaterEqual(len(f), firmen.MIN_GESAMT)
        if firmen.MAX_GESAMT is not None:
            self.assertLessEqual(len(f), firmen.MAX_GESAMT)
        for name, feld, wert, minimum in firmen.QUOTEN_REGION:
            self.assertGreaterEqual(sum(1 for x in f if x.get(feld) == wert), minimum, name)
        self.assertEqual(len({x["ticker_yahoo"] for x in f}), len(f))

    def test_pflichtfelder(self):
        self.assertTrue(self.l["quelle"]["url"] and self.l["quelle"]["abgerufen"])
        for x in self.l["firmen"]:
            for k in ("name", "ticker_yahoo", "land", "region", "marktkap_usd", "marktkap_datum", "grund"):
                self.assertTrue(x.get(k), (x.get("name"), k))
            self.assertTrue(x.get("isin") or x.get("isin_grund"), x["name"])
            if x.get("isin"):
                self.assertTrue(firmen.isin_gueltig(x["isin"]), x["isin"])


@unittest.skipUnless(os.path.exists(firmen.ZAHLEN_DATEI), "firmen/zahlen.json fehlt – erst `python firmen.py zahlen`")
class EchteZahlen(unittest.TestCase):
    def test_schema(self):
        z = daten.lies_json(firmen.ZAHLEN_DATEI)
        self.assertTrue(z["firmen"])
        for t, f in z["firmen"].items():
            self.assertEqual(sorted(f["bereiche"]), [str(i) for i in range(1, 9)])
            for nr, teil in f["bereiche"].items():
                for k, v in teil["werte"].items():
                    self.assertTrue(v.get("quelle"), (t, k))
                    if v["wert"] is None:
                        self.assertTrue(v.get("grund"), (t, k))
                    else:
                        self.assertTrue(v.get("stand"), (t, k))

    def test_plausibel(self):
        z = daten.lies_json(firmen.ZAHLEN_DATEI)
        for t, f in z["firmen"].items():
            w = {k: v["wert"] for teil in f["bereiche"].values() for k, v in teil["werte"].items()}
            if w.get("schwankung_5j") is not None:
                self.assertTrue(0.03 < w["schwankung_5j"] < 2.0, (t, w["schwankung_5j"]))
            if w.get("max_absturz_5j") is not None:
                self.assertTrue(-1.0 < w["max_absturz_5j"] <= 0.0, t)
            if w.get("dividendenrendite") is not None:
                self.assertTrue(0.0 <= w["dividendenrendite"] <= 0.25, t)


if __name__ == "__main__":
    unittest.main()
