"""Länder-Radar Europa: amtliche Zahlen + KI-Recherche für 30 Länder -> ausgabe/laender.html

Aufruf (im Ordner risikowerk):
    python laender.py            Zahlen holen (Speicher 7 Tage), Seite bauen
    python laender.py --neu      Zahlen sofort neu laden (Speicher ignorieren)
    python laender.py --offline  nur gespeicherte Zahlen benutzen (kein Internet)
    python laender.py --karte    Kartengeometrie neu bauen (lädt Natural Earth, ~3 MB)

Quellen (alle ohne Schlüssel): Eurostat (JSON-stat), ONS (Großbritannien), IMF DataMapper,
Weltbank, UNDP (HDI), Natural Earth (Karte, gemeinfrei). Jede Zahl trägt Wert, Zeitraum und Quelle.
Fehlt eine Zahl, bleibt sie leer und der Grund steht dabei – es wird nie etwas erfunden.
Die KI-Recherche liegt in recherche/laender/{ISO2}.json (von Agenten geschrieben); für die
Karten-Farben zählt sie nur, wenn ein Skeptiker sie geprüft hat.
"""

import concurrent.futures as cf
import csv
import datetime as dt
import html
import io
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.request

import daten
from daten import lies_json, schreib_json

ORDNER = daten.ORDNER
LAENDER_ORDNER = os.path.join(ORDNER, "laender")
CACHE_L = os.path.join(daten.CACHE, "laender")
RECHERCHE_L = os.path.join(daten.RECHERCHE, "laender")
KARTE_DATEI = os.path.join(LAENDER_ORDNER, "karte.json")
STATISTIK_DATEI = os.path.join(LAENDER_ORDNER, "statistik.json")
HTML_DATEI = os.path.join(daten.AUSGABE, "laender.html")
CACHE_TAGE = 7
RECHERCHE_ALT_TAGE = 60          # ältere KI-Recherche bekommt den Hinweis "veraltet"

# ISO2 (intern), deutscher Name, Eurostat-Code, ISO3
LAENDER = [
    ("AT", "Österreich", "AT", "AUT"), ("BE", "Belgien", "BE", "BEL"), ("BG", "Bulgarien", "BG", "BGR"),
    ("HR", "Kroatien", "HR", "HRV"), ("CY", "Zypern", "CY", "CYP"), ("CZ", "Tschechien", "CZ", "CZE"),
    ("DK", "Dänemark", "DK", "DNK"), ("EE", "Estland", "EE", "EST"), ("FI", "Finnland", "FI", "FIN"),
    ("FR", "Frankreich", "FR", "FRA"), ("DE", "Deutschland", "DE", "DEU"), ("GR", "Griechenland", "EL", "GRC"),
    ("HU", "Ungarn", "HU", "HUN"), ("IE", "Irland", "IE", "IRL"), ("IT", "Italien", "IT", "ITA"),
    ("LV", "Lettland", "LV", "LVA"), ("LT", "Litauen", "LT", "LTU"), ("LU", "Luxemburg", "LU", "LUX"),
    ("MT", "Malta", "MT", "MLT"), ("NL", "Niederlande", "NL", "NLD"), ("PL", "Polen", "PL", "POL"),
    ("PT", "Portugal", "PT", "PRT"), ("RO", "Rumänien", "RO", "ROU"), ("SK", "Slowakei", "SK", "SVK"),
    ("SI", "Slowenien", "SI", "SVN"), ("ES", "Spanien", "ES", "ESP"), ("SE", "Schweden", "SE", "SWE"),
    ("GB", "Vereinigtes Königreich", "UK", "GBR"), ("CH", "Schweiz", "CH", "CHE"), ("NO", "Norwegen", "NO", "NOR"),
]
ISO2 = [x[0] for x in LAENDER]
NAME = {x[0]: x[1] for x in LAENDER}
ES_ZU_ISO = {x[2]: x[0] for x in LAENDER}
ISO3_ZU_ISO = {x[3]: x[0] for x in LAENDER}
ISO_ZU_ISO3 = {x[0]: x[3] for x in LAENDER}
EU = "EU27_2020"
ALIAS = {"UK": "GB", "EL": "GR"}     # Eurostat-Schreibweise in Recherche-Dateien wird umgedeutet


def flagge(iso2):
    """Flaggen-Emoji aus zwei Buchstaben (Regional-Indikator-Zeichen)."""
    return "".join(chr(0x1F1E6 + ord(c) - 65) for c in iso2.upper())


# ---------------------------------------------------------------- Quellen (Adressen)

EUROSTAT_BASIS = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"
WELTBANK_BASIS = "https://api.worldbank.org/v2/country/{laender}/indicator/{code}?format=json&date={von}:{bis}&per_page=1000"
IMF_URL = "https://www.imf.org/external/datamapper/api/v1/{code}"
ONS_URL = {
    "ons_cpi": "https://www.ons.gov.uk/economy/inflationandpriceindices/timeseries/d7g7/mm23/data",
    "ons_une": "https://www.ons.gov.uk/employmentandlabourmarket/peoplenotinwork/unemployment/timeseries/mgsx/lms/data",
}
HDR_URL = "https://hdr.undp.org/sites/default/files/{ordner}/HDR{kurz}_Composite_indices_complete_time_series.csv"
NE_URL = ("https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/"
          "ne_50m_admin_0_countries.geojson")

# Eurostat-Abfragen: Datensatz, feste Filter, Zeitfenster ("monat" = letzte 6 Monate, sonst ab Jahr-8)
EUROSTAT = {
    "hicp": ("prc_hicp_minr", {"coicop18": "TOTAL", "unit": "RCH_A"}, "monat",
             "Inflation HICP (ECOICOP 2), Veränderung zum Vorjahresmonat"),
    "une_m": ("une_rt_m", {"s_adj": "SA", "age": "TOTAL", "sex": "T", "unit": "PC_ACT"}, "monat",
              "Arbeitslosenquote, monatlich, saisonbereinigt"),
    "une_a": ("une_rt_a", {"age": "Y15-74", "sex": "T", "unit": "PC_ACT"}, "jahr",
              "Arbeitslosenquote 15–74 Jahre, Jahreswert"),
    "bip": ("tec00115", {"unit": "CLV_PCH_PRE", "na_item": "B1GQ"}, "jahr", "Reales BIP-Wachstum zum Vorjahr"),
    "bipkopf": ("tec00114", {}, "jahr", "BIP pro Kopf in Kaufkraftstandards (EU27 = 100)"),
    "schulden": ("teina225", {"unit": "PC_GDP", "sector": "S13", "na_item": "GD"}, "jahr",
                 "Bruttoschulden des Staates in % des BIP"),
    "ppp": ("prc_ppp_ind_1", {"indic_ppp": "PLI_EU27_2020",
                              "ppp_cat18": ["E011", "A0101", "A0104", "A0111"]}, "jahr",
            "Preisniveau-Indizes (EU27 = 100), COICOP 2018"),
    "lebenserw": ("demo_mlexpec", {"sex": "T", "age": "Y_LT1", "unit": "YR"}, "jahr",
                  "Lebenserwartung bei Geburt"),
    "zufrieden": ("ilc_pw01", {"statinfo": "AVG", "unit": "RTG", "isced11": "TOTAL", "life_sat": "LIFE",
                               "sex": "T", "age": "Y_GE16"}, "jahr",
                  "Lebenszufriedenheit (Durchschnitt 0–10, ab 16 Jahren)"),
}
WELTBANK = {
    "FP.CPI.TOTL.ZG": "Inflation, Verbraucherpreise (Jahreswert)",
    "SL.UEM.TOTL.ZS": "Arbeitslosenquote (ILO-Modellschätzung)",
    "NY.GDP.MKTP.KD.ZG": "Reales BIP-Wachstum",
    "SP.DYN.LE00.IN": "Lebenserwartung bei Geburt",
}
STATUS_TEXT = {"p": "vorläufig", "e": "geschätzt", "b": "Zeitreihenbruch", "u": "geringe Zuverlässigkeit",
               "d": "Definition weicht ab", "s": "Eurostat-Schätzung", "f": "Prognose"}

# Kennzahlen: Reihenfolge der Kandidaten = Vorrang. richtung: hoch_gut | niedrig_gut | neutral
KENNZAHLEN = [
    {"key": "inflation", "name": "Inflation", "einheit": "%", "stellen": 1, "richtung": "niedrig_gut",
     "hilfe": "Um wie viel Prozent die Preise im Vergleich zum Vorjahr gestiegen sind (neuester Monat). "
              "Die Europäische Zentralbank strebt 2 % an.",
     "kandidaten": [("eurostat", "hicp", {}), ("ons", "ons_cpi"), ("weltbank", "FP.CPI.TOTL.ZG")]},
    {"key": "arbeitslosigkeit", "name": "Arbeitslosigkeit", "einheit": "%", "stellen": 1, "richtung": "niedrig_gut",
     "hilfe": "Anteil der Menschen, die Arbeit suchen, aber keine haben (nach internationaler Definition).",
     "kandidaten": [("eurostat", "une_m", {}), ("eurostat", "une_a", {}), ("ons", "ons_une"),
                    ("weltbank", "SL.UEM.TOTL.ZS")]},
    {"key": "bip_wachstum", "name": "Wirtschaftswachstum", "einheit": "%", "stellen": 1, "richtung": "hoch_gut",
     "hilfe": "Um wie viel Prozent die Wirtschaftsleistung (BIP, preisbereinigt) im letzten Jahr gewachsen ist.",
     "kandidaten": [("eurostat", "bip", {}), ("weltbank", "NY.GDP.MKTP.KD.ZG")]},
    {"key": "bip_kopf_kks", "name": "Wohlstand (BIP/Kopf)", "einheit": "EU=100", "stellen": 0, "richtung": "hoch_gut",
     "hilfe": "Wirtschaftsleistung pro Einwohner, umgerechnet in Kaufkraft. 100 = EU-Durchschnitt, "
              "130 = 30 % mehr Wohlstand als im Schnitt.",
     "kandidaten": [("eurostat", "bipkopf", {})]},
    {"key": "schulden", "name": "Staatsschulden", "einheit": "% BIP", "stellen": 0, "richtung": "niedrig_gut",
     "hilfe": "Schulden des Staates im Verhältnis zur jährlichen Wirtschaftsleistung. Die EU-Regel nennt 60 % als Grenze.",
     "kandidaten": [("eurostat", "schulden", {}), ("imf", "GGXWDG_NGDP")]},
    {"key": "pl_gesamt", "name": "Preisniveau gesamt", "einheit": "EU=100", "stellen": 0, "richtung": "neutral",
     "hilfe": "Was der gleiche Einkaufskorb der Haushalte kostet. 100 = EU-Durchschnitt, 120 = etwa 20 % teurer. "
              "Das ist kein Euro-Preis.",
     "kandidaten": [("eurostat", "ppp", {"ppp_cat18": "E011"})]},
    {"key": "pl_lebensmittel", "name": "Preisniveau Lebensmittel", "einheit": "EU=100", "stellen": 0,
     "richtung": "neutral",
     "hilfe": "Preisniveau für Lebensmittel und alkoholfreie Getränke. 100 = EU-Durchschnitt.",
     "kandidaten": [("eurostat", "ppp", {"ppp_cat18": "A0101"})]},
    {"key": "pl_wohnen", "name": "Preisniveau Wohnen", "einheit": "EU=100", "stellen": 0, "richtung": "neutral",
     "hilfe": "Preisniveau für Wohnen, Wasser, Strom, Gas (enthält Mieten). 100 = EU-Durchschnitt. "
              "Miet-Euro-Beträge sind zwischen den amtlichen Quellen nicht vergleichbar – darum dieser Index.",
     "kandidaten": [("eurostat", "ppp", {"ppp_cat18": "A0104"})]},
    {"key": "pl_restaurants", "name": "Preisniveau Restaurants", "einheit": "EU=100", "stellen": 0,
     "richtung": "neutral",
     "hilfe": "Preisniveau für Restaurants und Hotels. 100 = EU-Durchschnitt.",
     "kandidaten": [("eurostat", "ppp", {"ppp_cat18": "A0111"})]},
    {"key": "lebenserwartung", "name": "Lebenserwartung", "einheit": "Jahre", "stellen": 1, "richtung": "hoch_gut",
     "hilfe": "Wie alt ein Baby, das heute geboren wird, im Durchschnitt wird.",
     "kandidaten": [("eurostat", "lebenserw", {}), ("weltbank", "SP.DYN.LE00.IN")]},
    {"key": "zufriedenheit", "name": "Lebenszufriedenheit", "einheit": "von 10", "stellen": 1, "richtung": "hoch_gut",
     "hilfe": "Umfrage: 'Wie zufrieden sind Sie mit Ihrem Leben?' – Durchschnitt auf einer Skala von 0 bis 10.",
     "kandidaten": [("eurostat", "zufrieden", {})]},
    {"key": "hdi", "name": "HDI", "einheit": "0–1", "stellen": 3, "richtung": "hoch_gut",
     "hilfe": "Index der menschlichen Entwicklung der Vereinten Nationen: Gesundheit, Bildung und Einkommen "
              "zusammen (1 = bestmöglich).",
     "kandidaten": [("undp", "hdr")]},
]
KZ = {k["key"]: k for k in KENNZAHLEN}

# Lebensqualitäts-Index: feste, offene Ankerpunkte (Wert am Anker unten = 0 Punkte, oben = 100 Punkte)
LQ_TEILE = [("zufriedenheit", 5.5, 8.5), ("lebenserwartung", 72.0, 86.0), ("hdi", 0.80, 1.00)]
LQ_MIN_TEILE = 2
LQ_MAX_ALTER = 5      # Teile, die älter als 5 Jahre sind, zählen nicht (Jahr wird trotzdem in der Tabelle gezeigt)


# ---------------------------------------------------------------- Hilfen

def heute_datum():
    return dt.date.today()


def _tage_alt(datum_text, heute):
    try:
        return (heute - dt.date.fromisoformat(str(datum_text)[:10])).days
    except (TypeError, ValueError):
        return None


def zahl(x):
    """Endliche Zahl (kein bool) -> float, sonst None."""
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    x = float(x)
    return x if math.isfinite(x) else None


def fmt(x, stellen=1, plus=False):
    """Deutsche Schreibweise: Komma, Tausenderpunkt, echtes Minus (−0,0 wird 0,0)."""
    if x is None:
        return "–"
    r = round(float(x), stellen)
    t = f"{abs(r):,.{stellen}f}".replace(",", " ").replace(".", ",").replace(" ", ".")
    if r < 0:
        return "−" + t
    return ("+" + t) if plus and r > 0 else t


def periode_text(p):
    """'2026-11' -> 'Nov 2026', '2025' -> '2025'."""
    if not p:
        return ""
    m = re.fullmatch(r"(\d{4})-(\d{2})", str(p))
    if m:
        monate = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"]
        nr = int(m.group(2))
        if 1 <= nr <= 12:
            return f"{monate[nr - 1]} {m.group(1)}"
    return str(p)


# ---------------------------------------------------------------- Abrufen mit Speicher (7 Tage)

BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
# IMF antwortet ohne Accept-Kopfzeile bzw. mit dem kurzen "Mozilla/5.0" mit HTTP 403
KOPFZEILEN = {"User-Agent": BROWSER_UA, "Accept": "*/*"}


def _hole_text(url, versuche=2):
    """Text laden (CSV ist nicht immer UTF-8; IMF braucht Browser-Kennung + Accept).
    Nutzt den Offline-Schalter aus daten.py."""
    if daten.ist_offline():
        raise RuntimeError(daten.OFFLINE_TEXT)
    fehler = None
    for nr in range(versuche):
        try:
            req = urllib.request.Request(url, headers=KOPFZEILEN)
            with urllib.request.urlopen(req, timeout=daten.ZEITLIMIT_SEK * 2) as antwort:
                roh = antwort.read()
            try:
                return roh.decode("utf-8")
            except UnicodeDecodeError:
                return roh.decode("cp1252", errors="replace")
        except urllib.error.HTTPError as e:
            fehler = f"HTTP {e.code}"
            if e.code in (403, 404, 410):
                break
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            fehler = str(getattr(e, "reason", e))
            if not daten.netz_pruefen():
                daten.setze_offline()
                raise RuntimeError(daten.OFFLINE_TEXT) from e
        if nr < versuche - 1:
            time.sleep(2)
    raise RuntimeError(fehler or "unbekannter Fehler")


def mit_speicher(schluessel, holen, erzwingen=False, heute=None):
    """Speicher-Regel für alle Quellen: frisch (< 7 Tage) -> Speicher; sonst laden + prüfen + speichern;
    klappt das nicht -> alter Speicher (mit Hinweis) oder None.
    holen() gibt (daten, url) zurück und wirft bei Fehlern. Rückgabe: (daten, info, abgerufen, url)."""
    heute = heute or heute_datum()
    pfad = os.path.join(CACHE_L, schluessel + ".json")
    alt = lies_json(pfad)
    alt_ok = isinstance(alt, dict) and "daten" in alt and alt.get("daten") is not None
    if alt_ok and not erzwingen:
        tage = _tage_alt(alt.get("abgerufen"), heute)
        if tage is not None and 0 <= tage < CACHE_TAGE:
            return alt["daten"], "speicher", alt.get("abgerufen"), alt.get("url", "")
    try:
        d, url = holen()
        schreib_json(pfad, {"abgerufen": heute.isoformat(), "url": url, "daten": d})
        return d, "neu", heute.isoformat(), url
    except Exception as e:                       # noqa: BLE001 – nie abstürzen, Grund weitergeben
        if alt_ok:
            return alt["daten"], f"alter Speicher vom {alt.get('abgerufen')} ({e})", alt.get("abgerufen"), \
                alt.get("url", "")
        return None, f"nicht erreichbar ({e})", None, ""


# ---------------------------------------------------------------- Eurostat (JSON-stat 2.0)

def _kategorien(dim):
    idx = (dim.get("category") or {}).get("index")
    if isinstance(idx, list):
        return list(idx)
    if isinstance(idx, dict):
        return sorted(idx, key=idx.get)
    return []


def jsonstat_werte(roh):
    """Eurostat-Antwort -> Liste {geo, zeit, wert, status, dims}. Wirft ValueError bei Fehlerantwort."""
    if not isinstance(roh, dict) or "id" not in roh or "size" not in roh or "dimension" not in roh:
        fehler = (roh or {}).get("error") if isinstance(roh, dict) else None
        if isinstance(fehler, list) and fehler:
            fehler = fehler[0]
        text = fehler.get("label") if isinstance(fehler, dict) else None
        raise ValueError(f"keine JSON-stat-Daten ({text or 'unbekanntes Format'})")
    ids, groessen = list(roh["id"]), [int(s) for s in roh["size"]]
    if len(ids) != len(groessen) or "geo" not in ids or "time" not in ids:
        raise ValueError("JSON-stat ohne geo/time")
    codes = [_kategorien(roh["dimension"].get(d, {})) for d in ids]
    if any(len(c) != n for c, n in zip(codes, groessen)):
        raise ValueError("JSON-stat: Dimensionen passen nicht zur Größe")
    schritte, acc = [], 1
    for n in reversed(groessen):
        schritte.insert(0, acc)
        acc *= n
    werte = roh.get("value") or {}
    if isinstance(werte, list):
        werte = {i: v for i, v in enumerate(werte)}
    status = roh.get("status") or {}
    if isinstance(status, list):
        status = {str(i): s for i, s in enumerate(status)}
    aus = []
    for k, v in werte.items():
        try:
            k = int(k)
        except (TypeError, ValueError):
            continue
        v = zahl(v)
        if v is None or not 0 <= k < acc:
            continue
        pos = [(k // s) % n for s, n in zip(schritte, groessen)]
        d = {dim: codes[i][p] for i, (dim, p) in enumerate(zip(ids, pos))}
        aus.append({"geo": d.pop("geo"), "zeit": str(d.pop("time")), "wert": v,
                    "status": str(status.get(str(k)) or "").strip(),
                    "dims": {a: b for a, b in d.items() if a != "freq"}})
    return aus


def neueste(eintraege, filter_=None):
    """Je geo der Eintrag mit dem neuesten Zeitraum (optional nur passende Dimensionen)."""
    beste = {}
    for e in eintraege or []:
        if filter_ and any(e.get("dims", {}).get(a) != b for a, b in filter_.items()):
            continue
        g = e["geo"]
        if g not in beste or e["zeit"] > beste[g]["zeit"]:
            beste[g] = e
    return beste


def eurostat_url(schluessel, heute):
    ds, filter_, fenster, _ = EUROSTAT[schluessel]
    teile = ["format=JSON", "lang=EN"]
    for a, b in filter_.items():
        for wert in (b if isinstance(b, list) else [b]):
            teile.append(f"{a}={wert}")
    teile += [f"geo={x[2]}" for x in LAENDER] + [f"geo={EU}"]
    teile.append("lastTimePeriod=6" if fenster == "monat" else f"sinceTimePeriod={heute.year - 8}")
    return EUROSTAT_BASIS + ds + "?" + "&".join(teile)


# ---------------------------------------------------------------- Weltbank, IMF, ONS, UNDP

def weltbank_werte(roh):
    """Weltbank-Antwort [meta, zeilen] -> {iso2: {zeit, wert}} (neuester Wert je Land)."""
    if not (isinstance(roh, list) and len(roh) >= 2 and isinstance(roh[1], list)):
        meldung = ""
        if isinstance(roh, list) and roh and isinstance(roh[0], dict):
            meldung = json.dumps(roh[0].get("message", ""), ensure_ascii=False)[:120]
        raise ValueError(f"keine Weltbank-Daten {meldung}".strip())
    beste = {}
    for z in roh[1]:
        if not isinstance(z, dict):
            continue
        iso = (z.get("country") or {}).get("id")
        jahr, w = str(z.get("date") or ""), zahl(z.get("value"))
        if iso not in NAME or w is None or not re.fullmatch(r"\d{4}", jahr):
            continue
        if iso not in beste or jahr > beste[iso]["zeit"]:
            beste[iso] = {"zeit": jahr, "wert": w}
    return beste


def imf_werte(roh, code, bis_jahr):
    """IMF DataMapper -> {iso2: {zeit, wert}}; nur Jahre <= bis_jahr (keine Vorhersagen)."""
    reihe = ((roh or {}).get("values") or {}).get(code)
    if not isinstance(reihe, dict):
        raise ValueError("keine IMF-Daten")
    aus = {}
    for iso3, jahre in reihe.items():
        iso = ISO3_ZU_ISO.get(iso3)
        if not iso or not isinstance(jahre, dict):
            continue
        gut = [(j, zahl(w)) for j, w in jahre.items() if re.fullmatch(r"\d{4}", str(j)) and int(j) <= bis_jahr]
        gut = [(j, w) for j, w in gut if w is not None]
        if gut:
            j, w = max(gut)
            aus[iso] = {"zeit": j, "wert": w}
    return aus


MONATE_EN = {m: i for i, m in enumerate(["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT",
                                         "NOV", "DEC"], 1)}


def ons_wert(roh):
    """ONS-Zeitreihe -> {zeit: 'YYYY-MM', wert, hinweis}; nimmt den neuesten Monat mit Zahl.
    Bei 3-Monats-Durchschnitten (Label 'AUG-OCT') zählt der letzte Monat des Fensters."""
    monate = (roh or {}).get("months") if isinstance(roh, dict) else None
    if not isinstance(monate, list):
        raise ValueError("keine ONS-Daten")
    beste = None
    for m in monate:
        if not isinstance(m, dict):
            continue
        try:
            w = float(str(m.get("value", "")).strip())
        except ValueError:
            continue
        if not math.isfinite(w):
            continue
        label = str(m.get("label") or m.get("date") or "").upper()
        treffer = re.fullmatch(r"(\d{4}) ([A-Z]{3})(?:-([A-Z]{3}))?", label)
        if not treffer or treffer.group(2) not in MONATE_EN:
            continue
        jahr, letzt = int(treffer.group(1)), treffer.group(3) or treffer.group(2)
        if letzt not in MONATE_EN:
            continue
        if treffer.group(3) and MONATE_EN[letzt] < MONATE_EN[treffer.group(2)]:
            jahr += 1                     # z. B. '2026 NOV-JAN'
        zeit = f"{jahr}-{MONATE_EN[letzt]:02d}"
        hinweis = (f"3-Monats-Durchschnitt {treffer.group(2).title()}–{letzt.title()}" if treffer.group(3) else "")
        if beste is None or zeit > beste["zeit"]:
            beste = {"zeit": zeit, "wert": w, "hinweis": hinweis}
    if beste is None:
        raise ValueError("ONS-Reihe ohne Zahlen")
    return beste


def hdr_werte(text):
    """UNDP-CSV (Composite indices, complete time series) -> {iso2: {zeit, wert}} – neuester HDI."""
    leser = csv.DictReader(io.StringIO(text))
    spalten = [(int(m.group(1)), s) for s in (leser.fieldnames or []) if (m := re.fullmatch(r"hdi_(\d{4})", s))]
    if "iso3" not in (leser.fieldnames or []) or not spalten:
        raise ValueError("UNDP-Datei ohne iso3/hdi-Spalten")
    aus = {}
    for z in leser:
        iso = ISO3_ZU_ISO.get((z.get("iso3") or "").strip())
        if not iso:
            continue
        for jahr, s in sorted(spalten, reverse=True):
            try:
                w = float((z.get(s) or "").strip())
            except ValueError:
                continue
            if 0 < w <= 1:
                aus[iso] = {"zeit": str(jahr), "wert": w}
                break
    if len(aus) < 10:
        raise ValueError(f"UNDP-Datei: nur {len(aus)} Länder gefunden")
    return aus


def hdr_kandidaten(heute):
    """Mögliche Adressen der aktuellen UNDP-Datei, neueste zuerst (Bericht erscheint jährlich)."""
    urls = []
    for jahr in range(heute.year + 1, 2024, -1):
        urls.append(HDR_URL.format(ordner=f"{jahr}_HDR", kurz=str(jahr)[2:]))
    urls.append(HDR_URL.format(ordner="2023-24_HDR", kurz="23-24"))
    return urls


# ---------------------------------------------------------------- alle Quellen holen

def quellen_auftraege(heute):
    """Liste (schluessel, art, holen-Funktion, beschreibung)."""
    auftraege = []
    for k, (ds, _, _, text) in EUROSTAT.items():
        url = eurostat_url(k, heute)
        auftraege.append((f"eurostat_{k}", "eurostat",
                          (lambda u=url: (jsonstat_werte(daten.hole_url(u, versuche=2)), u)), f"Eurostat {ds}: {text}"))
    laender = ";".join(ISO2)
    for code, text in WELTBANK.items():
        url = WELTBANK_BASIS.format(laender=laender, code=code, von=heute.year - 8, bis=heute.year)
        auftraege.append((f"weltbank_{code}", "weltbank",
                          (lambda u=url: (weltbank_werte(daten.hole_url(u, versuche=2)), u)), f"Weltbank {code}: {text}"))
    url = IMF_URL.format(code="GGXWDG_NGDP")
    auftraege.append(("imf_GGXWDG_NGDP", "imf",
                      (lambda u=url: (imf_werte(json.loads(_hole_text(u)), "GGXWDG_NGDP", heute.year - 1), u)),
                      "IMF World Economic Outlook GGXWDG_NGDP: Bruttoschulden Staat in % BIP"))
    for k, url in ONS_URL.items():
        auftraege.append((k, "ons", (lambda u=url: (ons_wert(daten.hole_url(u, versuche=2)), u)),
                          "ONS " + ("CPI Jahresrate (D7G7)" if k == "ons_cpi" else "Arbeitslosenquote 16+ (MGSX)")))

    def hdr():
        fehler = []
        for u in hdr_kandidaten(heute):
            try:
                return hdr_werte(_hole_text(u, versuche=1)), u
            except Exception as e:          # noqa: BLE001
                fehler.append(f"{u.rsplit('/', 2)[-2]}: {e}")
                if daten.ist_offline():
                    break
        raise RuntimeError("; ".join(fehler[-2:]))
    auftraege.append(("undp_hdr", "undp", hdr, "UNDP Human Development Report: HDI"))
    return auftraege


def hole_quellen(erzwingen=False, heute=None, parallel=4):
    heute = heute or heute_datum()
    os.makedirs(CACHE_L, exist_ok=True)
    ergebnis = {}
    auftraege = quellen_auftraege(heute)
    with cf.ThreadPoolExecutor(max_workers=max(1, parallel)) as pool:
        laufend = [(s, art, text, pool.submit(mit_speicher, s, h, erzwingen, heute)) for s, art, h, text in auftraege]
        for s, art, text, f in laufend:
            d, info, abgerufen, url = f.result()
            ergebnis[s] = {"daten": d, "info": info, "abgerufen": abgerufen, "url": url, "art": art, "text": text}
    return ergebnis


# ---------------------------------------------------------------- Kennzahlen zusammensetzen

def _quelle_text(art, schluessel):
    if art == "eurostat":
        return f"Eurostat {EUROSTAT[schluessel][0]}"
    return {"weltbank": f"Weltbank {schluessel}", "imf": "IMF World Economic Outlook",
            "ons": "ONS (britisches Statistikamt)", "undp": "UNDP Human Development Report"}.get(art, art)


def _kandidat_wert(quellen, kand, iso_oder_eu):
    """Wert eines Kandidaten für ein Land (ISO2) oder EU -> dict oder (None, grund)."""
    art, schluessel = kand[0], kand[1]
    if art == "eurostat":
        q = quellen.get(f"eurostat_{schluessel}") or {}
        if q.get("daten") is None:
            return None, f"Eurostat {EUROSTAT[schluessel][0]} {q.get('info', 'fehlt')}"
        code = EU if iso_oder_eu == EU else next(x[2] for x in LAENDER if x[0] == iso_oder_eu)
        e = neueste(q["daten"], kand[2] if len(kand) > 2 else None).get(code)
        if not e:
            return None, f"Eurostat {EUROSTAT[schluessel][0]}: kein Wert"
        w = {"wert": e["wert"], "periode": e["zeit"], "quelle": _quelle_text(art, schluessel), "art": art}
        if e.get("status"):
            w["status"] = e["status"]
        return w, None
    if iso_oder_eu == EU:
        return None, "kein EU-Wert"
    q = quellen.get(schluessel if art == "ons" else f"{art}_{schluessel}") or {}
    if q.get("daten") is None:
        return None, f"{_quelle_text(art, schluessel)} {q.get('info', 'fehlt')}"
    if art == "ons":
        if iso_oder_eu != "GB":
            return None, None
        e = q["daten"]
    else:
        e = q["daten"].get(iso_oder_eu) if isinstance(q["daten"], dict) else None
    if not isinstance(e, dict) or zahl(e.get("wert")) is None:
        return None, f"{_quelle_text(art, schluessel)}: kein Wert"
    w = {"wert": zahl(e["wert"]), "periode": str(e.get("zeit", "")), "quelle": _quelle_text(art, schluessel),
         "art": art}
    if e.get("hinweis"):
        w["hinweis"] = e["hinweis"]
    return w, None


def _jahr(periode):
    m = re.match(r"(\d{4})", str(periode or ""))
    return int(m.group(1)) if m else None


VERALTET_JAHRE = 3     # ist die Vorrang-Quelle so viel älter als eine andere, gewinnt die neuere


def kennzahl(quellen, kz, iso_oder_eu):
    """Erster Kandidat in Vorrang-Reihenfolge – außer er ist mindestens VERALTET_JAHRE älter als
    ein anderer (z. B. Eurostat-Wert für Großbritannien von 2018 gegen Weltbank 2024)."""
    gruende, treffer = [], []
    for kand in kz["kandidaten"]:
        w, grund = _kandidat_wert(quellen, kand, iso_oder_eu)
        if w:
            treffer.append(w)
        elif grund and grund not in gruende:
            gruende.append(grund)
    if not treffer:
        return {"wert": None, "grund": "; ".join(gruende) or "keine Quelle"}
    neuestes = max((_jahr(w["periode"]) or 0) for w in treffer)
    w = next(w for w in treffer if (_jahr(w["periode"]) or 0) > neuestes - VERALTET_JAHRE)
    w["wert"] = round(w["wert"], max(kz["stellen"], 1) + 1)
    return w


def lq_index(werte, jahre=None, heute=None):
    """Lebensqualität 0–100 aus festen Ankern. werte: {kennzahl: zahl|None}, jahre: {kennzahl: jahr}
    (zu alte Teile fallen weg). -> (index|None, teile)."""
    heute = heute or heute_datum()
    teile = {}
    for key, unten, oben in LQ_TEILE:
        w = zahl(werte.get(key))
        j = (jahre or {}).get(key)
        if j is not None and j < heute.year - LQ_MAX_ALTER:
            continue
        if w is not None:
            teile[key] = max(0.0, min(100.0, (w - unten) / (oben - unten) * 100.0))
    if len(teile) < LQ_MIN_TEILE:
        return None, teile
    return sum(teile.values()) / len(teile), teile


def baue_statistik(quellen, heute=None):
    heute = heute or heute_datum()
    laender, eu = {}, {}
    for iso in ISO2:
        laender[iso] = {kz["key"]: kennzahl(quellen, kz, iso) for kz in KENNZAHLEN}
        idx, teile = lq_index({k: v.get("wert") for k, v in laender[iso].items()},
                              {k: _jahr(v.get("periode")) for k, v in laender[iso].items()}, heute)
        laender[iso]["lebensqualitaet"] = ({"wert": round(idx, 1), "teile": {k: round(v, 1) for k, v in teile.items()},
                                            "quelle": "RisikoWerk-Index aus Eurostat/UNDP"}
                                           if idx is not None else
                                           {"wert": None, "teile": {k: round(v, 1) for k, v in teile.items()},
                                            "grund": f"weniger als {LQ_MIN_TEILE} von 3 aktuellen Teilen vorhanden"})
    for kz in KENNZAHLEN:
        w = kennzahl(quellen, {**kz, "kandidaten": [k for k in kz["kandidaten"] if k[0] == "eurostat"]}, EU)
        eu[kz["key"]] = w
    abrufe = [q["abgerufen"] for q in quellen.values() if q.get("abgerufen")]
    return {
        "erstellt": dt.datetime.now().isoformat(timespec="minutes"),
        "datenstand": max(abrufe) if abrufe else None,
        "offline": daten.ist_offline(),
        "quellen": {s: {"text": q["text"], "url": q["url"], "info": q["info"], "abgerufen": q["abgerufen"]}
                    for s, q in quellen.items()},
        "eu": eu,
        "laender": laender,
        "lq_formel": {"teile": [{"kennzahl": k, "unten": u, "oben": o} for k, u, o in LQ_TEILE],
                      "mindestens": LQ_MIN_TEILE},
    }


# ---------------------------------------------------------------- KI-Recherche je Land laden (defensiv)

TEXT_MAX = 1500


def _text(x, maxlen=TEXT_MAX):
    if not isinstance(x, str):
        return None
    x = " ".join(x.split())
    return x[:maxlen] if x else None


def _ganz(x, lo, hi):
    """Ganze Zahl im Bereich (auch 3.0), sonst None. bool zählt nicht."""
    w = zahl(x)
    if w is None or w != int(w) or not lo <= w <= hi:
        return None
    return int(w)


def _datum(x):
    try:
        return dt.date.fromisoformat(str(x)[:10]) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(x)) else None
    except ValueError:
        return None


def pruefe_recherche(roh, iso_datei, heute=None):
    """Eine Recherche-Datei prüfen. -> (sauber|None, warnungen). Nie ein Absturz."""
    heute = heute or heute_datum()
    w = []
    if not isinstance(roh, dict):
        return None, ["Datei ist kein JSON-Objekt"]
    iso = str(roh.get("iso2") or "").upper()
    iso = ALIAS.get(iso, iso)
    if iso != iso_datei:
        return None, [f"iso2 '{roh.get('iso2')}' passt nicht zum Dateinamen {iso_datei}"]
    s = {"iso2": iso, "land": _text(roh.get("land"), 80) or NAME[iso]}
    stand = _datum(roh.get("stand"))
    if stand is None:
        w.append("Datum 'stand' fehlt oder ist ungültig")
    elif stand > heute + dt.timedelta(days=1):
        w.append(f"Datum 'stand' liegt in der Zukunft ({stand})")
        stand = None
    s["stand"] = stand.isoformat() if stand else None
    s["veraltet"] = bool(stand and (heute - stand).days > RECHERCHE_ALT_TAGE)
    s["lage_zusammenfassung"] = _text(roh.get("lage_zusammenfassung"))

    reg = roh.get("regierung") if isinstance(roh.get("regierung"), dict) else {}
    wahl = _text(reg.get("naechste_wahl"), 40)
    if wahl and wahl.lower() == "offen":
        wahl = "offen"                    # z. B. Regierungsbildung läuft, kein fester Termin
    elif wahl and not re.fullmatch(r"\d{4}(-\d{2})?", wahl):
        w.append(f"naechste_wahl '{wahl}' nicht im Format JJJJ oder JJJJ-MM")
    s["regierung"] = {"regierung": _text(reg.get("regierung"), 600), "naechste_wahl": wahl,
                      "hinweis": _text(reg.get("hinweis"), 800)}

    # Quellen: Position bleibt erhalten (quellen_idx zeigt darauf), ungültige werden None
    quellen = []
    for q in roh.get("quellen") if isinstance(roh.get("quellen"), list) else []:
        if (isinstance(q, dict) and isinstance(q.get("url"), str) and re.fullmatch(r"https://[^\s\"'<>]+", q["url"])
                and _text(q.get("titel"), 300)):
            d = _datum(q.get("datum"))
            quellen.append({"titel": _text(q["titel"], 300), "url": q["url"], "datum": d.isoformat() if d else None})
        else:
            quellen.append(None)
    ungueltig = sum(1 for q in quellen if q is None)
    if ungueltig:
        w.append(f"{ungueltig} Quelle(n) ohne gültigen Titel/https-Adresse ignoriert")
    s["quellen"] = quellen
    gueltige = {i for i, q in enumerate(quellen) if q}

    def idx_liste(x):
        return sorted({int(i) for i in (x if isinstance(x, list) else []) if _ganz(i, 0, 10 ** 6) is not None
                       and int(i) in gueltige})     # int(): 1.0 ist erlaubt, Listen-Index muss ganzzahlig sein

    themen = []
    for t in roh.get("themen") if isinstance(roh.get("themen"), list) else []:
        if isinstance(t, dict) and _text(t.get("thema"), 120):
            wirkung = _ganz(t.get("wirkung"), -1, 1)
            themen.append({"thema": _text(t["thema"], 120), "einschaetzung": _text(t.get("einschaetzung")),
                           "wirkung": 0 if wirkung is None else wirkung})
    s["themen"] = themen[:12]

    b = roh.get("bewertung") if isinstance(roh.get("bewertung"), dict) else {}
    bew = {"politische_stabilitaet": _ganz(b.get("politische_stabilitaet"), 1, 5),
           "wirtschaftsausblick": _ganz(b.get("wirtschaftsausblick"), -2, 2),
           "sozialer_frieden": _ganz(b.get("sozialer_frieden"), 1, 5),
           "ki_gesamt": _ganz(b.get("ki_gesamt"), -2, 2),
           "vertrauen": _ganz(b.get("vertrauen"), 1, 5),
           "begruendung": _text(b.get("begruendung"))}
    for k, v in bew.items():
        if v is None and k != "begruendung" and b.get(k) is not None:
            w.append(f"bewertung.{k} = {b.get(k)!r} ungültig (falscher Typ oder Bereich)")
    s["bewertung"] = bew

    st = roh.get("steuern") if isinstance(roh.get("steuern"), dict) else {}
    grenzen = {"mwst_standard_prozent": 35, "einkommensteuer_spitze_prozent": 70, "koerperschaftsteuer_prozent": 50}
    steuern = {}
    for k, hi in grenzen.items():
        v = zahl(st.get(k))
        if v is not None and not 0 <= v <= hi:
            w.append(f"steuern.{k} = {v} außerhalb 0–{hi}")
            v = None
        steuern[k] = v
    steuern["stand"] = _text(st.get("stand"), 20)
    steuern["hinweis"] = _text(st.get("hinweis"), 400)      # freiwillig, z. B. "nur Bundessatz"
    steuern["quellen_idx"] = idx_liste(st.get("quellen_idx"))
    s["steuern"] = steuern

    kosten = []
    for k in roh.get("kosten_hinweise") if isinstance(roh.get("kosten_hinweise"), list) else []:
        if isinstance(k, dict) and _text(k.get("text")):
            kosten.append({"thema": _text(k.get("thema"), 60) or "Kosten", "text": _text(k["text"]),
                           "quellen_idx": idx_liste(k.get("quellen_idx"))})
    s["kosten_hinweise"] = kosten[:10]
    for feld in ("risiken", "chancen"):
        s[feld] = [t for t in (_text(x, 400) for x in (roh.get(feld) if isinstance(roh.get(feld), list) else []))
                   if t][:10]
    s["geprueft_von_skeptiker"] = roh.get("geprueft_von_skeptiker") is True
    s["skeptiker_notizen"] = _text(roh.get("skeptiker_notizen"))
    s["zaehlt"] = s["geprueft_von_skeptiker"] and bool(gueltige)
    if s["geprueft_von_skeptiker"] and not gueltige:
        w.append("geprüft, aber ohne gültige Quelle -> zählt nicht für die Karte")
    return s, w


def lade_recherche_laender(ordner=None, heute=None):
    """Alle Länder-Recherchen. -> ({iso2: sauber}, {datei: [warnungen]}). Fehlender Ordner = leer."""
    heute = heute or heute_datum()
    ordner = ordner or RECHERCHE_L
    erg, warnungen = {}, {}
    try:
        dateien = sorted(f for f in os.listdir(ordner) if f.lower().endswith(".json"))
    except OSError:
        return erg, warnungen
    for f in dateien:
        iso = ALIAS.get(f[:-5].upper(), f[:-5].upper())
        if iso not in NAME:
            warnungen[f] = ["kein Land aus der Liste der 30"]
            continue
        try:
            with open(os.path.join(ordner, f), encoding="utf-8-sig") as h:   # -sig: BOM (PowerShell) erlaubt
                roh = json.load(h)
        except (OSError, ValueError) as e:
            warnungen[f] = [f"nicht lesbar ({type(e).__name__})"]
            continue
        try:
            sauber, w = pruefe_recherche(roh, iso, heute)
        except Exception as e:           # noqa: BLE001 – eine kaputte Datei darf nie die Seite verhindern
            sauber, w = None, [f"Prüfung fehlgeschlagen ({type(e).__name__})"]
        if w:
            warnungen[f] = w
        if sauber:
            if iso in erg and (erg[iso].get("stand") or "") >= (sauber.get("stand") or ""):
                continue
            erg[iso] = sauber
    return erg, warnungen


# ---------------------------------------------------------------- Kartengeometrie (Natural Earth)

PROJ_MITTE = (10.0, 52.0)       # Lambert flächentreu, Mitte 10° Ost / 52° Nord
KARTE_BREITE = 1000.0
# Punkte, die sicher im Bild sein sollen (Lon, Lat): Irland W, Portugal SW, Nordkap, Vardø, Zypern O, Kreta, Malta
RAHMEN_PUNKTE = [(-10.6, 51.6), (-9.6, 36.9), (25.8, 71.3), (31.2, 70.4), (34.7, 35.1), (24.0, 34.7),
                 (14.5, 35.7), (-8.0, 58.6)]
KLEIN = {"MT", "LU"}             # bekommen zusätzlich einen Klick-Kreis


def projiziere(lon, lat):
    l0, p0 = math.radians(PROJ_MITTE[0]), math.radians(PROJ_MITTE[1])
    lam, phi = math.radians(lon), math.radians(lat)
    nenner = 1 + math.sin(p0) * math.sin(phi) + math.cos(p0) * math.cos(phi) * math.cos(lam - l0)
    k = math.sqrt(2 / max(nenner, 1e-12))
    return (k * math.cos(phi) * math.sin(lam - l0),
            k * (math.cos(p0) * math.sin(phi) - math.sin(p0) * math.cos(phi) * math.cos(lam - l0)))


def _rahmen():
    pts = [projiziere(lo, la) for lo, la in RAHMEN_PUNKTE]
    x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts)
    y0, y1 = min(p[1] for p in pts), max(p[1] for p in pts)
    rx, ry = (x1 - x0) * 0.035, (y1 - y0) * 0.035
    x0, x1, y0, y1 = x0 - rx, x1 + rx, y0 - ry, y1 + ry
    s = KARTE_BREITE / (x1 - x0)
    return x0, y1, s, KARTE_BREITE, (y1 - y0) * s


def _clip(ring, b, h):
    """Sutherland-Hodgman an Rechteck 0..b x 0..h."""
    def schneide(p, q, achse, grenze):
        t = (grenze - p[achse]) / (q[achse] - p[achse])
        return (p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1]))
    for achse, grenze, innen in ((0, 0.0, lambda p: p[0] >= 0), (0, b, lambda p: p[0] <= b),
                                 (1, 0.0, lambda p: p[1] >= 0), (1, h, lambda p: p[1] <= h)):
        if not ring:
            break
        neu = []
        for i, q in enumerate(ring):
            p = ring[i - 1]
            if innen(q):
                if not innen(p):
                    neu.append(schneide(p, q, achse, grenze))
                neu.append(q)
            elif innen(p):
                neu.append(schneide(p, q, achse, grenze))
        ring = neu
    return ring


def _vereinfache(pts, toleranz):
    """Douglas-Peucker (ohne Rekursion) für einen geschlossenen Ring."""
    if len(pts) < 5:
        return pts
    behalten = [False] * len(pts)
    behalten[0] = behalten[-1] = True
    stapel = [(0, len(pts) - 1)]
    while stapel:
        a, e = stapel.pop()
        (x1, y1), (x2, y2) = pts[a], pts[e]
        dx, dy = x2 - x1, y2 - y1
        laenge = math.hypot(dx, dy)
        best, bi = -1.0, -1
        for i in range(a + 1, e):
            px, py = pts[i]
            d = abs(dy * px - dx * py + x2 * y1 - y2 * x1) / laenge if laenge else math.hypot(px - x1, py - y1)
            if d > best:
                best, bi = d, i
        if best > toleranz:
            behalten[bi] = True
            stapel += [(a, bi), (bi, e)]
    return [p for p, k in zip(pts, behalten) if k]


def _flaeche(r):
    return 0.5 * sum(r[i - 1][0] * r[i][1] - r[i][0] * r[i - 1][1] for i in range(len(r)))


def _pfad(ringe):
    """Ringe -> kompakter SVG-Pfad (relative Schritte in Zehntel-Pixeln, keine Rundungs-Drift)."""
    teile = []
    for r in ringe:
        q = [(round(x * 10), round(y * 10)) for x, y in r]
        q = [p for i, p in enumerate(q) if i == 0 or p != q[i - 1]]
        if len(q) < 3:
            continue
        def z(v):
            t = f"{v / 10:.1f}".rstrip("0").rstrip(".")
            return t.replace("0.", ".", 1) if t.startswith("0.") else t.replace("-0.", "-.", 1)
        s = f"M{z(q[0][0])} {z(q[0][1])}"
        for (ax, ay), (bx, by) in zip(q, q[1:]):
            dx, dy = bx - ax, by - ay
            s += "l" + z(dx) + ("" if dy < 0 else " ") + z(dy)
        teile.append(s + "z")
    return "".join(teile)


def _innen(px, py, r):
    drin = False
    for i in range(len(r)):
        (x1, y1), (x2, y2) = r[i - 1], r[i]
        if (y1 > py) != (y2 > py) and px < x1 + (py - y1) * (x2 - x1) / (y2 - y1):
            drin = not drin
    return drin


def _abstand_rand(px, py, r):
    best = float("inf")
    for i in range(len(r)):
        (x1, y1), (x2, y2) = r[i - 1], r[i]
        dx, dy = x2 - x1, y2 - y1
        t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / (dx * dx + dy * dy)))
        best = min(best, math.hypot(px - x1 - t * dx, py - y1 - t * dy))
    return best


def _beschriftungspunkt(ringe):
    """Punkt tief im Inneren des größten Rings (Raster-Suche, gut genug für Beschriftungen)."""
    r = max(ringe, key=lambda x: abs(_flaeche(x)))
    xs, ys = [p[0] for p in r], [p[1] for p in r]
    best, bp = -1.0, (sum(xs) / len(xs), sum(ys) / len(ys))
    n = 24
    for i in range(n + 1):
        for j in range(n + 1):
            px = min(xs) + (max(xs) - min(xs)) * i / n
            py = min(ys) + (max(ys) - min(ys)) * j / n
            if _innen(px, py, r):
                d = _abstand_rand(px, py, r)
                if d > best:
                    best, bp = d, (px, py)
    return [round(bp[0], 1), round(bp[1], 1)], round(best, 1)


def baue_karte(geojson):
    """Natural-Earth-GeoJSON -> {viewBox, laender: {ISO2: {d, mitte, platz}}, kontext, quelle}."""
    x0, y1, s, b, h = _rahmen()
    toleranz = 0.45
    laender, kontext = {}, []
    for f in (geojson or {}).get("features", []):
        p = f.get("properties") or {}
        iso = p.get("ISO_A2_EH") or p.get("ISO_A2")
        if iso == "AX":
            iso = "FI"                       # Åland gehört zu Finnland
        g = f.get("geometry") or {}
        polys = g.get("coordinates") or []
        if g.get("type") == "Polygon":
            polys = [polys]
        elif g.get("type") != "MultiPolygon":
            continue
        ringe = []
        for poly in polys:
            for ring in poly:
                if not ring:
                    continue
                lons = [c[0] for c in ring]
                lats = [c[1] for c in ring]
                if max(lats) < 25 or min(lats) > 75 or max(lons) < -35 or min(lons) > 60:
                    continue
                pts = [projiziere(lo, la) for lo, la in zip(lons, lats)]
                pts = [((px - x0) * s, (y1 - py) * s) for px, py in pts]
                pts = _clip(pts, b, h)
                if len(pts) < 3:
                    continue
                pts = _vereinfache(pts + [pts[0]], toleranz)[:-1]
                if len(pts) >= 3 and (abs(_flaeche(pts)) >= 1.5 or (iso in KLEIN and iso in NAME)):
                    ringe.append(pts)
        if not ringe:
            continue
        if iso in NAME:
            laender.setdefault(iso, []).extend(ringe)
        else:
            kontext.extend(ringe)
    aus = {}
    for iso, ringe in laender.items():
        mitte, platz = _beschriftungspunkt(ringe)
        aus[iso] = {"d": _pfad(ringe), "mitte": mitte, "platz": platz}
    return {"viewBox": f"0 0 {round(b)} {round(h)}", "laender": aus, "kontext": _pfad(kontext),
            "quelle": "Natural Earth 1:50m Admin 0 Countries (gemeinfrei), " + NE_URL,
            "projektion": f"Lambert flächentreu, Mitte {PROJ_MITTE[0]}° O / {PROJ_MITTE[1]}° N, vereinfacht"}


def karte_ok(karte):
    return (isinstance(karte, dict) and isinstance(karte.get("laender"), dict)
            and all(isinstance(karte["laender"].get(i), dict) and karte["laender"][i].get("d") for i in ISO2)
            and re.fullmatch(r"0 0 \d+ \d+", str(karte.get("viewBox", ""))) is not None)


def lade_karte(neu=False):
    """Fertige Karte aus laender/karte.json (im Projekt gespeichert). Nur wenn sie fehlt oder neu=True,
    wird Natural Earth geladen (Rohdatei in cache/laender/)."""
    karte = lies_json(KARTE_DATEI)
    if karte_ok(karte) and not neu:
        return karte, "gespeichert"
    roh_pfad = os.path.join(CACHE_L, "ne_50m_admin_0_countries.geojson")
    roh = lies_json(roh_pfad)
    if not roh:
        try:
            roh = json.loads(_hole_text(NE_URL))
            schreib_json(roh_pfad, roh)
        except Exception as e:            # noqa: BLE001
            return (karte if karte_ok(karte) else None), f"Natural Earth nicht erreichbar ({e})"
    neu_karte = baue_karte(roh)
    if not karte_ok(neu_karte):
        fehlt = [i for i in ISO2 if i not in neu_karte.get("laender", {})]
        return (karte if karte_ok(karte) else None), f"Karte unvollständig, fehlt: {', '.join(fehlt)}"
    os.makedirs(LAENDER_ORDNER, exist_ok=True)
    with open(KARTE_DATEI, "w", encoding="utf-8") as f:
        json.dump(neu_karte, f, ensure_ascii=False, separators=(",", ":"))
    return neu_karte, "neu gebaut"


# ---------------------------------------------------------------- Seite bauen (ausgabe/laender.html)

def e(x):
    return html.escape("" if x is None else str(x), quote=True)


QUELLE_ZEICHEN = {"weltbank": ("W", "Weltbank"), "ons": ("O", "ONS, britisches Statistikamt"),
                  "imf": ("I", "IMF World Economic Outlook – Schulden nach IMF-Definition (Gesamtstaat brutto), "
                              "nicht nach EU-Regel (Maastricht) – mit den EU-Ländern nur eingeschränkt vergleichbar")}
KI_WORT = {-2: "deutlich negativ", -1: "eher negativ", 0: "neutral", 1: "eher positiv", 2: "deutlich positiv"}
PFEIL = {-2: "▼▼", -1: "▼", 0: "●", 1: "▲", 2: "▲▲"}
# Feste Hinweise zum Steuersystem (Aufbau, keine Zahlen) – gelten unabhängig von der Recherche
STEUER_FUSSNOTEN = {
    "CH": {"einkommensteuer_spitze_prozent": "Spitzensteuer = nur der Satz des Bundes. Kanton und Gemeinde erheben "
                                             "zusätzlich eigene Einkommensteuern – die Gesamtbelastung ist deutlich höher.",
           "koerperschaftsteuer_prozent": "Firmensteuer = oberes Ende einer Spanne – die Gewinnsteuer hängt stark vom "
                                          "Kanton ab."},
}

EBENEN = [
    {"key": "lebensqualitaet", "emoji": "😊", "titel": "Lebensqualität", "einheit": "von 100", "stellen": 0,
     "richtung": "hoch_gut", "dom": [30, 90], "quelle": "statistik",
     "hilfe": "Unser Index aus Lebenszufriedenheit, Lebenserwartung und HDI (Formel unten auf der Seite)."},
    {"key": "ki_gesamt", "emoji": "🤖", "titel": "KI-Einschätzung", "einheit": "von −2 bis +2", "stellen": 0,
     "richtung": "hoch_gut", "dom": [-2, 2], "quelle": "recherche",
     "hilfe": "Gesamturteil der Recherche-Agenten aus Nachrichten über Politik, Wirtschaft und Gesellschaft. "
              "Nur Skeptiker-geprüfte Länder bekommen eine Farbe. Analyse, keine Prognose."},
    {"key": "politische_stabilitaet", "emoji": "🏛️", "titel": "Politische Stabilität", "einheit": "von 5",
     "stellen": 0, "richtung": "hoch_gut", "dom": [1, 5], "quelle": "recherche",
     "hilfe": "Wie fest sitzt die Regierung, wie ruhig ist die Politik? 1 = sehr unruhig, 5 = sehr stabil "
              "(Einschätzung der Agenten, Skeptiker-geprüft)."},
    {"key": "inflation", "emoji": "📈", "titel": "Inflation", "einheit": "%", "stellen": 1,
     "richtung": "niedrig_gut", "quelle": "statistik", "hilfe": KZ["inflation"]["hilfe"]},
    {"key": "arbeitslosigkeit", "emoji": "👷", "titel": "Arbeitslosigkeit", "einheit": "%", "stellen": 1,
     "richtung": "niedrig_gut", "quelle": "statistik", "hilfe": KZ["arbeitslosigkeit"]["hilfe"]},
    {"key": "pl_lebensmittel", "emoji": "🛒", "titel": "Preise Lebensmittel", "einheit": "EU = 100", "stellen": 0,
     "richtung": "neutral", "woerter": ["günstiger", "teurer"], "quelle": "statistik",
     "hilfe": KZ["pl_lebensmittel"]["hilfe"]},
    {"key": "pl_wohnen", "emoji": "🏠", "titel": "Preise Wohnen", "einheit": "EU = 100", "stellen": 0,
     "richtung": "neutral", "woerter": ["günstiger", "teurer"], "quelle": "statistik",
     "hilfe": KZ["pl_wohnen"]["hilfe"]},
    {"key": "mwst_standard_prozent", "emoji": "💶", "titel": "Mehrwertsteuer", "einheit": "%", "stellen": 1,
     "richtung": "neutral", "woerter": ["niedriger", "höher"], "quelle": "steuern",
     "hilfe": "Normaler Mehrwertsteuer-Satz (auf die meisten Einkäufe). Aus der Agenten-Recherche mit Quelle; "
              "Farbe nur, wenn Skeptiker-geprüft."},
    {"key": "einkommensteuer_spitze_prozent", "emoji": "💶", "titel": "Spitzensteuer", "einheit": "%",
     "stellen": 1, "richtung": "neutral", "woerter": ["niedriger", "höher"], "quelle": "steuern",
     "hilfe": "Höchster Satz der Einkommensteuer (für sehr hohe Einkommen; je nach Land ohne Gemeinde-, "
              "Kantons- oder Sozialabgaben – siehe ⓘ). Aus der Agenten-Recherche; Farbe nur, wenn Skeptiker-geprüft."},
]


def _q(text):
    """Das '?'-Zeichen mit Erklärung (wie im Dashboard)."""
    t = e(text)
    return f'<span class="q" tabindex="0" role="note" aria-label="Erklärung: {t}" data-tip="{t}">?</span>'


def _jahr_klein(w):
    p = w.get("periode") if isinstance(w, dict) else None
    return f"<small>{e(periode_text(p))}</small>" if p else ""


def _quelle_tip(w, kz_name):
    if not isinstance(w, dict) or w.get("wert") is None:
        return f"{kz_name}: keine Zahl – {(w or {}).get('grund', 'keine Quelle')}"
    teile = [f"{kz_name}: {w.get('quelle', '')}", periode_text(w.get("periode"))]
    if w.get("status"):
        teile.append(", ".join(STATUS_TEXT.get(c, c) for c in w["status"]))
    if w.get("hinweis"):
        teile.append(w["hinweis"])
    return " · ".join(t for t in teile if t)


def _steuer_notiz(iso, r, key):
    teile = [STEUER_FUSSNOTEN.get(iso, {}).get(key)]
    if r and r["steuern"].get("hinweis"):
        teile.append(r["steuern"]["hinweis"])
    return " ".join(t for t in teile if t)


def _ebenen_daten(statistik, recherche):
    """Werte je Karten-Ebene für das JavaScript: {iso: {v, t, p, q, u}}."""
    aus = []
    for eb in EBENEN:
        werte = {}
        for iso in ISO2:
            if eb["quelle"] == "statistik":
                w = statistik["laender"].get(iso, {}).get(eb["key"]) or {}
                v = zahl(w.get("wert"))
                if v is None:
                    continue
                werte[iso] = {"v": v, "t": fmt(v, eb["stellen"]), "p": periode_text(w.get("periode")),
                              "q": w.get("quelle", "")}
            else:
                r = recherche.get(iso)
                if not r:
                    continue
                quelle = r["bewertung"] if eb["quelle"] == "recherche" else r["steuern"]
                v = zahl(quelle.get(eb["key"]))
                if v is None:
                    continue
                q = "KI-Recherche" + ("" if r["zaehlt"] else " (ungeprüft)")
                notiz = _steuer_notiz(iso, r, eb["key"]) if eb["quelle"] == "steuern" else ""
                werte[iso] = {"v": v, "t": fmt(v, eb["stellen"], plus=eb["key"] == "ki_gesamt"),
                              "p": r.get("stand") or "", "q": q + (" · ⓘ " + notiz if notiz else ""),
                              "u": not r["zaehlt"]}
        gezaehlt = [w["v"] for w in werte.values() if not w.get("u")]
        dom = list(eb.get("dom") or ([min(gezaehlt), max(gezaehlt)] if gezaehlt else [0, 1]))
        if dom[0] == dom[1]:
            dom = [dom[0] - 1, dom[1] + 1]
        eu = None
        if eb["quelle"] == "statistik" and eb["key"] in statistik.get("eu", {}):
            v = zahl(statistik["eu"][eb["key"]].get("wert"))
            if v is not None:
                eu = {"v": v, "t": fmt(v, eb["stellen"])}
        aus.append({"key": eb["key"], "emoji": eb["emoji"], "titel": eb["titel"], "einheit": eb["einheit"],
                    "richtung": eb["richtung"], "dom": dom, "stellen": eb["stellen"],
                    "woerter": eb.get("woerter") or ["schlechter", "besser"], "hilfe": eb["hilfe"],
                    "quelle": eb["quelle"], "werte": werte, "eu": eu})
    return aus


def _sterne(n, gesamt=5):
    if n is None:
        return '<span class="leer">–</span>'
    return f'<span class="sterne" aria-label="{n} von {gesamt}">{"★" * n}<i>{"☆" * (gesamt - n)}</i></span>'


def _tacho(v):
    """Halbkreis-Tacho von −2 bis +2 (KI-Gesamt)."""
    farben = ["#ff4fd8", "#c46ab6", "#6b7690", "#86b844", "#a3e635"]
    teile = []
    for i, f in enumerate(farben):
        a0, a1 = math.pi * (1 - i / 5), math.pi * (1 - (i + 1) / 5)
        x0, y0 = 80 + 62 * math.cos(a0), 80 - 62 * math.sin(a0)
        x1, y1 = 80 + 62 * math.cos(a1), 80 - 62 * math.sin(a1)
        teile.append(f'<path d="M{x0:.1f} {y0:.1f}A62 62 0 0 1 {x1:.1f} {y1:.1f}" stroke="{f}" '
                     f'stroke-width="12" fill="none" opacity=".9"/>')
    if v is None:
        nadel = '<text x="80" y="74" class="tw" text-anchor="middle">?</text>'
    else:
        a = math.pi * (1 - (v + 2) / 4)
        nx, ny = 80 + 50 * math.cos(a), 80 - 50 * math.sin(a)
        nadel = (f'<line x1="80" y1="80" x2="{nx:.1f}" y2="{ny:.1f}" stroke="#fff" stroke-width="3" '
                 f'stroke-linecap="round"/><circle cx="80" cy="80" r="6" fill="#fff"/>')
    return (f'<svg class="tacho" viewBox="0 0 160 98" role="img" aria-label="KI-Gesamt {e(v)}">{"".join(teile)}'
            f'{nadel}<text x="18" y="96" class="tx" text-anchor="middle">−2</text><text x="142" y="96" class="tx" '
            f'text-anchor="middle">+2</text></svg>')


VERGLEICH = ["inflation", "arbeitslosigkeit", "bip_wachstum", "bip_kopf_kks", "schulden", "pl_gesamt",
             "pl_lebensmittel", "pl_wohnen", "lebenserwartung", "zufriedenheit"]


def _vergleich_balken(statistik, iso):
    zeilen = []
    for key in VERGLEICH:
        kz = KZ[key]
        w = statistik["laender"][iso].get(key) or {}
        v = zahl(w.get("wert"))
        euw = zahl((statistik.get("eu", {}).get(key) or {}).get("wert"))
        alle = [abs(zahl((statistik["laender"][i].get(key) or {}).get("wert")) or 0) for i in ISO2] + [abs(euw or 0)]
        m = max(alle) or 1
        if v is None:
            zeilen.append(f'<div class="vb"><span class="vl">{e(kz["name"])}</span><span class="vbar"></span>'
                          f'<span class="vw leer" data-tip="{e(_quelle_tip(w, kz["name"]))}">–</span></div>')
            continue
        farbe = "var(--cyan)"
        if euw is not None and kz["richtung"] != "neutral" and v != euw:
            besser = (v > euw) == (kz["richtung"] == "hoch_gut")
            farbe = "var(--lime)" if besser else "var(--magenta)"
        tick = f'<s style="left:{abs(euw) / m * 100:.1f}%"></s>' if euw is not None else ""
        eu_text = f'<small>EU {e(fmt(euw, kz["stellen"]))}</small>' if euw is not None else ""
        einheit = "" if kz["einheit"] == "EU=100" else kz["einheit"]
        neg = ' class="neg"' if v < 0 else ""
        zeilen.append(
            f'<div class="vb"><span class="vl">{e(kz["name"])}</span><span class="vbar">'
            f'<i{neg} style="width:{abs(v) / m * 100:.1f}%;background:{farbe}"></i>{tick}</span>'
            f'<span class="vw" data-tip="{e(_quelle_tip(w, kz["name"]))}">{e(fmt(v, kz["stellen"], key == "bip_wachstum"))}'
            f'<em>{e(einheit)}</em>{eu_text}</span></div>')
    return "".join(zeilen)


def _quellen_ref(r, idx):
    links = []
    for i in idx or []:
        q = r["quellen"][i] if i < len(r["quellen"]) else None
        if q:
            links.append(f'<a href="{e(q["url"])}" target="_blank" rel="noopener noreferrer" '
                         f'title="{e(q["titel"])}">[{i + 1}]</a>')
    return (" " + "".join(links)) if links else ""


def _detail(statistik, recherche, iso):
    st = statistik["laender"][iso]
    r = recherche.get(iso)
    lq = st.get("lebensqualitaet") or {}
    teile_namen = {"zufriedenheit": "Zufriedenheit", "lebenserwartung": "Lebenserwartung", "hdi": "HDI"}
    chips = "".join(f'<span class="chip">{teile_namen[k]} <b>{fmt(v, 0)}</b></span>'
                    for k, v in (lq.get("teile") or {}).items())
    if r:
        badge = ('<span class="tag ok">✔ Skeptiker-geprüft</span>' if r["zaehlt"] else
                 '<span class="tag warnb">⚠ ungeprüft</span>')
        if r.get("veraltet"):
            badge += ' <span class="tag warnb">veraltet</span>'
    else:
        badge = '<span class="tag dim">noch keine KI-Recherche</span>'
    h = [f'<article class="land-detail" id="d-{iso}" data-iso="{iso}" hidden>',
         f'<div class="dk"><span class="fl">{flagge(iso)}</span><div><h3>{e(NAME[iso])}</h3>'
         f'{badge}</div></div>',
         f'<div class="lqbox"><div class="lqz">{e(fmt(lq.get("wert"), 0))}<small>/100</small></div>'
         f'<div><b>😊 Lebensqualität</b>'
         + _q("Index 0–100 aus Lebenszufriedenheit, Lebenserwartung und HDI (Punkte je Teil). Formel unten auf der Seite.")
         + f'<div class="chips">{chips or "<span class=leer>zu wenig Daten</span>"}</div></div></div>']
    if r:
        reg = r["regierung"]
        h.append('<div class="box"><h4>🏛️ Regierung</h4>'
                 f'<p>{e(reg.get("regierung") or "–")}</p>'
                 f'<p class="wahl">🗳️ Nächste Wahl: <b>{e(reg.get("naechste_wahl") or "unbekannt")}</b></p>'
                 + (f'<p class="notiz">{e(reg["hinweis"])}</p>' if reg.get("hinweis") else "") + '</div>')
        if r.get("lage_zusammenfassung"):
            h.append(f'<p class="lage">{e(r["lage_zusammenfassung"])}</p>')
        b = r["bewertung"]
        ki = b.get("ki_gesamt")
        h.append(
            '<div class="box ki"><h4>🤖 KI-Einschätzung'
            + _q("Die Recherche-Agenten lesen Nachrichten und amtliche Meldungen über das Land und fassen sie "
                 "zu einem Urteil zusammen. Ein Skeptiker-Agent prüft jede Aussage und Quelle. Das ist eine "
                 "Analyse der Lage, keine Vorhersage.") + '</h4>'
            f'<div class="kigrid"><div>{_tacho(ki)}<div class="kiwort">'
            f'{e(fmt(ki, 0, plus=True) if ki is not None else "–")} · {e(KI_WORT.get(ki, "keine Angabe"))}</div></div>'
            '<div class="kiwerte">'
            f'<div>Politische Stabilität {_sterne(b.get("politische_stabilitaet"))}</div>'
            f'<div>Sozialer Frieden {_sterne(b.get("sozialer_frieden"))}</div>'
            f'<div>Wirtschaftsausblick <b class="pf{b.get("wirtschaftsausblick") or 0}">'
            f'{PFEIL.get(b.get("wirtschaftsausblick"), "–")}</b></div>'
            f'<div><span>Sicherheit der KI'
            + _q("Wie sicher sich die Agenten mit ihrem Urteil sind (1 = unsicher, 5 = sehr sicher).")
            + f'</span>{_sterne(b.get("vertrauen"))}</div></div></div>'
            + (f'<p>{e(b["begruendung"])}</p>' if b.get("begruendung") else "")
            + ('' if r["zaehlt"] else '<p class="warnz">⚠ Noch nicht vom Skeptiker geprüft – zählt nicht für die '
                                      'Karten-Farben.</p>') + '</div>')
    h.append('<div class="box"><h4>📊 Im Vergleich zur EU'
             + _q("Balken = Wert des Landes, weißer Strich = EU-Durchschnitt. Grün = besser als die EU, "
                  "Pink = schlechter, Türkis = weder gut noch schlecht (Preise). Schraffierter Balken = negativer Wert.")
             + '</h4>' + _vergleich_balken(statistik, iso) + '</div>')
    if r:
        if r["themen"]:
            li = "".join(f'<li class="w{t["wirkung"]}"><b>{e(t["thema"])}</b>'
                         + (f' – {e(t["einschaetzung"])}' if t.get("einschaetzung") else "") + '</li>'
                         for t in r["themen"])
            h.append('<div class="box"><h4>📰 Top-Themen'
                     + _q("▲ = wirkt eher positiv, ▼ = eher negativ, ● = neutral oder unklar.")
                     + f'</h4><ul class="themen">{li}</ul></div>')
        if r["risiken"] or r["chancen"]:
            h.append('<div class="zwei">'
                     '<div class="box schaden"><h4>Risiken</h4><ul class="liste minus">'
                     + "".join(f"<li>{e(x)}</li>" for x in r["risiken"]) + '</ul></div>'
                     '<div class="box gut"><h4>Chancen</h4><ul class="liste plus">'
                     + "".join(f"<li>{e(x)}</li>" for x in r["chancen"]) + '</ul></div></div>')
        if r["kosten_hinweise"]:
            h.append('<div class="box"><h4>🧾 Kosten aus den Nachrichten</h4><ul class="liste punkte">'
                     + "".join(f'<li><b>{e(k["thema"])}:</b> {e(k["text"])}{_quellen_ref(r, k["quellen_idx"])}</li>'
                               for k in r["kosten_hinweise"]) + '</ul></div>')
        stz = r["steuern"]
        notizen = [n for n in (STEUER_FUSSNOTEN.get(iso, {}).get("einkommensteuer_spitze_prozent"),
                               STEUER_FUSSNOTEN.get(iso, {}).get("koerperschaftsteuer_prozent"),
                               stz.get("hinweis")) if n]
        h.append('<div class="box"><h4>💶 Steuern' + (f' ({e(stz["stand"])})' if stz.get("stand") else "")
                 + '</h4><div class="steuern">'
                 f'<span>Mehrwertsteuer<b>{e(fmt(stz.get("mwst_standard_prozent"), 1))} %</b></span>'
                 f'<span>Spitzensteuer<b>{e(fmt(stz.get("einkommensteuer_spitze_prozent"), 1))} %</b></span>'
                 f'<span>Firmensteuer<b>{e(fmt(stz.get("koerperschaftsteuer_prozent"), 1))} %</b></span></div>'
                 + "".join(f'<p class="notiz">ⓘ {e(n)}</p>' for n in notizen)
                 + f'<p class="notiz">Quelle:{_quellen_ref(r, stz["quellen_idx"]) or " –"}</p></div>')
        qs = [(i, q) for i, q in enumerate(r["quellen"]) if q]
        h.append(f'<details class="quellen"><summary>🔗 {len(qs)} Quellen der KI-Recherche (Stand '
                 f'{e(r.get("stand") or "?")})</summary><ol>'
                 + "".join(f'<li value="{i + 1}"><a href="{e(q["url"])}" target="_blank" rel="noopener noreferrer">'
                           f'{e(q["titel"])}</a> <small>{e(q.get("datum") or "")}</small></li>' for i, q in qs)
                 + '</ol>' + (f'<p class="notiz">Skeptiker: {e(r["skeptiker_notizen"])}</p>'
                              if r.get("skeptiker_notizen") else "") + '</details>')
    else:
        h.append('<p class="notiz">Für dieses Land liegt noch keine KI-Recherche vor. Die amtlichen Zahlen '
                 'oben gelten trotzdem.</p>')
    h.append('</article>')
    return "".join(h)


def _zelle(w, stellen, kz_name, plus=False):
    v = zahl((w or {}).get("wert"))
    if v is None:
        return f'<td data-v="" class="leer" data-tip="{e(_quelle_tip(w, kz_name))}">–</td>'
    zeichen = QUELLE_ZEICHEN.get((w or {}).get("art"))
    sup = f"<sup>{zeichen[0]}</sup>" if zeichen else ""
    return (f'<td data-v="{v}" data-tip="{e(_quelle_tip(w, kz_name))}">{e(fmt(v, stellen, plus))}{sup}'
            f'{_jahr_klein(w)}</td>')


def _recherche_zelle(r, wert, stellen, name, plus=False, sterne=False, notiz=""):
    if not r or zahl(wert) is None:
        grund = "keine KI-Recherche" if not r else "kein Wert in der Recherche"
        return f'<td data-v="" class="leer" data-tip="{e(name)}: {grund}">–</td>'
    klasse = "" if r["zaehlt"] else ' class="ungeprueft"'
    tip = (f'{name}: KI-Recherche, Stand {r.get("stand") or "?"}'
           + ("" if r["zaehlt"] else " – noch NICHT Skeptiker-geprüft") + (f" · ⓘ {notiz}" if notiz else ""))
    inhalt = f'{int(wert)}<small class="in">/5</small>' if sterne else e(fmt(wert, stellen, plus))
    mark = '<sup class="i">ⓘ</sup>' if notiz else ""
    return f'<td data-v="{wert}"{klasse} data-tip="{e(tip)}">{inhalt}{mark}</td>'


def _tabelle(kopf, zeilen, tid):
    th = "".join(f'<th data-i="{i}"{" class=tl" if i == 0 else ""}>{k}</th>' for i, k in enumerate(kopf))
    return (f'<div class="tabwrap"><table class="laender sortierbar" id="{tid}"><thead><tr>{th}</tr></thead>'
            f'<tbody>{"".join(zeilen)}</tbody></table></div>')


def _land_td(iso, r):
    mark = ""
    if r and not r["zaehlt"]:
        mark = ' <span class="mini-tag" data-tip="KI-Recherche noch nicht vom Skeptiker geprüft">ungeprüft</span>'
    return (f'<td class="tl" data-v="{e(NAME[iso])}"><a href="#karte-start" class="landlink" data-iso="{iso}">'
            f'<span class="fl">{flagge(iso)}</span> {e(NAME[iso])}</a>{mark}</td>')


def _kopf(titel, hilfe):
    return f'{e(titel)}{_q(hilfe)}'


PL_SPALTEN = ("pl_gesamt", "pl_lebensmittel", "pl_wohnen", "pl_restaurants")
LAGE_SPALTEN = ["inflation", "arbeitslosigkeit", "bip_wachstum", "bip_kopf_kks", "schulden", "lebenserwartung",
                "zufriedenheit", "hdi"]


def tabellen(statistik, recherche):
    eu = statistik.get("eu", {})
    k1 = ["Land", _kopf("MwSt %", "Normaler Mehrwertsteuer-Satz (KI-Recherche mit Quelle)."),
          _kopf("Spitzensteuer %", "Höchster Einkommensteuer-Satz (KI-Recherche mit Quelle). ⓘ = Besonderheit beachten."),
          _kopf("Firmensteuer %", "Körperschaftsteuer: Steuer auf Gewinne von Firmen (KI-Recherche mit Quelle)."),
          _kopf("Preise gesamt", KZ["pl_gesamt"]["hilfe"]), _kopf("Lebensmittel", KZ["pl_lebensmittel"]["hilfe"]),
          _kopf("Wohnen", KZ["pl_wohnen"]["hilfe"]), _kopf("Restaurants", KZ["pl_restaurants"]["hilfe"])]
    z1 = ['<tr class="eu"><td class="tl" data-v="">🇪🇺 EU-Durchschnitt</td><td data-v="">–</td><td data-v="">–</td>'
          '<td data-v="">–</td>' + "".join(_zelle(eu.get(k), 0, KZ[k]["name"]) for k in PL_SPALTEN) + '</tr>']
    for iso in ISO2:
        r, st = recherche.get(iso), statistik["laender"][iso]
        stz = r["steuern"] if r else {}
        z1.append(f'<tr data-iso="{iso}">' + _land_td(iso, r)
                  + "".join(_recherche_zelle(r, stz.get(k), 1, n, notiz=_steuer_notiz(iso, r, k) if r else "")
                            for k, n in (("mwst_standard_prozent", "MwSt"),
                                         ("einkommensteuer_spitze_prozent", "Spitzensteuer"),
                                         ("koerperschaftsteuer_prozent", "Firmensteuer")))
                  + "".join(_zelle(st.get(k), 0, KZ[k]["name"]) for k in PL_SPALTEN) + '</tr>')
    namen = {"inflation": "Inflation %", "arbeitslosigkeit": "Arbeitslos %", "bip_wachstum": "Wachstum %",
             "bip_kopf_kks": "BIP/Kopf (KKS)", "schulden": "Schulden % BIP", "lebenserwartung": "Lebenserw. Jahre",
             "zufriedenheit": "Zufrieden 0–10", "hdi": "HDI"}
    k2 = ["Land"] + [_kopf(namen[k], KZ[k]["hilfe"]) for k in LAGE_SPALTEN] + [
        _kopf("Lebens­qualität", "Unser Index 0–100 (Formel unten)."),
        _kopf("Stabilität", "Politische Stabilität 1–5 (KI-Recherche)."),
        _kopf("KI-Gesamt", "Gesamturteil der Agenten −2 bis +2 (KI-Recherche, keine Prognose).")]
    z2 = ['<tr class="eu"><td class="tl" data-v="">🇪🇺 EU-Durchschnitt</td>'
          + "".join(_zelle(eu.get(k), KZ[k]["stellen"], KZ[k]["name"], plus=k == "bip_wachstum") for k in LAGE_SPALTEN)
          + '<td data-v="">–</td><td data-v="">–</td><td data-v="">–</td></tr>']
    teile_namen = {"zufriedenheit": "Zufriedenheit", "lebenserwartung": "Lebenserwartung", "hdi": "HDI"}
    for iso in ISO2:
        r, st = recherche.get(iso), statistik["laender"][iso]
        b = r["bewertung"] if r else {}
        lq = st.get("lebensqualitaet") or {}
        if lq.get("wert") is not None:
            tip = "Lebensqualität aus: " + ", ".join(f"{teile_namen[k]} {fmt(v, 0)} P." for k, v in lq["teile"].items())
            lq_td = (f'<td data-v="{lq["wert"]}" data-tip="{e(tip)}"><b>{fmt(lq["wert"], 0)}</b>'
                     + ('<small>2 von 3</small>' if len(lq["teile"]) == 2 else "") + '</td>')
        else:
            lq_td = f'<td data-v="" class="leer" data-tip="Lebensqualität: {e(lq.get("grund", "keine Daten"))}">–</td>'
        z2.append(f'<tr data-iso="{iso}">' + _land_td(iso, r)
                  + "".join(_zelle(st.get(k), KZ[k]["stellen"], KZ[k]["name"], plus=k == "bip_wachstum")
                            for k in LAGE_SPALTEN)
                  + lq_td
                  + _recherche_zelle(r, b.get("politische_stabilitaet"), 0, "Stabilität", sterne=True)
                  + _recherche_zelle(r, b.get("ki_gesamt"), 0, "KI-Gesamt", plus=True) + '</tr>')
    return _tabelle(k1, z1, "t-kosten"), _tabelle(k2, z2, "t-lage")


def _karte_svg(karte):
    vb = karte["viewBox"]
    b, h = (int(x) for x in vb.split()[2:])
    pfade, texte, kreise = [], [], []
    for iso in ISO2:
        k = karte["laender"].get(iso) or {}
        if not k.get("d"):
            continue
        pfade.append(f'<path class="land" data-iso="{iso}" d="{e(k["d"])}"></path>')
        mx, my = (k.get("mitte") or [0, 0])[:2]
        if iso in KLEIN:
            kreise.append(f'<circle class="land klein" data-iso="{iso}" cx="{mx}" cy="{my}" r="8"></circle>')
            texte.append(f'<text x="{mx + 12}" y="{my + 4}" class="kl">{iso}</text>')
        elif (k.get("platz") or 0) >= 7:
            texte.append(f'<text x="{mx}" y="{my + 4}" class="kl" text-anchor="middle">{iso}</text>')
        else:                               # kleines Land (z. B. Zypern): Beschriftung unter die Insel
            texte.append(f'<text x="{mx}" y="{my + 20}" class="kl" text-anchor="middle">{iso}</text>')
    return (f'<svg id="karte" viewBox="{e(vb)}" role="img" aria-label="Karte Europas mit 30 Ländern">'
            '<defs><pattern id="schraffur" width="7" height="7" patternUnits="userSpaceOnUse" '
            'patternTransform="rotate(45)"><rect width="7" height="7" fill="#141c2c"></rect>'
            '<line x1="0" y1="0" x2="0" y2="7" stroke="#fbbf24" stroke-width="2" opacity=".55"></line></pattern>'
            '<radialGradient id="meer" cx="45%" cy="40%" r="75%"><stop offset="0" stop-color="#0c1a30"></stop>'
            '<stop offset="1" stop-color="#060b16"></stop></radialGradient></defs>'
            f'<rect width="{b}" height="{h}" fill="url(#meer)"></rect>'
            f'<path class="kontext" d="{e(karte.get("kontext", ""))}"></path>'
            f'<g id="laender">{"".join(pfade)}{"".join(kreise)}</g>'
            f'<g class="labels" aria-hidden="true">{"".join(texte)}</g>'
            f'<rect width="{b}" height="{h}" fill="none" stroke="#1c2a44"></rect></svg>')


CSS = r"""
:root{--bg:#05080f;--panel:#0a1120;--panel2:#0e182b;--line:#1c2a44;--text:#e8f1ff;--text2:#a9bbd6;--muted:#8193b3;
--cyan:#22d3ee;--magenta:#ff4fd8;--lime:#a3e635;--amber:#fbbf24;--red:#ff5d6c;--green:#34d399;
--mono:Consolas,"Cascadia Mono","Courier New",monospace;--sans:"Segoe UI","Segoe UI Variable",Tahoma,Arial,sans-serif}
*{box-sizing:border-box}
html{background:var(--bg);scroll-behavior:smooth}
body{margin:0;color:var(--text);font:15px/1.5 var(--sans);min-height:100vh;
background:radial-gradient(1200px 600px at 15% -10%,rgba(34,211,238,.12),transparent 60%),
radial-gradient(900px 500px at 100% 0%,rgba(255,79,216,.10),transparent 60%),
linear-gradient(rgba(34,211,238,.045) 1px,transparent 1px) 0 0/32px 32px,
linear-gradient(90deg,rgba(34,211,238,.045) 1px,transparent 1px) 0 0/32px 32px,var(--bg)}
body::after{content:"";position:fixed;inset:0;pointer-events:none;z-index:50;
background:repeating-linear-gradient(0deg,rgba(255,255,255,.022) 0 1px,transparent 1px 3px)}
.wrap{max-width:1440px;margin:0 auto;padding:22px 22px 60px}
h2{font:700 15px/1.2 var(--mono);letter-spacing:.22em;text-transform:uppercase;color:var(--cyan);margin:40px 0 14px;
text-shadow:0 0 10px rgba(34,211,238,.6);display:flex;align-items:center;gap:12px}
h2::before{content:"";width:10px;height:10px;background:var(--cyan);box-shadow:0 0 10px var(--cyan);transform:rotate(45deg);flex:none}
h2::after{content:"";flex:1;height:1px;background:linear-gradient(90deg,rgba(34,211,238,.6),transparent)}
h2 small{font:400 13px var(--sans);letter-spacing:0;text-transform:none;color:var(--text2);text-shadow:none}
.cut{--c:14px;clip-path:polygon(var(--c) 0,100% 0,100% calc(100% - var(--c)),calc(100% - var(--c)) 100%,0 100%,0 var(--c))}
.frame{padding:1px;background:linear-gradient(135deg,var(--k,var(--cyan)),rgba(120,150,200,.18) 30%,rgba(120,150,200,.18) 70%,var(--k,var(--cyan)))}
.frame>.inner{background:linear-gradient(180deg,var(--panel2),var(--panel));padding:16px 18px;height:100%}
.top{display:grid;grid-template-columns:1fr auto;gap:16px;align-items:end;margin-bottom:14px}
.logo{font:800 38px/1.08 var(--mono);letter-spacing:.12em;color:#fff;margin:0;
text-shadow:0 0 6px rgba(34,211,238,.9),0 0 22px rgba(34,211,238,.55),0 0 44px rgba(255,79,216,.35)}
.logo span{color:var(--cyan)}
.mission{font:600 13.5px var(--mono);letter-spacing:.22em;color:var(--magenta);text-transform:uppercase;margin-top:10px;text-shadow:0 0 8px rgba(255,79,216,.6)}
.nav{text-align:right}
.nav a{display:inline-block;margin:0 0 6px 8px;color:var(--cyan);text-decoration:none;font:700 12px var(--mono);letter-spacing:.14em;
text-transform:uppercase;border:1px solid rgba(34,211,238,.5);padding:3px 9px}
.nav a.m{color:var(--magenta);border-color:rgba(255,79,216,.5)}
.nav a:hover{background:rgba(34,211,238,.12);text-shadow:0 0 8px var(--cyan)}
.status{font:13px var(--mono);color:var(--text2);letter-spacing:.04em;display:flex;flex-wrap:wrap;gap:6px 22px;align-items:center;
border-top:1px solid var(--line);border-bottom:1px solid var(--line);padding:8px 0}
.status b{color:var(--text)}
.status .on{color:var(--green);text-shadow:0 0 8px var(--green);font-weight:700}
.status .off{color:var(--amber);font-weight:700}
.drei{display:grid;grid-template-columns:repeat(3,1fr);gap:16px;margin-top:18px}
.drei .inner{display:flex;gap:12px;align-items:flex-start}
.drei .big{font-size:30px;line-height:1}
.drei p{margin:2px 0 0;font-size:14px;color:var(--text2)}
.drei b{color:var(--text)}
.ebenen{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 12px}
.ebenen button{background:rgba(255,255,255,.03);border:1px solid var(--line);color:var(--text2);font:700 13px var(--sans);
padding:7px 14px;cursor:pointer;clip-path:polygon(8px 0,100% 0,calc(100% - 8px) 100%,0 100%);transition:all .15s}
.ebenen button:hover{color:var(--text);border-color:var(--cyan);background:rgba(34,211,238,.08)}
.ebenen button.an{background:var(--cyan);color:#05080f;border-color:var(--cyan);box-shadow:0 0 14px rgba(34,211,238,.6)}
.kartenbereich{display:grid;grid-template-columns:minmax(0,1fr) 450px;gap:20px;align-items:start}
.kartespalte>.inner{padding:12px}
#karte{width:100%;height:auto;display:block}
#karte .kontext{fill:#232d42;stroke:#34405a;stroke-width:.6}
#karte .land{stroke:#05080f;stroke-width:.8;stroke-linejoin:round;cursor:pointer;transition:fill .35s}
#karte .land:hover{stroke:var(--cyan);stroke-width:2}
#karte .land.sel{stroke:#fff;stroke-width:2.4}
#karte .klein{stroke:#e8f1ff;stroke-width:1.2}
#karte .kl{font:700 10.5px var(--mono);fill:#fff;paint-order:stroke;stroke:#05080f;stroke-width:3px;stroke-linejoin:round;pointer-events:none;letter-spacing:.04em}
.legende{display:flex;align-items:center;gap:10px 16px;flex-wrap:wrap;margin:22px 2px 2px;font:12.5px var(--mono);color:var(--text2)}
.legende .skala{position:relative;flex:1;min-width:260px;max-width:480px}
.legende .verlauf{height:12px;clip-path:polygon(0 0,100% 0,calc(100% - 6px) 100%,0 100%)}
.legende .zahlen{display:flex;justify-content:space-between;margin-top:3px}
.legende .eu{position:absolute;top:-4px;width:2px;height:20px;background:#fff;box-shadow:0 0 6px #fff}
.legende .eu b{position:absolute;top:-17px;left:50%;transform:translateX(-50%);font-size:11px;color:#fff;white-space:nowrap}
.legende .kasten{display:inline-flex;align-items:center;gap:6px}
.legende .kasten i{display:inline-block;width:16px;height:12px;border:1px solid #2a3650}
.ebene-erkl{margin:8px 2px 0;font-size:13.5px;color:var(--text2)}
.ebene-erkl b{color:var(--text)}
.detail{position:sticky;top:12px;max-height:min(calc(100vh - 24px),1240px);overflow-y:auto;scrollbar-width:thin;scrollbar-color:#2a3a5c transparent}
.detail>.inner{padding:16px 18px}
.land-detail h3{margin:0;font:800 22px/1.2 var(--sans)}
.dk{display:flex;gap:12px;align-items:center;margin-bottom:10px}
.dk .fl{font-size:40px;line-height:1}
.iso{font:700 12px var(--mono);color:var(--muted);letter-spacing:.14em;margin-right:4px}
.tag{display:inline-block;padding:1px 7px;font:700 11px var(--mono);letter-spacing:.06em;border:1px solid currentColor;margin-top:3px}
.tag.ok{color:var(--green)}.tag.warnb{color:var(--amber)}.tag.dim{color:var(--muted)}
.mini-tag{font:700 9.5px var(--mono);color:var(--amber);border:1px solid rgba(251,191,36,.6);padding:0 4px;margin-left:4px;letter-spacing:.04em;vertical-align:1px}
.lqbox{display:flex;gap:14px;align-items:center;padding:10px 12px;margin-bottom:10px;background:rgba(163,230,53,.06);border-left:3px solid var(--lime)}
.lqz{font:800 40px/1 var(--mono);color:var(--lime);text-shadow:0 0 14px rgba(163,230,53,.5);white-space:nowrap}
.lqz small{font-size:14px;color:var(--text2);text-shadow:none}
.chips{display:flex;flex-wrap:wrap;gap:5px;margin-top:5px}
.chip{font:11.5px var(--mono);color:var(--text2);border:1px solid var(--line);padding:1px 6px}
.chip b{color:var(--text)}
.box{background:rgba(255,255,255,.03);border-left:3px solid var(--k,var(--cyan));padding:9px 12px;margin:10px 0}
.box h4{margin:0 0 6px;font:700 11.5px var(--mono);letter-spacing:.16em;text-transform:uppercase;color:var(--text2);display:flex;align-items:center}
.box p{margin:5px 0;font-size:13.5px}
.box.schaden{--k:var(--red)}.box.gut{--k:var(--lime)}.box.ki{--k:var(--magenta)}
.wahl b{color:var(--amber);font-family:var(--mono)}
.warnz{color:var(--amber);font-size:12.5px!important}
.lage{font-size:14px;color:var(--text);margin:8px 0;padding-left:12px;border-left:1px dashed #33476e}
.notiz{font-size:12.5px;color:var(--muted)}
.kigrid{display:grid;grid-template-columns:150px 1fr;gap:12px;align-items:center}
.tacho{width:150px;height:auto;display:block}
.tacho .tx{fill:var(--text2);font:11px var(--mono)}
.tacho .tw{fill:var(--text2);font:700 22px var(--mono)}
.kiwort{text-align:center;font:700 12.5px var(--mono);color:var(--text);margin-top:2px}
.kiwerte{display:grid;gap:6px;font-size:13px;color:var(--text2)}
.kiwerte>div{display:flex;justify-content:space-between;gap:8px;align-items:center}
.kiwerte>div>span:first-child{display:inline-flex;align-items:center}
.sterne{color:var(--lime);letter-spacing:2px;font-size:14px;text-shadow:0 0 6px rgba(163,230,53,.5);white-space:nowrap}
.sterne i{font-style:normal;color:#3a4766;text-shadow:none}
.pf1,.pf2{color:var(--lime)}.pf-1,.pf-2{color:var(--magenta)}.pf0{color:var(--muted)}
.vb{display:grid;grid-template-columns:148px 1fr 86px;gap:8px;align-items:center;font-size:12.5px;padding:2px 0}
.vl{color:var(--text2)}
.vbar{position:relative;height:10px;background:#141e33}
.vbar i{position:absolute;left:0;top:0;bottom:0;opacity:.9}
.vbar i.neg{background-image:repeating-linear-gradient(135deg,rgba(0,0,0,.5) 0 3px,transparent 3px 6px)!important}
.vbar s{position:absolute;top:-3px;bottom:-3px;width:2px;margin-left:-1px;background:#fff;box-shadow:0 0 5px #fff;text-decoration:none}
.vw{font:700 12.5px var(--mono);text-align:right;color:var(--text);cursor:help;line-height:1.15}
.vw em{font-style:normal;font-weight:400;color:var(--muted);font-size:10.5px;margin-left:2px}
.vw small{display:block;font-weight:400;color:var(--muted);font-size:10.5px}
.themen{list-style:none;margin:0;padding:0;font-size:13px}
.themen li{padding:4px 0 4px 20px;position:relative;border-bottom:1px dashed rgba(51,71,110,.6)}
.themen li:last-child{border-bottom:0}
.themen li::before{position:absolute;left:2px;top:6px;font-size:11px}
.themen li.w1::before{content:"▲";color:var(--lime)}.themen li.w-1::before{content:"▼";color:var(--magenta)}
.themen li.w0::before{content:"●";color:var(--muted)}
.zwei{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.zwei .box{margin:0}
.liste{margin:0;padding:0;list-style:none;font-size:13px}
.liste li{padding:3px 0 3px 18px;position:relative}
.liste.plus li::before{content:"▲";position:absolute;left:1px;color:var(--lime);font-size:10px;top:6px}
.liste.minus li::before{content:"▼";position:absolute;left:1px;color:var(--red);font-size:10px;top:6px}
.liste.punkte li::before{content:"◆";position:absolute;left:1px;color:var(--cyan);font-size:10px;top:6px}
.liste a,.quellen a,.notiz a{color:var(--cyan);text-decoration:none}
.liste a:hover,.quellen a:hover{text-decoration:underline}
.steuern{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}
.steuern span{font-size:12px;color:var(--text2);background:rgba(255,255,255,.03);padding:6px 8px}
.steuern b{display:block;font:700 18px var(--mono);color:var(--text)}
.quellen{margin-top:10px;font-size:12.5px}
.quellen summary{cursor:pointer;color:var(--cyan);font:700 12px var(--mono);letter-spacing:.06em}
.quellen ol{padding-left:26px;margin:6px 0}
.quellen li{margin:3px 0;word-break:break-word}
.quellen li small{color:var(--muted)}
.rangliste{display:grid;grid-template-columns:1fr 1fr;grid-auto-flow:column;gap:1px 26px;margin-top:6px}
.rr{display:grid;grid-template-columns:22px 178px 1fr 62px;gap:8px;align-items:center;font-size:12.5px;padding:2px 4px;cursor:pointer}
.rr:hover,.rr.sel{background:rgba(34,211,238,.10)}
.rr.sel{outline:1px solid rgba(34,211,238,.5)}
.rr .rn{font:700 11px var(--mono);color:var(--muted);text-align:right}
.rr .rl{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.rr .rb{height:10px;background:#111a2c;position:relative}
.rr .rb i{position:absolute;left:0;top:0;bottom:0}
.rr .rv{font:700 12.5px var(--mono);text-align:right}
.rr.eu{color:#fff;cursor:default;font-weight:700}
.rr.eu .rb i{background:repeating-linear-gradient(90deg,#fff 0 4px,transparent 4px 7px)}
.rr.u .rl,.rr.u .rv{color:var(--amber)}
.rr.leer .rv,.rr.leer .rl{color:var(--muted)}
.tabwrap{max-height:80vh;overflow:auto;border:1px solid var(--line);background:rgba(10,17,32,.85)}
table.laender{width:100%;border-collapse:separate;border-spacing:0;font-size:13px;white-space:nowrap}
table.laender th{position:sticky;top:0;z-index:2;background:#0f1b30;color:var(--cyan);font:700 11px var(--mono);letter-spacing:.05em;
text-transform:uppercase;text-align:right;padding:9px 8px;border-bottom:1px solid var(--cyan);cursor:pointer;user-select:none;white-space:normal;vertical-align:bottom;line-height:1.3}
table.laender th.tl,table.laender td.tl{text-align:left}
table.laender th:hover{color:#fff}
table.laender th.auf::after{content:" ▲";color:var(--lime)}
table.laender th.ab::after{content:" ▼";color:var(--lime)}
table.laender td{padding:6px 8px;border-bottom:1px solid var(--line);text-align:right;font-family:var(--mono);vertical-align:top}
table.laender td small{display:block;font-size:10px;color:var(--muted);line-height:1.15}
table.laender td small.in{display:inline;font-size:11px}
table.laender td sup{color:var(--amber);font-size:9px;margin-left:1px}
table.laender td sup.i{color:var(--cyan);font-size:10px}
table.laender td.tl{font-family:var(--sans)}
table.laender td.leer{color:var(--muted)}
table.laender td.ungeprueft{color:var(--amber);font-style:italic}
table.laender tbody tr:hover td{background:rgba(34,211,238,.07)}
table.laender tr.eu td{background:#131f36;color:#fff;font-weight:700}
table.laender tr.sel td{background:rgba(163,230,53,.10)}
.landlink{color:var(--text);text-decoration:none}
.landlink:hover{color:var(--cyan)}
.fussnote{font-size:12.5px;color:var(--muted);margin:8px 2px 0;line-height:1.55}
.fussnote b{color:var(--text2)}
.formel{font:14px/1.7 var(--sans);color:var(--text)}
.formel code{color:var(--lime);font-family:var(--mono)}
.formel table{border-collapse:collapse;margin:8px 0;font:13px var(--mono)}
.formel td,.formel th{border:1px solid var(--line);padding:4px 12px;text-align:left}
.formel th{color:var(--cyan)}
.formtab{overflow-x:auto;max-width:100%}
@media (max-width:600px){.formel td,.formel th{padding:4px 7px;white-space:normal}}
.ehrlich{display:grid;grid-template-columns:repeat(2,1fr);gap:14px}
.ehrlich .inner{border-left:4px solid var(--amber);background:repeating-linear-gradient(135deg,rgba(251,191,36,.05) 0 12px,transparent 12px 24px),var(--panel)}
.ehrlich h3{margin:0 0 6px;font:700 13px var(--mono);letter-spacing:.12em;text-transform:uppercase;color:var(--amber)}
.ehrlich p{margin:0;font-size:14px;color:var(--text2)}
.ehrlich b{color:var(--text)}
.qliste{font-size:12.5px;color:var(--text2);columns:2;column-gap:28px;padding-left:18px}
.qliste li{break-inside:avoid;margin-bottom:7px}
.qliste a{color:var(--cyan);word-break:break-all;text-decoration:none}
.qliste .w{color:var(--amber)}
.disclaimer{margin-top:34px;padding:14px 18px;border:1px solid rgba(251,191,36,.5);color:var(--amber);font:700 13.5px var(--mono);letter-spacing:.08em;text-align:center}
.leer{color:var(--muted)}
.q{display:inline-grid;place-items:center;width:17px;height:17px;border-radius:50%;border:1px solid var(--cyan);color:var(--cyan);
font:700 10.5px/1 var(--mono);cursor:help;margin-left:5px;vertical-align:1px;letter-spacing:0;text-transform:none;text-shadow:none;flex:none}
.q:hover,.q:focus{background:var(--cyan);color:#05080f;outline:none;box-shadow:0 0 10px var(--cyan)}
#tip{position:fixed;z-index:100;pointer-events:none;opacity:0;white-space:pre-line;background:rgba(5,8,15,.96);left:0;top:0;
border:1px solid var(--cyan);box-shadow:0 0 14px rgba(34,211,238,.45);color:var(--text);font:12.5px/1.45 var(--mono);padding:8px 10px;max-width:340px}
@media (max-width:640px){.logo{font-size:24px}.mission{letter-spacing:.08em;font-size:12px}.wrap{padding:14px 10px 40px}
.rr{grid-template-columns:22px minmax(0,1fr) 60px 52px}.vb{grid-template-columns:104px minmax(0,1fr) 78px}
.kigrid{grid-template-columns:1fr}.tacho{margin:0 auto}.zwei,.steuern{grid-template-columns:1fr}.legende .skala{min-width:0;flex-basis:100%}}
@media (max-width:1150px){.kartenbereich{grid-template-columns:minmax(0,1fr)}.drei>*,.ehrlich>*{min-width:0}.detail{position:static;max-height:none}
.rangliste{grid-template-columns:1fr;grid-auto-flow:row}.drei,.ehrlich{grid-template-columns:1fr}.qliste{columns:1}
.top{grid-template-columns:1fr}.nav{text-align:left}.nav a{margin:0 8px 6px 0}}
"""

JS = r"""
(function(){
const D=JSON.parse(document.getElementById('daten').textContent);
const $=s=>document.querySelector(s), $$=s=>Array.from(document.querySelectorAll(s));
const tip=$('#tip'), LEER='#141c2c';
const DIV=['#ff4fd8','#6b7690','#a3e635'], SEQ=['#0d3442','#1a8ca6','#8cf0ff'];
function hex(c){return [1,3,5].map(i=>parseInt(c.substr(i,2),16));}
function mix(a,b,t){const x=hex(a),y=hex(b);return '#'+x.map((v,i)=>Math.round(v+(y[i]-v)*t).toString(16).padStart(2,'0')).join('');}
function skala(st,t){t=Math.max(0,Math.min(1,t));const n=st.length-1,i=Math.min(n-1,Math.floor(t*n));return mix(st[i],st[i+1],t*n-i);}
function farbe(eb,v){const t=(v-eb.dom[0])/(eb.dom[1]-eb.dom[0]);
  if(eb.richtung==='neutral')return skala(SEQ,t);return skala(DIV,eb.richtung==='niedrig_gut'?1-t:t);}
function guete(eb,v){return eb.richtung==='niedrig_gut'?-v:v;}
function esc(s){return String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));}
function fmt(v,eb){let t=Math.abs(v).toFixed(eb.stellen).replace('.',',');
  if(v<0&&Number(t.replace(',','.'))!==0)t='−'+t;else if(eb.key==='ki_gesamt'&&v>0)t='+'+t;return t;}
let ebene=D.ebenen[0], auswahl=D.start;
function zeigeTip(h,ev){tip.innerHTML=h;tip.style.opacity=1;const w=tip.offsetWidth,hh=tip.offsetHeight;
  let x=ev.clientX+16,y=ev.clientY+16;if(x+w>innerWidth-8)x=ev.clientX-w-16;if(y+hh>innerHeight-8)y=ev.clientY-hh-16;
  tip.style.left=Math.max(4,x)+'px';tip.style.top=Math.max(4,y)+'px';}
function versteckeTip(){tip.style.opacity=0;}
function rang(eb){const l=Object.entries(eb.werte).filter(([i,w])=>!w.u)
  .sort((a,b)=>eb.richtung==='neutral'?a[1].v-b[1].v:guete(eb,b[1].v)-guete(eb,a[1].v));
  const r={};let platz=0,vorher=null;l.forEach(([i,w],n)=>{if(w.v!==vorher){platz=n+1;vorher=w.v;}r[i]=platz;});return [r,l.length];}
function faerben(){
  const [r]=rang(ebene);
  $$('#karte .land').forEach(p=>{const w=ebene.werte[p.dataset.iso];
    p.style.fill=!w?LEER:(w.u?'url(#schraffur)':farbe(ebene,w.v));});
  $$('.ebenen button').forEach(b=>b.classList.toggle('an',b.dataset.key===ebene.key));
  const stops=[];for(let i=0;i<=8;i++)stops.push(farbe(ebene,ebene.dom[0]+(ebene.dom[1]-ebene.dom[0])*i/8));
  let eu='';if(ebene.eu){const t=(ebene.eu.v-ebene.dom[0])/(ebene.dom[1]-ebene.dom[0]);
    if(t>=0&&t<=1)eu=`<span class="eu" style="left:calc(${(t*100).toFixed(1)}% - 1px)"><b>EU ${esc(ebene.eu.t)}</b></span>`;}
  const neutral=ebene.richtung==='neutral', tief=ebene.richtung==='niedrig_gut';
  const links=neutral?ebene.woerter[0]:(tief?'besser':'schlechter'), rechts=neutral?ebene.woerter[1]:(tief?'schlechter':'besser');
  const ki=ebene.quelle!=='statistik';
  $('#legende').innerHTML=`<b style="color:var(--text)">${ebene.emoji} ${esc(ebene.titel)}</b>`+
    `<div class="skala">${eu}<div class="verlauf" style="background:linear-gradient(90deg,${stops.join(',')})"></div>`+
    `<div class="zahlen"><span>${esc(fmt(ebene.dom[0],ebene))} · ${links}</span><span>${rechts} · ${esc(fmt(ebene.dom[1],ebene))}</span></div></div>`+
    `<span class="kasten"><i style="background:${LEER}"></i>keine Daten</span>`+
    (ki?`<span class="kasten"><i style="background:repeating-linear-gradient(45deg,#141c2c 0 3px,#9a7420 3px 5px)"></i>ungeprüft</span>`:'');
  const anzahl=Object.values(ebene.werte).filter(w=>!w.u).length, ungeprueft=Object.values(ebene.werte).filter(w=>w.u).length;
  $('#ebene-erkl').innerHTML=`<b>${esc(ebene.titel)} (${esc(ebene.einheit)}):</b> ${esc(ebene.hilfe)} <span class="notiz">– ${anzahl} von 30 Ländern mit Farbe${ungeprueft?`, ${ungeprueft} noch ungeprüft`:''}.</span>`;
  rangliste(r);
}
function rangliste(r){
  // Balkenlänge ab der Null bzw. ab dem unteren Skalenende (KI-Wert −2 = leer, 0 = halb, +2 = voll)
  const eb=ebene, lo=Math.min(0,eb.dom[0]), vals=Object.values(eb.werte).filter(w=>!w.u).map(w=>w.v);
  const hi=Math.max(lo+1e-9,eb.dom[1],...vals,eb.eu?eb.eu.v:lo), bw=v=>((v-lo)/(hi-lo)*100).toFixed(1);
  const ok=D.iso.filter(i=>eb.werte[i]&&!eb.werte[i].u).sort((a,b)=>r[a]-r[b]||D.namen[a].localeCompare(D.namen[b],'de'));
  const z=ok.map(i=>{const w=eb.werte[i];return {v:w.v,h:`<div class="rr${i===auswahl?' sel':''}" data-iso="${i}"><span class="rn">${r[i]}</span><span class="rl">${D.namen[i]}</span><span class="rb"><i style="width:${bw(w.v)}%;background:${farbe(eb,w.v)}"></i></span><span class="rv">${esc(w.t)}</span></div>`};});
  if(eb.eu&&ok.length){let pos=z.findIndex(x=>eb.richtung==='neutral'?x.v>eb.eu.v:guete(eb,x.v)<guete(eb,eb.eu.v));
    z.splice(pos<0?z.length:pos,0,{h:`<div class="rr eu"><span class="rn"></span><span class="rl">🇪🇺 EU-Durchschnitt</span><span class="rb"><i style="width:${bw(eb.eu.v)}%"></i></span><span class="rv">${esc(eb.eu.t)}</span></div>`});}
  D.iso.filter(i=>!ok.includes(i)).forEach(i=>{const w=eb.werte[i];
    z.push({h:`<div class="rr ${w?'u':'leer'}${i===auswahl?' sel':''}" data-iso="${i}"><span class="rn">–</span><span class="rl">${D.namen[i]}</span><span class="rb"></span><span class="rv">${w?'⚠ '+esc(w.t):'–'}</span></div>`});});
  const box=$('#rangliste');box.style.gridTemplateRows=`repeat(${Math.ceil(z.length/2)},auto)`;
  box.innerHTML=z.map(x=>x.h).join('');
  $('#rang-titel').textContent='Rangliste '+eb.titel+(eb.richtung==='neutral'?' · niedrig zuerst':' · beste zuerst');
}
function waehle(iso,scroll){
  if(!D.namen[iso])return;auswahl=iso;
  $$('.land-detail').forEach(a=>a.hidden=a.dataset.iso!==iso);
  $$('#karte .land').forEach(p=>p.classList.toggle('sel',p.dataset.iso===iso));
  $$('tr[data-iso],.rr[data-iso]').forEach(t=>t.classList.toggle('sel',t.dataset.iso===iso));
  const sel=$('#karte path.land[data-iso="'+iso+'"]');if(sel)sel.parentNode.insertBefore(sel,$('#karte circle.klein'));
  const det=$('.detail');if(det)det.scrollTop=0;
  if(scroll)$('#karte-start').scrollIntoView({behavior:'smooth'});
}
$$('.ebenen button').forEach(b=>b.addEventListener('click',()=>{ebene=D.ebenen.find(x=>x.key===b.dataset.key);faerben();}));
const karte=$('#karte');
karte.addEventListener('mousemove',ev=>{const p=ev.target.closest('.land');if(!p){versteckeTip();return;}
  const i=p.dataset.iso,w=ebene.werte[i],[r,n]=rang(ebene);
  let t=`<b>${D.namen[i]}</b>\n${ebene.emoji} ${esc(ebene.titel)}: `;
  if(!w)t+='keine Daten';else{t+=`<b>${esc(w.t)}</b> ${esc(ebene.einheit)}`;
    if(w.u)t+='\n⚠ ungeprüft – zählt noch nicht';else if(r[i])t+=`\nPlatz ${r[i]} von ${n}`;
    if(ebene.eu)t+=` · EU ${esc(ebene.eu.t)}`;t+=`\n<span style="color:#8193b3">${esc(w.q)}${w.p?' · '+esc(w.p):''}</span>`;}
  zeigeTip(t+'\n<span style="color:#22d3ee">Klick = Steckbrief</span>',ev);});
karte.addEventListener('mouseleave',versteckeTip);
karte.addEventListener('click',ev=>{const p=ev.target.closest('.land');if(p)waehle(p.dataset.iso,false);});
$('#rangliste').addEventListener('click',ev=>{const r=ev.target.closest('.rr[data-iso]');if(r)waehle(r.dataset.iso,false);});
document.addEventListener('click',ev=>{const a=ev.target.closest('.landlink');if(a){ev.preventDefault();waehle(a.dataset.iso,true);}});
function tipAn(ev){const q=ev.target.closest('[data-tip]');if(q&&!q.closest('#karte'))zeigeTip(esc(q.dataset.tip),ev);}
document.addEventListener('mouseover',tipAn);document.addEventListener('mousemove',tipAn);
document.addEventListener('mouseout',ev=>{if(ev.target.closest('[data-tip]'))versteckeTip();});
document.addEventListener('focusin',ev=>{const q=ev.target.closest('.q');if(q){const b=q.getBoundingClientRect();zeigeTip(esc(q.dataset.tip),{clientX:b.right,clientY:b.bottom});}});
document.addEventListener('focusout',versteckeTip);
$$('table.sortierbar').forEach(tab=>tab.querySelectorAll('th').forEach(th=>th.addEventListener('click',ev=>{
  if(ev.target.closest('.q'))return;
  const i=+th.dataset.i,auf=!th.classList.contains('auf');
  tab.querySelectorAll('th').forEach(x=>x.classList.remove('auf','ab'));th.classList.add(auf?'auf':'ab');
  const tb=tab.tBodies[0],rows=Array.from(tb.rows),eu=rows.filter(r=>r.classList.contains('eu')),rest=rows.filter(r=>!r.classList.contains('eu'));
  const wert=r=>r.cells[i].dataset.v;
  rest.sort((a,b)=>{const x=wert(a),y=wert(b);if(x===''&&y==='')return 0;if(x==='')return 1;if(y==='')return -1;
    const nx=parseFloat(x),ny=parseFloat(y);const c=(isNaN(nx)||isNaN(ny))?x.localeCompare(y,'de'):nx-ny;return auf?c:-c;});
  eu.concat(rest).forEach(r=>tb.appendChild(r));})));
const hash=(location.hash||'').replace('#','').toUpperCase();
const start=D.ebenen.find(x=>x.key===new URLSearchParams(location.search).get('ebene'));if(start)ebene=start;
faerben();waehle(D.namen[hash]?hash:auswahl,false);
})();
"""


def _quellen_liste(statistik, karte_info):
    zeilen = []
    for s, q in sorted(statistik.get("quellen", {}).items()):
        info = q.get("info") or ""
        warn = "" if info in ("neu", "speicher") else f' <span class="w">– {e(info)}</span>'
        url = q.get("url") or ""
        kurz = re.sub(r"/country/[^/]{12,}/", "/country/…30 Länder…/", url.split("?")[0]) + ("?…" if "?" in url else "")
        link = (f'<a href="{e(url)}" target="_blank" rel="noopener noreferrer" title="{e(url)}">{e(kurz)}</a>'
                if url.startswith("https://") else "")
        zeilen.append(f'<li><b>{e(q.get("text"))}</b> (abgerufen {e(q.get("abgerufen") or "nie")}){warn}<br>{link}</li>')
    zeilen.append(f'<li><b>Karte:</b> {e(karte_info)}</li>')
    return '<ul class="qliste">' + "".join(zeilen) + '</ul>'


def baue_seite(statistik, recherche, karte, warnungen=None, heute=None):
    heute = heute or heute_datum()
    n_r = len(recherche)
    n_g = sum(1 for r in recherche.values() if r["zaehlt"])
    werte_da = sum(1 for iso in ISO2 for k in KZ if (statistik["laender"][iso].get(k) or {}).get("wert") is not None)
    stand = statistik.get("datenstand")
    try:
        stand_text = dt.date.fromisoformat(stand).strftime("%d.%m.%Y")
    except (TypeError, ValueError):
        stand_text = "unbekannt"
    netz = ('<span class="off">● OFFLINE – gespeicherte Zahlen</span>' if statistik.get("offline")
            else '<span class="on">● ONLINE</span>')
    daten_js = {"ebenen": _ebenen_daten(statistik, recherche), "start": "DE", "iso": ISO2,
                "namen": {i: f"{flagge(i)} {NAME[i]}" for i in ISO2}}
    # jedes "<" als \u003c: gültiges JSON, und weder "</script" noch "<!--" können den Script-Block beenden
    json_text = json.dumps(daten_js, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    t_kosten, t_lage = tabellen(statistik, recherche)
    knoepfe = "".join(f'<button type="button" data-key="{eb["key"]}">{eb["emoji"]} {e(eb["titel"])}</button>'
                      for eb in EBENEN)
    details = "".join(_detail(statistik, recherche, iso) for iso in ISO2)
    lq_zeilen = "".join(f'<tr><td>{e(KZ[k]["name"])}</td><td>{fmt(u, KZ[k]["stellen"])}</td>'
                        f'<td>{fmt(o, KZ[k]["stellen"])}</td></tr>' for k, u, o in LQ_TEILE)
    warn_html = ""
    if warnungen:
        warn_html = ('<p class="fussnote"><b>Hinweise zu den Recherche-Dateien:</b> '
                     + e(" · ".join(f"{d}: {'; '.join(w)}" for d, w in sorted(warnungen.items()))) + '</p>')
    steuer_fuss = " ".join(f"<b>ⓘ {flagge(i)} {e(NAME[i])}:</b> " + e(" ".join(n.values()))
                           for i, n in STEUER_FUSSNOTEN.items())
    karte_info = f'{karte.get("quelle", "")} · {karte.get("projektion", "")}'
    zeichen = " · ".join(f"<b>{z}</b> = {e(n)}" for z, n in QUELLE_ZEICHEN.values())
    return f"""<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>RisikoWerk · Länder-Radar Europa</title>
<style>{CSS}</style>
</head>
<body>
<div class="wrap">
<header class="top">
 <div><h1 class="logo">RISIKO<span>WERK</span> · LÄNDER-RADAR EUROPA</h1>
 <div class="mission">30 Länder · Lage · Lebensqualität · Kosten · Steuern · KI-Einschätzung</div></div>
 <nav class="nav"><a href="bericht.html">◀ Dashboard</a><a class="m" href="../agenten/zentrale.html">Agenten-Zentrale</a><a href="../erklaerung.html">Erklärung</a></nav>
</header>
<div class="status">{netz}<span>LÄNDER <b>30</b></span><span>MIT KI-RECHERCHE <b>{n_r}</b> (davon <b>{n_g}</b> Skeptiker-geprüft)</span>
<span>AMTLICHE ZAHLEN <b>{werte_da}/{len(ISO2) * len(KZ)}</b></span><span>DATENSTAND <b>{e(stand_text)}</b></span><span>SEITE GEBAUT <b>{e(heute.strftime("%d.%m.%Y"))}</b></span></div>

<div class="drei">
 <div class="frame cut"><div class="inner"><span class="big">🗺️</span><div><b>Ebene wählen</b><p>Die Knöpfe über der Karte färben Europa nach einem Thema: Lebensqualität, KI-Einschätzung, Preise, Steuern …</p></div></div></div>
 <div class="frame cut" style="--k:var(--magenta)"><div class="inner"><span class="big">👆</span><div><b>Land anklicken</b><p>Rechts erscheint der Steckbrief: Regierung, nächste Wahl, Vergleich mit der EU, Themen, Risiken und Chancen – mit Quellen.</p></div></div></div>
 <div class="frame cut" style="--k:var(--lime)"><div class="inner"><span class="big">📊</span><div><b>Tabellen unten</b><p>Alle Zahlen zum Vergleichen. Klick auf eine Spalten-Überschrift sortiert. Kleine Schrift = Jahr bzw. Monat der Zahl.</p></div></div></div>
</div>

<h2 id="karte-start">Karte <small>Farbe = gewählte Ebene · Klick = Steckbrief · Grün = besser, Pink = schlechter, Türkis = günstig↔teuer</small></h2>
<div class="ebenen" role="toolbar" aria-label="Karten-Ebene">{knoepfe}</div>
<div class="kartenbereich">
 <div class="kartespalte frame cut"><div class="inner">
  {_karte_svg(karte)}
  <div class="legende" id="legende"></div>
  <p class="ebene-erkl" id="ebene-erkl"></p>
  <h2 style="margin:20px 0 8px"><span id="rang-titel">Rangliste</span></h2>
  <div class="rangliste" id="rangliste"></div>
 </div></div>
 <aside class="detail frame cut" style="--k:var(--magenta)" aria-label="Steckbrief"><div class="inner">{details}</div></aside>
</div>

<h2 id="kosten">Kosten &amp; Steuern <small>Preisniveau: 100 = EU-Durchschnitt, 120 = etwa 20 % teurer</small></h2>
{t_kosten}
<p class="fussnote">Preisniveau = Eurostat <b>prc_ppp_ind_1</b> (Kaufkraftparitäten, COICOP 2018; „gesamt“ = Konsum der Haushalte).
Das sind <b>Verhältniszahlen, keine Euro-Preise</b>. Wohnen = Wohnung, Wasser, Strom, Gas (mit Mieten). Steuersätze stammen aus
der KI-Recherche (Quelle im Steckbrief); <span style="color:var(--amber)">gelb kursiv</span> = noch nicht Skeptiker-geprüft.
Zahl mit der Maus berühren = Quelle und Zeitraum. {steuer_fuss}</p>

<h2 id="lage">Lage &amp; Lebensqualität <small>neueste verfügbare Zahl je Land</small></h2>
{t_lage}
<p class="fussnote">Quellen: Eurostat (Inflation prc_hicp_minr, Arbeitslosigkeit une_rt_m bzw. une_rt_a, Wachstum tec00115,
BIP pro Kopf in Kaufkraftstandards tec00114 mit EU = 100, Schulden teina225, Lebenserwartung demo_mlexpec, Zufriedenheit ilc_pw01)
und UNDP (HDI). Hochgestellter Buchstabe = andere amtliche Quelle, nur eingeschränkt vergleichbar: {zeichen}.
Kleine Schrift = Zeitraum der Zahl – die Länder melden unterschiedlich schnell.</p>

<h2 id="formel">So entsteht der Lebensqualitäts-Index</h2>
<div class="frame cut" style="--k:var(--lime)"><div class="inner formel">
 Jeder Teil wird in <b>0 bis 100 Punkte</b> umgerechnet: <code>Punkte = (Wert − Untergrenze) ÷ (Obergrenze − Untergrenze) × 100</code>
 (unter der Untergrenze 0, über der Obergrenze 100). Der Index ist der <b>Durchschnitt der Teile</b> – alle zählen gleich viel.
 <div class="formtab"><table><tr><th>Teil</th><th>Untergrenze = 0 Punkte</th><th>Obergrenze = 100 Punkte</th></tr>{lq_zeilen}</table></div>
 Die Grenzen sind fest und hängen nicht von den anderen Ländern ab – so ändert sich der Wert eines Landes nicht, nur weil ein
 anderes dazukommt. Fehlt ein Teil oder ist er älter als {LQ_MAX_ALTER} Jahre, wird aus den übrigen gerechnet (mindestens
 {LQ_MIN_TEILE} von 3; in der Tabelle steht dann „2 von 3“). Beispiel: Zufriedenheit 7,5 → (7,5 − 5,5) ÷ 3 × 100 = 66,7 Punkte.
</div></div>

<h2 id="ehrlich">Ehrlich gesagt</h2>
<div class="ehrlich">
 <div class="frame cut" style="--k:var(--amber)"><div class="inner"><h3>Preise sind Verhältnisse</h3><p>Der Preisniveau-Index sagt, wie teuer ein Land <b>im Vergleich zum EU-Durchschnitt</b> ist (100). Er ist kein Euro-Betrag und sagt nichts über Löhne – ein teures Land kann trotzdem gut bezahlte Arbeit haben (siehe BIP pro Kopf).</p></div></div>
 <div class="frame cut" style="--k:var(--amber)"><div class="inner"><h3>Mieten in Euro</h3><p>Amtliche Miet-Zahlen in Euro sind zwischen den Ländern nicht vergleichbar (andere Erhebungen, Städte, Wohnungsgrößen). Darum zeigen wir den Preisniveau-Index „Wohnen“ von Eurostat. Miet-Nachrichten aus dem Land stehen im Steckbrief unter „Kosten aus den Nachrichten“.</p></div></div>
 <div class="frame cut" style="--k:var(--amber)"><div class="inner"><h3>KI-Einschätzung</h3><p>Die KI-Einschätzung ist eine <b>Analyse von Nachrichten</b> über Politik, Wirtschaft und Gesellschaft – <b>keine Prognose</b>. Sie zählt erst für die Karte, wenn ein Skeptiker-Agent jede Aussage und Quelle geprüft hat. Ungeprüfte Länder sind schraffiert.</p></div></div>
 <div class="frame cut" style="--k:var(--amber)"><div class="inner"><h3>Verschiedene Zeitpunkte</h3><p>Inflation und Arbeitslosigkeit sind Monatswerte, der Rest Jahreswerte; manche Länder melden später. Die kleine Schrift unter jeder Zahl zeigt den Zeitraum. Für Großbritannien, die Schweiz und Norwegen fehlen einige EU-Statistiken – dort springen andere amtliche Quellen ein (markiert).</p></div></div>
</div>
{warn_html}

<h2 id="quellen">Quellen der amtlichen Zahlen</h2>
{_quellen_liste(statistik, karte_info)}

<div class="disclaimer">ANALYSE, KEINE ANLAGEBERATUNG · KEINE GARANTIE · KEINE PROGNOSE</div>
</div>
<div id="tip" role="tooltip"></div>
<script type="application/json" id="daten">{json_text}</script>
<script>{JS}</script>
</body>
</html>
"""


# ---------------------------------------------------------------- Hauptprogramm

def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    t0 = time.time()
    heute = heute_datum()
    print("Länder-Radar Europa – 30 Länder")
    daten.setze_offline(False)
    if "--offline" in argv:
        daten.setze_offline()
        print("   !   Offline-Modus (--offline): nur gespeicherte Zahlen.")
    elif not daten.netz_pruefen("ec.europa.eu"):
        daten.setze_offline()
        print("   !   Kein Internet – es werden die gespeicherten Zahlen genutzt.")
    quellen = hole_quellen(erzwingen="--neu" in argv, heute=heute)
    for q in quellen.values():
        print(f"   {'ok' if q['daten'] is not None else '!!'}  {q['text'][:72]:<72} ({q['info']})")
    statistik = baue_statistik(quellen, heute)
    schreib_json(STATISTIK_DATEI, statistik)
    fehlen = [f"{iso}/{k}" for iso in ISO2 for k in KZ if statistik["laender"][iso][k].get("wert") is None]
    print(f"   Zahlen: {len(ISO2) * len(KZ) - len(fehlen)} von {len(ISO2) * len(KZ)} vorhanden"
          + (f" – fehlen: {', '.join(fehlen)}" if fehlen else ""))
    karte, info = lade_karte(neu="--karte" in argv)
    if not karte:
        raise SystemExit(f"FEHLER: keine Kartengeometrie ({info}). Mit Internet 'python laender.py --karte' ausführen.")
    print(f"   Karte: {info} ({len(karte['laender'])} Länder)")
    recherche, warnungen = lade_recherche_laender(heute=heute)
    print(f"   KI-Recherche: {len(recherche)} Länder, davon {sum(r['zaehlt'] for r in recherche.values())} geprüft")
    for d, w in sorted(warnungen.items()):
        print(f"   !   {d}: {'; '.join(w)}")
    seite = baue_seite(statistik, recherche, karte, warnungen, heute)
    os.makedirs(daten.AUSGABE, exist_ok=True)
    tmp = HTML_DATEI + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(seite)
    os.replace(tmp, HTML_DATEI)
    print(f"   fertig: ausgabe/laender.html ({len(seite) // 1024} KB) in {time.time() - t0:.1f} s")
    return HTML_DATEI


if __name__ == "__main__":
    main()
