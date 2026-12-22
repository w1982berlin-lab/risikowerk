"""Empfehlungs-Tagebuch und Bilanz – das Gedächtnis von RisikoWerk.

Tagebuch (lernen/tagebuch.jsonl): Jeder echte Lauf von start.py schreibt eine Zeile mit Datum,
Fingerabdruck der Regeln (profil.json), den 3 Empfehlungen (Anteil, Euro-Kurs an diesem Tag)
und den Risiko-Zahlen des Pakets. Höchstens ein Eintrag pro Kalendertag: läuft die Analyse am
selben Tag noch einmal, ERSETZT der neue Eintrag den alten (es zählt die letzte, frischeste
Analyse des Tages). Im Tagebuch steht nichts Persönliches – keine Namen, Pfade oder Geldbeträge.

Bilanz (ausgabe/bilanz.json): Bei jedem Lauf wird nachgerechnet, was aus früheren Empfehlungen
geworden ist – nach 1, 3, 6 und 12 Monaten (nur Zeiträume, die schon vorbei sind) – und was der
Weltmarkt (MSCI World) im selben Zeitraum gemacht hat. Gerechnet wird genau wie in der
Prüf-Abteilung (backtest.halten): Kauf zum letzten Kurs am Tag der Empfehlung, halten ohne
Umschichten. Grundlage sind die aktuellen Kursreihen (Start- und Endkurs aus derselben Reihe);
die im Tagebuch notierten Kurse dienen zur Dokumentation, denn Yahoo rechnet ausgeschüttete
Dividenden nachträglich in ältere Kurse ein.
"""

import hashlib
import json
import os

import numpy as np

import backtest
import daten

LERNEN = os.path.join(daten.ORDNER, "lernen")
TAGEBUCH = os.path.join(LERNEN, "tagebuch.jsonl")
BILANZ = os.path.join(daten.AUSGABE, "bilanz.json")
VERSION = 1
HORIZONTE = [1, 3, 6, 12]          # Monate
PAKET_FELDER = ["rendite_pa", "vola_pa", "max_drawdown", "var95_1m", "sharpe"]


# ---------------------------------------------------------------- Tagebuch lesen / schreiben

def profil_hash(profil):
    """Kurzer Fingerabdruck der Regeln: gleiche profil.json = gleicher Hash."""
    roh = json.dumps(profil, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(roh).hexdigest()[:12]


def lies(pfad=TAGEBUCH):
    """Alle Einträge, nach Datum sortiert. Kaputte Zeilen werden übersprungen (nie abstürzen)."""
    out = []
    try:
        with open(pfad, encoding="utf-8") as f:
            for zeile in f:
                zeile = zeile.strip()
                if not zeile:
                    continue
                try:
                    e = json.loads(zeile)
                except ValueError:
                    continue
                if isinstance(e, dict) and isinstance(e.get("datum"), str) and e.get("empfehlungen"):
                    out.append(e)
    except OSError:
        return []
    return sorted(out, key=lambda e: e["datum"])


def schreib_alle(eintraege, pfad=TAGEBUCH):
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    tmp = pfad + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        for e in sorted(eintraege, key=lambda e: e["datum"]):
            f.write(json.dumps(e, ensure_ascii=False, sort_keys=True) + "\n")
    os.replace(tmp, pfad)


def eintragen(eintrag, pfad=TAGEBUCH):
    """Eintrag speichern – höchstens einer pro Kalendertag. Gibt "neu" oder "ersetzt" zurück."""
    alle = lies(pfad)
    rest = [e for e in alle if e["datum"] != eintrag["datum"]]
    schreib_alle(rest + [eintrag], pfad)
    return "ersetzt" if len(rest) < len(alle) else "neu"


def _r(x, d=6):
    return None if x is None or not np.isfinite(x) else round(float(x), d)


def eintrag_bauen(datum, profil, empfehlungen, kurse, paket_kennzahlen=None, welt=None, zeit=None):
    """Tagebuch-Zeile bauen. empfehlungen: Liste von dicts mit ticker, name, klasse, anteil (ganze %).
    kurse: Euro-Kurse (daten.lade_kurse_eur) – daraus der letzte Kurs am oder vor `datum`."""
    def kurs(t):
        k = kurse.get(t)
        if not k or not len(k["tage"]):
            return None, None
        i = int(np.searchsorted(k["tage"], np.datetime64(datum, "D"), side="right")) - 1
        if i < 0:
            return None, None
        return _r(k["preise"][i]), str(k["tage"][i])
    picks = []
    for p in empfehlungen:
        preis, tag = kurs(p["ticker"])
        picks.append({"ticker": p["ticker"], "name": p["name"], "klasse": p["klasse"],
                      "anteil": int(p["anteil"]), "kurs_eur": preis, "kurs_datum": tag})
    e = {"version": VERSION, "datum": str(datum), "zeit": zeit, "profil": profil.get("name", ""),
         "profil_hash": profil_hash(profil), "empfehlungen": picks,
         "paket": {f: _r((paket_kennzahlen or {}).get(f)) for f in PAKET_FELDER}}
    if welt:
        preis, tag = kurs(welt)
        e["vergleich"] = {"ticker": welt, "kurs_eur": preis, "kurs_datum": tag}
    return e


# ---------------------------------------------------------------- Bilanz

def daten_ende(kurse, ticker):
    """Bis zu welchem Tag gibt es für ALLE diese Anlagen Kurse? None, wenn eine fehlt."""
    enden = []
    for t in ticker:
        k = kurse.get(t)
        if not k or not len(k["tage"]):
            return None
        enden.append(k["tage"][-1])
    return min(enden) if enden else None


def auswerten(eintrag, kurse, welt):
    """Ergebnis eines Tagebuch-Eintrags je Horizont (nur Horizonte, die schon erreicht sind)."""
    start = np.datetime64(eintrag["datum"], "D")
    gew = {p["ticker"]: p["anteil"] for p in eintrag["empfehlungen"]}
    ende_daten = daten_ende(kurse, list(gew) + [welt])
    out = {"datum": eintrag["datum"], "profil_hash": eintrag.get("profil_hash"),
           "empfehlungen": eintrag["empfehlungen"], "ergebnisse": {}, "offen": [],
           "bisher": None, "daten_bis": None if ende_daten is None else str(ende_daten)}
    for h in HORIZONTE:
        ziel = backtest.monat_plus(start, h)
        if ende_daten is None or ziel > ende_daten:
            out["offen"].append({"monate": h, "ab": str(ziel)})
            continue
        p = backtest.halten(kurse, gew, start, ziel)
        w = backtest.halten(kurse, {welt: 1.0}, start, ziel)
        if not (p and w):
            out["ergebnisse"][str(h)] = {"monate": h, "bis": str(ziel), "auswertbar": False}
            continue
        out["ergebnisse"][str(h)] = {
            "monate": h, "bis": str(ziel), "auswertbar": True,
            "paket": _r(p["rendite"]), "welt": _r(w["rendite"]), "vorsprung": _r(p["rendite"] - w["rendite"]),
            "paket_max_verlust": _r(p["max_verlust"]), "welt_max_verlust": _r(w["max_verlust"]),
            "besser": bool(p["rendite"] > w["rendite"])}
    if ende_daten is not None and ende_daten > start:
        p = backtest.halten(kurse, gew, start, ende_daten)
        w = backtest.halten(kurse, {welt: 1.0}, start, ende_daten)
        if p and w:
            out["bisher"] = {"bis": str(ende_daten), "tage": int((ende_daten - start).astype(int)),
                             "paket": _r(p["rendite"]), "welt": _r(w["rendite"])}
    return out


def bilanz_rechnen(eintraege, kurse, welt, heute):
    """Bilanz aller Tagebuch-Einträge. heute: Datum des Laufs (Einträge danach werden ignoriert)."""
    heute = np.datetime64(heute, "D")
    eintraege = [e for e in eintraege if np.datetime64(e["datum"], "D") <= heute]
    ausw = [auswerten(e, kurse, welt) for e in eintraege]
    zus = {}
    for h in HORIZONTE:
        werte = [a["ergebnisse"][str(h)] for a in ausw
                 if a["ergebnisse"].get(str(h), {}).get("auswertbar")]
        if not werte:
            continue
        p = np.array([w["paket"] for w in werte])
        v = np.array([w["welt"] for w in werte])
        zus[str(h)] = {"monate": h, "anzahl": len(werte), "paket_mittel": _r(p.mean()), "welt_mittel": _r(v.mean()),
                       "besser": int(np.sum(p > v)), "paket_plus": int(np.sum(p > 0))}
    offen = sorted(o["ab"] for a in ausw for o in a["offen"])
    naechste = offen[0] if offen else None
    if not eintraege:
        status = "leer"
        text = "Das Tagebuch ist noch leer. Der erste Lauf von start.py schreibt den ersten Eintrag."
    elif not zus:
        status = "wartet"
        text = ("Bilanz startet – erste Auswertung in 1 Monat"
                + (f" (ab {naechste[8:10]}.{naechste[5:7]}.{naechste[:4]})" if naechste else "") + ".")
    else:
        status = "laeuft"
        teile = [f"nach {z['monate']} Monat{'en' if z['monate'] > 1 else ''}: {z['besser']} von {z['anzahl']} "
                 f"besser als der Weltmarkt" for z in zus.values()]
        text = "Bilanz: " + "; ".join(teile) + "."
    return {"stand": str(heute), "version": VERSION, "status": status, "text": text, "welt": welt,
            "horizonte": HORIZONTE, "anzahl_eintraege": len(eintraege), "naechste_auswertung": naechste,
            "zusammenfassung": zus, "eintraege": ausw}


def welt_ticker(profil):
    return (profil.get("pruefung") or {}).get("vergleich_welt", "IWDA.AS")


def bilanz_erstellen(profil, heute=None, pfad=TAGEBUCH, ziel=BILANZ):
    """Liest das Tagebuch, lädt die nötigen Kurse aus dem Cache und schreibt ausgabe/bilanz.json."""
    heute = heute or daten.heute()
    eintraege = lies(pfad)
    welt = welt_ticker(profil)
    ticker = {welt} | {p["ticker"] for e in eintraege for p in e["empfehlungen"]}
    kurse, _ = daten.lade_kurse_eur(ticker, rueckblick_jahre=None) if eintraege else ({}, [])
    b = bilanz_rechnen(eintraege, kurse, welt, heute)
    daten.schreib_json(ziel, b)
    return b
