"""Schritt 1: Kurse laden.

Holt Tageskurse von Yahoo Finance (ohne Schlüssel) und Marktdaten von CoinGecko.
Alles wird in cache/ gespeichert und einen Tag lang wiederverwendet.
Andere Programmteile holen sich die Kurse über lade_kurse_eur() – dort werden
US-Dollar-Kurse in Euro umgerechnet, damit alles vergleichbar ist.
"""

import datetime as dt
import json
import os
import random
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

YAHOO_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{t}?range=10y&interval=1d"
COINGECKO_URL = "https://api.coingecko.com/api/v3/coins/markets?vs_currency=eur&per_page=20"
HILFSREIHEN = {
    "EURUSD=X": "Wechselkurs Euro/US-Dollar",
    "^IRX": "US-Zins 3 Monate (risikofreier Zins)",
    "^TNX": "US-Zins 10 Jahre",
}
PAUSE_SEK = 1.0          # höfliche Pause zwischen zwei Abrufen
VERSUCHE = 4             # so oft wird ein Abruf versucht
ZEITLIMIT_SEK = 25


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
        with open(pfad, encoding="utf-8") as f:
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


def hole_url(url, versuche=VERSUCHE):
    """Lädt eine Adresse mit mehreren Versuchen und wachsenden Pausen."""
    letzter_fehler = None
    for nr in range(versuche):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0",
                                                       "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=ZEITLIMIT_SEK) as antwort:
                return json.loads(antwort.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            letzter_fehler = f"HTTP {e.code}"
            if e.code == 404:
                break                      # Ticker gibt es nicht – nicht weiter probieren
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
            letzter_fehler = str(getattr(e, "reason", e))
        warte = 2 ** (nr + 1) + random.random()
        if nr < versuche - 1:
            print(f"      … Versuch {nr + 1} fehlgeschlagen ({letzter_fehler}), warte {warte:.0f} s")
            time.sleep(warte)
    raise RuntimeError(letzter_fehler or "unbekannter Fehler")


# ---------------------------------------------------------------- Yahoo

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
    versatz = int(meta.get("gmtoffset") or 0)
    reihe = {}
    for ts, p in zip(zeiten, preise):
        if p is None or not np.isfinite(p) or p <= 0:
            continue
        tag = dt.datetime.fromtimestamp(ts + versatz, dt.timezone.utc).date().isoformat()
        reihe[tag] = float(p)           # bei doppeltem Tag gilt der letzte Wert
    if len(reihe) < 30:
        raise RuntimeError(f"zu wenige Kurse ({len(reihe)})")
    return {
        "ticker": ticker,
        "name_yahoo": meta.get("longName") or meta.get("shortName") or ticker,
        "waehrung": meta.get("currency") or "USD",
        "abgerufen": heute(),
        "quelle": "Yahoo Finance (adjclose)" if adj else "Yahoo Finance (close)",
        "daten": sorted(reihe.items()),
    }


def lade_yahoo(ticker, erzwingen=False):
    """Gibt (eintrag, info) zurück. info: 'cache', 'neu' oder 'alt-cache'."""
    pfad = cache_pfad(ticker)
    alt = lies_json(pfad)
    if alt and alt.get("abgerufen") == heute() and not erzwingen:
        return alt, "cache"
    try:
        roh = hole_url(YAHOO_URL.format(t=urllib.parse.quote(ticker)))
        eintrag = yahoo_auswerten(roh, ticker)
        schreib_json(pfad, eintrag)
        time.sleep(PAUSE_SEK)
        return eintrag, "neu"
    except Exception as e:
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


def lade_kurse_eur(nur_ticker=None):
    """Alle Kurse aus dem Cache, in Euro umgerechnet.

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
            rate = kurs_am(fx[0], fx[1], tage)
            ok = np.isfinite(rate)
            tage, preise = tage[ok], preise[ok] / rate[ok]
        elif w != "EUR":
            uebersprungen.append({"ticker": t, "grund": f"Währung {w} wird nicht unterstützt"})
            continue
        kurse[t] = {"tage": tage, "preise": preise, "waehrung_original": w}
    return kurse, uebersprungen


# ---------------------------------------------------------------- Hauptprogramm

def main(erzwingen=False):
    uni = lade_universum()
    print(f"[1/6] Kurse laden – {len(uni['anlagen'])} Anlagen + {len(HILFSREIHEN)} Hilfsreihen")
    os.makedirs(KURS_CACHE, exist_ok=True)
    fehlgeschlagen, alt_genutzt, geladen = [], [], []
    liste = [(t, n) for t, n in HILFSREIHEN.items()] + [(a["ticker"], a["name"]) for a in uni["anlagen"]]
    for t, name in liste:
        try:
            e, info = lade_yahoo(t, erzwingen)
            n = len(e["daten"])
            print(f"   ok  {t:<9} {n:>5} Kurse ab {e['daten'][0][0]}  ({info})")
            if info.startswith("alt-cache"):
                alt_genutzt.append({"ticker": t, "stand": e.get("abgerufen")})
            geladen.append(t)
        except Exception as e:
            print(f"   !!  {t:<9} übersprungen: {e}")
            fehlgeschlagen.append({"ticker": t, "name": name, "grund": str(e)})
    cg = lade_coingecko()
    if cg:
        print(f"   ok  CoinGecko: {len(cg.get('coins', []))} Kryptowährungen (Stand {cg['abgerufen']})")
    schreib_json(STATUS_DATEI, {"stand": dt.datetime.now().isoformat(timespec="minutes"),
                                "geladen": geladen, "fehlgeschlagen": fehlgeschlagen,
                                "alter_cache_genutzt": alt_genutzt})
    if "EURUSD=X" in [f["ticker"] for f in fehlgeschlagen] and not lade_reihe("EURUSD=X"):
        print("   ! Ohne Wechselkurs können US-Dollar-Anlagen nicht umgerechnet werden.")
    if len([t for t in geladen if t not in HILFSREIHEN]) < 3:
        raise SystemExit("FEHLER: Zu wenige Kurse geladen. Bitte Internetverbindung prüfen.")
    return geladen, fehlgeschlagen


if __name__ == "__main__":
    main(erzwingen="--neu" in sys.argv)
