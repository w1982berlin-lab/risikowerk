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


def lade_kurse_eur(nur_ticker=None, rueckblick_jahre=RUECKBLICK_JAHRE):
    """Alle Kurse aus dem Cache, in Euro umgerechnet.

    rueckblick_jahre: nur die letzten N Jahre je Anlage (Standard 10, wie bisher);
    None = alles ab 2005 (für die Prüf-Abteilung).
    Rückgabe: dict ticker -> {"tage": datetime64-Array, "preise": Array (EUR),
    "waehrung_original": "USD"/"EUR"} und eine Liste übersprungener Ticker.
    """
    uni = lade_universum()
    fx = lade_reihe("EURUSD=X")       # Dollar je 1 Euro
    kurse, uebersprungen = {}, []
    for a in uni["anlagen"]:
        t = a["ticker"]
        if nur_ticker and t not in nur_ticker:
            continue
        e = lies_json(cache_pfad(t))
        if not e or not e.get("daten"):
            uebersprungen.append({"ticker": t, "grund": "keine Kursdaten geladen"})
            continue
        tage, preise = _als_arrays(e)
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


# ---------------------------------------------------------------- Hauptprogramm

def main(erzwingen=False):
    uni = lade_universum()
    print(f"[1/7] Kurse laden – {len(uni['anlagen'])} Anlagen + {len(HILFSREIHEN)} Hilfsreihen")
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
