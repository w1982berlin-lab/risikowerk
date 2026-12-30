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
import forschung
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
    farben = ["#d70015", "#e8838c", "#c7c7cc", "#7fbf8f", "#1d8a3a"]
    teile = []
    for i, f in enumerate(farben):
        a0, a1 = math.pi * (1 - i / 5), math.pi * (1 - (i + 1) / 5)
        x0, y0 = 80 + 62 * math.cos(a0), 80 - 62 * math.sin(a0)
        x1, y1 = 80 + 62 * math.cos(a1), 80 - 62 * math.sin(a1)
        teile.append(f'<path d="M{x0:.1f} {y0:.1f}A62 62 0 0 1 {x1:.1f} {y1:.1f}" stroke="{f}" '
                     f'stroke-width="12" fill="none"/>')
    if v is None:
        nadel = '<text x="80" y="74" class="tw" text-anchor="middle">?</text>'
    else:
        a = math.pi * (1 - (v + 2) / 4)
        nx, ny = 80 + 50 * math.cos(a), 80 - 50 * math.sin(a)
        nadel = (f'<line x1="80" y1="80" x2="{nx:.1f}" y2="{ny:.1f}" stroke="#1d1d1f" stroke-width="3" '
                 f'stroke-linecap="round"/><circle cx="80" cy="80" r="6" fill="#1d1d1f"/>')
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
        farbe = "var(--blau)"
        if euw is not None and kz["richtung"] != "neutral" and v != euw:
            besser = (v > euw) == (kz["richtung"] == "hoch_gut")
            farbe = "var(--gruen)" if besser else "var(--rot)"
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
             + _q("Balken = Wert des Landes, schwarzer Strich = EU-Durchschnitt. Grün = besser als die EU, "
                  "Rot = schlechter, Blau = weder gut noch schlecht (Preise). Schraffierter Balken = negativer Wert.")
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
            'patternTransform="rotate(45)"><rect width="7" height="7" fill="#fbeee3"></rect>'
            '<line x1="0" y1="0" x2="0" y2="7" stroke="#b25000" stroke-width="2" opacity=".6"></line></pattern>'
            '<pattern id="leer" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
            '<rect width="6" height="6" fill="#e8e8ed"></rect>'
            '<line x1="0" y1="0" x2="0" y2="6" stroke="#aeaeb2" stroke-width="1.2"></line></pattern></defs>'
            f'<rect class="meer" width="{b}" height="{h}"></rect>'
            f'<path class="kontext" d="{e(karte.get("kontext", ""))}"></path>'
            f'<g id="laender">{"".join(pfade)}{"".join(kreise)}</g>'
            f'<g class="labels" aria-hidden="true">{"".join(texte)}</g>'
            "</svg>")


CSS = r"""
:root{--bg:#f5f5f7;--flaeche:#ffffff;--text:#1d1d1f;--text2:#6e6e73;--linie:#d2d2d7;--blau:#1f5fa8;--blau-hover:#0077ed;
--gruen:#1d8a3a;--rot:#d70015;--orange:#b25000;--zart:#f0f0f2;
--gruen-text:#17762f;--link-grau:#0066cc;
--schatten:0 2px 12px rgba(0,0,0,.06);
--mono:ui-monospace,"SF Mono",Menlo,Consolas,monospace;
--sans:-apple-system,BlinkMacSystemFont,"SF Pro Display","SF Pro Text","Helvetica Neue","Segoe UI",Arial,sans-serif}
*{box-sizing:border-box}
html{background:var(--bg);scroll-behavior:smooth;scroll-padding-top:64px}
body{margin:0;color:var(--text);background:var(--bg);font:17px/1.47 var(--sans);min-height:100vh;
-webkit-font-smoothing:antialiased;letter-spacing:-.01em}
a{color:var(--blau)}
.kopfleiste{position:sticky;top:0;z-index:60;height:52px;background:rgba(251,251,253,.8);
-webkit-backdrop-filter:saturate(180%) blur(20px);backdrop-filter:saturate(180%) blur(20px);border-bottom:1px solid rgba(0,0,0,.08)}
.kopfleiste .in{max-width:1100px;height:100%;margin:0 auto;padding:0 22px;display:flex;align-items:center;gap:20px}
.marke{font-weight:600;font-size:19px;color:var(--text);text-decoration:none;letter-spacing:-.02em;white-space:nowrap}
.nav{margin-left:auto;display:flex;gap:22px;min-width:0;overflow-x:auto;scrollbar-width:none;white-space:nowrap}
.nav::-webkit-scrollbar{display:none}
.nav a{font-size:13px;color:var(--text);text-decoration:none;opacity:.8;transition:opacity .2s,color .2s}
.nav a:hover{opacity:1;color:var(--blau)}
.nav a[aria-current]{opacity:1;font-weight:600}
.wrap{max-width:1100px;margin:0 auto;padding:0 22px 96px}
.top{padding:72px 0 28px;text-align:center}
.logo{font-size:56px;line-height:1.07;font-weight:700;letter-spacing:-.02em;margin:0;color:var(--text)}
.logo span{display:block;font-size:21px;line-height:1.3;font-weight:600;letter-spacing:-.01em;color:var(--text2);margin-bottom:8px}
.mission{font-size:21px;line-height:1.38;color:var(--text2);margin:14px auto 0;max-width:720px}
.status{font-size:14px;color:var(--text2);display:flex;flex-wrap:wrap;justify-content:center;gap:6px 24px;align-items:center;
padding:0 0 8px;font-variant-numeric:tabular-nums}
.status b{color:var(--text);font-weight:600}
.status .on{color:var(--gruen-text);font-weight:600}
.status .off{color:var(--orange);font-weight:600}
.card{background:var(--flaeche);border-radius:18px;box-shadow:var(--schatten)}
.card>.inner{padding:28px}
h2{font-size:40px;line-height:1.1;font-weight:700;letter-spacing:-.02em;margin:104px 0 28px;color:var(--text)}
h2 small{display:block;font-size:17px;line-height:1.47;font-weight:400;letter-spacing:-.01em;color:var(--text2);margin-top:10px;max-width:720px}
.drei{display:grid;grid-template-columns:repeat(3,1fr);gap:20px;margin-top:48px}
.drei .inner{display:flex;flex-direction:column;gap:12px;padding:28px}
.drei .big{font-size:32px;line-height:1}
.drei b{display:block;font-size:19px;font-weight:600;color:var(--text);letter-spacing:-.01em}
.drei p{margin:6px 0 0;font-size:15px;line-height:1.47;color:var(--text2)}
.ebenen{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 20px}
.ebenen button{background:var(--flaeche);border:1px solid var(--linie);color:var(--text);font:400 14px/1.2 var(--sans);
padding:8px 16px;border-radius:980px;cursor:pointer;transition:background .2s,color .2s,border-color .2s}
.ebenen button:hover{border-color:var(--blau);color:var(--blau)}
.ebenen button:focus-visible{outline:2px solid var(--blau);outline-offset:2px}
.ebenen button.an{background:var(--blau);color:#fff;border-color:var(--blau)}
.kartenbereich{display:grid;grid-template-columns:minmax(0,1fr) 400px;gap:20px;align-items:start}
.kartespalte>.inner{padding:20px}
#karte{width:100%;height:auto;display:block;border-radius:12px}
#karte .meer{fill:#eaf1f8}
#karte .kontext{fill:#e8e8ed;stroke:#fff;stroke-width:.8}
#karte .land{stroke:#fff;stroke-width:.8;stroke-linejoin:round;cursor:pointer;transition:fill .2s}
#karte .land:hover{stroke:var(--text);stroke-width:1.4}
#karte .land.sel{stroke:var(--text);stroke-width:2.2}
#karte .klein{stroke:#fff;stroke-width:1.5}
#karte .kl{font:600 16px var(--sans);fill:var(--text);paint-order:stroke;stroke:rgba(255,255,255,.85);stroke-width:3.5px;
stroke-linejoin:round;pointer-events:none}
.legende{display:flex;align-items:center;gap:10px 18px;flex-wrap:wrap;margin:28px 0 0;font-size:13px;color:var(--text2);font-variant-numeric:tabular-nums}
.legende>b{font-size:15px;font-weight:600;color:var(--text)}
.legende .skala{position:relative;flex:1;min-width:260px;max-width:460px}
.legende .verlauf{height:10px;border-radius:5px;box-shadow:inset 0 0 0 1px rgba(0,0,0,.06)}
.legende .zahlen{display:flex;justify-content:space-between;margin-top:5px}
.legende .eu{position:absolute;top:-4px;width:2px;height:18px;background:var(--text);border-radius:1px}
.legende .eu b{position:absolute;top:-19px;left:50%;transform:translateX(-50%);font-size:12px;font-weight:600;color:var(--text);white-space:nowrap}
.legende .kasten{display:inline-flex;align-items:center;gap:6px}
.legende .kasten i{display:inline-block;width:16px;height:12px;border-radius:3px;box-shadow:inset 0 0 0 1px rgba(0,0,0,.12)}
.ebene-erkl{margin:14px 0 0;font-size:14px;line-height:1.5;color:var(--text2)}
.ebene-erkl b{color:var(--text);font-weight:600}
.rangkopf{font-size:21px;font-weight:600;letter-spacing:-.01em;margin:32px 0 12px;color:var(--text)}
.detail{position:sticky;top:68px;max-height:min(calc(100vh - 84px),1240px);overflow-y:auto;scrollbar-width:thin;scrollbar-color:#c7c7cc transparent}
.detail>.inner{padding:26px 24px}
.land-detail h3{margin:0;font-size:28px;line-height:1.15;font-weight:700;letter-spacing:-.02em}
.dk{display:flex;gap:14px;align-items:center;margin-bottom:18px}
.dk .fl{font-size:44px;line-height:1}
.iso{font-size:12px;font-weight:600;color:var(--text2);margin-right:4px}
.tag{display:inline-block;padding:2px 10px;font-size:12px;font-weight:600;border-radius:980px;margin-top:6px;line-height:1.5}
.tag.ok{color:var(--gruen-text);background:rgba(29,138,58,.1)}.tag.warnb{color:var(--orange);background:rgba(178,80,0,.1)}
.tag.dim{color:var(--text2);background:var(--bg)}
.mini-tag{font-size:11px;font-weight:600;color:var(--orange);background:rgba(178,80,0,.1);padding:1px 7px;border-radius:980px;margin-left:6px;vertical-align:1px;font-style:normal}
.lqbox{display:flex;gap:18px;align-items:center;padding:16px 18px;margin-bottom:6px;background:var(--bg);border-radius:14px}
.lqz{font-size:48px;line-height:1;font-weight:600;letter-spacing:-.02em;color:var(--text);white-space:nowrap;font-variant-numeric:tabular-nums}
.lqz small{font-size:15px;font-weight:400;color:var(--text2);letter-spacing:0}
.lqbox b{font-weight:600;font-size:15px}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}
.chip{font-size:12px;color:var(--text2);background:var(--flaeche);padding:2px 9px;border-radius:980px;font-variant-numeric:tabular-nums}
.chip b{color:var(--text);font-weight:600}
.box{border-top:1px solid var(--linie);padding:16px 0 4px;margin:14px 0 0}
.box h4{margin:0 0 8px;font-size:17px;font-weight:600;letter-spacing:-.01em;color:var(--text);display:flex;align-items:center}
.box p{margin:6px 0;font-size:14px;line-height:1.5}
.box.schaden h4{color:var(--rot)}.box.gut h4{color:var(--gruen-text)}
.wahl b{color:var(--text);font-weight:600}
.warnz{color:var(--orange);font-size:13px!important}
.lage{font-size:15px;line-height:1.5;color:var(--text);margin:14px 0 0}
.notiz{font-size:13px;color:var(--text2)}
.kigrid{display:grid;grid-template-columns:1fr;gap:12px;align-items:center}
.tacho{width:160px;height:auto;display:block;margin:0 auto}
.tacho .tx{fill:var(--text2);font:12px var(--sans)}
.tacho .tw{fill:var(--text2);font:600 22px var(--sans)}
.kiwort{text-align:center;font-size:13px;font-weight:600;color:var(--text);margin-top:4px}
.kiwerte{display:grid;gap:8px;font-size:14px;color:var(--text2);background:var(--bg);border-radius:12px;padding:12px 14px}
.kiwerte>div{display:flex;justify-content:space-between;gap:8px;align-items:center}
.kiwerte>div>span:first-child{display:inline-flex;align-items:center}
.sterne{color:var(--text);letter-spacing:1px;font-size:15px;white-space:nowrap}
.sterne i{font-style:normal;color:#c7c7cc}
.pf1,.pf2{color:var(--gruen)}.pf-1,.pf-2{color:var(--rot)}.pf0{color:var(--text2)}
.vb{display:grid;grid-template-columns:140px 1fr 86px;gap:10px;align-items:center;font-size:13px;padding:3px 0}
.vl{color:var(--text2)}
.vbar{position:relative;height:8px;background:var(--zart);border-radius:4px}
.vbar i{position:absolute;left:0;top:0;bottom:0;border-radius:4px}
.vbar i.neg{background-image:repeating-linear-gradient(135deg,rgba(255,255,255,.6) 0 3px,transparent 3px 6px)!important}
.vbar s{position:absolute;top:-4px;bottom:-4px;width:2px;margin-left:-1px;background:var(--text);border-radius:1px;text-decoration:none}
.vw{font-size:13px;font-weight:600;text-align:right;color:var(--text);cursor:help;line-height:1.2;font-variant-numeric:tabular-nums}
.vw em{font-style:normal;font-weight:400;color:var(--text2);font-size:12px;margin-left:2px}
.vw small{display:block;font-weight:400;color:var(--text2);font-size:12px}
.themen{list-style:none;margin:0;padding:0;font-size:14px;line-height:1.45}
.themen li{padding:7px 0 7px 22px;position:relative;border-bottom:1px solid var(--zart)}
.themen li:last-child{border-bottom:0}
.themen li::before{position:absolute;left:2px;top:10px;font-size:11px}
.themen li.w1::before{content:"▲";color:var(--gruen)}.themen li.w-1::before{content:"▼";color:var(--rot)}
.themen li.w0::before{content:"●";color:var(--text2)}
.zwei{display:grid;grid-template-columns:1fr 1fr;gap:16px}
.zwei .box{margin-top:14px}
.liste{margin:0;padding:0;list-style:none;font-size:14px;line-height:1.45}
.liste li{padding:4px 0 4px 18px;position:relative}
.liste.plus li::before{content:"▲";position:absolute;left:1px;color:var(--gruen);font-size:10px;top:8px}
.liste.minus li::before{content:"▼";position:absolute;left:1px;color:var(--rot);font-size:10px;top:8px}
.liste.punkte li::before{content:"•";position:absolute;left:3px;color:var(--text2);top:3px}
.liste a,.quellen a,.notiz a{color:var(--blau);text-decoration:none}
.liste a:hover,.quellen a:hover,.notiz a:hover{text-decoration:underline}
.steuern{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}
.steuern span{font-size:12px;color:var(--text2);background:var(--bg);padding:10px 12px;border-radius:12px}
.steuern b{display:block;font-size:21px;font-weight:600;color:var(--text);font-variant-numeric:tabular-nums;margin-top:2px}
.quellen{margin-top:18px;padding-top:14px;border-top:1px solid var(--linie);font-size:13px}
.quellen summary{cursor:pointer;color:var(--blau);font-size:14px}
.quellen ol{padding-left:26px;margin:8px 0}
.quellen li{margin:4px 0;word-break:break-word}
.quellen li small{color:var(--text2)}
.rangliste{display:grid;grid-template-columns:minmax(0,1fr);grid-auto-flow:row;gap:2px;margin-top:6px}
.rr{display:grid;grid-template-columns:24px minmax(0,210px) minmax(0,1fr) 64px;gap:10px;align-items:center;font-size:13px;padding:4px 8px;cursor:pointer;
border-radius:8px;transition:background .2s;font-variant-numeric:tabular-nums}
.rr:hover{background:var(--bg)}
.rr.sel{background:rgba(31,95,168,.07)}
.rr .rn{font-size:12px;color:var(--text2);text-align:right}
.rr .rl{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.rr .rb{height:8px;background:var(--zart);position:relative;border-radius:4px}
.rr .rb i{position:absolute;left:0;top:0;bottom:0;border-radius:4px;box-shadow:inset 0 0 0 1px rgba(0,0,0,.08)}
.rr .rv{font-weight:600;text-align:right}
.rr.eu{color:var(--text);cursor:default;font-weight:600}
.rr.eu:hover{background:none}
.rr.eu .rb i{box-shadow:none;background:repeating-linear-gradient(90deg,#6e6e73 0 3px,transparent 3px 6px)}
.rr.u .rl,.rr.u .rv{color:var(--orange)}
.rr.leer .rv,.rr.leer .rl{color:var(--text2)}
.tabwrap{max-height:80vh;overflow:auto;background:var(--flaeche);border-radius:18px;box-shadow:var(--schatten)}
table.laender{width:100%;border-collapse:separate;border-spacing:0;font-size:14px;white-space:nowrap;font-variant-numeric:tabular-nums}
table.laender th{position:sticky;top:0;z-index:2;background:rgba(255,255,255,.96);color:var(--text2);font-size:12px;font-weight:600;
text-align:right;padding:14px 12px 10px;border-bottom:1px solid var(--linie);cursor:pointer;user-select:none;white-space:normal;
vertical-align:bottom;line-height:1.3;transition:color .2s}
table.laender th.tl,table.laender td.tl{text-align:left}
table.laender th:first-child,table.laender td:first-child{padding-left:20px}
table.laender th:last-child,table.laender td:last-child{padding-right:20px}
table.laender th:hover{color:var(--text)}
table.laender th.auf::after{content:" ▲";color:var(--blau)}
table.laender th.ab::after{content:" ▼";color:var(--blau)}
table.laender td{padding:9px 12px;border-bottom:1px solid var(--zart);text-align:right;vertical-align:top}
table.laender tbody tr:last-child td{border-bottom:0}
table.laender td small{display:block;font-size:12px;color:var(--text2);line-height:1.2}
table.laender td small.in{display:inline;font-size:12px}
table.laender td sup{color:var(--orange);font-size:10px;margin-left:1px}
table.laender td sup.i{color:var(--blau);font-size:10px}
table.laender td.leer{color:var(--text2)}
table.laender td.ungeprueft{color:var(--orange);font-style:italic}
table.laender tbody tr:hover td{background:#fafafc}
table.laender tr.eu td{background:var(--bg);color:var(--text);font-weight:600}
table.laender tr.sel td{background:rgba(31,95,168,.07)}
.landlink{color:var(--text);text-decoration:none}
.landlink:hover{color:var(--blau)}
.fussnote{font-size:13px;color:var(--text2);margin:16px 4px 0;line-height:1.6;max-width:900px}
.fussnote b{color:var(--text);font-weight:600}
.formel{font-size:17px;line-height:1.65;color:var(--text)}
.formel code{color:var(--text);font:15px var(--mono);background:var(--bg);padding:2px 7px;border-radius:6px}
.formel table{border-collapse:collapse;margin:18px 0;font-size:15px;font-variant-numeric:tabular-nums}
.formel td,.formel th{border-bottom:1px solid var(--linie);padding:8px 20px 8px 0;text-align:left}
.formel th{color:var(--text2);font-size:13px;font-weight:600}
.formtab{overflow-x:auto;max-width:100%}
@media (max-width:600px){.formel td,.formel th{padding:6px 12px 6px 0;white-space:normal}}
.ehrlich{display:grid;grid-template-columns:repeat(2,1fr);gap:20px}
.ehrlich h3{margin:0 0 8px;font-size:21px;font-weight:600;letter-spacing:-.01em;color:var(--text)}
.ehrlich h3::before{content:"";display:inline-block;width:8px;height:8px;border-radius:50%;background:var(--orange);margin-right:10px;vertical-align:3px}
.ehrlich p{margin:0;font-size:15px;line-height:1.5;color:var(--text2)}
.ehrlich b{color:var(--text);font-weight:600}
.qliste{font-size:13px;color:var(--text2);columns:2;column-gap:32px;padding-left:18px;margin:0}
.qliste li{break-inside:avoid;margin-bottom:10px}
.qliste b{color:var(--text);font-weight:600}
.qliste a{color:var(--link-grau);word-break:break-all;text-decoration:none}
.qliste a:hover{text-decoration:underline}
.qliste .w{color:var(--orange)}
.disclaimer{margin-top:72px;padding:18px 24px;background:var(--flaeche);border-radius:18px;box-shadow:var(--schatten);
color:var(--text);font-size:15px;font-weight:600;text-align:center}
.leer{color:var(--text2)}
.q{display:inline-grid;place-items:center;width:17px;height:17px;border-radius:50%;border:1px solid currentColor;color:var(--blau);
font:600 11px/1 var(--sans);cursor:help;margin-left:6px;vertical-align:1px;letter-spacing:0;flex:none;transition:background .2s,color .2s}
.q:hover,.q:focus{background:var(--blau);border-color:var(--blau);color:#fff;outline:none}
#tip{position:fixed;z-index:100;pointer-events:none;opacity:0;white-space:pre-line;left:0;top:0;background:rgba(255,255,255,.97);
border-radius:12px;box-shadow:0 4px 24px rgba(0,0,0,.14);color:var(--text);font:13px/1.45 var(--sans);padding:10px 12px;max-width:340px;transition:opacity .15s}
@media (max-width:1000px){.kartenbereich{grid-template-columns:minmax(0,1fr)}.drei>*,.ehrlich>*{min-width:0}.detail{position:static;max-height:none}
.drei,.ehrlich{grid-template-columns:1fr}.qliste{columns:1}}
@media (max-width:640px){body{font-size:16px}.kopfleiste .in{padding:0 14px;gap:14px}.marke{font-size:17px}.nav{gap:16px}.nav a{font-size:12px}
.wrap{padding:0 14px 56px}.top{padding:44px 0 20px}.logo{font-size:34px}.logo span{font-size:17px}.mission{font-size:17px}
.status{font-size:13px;gap:4px 16px}h2{font-size:28px;margin:56px 0 20px}h2 small{font-size:15px}.drei{margin-top:32px;gap:14px}
.drei .inner,.card>.inner{padding:22px}.kartespalte>.inner{padding:12px}.detail>.inner{padding:22px 18px}
.rr{grid-template-columns:22px minmax(0,1fr) 64px 52px;padding:4px 4px}.vb{grid-template-columns:minmax(0,1fr) 84px;gap:2px 10px;padding:4px 0}.vb .vl{grid-column:1/-1}
.zwei,.steuern{grid-template-columns:1fr}.legende .skala{min-width:0;flex-basis:100%}
.lqz{font-size:40px}.formel{font-size:16px}.disclaimer{margin-top:48px}}
"""

JS = r"""
(function(){
const D=JSON.parse(document.getElementById('daten').textContent);
const $=s=>document.querySelector(s), $$=s=>Array.from(document.querySelectorAll(s));
const tip=$('#tip'), LEER='url(#leer)';
const LEER_K='repeating-linear-gradient(45deg,#e8e8ed 0 3px,#aeaeb2 3px 4px)', UNGEPR_K='repeating-linear-gradient(45deg,#fbeee3 0 3px,#d9a37a 3px 5px)';
// Mitte/Anfang etwas dunkler als #e8e8ed (Länder ohne Abdeckung), damit jedes erfasste Land erkennbar bleibt
const DIV=['#d70015','#d2d2d7','#1d8a3a'], SEQ=['#d3dfee','#1f5fa8'];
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
  $('#legende').innerHTML=`<b>${ebene.emoji} ${esc(ebene.titel)}</b>`+
    `<div class="skala">${eu}<div class="verlauf" style="background:linear-gradient(90deg,${stops.join(',')})"></div>`+
    `<div class="zahlen"><span>${esc(fmt(ebene.dom[0],ebene))} · ${links}</span><span>${rechts} · ${esc(fmt(ebene.dom[1],ebene))}</span></div></div>`+
    `<span class="kasten"><i style="background:${LEER_K}"></i>keine Daten</span>`+
    (ki?`<span class="kasten"><i style="background:${UNGEPR_K}"></i>ungeprüft</span>`:'');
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
    if(ebene.eu)t+=` · EU ${esc(ebene.eu.t)}`;t+=`\n<span style="color:#6e6e73">${esc(w.q)}${w.p?' · '+esc(w.p):''}</span>`;}
  zeigeTip(t+'\n<span style="color:#1f5fa8">Klick = Steckbrief</span>',ev);});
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
    netz = ('<span class="off">● Offline – gespeicherte Zahlen</span>' if statistik.get("offline")
            else '<span class="on">● Online</span>')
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
<style>{CSS}{forschung.STIL}</style>
</head>
<body>
<header class="kopfleiste"><div class="in">
 <a class="marke" href="start.html">RisikoWerk</a>
 <nav class="nav" aria-label="Seiten"><a href="start.html">Ergebnisse</a><a href="bericht.html">Dashboard</a><a href="laender.html" aria-current="page">Länder-Radar</a><a href="firmen.html">Firmen-Radar</a><a href="personen.html">Personen-Radar</a><a href="familien.html">Familien-Radar</a><a href="leben.html">Leben 1950–2033</a><a href="laenger.html">Länger leben</a><a href="../agenten/zentrale.html">Agenten-Zentrale</a><a href="../erklaerung.html">So funktioniert's</a></nav>
</div></header>
<div class="wrap">
<div class="top">
 <h1 class="logo"><span>RisikoWerk</span>Länder-Radar Europa</h1>
 <p class="mission">30 Länder · Lage · Lebensqualität · Kosten · Steuern · KI-Einschätzung</p>
</div>
<div class="status">{netz}<span>Länder <b>30</b></span><span>Mit KI-Recherche <b>{n_r}</b> (davon <b>{n_g}</b> Skeptiker-geprüft)</span>
<span>Amtliche Zahlen <b>{werte_da}/{len(ISO2) * len(KZ)}</b></span><span>Datenstand <b>{e(stand_text)}</b></span><span>Seite gebaut <b>{e(heute.strftime("%d.%m.%Y"))}</b></span></div>

<div class="drei">
 <div class="card"><div class="inner"><span class="big">🗺️</span><div><b>Ebene wählen</b><p>Die Knöpfe über der Karte färben Europa nach einem Thema: Lebensqualität, KI-Einschätzung, Preise, Steuern …</p></div></div></div>
 <div class="card"><div class="inner"><span class="big">👆</span><div><b>Land anklicken</b><p>Rechts erscheint der Steckbrief: Regierung, nächste Wahl, Vergleich mit der EU, Themen, Risiken und Chancen – mit Quellen.</p></div></div></div>
 <div class="card"><div class="inner"><span class="big">📊</span><div><b>Tabellen unten</b><p>Alle Zahlen zum Vergleichen. Klick auf eine Spalten-Überschrift sortiert. Kleine Schrift = Jahr bzw. Monat der Zahl.</p></div></div></div>
</div>

<h2 id="karte-start">Karte <small>Farbe = gewählte Ebene · Klick = Steckbrief · Grün = besser, Rot = schlechter, Blau = günstig↔teuer</small></h2>
<div class="ebenen" role="toolbar" aria-label="Karten-Ebene">{knoepfe}</div>
<div class="kartenbereich">
 <div class="kartespalte card"><div class="inner">
  {_karte_svg(karte)}
  <div class="legende" id="legende"></div>
  <p class="ebene-erkl" id="ebene-erkl"></p>
  <h3 class="rangkopf"><span id="rang-titel">Rangliste</span></h3>
  <div class="rangliste" id="rangliste"></div>
 </div></div>
 <aside class="detail card" aria-label="Steckbrief"><div class="inner">{details}</div></aside>
</div>

<h2 id="kosten">Kosten &amp; Steuern <small>Preisniveau: 100 = EU-Durchschnitt, 120 = etwa 20 % teurer</small></h2>
{t_kosten}
<p class="fussnote">Preisniveau = Eurostat <b>prc_ppp_ind_1</b> (Kaufkraftparitäten, COICOP 2018; „gesamt“ = Konsum der Haushalte).
Das sind <b>Verhältniszahlen, keine Euro-Preise</b>. Wohnen = Wohnung, Wasser, Strom, Gas (mit Mieten). Steuersätze stammen aus
der KI-Recherche (Quelle im Steckbrief); <span style="color:var(--orange);font-style:italic">orange kursiv</span> = noch nicht Skeptiker-geprüft.
Zahl mit der Maus berühren = Quelle und Zeitraum. {steuer_fuss}</p>

<h2 id="lage">Lage &amp; Lebensqualität <small>neueste verfügbare Zahl je Land</small></h2>
{t_lage}
<p class="fussnote">Quellen: Eurostat (Inflation prc_hicp_minr, Arbeitslosigkeit une_rt_m bzw. une_rt_a, Wachstum tec00115,
BIP pro Kopf in Kaufkraftstandards tec00114 mit EU = 100, Schulden teina225, Lebenserwartung demo_mlexpec, Zufriedenheit ilc_pw01)
und UNDP (HDI). Hochgestellter Buchstabe = andere amtliche Quelle, nur eingeschränkt vergleichbar: {zeichen}.
Kleine Schrift = Zeitraum der Zahl – die Länder melden unterschiedlich schnell.</p>

<h2 id="formel">So entsteht der Lebensqualitäts-Index</h2>
<div class="card"><div class="inner formel">
 Jeder Teil wird in <b>0 bis 100 Punkte</b> umgerechnet: <code>Punkte = (Wert − Untergrenze) ÷ (Obergrenze − Untergrenze) × 100</code>
 (unter der Untergrenze 0, über der Obergrenze 100). Der Index ist der <b>Durchschnitt der Teile</b> – alle zählen gleich viel.
 <div class="formtab"><table><tr><th>Teil</th><th>Untergrenze = 0 Punkte</th><th>Obergrenze = 100 Punkte</th></tr>{lq_zeilen}</table></div>
 Die Grenzen sind fest und hängen nicht von den anderen Ländern ab – so ändert sich der Wert eines Landes nicht, nur weil ein
 anderes dazukommt. Fehlt ein Teil oder ist er älter als {LQ_MAX_ALTER} Jahre, wird aus den übrigen gerechnet (mindestens
 {LQ_MIN_TEILE} von 3; in der Tabelle steht dann „2 von 3“). Beispiel: Zufriedenheit 7,5 → (7,5 − 5,5) ÷ 3 × 100 = 66,7 Punkte.
</div></div>

<h2 id="ehrlich">Ehrlich gesagt</h2>
<div class="ehrlich">
 <div class="card"><div class="inner"><h3>Preise sind Verhältnisse</h3><p>Der Preisniveau-Index sagt, wie teuer ein Land <b>im Vergleich zum EU-Durchschnitt</b> ist (100). Er ist kein Euro-Betrag und sagt nichts über Löhne – ein teures Land kann trotzdem gut bezahlte Arbeit haben (siehe BIP pro Kopf).</p></div></div>
 <div class="card"><div class="inner"><h3>Mieten in Euro</h3><p>Amtliche Miet-Zahlen in Euro sind zwischen den Ländern nicht vergleichbar (andere Erhebungen, Städte, Wohnungsgrößen). Darum zeigen wir den Preisniveau-Index „Wohnen“ von Eurostat. Miet-Nachrichten aus dem Land stehen im Steckbrief unter „Kosten aus den Nachrichten“.</p></div></div>
 <div class="card"><div class="inner"><h3>KI-Einschätzung</h3><p>Die KI-Einschätzung ist eine <b>Analyse von Nachrichten</b> über Politik, Wirtschaft und Gesellschaft – <b>keine Prognose</b>. Sie zählt erst für die Karte, wenn ein Skeptiker-Agent jede Aussage und Quelle geprüft hat. Ungeprüfte Länder sind schraffiert.</p></div></div>
 <div class="card"><div class="inner"><h3>Verschiedene Zeitpunkte</h3><p>Inflation und Arbeitslosigkeit sind Monatswerte, der Rest Jahreswerte; manche Länder melden später. Die kleine Schrift unter jeder Zahl zeigt den Zeitraum. Für Großbritannien, die Schweiz und Norwegen fehlen einige EU-Statistiken – dort springen andere amtliche Quellen ein (markiert).</p></div></div>
</div>
{warn_html}

<h2 id="quellen">Quellen der amtlichen Zahlen</h2>
{_quellen_liste(statistik, karte_info)}

<div class="disclaimer">Analyse, keine Anlageberatung · keine Garantie · keine Prognose</div>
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
