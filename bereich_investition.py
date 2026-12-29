"""Investition in 23 Bereichen (Säule 1, siehe docs/drei_saeulen.md).

Je Bereich drei Werte: das empfohlene Paket, MSCI World (IWDA.AS) und die Mischung 60/40
(60 % IWDA.AS + 40 % EUNH.DE – dieselben Bausteine wie in der Zeitmaschine, backtest.py) – und je eine
Ampel „besser / ähnlich / schlechter“ des Pakets gegen MSCI World und gegen 60/40.

Woher die Zahlen kommen (jede Zahl hat im Ergebnis „quelle“ mit Datei und Feld):
  ausgabe/empfehlung.json  Paket: Kennzahlen (Rückblick 10 Jahre), Stresstests, Bausteine und Anteile
  ausgabe/kennzahlen.json  MSCI World (IWDA.AS) und Korrelationen der Bausteine
  ausgabe/szenarien.json   Stresstests für IWDA.AS und die Zeitfenster der Krisen
  ausgabe/pruefung.json    Zeitmaschine: 32 Test-Zeiträume à 12 Monate, Trefferquoten
  recherche/kosten.json    laufende Kosten (TER) laut Anbieter, Euro-Anteil der Bausteine
  neu gerechnet aus dem Kurs-Speicher (daten.lade_kurse_eur, genau wie empfehlung.paket_berechnen):
                           alle 60/40-Werte des Rückblicks, Erholungszeit, schlechteste 12 Monate rollend
  Eurostat prc_hicp_minr   Inflation Euroraum (HICP-Index, Monate) für „Ertrag nach Inflation“,
                           Speicher cache/hicp_euroraum.json (30 Tage)

Ampel: Unterschied ≤ Toleranz -> „ähnlich“. Toleranz = max(absolut, relativ × größerer Betrag der
beiden Werte); absolut/relativ stehen je Bereich in der Datei. Richtung beachtet. Fehlt ein Wert: null,
Ampel null, „hinweis“ sagt warum – nie geschätzt.

Aufruf:  python bereich_investition.py            (holt die Inflation nur, wenn der Speicher alt ist)
         python bereich_investition.py --offline  (nur aus dem Speicher)
         python bereich_investition.py --neu      (Inflation neu holen)
Ergebnis: ausgabe/investition23.json
"""
import datetime as dt
import os
import sys

import numpy as np

import daten
from daten import lies_json, schreib_json

DATEI = os.path.join(daten.AUSGABE, "investition23.json")
KOSTEN_DATEI = os.path.join(daten.RECHERCHE, "kosten.json")
HICP_CACHE = os.path.join(daten.CACHE, "hicp_euroraum.json")
HICP_MAX_ALTER_TAGE = 30
HICP_URL = ("https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/prc_hicp_minr"
            "?format=JSON&lang=EN&coicop18=TOTAL&unit=I15&geo=EA&sinceTimePeriod=2005-01")
HICP_SEITE = "https://ec.europa.eu/eurostat/databrowser/view/prc_hicp_minr/default/table"

SPALTEN = ("paket", "msci_world", "sechzig_vierzig")
SPALTEN_NAME = {"paket": "Paket", "msci_world": "MSCI World", "sechzig_vierzig": "60/40"}
STRATEGIE = {"paket": "risikowerk", "msci_world": "welt", "sechzig_vierzig": "sechzig_vierzig"}
AEHNLICH, BESSER, SCHLECHTER = "ähnlich", "besser", "schlechter"

F_EMP, F_KZ, F_SZ, F_PR = ("ausgabe/empfehlung.json", "ausgabe/kennzahlen.json", "ausgabe/szenarien.json",
                           "ausgabe/pruefung.json")
F_KOSTEN, F_KURSE = "recherche/kosten.json", "cache/kurse (daten.lade_kurse_eur)"

ZEITMASCHINE = ("Zeitmaschine: an jedem Stichtag (alle 3 Monate, 2018–2025) wurden die damaligen Empfehlungen "
                "gekauft und 12 Monate gehalten – das ist die RisikoWerk-Regel, nicht das heutige Paket.")

# ---------------------------------------------------------------- die 23 Bereiche
# richtung: mehr_besser | weniger_besser | ja_besser   (gilt für den gespeicherten Wert;
#           Verluste sind negativ gespeichert, „mehr“ heißt dort „näher an 0“)
# format:   prozent | prozent2 | zahl | tage | anzahl | janein
# toleranz: „ähnlich“, wenn |Paket − Vergleich| ≤ max(absolut, relativ × max(|Paket|, |Vergleich|))

T_RENDITE = {"absolut": 0.005, "relativ": 0.05}     # 0,5 Prozentpunkte oder 5 %
T_VERLUST = {"absolut": 0.005, "relativ": 0.05}
T_ZAHL = {"absolut": 0.05, "relativ": 0.05}

BEREICHE = [
    {"id": 1, "gruppe": "Ertrag", "key": "ertrag_10j", "name": "Ertrag pro Jahr (10 Jahre)",
     "einheit": "% pro Jahr", "format": "prozent", "richtung": "mehr_besser", "toleranz": T_RENDITE,
     "erklaerung": "Um wie viel Prozent der Wert im Schnitt jedes Jahr gewachsen ist – Rückblick über die "
                   "letzten 10 Jahre, in Euro."},
    {"id": 2, "gruppe": "Ertrag", "key": "ertrag_5j", "name": "Ertrag pro Jahr (5 Jahre)",
     "einheit": "% pro Jahr", "format": "prozent", "richtung": "mehr_besser", "toleranz": T_RENDITE,
     "erklaerung": "Dasselbe nur für die letzten 5 Jahre – zeigt, ob es zuletzt besser oder schlechter lief."},
    {"id": 3, "gruppe": "Ertrag", "key": "zeitmaschine_mittel", "name": "Zeitmaschine: Ø Ergebnis in 12 Monaten",
     "einheit": "% in 12 Monaten", "format": "prozent", "richtung": "mehr_besser", "toleranz": T_RENDITE,
     "erklaerung": "Wie viel man im Durchschnitt nach 12 Monaten hatte, wenn man an 32 Stichtagen eingestiegen wäre."},
    {"id": 4, "gruppe": "Ertrag", "key": "anteil_plus", "name": "Anteil der Zeiträume mit Plus",
     "einheit": "% der 12-Monats-Zeiträume", "format": "prozent", "richtung": "mehr_besser",
     "toleranz": {"absolut": 0.03, "relativ": 0.0},
     "erklaerung": "In wie vielen der 32 Test-Zeiträume am Ende mehr Geld da war als am Anfang."},
    {"id": 5, "gruppe": "Ertrag", "key": "besser_als_welt", "name": "Öfter besser als MSCI World",
     "einheit": "Zeiträume von 32", "format": "anzahl", "richtung": "mehr_besser",
     "toleranz": {"absolut": 1, "relativ": 0.0},
     "erklaerung": "In wie vielen der 32 Test-Zeiträume mehr Gewinn als mit MSCI World allein herauskam."},
    {"id": 6, "gruppe": "Ertrag", "key": "besser_als_6040", "name": "Öfter besser als 60/40",
     "einheit": "Zeiträume von 32", "format": "anzahl", "richtung": "mehr_besser",
     "toleranz": {"absolut": 1, "relativ": 0.0},
     "erklaerung": "In wie vielen der 32 Test-Zeiträume mehr Gewinn als mit der Mischung 60/40 herauskam."},
    {"id": 7, "gruppe": "Ertrag", "key": "mehrertrag_zins", "name": "Mehr-Ertrag über dem sicheren Euro-Zins",
     "einheit": "Prozentpunkte pro Jahr", "format": "prozent", "richtung": "mehr_besser", "toleranz": T_RENDITE,
     "erklaerung": "Ertrag pro Jahr minus Tagesgeld-ähnlicher Zins (3-Monats-Euribor) im selben Zeitraum."},
    {"id": 8, "gruppe": "Risiko", "key": "schwankung", "name": "Schwankung pro Jahr",
     "einheit": "% pro Jahr", "format": "prozent", "richtung": "weniger_besser", "toleranz": T_VERLUST,
     "erklaerung": "Wie stark der Wert in einem normalen Jahr hoch und runter geht (Standardabweichung, 10 Jahre)."},
    {"id": 9, "gruppe": "Risiko", "key": "groesster_absturz", "name": "Größter Absturz",
     "einheit": "%", "format": "prozent", "richtung": "mehr_besser", "toleranz": T_VERLUST,
     "erklaerung": "Der tiefste Fall vom letzten Hoch bis zum Tiefpunkt in 10 Jahren. Näher an 0 = besser."},
    {"id": 10, "gruppe": "Risiko", "key": "erholung", "name": "Erholung nach dem größten Absturz",
     "einheit": "Handelstage", "format": "tage", "richtung": "weniger_besser",
     "toleranz": {"absolut": 10, "relativ": 0.05},
     "erklaerung": "Wie viele Börsentage es vom Tiefpunkt des größten Absturzes dauerte, bis das alte Hoch "
                   "wieder erreicht war."},
    {"id": 11, "gruppe": "Risiko", "key": "schlechteste_12m", "name": "Schlechteste 12 Monate",
     "einheit": "% in 12 Monaten", "format": "prozent", "richtung": "mehr_besser", "toleranz": T_VERLUST,
     "erklaerung": "Das schlechteste Ergebnis aller 32 Test-Zeiträume der Zeitmaschine. Näher an 0 = besser."},
    {"id": 12, "gruppe": "Risiko", "key": "var95_1m", "name": "Schlechter Monat (VaR 95 %)",
     "einheit": "% in 1 Monat", "format": "prozent", "richtung": "mehr_besser", "toleranz": T_VERLUST,
     "erklaerung": "In 19 von 20 Monaten war der Verlust kleiner als dieser Wert. Näher an 0 = besser."},
    {"id": 13, "gruppe": "Risiko", "key": "cvar95_1m", "name": "Sehr schlechter Monat (CVaR 95 %)",
     "einheit": "% in 1 Monat", "format": "prozent", "richtung": "mehr_besser", "toleranz": T_VERLUST,
     "erklaerung": "Durchschnitt der schlimmsten 5 % aller Monate. Näher an 0 = besser."},
    {"id": 14, "gruppe": "Risiko", "key": "sharpe", "name": "Ertrag pro Risiko (Sharpe)",
     "einheit": "Zahl", "format": "zahl", "richtung": "mehr_besser", "toleranz": T_ZAHL,
     "erklaerung": "Mehr-Ertrag über dem sicheren Zins geteilt durch die Schwankung (10 Jahre). Höher = mehr "
                   "Gewinn für jedes bisschen Unruhe."},
    {"id": 15, "gruppe": "Risiko", "key": "sortino", "name": "Ertrag pro Verlust-Risiko (Sortino)",
     "einheit": "Zahl", "format": "zahl", "richtung": "mehr_besser", "toleranz": T_ZAHL,
     "erklaerung": "Wie Sharpe, zählt aber nur die Schwankung nach unten (10 Jahre)."},
    {"id": 16, "gruppe": "Krisen", "key": "krise_2008", "name": "Finanzkrise 2008",
     "einheit": "%", "format": "prozent", "richtung": "mehr_besser", "toleranz": T_VERLUST,
     "erklaerung": "Tiefster Stand in der Finanzkrise (Okt. 2007 bis März 2009) gegenüber dem Start."},
    {"id": 17, "gruppe": "Krisen", "key": "krise_corona", "name": "Corona-Crash 2020",
     "einheit": "%", "format": "prozent", "richtung": "mehr_besser", "toleranz": T_VERLUST,
     "erklaerung": "Tiefster Stand im Corona-Crash gegenüber dem Start (Stresstest mit echten Kursen)."},
    {"id": 18, "gruppe": "Krisen", "key": "krise_zinsschock", "name": "Zinsschock 2022",
     "einheit": "%", "format": "prozent", "richtung": "mehr_besser", "toleranz": T_VERLUST,
     "erklaerung": "Tiefster Stand im Zinsschock 2022 gegenüber dem Start (Stresstest mit echten Kursen)."},
    {"id": 19, "gruppe": "Aufbau", "key": "streuung", "name": "Streuung (Gleichlauf der Bausteine)",
     "einheit": "Korrelation −1 … 1", "format": "zahl", "richtung": "weniger_besser",
     "toleranz": {"absolut": 0.05, "relativ": 0.0},
     "erklaerung": "Wie sehr die Bausteine zusammen steigen und fallen (Monatsrenditen, nach Anteilen gewichtet). "
                   "Nahe 0 = gut gemischt, nahe 1 = fallen gemeinsam."},
    {"id": 20, "gruppe": "Aufbau", "key": "euro_anteil", "name": "Ohne Währungsrisiko (Anteil in Euro)",
     "einheit": "% des Geldes", "format": "prozent", "richtung": "mehr_besser",
     "toleranz": {"absolut": 0.05, "relativ": 0.0},
     "erklaerung": "Welcher Teil des Geldes ganz in Euro angelegt ist – dieser Teil schwankt nicht mit dem Dollar."},
    {"id": 21, "gruppe": "Aufbau", "key": "kosten", "name": "Laufende Kosten (TER laut Anbieter)",
     "einheit": "% pro Jahr", "format": "prozent2", "richtung": "weniger_besser",
     "toleranz": {"absolut": 0.0002, "relativ": 0.05},
     "erklaerung": "Was der Fonds-Anbieter jedes Jahr vom Vermögen abzieht, nach Anteilen gewichtet."},
    {"id": 22, "gruppe": "Aufbau", "key": "kaufbar", "name": "Für Privatanleger in der EU kaufbar",
     "einheit": "ja/nein", "format": "janein", "richtung": "ja_besser", "toleranz": None,
     "erklaerung": "Alle Bausteine sind europäische Fonds/Wertpapiere mit Basisinformationsblatt, in Euro handelbar."},
    {"id": 23, "gruppe": "Aufbau", "key": "ertrag_real", "name": "Ertrag pro Jahr nach Inflation",
     "einheit": "% pro Jahr", "format": "prozent", "richtung": "mehr_besser", "toleranz": T_RENDITE,
     "erklaerung": "Ertrag pro Jahr (10 Jahre), nachdem die Teuerung im Euroraum (HICP) abgezogen ist – so viel "
                   "mehr konnte man sich wirklich kaufen."},
]
GRUPPEN = ["Ertrag", "Risiko", "Krisen", "Aufbau"]

FINANZKRISE = {"name": "Finanzkrise 2008", "von": "2007-10-09", "bis": "2009-03-09"}


# ---------------------------------------------------------------- kleine Helfer

def hol(d, pfad):
    """Wert aus verschachteltem dict, pfad 'a.b.c'. Schlüssel mit Punkt (Ticker wie 'IWDA.AS') werden
    erkannt: auf jeder Ebene zählt der längste passende Schlüssel. Fehlt etwas -> None."""
    teile = pfad.split(".")
    i = 0
    while i < len(teile):
        if not isinstance(d, dict):
            return None
        for j in range(len(teile), i, -1):
            k = ".".join(teile[i:j])
            if k in d:
                d, i = d[k], j
                break
        else:
            return None
    return d


def zahl_oder_none(x):
    if isinstance(x, bool) or x is None:
        return None
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return x if np.isfinite(x) else None


def q(datei, feld, rechnung=None):
    out = {"datei": datei, "feld": feld}
    if rechnung:
        out["rechnung"] = rechnung
    return out


def toleranz_wert(tol, a, b):
    if not tol:
        return 0.0
    return max(float(tol.get("absolut", 0) or 0), float(tol.get("relativ", 0) or 0) * max(abs(a), abs(b)))


def ampel(a, b, richtung, tol, a_untergrenze=False, b_untergrenze=False):
    """Paket-Wert a gegen Vergleichs-Wert b -> 'besser' | 'ähnlich' | 'schlechter' | None.
    a_/b_untergrenze: der Wert ist nur eine Untergrenze (z. B. „noch nicht erholt, bisher n Tage“) –
    dann gibt es nur ein Urteil, wenn es trotzdem eindeutig ist."""
    if richtung == "ja_besser":
        if not isinstance(a, bool) or not isinstance(b, bool):
            return None
        return AEHNLICH if a == b else (BESSER if a else SCHLECHTER)
    a, b = zahl_oder_none(a), zahl_oder_none(b)
    if a is None or b is None:
        return None
    t = toleranz_wert(tol, a, b)
    d = a - b
    if richtung == "weniger_besser":
        d = -d
    elif richtung != "mehr_besser":
        raise ValueError(f"unbekannte Richtung {richtung}")
    if a_untergrenze or b_untergrenze:
        # Untergrenze heißt: der wahre Wert ist mindestens so groß. Eindeutig nur in einer Richtung.
        hoeher_schlecht = richtung == "weniger_besser"
        if a_untergrenze and b_untergrenze:
            return None
        if a_untergrenze:       # a kann nur noch größer werden
            if hoeher_schlecht and d < -t:
                return SCHLECHTER
            if not hoeher_schlecht and d > t:
                return BESSER
            return None
        if hoeher_schlecht and d > t:
            return BESSER
        if not hoeher_schlecht and d < -t:
            return SCHLECHTER
        return None
    if abs(d) <= t + 1e-12:
        return AEHNLICH
    return BESSER if d > 0 else SCHLECHTER


def anzeige(wert, fmt, von=None, untergrenze=False):
    """Deutscher Anzeigetext (Komma, echtes Minus)."""
    if wert is None:
        return "keine Daten"
    if fmt == "janein":
        return "ja" if wert else "nein"
    if fmt == "anzahl":
        return f"{int(wert)} von {int(von)}" if von else str(int(wert))
    if fmt == "tage":
        return ("mehr als " if untergrenze else "") + f"{int(wert)} Handelstage"
    if fmt == "prozent":
        s = f"{wert * 100:.1f} %"
    elif fmt == "prozent2":
        s = f"{wert * 100:.2f} %"
    else:
        s = f"{wert:.2f}"
    return s.replace(".", ",").replace("-", "−")


# ---------------------------------------------------------------- Rechnungen auf Kursreihen

def mischung(kurse, gewichte):
    """Wie empfehlung.paket_berechnen: gemeinsame Handelstage, jeden Tag auf die Ziel-Anteile zurückgesetzt.
    gewichte: {ticker: Anteil}. Rückgabe (tage, wert ab 1,0) oder None, wenn ein Baustein fehlt."""
    import risiko
    ticker = [t for t, g in gewichte.items() if g]
    if not ticker or any(t not in kurse for t in ticker):
        return None
    gew = np.array([gewichte[t] for t in ticker], dtype=float)
    gew = gew / gew.sum()
    tage, m = risiko.gemeinsame_tageskurse([(kurse[t]["tage"], kurse[t]["preise"]) for t in ticker])
    if m is None or len(tage) < 60:
        return None
    r = m[1:] / m[:-1] - 1
    return tage, np.r_[1.0, np.cumprod(1 + r @ gew)]


def erholung(tage, preise):
    """Vom Tiefpunkt des größten Absturzes bis zum ersten Kurs ≥ altes Hoch.
    Rückgabe dict: handelstage, kalendertage, erholt (bool), hoch, tief, wieder_hoch (oder None)."""
    preise = np.asarray(preise, dtype=float)
    hoch = np.maximum.accumulate(preise)
    dd = preise / hoch - 1.0
    i_tief = int(np.argmin(dd))
    i_hoch = int(np.argmax(preise[: i_tief + 1]))
    if dd[i_tief] >= 0:
        return {"handelstage": 0, "kalendertage": 0, "erholt": True, "hoch": str(tage[i_hoch]),
                "tief": str(tage[i_tief]), "wieder_hoch": str(tage[i_tief])}
    nach = np.nonzero(preise[i_tief + 1:] >= hoch[i_tief])[0]
    if len(nach):
        j = i_tief + 1 + int(nach[0])
        return {"handelstage": j - i_tief, "kalendertage": int((tage[j] - tage[i_tief]).astype(int)),
                "erholt": True, "hoch": str(tage[i_hoch]), "tief": str(tage[i_tief]), "wieder_hoch": str(tage[j])}
    j = len(preise) - 1
    return {"handelstage": j - i_tief, "kalendertage": int((tage[j] - tage[i_tief]).astype(int)),
            "erholt": False, "hoch": str(tage[i_hoch]), "tief": str(tage[i_tief]), "wieder_hoch": None}


def schlechteste_12m_rollend(tage, preise):
    """Schlechtestes Ergebnis über alle 365-Tage-Fenster (Start an jedem Handelstag)."""
    ziel = tage + np.timedelta64(365, "D")
    ok = ziel <= tage[-1]
    if not ok.any():
        return None
    j = np.searchsorted(tage, ziel[ok], side="right") - 1
    return float(np.min(preise[j] / preise[ok] - 1))


def serien_rechnen(kurse, paket_gewichte, gewichte_6040, krisen):
    """Alles, was aus Kursreihen neu gerechnet wird. kurse wie daten.lade_kurse_eur.
    krisen: Liste {name, von, bis} (Stresstest-Fenster). Fehlt eine Reihe, fehlt der Eintrag."""
    import risiko
    import szenarien
    welt_ticker = next(iter(gewichte_6040))
    reihen = {"paket": mischung(kurse, paket_gewichte), "sechzig_vierzig": mischung(kurse, gewichte_6040),
              "msci_world": (kurse[welt_ticker]["tage"], kurse[welt_ticker]["preise"]) if welt_ticker in kurse
              else None}
    out = {}
    for s, r in reihen.items():
        if r is None:
            continue
        tage, wert = r
        out[s] = {"kennzahlen": risiko.kennzahlen(tage, wert, None), "erholung": erholung(tage, wert),
                  "schlechteste_12m_rollend": schlechteste_12m_rollend(tage, wert),
                  "krisen": {k["name"]: szenarien.historischer_test(tage, wert, k["von"], k["bis"])
                             for k in krisen}}
    return out


# ---------------------------------------------------------------- Inflation (Eurostat HICP, Euroraum)

def _alter_tage(abgerufen, heute):
    try:
        return (heute - dt.date.fromisoformat(str(abgerufen)[:10])).days
    except ValueError:
        return 10 ** 6


def hole_hicp(erzwingen=False, heute=None, pfad=HICP_CACHE):
    """Monatlicher HICP-Index Euroraum (2015 = 100). Speicher 30 Tage; offline/Fehler -> alter Speicher.
    Rückgabe ({'JJJJ-MM': index}, meta) – leeres dict, wenn gar nichts da ist."""
    import laender
    heute = heute or dt.date.today()
    speicher = lies_json(pfad)
    frisch = speicher and speicher.get("daten") and _alter_tage(speicher.get("abgerufen"), heute) <= HICP_MAX_ALTER_TAGE
    info = "speicher"
    if erzwingen or not frisch:
        try:
            eintraege = laender.jsonstat_werte(daten.hole_url(HICP_URL))
            reihe = {e["zeit"]: e["wert"] for e in eintraege if e.get("geo") == "EA"}
            if not reihe:
                raise ValueError("keine Werte für EA")
            speicher = {"abgerufen": heute.isoformat(), "url": HICP_URL, "daten": dict(sorted(reihe.items()))}
            schreib_json(pfad, speicher)
            info = "neu"
        except Exception as e:  # noqa: BLE001  (Netz, Format) -> Speicher nehmen
            info = f"nicht geladen ({e}) – " + ("alter Speicher" if speicher else "kein Speicher")
    if not speicher or not speicher.get("daten"):
        return {}, {"info": info}
    return speicher["daten"], {"info": info, "abgerufen": speicher.get("abgerufen"), "url": speicher.get("url")}


def _monat_plus(monat, n):
    j, m = int(monat[:4]), int(monat[5:7])
    k = j * 12 + (m - 1) + n
    return f"{k // 12:04d}-{k % 12 + 1:02d}"


def inflation_pa(hicp, ende, jahre):
    """Teuerung pro Jahr über `jahre` Jahre bis zum Monat von `ende` (oder bis zum letzten veröffentlichten
    Monat davor, gleich lang). Rückgabe dict oder None."""
    if not hicp or not ende or not jahre:
        return None
    monate = int(round(float(jahre) * 12))
    end_m = min(str(ende)[:7], max(hicp))
    while end_m not in hicp and end_m > min(hicp):
        end_m = _monat_plus(end_m, -1)
    start_m = _monat_plus(end_m, -monate)
    if end_m not in hicp or start_m not in hicp or monate <= 0:
        return None
    i0, i1 = float(hicp[start_m]), float(hicp[end_m])
    return {"start_monat": start_m, "end_monat": end_m, "index_start": i0, "index_ende": i1, "monate": monate,
            "inflation_pa": (i1 / i0) ** (12 / monate) - 1}


# ---------------------------------------------------------------- Bausteine der Säule

def paket_gewichte(emp):
    return {e["ticker"]: float(e["anteil_prozent"]) / 100 for e in (emp or {}).get("empfehlungen", [])
            if e.get("anteil_prozent")}


def vergleich_6040(pr):
    einst = (pr or {}).get("einstellungen") or {}
    welt = einst.get("vergleich_welt", "IWDA.AS")
    anl = einst.get("vergleich_anleihen", "EUNH.DE")
    a = float(einst.get("anteil_aktien_60_40", 60)) / 100
    return {welt: a, anl: 1 - a}


def _gewichtete_korrelation(kz, gewichte):
    korr = (kz or {}).get("korrelation") or {}
    tk, mat = korr.get("ticker") or [], korr.get("matrix") or []
    t = [x for x in gewichte if gewichte[x]]
    if len(t) < 2 or any(x not in tk for x in t):
        return None
    summe = wsum = 0.0
    for i in range(len(t)):
        for k in range(i + 1, len(t)):
            r = mat[tk.index(t[i])][tk.index(t[k])]
            if r is None:
                return None
            w = gewichte[t[i]] * gewichte[t[k]]
            summe += w * r
            wsum += w
    return summe / wsum if wsum else None


def _summe_gewichtet(gewichte, werte):
    """Σ Anteil × Wert; fehlt ein Wert -> (None, [fehlende])."""
    fehlt = [t for t in gewichte if werte.get(t) is None]
    if fehlt or not gewichte:
        return None, fehlt
    return round(float(sum(g * werte[t] for t, g in gewichte.items()) / sum(gewichte.values())), 10), []


def _gewichte_text(gewichte):
    return " + ".join(f"{g * 100:.0f} % {t}" for t, g in gewichte.items())


# ---------------------------------------------------------------- Zusammenbau

def baue(quellen, serien=None, hicp=None, hicp_meta=None, heute=None):
    """quellen: {'emp','kz','sz','pr','kosten'} (dicts, dürfen fehlen). serien: Ergebnis von serien_rechnen
    (oder None). hicp: {'JJJJ-MM': index}. Rückgabe: fertiges dict für investition23.json."""
    emp, kz, sz, pr, kosten = (quellen.get(k) or {} for k in ("emp", "kz", "sz", "pr", "kosten"))
    serien = serien or {}
    pk = hol(emp, "paket.kennzahlen") or {}
    gew = paket_gewichte(emp)
    g6040 = vergleich_6040(pr)
    welt_t = next(iter(g6040))
    anl_t = list(g6040)[1]
    wk = hol(kz, f"anlagen.{welt_t}") or {}
    s6040 = (serien.get("sechzig_vierzig") or {})
    k6040 = s6040.get("kennzahlen") or {}
    zm = hol(pr, "zusammenfassung.strategien") or {}
    tq = hol(pr, "zusammenfassung.trefferquote") or {}
    ohne_kurse = "Kurs-Speicher fehlt – 60/40 konnte nicht aus den Kursen gerechnet werden."
    r6040 = f"neu gerechnet: {_gewichte_text(g6040)}, täglich auf die Anteile zurückgesetzt (wie das Paket)"
    zeilen = {}

    def setze(b_key, werte, quellen_, hinweis=None, zusatz=None, bezug=None, untergrenze=None, von=None):
        zeilen[b_key] = {"werte": werte, "quellen": quellen_, "hinweis": hinweis, "zusatz": zusatz,
                         "bezug": bezug or {}, "untergrenze": untergrenze or {}, "von": von}

    def kennzahl(b_key, feld, vorzeichen=1.0, hinweis=None, zusatz=None):
        def v(x):
            x = zahl_oder_none(x)
            return None if x is None else vorzeichen * x
        vz = "−" if vorzeichen < 0 else ""
        setze(b_key, {"paket": v(pk.get(feld)), "msci_world": v(wk.get(feld)), "sechzig_vierzig": v(k6040.get(feld))},
              {"paket": q(F_EMP, f"{vz}paket.kennzahlen.{feld}"),
               "msci_world": q(F_KZ, f"{vz}anlagen.{welt_t}.{feld}"),
               "sechzig_vierzig": q(F_KURSE, f"{vz}risiko.kennzahlen(...).{feld}", r6040)},
              hinweis=hinweis if k6040 else ((hinweis + " " if hinweis else "") + ohne_kurse), zusatz=zusatz)

    # 1, 2 Ertrag
    kennzahl("ertrag_10j", "rendite_pa", hinweis=f"Rückblick {pk.get('start', '?')} bis {pk.get('ende', '?')}, in Euro.")
    kennzahl("ertrag_5j", "rendite_5j")

    # 3, 4 Zeitmaschine
    for key, feld in (("zeitmaschine_mittel", "mittel"), ("anteil_plus", "anteil_plus")):
        setze(key, {s: zahl_oder_none(hol(zm, f"{STRATEGIE[s]}.{feld}")) for s in SPALTEN},
              {s: q(F_PR, f"zusammenfassung.strategien.{STRATEGIE[s]}.{feld}") for s in SPALTEN},
              hinweis=ZEITMASCHINE + f" Anzahl Zeiträume: {hol(pr, 'zusammenfassung.anzahl')}.")

    # 5, 6 Trefferquoten (das Gegenstück zählt aus den einzelnen Zeiträumen)
    gueltig = [p for p in (pr.get("perioden") or []) if p.get("gueltig")]
    von = hol(pr, "zusammenfassung.anzahl") or len(gueltig) or None

    def zaehle(a, b):
        if not gueltig:
            return None
        return int(sum(1 for p in gueltig if (p.get("rendite") or {}).get(a, float("nan")) >
                       (p.get("rendite") or {}).get(b, float("nan"))))
    halb = von / 2 if von else None
    setze("besser_als_welt",
          {"paket": hol(tq, "welt.besser"), "msci_world": None, "sechzig_vierzig": zaehle("sechzig_vierzig", "welt")},
          {"paket": q(F_PR, "zusammenfassung.trefferquote.welt.besser"), "msci_world": None,
           "sechzig_vierzig": q(F_PR, "perioden[gueltig].rendite: sechzig_vierzig > welt (gezählt)")},
          hinweis=(ZEITMASCHINE + " MSCI World kann nicht gegen sich selbst antreten – die Ampel gegen MSCI World "
                   f"vergleicht deshalb mit der Hälfte der Zeiträume ({halb:g} von {von}). In der Spalte 60/40 steht, "
                   "wie oft 60/40 besser als MSCI World war.") if von else ZEITMASCHINE,
          bezug={"msci_world": halb}, von=von)
    setze("besser_als_6040",
          {"paket": hol(tq, "sechzig_vierzig.besser"), "msci_world": zaehle("welt", "sechzig_vierzig"),
           "sechzig_vierzig": None},
          {"paket": q(F_PR, "zusammenfassung.trefferquote.sechzig_vierzig.besser"),
           "msci_world": q(F_PR, "perioden[gueltig].rendite: welt > sechzig_vierzig (gezählt)"), "sechzig_vierzig": None},
          hinweis=(ZEITMASCHINE + " 60/40 kann nicht gegen sich selbst antreten – die Ampel gegen 60/40 vergleicht "
                   f"deshalb mit der Hälfte der Zeiträume ({halb:g} von {von}). In der Spalte MSCI World steht, wie "
                   "oft MSCI World besser als 60/40 war.") if von else ZEITMASCHINE,
          bezug={"sechzig_vierzig": halb}, von=von)

    # 7 Mehr-Ertrag über Euro-Zins
    def ueber(k):
        r, z = zahl_oder_none(k.get("rendite_pa")), zahl_oder_none(k.get("risikofrei"))
        return None if r is None or z is None else r - z
    setze("mehrertrag_zins", {"paket": ueber(pk), "msci_world": ueber(wk), "sechzig_vierzig": ueber(k6040)},
          {"paket": q(F_EMP, "paket.kennzahlen.rendite_pa − paket.kennzahlen.risikofrei"),
           "msci_world": q(F_KZ, f"anlagen.{welt_t}.rendite_pa − anlagen.{welt_t}.risikofrei"),
           "sechzig_vierzig": q(F_KURSE, "rendite_pa − risikofrei", r6040)},
          hinweis=f"Sicherer Zins: {pk.get('risikofrei_info') or 'Euro-Zins 3 Monate (Euribor, EZB)'}"
                  + ("" if k6040 else " " + ohne_kurse))

    # 8, 9 Schwankung, größter Absturz
    kennzahl("schwankung", "vola_pa")
    kennzahl("groesster_absturz", "max_drawdown",
             zusatz={s: {"hoch": k.get("drawdown_hoch"), "tief": k.get("drawdown_tief")}
                     for s, k in (("paket", pk), ("msci_world", wk), ("sechzig_vierzig", k6040))})

    # 10 Erholung (neu aus Kursen)
    werte, unter, zus = {}, {}, {}
    for s in SPALTEN:
        e = (serien.get(s) or {}).get("erholung")
        werte[s] = e["handelstage"] if e else None
        unter[s] = bool(e and not e["erholt"])
        if e:
            zus[s] = e
    rech_erh = "Tiefpunkt des größten Absturzes -> erster Kurs ≥ altes Hoch, gezählt in Handelstagen der Reihe"
    hin = "Neu gerechnet aus dem Kurs-Speicher (10 Jahre)."
    if any(unter.values()):
        hin += " Noch nicht erholt: " + ", ".join(SPALTEN_NAME[s] for s in SPALTEN if unter[s]) + \
               " – Wert = Handelstage bisher (Untergrenze)."
    if not serien:
        hin = "Kurs-Speicher fehlt – Erholungszeit konnte nicht gerechnet werden."
    setze("erholung", werte,
          {"paket": q(F_KURSE, "erholung(Paket-Reihe)", f"{rech_erh}; Paket = {_gewichte_text(gew)}, täglich auf die "
                                                         "Anteile zurückgesetzt (wie empfehlung.paket_berechnen)"),
           "msci_world": q(F_KURSE, f"erholung({welt_t})", rech_erh),
           "sechzig_vierzig": q(F_KURSE, "erholung(60/40-Reihe)", f"{rech_erh}; {r6040}")},
          hinweis=hin, zusatz=zus or None, untergrenze=unter)

    # 11 schlechteste 12 Monate (Zeitmaschine) + rollend für die festen Mischungen als Zusatz
    setze("schlechteste_12m", {s: zahl_oder_none(hol(zm, f"{STRATEGIE[s]}.schlechtester")) for s in SPALTEN},
          {s: q(F_PR, f"zusammenfassung.strategien.{STRATEGIE[s]}.schlechtester") for s in SPALTEN},
          hinweis=ZEITMASCHINE + " Zusatz „rollend“: schlechteste 365 Tage der heutigen festen Mischungen "
                                 "(10 Jahre, Start an jedem Handelstag), neu aus dem Kurs-Speicher.",
          zusatz={s: {"stichtag": hol(zm, f"{STRATEGIE[s]}.schlechtester_stichtag"),
                      "rollend_feste_mischung": (serien.get(s) or {}).get("schlechteste_12m_rollend")}
                  for s in SPALTEN})

    # 12, 13 VaR / CVaR (als Verlust negativ)
    kennzahl("var95_1m", "var95_1m", vorzeichen=-1.0)
    kennzahl("cvar95_1m", "cvar95_1m", vorzeichen=-1.0)

    # 14, 15 Sharpe, Sortino (10 Jahre) – Zusatz: 5 Jahre und Zeitmaschinen-Kette
    kennzahl("sharpe", "sharpe", hinweis="Rückblick 10 Jahre. Zusatz: 5 Jahre und Ketten-Kurve der Zeitmaschine.",
             zusatz={s: {"sharpe_5j": zahl_oder_none(k.get("sharpe_5j")),
                         "sharpe_kette_zeitmaschine": zahl_oder_none(hol(pr, f"kette.kennzahlen.{STRATEGIE[s]}.sharpe"))}
                     for s, k in (("paket", pk), ("msci_world", wk), ("sechzig_vierzig", k6040))})
    kennzahl("sortino", "sortino")

    # 16 Finanzkrise 2008: nur rechnen, wenn alle Kurse so weit zurückreichen
    w16 = {s: None for s in SPALTEN}
    for s in SPALTEN:
        k = ((serien.get(s) or {}).get("krisen") or {}).get(FINANZKRISE["name"])
        if k:
            w16[s] = k["tiefpunkt"]
    setze("krise_2008", w16, {s: q(F_KURSE, f"szenarien.historischer_test({FINANZKRISE['von']}…{FINANZKRISE['bis']})"
                                            ".tiefpunkt") for s in SPALTEN},
          hinweis=None if all(v is not None for v in w16.values()) else
          "Keine Kurse aus 2007/2008 für alle Bausteine im Speicher (IWDA.AS ab Okt. 2009, Xetra-Gold ab Nov. 2009, "
          "EUNH.DE ab Apr. 2009) – deshalb kein Wert. Nicht geschätzt, kein Ersatz-Fonds.")

    # 17, 18 Stresstests (tiefster Punkt im Krisenfenster)
    for key, name in (("krise_corona", "Corona-Crash"), ("krise_zinsschock", "Zinsschock 2022")):
        k60 = ((s6040.get("krisen") or {}).get(name)) or {}
        fenster = next((h for h in (hol(sz, "definition.historisch") or []) if h.get("name") == name), {})
        setze(key, {"paket": zahl_oder_none(hol(emp, f"paket.historisch.{name}.tiefpunkt")),
                    "msci_world": zahl_oder_none(hol(sz, f"anlagen.{welt_t}.historisch.{name}.tiefpunkt")),
                    "sechzig_vierzig": zahl_oder_none(k60.get("tiefpunkt"))},
              {"paket": q(F_EMP, f"paket.historisch.{name}.tiefpunkt"),
               "msci_world": q(F_SZ, f"anlagen.{welt_t}.historisch.{name}.tiefpunkt"),
               "sechzig_vierzig": q(F_KURSE, f"szenarien.historischer_test({name}).tiefpunkt",
                                    f"{r6040}; Fenster wie ausgabe/szenarien.json definition.historisch")},
              hinweis=f"Fenster {fenster.get('von', '?')} bis {fenster.get('bis', '?')}; tiefster Stand gegenüber "
                      "dem Start des Fensters. Zusatz: Veränderung bis zum Ende des Fensters."
                      + ("" if k60 else " " + ohne_kurse),
              zusatz={"paket": {"veraenderung": hol(emp, f"paket.historisch.{name}.veraenderung")},
                      "msci_world": {"veraenderung": hol(sz, f"anlagen.{welt_t}.historisch.{name}.veraenderung")},
                      "sechzig_vierzig": {"veraenderung": k60.get("veraenderung")}})

    # 19 Streuung
    setze("streuung", {"paket": _gewichtete_korrelation(kz, gew), "msci_world": None,
                       "sechzig_vierzig": _gewichtete_korrelation(kz, g6040)},
          {"paket": q(F_KZ, "korrelation.matrix", f"Σ Anteil_i × Anteil_k × Korrelation_ik / Σ Anteil_i × Anteil_k "
                                                   f"für {_gewichte_text(gew)}"),
           "msci_world": None,
           "sechzig_vierzig": q(F_KZ, "korrelation.matrix", f"Korrelation {welt_t} – {anl_t}")},
          hinweis="MSCI World ist ein einzelner Fonds (ein Baustein) – Gleichlauf zwischen Bausteinen gibt es dort "
                  "nicht, deshalb kein Wert. Basis: Monatsrenditen in Euro, 10 Jahre.")

    # 20 Euro-Anteil, 21 Kosten
    eu = {t: (zahl_oder_none(v.get("euro_prozent")) / 100 if zahl_oder_none(v.get("euro_prozent")) is not None else None)
          for t, v in (hol(kosten, "euro_anteil.bausteine") or {}).items()}
    eu_p, eu_f = _summe_gewichtet(gew, eu)
    eu_6, eu_6f = _summe_gewichtet(g6040, eu)
    eu_w = eu.get(welt_t)
    fehlt = sorted(set(eu_f + eu_6f + ([] if eu_w is not None else [welt_t])))
    setze("euro_anteil", {"paket": eu_p, "msci_world": eu_w, "sechzig_vierzig": eu_6},
          {"paket": q(F_KOSTEN, "euro_anteil.bausteine.*.euro_prozent", f"gewichtet: {_gewichte_text(gew)}"),
           "msci_world": q(F_KOSTEN, f"euro_anteil.bausteine.{welt_t}.euro_prozent"),
           "sechzig_vierzig": q(F_KOSTEN, "euro_anteil.bausteine.*.euro_prozent", f"gewichtet: {_gewichte_text(g6040)}")},
          hinweis=(hol(kosten, "euro_anteil.regel") or "") +
                  (f" Fehlt in recherche/kosten.json: {', '.join(fehlt)}." if fehlt else ""))

    ter = {t: (round(zahl_oder_none(v.get("ter_prozent")) / 100, 8) if zahl_oder_none(v.get("ter_prozent")) is not None
               else None)
           for t, v in (hol(kosten, "ter") or {}).items()}
    t_p, t_f = _summe_gewichtet(gew, ter)
    t_6, t_6f = _summe_gewichtet(g6040, ter)
    t_w = ter.get(welt_t)
    fehlt = sorted(set(t_f + t_6f + ([] if t_w is not None else [welt_t])))
    gold = [t for t in gew if hol(kosten, f"ter.{t}.verwahrentgelt_prozent_pro_jahr") is not None]
    hin21 = ("TER laut Anbieter-Seite (Quelle und Datum je Baustein in recherche/kosten.json). MSCI World = TER von "
             f"{welt_t}. 60/40 = {_gewichte_text(g6040)} – dieselben Fonds wie in der Zeitmaschine.")
    for t in gold:
        vj = hol(kosten, f"ter.{t}.verwahrentgelt_prozent_pro_jahr")
        vj_text = f"{vj:.2f}".replace(".", ",")
        hin21 += (f" {t} hat keine TER/Managementgebühr; dazu kommt evtl. ein Verwahrentgelt von {vj_text} % pro "
                  "Jahr zzgl. MwSt. – nur wenn die eigene Depotbank es weitergibt (nicht eingerechnet).")
    if fehlt:
        hin21 += f" Fehlt in recherche/kosten.json: {', '.join(fehlt)}."
    setze("kosten", {"paket": t_p, "msci_world": t_w, "sechzig_vierzig": t_6},
          {"paket": q(F_KOSTEN, "ter.*.ter_prozent", f"gewichtet: {_gewichte_text(gew)}"),
           "msci_world": q(F_KOSTEN, f"ter.{welt_t}.ter_prozent"),
           "sechzig_vierzig": q(F_KOSTEN, "ter.*.ter_prozent", f"gewichtet: {_gewichte_text(g6040)}")},
          hinweis=hin21,
          zusatz={"bausteine": {t: {"ter": ter.get(t), "quelle_url": hol(kosten, f"ter.{t}.quelle_url"),
                                    "abgerufen": hol(kosten, f"ter.{t}.abgerufen")}
                                for t in list(gew) + [x for x in g6040 if x not in gew]}})

    # 22 kaufbar
    def kaufbar_kz(t):
        v = hol(kz, f"anlagen.{t}.kaufbar_eu")
        return v if isinstance(v, bool) else None
    emp_k = [e.get("kaufbar_eu") for e in emp.get("empfehlungen", [])]
    k_p = all(emp_k) if emp_k and all(isinstance(x, bool) for x in emp_k) else None
    k_6 = [kaufbar_kz(t) for t in g6040]
    setze("kaufbar", {"paket": k_p, "msci_world": kaufbar_kz(welt_t),
                      "sechzig_vierzig": all(k_6) if all(isinstance(x, bool) for x in k_6) else None},
          {"paket": q(F_EMP, "empfehlungen[*].kaufbar_eu (alle)"), "msci_world": q(F_KZ, f"anlagen.{welt_t}.kaufbar_eu"),
           "sechzig_vierzig": q(F_KZ, f"anlagen.{welt_t}.kaufbar_eu und anlagen.{anl_t}.kaufbar_eu")},
          hinweis="Kaufbar = europäischer Fonds/ETC mit Basisinformationsblatt (PRIIPs), in Euro handelbar "
                  "(Feld kaufbar_eu aus universum.json).")

    # 23 Ertrag nach Inflation
    infl = inflation_pa(hicp, pk.get("ende") or wk.get("ende"), pk.get("datenjahre") or wk.get("datenjahre"))

    def real(k):
        r = zahl_oder_none(k.get("rendite_pa"))
        return None if r is None or infl is None else (1 + r) / (1 + infl["inflation_pa"]) - 1
    r_inf = (f"(1 + rendite_pa) / (1 + Inflation pro Jahr) − 1; Inflation = HICP Euroraum "
             f"{infl['start_monat']} -> {infl['end_monat']}: {infl['inflation_pa'] * 100:.2f} % pro Jahr"
             if infl else None)
    if infl:
        hin23 = (f"Teuerung Euroraum (Eurostat prc_hicp_minr, HICP-Index, Monat {infl['start_monat']} bis "
                 f"{infl['end_monat']} = letzter veröffentlichter Monat, gleich lang wie der Rückblick): "
                 + f"{infl['inflation_pa'] * 100:.2f}".replace(".", ",") + " % pro Jahr.")
    else:
        hin23 = "Keine Inflationsdaten im Speicher (Eurostat prc_hicp_minr nicht geladen) – kein Wert, nicht geschätzt."
    setze("ertrag_real", {"paket": real(pk), "msci_world": real(wk), "sechzig_vierzig": real(k6040)},
          {"paket": q(F_EMP, "paket.kennzahlen.rendite_pa + Eurostat prc_hicp_minr (EA, I15)", r_inf),
           "msci_world": q(F_KZ, f"anlagen.{welt_t}.rendite_pa + Eurostat prc_hicp_minr (EA, I15)", r_inf),
           "sechzig_vierzig": q(F_KURSE, "rendite_pa + Eurostat prc_hicp_minr (EA, I15)", f"{r6040}; {r_inf}")},
          hinweis=hin23 + ("" if k6040 else " " + ohne_kurse))

    # ---------------------------------------------------------- Einträge zusammensetzen
    bereiche = []
    zaehler = {s: {BESSER: 0, AEHNLICH: 0, SCHLECHTER: 0, "ohne": 0} for s in ("msci_world", "sechzig_vierzig")}
    for b in BEREICHE:
        z = zeilen[b["key"]]
        w, un = z["werte"], z["untergrenze"]
        eintrag = {k: b[k] for k in ("id", "gruppe", "key", "name", "erklaerung", "einheit", "format", "richtung")}
        eintrag["toleranz"] = (dict(b["toleranz"], text=toleranz_text(b)) if b["toleranz"] else
                               {"text": "ja/nein: gleich = ähnlich"})
        for s in SPALTEN:
            eintrag[s] = w.get(s)
        eintrag["anzeige"] = {s: anzeige(w.get(s), b["format"], z["von"], un.get(s, False)) for s in SPALTEN}
        if z["von"]:
            eintrag["von"] = z["von"]
        for s in ("msci_world", "sechzig_vierzig"):
            bez = z["bezug"].get(s)
            gegen = bez if bez is not None else w.get(s)
            a = ampel(w.get("paket"), gegen, b["richtung"], b["toleranz"],
                      a_untergrenze=un.get("paket", False), b_untergrenze=bez is None and un.get(s, False))
            eintrag[f"ampel_{s}"] = a
            if bez is not None:
                eintrag[f"ampel_{s}_bezug"] = bez
            zaehler[s][a if a else "ohne"] += 1
        eintrag["quelle"] = z["quellen"]
        hinweis = z["hinweis"]
        if b["key"] != "krise_2008":        # dort erklärt der Hinweis schon alles
            for s in SPALTEN:
                qq = z["quellen"].get(s)
                if w.get(s) is None and qq and not (hinweis and qq["datei"] == F_KURSE):
                    hinweis = ((hinweis + " ") if hinweis else "") + \
                        f"Kein Wert für {SPALTEN_NAME[s]}: fehlt in {qq['datei']} ({qq['feld']})."
        eintrag["hinweis"] = hinweis
        if z["zusatz"]:
            eintrag["zusatz"] = z["zusatz"]
        bereiche.append(eintrag)

    return {
        "stand": (heute or dt.date.today()).isoformat(),
        "saeule": "Investition",
        "titel": "Investition in 23 Bereichen – empfohlenes Paket gegen MSCI World und 60/40",
        "hinweis": "Analyse, keine Anlageberatung. Vergangenheit ist keine Garantie.",
        "vergleiche": {
            "paket": {"name": "Empfohlenes Paket", "gewichte": gew, "stand_empfehlung": emp.get("stand")},
            "msci_world": {"name": "MSCI World", "ticker": welt_t, "text": hol(kz, f"anlagen.{welt_t}.name")},
            "sechzig_vierzig": {"name": "60/40", "gewichte": g6040,
                                "text": f"{_gewichte_text(g6040)} (Welt-Aktien / Euro-Staatsanleihen, wie in der "
                                        "Zeitmaschine); Rückblick-Werte täglich auf die Anteile zurückgesetzt wie "
                                        "das Paket"},
        },
        "rueckblick": {"start": pk.get("start"), "ende": pk.get("ende"), "kurse_stand": kz.get("stand")},
        "ampel_regel": ("Paket gegen Vergleich: Unterschied ≤ Toleranz -> ähnlich, sonst besser/schlechter je nach "
                        "Richtung. Toleranz = max(absolut, relativ × größerer Betrag der beiden Werte). Fehlt ein "
                        "Wert -> keine Ampel (null)."),
        "inflation": dict(infl, quelle="Eurostat prc_hicp_minr (HICP, Euroraum EA, Index 2015=100, coicop18 TOTAL)",
                          seite=HICP_SEITE, **{k: v for k, v in (hicp_meta or {}).items() if k != "info"})
        if infl else {"fehlt": True, **(hicp_meta or {})},
        "zusammenfassung": zaehler,
        "pruefung": pruef_block(emp, kz, pr, serien, zaehle, welt_t),
        "bereiche": bereiche,
    }


def toleranz_text(b):
    t = b["toleranz"]
    fmt = b["format"]
    a = t.get("absolut", 0)
    if fmt in ("prozent", "prozent2"):
        s = f"±{a * 100:g} Prozentpunkte".replace(".", ",")
    elif fmt == "tage":
        s = f"±{a:g} Handelstage"
    elif fmt == "anzahl":
        s = f"±{a:g} Zeitraum"
    else:
        s = f"±{a:g}".replace(".", ",")
    if t.get("relativ"):
        s += f" oder ±{t['relativ'] * 100:g} % des größeren Werts (das Größere zählt)"
    return s


def pruef_block(emp, kz, pr, serien, zaehle, welt_t):
    """Gegenprobe: die neu gerechnete Paket- und Welt-Reihe muss die gespeicherten Kennzahlen treffen."""
    out = {}
    for s, k_alt in (("paket", hol(emp, "paket.kennzahlen")), ("msci_world", hol(kz, f"anlagen.{welt_t}"))):
        k_neu = (serien.get(s) or {}).get("kennzahlen")
        if not k_alt or not k_neu:
            continue
        out[s] = {f: {"gespeichert": k_alt.get(f), "neu": k_neu.get(f)}
                  for f in ("rendite_pa", "max_drawdown", "drawdown_tief")}
        out[s]["passt"] = (abs((k_alt.get("rendite_pa") or 0) - (k_neu.get("rendite_pa") or 0)) < 1e-6
                           and k_alt.get("drawdown_tief") == k_neu.get("drawdown_tief"))
    tq = hol(pr, "zusammenfassung.trefferquote") or {}
    if tq:
        out["trefferquote_nachgezaehlt"] = {"welt": [zaehle("risikowerk", "welt"), hol(tq, "welt.besser")],
                                            "sechzig_vierzig": [zaehle("risikowerk", "sechzig_vierzig"),
                                                                hol(tq, "sechzig_vierzig.besser")]}
    return out


# ---------------------------------------------------------------- Hauptprogramm

def lade_quellen():
    return {"emp": lies_json(os.path.join(daten.AUSGABE, "empfehlung.json")),
            "kz": lies_json(os.path.join(daten.AUSGABE, "kennzahlen.json")),
            "sz": lies_json(os.path.join(daten.AUSGABE, "szenarien.json")),
            "pr": lies_json(os.path.join(daten.AUSGABE, "pruefung.json")),
            "kosten": lies_json(KOSTEN_DATEI)}


def kurse_und_serien(quellen):
    """Kurse aus dem Speicher laden (10 Jahre wie kennzahlen.json; für 2008 alles ab 2005) und rechnen."""
    gew = paket_gewichte(quellen["emp"])
    g6040 = vergleich_6040(quellen["pr"])
    krisen = list(hol(quellen["sz"], "definition.historisch") or []) + [FINANZKRISE]
    ticker = set(gew) | set(g6040)
    kurse, _ = daten.lade_kurse_eur(ticker)
    serien = serien_rechnen(kurse, gew, g6040, [k for k in krisen if k["name"] != FINANZKRISE["name"]])
    # Finanzkrise: lange Reihen (ab 2005), sonst wäre 2008 nie im 10-Jahres-Fenster
    lang, _ = daten.lade_kurse_eur(ticker, rueckblick_jahre=None)
    import szenarien
    for s, r in (("paket", mischung(lang, gew)), ("sechzig_vierzig", mischung(lang, g6040)),
                 ("msci_world", (lang[next(iter(g6040))]["tage"], lang[next(iter(g6040))]["preise"])
                  if next(iter(g6040)) in lang else None)):
        if r is not None and s in serien:
            serien[s]["krisen"][FINANZKRISE["name"]] = szenarien.historischer_test(
                r[0], r[1], FINANZKRISE["von"], FINANZKRISE["bis"])
    return serien


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if "--offline" in argv:
        daten.setze_offline(True)
    print("Investition in 23 Bereichen" + (" (offline)" if daten.ist_offline() else ""))
    quellen = lade_quellen()
    if not quellen["emp"] or not hol(quellen["emp"], "paket.kennzahlen"):
        raise SystemExit("FEHLER: ausgabe/empfehlung.json fehlt oder hat kein Paket – erst start.py ausführen.")
    for k, name in (("kz", "kennzahlen.json"), ("sz", "szenarien.json"), ("pr", "pruefung.json"),
                    ("kosten", "recherche/kosten.json")):
        if not quellen[k]:
            print(f"  ! {name} fehlt – betroffene Bereiche bleiben leer")
    try:
        serien = kurse_und_serien(quellen)
    except Exception as e:  # noqa: BLE001  (fehlender Speicher darf den Rest nicht verhindern)
        print(f"  ! Kurs-Speicher nicht nutzbar ({e}) – 60/40 und Erholung bleiben leer")
        serien = {}
    hicp, meta = hole_hicp(erzwingen="--neu" in argv)
    if meta.get("info") not in ("speicher", "neu"):
        print(f"  ! Inflation: {meta.get('info')}")
    erg = baue(quellen, serien, hicp, meta)
    schreib_json(DATEI, erg)
    for b in erg["bereiche"]:
        a = b["anzeige"]
        print(f"  {b['id']:>2} {b['name'][:42]:<42} {a['paket']:>18} | {a['msci_world']:>18} | "
              f"{a['sechzig_vierzig']:>18}   {b['ampel_msci_world'] or '–':<10} {b['ampel_sechzig_vierzig'] or '–'}")
    z = erg["zusammenfassung"]
    print("  gegen MSCI World: " + ", ".join(f"{k} {v}" for k, v in z["msci_world"].items()))
    print("  gegen 60/40:      " + ", ".join(f"{k} {v}" for k, v in z["sechzig_vierzig"].items()))
    for s, p in erg["pruefung"].items():
        if isinstance(p, dict) and "passt" in p and not p["passt"]:
            print(f"  ! Gegenprobe {s}: neu gerechnete Reihe weicht von der gespeicherten ab")
    print(f"\ngeschrieben: {os.path.relpath(DATEI, daten.ORDNER)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
