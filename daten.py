"""Schritt 1: Kurse laden.

Holt Tageskurse von Yahoo Finance (ohne Schlüssel) und Marktdaten von CoinGecko.
Alles wird in cache/ gespeichert und einen Tag lang wiederverwendet.
Andere Programmteile holen sich die Kurse über lade_kurse_eur() – dort werden
US-Dollar-Kurse in Euro umgerechnet, damit alles vergleichbar ist.
"""

import concurrent.futures as cf
import csv
import datetime as dt
import io
import json
import os
import random
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import numpy as np

ORDNER = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(ORDNER, "cache")
KURS_CACHE = os.path.join(CACHE, "kurse")
AUSGABE = os.path.join(ORDNER, "ausgabe")
RECHERCHE = os.path.join(ORDNER, "recherche")
STATUS_DATEI = os.path.join(CACHE, "status.json")

# Kurse ab 2005 laden (für die Prüf-Abteilung / Zeitmaschine). Der normale Lauf rechnet
# trotzdem nur mit den letzten RUECKBLICK_JAHRE Jahren (siehe lade_kurse_eur / kuerzen).
LANG_AB = "2005-01-01"
RUECKBLICK_JAHRE = 10
YAHOO_URL = ("https://query1.finance.yahoo.com/v8/finance/chart/{t}"
             "?period1={von}&period2={bis}&interval=1d")
ZEITRAUM = f"ab {LANG_AB}"
# Sicherer Euro-Zins: 3-Monats-Euribor, Monatsdurchschnitt, EZB Data Portal (ohne Schlüssel)
EZB_EURIBOR_URL = ("https://data-api.ecb.europa.eu/service/data/FM/"
                   "M.U2.EUR.RT.MM.EURIBOR3MD_.HSTA?format=csvdata&detail=dataonly")
EURO_ZINS = "EURIBOR3M"
COINGECKO_URL = "https://api.coingecko.com/api/v3/coins/markets?vs_currency=eur&per_page=20"
HILFSREIHEN = {
    "EURUSD=X": "Wechselkurs Euro/US-Dollar",
    "^IRX": "US-Zins 3 Monate (Ersatz für den sicheren Euro-Zins)",
    "^TNX": "US-Zins 10 Jahre",
}
PAUSE_SEK = 1.0          # höfliche Pause zwischen zwei Abrufen
VERSUCHE = 4             # so oft wird ein Abruf versucht
ZEITLIMIT_SEK = 25
PARALLEL = 4             # so viele Kurse werden gleichzeitig geladen (höflich bleiben)


# ---------------------------------------------------------------- Hilfen

def konsole_utf8():
    """Damit Umlaute auch in Git Bash / beim Umleiten richtig erscheinen."""
    for strom in (sys.stdout, sys.stderr):
        try:
            strom.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


konsole_utf8()


def lies_json(pfad, standard=None):
    try:
        with open(pfad, encoding="utf-8-sig") as f:     # -sig: Dateien mit BOM (PowerShell) auch lesen
            return json.load(f)
    except (OSError, ValueError):
        return standard


def schreib_json(pfad, daten):
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    tmp = pfad + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(daten, f, ensure_ascii=False, indent=1)
    os.replace(tmp, pfad)


def lade_universum():
    u = lies_json(os.path.join(ORDNER, "universum.json"))
    if not u or "anlagen" not in u:
        raise SystemExit("FEHLER: universum.json fehlt oder ist kaputt.")
    return u


def lade_profil():
    p = lies_json(os.path.join(ORDNER, "profil.json"))
    if not p:
        raise SystemExit("FEHLER: profil.json fehlt oder ist kaputt.")
    return p


def heute():
    return dt.date.today().isoformat()


def cache_pfad(ticker):
    sicher = "".join(c if c.isalnum() or c in "-_." else "_" for c in ticker)
    return os.path.join(KURS_CACHE, sicher + ".json")


# ---------------------------------------------------------------- Netz-Schalter (Offline-Modus)

_netz = {"offline": False}
OFFLINE_TEXT = "offline – kein Internet, gespeicherte Daten werden genutzt"


def netz_pruefen(host="query1.finance.yahoo.com", port=443, zeit=5):
    """Kurzer Verbindungstest (max. ~5 s). True = Internet erreichbar."""
    try:
        with socket.create_connection((host, port), timeout=zeit):
            return True
    except OSError:
        return False


def ist_offline():
    return _netz["offline"]


def setze_offline(wert=True):
    _netz["offline"] = bool(wert)


def hole_url(url, versuche=VERSUCHE, als_text=False):
    """Lädt eine Adresse mit mehreren Versuchen und wachsenden Pausen.
    Standard: JSON-Antwort; als_text=True gibt den reinen Text zurück (z. B. CSV)."""
    if ist_offline():
        raise RuntimeError(OFFLINE_TEXT)       # nicht jedes Mal neu warten
    letzter_fehler = None
    for nr in range(versuche):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0",
                                                       "Accept": "text/csv" if als_text else "application/json"})
            with urllib.request.urlopen(req, timeout=ZEITLIMIT_SEK) as antwort:
                text = antwort.read().decode("utf-8")
                return text if als_text else json.loads(text)
        except urllib.error.HTTPError as e:
            letzter_fehler = f"HTTP {e.code}"
            if e.code == 404:
                break                      # Ticker gibt es nicht – nicht weiter probieren
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
            letzter_fehler = str(getattr(e, "reason", e))
            if not isinstance(e, ValueError) and not netz_pruefen():
                setze_offline()                # Netz ganz weg -> Rest des Laufs sofort aus dem Speicher
                raise RuntimeError(OFFLINE_TEXT) from e
        warte = 2 ** (nr + 1) + random.random()
        if nr < versuche - 1:
            print(f"      … Versuch {nr + 1} fehlgeschlagen ({letzter_fehler}), warte {warte:.0f} s")
            time.sleep(warte)
    raise RuntimeError(letzter_fehler or "unbekannter Fehler")


# ---------------------------------------------------------------- Yahoo

TAG_PUFFER_S = 3 * 3600


def yahoo_auswerten(roh, ticker):
    erg = (roh or {}).get("chart", {}).get("result")
    if not erg:
        fehler = (roh or {}).get("chart", {}).get("error") or {}
        raise RuntimeError(fehler.get("description") or "keine Daten")
    erg = erg[0]
    meta = erg.get("meta", {})
    zeiten = erg.get("timestamp") or []
    ind = erg.get("indicators", {})
    adj = (ind.get("adjclose") or [{}])[0].get("adjclose")
    schluss = (ind.get("quote") or [{}])[0].get("close")
    preise = adj if adj else schluss
    if not zeiten or not preise:
        raise RuntimeError("leere Kursreihe")
    # Tagesbalken sind auf Sitzungsbeginn bzw. Mitternacht Ortszeit gestempelt. gmtoffset ist die
    # Verschiebung von HEUTE: Devisen (00:00 London = 23:00 UTC im Sommer) landen im Winter geladen
    # sonst einen Tag zu früh (Sonntag statt Montag …). 3 h Puffer fangen die Sommerzeit-Stunde ab.
    versatz = int(meta.get("gmtoffset") or 0) + TAG_PUFFER_S
    reihe = {}
    bis_heute = heute()      # laufender Tag: Stempel = letzter Handel (z. B. 22:30 UTC) + Puffer -> nie "morgen"
    for ts, p in zip(zeiten, preise):
        if p is None or not np.isfinite(p) or p <= 0:
            continue
        tag = min(dt.datetime.fromtimestamp(ts + versatz, dt.timezone.utc).date().isoformat(), bis_heute)
        reihe[tag] = float(p)           # bei doppeltem Tag gilt der letzte Wert
    if len(reihe) < 30:
        raise RuntimeError(f"zu wenige Kurse ({len(reihe)})")
    return {
        "ticker": ticker,
        "name_yahoo": meta.get("longName") or meta.get("shortName") or ticker,
        "waehrung": meta.get("currency") or "USD",
        "abgerufen": heute(),
        "zeitraum": ZEITRAUM,
        "quelle": "Yahoo Finance (adjclose)" if adj else "Yahoo Finance (close)",
        "daten": sorted(reihe.items()),
    }


def yahoo_url(ticker):
    von = int(dt.datetime.fromisoformat(LANG_AB).replace(tzinfo=dt.timezone.utc).timestamp())
    bis = int(time.time())
    return YAHOO_URL.format(t=urllib.parse.quote(ticker), von=von, bis=bis)


def lade_yahoo(ticker, erzwingen=False):
    """Gibt (eintrag, info) zurück. info: 'cache', 'neu' oder 'alt-cache'."""
    pfad = cache_pfad(ticker)
    alt = lies_json(pfad)
    if alt and alt.get("abgerufen") == heute() and not erzwingen:
        return alt, "cache"
    try:
        roh = hole_url(yahoo_url(ticker))
        eintrag = yahoo_auswerten(roh, ticker)
        schreib_json(pfad, eintrag)
        time.sleep(PAUSE_SEK)
        return eintrag, "neu"
    except Exception as e:
        if not ist_offline():
            time.sleep(PAUSE_SEK)
        if alt and alt.get("daten"):
            return alt, f"alt-cache ({e})"
        raise


def lade_coingecko():
    pfad = os.path.join(CACHE, "coingecko.json")
    alt = lies_json(pfad)
    if alt and alt.get("abgerufen") == heute():
        return alt
    try:
        roh = hole_url(COINGECKO_URL, versuche=3)
        daten = {"abgerufen": heute(), "quelle": "CoinGecko", "coins": [
            {"symbol": (c.get("symbol") or "").upper(), "name": c.get("name"),
             "preis_eur": c.get("current_price"), "marktkap_eur": c.get("market_cap"),
             "rang": c.get("market_cap_rank"), "abstand_allzeithoch": c.get("ath_change_percentage")}
            for c in roh if isinstance(c, dict)]}
        schreib_json(pfad, daten)
        return daten
    except Exception as e:
        print(f"   ! CoinGecko nicht erreichbar ({e}) – geht auch ohne.")
        return alt


# ---------------------------------------------------------------- Sicherer Euro-Zins (EZB)

def ezb_auswerten(text):
    """CSV der EZB -> Liste [(tag, zins_in_prozent)]. Der Monatsdurchschnitt steht erst am
    Monatsende fest – darum bekommt jeder Wert den letzten Tag seines Monats als Datum
    (so sieht die Prüf-Abteilung nie einen Wert, der am Stichtag noch nicht bekannt war)."""
    reihe = {}
    for zeile in csv.DictReader(io.StringIO(text)):
        monat, wert = (zeile.get("TIME_PERIOD") or "").strip(), (zeile.get("OBS_VALUE") or "").strip()
        try:
            m = np.datetime64(monat, "M")
            w = float(wert)
        except ValueError:
            continue
        if not np.isfinite(w) or abs(w) > 25:
            continue
        reihe[str((m + np.timedelta64(1, "M")).astype("datetime64[D]") - np.timedelta64(1, "D"))] = w
    if len(reihe) < 24:
        raise RuntimeError(f"zu wenige Zinswerte ({len(reihe)})")
    return sorted(reihe.items())


def lade_ezb_zins(erzwingen=False):
    """3-Monats-Euribor von der EZB (Cache 1 Tag). Gibt (eintrag, info) zurück oder wirft
    einen Fehler, wenn weder Internet noch alter Cache da ist."""
    pfad = cache_pfad(EURO_ZINS)
    alt = lies_json(pfad)
    if alt and alt.get("abgerufen") == heute() and not erzwingen:
        return alt, "cache"
    try:
        daten = ezb_auswerten(hole_url(EZB_EURIBOR_URL, versuche=3, als_text=True))
        eintrag = {"ticker": EURO_ZINS, "name_yahoo": "Euribor 3 Monate (Monatsdurchschnitt)",
                   "waehrung": "EUR", "abgerufen": heute(), "einheit": "Prozent p. a.",
                   "quelle": "EZB Data Portal, Reihe FM.M.U2.EUR.RT.MM.EURIBOR3MD_.HSTA", "daten": daten}
        schreib_json(pfad, eintrag)
        return eintrag, "neu"
    except Exception as e:
        if alt and alt.get("daten"):
            return alt, f"alt-cache ({e})"
        raise


# ---------------------------------------------------------------- Kurse in Euro

def _als_arrays(eintrag):
    tage = np.array([d for d, _ in eintrag["daten"]], dtype="datetime64[D]")
    preise = np.array([p for _, p in eintrag["daten"]], dtype=float)
    return tage, preise


def lade_reihe(ticker):
    """Rohreihe aus dem Cache (Originalwährung) oder None."""
    e = lies_json(cache_pfad(ticker))
    if not e or not e.get("daten"):
        return None
    return _als_arrays(e)


def kurs_am(tage, werte, ziel_tage):
    """Letzter bekannter Wert am oder vor jedem Zieltag (für Wochenenden/Feiertage)."""
    idx = np.searchsorted(tage, ziel_tage, side="right") - 1
    ok = idx >= 0
    out = np.full(len(ziel_tage), np.nan)
    out[ok] = werte[idx[ok]]
    return out


def kuerzen(tage, preise, bis, jahre=None):
    """Nur Kurse bis einschließlich `bis` und (falls `jahre`) höchstens so viele Jahre davor.
    Der normale Lauf nutzt bis = letzter Kurs, die Prüf-Abteilung bis = Stichtag –
    dieselbe Funktion, damit beide genau gleich rechnen."""
    bis = np.datetime64(bis, "D")
    m = tage <= bis
    if jahre:
        m &= tage >= bis - np.timedelta64(int(365.25 * jahre), "D")
    return tage[m], preise[m]


FX_MAX_LUECKE_TAGE = 4


def devisen_abend(tage, werte, max_luecke=FX_MAX_LUECKE_TAGE):
    """Wechselkurs zum ABEND jedes Tages.

    Yahoo stempelt den EURUSD-Tageswert mit dem Kurs von ca. 4 Uhr früh (London). Ein US-Schlusskurs
    (22 Uhr) würde damit ~18 Stunden zu alt umgerechnet – die Euro-Schwankung von Dollar-Anlagen wird
    zu groß (Plausi-Prüfung 22.12.2026: GLD in € 18,3 % statt ~15,7 %, Xetra-Gold 15,8 %). Der zeitlich
    passende Wert ist der des NÄCHSTEN Devisen-Tags (früher Morgen, wenige Stunden nach US-Schluss).
    Darum gilt für Tag D der Wert, den Yahoo auf den nächsten Devisen-Tag stempelt (Fr -> Mo früh).
    Bei Lücken > max_luecke Kalendertagen und am letzten Tag bleibt der eigene Wert."""
    werte = np.asarray(werte, dtype=float)
    neu = werte.copy()
    m = devisen_verschoben(tage, max_luecke)
    neu[:-1][m[:-1]] = werte[1:][m[:-1]]
    return neu


def devisen_verschoben(tage, max_luecke=FX_MAX_LUECKE_TAGE):
    """True, wo devisen_abend den Wert des nächsten Devisen-Tags nimmt (gleiche Regel, eine Stelle)."""
    m = np.zeros(len(tage), dtype=bool)
    if len(tage) > 1:
        luecke = (tage[1:] - tage[:-1]).astype("timedelta64[D]").astype(int)
        m[:-1] = luecke <= max_luecke
    return m


# ---------------------------------------------------------------- Daten-Prüfung (Ausreißer, Füllwerte)
#
# Yahoo-Reihen enthalten vereinzelt eindeutige Fehler (Plausi-Prüfung 22.12.2026, docs/plausibilitaet.md):
# EURUSD=X hat 2008 an fünf Monats-8. einen Fantasiewert (z. B. 08.12.2008: 1,4918 statt EZB 1,2854) – das
# erzeugte bei ALLEN Dollar-Anlagen in Euro Scheinstürze von −12 bis −16 % (auch bei US-Staatsanleihen) mit
# Rücksprung am Folgetag. IWDA.AS beginnt mit 13 gleichen Füllkursen. Die Prüfung läuft beim LADEN
# (lade_kurse_eur), der Cache bleibt unverändert. Behandelt wird nur Eindeutiges:
#   (a) isolierter Ausreißer: Sprung UND Rücksprung am Folgetag je über der Klassen-Grenze, der Rücksprung hebt
#       den Sprung fast ganz auf, und keine Parallelreihe hat sich ähnlich bewegt -> dieser eine Tag fällt weg.
#       Echte Crashs (März 2020, FTX …) bleiben: dort fehlt der volle Rücksprung oder der Partner fiel mit.
#   (b) Füllwerte am Anfang (>= fuell_min_gleiche gleiche Kurse ab dem ersten Kurs) -> bis auf den letzten weg.
#   (c) bleibender Niveau-Sprung ohne Gegenstück in der Parallelreihe -> NUR gemeldet. Behandelt wird er nur,
#       wenn er in profil.json -> datenpruefung -> bestaetigte_spruenge mit Beleg steht.
# Alles andere (Füllwerte mitten in der Reihe, Lücken, große echte Sprünge) wird nur gemeldet.
# Maßgeblich sind die Werte in profil.json ("datenpruefung"); die Werte hier gelten, wenn dort etwas fehlt.

FX_TICKER = "EURUSD=X"
PRUEF_STANDARD = {
    "aktiv": True,
    # Tagesrendite, ab der ein Sprung "groß" ist. Aktien-ETFs: größter echter Tag seit 2005 ≈ ±15–23 % (Okt./Dez.
    # 2008, EEM). Anleihen enger (TLT 2008 ±9 %), Krypto weit (BTC 12.03.2020 −37 %). Devisen: EURUSD bewegt
    # sich selten über 2–3 % am Tag. Eine Grenze allein entfernt nie etwas (siehe Regel a).
    "grenze_tagesrendite": {"aktien": 0.10, "immobilien": 0.12, "anleihen": 0.05, "gold": 0.08, "krypto": 0.30,
                            "devisen": 0.02},
    "spike_rueckkehr": 0.75,        # Rücksprung hebt mind. 75 % des Sprungs auf (log-Renditen)
    "partner_anteil": 0.3,          # Partner bewegt sich gleichgerichtet um mind. 30 % des Sprungs -> echt
    "fuell_min_gleiche": 5,         # so viele gleiche Kurse am Anfang = Füllwerte
    "partner": {},                  # Ticker -> Liste von Parallelreihen (profil.json)
    "ausnahmen": [],                # [{ticker, tag, grund}] -> dieser Tag wird nie als Ausreißer entfernt
    "bestaetigte_spruenge": [],     # [{ticker, tag, aktion: anfang_abschneiden|angleichen, rendite, beleg}]
}


def pruef_einstellungen(profil=None):
    """Einstellungen der Daten-Prüfung: profil.json -> "datenpruefung", fehlende Werte aus PRUEF_STANDARD."""
    if profil is None:
        profil = lies_json(os.path.join(ORDNER, "profil.json")) or {}
    eigen = profil.get("datenpruefung") or {}
    e = {k: (dict(v) if isinstance(v, dict) else list(v) if isinstance(v, list) else v)
         for k, v in PRUEF_STANDARD.items()}
    for k, v in eigen.items():
        if k == "grenze_tagesrendite" and isinstance(v, dict):
            e[k].update(v)
        elif k in e:
            e[k] = v
    return e


SPIKE_MAX_LUECKE_TAGE = 4   # Rücksprung nur, wenn der nächste Kurs höchstens 4 Kalendertage später kommt (Fr->Di)


def _fund(ticker, tag, art, wert, aktion, grund=""):
    return {"ticker": ticker, "tag": str(tag), "art": art,
            "wert": None if wert is None else round(float(wert), 6), "aktion": aktion, "grund": grund}


def _partner_bewegung(partner, tage, i):
    """Log-Bewegungen der Parallelreihen um den Sprung an Index i. Drei Fenster, weil Börsen zu verschiedenen
    Uhrzeiten schließen (Xetra 17:30, New York 22:00): Vortag->Tag, Vortag->Folgetag, Vorvortag->Tag.
    Rückgabe: Liste (partner, fenster_text, log_bewegung)."""
    n = len(tage)
    fenster = [(i - 1, i), (i - 1, min(i + 1, n - 1)), (max(i - 2, 0), i)]
    out = []
    for name, (pt, pp) in partner.items():
        for a, b in fenster:
            if a == b:
                continue
            w = kurs_am(pt, pp, tage[[a, b]])
            if np.isnan(w).any() or pt[0] > tage[a] or pt[-1] < tage[b]:
                continue                       # Partner hat für dieses Fenster keine echten Kurse
            out.append((name, f"{tage[a]}..{tage[b]}", float(np.log(w[1] / w[0]))))
    return out


def _bestaetigt(bewegungen, sprung, anteil):
    """Erste Parallel-Bewegung in gleicher Richtung mit mind. `anteil` der Sprunghöhe (oder None)."""
    for name, fenster, pm in bewegungen:
        if np.sign(pm) == np.sign(sprung) and abs(pm) >= anteil * abs(sprung):
            return name, fenster, pm
    return None


def pruefe_reihe(ticker, tage, preise, klasse, einst=None, partner=None):
    """Prüft eine Rohreihe (Originalwährung) und bereinigt nur eindeutige Fehler (siehe Kopf des Abschnitts).

    partner: dict name -> (tage, preise) der Parallelreihen (Rohreihen). Rückgabe: (tage, preise, funde).
    Ohne Auffälligkeiten kommen genau die Eingabe-Arrays zurück."""
    einst = einst or pruef_einstellungen()
    partner = partner or {}
    funde = []
    if not einst.get("aktiv", True) or len(tage) < 3:
        return tage, preise, funde
    t_ein, p_ein = tage, preise
    tage = np.asarray(tage, dtype="datetime64[D]")
    preise = np.asarray(preise, dtype=float)
    # Reihenfolge / doppelte Tage (bei doppeltem Tag gilt der letzte Wert, wie in yahoo_auswerten)
    sortiert = False
    if len(tage) > 1 and not np.all(tage[1:] > tage[:-1]):
        sortiert = True
        ordnung = np.argsort(tage, kind="stable")
        tage, preise = tage[ordnung], preise[ordnung]
        letzte = np.r_[tage[1:] != tage[:-1], True]
        for d in np.unique(tage[~letzte]):
            funde.append(_fund(ticker, d, "doppelt", None, "letzter Wert behalten"))
        tage, preise = tage[letzte], preise[letzte]
    grenze = float(einst["grenze_tagesrendite"].get(klasse, 0.10))

    # (c) bestätigte Niveau-Sprünge (nur mit Beleg in profil.json)
    for b in einst.get("bestaetigte_spruenge") or []:
        if not isinstance(b, dict) or b.get("ticker") != ticker:
            continue
        aktion = b.get("aktion")
        try:
            tag = np.datetime64(str(b.get("tag")), "D")
        except ValueError:
            funde.append(_fund(ticker, b.get("tag"), "niveau_sprung", None, "gemeldet",
                               "Eintrag in bestaetigte_spruenge ungültig: Datum nicht lesbar (Format JJJJ-MM-TT)"))
            continue
        if aktion not in ("anfang_abschneiden", "angleichen"):
            funde.append(_fund(ticker, tag, "niveau_sprung", None, "gemeldet",
                               f"Eintrag in bestaetigte_spruenge ungültig: unbekannte aktion {aktion!r} "
                               "(erlaubt: anfang_abschneiden, angleichen)"))
            continue
        i = int(np.searchsorted(tage, tag))
        if not (0 < i < len(tage)) or tage[i] != tag or abs(preise[i] / preise[i - 1] - 1) <= grenze:
            funde.append(_fund(ticker, tag, "niveau_sprung", None, "gemeldet",
                               "Eintrag in bestaetigte_spruenge greift nicht: Sprung nicht (mehr) in den Daten"))
            continue
        r = preise[i] / preise[i - 1] - 1
        if aktion == "anfang_abschneiden":
            funde.append(_fund(ticker, tag, "niveau_sprung", r, f"abgeschnitten ({i} Kurse davor entfernt)",
                               str(b.get("beleg", ""))))
            tage, preise = tage[i:], preise[i:]
        elif aktion == "angleichen":
            ziel = float(b.get("rendite", 0.0))
            faktor = preise[i] / (1 + ziel) / preise[i - 1]
            funde.append(_fund(ticker, tag, "niveau_sprung", r,
                               f"angeglichen (Kurse davor × {faktor:.4f}, Tagesrendite {ziel * 100:+.1f} %)",
                               str(b.get("beleg", ""))))
            preise = np.r_[preise[:i] * faktor, preise[i:]]

    # (b) Füllwerte am Anfang (nicht beim Wechselkurs: der ist Hilfsreihe, dort gibt es keinen Börsenstart)
    n_min = int(einst.get("fuell_min_gleiche", 5))
    if klasse != "devisen" and n_min >= 2 and len(preise) > n_min:
        anders = np.flatnonzero(preise != preise[0])
        lauf = int(anders[0]) if len(anders) else len(preise)
        if n_min <= lauf < len(preise):           # ganz konstante Reihe: nichts abschneiden (nur Tests/Spielzeug)
            funde.append(_fund(ticker, tage[0], "fuellwerte_anfang", preise[0],
                               f"abgeschnitten ({lauf - 1} Kurse, Reihe beginnt am {tage[lauf - 1]})",
                               f"{lauf} gleiche Kurse {tage[0]}..{tage[lauf - 1]}"))
            tage, preise = tage[lauf - 1:], preise[lauf - 1:]

    # (a) isolierte Ausreißer
    if len(preise) >= 3:
        lr = np.log(preise[1:] / preise[:-1])
        r = np.expm1(lr)
        weg = np.zeros(len(preise), dtype=bool)
        nie = {str(a.get("tag")) for a in einst.get("ausnahmen") or [] if isinstance(a, dict) and a.get("ticker") == ticker}
        rueck = float(einst.get("spike_rueckkehr", 0.75))
        anteil = float(einst.get("partner_anteil", 0.3))
        for k in np.flatnonzero(np.abs(r) > grenze):
            i = k + 1                              # Tag des Sprungs
            if weg[i - 1]:
                continue                           # Rücksprung eines schon entfernten Ausreißers
            sprung = lr[k]
            bew = _partner_bewegung(partner, tage, i)
            echt = _bestaetigt(bew, sprung, anteil)
            spike = (i < len(preise) - 1 and int((tage[i + 1] - tage[i]).astype(int)) <= SPIKE_MAX_LUECKE_TAGE
                     and abs(r[k + 1]) > grenze and np.sign(lr[k + 1]) == -np.sign(sprung)
                     and abs(sprung + lr[k + 1]) <= (1 - rueck) * abs(sprung))
            p_text = ", ".join(f"{n} {f}: {np.expm1(m) * 100:+.1f} %" for n, f, m in bew[:6])
            if spike and not echt and str(tage[i]) in nie:
                funde.append(_fund(ticker, tage[i], "spike", r[k], "behalten (Ausnahme in profil.json)",
                                   f"Folgetag {r[k + 1] * 100:+.1f} %"))
            elif spike and not echt:
                weg[i] = True
                funde.append(_fund(ticker, tage[i], "spike", r[k], "entfernt",
                                   f"Folgetag {r[k + 1] * 100:+.1f} %; " + (f"Partner: {p_text}" if bew else
                                                                           "kein Partner mit Daten")))
            elif echt:
                funde.append(_fund(ticker, tage[i], "grosser_sprung", r[k], "behalten (echt)",
                                   f"auch {echt[0]} {echt[1]}: {np.expm1(echt[2]) * 100:+.1f} %"))
            elif bew and (k + 1 >= len(r) or abs(r[k + 1]) < grenze):
                funde.append(_fund(ticker, tage[i], "niveau_sprung", r[k], "gemeldet",
                                   f"bleibt (Folgetag {r[k + 1] * 100:+.1f} %), kein Gegenstück: {p_text}"
                                   if k + 1 < len(r) else f"letzter Tag, kein Gegenstück: {p_text}"))
            else:
                folge = f"Folgetag {r[k + 1] * 100:+.1f} %" if k + 1 < len(r) else "letzter Kurs"
                funde.append(_fund(ticker, tage[i], "grosser_sprung", r[k], "behalten",
                                   f"{folge}; " + (f"Partner: {p_text}" if bew else "kein Partner mit Daten")))
        if weg.any():
            tage, preise = tage[~weg], preise[~weg]

    # nur melden: Füllwerte mitten in der Reihe
    if n_min >= 2 and len(preise) > n_min:
        gleich = np.r_[False, preise[1:] == preise[:-1]]
        start = np.flatnonzero(gleich & ~np.r_[False, gleich[:-1]])
        for s in start:
            e = s
            while e + 1 < len(preise) and gleich[e + 1]:
                e += 1
            if e - s + 2 >= n_min:
                funde.append(_fund(ticker, tage[s - 1], "fuellwerte_mitte", preise[s], "gemeldet",
                                   f"{e - s + 2} gleiche Kurse {tage[s - 1]}..{tage[e]}"))
    if not sortiert and not any(ist_bereinigt(f) or f["art"] == "doppelt" for f in funde):
        return t_ein, p_ein, funde                 # nichts geändert: genau die Eingabe zurück
    return tage, preise, funde


def _klassen(uni):
    k = {a["ticker"]: a["klasse"] for a in uni["anlagen"]}
    k[FX_TICKER] = "devisen"
    return k


def _bereinigt_laden(ticker, klasse, einst, roh):
    """Rohreihe aus dem Cache + Prüfung. roh: dict ticker -> (tage, preise) oder None (Zwischenspeicher je Aufruf)."""
    def hole(t):
        if t not in roh:
            roh[t] = lade_reihe(t)
        return roh[t]
    r = hole(ticker)
    if r is None:
        return None
    partner = {p: hole(p) for p in (einst.get("partner") or {}).get(ticker, []) if p != ticker}
    return pruefe_reihe(ticker, r[0], r[1], klasse, einst, {p: v for p, v in partner.items() if v is not None})


def lade_kurse_eur(nur_ticker=None, rueckblick_jahre=RUECKBLICK_JAHRE):
    """Alle Kurse aus dem Cache, in Euro umgerechnet.

    rueckblick_jahre: nur die letzten N Jahre je Anlage (Standard 10, wie bisher);
    None = alles ab 2005 (für die Prüf-Abteilung).
    Rückgabe: dict ticker -> {"tage": datetime64-Array, "preise": Array (EUR),
    "waehrung_original": "USD"/"EUR"} und eine Liste übersprungener Ticker.
    Vorher prüft pruefe_reihe jede Rohreihe (auch den Wechselkurs) und entfernt eindeutige Datenfehler.
    """
    uni = lade_universum()
    einst = pruef_einstellungen()
    klassen = _klassen(uni)
    roh = {}
    fx = _bereinigt_laden(FX_TICKER, "devisen", einst, roh)       # Dollar je 1 Euro
    fx = fx[:2] if fx is not None else None
    kurse, uebersprungen = {}, []
    for a in uni["anlagen"]:
        t = a["ticker"]
        if nur_ticker and t not in nur_ticker:
            continue
        e = lies_json(cache_pfad(t))
        if not e or not e.get("daten"):
            uebersprungen.append({"ticker": t, "grund": "keine Kursdaten geladen"})
            continue
        roh[t] = _als_arrays(e)
        tage, preise, _ = _bereinigt_laden(t, klassen[t], einst, roh)
        w = (e.get("waehrung") or "USD").upper()
        if w == "USD":
            if fx is None:
                uebersprungen.append({"ticker": t, "grund": "Wechselkurs EUR/USD fehlt"})
                continue
            # Abendkurs (siehe devisen_abend). Zusätzlich je Kurs: von welchem Tag der Wechselkurs stammt
            # und der Preis mit dem eigenen (früheren) Wechselkurs – damit die Zeitmaschine am Stichtag
            # nichts benutzt, was erst danach feststand (backtest.kurse_am).
            ft, fw = fx
            i = np.searchsorted(ft, tage, side="right") - 1
            ok = i >= 0
            tage, preise, i = tage[ok], preise[ok], i[ok]
            abend = devisen_abend(ft, fw)
            verschoben = devisen_verschoben(ft)
            fx_tag = np.where(verschoben[i], ft[np.minimum(i + 1, len(ft) - 1)], ft[i])
            preise_roh = preise / fw[i]
            preise = preise / abend[i]
        elif w != "EUR":
            uebersprungen.append({"ticker": t, "grund": f"Währung {w} wird nicht unterstützt"})
            continue
        if not len(tage):
            uebersprungen.append({"ticker": t, "grund": "keine Kurse mit passendem Wechselkurs"})
            continue
        extra = {}
        if w == "USD":
            extra = {"fx_tag": fx_tag, "preise_fx_roh": preise_roh}
        if rueckblick_jahre:
            alt_tage = tage
            tage, preise = kuerzen(tage, preise, tage[-1], rueckblick_jahre)
            if extra:
                sel = np.isin(alt_tage, tage)
                extra = {k: v[sel] for k, v in extra.items()}
        kurse[t] = {"tage": tage, "preise": preise, "waehrung_original": w, **extra}
    return kurse, uebersprungen


def _ostern(jahr):
    """Ostersonntag (gregorianisch, Gauß/Anonymus-Formel) – für die Feiertage der europäischen Börsen."""
    a, b, c = jahr % 19, jahr // 100, jahr % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    monat = (h + l - 7 * m + 114) // 31
    tag = (h + l - 7 * m + 114) % 31 + 1
    return np.datetime64(f"{jahr:04d}-{monat:02d}-{tag:02d}", "D")


def _boersengruppe(ticker):
    if ticker.endswith("-USD") or "=" in ticker or ticker.startswith("^"):
        return None                     # Krypto (7 Tage) und Hilfsreihen: kein Börsenkalender
    return ticker.rsplit(".", 1)[1] if "." in ticker else "US"


# Feste Feiertage der europäischen Börsen; 03.10. und Pfingstmontag nur in einigen Jahren (Xetra 2011–2021:
# an diesen Tagen hat keine .DE-Reihe einen Kurs) – lieber eine echte Lücke übersehen als Feiertage melden.
EU_FEIERTAGE_FEST = {"01-01", "05-01", "10-03", "12-24", "12-25", "12-26", "12-31"}


def luecken_funde(reihen):
    """Fehlende Börsentage melden (nichts wird verändert). reihen: dict ticker -> (tage, preise).
    1) Einzelne Reihe: Tag, an dem mind. die Hälfte der Geschwister derselben Börse (.DE, .AS, US) einen Kurs hat.
    2) Ganze europäische Börse: Werktag, an dem weniger als die Hälfte der Gruppe einen Kurs hat, New York aber
       gehandelt hat, und der kein üblicher Feiertag ist (Neujahr, Karfreitag, Ostermontag, 1. Mai, Pfingstmontag, 3.10., 24.–26. und 31.12.)."""
    funde = []
    gruppen = {}
    for t, r in reihen.items():
        g = _boersengruppe(t)
        if g and r is not None and len(r[0]):
            gruppen.setdefault(g, []).append(t)
    us_tage = None
    if "US" in gruppen:
        alle = np.concatenate([reihen[t][0] for t in gruppen["US"]])
        tg, n = np.unique(alle, return_counts=True)
        us_tage = tg[n * 2 >= len(gruppen["US"])]
    for g, mitglieder in gruppen.items():
        for t in mitglieder:
            andere = [reihen[x][0] for x in mitglieder if x != t]
            if not andere:
                continue
            eigen = reihen[t][0]
            alle = np.concatenate([a[(a > eigen[0]) & (a < eigen[-1])] for a in andere])
            tg, n = np.unique(alle, return_counts=True)
            aktiv = sum(((tg >= a[0]) & (tg <= a[-1])).astype(int) for a in andere)
            fehlt = tg[(n * 2 >= np.maximum(aktiv, 1)) & ~np.isin(tg, eigen)]
            for lauf in _laeufe(fehlt):
                funde.append(_fund(t, lauf[0], "luecke", len(lauf), "gemeldet",
                                   f"kein Kurs {lauf[0]}" + (f"..{lauf[-1]}" if len(lauf) > 1 else "")
                                   + f", die meisten anderen {g}-Reihen haben einen"))
        if g == "US" or us_tage is None:
            continue
        # Tage, an denen weniger als die Hälfte der schon gehandelten Reihen der Gruppe einen Kurs hat
        alle = np.concatenate([reihen[t][0] for t in mitglieder])
        gruppe_tage, n = np.unique(alle, return_counts=True)
        von = max(gruppe_tage[0], us_tage[0])
        kandidat = us_tage[(us_tage > von) & (us_tage <= gruppe_tage[-1])]
        aktiv = sum(((kandidat > reihen[t][0][0]) & (kandidat < reihen[t][0][-1])).astype(int) for t in mitglieder)
        da = np.zeros(len(kandidat), dtype=int)
        pos = np.searchsorted(gruppe_tage, kandidat)
        treffer = (pos < len(gruppe_tage)) & (gruppe_tage[np.minimum(pos, len(gruppe_tage) - 1)] == kandidat)
        da[treffer] = n[pos[treffer]]
        kandidat = kandidat[(aktiv > 0) & (da * 2 < aktiv)]
        ostern = {}
        fehlt = []
        for d in kandidat:
            j = int(str(d)[:4])
            if j not in ostern:
                o = _ostern(j)
                ostern[j] = {o - np.timedelta64(2, "D"), o + np.timedelta64(1, "D"), o + np.timedelta64(50, "D")}
            if str(d)[5:] not in EU_FEIERTAGE_FEST and d not in ostern[j]:
                fehlt.append(d)
        for lauf in _laeufe(np.array(fehlt, dtype="datetime64[D]")):
            funde.append(_fund("alle ." + g, lauf[0], "luecke", len(lauf), "gemeldet",
                               f"die meisten .{g}-Reihen haben keinen Kurs am " + ", ".join(str(d) for d in lauf)
                               + " (New York hat gehandelt, kein üblicher Feiertag) – Lücke bei Yahoo"))
    return funde


def _laeufe(tage, max_abstand=4):
    """Fehlende Tage zu Gruppen zusammenfassen (Abstand <= max_abstand Kalendertage)."""
    out = []
    for d in tage:
        if out and (d - out[-1][-1]).astype(int) <= max_abstand:
            out[-1].append(d)
        else:
            out.append([d])
    return out


def datenpruefung(einst=None):
    """Alle Reihen prüfen – genau wie lade_kurse_eur – und alle Funde zurückgeben (Liste von dicts:
    ticker, tag, art, wert, aktion, grund). Ändert nichts, schreibt nichts."""
    uni = lade_universum()
    einst = einst or pruef_einstellungen()
    klassen = _klassen(uni)
    roh, funde = {}, []
    for t in [FX_TICKER] + [a["ticker"] for a in uni["anlagen"]]:
        r = _bereinigt_laden(t, klassen[t], einst, roh)
        if r is not None:
            funde.extend(r[2])
    funde.extend(luecken_funde({t: roh.get(t) for t in klassen}))
    return funde


BEREINIGT = ("entfernt", "abgeschnitten", "angeglichen")


def ist_bereinigt(fund):
    return str(fund.get("aktion", "")).startswith(BEREINIGT)


def datenpruefung_schreiben(pfad=None):
    """Funde nach ausgabe/datenpruefung.json, Kurzfassung in cache/status.json ("datenpruefung").
    Gibt die Kurzfassung zurück."""
    einst = pruef_einstellungen()
    funde = datenpruefung(einst)
    bereinigt = [f for f in funde if ist_bereinigt(f)]
    pruefen = [f for f in funde if f["art"] == "niveau_sprung" and not ist_bereinigt(f)]
    kurz = {"stand": dt.datetime.now().isoformat(timespec="minutes"), "aktiv": bool(einst.get("aktiv", True)),
            "bereinigt": len(bereinigt), "zu_pruefen": len(pruefen), "gemeldet": len(funde) - len(bereinigt),
            "bereinigt_ticker": sorted({f["ticker"] for f in bereinigt}),
            "datei": "ausgabe/datenpruefung.json"}
    schreib_json(pfad or os.path.join(AUSGABE, "datenpruefung.json"), {
        **kurz, "erklaerung": "Daten-Prüfung beim Laden der Kurse (daten.pruefe_reihe). Der Cache bleibt unverändert. "
        "aktion 'entfernt'/'abgeschnitten'/'angeglichen' = wird so gerechnet; 'gemeldet'/'behalten' = nur zur Info. "
        "Grenzwerte und bestätigte Sprünge: profil.json -> datenpruefung.",
        "einstellungen": {k: v for k, v in einst.items() if k != "partner"},
        "funde": funde})
    status = lies_json(STATUS_DATEI, {}) or {}
    status["datenpruefung"] = kurz
    schreib_json(STATUS_DATEI, status)
    return kurz, funde


# ---------------------------------------------------------------- Hauptprogramm

def main(erzwingen=False):
    uni = lade_universum()
    print(f"Kurse laden – {len(uni['anlagen'])} Anlagen + {len(HILFSREIHEN)} Hilfsreihen")
    os.makedirs(KURS_CACHE, exist_ok=True)
    setze_offline(False)
    if not netz_pruefen():
        setze_offline()
        print("   !   Kein Internet – Offline-Modus: es werden die zuletzt gespeicherten Kurse genutzt.")
    fehlgeschlagen, alt_genutzt, geladen = [], [], []
    liste = [(t, n) for t, n in HILFSREIHEN.items()] + [(a["ticker"], a["name"]) for a in uni["anlagen"]]

    def hole(t):
        alt = lies_json(cache_pfad(t)) or {}
        # Cache aus der Zeit vor der Langzeit-Abfrage (nur 10 Jahre) einmalig erneuern
        neu_laden = erzwingen or bool(alt.get("daten") and alt.get("zeitraum") != ZEITRAUM)
        return lade_yahoo(t, neu_laden)

    # gleichzeitig laden, Ausgabe aber in fester Reihenfolge (gleiches Ergebnis wie nacheinander)
    with cf.ThreadPoolExecutor(max_workers=max(1, PARALLEL)) as pool:
        auftraege = [(t, name, pool.submit(hole, t)) for t, name in liste]
        for t, name, auftrag in auftraege:
            try:
                e, info = auftrag.result()
                n = len(e["daten"])
                print(f"   ok  {t:<9} {n:>5} Kurse ab {e['daten'][0][0]}  ({info})")
                if info.startswith("alt-cache"):
                    alt_genutzt.append({"ticker": t, "stand": e.get("abgerufen")})
                geladen.append(t)
            except Exception as e:
                print(f"   !!  {t:<9} übersprungen: {e}")
                fehlgeschlagen.append({"ticker": t, "name": name, "grund": str(e)})
    try:
        ez, info = lade_ezb_zins(erzwingen)
        print(f"   ok  Euro-Zins {len(ez['daten']):>5} Monate ab {ez['daten'][0][0][:7]}, zuletzt "
              f"{ez['daten'][-1][1]:.2f} %  (Euribor 3 Monate, EZB; {info})")
        if info.startswith("alt-cache"):
            alt_genutzt.append({"ticker": EURO_ZINS, "stand": ez.get("abgerufen")})
    except Exception as e:
        print(f"   !   Euro-Zins (EZB) nicht erreichbar ({e}) – als sicherer Zins wird ersatzweise "
              f"der US-Zins ^IRX benutzt.")
        fehlgeschlagen.append({"ticker": EURO_ZINS, "name": "Euro-Zins 3 Monate (EZB)", "grund": str(e)})
    cg = lade_coingecko()
    if cg:
        print(f"   ok  CoinGecko: {len(cg.get('coins', []))} Kryptowährungen (Stand {cg['abgerufen']})")
    schreib_json(STATUS_DATEI, {"stand": dt.datetime.now().isoformat(timespec="minutes"),
                                "geladen": geladen, "fehlgeschlagen": fehlgeschlagen,
                                "alter_cache_genutzt": alt_genutzt, "offline": ist_offline()})
    if "EURUSD=X" in [f["ticker"] for f in fehlgeschlagen] and not lade_reihe("EURUSD=X"):
        print("   ! Ohne Wechselkurs können US-Dollar-Anlagen nicht umgerechnet werden.")
    if len([t for t in geladen if t not in HILFSREIHEN]) < 3:
        raise SystemExit("FEHLER: Zu wenige Kurse geladen" + (" (kein Internet und kein Speicherstand)"
                         if ist_offline() else "") + ". Bitte Internetverbindung prüfen.")
    return geladen, fehlgeschlagen


if __name__ == "__main__":
    main(erzwingen="--neu" in sys.argv)
