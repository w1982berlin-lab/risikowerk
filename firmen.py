"""Firmen-Radar – Phasen F1 (Firmenliste) und F2 (Zahlen-Bereiche 1–8).

Verbindliche Regel: docs/firmen_radar.md. Nur kostenlose, öffentliche Quellen ohne Schlüssel:
- Rangliste nach Börsenwert: companiesmarketcap.com (CSV-Download)
- Kurse, Dividenden, Branche: Yahoo Finance (Chart-API, Suche) – wie daten.py
- Bilanzzahlen: Yahoo fundamentals-timeseries; für US-Firmen Gegenprobe mit SEC EDGAR companyfacts
- ISIN / CIK: Wikidata (CC0)
Alles wird unter cache/firmen/ gespeichert; --offline liest nur den Speicher.
Fehlt eine Zahl: null + Grund, nie schätzen. Analyse, keine Anlageberatung.

Aufruf:  python firmen.py            -> Liste (F1) + Zahlen (F2)
         python firmen.py liste      -> nur F1  (firmen/liste.json)
         python firmen.py zahlen     -> nur F2  (firmen/zahlen.json)
         ... --offline               -> nur aus cache/firmen/
"""
import csv
import datetime as dt
import html
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import numpy as np

import daten
import laender
import risiko
from daten import lies_json, schreib_json

ORDNER = daten.ORDNER
FIRMEN_ORDNER = os.path.join(ORDNER, "firmen")
CACHE_F = os.path.join(daten.CACHE, "firmen")
LISTE_DATEI = os.path.join(FIRMEN_ORDNER, "liste.json")
ZAHLEN_DATEI = os.path.join(FIRMEN_ORDNER, "zahlen.json")

RANG_URL = "https://companiesmarketcap.com/?download=csv"
RANG_NAME = "companiesmarketcap.com – Largest companies by market cap (CSV-Download)"
YAHOO_SUCHE = "https://query2.finance.yahoo.com/v1/finance/search?q={q}&quotesCount=5&newsCount=0"
YAHOO_CHART = ("https://query1.finance.yahoo.com/v8/finance/chart/{t}"
               "?period1={von}&period2={bis}&interval=1d&events=div%7Csplit")
YAHOO_FUND = ("https://query1.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/{t}"
              "?type={typen}&period1={von}&period2={bis}")
WIKIDATA_URL = "https://query.wikidata.org/sparql?format=json&query="
SEC_FACTS = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
SEC_SUCHE = "https://efts.sec.gov/LATEST/search-index?keysTyped={q}"
SEC_UA = "RisikoWerk research tool"        # bewusst ohne Namen/E-Mail (keine Personendaten)

Q_YAHOO_CHART = "Yahoo Finance Chart-API"
Q_YAHOO_FUND = "Yahoo Finance fundamentals-timeseries"
Q_SEC = "SEC EDGAR companyfacts (10-K)"

PAUSE_YAHOO = 0.6
PAUSE_SEC = 0.25
KURS_JAHRE = 6              # so viele Jahre Tageskurse werden geladen (5 J. + Puffer)
AKTUELL_TAGE = 14           # letzter Kurs höchstens so alt -> Ticker gilt als aktiv
SPEICHER_TAGE = {"rang": 7, "suche": 30, "chart": 1, "fx": 1, "fund": 7, "wikidata": 30, "sec": 7, "secsuche": 30}

# ---------------------------------------------------------------- Regel F1 (docs/firmen_radar.md)

# Nutzer 28.12.2026: „guck nicht die Zahlen, pack alles rein“ – die 136 größten fest, dazu ALLE Quoten
# (Regionen + Branchen) ohne Obergrenze. Vorher: Top 80 + Quoten, höchstens 136 (BlackRock & Co. fehlten).
ZIEL = 0                    # kein Auffüllen nötig (Top 136 + Quoten)
MIN_GESAMT, MAX_GESAMT = 136, None
TOP_FEST = 136
BRANCHE_MIN = 6
# Reihenfolge = Reihenfolge der Auffüllung. DE vor Europa: die DE-Firmen zählen zur Europa-Quote mit.
QUOTEN_REGION = [
    ("USA", "region", "USA", 45),
    ("DE", "land", "DE", 8),
    ("Europa", "region", "Europa", 35),
    ("Asien-Pazifik", "region", "Asien-Pazifik", 30),
    ("Rest der Welt", "region", "Rest der Welt", 8),
]
GICS = [  # (GICS-Name, deutsch)
    ("Information Technology", "Informationstechnik"), ("Health Care", "Gesundheit"),
    ("Financials", "Finanzen"), ("Consumer Discretionary", "Zyklischer Konsum"),
    ("Communication Services", "Kommunikation"), ("Industrials", "Industrie"),
    ("Consumer Staples", "Basiskonsum"), ("Energy", "Energie"), ("Utilities", "Versorger"),
    ("Real Estate", "Immobilien"), ("Materials", "Grundstoffe"),
]
GICS_DE = dict(GICS)
YAHOO_ZU_GICS = {   # Yahoo-Sektor (Morningstar-Schema) -> GICS-Sektor
    "Technology": "Information Technology", "Healthcare": "Health Care", "Financial Services": "Financials",
    "Consumer Cyclical": "Consumer Discretionary", "Communication Services": "Communication Services",
    "Industrials": "Industrials", "Consumer Defensive": "Consumer Staples", "Energy": "Energy",
    "Utilities": "Utilities", "Real Estate": "Real Estate", "Basic Materials": "Materials",
}
# Wo Yahoo-Branche und GICS sicher auseinanderliegen (offizielle GICS-Zuordnung nach der Reform 2023):
GICS_KORREKTUR_BRANCHE = {
    "Education & Training Services": "Consumer Discretionary",
    "Internet Retail": "Consumer Discretionary",
}
GICS_KORREKTUR_FIRMA = {   # Quell-Symbol -> GICS (Begründung im Kommentar)
    "UBER": "Industrials",          # GICS: Passenger Ground Transportation
    "PRX.AS": "Consumer Discretionary",   # Prosus: GICS Broadline Retail
    "NPN.JO": "Consumer Discretionary",   # Naspers: dito
    "DASH": "Consumer Discretionary",     # DoorDash: GICS Hotels, Restaurants & Leisure
    "SONY": "Consumer Discretionary",     # Sony Group: GICS Household Durables (Yahoo: Technology)
    "6758.T": "Consumer Discretionary",
}

LAENDER = {  # Name in der Quelle -> (ISO2, Region)
    "United States": ("US", "USA"), "Puerto Rico": ("PR", "USA"),
    "Germany": ("DE", "Europa"), "United Kingdom": ("GB", "Europa"), "France": ("FR", "Europa"),
    "Switzerland": ("CH", "Europa"), "Netherlands": ("NL", "Europa"), "Ireland": ("IE", "Europa"),
    "Spain": ("ES", "Europa"), "Italy": ("IT", "Europa"), "Sweden": ("SE", "Europa"),
    "Denmark": ("DK", "Europa"), "Belgium": ("BE", "Europa"), "Finland": ("FI", "Europa"),
    "Norway": ("NO", "Europa"), "Austria": ("AT", "Europa"), "Luxembourg": ("LU", "Europa"),
    "Portugal": ("PT", "Europa"), "Poland": ("PL", "Europa"), "Greece": ("GR", "Europa"),
    "Czech Republic": ("CZ", "Europa"), "Hungary": ("HU", "Europa"), "Romania": ("RO", "Europa"),
    "Jersey": ("JE", "Europa"), "Guernsey": ("GG", "Europa"), "Isle of Man": ("IM", "Europa"),
    "Monaco": ("MC", "Europa"), "Iceland": ("IS", "Europa"), "Cyprus": ("CY", "Europa"),
    "Malta": ("MT", "Europa"), "Liechtenstein": ("LI", "Europa"), "Russia": ("RU", "Europa"),
    "China": ("CN", "Asien-Pazifik"), "Hong Kong": ("HK", "Asien-Pazifik"), "Japan": ("JP", "Asien-Pazifik"),
    "India": ("IN", "Asien-Pazifik"), "South Korea": ("KR", "Asien-Pazifik"), "Taiwan": ("TW", "Asien-Pazifik"),
    "Australia": ("AU", "Asien-Pazifik"), "Singapore": ("SG", "Asien-Pazifik"),
    "Indonesia": ("ID", "Asien-Pazifik"), "Thailand": ("TH", "Asien-Pazifik"), "Malaysia": ("MY", "Asien-Pazifik"),
    "Philippines": ("PH", "Asien-Pazifik"), "Vietnam": ("VN", "Asien-Pazifik"),
    "New Zealand": ("NZ", "Asien-Pazifik"),
    "Canada": ("CA", "Rest der Welt"), "Saudi Arabia": ("SA", "Rest der Welt"),
    "United Arab Emirates": ("AE", "Rest der Welt"), "Brazil": ("BR", "Rest der Welt"),
    "Mexico": ("MX", "Rest der Welt"), "South Africa": ("ZA", "Rest der Welt"), "Israel": ("IL", "Rest der Welt"),
    "Qatar": ("QA", "Rest der Welt"), "Kuwait": ("KW", "Rest der Welt"), "Chile": ("CL", "Rest der Welt"),
    "Argentina": ("AR", "Rest der Welt"), "Colombia": ("CO", "Rest der Welt"), "Peru": ("PE", "Rest der Welt"),
    "Turkey": ("TR", "Rest der Welt"), "Kazakhstan": ("KZ", "Rest der Welt"), "Bermuda": ("BM", "Rest der Welt"),
    "Uruguay": ("UY", "Rest der Welt"), "Egypt": ("EG", "Rest der Welt"), "Nigeria": ("NG", "Rest der Welt"),
    "Cayman Islands": ("KY", "Rest der Welt"), "Oman": ("OM", "Rest der Welt"), "Panama": ("PA", "Rest der Welt"),
}

# US-Zweitlisting (ADR) bzw. Nebenbörse in der Quelle -> Yahoo-Ticker der Heimatbörse.
# Jeder Eintrag wird beim Lauf über die Chart-API geprüft; klappt er nicht, bleibt das Quell-Symbol.
HEIMAT = {
    "TSM": "2330.TW", "TCEHY": "0700.HK", "NVS": "NOVN.SW", "AZN": "AZN.L", "SHEL": "SHEL.L", "TM": "7203.T",
    "HSBC": "HSBA.L", "RY": "RY.TO", "SAP": "SAP.DE", "SHOP": "SHOP.TO", "MUFG": "8306.T", "BABA": "9988.HK",
    "BHP": "BHP.AX", "TTE": "TTE.PA", "TD": "TD.TO", "NVO": "NOVO-B.CO", "SAN": "SAN.MC", "BUD": "ABI.BR",
    "HDB": "HDFCBANK.NS", "UL": "ULVR.L", "SMFG": "8316.T", "UBS": "UBSG.SW", "IBN": "ICICIBANK.NS",
    "SNY": "SAN.PA", "RIO": "RIO.L", "BBVA": "BBVA.MC", "BTI": "BATS.L", "MFG": "8411.T", "SONY": "6758.T",
    "DB": "DBK.DE", "ENB": "ENB.TO", "CNQ": "CNQ.TO", "CP": "CP.TO", "CNI": "CNR.TO", "BN": "BN.TO",
    "BMO": "BMO.TO", "BNS": "BNS.TO", "SU": "SU.TO", "TRI": "TRI.TO", "CM": "CM.TO", "MFC": "MFC.TO",
    "VALE": "VALE3.SA", "PBR": "PETR4.SA", "PBR-A": "PETR4.SA", "ITUB": "ITUB4.SA", "BBD": "BBDC4.SA",
    "INFY": "INFY.NS", "WIT": "WIPRO.NS", "BIDU": "9888.HK", "JD": "9618.HK", "NTES": "9999.HK",
    "TCOM": "9961.HK", "HMC": "7267.T", "TAK": "4502.T", "ING": "INGA.AS", "PHG": "PHIA.AS", "E": "ENI.MI",
    "EQNR": "EQNR.OL", "BP": "BP.L", "GSK": "GSK.L", "RELX": "REL.L", "NGG": "NG.L", "LYG": "LLOY.L",
    "BCS": "BARC.L", "DEO": "DGE.L", "KB": "105560.KS", "SHG": "055550.KS", "PKX": "005490.KS",
    "NTDOY": "7974.T", "SFTBY": "9984.T", "TOELY": "8035.T", "CHL": "0941.HK", "PTR": "0857.HK",
    "CEO": "0883.HK", "LFC": "2628.HK", "SNP": "0386.HK", "ABBNY": "ABBN.SW", "NSRGY": "NESN.SW",
    "RHHBY": "ROG.SW", "LVMUY": "MC.PA", "LRLCY": "OR.PA", "ASML": "ASML.AS", "SIEGY": "SIE.DE",
    "ALIZY": "ALV.DE", "DTEGY": "DTE.DE", "CRH": "CRH", "FMX": "FEMSAUBD.MX", "AMX": "AMXB.MX",
    "ABEV": "ABEV3.SA", "NU": "NU", "MELI": "MELI", "WCN": "WCN", "TRP": "TRP.TO", "SLF": "SLF.TO",
    "ATD": "ATD.TO", "IHG": "IHG.L", "HLN": "HLN.L", "ARGX": "ARGX.BR", "STLA": "STLAM.MI", "RACE": "RACE.MI",
    "TEF": "TEF.MC", "ORAN": "ORA.PA", "SPOT": "SPOT", "ERIC": "ERIC-B.ST", "NOK": "NOKIA.HE",
    "AEM": "AEM.TO", "GOLD": "ABX.TO", "WPM": "WPM.TO", "FNV": "FNV.TO", "NTR": "NTR.TO", "IMO": "IMO.TO",
    "CVE": "CVE.TO", "PDD": "PDD", "TME": "1698.HK", "LI": "2015.HK", "NIO": "9866.HK", "XPEV": "9868.HK",
    "BEKE": "2423.HK", "YUMC": "9987.HK", "ZTO": "2057.HK", "CHT": "2412.TW", "UMC": "2303.TW",
    "ASX": "3711.TW", "SE": "SE", "GRAB": "GRAB", "CPNG": "CPNG", "CS": "CS.PA", "AXAHY": "CS.PA",
    "MBGYY": "MBG.DE", "BAYRY": "BAYN.DE", "BASFY": "BAS.DE", "IFNNY": "IFX.DE", "DPSGY": "DHL.DE",
    "MURGY": "MUV2.DE", "ADDYY": "ADS.DE", "VWAGY": "VOW3.DE", "BMWYY": "BMW.DE", "MKKGY": "MRK.DE",
    "RNMBY": "RHM.DE", "SMNEY": "ENR.DE", "TKOMY": "8766.T", "MSBHF": "8058.T", "HTHIY": "6501.T",
    "FRCOY": "9983.T", "KYCCF": "6861.T", "RCRUY": "6098.T", "ATEYY": "6857.T", "DSCSY": "3382.T",
    "CHGCY": "4519.T", "DKILY": "6367.T", "SMFNF": "8316.T", "ITOCY": "8001.T", "MITSY": "8031.T",
    "SSUMY": "8053.T", "MIELY": "6503.T", "NTTYY": "9432.T", "KDDIY": "9433.T", "SFBQF": "9434.T",
}

# Yahoo-Suffix -> Schlüsselwörter der Börse in Wikidata (für die ISIN-Zuordnung)
BOERSE_WORT = {
    "": ("nasdaq", "new york", "nyse"), ".DE": ("frankfurt", "xetra", "deutsche börse"), ".L": ("london",),
    ".PA": ("paris",), ".AS": ("amsterdam",), ".BR": ("brussels",), ".MI": ("ital", "milan"),
    ".MC": ("madrid", "spanish", "bme"), ".SW": ("six", "swiss"), ".CO": ("copenhagen",),
    ".ST": ("stockholm",), ".OL": ("oslo",), ".HE": ("helsinki",), ".T": ("tokyo", "japan exchange"),
    ".HK": ("hong kong",), ".SS": ("shanghai",), ".SZ": ("shenzhen",), ".KS": ("korea",), ".TW": ("taiwan",),
    ".NS": ("national stock exchange of india", "bombay"), ".BO": ("bombay",), ".AX": ("australian",),
    ".TO": ("toronto",), ".SR": ("saudi", "tadawul"), ".SA": ("b3", "bovespa", "são paulo", "sao paulo"),
    ".SI": ("singapore",), ".JK": ("indonesia",), ".MX": ("mexican", "bmv"), ".AE": ("abu dhabi",),
    ".AD": ("abu dhabi",), ".QA": ("qatar",), ".JO": ("johannesburg",), ".TA": ("tel aviv",),
    ".VI": ("vienna", "wiener"), ".IR": ("dublin",), ".LS": ("lisbon",), ".WA": ("warsaw",),
    ".BK": ("thailand",), ".KL": ("malaysia", "bursa"), ".SN": ("santiago",), ".KW": ("kuwait", "boursa"),
}
# Währungen mit Unter-Einheit bei Yahoo (Pence, Cent, Agorot)
UNTER_EINHEIT = {"GBp": ("GBP", 0.01), "GBX": ("GBP", 0.01), "ZAc": ("ZAR", 0.01), "ILA": ("ILS", 0.01)}
# Währungen, die (wie USD) am Abend schließen -> Devisen-Abendkurs wie in daten.devisen_abend
AMERIKA_WAEHRUNG = {"USD", "CAD", "BRL", "MXN", "CLP", "COP", "ARS", "PEN"}


# ---------------------------------------------------------------- Hilfen

def heute():
    return dt.date.today()


def _sicher(text):
    return "".join(c if c.isalnum() or c in "-_." else "_" for c in str(text))


def _tage_alt(datum_text, bezug=None):
    try:
        return ((bezug or heute()) - dt.date.fromisoformat(str(datum_text)[:10])).days
    except (TypeError, ValueError):
        return None


def _endgueltiger_fehler(text):
    """Fehler, die sich beim nächsten Versuch nicht ändern (Ticker unbekannt, leere Reihe) -> merken."""
    t = str(text)
    if daten.OFFLINE_TEXT in t or "HTTP 429" in t or "HTTP 5" in t or "timed out" in t.lower():
        return False
    return True


def speicher(teil, schluessel, holen, offline=False, max_tage=None):
    """Speicher-Regel wie laender.mit_speicher, aber unter cache/firmen/<teil>/.
    holen() -> (daten, url). Endgültige Fehler werden als {"fehler": ...} gemerkt (auch offline wiederholbar).
    Rückgabe (daten, info, abgerufen, url); daten None, wenn nichts da."""
    max_tage = SPEICHER_TAGE.get(teil, 7) if max_tage is None else max_tage
    pfad = os.path.join(CACHE_F, teil, _sicher(schluessel) + ".json")
    alt = lies_json(pfad)
    alt_ok = isinstance(alt, dict) and alt.get("daten") is not None
    if alt_ok:
        alter = _tage_alt(alt.get("abgerufen"))
        if offline or (alter is not None and 0 <= alter < max_tage):
            return alt["daten"], "speicher", alt.get("abgerufen"), alt.get("url", "")
    if offline or daten.ist_offline():
        return None, "offline – nicht im Speicher", None, ""
    jetzt = heute().isoformat()
    try:
        d, url = holen()
        schreib_json(pfad, {"abgerufen": jetzt, "url": url, "daten": d})
        return d, "neu", jetzt, url
    except Exception as e:                       # noqa: BLE001 – nie abstürzen, Grund weitergeben
        if alt_ok:
            return alt["daten"], f"alter Speicher vom {alt.get('abgerufen')} ({e})", alt.get("abgerufen"), \
                alt.get("url", "")
        if _endgueltiger_fehler(e):
            d = {"fehler": str(e)}
            schreib_json(pfad, {"abgerufen": jetzt, "url": "", "daten": d})
            return d, "neu (Fehler gemerkt)", jetzt, ""
        return None, f"nicht erreichbar ({e})", None, ""


def _hole_json(url, pause=PAUSE_YAHOO):
    try:
        return daten.hole_url(url, versuche=3)
    finally:
        if not daten.ist_offline():
            time.sleep(pause)


def _hole_sec(url):
    """SEC verlangt eine Kennung; wir senden nur den Programmnamen (keine Personendaten)."""
    if daten.ist_offline():
        raise RuntimeError(daten.OFFLINE_TEXT)
    req = urllib.request.Request(url, headers={"User-Agent": SEC_UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=daten.ZEITLIMIT_SEK * 2) as antwort:
            text = antwort.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}") from e
    finally:
        time.sleep(PAUSE_SEC)
    if text.lstrip().startswith("<"):
        raise RuntimeError("SEC lehnt die Anfrage ohne Kontaktangabe ab (HTML statt JSON)")
    return json.loads(text)


def _suffix(ticker):
    m = re.search(r"(\.[A-Z]{1,3})$", ticker or "")
    return m.group(1) if m else ""


# ---------------------------------------------------------------- F1: Rangliste

def rangliste_auswerten(text):
    """CSV von companiesmarketcap -> Liste von Zeilen (nach Rang sortiert)."""
    zeilen = []
    for z in csv.DictReader(io.StringIO(text.lstrip("\ufeff"))):
        try:
            rang = int(z.get("Rank") or 0)
            kap = float(z.get("marketcap") or 0)
        except ValueError:
            continue
        sym = (z.get("Symbol") or "").strip()
        if rang <= 0 or kap <= 0 or not sym:
            continue
        preis = z.get("price (USD)")
        try:
            preis = float(preis)
        except (TypeError, ValueError):
            preis = None
        zeilen.append({"rang": rang, "name": html.unescape((z.get("Name") or "").strip()), "symbol": sym,
                       "marktkap_usd": kap, "preis_usd": preis, "land_name": (z.get("country") or "").strip()})
    if len(zeilen) < 500:
        raise RuntimeError(f"Rangliste zu kurz ({len(zeilen)} Zeilen)")
    zeilen.sort(key=lambda z: z["rang"])
    return zeilen


def lade_rangliste(offline=False, max_zeilen=3000):
    def holen():
        return rangliste_auswerten(laender._hole_text(RANG_URL))[:max_zeilen], RANG_URL
    d, info, abgerufen, url = speicher("rang", "rangliste", holen, offline)
    if not d or isinstance(d, dict):
        raise SystemExit(f"FEHLER: Rangliste nicht verfügbar ({info}).")
    return d, abgerufen, url or RANG_URL


def kandidaten_aus_rangliste(zeilen):
    kand, unbekannt = [], set()
    for z in zeilen:
        iso, region = LAENDER.get(z["land_name"], (None, None))
        if region is None:
            unbekannt.add(z["land_name"])
            iso, region = None, "Rest der Welt"
        kand.append({**z, "id": z["symbol"], "land": iso, "region": region})
    return kand, sorted(unbekannt)


# ---------------------------------------------------------------- Yahoo: Chart, Suche

def chart_auswerten(roh, ticker):
    """Yahoo-Chart -> kompakter Eintrag: bereinigte Kurse (adjclose, wie daten.py), letzter Schlusskurs,
    Dividenden, Börse, Währung."""
    try:
        e = daten.yahoo_auswerten(roh, ticker)          # wirft bei leerer/kurzer Reihe
    except RuntimeError as fehler:
        if "zu wenige Kurse" not in str(fehler):
            raise
        e = _kurze_reihe(roh, ticker)                   # frischer Börsengang: kurze Reihe trotzdem nutzen
    erg = roh["chart"]["result"][0]
    meta = erg.get("meta", {})
    schluss = (erg.get("indicators", {}).get("quote") or [{}])[0].get("close") or []
    zeiten = erg.get("timestamp") or []
    letzter = None
    for ts, p in zip(reversed(zeiten), reversed(schluss)):
        if p is not None and np.isfinite(p) and p > 0:
            versatz = int(meta.get("gmtoffset") or 0) + daten.TAG_PUFFER_S
            letzter = [min(dt.datetime.fromtimestamp(ts + versatz, dt.timezone.utc).date().isoformat(),
                           heute().isoformat()), float(p)]
            break
    divs = []
    for v in ((erg.get("events") or {}).get("dividends") or {}).values():
        try:
            versatz = int(meta.get("gmtoffset") or 0) + daten.TAG_PUFFER_S
            tag = dt.datetime.fromtimestamp(int(v["date"]) + versatz, dt.timezone.utc).date().isoformat()
            divs.append([tag, float(v["amount"])])
        except (KeyError, TypeError, ValueError):
            continue
    e.update({"boerse": meta.get("fullExchangeName") or meta.get("exchangeName"),
              "letzter_schluss": letzter, "dividenden": sorted(divs),
              "dividenden_geliefert": "events" in erg})
    return e


MIN_KURSE_KURZ = 5


def _kurze_reihe(roh, ticker):
    """Wie daten.yahoo_auswerten, aber schon ab MIN_KURSE_KURZ Kursen (Börsengang vor wenigen Wochen).
    Kennzahlen, die mehr Geschichte brauchen, werden später null mit Grund."""
    erg = roh["chart"]["result"][0]
    meta = erg.get("meta", {})
    ind = erg.get("indicators", {})
    adj = (ind.get("adjclose") or [{}])[0].get("adjclose")
    preise = adj if adj else (ind.get("quote") or [{}])[0].get("close")
    versatz = int(meta.get("gmtoffset") or 0) + daten.TAG_PUFFER_S
    reihe = {}
    for ts, p in zip(erg.get("timestamp") or [], preise or []):
        if p is None or not np.isfinite(p) or p <= 0:
            continue
        tag = min(dt.datetime.fromtimestamp(ts + versatz, dt.timezone.utc).date().isoformat(), daten.heute())
        reihe[tag] = float(p)
    if len(reihe) < MIN_KURSE_KURZ:
        raise RuntimeError(f"zu wenige Kurse ({len(reihe)})")
    return {"ticker": ticker, "name_yahoo": meta.get("longName") or meta.get("shortName") or ticker,
            "waehrung": meta.get("currency") or "USD", "abgerufen": daten.heute(), "zeitraum": daten.ZEITRAUM,
            "quelle": "Yahoo Finance (adjclose)" if adj else "Yahoo Finance (close)",
            "daten": sorted(reihe.items()), "kurze_reihe": True}


def lade_chart(ticker, offline=False, teil="chart"):
    def holen():
        bis = int(time.time())
        von = bis - int(KURS_JAHRE * 365.25 * 86400) - 10 * 86400
        url = YAHOO_CHART.format(t=urllib.parse.quote(ticker), von=von, bis=bis)
        return chart_auswerten(_hole_json(url), ticker), url
    d, info, abgerufen, url = speicher(teil, ticker, holen, offline)
    return d, info, abgerufen


def chart_ok(c, bezug=None):
    """(ok, grund): Kurse vorhanden und aktuell."""
    if not c:
        return False, "keine Daten"
    if c.get("fehler"):
        return False, c["fehler"]
    if not c.get("daten"):
        return False, "leere Kursreihe"
    alter = _tage_alt(c["daten"][-1][0], bezug)
    if alter is None or alter > AKTUELL_TAGE:
        return False, f"letzter Kurs {c['daten'][-1][0]} – nicht mehr aktuell"
    return True, ""


def ticker_kandidaten(symbol):
    k = []
    if symbol in HEIMAT:
        k.append(HEIMAT[symbol])
    if symbol.endswith(".F"):                  # Frankfurt-Parkett -> Xetra bevorzugt
        k.append(symbol[:-2] + ".DE")
    k.append(symbol)
    return list(dict.fromkeys(k))


def lade_suche(q, offline=False):
    def holen():
        url = YAHOO_SUCHE.format(q=urllib.parse.quote(q))
        roh = _hole_json(url)
        quotes = [x for x in (roh.get("quotes") or []) if isinstance(x, dict)]
        return {"quotes": [{k: x.get(k) for k in ("symbol", "longname", "shortname", "quoteType", "exchange",
                                                   "exchDisp", "sector", "industry")} for x in quotes]}, url
    d, info, _, _ = speicher("suche", q, holen, offline)
    return d


def branche_aus_suche(d, symbol):
    """Yahoo-Suchergebnis -> (gics, yahoo_sektor, yahoo_branche) für genau dieses Symbol."""
    if not d or d.get("fehler"):
        return None, None, None
    quotes = d.get("quotes") or []
    treffer = [x for x in quotes if (x.get("symbol") or "").upper() == symbol.upper()]
    x = treffer[0] if treffer else None
    if not x or not x.get("sector"):
        return None, None, None
    gics = GICS_KORREKTUR_FIRMA.get(symbol) or GICS_KORREKTUR_BRANCHE.get(x.get("industry") or "") \
        or YAHOO_ZU_GICS.get(x["sector"])
    return gics, x.get("sector"), x.get("industry")


# ---------------------------------------------------------------- F1: Auswahl-Regel (rein, testbar)

def auswahl(kandidaten, branche_von=None, pruefen=None, ziel=ZIEL, top=TOP_FEST, max_gesamt=MAX_GESAMT,
            quoten_region=None, branche_min=BRANCHE_MIN, branchen=None):
    """Regel F1. kandidaten: dicts mit id, name, rang, marktkap_usd, land, region (branche optional).
    branche_von(k) -> GICS-Sektor oder None (wird nur bei Bedarf aufgerufen);
    pruefen(k) -> (ok, grund): Firma nutzbar? (z. B. Yahoo-Kurse vorhanden). Beides wird gemerkt.
    Ablauf: 1) Top `top` (nutzbare) nach Börsenwert fest. 2) Regionen-Quoten (Reihenfolge quoten_region),
    jeweils größte fehlende Firma. 3) Branchen-Quoten (je mind. branche_min), immer die größte Firma aus
    irgendeiner noch fehlenden Branche, höchstens bis max_gesamt (Region vor Branche).
    4) Bis `ziel` mit den größten übrigen Firmen auffüllen.
    Rückgabe (gewaehlt, protokoll) – gewaehlt nach Börsenwert sortiert, je Firma 'grund'."""
    quoten_region = QUOTEN_REGION if quoten_region is None else quoten_region
    branchen = [g for g, _ in GICS] if branchen is None else branchen
    ordnung = sorted(kandidaten, key=lambda k: (-float(k["marktkap_usd"]), k.get("rang", 0), str(k["name"])))
    _br, _ok = {}, {}
    ausgeschlossen, schritte, phasen = [], [], []
    gewaehlt, drin = [], set()

    def br(k):
        if k["id"] not in _br:
            _br[k["id"]] = branche_von(k) if branche_von else k.get("branche")
        return _br[k["id"]]

    def ok(k):
        if k["id"] not in _ok:
            _ok[k["id"]] = pruefen(k) if pruefen else (True, "")
            if not _ok[k["id"]][0]:
                ausgeschlossen.append({"id": k["id"], "name": k["name"], "rang": k.get("rang"),
                                       "grund": _ok[k["id"]][1]})
        return _ok[k["id"]][0]

    def nimm(k, grund):
        f = dict(k)
        f["grund"] = grund
        gewaehlt.append(f)
        drin.add(k["id"])
        schritte.append({"nr": len(gewaehlt), "regel": grund, "id": k["id"], "name": k["name"],
                         "rang": k.get("rang"), "region": k.get("region"), "land": k.get("land")})

    def zaehl(feld, wert):
        return sum(1 for f in gewaehlt if f.get(feld) == wert)

    # 1) Top 80
    for k in ordnung:
        if len(gewaehlt) >= top:
            break
        if ok(k):
            nimm(k, f"Top {top}")
    phasen.append({"phase": f"Top {top}", "anzahl_danach": len(gewaehlt)})

    # 2) Regionen (Region vor Branche)
    for name, feld, wert, minimum in quoten_region:
        vorher = zaehl(feld, wert)
        n = vorher
        for k in ordnung:
            if n >= minimum:
                break
            if k["id"] in drin or k.get(feld) != wert:
                continue
            if ok(k):
                nimm(k, f"Quote Region {name}")
                n += 1
        phasen.append({"phase": f"Quote Region {name}", "minimum": minimum, "vorher": vorher, "nachher": n,
                       "erfuellt": n >= minimum, "anzahl_danach": len(gewaehlt)})

    # 3) Branchen
    def zaehl_br():
        z = {b: 0 for b in branchen}
        for f in gewaehlt:
            b = br(f)
            if b in z:
                z[b] += 1
        return z
    vorher_br = zaehl_br()
    gestoppt = False
    for k in ordnung:
        z = zaehl_br()
        fehlt = {b for b, n in z.items() if n < branche_min}
        if not fehlt:
            break
        if max_gesamt is not None and len(gewaehlt) >= max_gesamt:
            gestoppt = True
            break
        if k["id"] in drin:
            continue
        if br(k) in fehlt and ok(k):
            nimm(k, f"Quote Branche {br(k)}")
    nachher_br = zaehl_br()
    for b in branchen:
        phasen.append({"phase": f"Quote Branche {b}", "minimum": branche_min, "vorher": vorher_br[b],
                       "nachher": nachher_br[b], "erfuellt": nachher_br[b] >= branche_min,
                       **({"hinweis": f"Höchstzahl {max_gesamt} erreicht – Region vor Branche"}
                          if gestoppt and nachher_br[b] < branche_min else {}),
                       "anzahl_danach": len(gewaehlt)})

    # 4) Auffüllen bis Ziel
    for k in ordnung:
        if len(gewaehlt) >= ziel:
            break
        if k["id"] not in drin and ok(k):
            nimm(k, "Auffüllen nach Börsenwert")
    phasen.append({"phase": f"Auffüllen bis {ziel}", "anzahl_danach": len(gewaehlt)})

    for f in gewaehlt:
        f["branche"] = br(f)
    gewaehlt.sort(key=lambda f: (-float(f["marktkap_usd"]), f.get("rang", 0), str(f["name"])))
    return gewaehlt, {"phasen": phasen, "schritte": schritte, "ausgeschlossen": ausgeschlossen}


def zaehlung(firmen):
    z = {"region": {}, "land": {}, "branche": {}}
    for f in firmen:
        for feld in ("region", "land", "branche"):
            w = f.get(feld) or "unbekannt"
            z[feld][w] = z[feld].get(w, 0) + 1
    for feld in z:
        z[feld] = dict(sorted(z[feld].items(), key=lambda x: (-x[1], x[0])))
    return z


# ---------------------------------------------------------------- ISIN / CIK (Wikidata)

def isin_gueltig(isin):
    """Prüfziffer nach ISO 6166 (Luhn über die Ziffernfolge)."""
    if not isinstance(isin, str) or not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]", isin):
        return False
    ziffern = "".join(str(int(c, 36)) for c in isin[:-1])
    summe = 0
    for i, c in enumerate(reversed(ziffern)):
        n = int(c)
        if i % 2 == 0:
            n *= 2
            if n > 9:
                n -= 9
        summe += n
    return (10 - summe % 10) % 10 == int(isin[-1])


def _ersatz_isin(isin):
    """Von deutschen Datendiensten vergebene Ersatz-ISIN für ausländische Aktien (z. B. CN000A0KFDV9):
    nicht die Heimat-ISIN -> nicht verwenden."""
    return isin[:2] != "DE" and isin[2:6] == "000A"


def ticker_varianten(ticker):
    s = _suffix(ticker)
    basis = ticker[: len(ticker) - len(s)] if s else ticker
    v = {basis, basis.replace("-", " "), basis.replace("-", "."), basis.replace("-", "")}
    if basis.isdigit():
        v.add(basis.lstrip("0") or basis)
        v.add(basis.zfill(4))
    return sorted(x for x in v if x)


def _sparql(varianten):
    werte = " ".join(json.dumps(v) for v in varianten)
    return ("SELECT ?item ?itemLabel ?ticker ?exLabel ?isin ?cik WHERE { VALUES ?ticker { " + werte + " } "
            "?item p:P414 ?st. ?st ps:P414 ?ex; pq:P249 ?ticker. OPTIONAL { ?item wdt:P946 ?isin } "
            "OPTIONAL { ?item wdt:P5531 ?cik } "
            "SERVICE wikibase:label { bd:serviceParam wikibase:language \"en\". } }")


def lade_wikidata(ticker_liste, offline=False, block=40):
    """Alle Treffer (item, label, ticker, börse, isin, cik) für die Ticker-Varianten; in Blöcken gespeichert."""
    alle = sorted({v for t in ticker_liste for v in ticker_varianten(t)})
    zeilen, fehler = [], []
    for i in range(0, len(alle), block):
        teil = alle[i:i + block]
        schluessel = "wd_" + str(abs(hash_text("|".join(teil))))

        def holen(teil=teil):
            url = WIKIDATA_URL + urllib.parse.quote(_sparql(teil))
            roh = json.loads(laender._hole_text(url))
            time.sleep(1.0)
            out = []
            for b in roh["results"]["bindings"]:
                out.append({k: v["value"] for k, v in b.items()})
            return out, "https://query.wikidata.org/sparql"
        d, info, _, _ = speicher("wikidata", schluessel, holen, offline)
        if isinstance(d, list):
            zeilen += d
        else:
            fehler.append(info if d is None else d.get("fehler"))
    return zeilen, fehler


def hash_text(text):
    """Stabiler Schlüssel (Python-hash() ist je Lauf zufällig)."""
    h = 0
    for c in text.encode("utf-8"):
        h = (h * 131 + c) % 1_000_000_007
    return h


def isin_zuordnen(firma, zeilen):
    """(isin, cik, grund). Nur eindeutige Treffer: Ticker + Heimatbörse, ISIN-Prüfziffer gültig,
    bei mehreren ISINs die mit dem Länderkürzel der Firma."""
    t = firma["ticker_yahoo"]
    if firma.get("land") == "CN" and _suffix(t) in (".SS", ".SZ"):
        return None, None, "A-Aktie: Wikidata trennt A- und H-Aktien nicht sicher – bewusst leer"
    worte = BOERSE_WORT.get(_suffix(t))
    if worte is None:
        return None, None, f"Börse {_suffix(t)} nicht zugeordnet"
    var = set(ticker_varianten(t))
    passend = [z for z in zeilen if z.get("ticker") in var
               and any(w in (z.get("exLabel") or "").lower() for w in worte)]
    if not passend:
        return None, None, "kein Wikidata-Eintrag mit diesem Ticker an der Heimatbörse"
    items = {z["item"] for z in passend}
    if len(items) > 1:
        name_worte = {w for w in re.findall(r"[a-z0-9]{3,}", firma["name"].lower())}
        items = {z["item"] for z in passend
                 if name_worte & set(re.findall(r"[a-z0-9]{3,}", (z.get("itemLabel") or "").lower()))}
        if len(items) != 1:
            return None, None, "Ticker an der Börse mehrdeutig (mehrere Wikidata-Einträge)"
        passend = [z for z in passend if z["item"] in items]
    isins = sorted({z["isin"] for z in passend if isin_gueltig(z.get("isin")) and not _ersatz_isin(z["isin"])})
    ciks = sorted({z["cik"] for z in passend if z.get("cik")})
    cik = ciks[0] if len(ciks) == 1 else None
    land = firma.get("land") or ""
    eigene = [i for i in isins if i[:2] == land]
    if len(eigene) == 1:
        return eigene[0], cik, None
    if len(isins) == 1:
        return isins[0], cik, None
    if not isins:
        return None, cik, "Wikidata-Eintrag ohne gültige ISIN"
    return None, cik, f"mehrere ISINs ({', '.join(isins[:4])}) – nicht eindeutig"


# ---------------------------------------------------------------- F1: Hauptablauf

def liste_bauen(offline=False, melde=print):
    """F1: Rangliste laden, Regel anwenden, Ticker prüfen, ISIN ergänzen -> firmen/liste.json."""
    if offline:
        daten.setze_offline(True)
    zeilen, abgerufen, url = lade_rangliste(offline)
    kand, unbekannt = kandidaten_aus_rangliste(zeilen)
    melde(f"Rangliste: {len(zeilen)} Firmen ({RANG_NAME}, abgerufen {abgerufen})")
    if unbekannt:
        melde(f"   ! Länder ohne Zuordnung (zählen als Rest der Welt): {', '.join(unbekannt)}")
    gepr = {}

    def pruefen(k):
        versuche = []
        for t in ticker_kandidaten(k["symbol"]):
            c, info, _ = lade_chart(t, offline)
            ok, grund = chart_ok(c)
            if ok:
                gepr[k["id"]] = (t, c, versuche)
                return True, ""
            versuche.append(f"{t}: {grund}")
        return False, "kein aktueller Yahoo-Kurs (" + "; ".join(versuche) + ")"

    def branche_von(k):
        sym = k["symbol"]
        g, s, i = branche_aus_suche(lade_suche(sym, offline), sym)
        if g is None and sym in HEIMAT:
            g, s, i = branche_aus_suche(lade_suche(HEIMAT[sym], offline), HEIMAT[sym])
        if g is None and k["id"] in gepr:
            t = gepr[k["id"]][0]
            g, s, i = branche_aus_suche(lade_suche(t, offline), t)
        k["_yahoo_branche"] = (s, i)
        return g

    gewaehlt, protokoll = auswahl(kand, branche_von=branche_von, pruefen=pruefen)
    # Yahoo-Sektor nachtragen (branche_von hat ihn am Kandidaten gemerkt)
    nach_id = {k["id"]: k for k in kand}
    firmen = []
    for f in gewaehlt:
        t, c, versuche = gepr[f["id"]]
        s, i = nach_id[f["id"]].get("_yahoo_branche", (None, None))
        hinweis = []
        if t != f["symbol"]:
            hinweis.append(f"Quelle nennt {f['symbol']}; Yahoo-Ticker der Heimatbörse {t}")
        elif f["region"] != "USA" and not _suffix(t):
            hinweis.append("nur US-Börsenticker (keine Heimatbörse bei Yahoo gefunden/zugeordnet)")
        if versuche:
            hinweis.append("nicht nutzbar: " + "; ".join(versuche))
        firmen.append({
            "rang_quelle": f["rang"], "name": f["name"], "ticker_yahoo": t, "symbol_quelle": f["symbol"],
            "name_yahoo": c.get("name_yahoo"), "boerse": c.get("boerse"), "waehrung": c.get("waehrung"),
            "isin": None, "isin_quelle": None, "isin_grund": None, "cik": None,
            "land": f["land"], "land_name": f["land_name"], "region": f["region"],
            "branche": f["branche"], "branche_de": GICS_DE.get(f["branche"]),
            "branche_quelle": "Yahoo Finance Sektor, auf GICS umgeschlüsselt"
                              + (" (Korrektur nach GICS)" if f["symbol"] in GICS_KORREKTUR_FIRMA else ""),
            "yahoo_sektor": s, "yahoo_branche": i,
            "marktkap_usd": f["marktkap_usd"], "marktkap_datum": abgerufen,
            "letzter_kurs_yahoo": c["daten"][-1][0],
            "grund": f["grund"], "hinweis": "; ".join(hinweis) or None,
        })
    # ISIN + CIK
    wd, wd_fehler = lade_wikidata([f["ticker_yahoo"] for f in firmen], offline)
    for f in firmen:
        isin, cik, grund = isin_zuordnen(f, wd)
        f["isin"], f["cik"] = isin, cik
        f["isin_quelle"] = "Wikidata (P946, Ticker + Heimatbörse, Prüfziffer geprüft)" if isin else None
        f["isin_grund"] = grund if not isin else None
    # Reihenfolge stabil halten: wer schon in der alten Liste stand, behält seinen Platz (Recherche-Gruppen
    # arbeiten mit Positionen); neue Firmen kommen nach Börsenwert hinten dran.
    alt = lies_json(LISTE_DATEI) or {}
    alt_pos = {f.get("ticker_yahoo"): i for i, f in enumerate(alt.get("firmen") or [])}
    firmen.sort(key=lambda f: (alt_pos.get(f["ticker_yahoo"], 10 ** 6), -float(f["marktkap_usd"])))
    for f in firmen:
        if alt_pos and f["ticker_yahoo"] not in alt_pos:
            f["neu_seit"] = heute().isoformat()
    z = zaehlung(firmen)
    erg = {
        "stand": heute().isoformat(),
        "regel": "docs/firmen_radar.md, Abschnitt F1",
        "hinweis": "Analyse, keine Anlageberatung. Börsenwerte laut Quelle, nicht nachgerechnet.",
        "quelle": {"name": RANG_NAME, "url": url, "abgerufen": abgerufen, "zeilen": len(zeilen),
                   "laender_ohne_zuordnung": unbekannt},
        "einstellungen": {"ziel": ZIEL, "erlaubt": [MIN_GESAMT, MAX_GESAMT], "top_fest": TOP_FEST,
                          "reihenfolge": "alte Liste zuerst (gleiche Positionen), neue Firmen hinten nach Börsenwert",
                          "quoten_region": [{"name": n, "feld": fe, "wert": w, "minimum": m}
                                            for n, fe, w, m in QUOTEN_REGION],
                          "branche_min": BRANCHE_MIN,
                          "nutzbar": f"aktueller Yahoo-Kurs (letzter Kurs höchstens {AKTUELL_TAGE} Tage alt)"},
        "anzahl": len(firmen),
        "zaehlung": z,
        "wikidata_fehler": [x for x in wd_fehler if x],
        "protokoll": protokoll,
        "firmen": firmen,
    }
    schreib_json(LISTE_DATEI, erg)
    melde(f"Liste: {len(firmen)} Firmen -> {os.path.relpath(LISTE_DATEI, ORDNER)}")
    melde("   Regionen: " + ", ".join(f"{k} {v}" for k, v in z["region"].items()))
    melde("   Branchen: " + ", ".join(f"{k} {v}" for k, v in z["branche"].items()))
    melde(f"   ISIN gefunden: {sum(1 for f in firmen if f['isin'])}/{len(firmen)}")
    return erg


# ---------------------------------------------------------------- F2: Bausteine (rein, testbar)

def wert(w, einheit, quelle, stand=None, zeitraum=None, grund=None, abgerufen=None, **extra):
    """Ein Zahlenwert mit Herkunft. w None -> grund Pflicht."""
    if w is not None:
        w = float(w)
        if not np.isfinite(w):
            w, grund = None, grund or "Rechnung ergab keinen endlichen Wert"
    if w is None and not grund:
        grund = "nicht verfügbar"
    d = {"wert": w, "einheit": einheit, "quelle": quelle, "stand": stand, "zeitraum": zeitraum,
         "abgerufen": abgerufen}
    if w is None:
        d["grund"] = grund
    d.update({k: v for k, v in extra.items() if v is not None})
    return d


def fund_reihe(roh, typ):
    """fundamentals-timeseries -> [(asOfDate, währung, wert)] nach Datum sortiert."""
    for r in ((roh or {}).get("timeseries") or {}).get("result") or []:
        t = ((r.get("meta") or {}).get("type") or [None])[0]
        if t != typ:
            continue
        out = []
        for x in r.get(typ) or []:
            try:
                out.append((x["asOfDate"], x.get("currencyCode"), float(x["reportedValue"]["raw"])))
            except (KeyError, TypeError, ValueError):
                continue
        return sorted(out)
    return []


def erste_reihe(roh, typen):
    for t in typen:
        r = fund_reihe(roh, t)
        if r:
            return r, t
    return [], None


def wert_am(reihe, datum, toleranz_tage=45):
    """Wert der Reihe mit Stichtag ±toleranz um `datum` (ISO) oder None."""
    ziel = dt.date.fromisoformat(datum)
    best = None
    for d, w_, v in reihe:
        abst = abs((dt.date.fromisoformat(d) - ziel).days)
        if abst <= toleranz_tage and (best is None or abst < best[0]):
            best = (abst, d, w_, v)
    return best[1:] if best else None


def wachstum_pa(reihe, jahre=3):
    """Jährliches Wachstum vom Wert vor `jahre` Geschäftsjahren bis zum letzten. (wert, von, bis) oder
    (None, grund)."""
    if not reihe:
        return None, "keine Werte"
    d1, _, v1 = reihe[-1]
    ziel = (dt.date.fromisoformat(d1) - dt.timedelta(days=round(365.25 * jahre))).isoformat()
    alt = wert_am(reihe, ziel)
    if alt is None:
        return None, f"kein Wert für das Geschäftsjahr {jahre} Jahre vor {d1}"
    d0, _, v0 = alt
    if v0 <= 0 or v1 <= 0:
        return None, "Ausgangs- oder Endwert ≤ 0 – Wachstumsrate nicht sinnvoll"
    return ((v1 / v0) ** (1 / jahre) - 1, d0, d1), None


def in_eur(tage, preise, waehrung, fx=None):
    """Kurse in Euro. fx: (tage, werte) = Einheiten der Währung je 1 EUR (Yahoo EUR<W>=X).
    Unter-Einheiten (GBp …) werden umgerechnet; Amerika-Währungen mit Abendkurs (daten.devisen_abend)."""
    faktor = 1.0
    if waehrung in UNTER_EINHEIT:
        waehrung, faktor = UNTER_EINHEIT[waehrung]
    preise = np.asarray(preise, dtype=float) * faktor
    if waehrung == "EUR":
        return tage, preise
    if fx is None:
        return None, None
    ft, fw = fx
    if waehrung in AMERIKA_WAEHRUNG:
        fw = daten.devisen_abend(ft, fw)
    kurs = daten.kurs_am(ft, fw, tage)
    ok = np.isfinite(kurs) & (kurs > 0)
    return tage[ok], preise[ok] / kurs[ok]


def kurs_kennzahlen(tage, preise, jahre_risiko=5):
    """Bereiche 5 + 6 aus Tageskursen (in EUR). Definitionen wie risiko.py:
    Schwankung = Std.-Abw. der Tagesrenditen (ddof=1) × √(Handelstage/Jahr); größter Absturz = risiko.max_drawdown.
    Kurs 1 J./5 J. = Veränderung zum letzten Kurs am oder vor dem Stichtag (risiko.kurs_vor)."""
    out = {"ende": str(tage[-1]) if len(tage) else None}
    if len(tage) < 30:
        return {**out, "grund": f"zu wenige Kurse ({len(tage)})"}
    span = int((tage[-1] - tage[0]).astype(int))
    p1 = risiko.kurs_vor(tage, preise, 365) if span >= 365 else None
    out["kurs_1j"] = preise[-1] / p1 - 1 if p1 else None
    tage5 = int(round(365.25 * 5))
    p5 = risiko.kurs_vor(tage, preise, tage5) if span >= tage5 - 7 else None
    out["kurs_5j"] = preise[-1] / p5 - 1 if p5 else None
    out["kurs_5j_pa"] = (preise[-1] / p5) ** (1 / 5) - 1 if p5 else None
    m = tage >= tage[-1] - np.timedelta64(int(365.25 * jahre_risiko), "D")
    t, p = tage[m], preise[m]
    j = risiko.jahre(t)
    if len(p) < 60 or j < 0.9:
        out["grund_risiko"] = "weniger als 1 Jahr Kurse"
        return out
    r = risiko.tagesrenditen(p)
    out["schwankung"] = float(np.std(r, ddof=1) * np.sqrt(risiko.perioden_pro_jahr(t)))
    mdd, hoch, tief, _ = risiko.max_drawdown(t, p)
    out.update({"max_absturz": mdd, "absturz_hoch": hoch, "absturz_tief": tief,
                "risiko_von": str(t[0]), "risiko_jahre": round(j, 2), "risiko_voll": j >= 0.9 * jahre_risiko})
    return out


def dividendenrendite(dividenden, letzter_schluss, tage=365):
    """Summe der Dividenden der letzten `tage` Tage bis zum letzten Kurstag / letzter Schlusskurs
    (beides in der Handelswährung laut Yahoo). (rendite, summe, anzahl)."""
    if not letzter_schluss or not letzter_schluss[1]:
        return None, None, 0
    ende = dt.date.fromisoformat(letzter_schluss[0])
    start = ende - dt.timedelta(days=tage)
    teil = [b for d, b in dividenden or [] if start < dt.date.fromisoformat(d) <= ende]
    s = float(sum(teil))
    return s / letzter_schluss[1], s, len(teil)


def kgv(marktkap_usd, gewinn_ttm, usd_je_einheit):
    """KGV = Börsenwert / Jahresgewinn (letzte 12 Monate), beides in USD. (wert, grund)."""
    if marktkap_usd is None or gewinn_ttm is None:
        return None, "Börsenwert oder Gewinn fehlt"
    if usd_je_einheit is None:
        return None, "Wechselkurs fehlt"
    g = gewinn_ttm * usd_je_einheit
    if g <= 0:
        return None, "Verlust in den letzten 12 Monaten – KGV nicht sinnvoll"
    return marktkap_usd / g, None


# ---------------------------------------------------------------- F2: SEC (nur US-Firmen, Gegenprobe)

SEC_UMSATZ = ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
              "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet",
              "RevenuesNetOfInterestExpense"]
SEC_GEWINN = ["NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersBasic", "ProfitLoss"]


def sec_auswerten(facts):
    """companyfacts -> {"umsatz": [(ende, wert)], "gewinn": [...]} nur Jahreswerte aus 10-K (Dauer ~1 Jahr).
    Umsatz: je Geschäftsjahr der größte Wert der Umsatz-Tags (Revenues ist meist die Summe)."""
    gaap = ((facts or {}).get("facts") or {}).get("us-gaap") or {}

    def jahreswerte(tag):
        out = {}
        for e in ((gaap.get(tag) or {}).get("units") or {}).get("USD") or []:
            if not str(e.get("form", "")).startswith("10-K") or not e.get("start") or not e.get("end"):
                continue
            try:
                dauer = (dt.date.fromisoformat(e["end"]) - dt.date.fromisoformat(e["start"])).days
            except ValueError:
                continue
            if 350 <= dauer <= 380:
                alt = out.get(e["end"])
                if alt is None or str(e.get("filed", "")) >= alt[1]:     # neueste Einreichung gilt
                    out[e["end"]] = (float(e["val"]), str(e.get("filed", "")))
        return {k: v[0] for k, v in out.items()}
    umsatz = {}
    for tag in SEC_UMSATZ:
        for ende, v in jahreswerte(tag).items():
            umsatz[ende] = max(umsatz.get(ende, v), v)
    gewinn = {}
    for tag in SEC_GEWINN:
        for ende, v in jahreswerte(tag).items():
            gewinn.setdefault(ende, v)
    return {"umsatz": sorted(umsatz.items()), "gewinn": sorted(gewinn.items()),
            "name": (facts or {}).get("entityName")}


def lade_sec(cik, offline=False):
    cik10 = str(cik).zfill(10)

    def holen():
        url = SEC_FACTS.format(cik=cik10)
        return sec_auswerten(_hole_sec(url)), url
    d, info, abgerufen, url = speicher("sec", cik10, holen, offline)
    return d, info, abgerufen, url


def cik_suchen(ticker, offline=False):
    def holen():
        url = SEC_SUCHE.format(q=urllib.parse.quote(ticker))
        roh = _hole_sec(url)
        for h in ((roh.get("hits") or {}).get("hits") or []):
            tick = [x.strip().upper() for x in str((h.get("_source") or {}).get("tickers", "")).split(",")]
            if ticker.upper() in tick:
                return {"cik": str(h.get("_id")).zfill(10)}, url
        return {"fehler": "kein exakter Treffer"}, url
    d, _, _, _ = speicher("secsuche", ticker, holen, offline)
    return (d or {}).get("cik")


# ---------------------------------------------------------------- F2: Laden je Firma

FUND_TYPEN = ["annualTotalRevenue", "annualOperatingRevenue", "annualNetIncomeCommonStockholders",
              "annualNetIncome", "trailingNetIncomeCommonStockholders", "trailingNetIncome",
              "quarterlyTotalDebt", "annualTotalDebt", "quarterlyCashCashEquivalentsAndShortTermInvestments",
              "annualCashCashEquivalentsAndShortTermInvestments", "quarterlyCashAndCashEquivalents",
              "annualCashAndCashEquivalents", "quarterlyStockholdersEquity", "annualStockholdersEquity"]


def lade_fund(ticker, offline=False):
    def holen():
        bis = int(time.time())
        von = bis - int(6 * 365.25 * 86400)
        url = YAHOO_FUND.format(t=urllib.parse.quote(ticker), typen=",".join(FUND_TYPEN), von=von, bis=bis)
        roh = _hole_json(url)
        # nur die gefüllten Reihen speichern
        res = [r for r in ((roh.get("timeseries") or {}).get("result") or [])
               if r.get(((r.get("meta") or {}).get("type") or [""])[0])]
        if not res:
            return {"fehler": "keine Bilanzzahlen bei Yahoo"}, url
        return {"timeseries": {"result": res}}, url
    d, info, abgerufen, url = speicher("fund", ticker, holen, offline)
    return d, info, abgerufen


def lade_fx(waehrungen, offline=False):
    """Währung -> (tage, werte) = Einheiten je 1 EUR (Yahoo EUR<W>=X), geprüft wie daten.py (Klasse devisen)."""
    einst = daten.pruef_einstellungen()
    fx, fehler = {}, {}
    for w in sorted(waehrungen):
        if w in ("EUR", None):
            continue
        t = f"EUR{w}=X"
        c, info, _ = lade_chart(t, offline, teil="fx")
        if not c or c.get("fehler") or not c.get("daten"):
            fehler[w] = (c or {}).get("fehler") or info
            continue
        tage = np.array([d for d, _ in c["daten"]], dtype="datetime64[D]")
        werte = np.array([p for _, p in c["daten"]], dtype=float)
        tage, werte, _ = daten.pruefe_reihe(t, tage, werte, "devisen", einst)
        fx[w] = (tage, werte)
    return fx, fehler


def _basis_waehrung(w):
    return UNTER_EINHEIT.get(w, (w, 1.0))[0]


def je_eur(fx, w):
    """Letzter Kurs: Einheiten von w je 1 EUR (EUR -> 1)."""
    if w == "EUR":
        return 1.0, None
    r = fx.get(w)
    if r is None:
        return None, None
    return float(r[1][-1]), str(r[0][-1])


JAHRESWERT_MAX_TAGE = 640      # Geschäftsjahres-Zahl älter als ~21 Monate -> veraltet (null)
STICHTAG_MAX_TAGE = 460        # Bilanz-Stichtag älter als ~15 Monate -> veraltet (null)
ABWEICHUNG_HINWEIS = 0.10      # Quellen weichen mehr als 10 % ab -> Hinweis


def jahreswert(y_reihe, y_quelle, y_abg, s_reihe, s_quelle, s_abg, bezug, grund_leer):
    """Jahreszahl (Umsatz/Gewinn) aus Yahoo und SEC. SEC (amtlich) gilt, wenn sie mindestens so aktuell ist;
    die andere Quelle wird Gegenprobe. Rückgabe (wert, reihe, quelle, abgerufen) – reihe für das Wachstum."""
    if s_reihe and (not y_reihe or s_reihe[-1][0] >= y_reihe[-1][0]):
        reihe, quelle, abg, andere, q_andere = s_reihe, s_quelle, s_abg, y_reihe, y_quelle
    elif y_reihe:
        reihe, quelle, abg, andere, q_andere = y_reihe, y_quelle, y_abg, s_reihe, s_quelle
    else:
        return wert(None, None, y_quelle, grund=grund_leer + (" und SEC" if s_quelle and s_abg else ""),
                    abgerufen=y_abg), [], y_quelle, y_abg
    d, w_, v = reihe[-1]
    alter = _tage_alt(d, bezug)
    if alter is not None and alter > JAHRESWERT_MAX_TAGE:
        return wert(None, w_, quelle, grund=f"letzte Zahl vom Geschäftsjahr bis {d} – veraltet", abgerufen=abg), \
            [], quelle, abg
    out = wert(v, w_, quelle, d, f"Geschäftsjahr bis {d}", abgerufen=abg)
    g = wert_am(andere, d, 20) if andere else None
    if g and g[1] == w_ and g[2]:
        abw = v / g[2] - 1
        out["gegenprobe"] = {"quelle": q_andere, "wert": g[2], "stand": g[0], "abweichung": abw}
        if abs(abw) > ABWEICHUNG_HINWEIS:
            out["hinweis"] = (f"Quellen weichen um {abw:+.0%} ab – vermutlich andere Abgrenzung "
                              "(z. B. brutto/netto); Wert der vorrangigen Quelle")
    return out, reihe, quelle, abg


def firma_zahlen(f, chart, fund, fx, sec=None, abg=None):
    """Bereiche 1–8 einer Firma. f: Eintrag aus liste.json; chart: lade_chart-Eintrag; fund: Yahoo-
    fundamentals (oder None/fehler); fx: lade_fx; sec: sec_auswerten-Ergebnis oder None; abg: dict
    mit Abrufdaten je Quelle."""
    abg = abg or {}
    t = f["ticker_yahoo"]
    b = {}
    q_fund = f"{Q_YAHOO_FUND} ({abg.get('fund_ticker') or t})"
    fund_ok = isinstance(fund, dict) and not fund.get("fehler")
    fund_grund = (fund or {}).get("fehler") if isinstance(fund, dict) else "keine Bilanzzahlen geladen"
    eur_usd, _ = je_eur(fx, "USD")

    # 1 Börsenwert
    mk = f.get("marktkap_usd")
    b["1"] = {"name": "Börsenwert", "werte": {
        "boersenwert_usd": wert(mk, "USD", f"{RANG_NAME}", f.get("marktkap_datum"), "Stichtag",
                                abgerufen=f.get("marktkap_datum")),
        "boersenwert_eur": wert(mk / eur_usd if (mk and eur_usd) else None, "EUR",
                                f"{RANG_NAME}; umgerechnet mit {Q_YAHOO_CHART} EURUSD=X",
                                f.get("marktkap_datum"), "Stichtag", grund=None if eur_usd else "Wechselkurs fehlt",
                                abgerufen=f.get("marktkap_datum")),
    }}

    def mit_eur(v, waehr):
        if v.get("wert") is None or not waehr:
            return v
        k, st = je_eur(fx, waehr)
        if k:
            v["wert_eur"] = v["wert"] / k
            v["eur_kurs"] = f"{k:.6g} {waehr} je EUR ({st})"
        return v

    # 2 Umsatz + Wachstum, 3 Gewinn + Marge
    # US-Firmen: amtliche 10-K-Zahlen (SEC) zuerst, Yahoo als Gegenprobe – Yahoo "OperatingRevenue" ist bei
    # manchen Firmen brutto (z. B. inkl. Verbrauchsteuern), siehe docs/plausibilitaet_firmen.md.
    q_sec = f"{Q_SEC}, CIK {f.get('cik')}"
    sec_u = [(d, "USD", v) for d, v in (sec or {}).get("umsatz") or []]
    sec_g = [(d, "USD", v) for d, v in (sec or {}).get("gewinn") or []]
    y_u, y_u_typ = erste_reihe(fund, ["annualTotalRevenue", "annualOperatingRevenue"]) if fund_ok else ([], None)
    y_g, y_g_typ = erste_reihe(fund, ["annualNetIncomeCommonStockholders", "annualNetIncome"]) if fund_ok \
        else ([], None)
    bezug = dt.date.fromisoformat(f.get("marktkap_datum") or heute().isoformat())
    umsatz, u_reihe, u_quelle, u_abg = jahreswert(y_u, f"{q_fund}: {y_u_typ}", abg.get("fund"), sec_u, q_sec,
                                                  abg.get("sec"), bezug,
                                                  fund_grund if not fund_ok else "kein Umsatz bei Yahoo")
    gewinn, _, _, _ = jahreswert(y_g, f"{q_fund}: {y_g_typ}", abg.get("fund"), sec_g, q_sec, abg.get("sec"),
                                 bezug, fund_grund if not fund_ok else "kein Jahresgewinn bei Yahoo")
    mit_eur(umsatz, umsatz.get("einheit"))
    mit_eur(gewinn, gewinn.get("einheit"))
    if u_reihe and umsatz.get("wert") is not None:
        wa, grund = wachstum_pa(u_reihe, 3)
        wachstum = wert(wa[0] if wa else None, "Anteil pro Jahr (0,05 = 5 %)", u_quelle,
                        wa[2] if wa else None, f"Geschäftsjahr bis {wa[1]} -> bis {wa[2]} (3 Jahre)" if wa else None,
                        grund=grund, abgerufen=u_abg)
    else:
        wachstum = wert(None, "Anteil pro Jahr", umsatz["quelle"], grund="kein aktueller Umsatz",
                        abgerufen=umsatz.get("abgerufen"))
    b["2"] = {"name": "Umsatz + Wachstum (3 Jahre)", "werte": {"umsatz": umsatz, "umsatz_wachstum_3j_pa": wachstum}}

    if gewinn.get("wert") is not None and umsatz.get("wert"):
        gleich = wert_am([(umsatz["stand"], None, 0)], gewinn["stand"], 20) is not None \
            and gewinn.get("einheit") == umsatz.get("einheit")
        if gleich:
            marge = wert(gewinn["wert"] / umsatz["wert"], "Anteil (0,1 = 10 %)",
                         f"Gewinn ({gewinn['quelle']}) / Umsatz ({umsatz['quelle']})", gewinn["stand"],
                         gewinn["zeitraum"], abgerufen=gewinn.get("abgerufen"))
        else:
            marge = wert(None, "Anteil", gewinn["quelle"], grund="Gewinn und Umsatz aus verschiedenen Jahren",
                         abgerufen=gewinn.get("abgerufen"))
    else:
        marge = wert(None, "Anteil", gewinn["quelle"], grund="Gewinn oder Umsatz fehlt",
                     abgerufen=gewinn.get("abgerufen"))
    if f.get("branche") == "Financials" and marge.get("wert") is not None:
        marge["hinweis"] = "Bank/Versicherung: Umsatz-Begriff anders als bei Industriefirmen"
    b["3"] = {"name": "Gewinn + Marge", "werte": {"gewinn": gewinn, "marge": marge}}

    # 4 Schulden
    schuld_r = sorted(fund_reihe(fund, "quarterlyTotalDebt") + fund_reihe(fund, "annualTotalDebt")) \
        if fund_ok else []
    if schuld_r and (_tage_alt(schuld_r[-1][0], bezug) or 0) > STICHTAG_MAX_TAGE:
        grund_alt = f"letzte Schuldenzahl vom {schuld_r[-1][0]} – veraltet"
        schuld_r = []
    else:
        grund_alt = None
    if schuld_r:
        d, w_, v = schuld_r[-1]
        schulden = mit_eur(wert(v, w_, f"{q_fund}: TotalDebt", d, f"Stichtag {d}", abgerufen=abg.get("fund")), w_)
        kasse = None
        for typen in (["quarterlyCashCashEquivalentsAndShortTermInvestments",
                       "annualCashCashEquivalentsAndShortTermInvestments"],
                      ["quarterlyCashAndCashEquivalents", "annualCashAndCashEquivalents"]):
            r = sorted(sum((fund_reihe(fund, x) for x in typen), []))
            kasse = wert_am(r, d, 5)
            if kasse:
                kasse = (kasse, "Kasse + kurzfristige Anlagen" if "ShortTerm" in typen[0] else "Kasse")
                break
        if kasse:
            (kd, kw, kv), kname = kasse
            netto = mit_eur(wert(v - kv, w_, f"{q_fund}: TotalDebt − {kname}", d, f"Stichtag {d}",
                                 abgerufen=abg.get("fund")), w_)
        else:
            netto = wert(None, w_, q_fund, grund=f"keine Kasse zum Stichtag {d}", abgerufen=abg.get("fund"))
        ek_r = sorted(fund_reihe(fund, "quarterlyStockholdersEquity") + fund_reihe(fund, "annualStockholdersEquity"))
        ek = wert_am(ek_r, d, 5)
        if ek and ek[2] > 0:
            vg = wert(v / ek[2], "Faktor (Schulden / Eigenkapital)", f"{q_fund}: TotalDebt / StockholdersEquity",
                      d, f"Stichtag {d}", abgerufen=abg.get("fund"))
        else:
            vg = wert(None, "Faktor", q_fund, grund="Eigenkapital ≤ 0" if ek else f"kein Eigenkapital zum Stichtag {d}",
                      abgerufen=abg.get("fund"))
        if f.get("branche") == "Financials":
            for v_ in (schulden, netto, vg):
                v_["hinweis"] = "Bank/Versicherung: Schulden gehören zum Geschäft, Vergleich mit Industrie nur bedingt"
    else:
        grund = fund_grund if not fund_ok else (grund_alt or "keine Schuldenzahl bei Yahoo")
        schulden = wert(None, None, q_fund, grund=grund, abgerufen=abg.get("fund"))
        netto = wert(None, None, q_fund, grund=grund, abgerufen=abg.get("fund"))
        vg = wert(None, "Faktor", q_fund, grund=grund, abgerufen=abg.get("fund"))
    b["4"] = {"name": "Schulden", "werte": {"schulden_gesamt": schulden, "netto_schulden": netto,
                                             "verschuldungsgrad": vg}}

    # 5 + 6 Kurse in EUR
    q_chart = f"{Q_YAHOO_CHART} ({t}, adjclose inkl. Dividenden, in EUR)"
    kk = None
    w_handel = chart.get("waehrung") if chart else None
    if chart and chart.get("daten"):
        tage = np.array([d for d, _ in chart["daten"]], dtype="datetime64[D]")
        preise = np.array([p for _, p in chart["daten"]], dtype=float)
        fx_r = fx.get(_basis_waehrung(w_handel))
        te, pe = in_eur(tage, preise, w_handel, fx_r)
        if te is not None and len(te):
            kk = kurs_kennzahlen(te, pe)
    a_ch = abg.get("chart")
    if kk is None:
        grund = "keine Kurse" if not (chart and chart.get("daten")) else f"Wechselkurs EUR/{w_handel} fehlt"
        leer = lambda e: wert(None, e, q_chart, grund=grund, abgerufen=a_ch)  # noqa: E731
        b["5"] = {"name": "Kurs-Entwicklung (EUR)", "werte": {"kurs_1j_eur": leer("Anteil"),
                                                              "kurs_5j_eur": leer("Anteil"),
                                                              "kurs_5j_eur_pa": leer("Anteil pro Jahr")}}
        b["6"] = {"name": "Schwankung + größter Absturz", "werte": {"schwankung_5j": leer("Anteil pro Jahr"),
                                                                     "max_absturz_5j": leer("Anteil")}}
    else:
        e = kk["ende"]
        b["5"] = {"name": "Kurs-Entwicklung (EUR)", "werte": {
            "kurs_1j_eur": wert(kk.get("kurs_1j"), "Anteil (0,1 = +10 %)", q_chart, e, "1 Jahr bis " + e,
                                grund=None if kk.get("kurs_1j") is not None else "weniger als 1 Jahr Kurse",
                                abgerufen=a_ch),
            "kurs_5j_eur": wert(kk.get("kurs_5j"), "Anteil (1,0 = +100 %)", q_chart, e, "5 Jahre bis " + e,
                                grund=None if kk.get("kurs_5j") is not None else "weniger als 5 Jahre Kurse",
                                abgerufen=a_ch),
            "kurs_5j_eur_pa": wert(kk.get("kurs_5j_pa"), "Anteil pro Jahr", q_chart, e, "5 Jahre bis " + e,
                                   grund=None if kk.get("kurs_5j_pa") is not None else "weniger als 5 Jahre Kurse",
                                   abgerufen=a_ch)}}
        zr = f"{kk.get('risiko_von')} bis {e}" if kk.get("schwankung") is not None else None
        kurz = None if kk.get("risiko_voll", True) else f"nur {kk.get('risiko_jahre')} Jahre Kurse (kürzer als 5)"
        b["6"] = {"name": "Schwankung + größter Absturz", "werte": {
            "schwankung_5j": wert(kk.get("schwankung"), "Anteil pro Jahr (0,2 = 20 %)",
                                  q_chart + "; Formel wie risiko.py", e, zr, grund=kk.get("grund_risiko") or kk.get("grund"),
                                  abgerufen=a_ch, hinweis=kurz),
            "max_absturz_5j": wert(kk.get("max_absturz"), "Anteil (−0,3 = −30 %)", q_chart + "; risiko.max_drawdown",
                                   e, zr, grund=kk.get("grund_risiko") or kk.get("grund"), abgerufen=a_ch, hinweis=kurz,
                                   hoch=kk.get("absturz_hoch"), tief=kk.get("absturz_tief"))}}

    # 7 Dividendenrendite
    q_div = f"{Q_YAHOO_CHART} ({t}, Dividenden-Ereignisse / letzter Schlusskurs, Handelswährung)"
    if chart and chart.get("letzter_schluss"):
        r, s, n = dividendenrendite(chart.get("dividenden"), chart["letzter_schluss"])
        st = chart["letzter_schluss"][0]
        hinweis = None if n else "keine Dividende in den letzten 12 Monaten laut Yahoo"
        if r is not None and r > 0.25:
            dv = wert(None, "Anteil", q_div, st, grund=f"unplausibel hoch ({r:.0%}) – Einheit/Sonderdividende prüfen",
                      abgerufen=a_ch)
        else:
            dv = wert(r, "Anteil (0,03 = 3 %)", q_div, st, f"12 Monate bis {st}", abgerufen=a_ch,
                      hinweis=hinweis, dividenden_summe=s, anzahl_zahlungen=n,
                      waehrung=w_handel)
    else:
        dv = wert(None, "Anteil", q_div, grund="kein Schlusskurs", abgerufen=a_ch)
    b["7"] = {"name": "Dividendenrendite", "werte": {"dividendenrendite": dv}}

    # 8 KGV
    ttm_r, ttm_typ = erste_reihe(fund, ["trailingNetIncomeCommonStockholders", "trailingNetIncome"]) \
        if fund_ok else ([], None)
    q_kgv = f"Börsenwert ({RANG_NAME}) / Gewinn 12 Monate ({q_fund}: {ttm_typ})"
    if ttm_r:
        d, w_, v = ttm_r[-1]
        alter = _tage_alt(d, dt.date.fromisoformat(f.get("marktkap_datum") or heute().isoformat()))
        k_w, _ = je_eur(fx, w_) if w_ else (None, None)
        usd_je = (eur_usd / k_w) if (eur_usd and k_w) else None
        if alter is not None and alter > 460:
            kg = wert(None, "Faktor", q_kgv, grund=f"Gewinn-Zahl veraltet (Stichtag {d})", abgerufen=abg.get("fund"))
        else:
            k, grund = kgv(mk, v, usd_je)
            kg = wert(k, "Faktor (Börsenwert / Jahresgewinn)", q_kgv, f.get("marktkap_datum"),
                      f"Gewinn 12 Monate bis {d}", grund=grund, abgerufen=abg.get("fund"))
    else:
        kg = wert(None, "Faktor", q_kgv, grund=fund_grund if not fund_ok else "kein 12-Monats-Gewinn bei Yahoo",
                  abgerufen=abg.get("fund"))
    b["8"] = {"name": "Bewertung (KGV)", "werte": {"kgv": kg}}
    return b


BEREICH_HAUPT = {"1": ["boersenwert_usd"], "2": ["umsatz", "umsatz_wachstum_3j_pa"], "3": ["gewinn", "marge"],
                 "4": ["schulden_gesamt", "verschuldungsgrad"], "5": ["kurs_1j_eur", "kurs_5j_eur"],
                 "6": ["schwankung_5j", "max_absturz_5j"], "7": ["dividendenrendite"], "8": ["kgv"]}


def abdeckung(firmen):
    """Je Bereich: Firmen mit allen Hauptwerten; je Wert: Firmen mit Wert."""
    n = len(firmen)
    ber, werte = {}, {}
    for nr, keys in BEREICH_HAUPT.items():
        ber[nr] = {"voll": 0, "von": n}
    for f in firmen.values():
        for nr, teil in f["bereiche"].items():
            for k, v in teil["werte"].items():
                werte.setdefault(k, 0)
                if v.get("wert") is not None:
                    werte[k] += 1
            if all(teil["werte"].get(k, {}).get("wert") is not None for k in BEREICH_HAUPT.get(nr, [])):
                ber[nr]["voll"] += 1
    return {"bereiche": ber, "werte": {k: {"mit_wert": v, "von": n} for k, v in werte.items()}}


def zahlen_laden(offline=False, melde=print):
    """F2: Bereiche 1–8 je Firma aus liste.json -> firmen/zahlen.json."""
    if offline:
        daten.setze_offline(True)
    liste = lies_json(LISTE_DATEI)
    if not liste or not liste.get("firmen"):
        raise SystemExit("FEHLER: firmen/liste.json fehlt – erst `python firmen.py liste`.")
    firmen = liste["firmen"]
    melde(f"Zahlen für {len(firmen)} Firmen laden{' (offline, nur Speicher)' if offline else ''} …")
    charts, funds, secs, abg = {}, {}, {}, {}
    sec_hinweis = None
    for i, f in enumerate(firmen, 1):
        t = f["ticker_yahoo"]
        c, info_c, a_c = lade_chart(t, offline)
        fu, info_f, a_f = lade_fund(t, offline)
        fund_ticker = t
        if (not fu or fu.get("fehler")) and f.get("symbol_quelle") and f["symbol_quelle"] != t:
            fu2, info2, a2 = lade_fund(f["symbol_quelle"], offline)
            if fu2 and not fu2.get("fehler"):
                fu, info_f, a_f, fund_ticker = fu2, info2, a2, f["symbol_quelle"]
        charts[t], funds[t] = c, fu
        abg[t] = {"chart": a_c, "fund": a_f, "fund_ticker": fund_ticker}
        if f.get("land") == "US" and sec_hinweis is None:
            cik = f.get("cik") or cik_suchen(f["symbol_quelle"], offline)
            if cik:
                s, info_s, a_s, _ = lade_sec(cik, offline)
                if isinstance(s, dict) and s.get("fehler"):
                    if "Kontakt" in s["fehler"] or "HTTP 403" in s["fehler"]:
                        sec_hinweis = f"SEC übersprungen: {s['fehler']}"
                    s = None
                f["cik"] = str(cik).zfill(10)
                secs[t] = s
                abg[t]["sec"] = a_s
        if i % 10 == 0:
            melde(f"   … {i}/{len(firmen)}")
    waehrungen = {"USD"}
    for t, c in charts.items():
        if c and c.get("waehrung"):
            waehrungen.add(_basis_waehrung(c["waehrung"]))
    for fu in funds.values():
        if isinstance(fu, dict) and not fu.get("fehler"):
            for r in fu["timeseries"]["result"]:
                typ = r["meta"]["type"][0]
                for x in r.get(typ) or []:
                    if x and x.get("currencyCode"):
                        waehrungen.add(x["currencyCode"])
    fx, fx_fehler = lade_fx(waehrungen, offline)
    if fx_fehler:
        melde(f"   ! Wechselkurse fehlen: {fx_fehler}")
    ergebnis = {}
    for f in firmen:
        t = f["ticker_yahoo"]
        c = charts.get(t)
        c = c if (c and not c.get("fehler")) else None
        ergebnis[t] = {"name": f["name"], "isin": f.get("isin"), "land": f.get("land"), "region": f.get("region"),
                       "branche": f.get("branche"), "waehrung_kurs": (c or {}).get("waehrung"),
                       "bereiche": firma_zahlen(f, c, funds.get(t), fx, secs.get(t), abg.get(t))}
    ab = abdeckung(ergebnis)
    erg = {
        "stand": heute().isoformat(),
        "hinweis": "Analyse, keine Anlageberatung. Fehlende Zahlen sind null mit Grund – nichts geschätzt.",
        "liste_stand": liste.get("stand"),
        "quellen": {
            "boersenwert": RANG_NAME + " – " + RANG_URL,
            "kurse_dividenden": Q_YAHOO_CHART + " – " + YAHOO_CHART.split("?")[0],
            "bilanz": Q_YAHOO_FUND + " – " + YAHOO_FUND.split("?")[0],
            "gegenprobe_us": Q_SEC + " – " + SEC_FACTS.split("CIK")[0] + (f" ({sec_hinweis})" if sec_hinweis else ""),
            "wechselkurse": Q_YAHOO_CHART + " EUR<Währung>=X (Devisen geprüft wie daten.py)",
        },
        "definitionen": {
            "umsatz_wachstum_3j_pa": "(Umsatz letztes GJ / Umsatz GJ drei Jahre davor)^(1/3) − 1",
            "gewinn": "Jahresgewinn der Muttergesellschaft (SEC: NetIncomeLoss; Yahoo: NetIncomeCommonStockholders, sonst NetIncome)",
            "umsatz": "US-Firmen: SEC 10-K (größter Umsatz-Tag des Geschäftsjahres), sonst Yahoo TotalRevenue/OperatingRevenue",
            "marge": "Jahresgewinn / Umsatz, gleiches Geschäftsjahr",
            "netto_schulden": "Finanzschulden (TotalDebt) − Kasse und kurzfristige Anlagen, gleicher Stichtag",
            "verschuldungsgrad": "Finanzschulden / Eigenkapital, gleicher Stichtag",
            "kurs_1j_eur / kurs_5j_eur": "Veränderung der bereinigten Kurse (inkl. Dividenden) in EUR",
            "schwankung_5j": "wie risiko.py: Std.-Abw. Tagesrenditen × √(Handelstage pro Jahr), letzte 5 Jahre, EUR",
            "max_absturz_5j": "wie risiko.py (max_drawdown), letzte 5 Jahre, EUR",
            "dividendenrendite": "Dividenden der letzten 12 Monate / letzter Schlusskurs (Yahoo, Handelswährung)",
            "kgv": "Börsenwert (USD, Rangliste) / Gewinn der letzten 12 Monate (in USD umgerechnet)",
        },
        "wechselkurse_fehlen": fx_fehler,
        "abdeckung": ab,
        "firmen": ergebnis,
    }
    schreib_json(ZAHLEN_DATEI, erg)
    melde(f"Zahlen -> {os.path.relpath(ZAHLEN_DATEI, ORDNER)}")
    for nr, a in ab["bereiche"].items():
        melde(f"   Bereich {nr}: {a['voll']}/{a['von']}")
    if sec_hinweis:
        melde("   ! " + sec_hinweis)
    return erg


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    offline = "--offline" in argv
    teile = [a for a in argv if not a.startswith("--")] or ["liste", "zahlen"]
    if "liste" in teile:
        liste_bauen(offline)
    if "zahlen" in teile:
        zahlen_laden(offline)


if __name__ == "__main__":
    main()
