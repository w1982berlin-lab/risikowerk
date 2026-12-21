"""Schritt 5: Bewertung (Score 0–100) und Profil-Filter.

Score = Rendite pro Risiko + Absicherung + Diversifikation + Trend + Recherche,
minus feste Abzüge (Anleihen in fremder Währung, eng gestreute Anlagen).
Rendite/Risiko und Absicherung mischen 10 Jahre und die letzten 5 Jahre,
der Trend-Teil hat einen Deckel – so gewinnt nicht einfach, was zuletzt lief.
Die Anteile stehen in profil.json und können dort geändert werden.
Die Recherche-Dateien (recherche/*.json) werden von Recherche-Agenten
geschrieben. Fehlt eine Datei, zählt die Stimmung als neutral (0).
"""

import datetime as dt
import os
import re

import numpy as np

import daten

KLASSEN = ["aktien", "krypto", "immobilien", "anleihen", "gold"]
MAX_TEXT = 600


# ---------------------------------------------------------------- Recherche einlesen (vorsichtig)

def _text(x, max_len=MAX_TEXT):
    if not isinstance(x, str):
        return ""
    x = " ".join(x.split())
    return x[:max_len] + ("…" if len(x) > max_len else "")


def _textliste(x, max_n=5):
    if isinstance(x, str):
        x = [x]
    if not isinstance(x, list):
        return []
    return [t for t in (_text(e, 300) for e in x[:max_n]) if t]


def _datum(x):
    if isinstance(x, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", x.strip()):
        try:
            return dt.date.fromisoformat(x.strip()).isoformat()
        except ValueError:
            return ""
    return ""


def _ganzzahl(x, lo, hi):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(v):
        return None
    return int(max(lo, min(hi, round(v))))


def _liste(roh, feld, r):
    """Feld muss eine Liste sein – sonst ignorieren und warnen (nie abstürzen)."""
    wert = roh.get(feld)
    if wert is None:
        return []
    if not isinstance(wert, list):
        r["warnungen"].append(f"Feld '{feld}' ist keine Liste – ignoriert")
        return []
    return wert


def leere_recherche(klasse):
    """Recherche ohne Inhalt: jede Stimmung zählt als neutral (0).
    Wird auch von der Prüf-Abteilung benutzt – für die Vergangenheit gibt es keine Nachrichten."""
    return {"klasse": klasse, "vorhanden": False, "zusammenfassung": "", "makro": [], "anlagen": {},
            "quellen": [], "geprueft_von_skeptiker": False, "skeptiker_notizen": "", "stand": "",
            "warnungen": []}


def lade_recherche(klasse):
    """Liest recherche/{klasse}.json und prüft jedes Feld. Kaputtes wird
    weggelassen und als Warnung vermerkt – das Programm bricht nie ab."""
    pfad = os.path.join(daten.RECHERCHE, f"{klasse}.json")
    leer = leere_recherche(klasse)
    if not os.path.exists(pfad):
        leer["warnungen"].append("keine Recherche")
        return leer
    roh = daten.lies_json(pfad)
    if not isinstance(roh, dict):
        leer["warnungen"].append("Datei kaputt (kein gültiges JSON) – ignoriert")
        return leer
    r = dict(leer, vorhanden=True, warnungen=[])
    if roh.get("klasse") and str(roh.get("klasse")).lower() != klasse:
        r["warnungen"].append(f"Feld 'klasse' sagt '{roh.get('klasse')}', Datei heißt {klasse}.json")
    r["stand"] = _datum(roh.get("stand"))
    if r["stand"]:
        alter = (dt.date.today() - dt.date.fromisoformat(r["stand"])).days
        if alter > 31:
            r["warnungen"].append(f"Recherche ist {alter} Tage alt")
    r["zusammenfassung"] = _text(roh.get("zusammenfassung"), 1200)

    for m in _liste(roh, "makro", r):
        if isinstance(m, dict) and _text(m.get("thema")):
            r["makro"].append({"thema": _text(m.get("thema"), 120),
                               "einschaetzung": _text(m.get("einschaetzung"), 500),
                               "wirkung": _ganzzahl(m.get("wirkung"), -1, 1) or 0})

    for q in _liste(roh, "quellen", r):
        if not isinstance(q, dict):
            continue
        url = q.get("url") if isinstance(q.get("url"), str) else ""
        url = url.strip() if re.match(r"^https?://", url.strip() or "") else ""
        titel = _text(q.get("titel"), 200)
        if titel or url:
            r["quellen"].append({"titel": titel or url, "url": url, "datum": _datum(q.get("datum"))})
    ohne_datum = sum(1 for q in r["quellen"] if not q["datum"])
    if ohne_datum:
        r["warnungen"].append(f"{ohne_datum} Quelle(n) ohne Datum")

    r["geprueft_von_skeptiker"] = roh.get("geprueft_von_skeptiker") is True
    r["skeptiker_notizen"] = _text(roh.get("skeptiker_notizen"), 1200)
    if not r["geprueft_von_skeptiker"]:
        r["warnungen"].append("nicht vom Skeptiker geprüft – Stimmung höchstens ±1")

    ohne_quelle = not r["quellen"]
    if ohne_quelle:
        r["warnungen"].append("keine Quellen – Stimmung wird nicht gezählt")
    for a in _liste(roh, "anlagen", r):
        if not isinstance(a, dict) or not isinstance(a.get("ticker"), str):
            continue
        s = _ganzzahl(a.get("stimmung"), -2, 2)
        if s is None:
            s = 0
        if ohne_quelle:
            s = 0
        elif not r["geprueft_von_skeptiker"]:
            s = max(-1, min(1, s))
        r["anlagen"][a["ticker"].strip().upper()] = {
            "stimmung": s, "begruendung": _text(a.get("begruendung")),
            "risiken": _textliste(a.get("risiken")), "chancen": _textliste(a.get("chancen"))}
    return r


# ---------------------------------------------------------------- Score

def rang(werte):
    """Platz als Zahl 0..1 (1 = bester Wert). Fehlende Werte -> 0,5."""
    w = np.array([np.nan if v is None else v for v in werte], dtype=float)
    ok = np.isfinite(w)
    out = np.full(len(w), 0.5)
    n = ok.sum()
    if n >= 2:
        reihenfolge = w[ok].argsort().argsort()
        out[ok] = reihenfolge / (n - 1)
    return out


def korrelation(kz, a, b):
    k = kz["korrelation"]
    try:
        v = k["matrix"][k["ticker"].index(a)][k["ticker"].index(b)]
    except (ValueError, IndexError):
        return None
    return v


def diversifikation(kz, ticker, andere):
    """1 = läuft völlig gegenläufig, 0,5 = unabhängig, 0 = läuft gleich."""
    werte = [korrelation(kz, ticker, o) for o in andere if o != ticker]
    werte = [w for w in werte if w is not None]
    if not werte:
        return 0.5, None
    m = float(np.mean(werte))
    return (1 - m) / 2, m


def gesamt_score(teile, gewichte, abzuege=None):
    """Score 0..100 aus den Teil-Noten, minus feste Abzüge (Währung, Konzentration)."""
    summe = sum(gewichte.values())
    s = 100 * sum(gewichte[k] * teile[k] for k in gewichte) / summe
    return max(0.0, s - sum(a["punkte"] for a in (abzuege or [])))


def abzuege_fuer(z, profil):
    """Transparente Abzüge vom Score, Regeln in profil.json."""
    out = []
    wr = profil.get("waehrungsregel") or {}
    w_anleger = wr.get("anlegerwaehrung", "EUR")
    if (wr.get("abzug_punkte") and z["klasse"] in wr.get("klassen", [])
            and z.get("waehrung_original", w_anleger) != w_anleger):
        out.append({"art": "waehrung", "punkte": float(wr["abzug_punkte"]),
                    "grund": f"Wechselkurs-Risiko: wird in {z['waehrung_original']} gehandelt, "
                             f"Anleger rechnet in {w_anleger}"})
    ko = profil.get("konzentration") or {}
    if ko.get("abzug_punkte_eng") and z.get("breite") == "eng":
        out.append({"art": "konzentration", "punkte": float(ko["abzug_punkte_eng"]),
                    "grund": "Wenig gestreut: nur eine Branche, ein Land oder eine Firma"})
    return out


def bewerte(kz, profil, recherche, sz=None):
    """Score und Profil-Filter für alle Anlagen in kz – reine Rechnung ohne Dateien.
    Wird vom normalen Lauf und von der Prüf-Abteilung (mit neutraler Recherche) benutzt.
    Rückgabe: (ergebnis je Ticker, Rangliste der geeigneten Ticker)."""
    sz = sz or {"anlagen": {}}
    g = profil["score_gewichte"]
    f = profil["filter"]
    anlagen = kz["anlagen"]
    ergebnis = {}
    geeignet = []
    for t, z in anlagen.items():
        e = {"ticker": t, "name": z["name"], "klasse": z["klasse"], "ausgeschlossen": False, "grund": ""}
        klassen_max = profil["max_anteil_klasse"].get(z["klasse"], 100)
        e["max_anteil"] = klassen_max
        e["max_anteil_grund"] = f"Profil-Grenze für {z['klasse']}"
        if z["max_drawdown"] < f["drawdown_grenze"] and f["max_anteil_bei_drawdown"] < e["max_anteil"]:
            e["max_anteil"] = f["max_anteil_bei_drawdown"]
            e["max_anteil_grund"] = (f"größter Verlust {z['max_drawdown']*100:.0f} % "
                                     f"(schlechter als {f['drawdown_grenze']*100:.0f} %)")
        if z["datenjahre"] < f["min_datenjahre"]:
            e["ausgeschlossen"] = True
            e["grund"] = f"nur {z['datenjahre']:.1f} Jahre Kursdaten (mindestens {f['min_datenjahre']} nötig)"
        r = recherche[z["klasse"]]
        eintrag = r["anlagen"].get(t.upper())
        if eintrag:
            e["stimmung"] = eintrag["stimmung"]
            e["recherche_notiz"] = eintrag["begruendung"]
            e["chancen"], e["risiken"] = eintrag["chancen"], eintrag["risiken"]
        else:
            e["stimmung"] = 0
            e["recherche_notiz"] = "keine Recherche" if not r["vorhanden"] else "keine Einschätzung zu dieser Anlage"
            e["chancen"], e["risiken"] = [], []
        e["unter_sicherem_zins"] = bool(z["rendite_pa"] < z.get("risikofrei", 0))
        ergebnis[t] = e
        if not e["ausgeschlossen"]:
            geeignet.append(t)

    # Teil-Noten (0..1) – Vergleich nur unter den geeigneten Anlagen
    def feld(name, vorzeichen=1):
        return [None if anlagen[t].get(name) is None else vorzeichen * anlagen[t][name] for t in geeignet]

    # Gegen Zufallstreffer: 10 Jahre und letzte 5 Jahre gemischt (Anteil in profil.json)
    rb = profil.get("rueckblick") or {}
    k5 = float(rb.get("anteil_letzte_5_jahre", 0))
    deckel = float(rb.get("trend_deckel", 1))

    def ertrag_pro_risiko(t, endung=""):
        """Sharpe für die Rangliste. Ist der Ertrag UNTER dem sicheren Zins, wird
        (Ertrag − Zins) × Schwankung genommen (Israelsen): sonst sähe eine ruhige
        Anlage mit kleinem Minus schlechter aus als eine wilde mit gleichem Minus."""
        z = anlagen[t]
        r, v = z.get("rendite_pa" if not endung else "rendite" + endung), z.get("vola_pa" if not endung else "vola" + endung)
        rf = z.get("risikofrei" + endung)
        if r is None or v is None or rf is None:
            return None
        ueber = r - rf
        return ueber / v if ueber >= 0 else ueber * v

    def gemischt(name):
        if name == "ertrag_pro_risiko":
            lang = rang([ertrag_pro_risiko(t) for t in geeignet])
            kurz_werte = [ertrag_pro_risiko(t, "_5j") for t in geeignet]
        else:
            lang = rang(feld(name))
            kurz_werte = feld(name + "_5j")
        if k5 <= 0 or all(v is None for v in kurz_werte):
            return lang
        kurz = rang(kurz_werte)
        kurz = np.where([v is None for v in kurz_werte], lang, kurz)
        return (1 - k5) * lang + k5 * kurz

    r_sharpe, r_sortino = gemischt("ertrag_pro_risiko"), gemischt("sortino")
    r_dd, r_cvar = gemischt("max_drawdown"), rang(feld("cvar95_1m", -1))
    r_trend, r_mom = rang(feld("trend_200")), rang(feld("momentum_12m"))
    for i, t in enumerate(geeignet):
        andere = [o for o in geeignet if anlagen[o]["klasse"] != anlagen[t]["klasse"]]
        div, mittel_korr = diversifikation(kz, t, andere)
        teile = {
            "rendite_pro_risiko": float((r_sharpe[i] + r_sortino[i]) / 2),
            "absicherung": float((r_dd[i] + r_cvar[i]) / 2),
            "diversifikation": float(div),
            "trend": float(min(deckel, (r_trend[i] + r_mom[i]) / 2)),
            "recherche": (ergebnis[t]["stimmung"] + 2) / 4,
        }
        ergebnis[t]["teile"] = teile
        ergebnis[t]["mittlere_korrelation_andere_klassen"] = mittel_korr
        ergebnis[t]["abzuege"] = abzuege_fuer(anlagen[t], profil)
        ergebnis[t]["score_ohne_abzug"] = round(gesamt_score(teile, g), 1)
        ergebnis[t]["score"] = round(gesamt_score(teile, g, ergebnis[t]["abzuege"]), 1)
        sch = sz["anlagen"].get(t, {}).get("schlimmstes")
        ergebnis[t]["schlimmstes"] = sch
    for t, e in ergebnis.items():
        if e["ausgeschlossen"]:
            e["score"] = None
            e["teile"] = None
            e["abzuege"] = []

    rangliste = sorted(geeignet, key=lambda t: -ergebnis[t]["score"])
    for platz, t in enumerate(rangliste, 1):
        ergebnis[t]["platz"] = platz
    return ergebnis, rangliste


def main():
    print("[5/7] Bewertung mit Profil", end=" ")
    profil = daten.lade_profil()
    print(f"'{profil['name']}'")
    g = profil["score_gewichte"]
    f = profil["filter"]
    kz = daten.lies_json(os.path.join(daten.AUSGABE, "kennzahlen.json"))
    sz = daten.lies_json(os.path.join(daten.AUSGABE, "szenarien.json")) or {"anlagen": {}}
    if not kz:
        raise SystemExit("FEHLER: ausgabe/kennzahlen.json fehlt – erst risiko.py ausführen.")

    recherche = {k: lade_recherche(k) for k in KLASSEN}
    for k, r in recherche.items():
        info = "vorhanden" if r["vorhanden"] else "fehlt"
        print(f"   Recherche {k:<10} {info:<9} {len(r['anlagen'])} Anlagen, {len(r['quellen'])} Quellen"
              + (f"  ({'; '.join(r['warnungen'])})" if r["warnungen"] else ""))

    ergebnis, rangliste = bewerte(kz, profil, recherche, sz)
    rb = profil.get("rueckblick") or {}
    print("   Rangliste (Top 8):")
    for t in rangliste[:8]:
        e = ergebnis[t]
        abz = ", ".join(f"-{a['punkte']:.0f} {a['art']}" for a in e["abzuege"])
        print(f"   {e['platz']:>2}. {t:<9} {e['klasse']:<10} Score {e['score']:5.1f}   max. Anteil {e['max_anteil']} %"
              + (f"   ({abz})" if abz else ""))
    for t, e in ergebnis.items():
        if e["ausgeschlossen"]:
            print(f"   –  {t:<9} ausgeschlossen: {e['grund']}")

    out = {"stand": daten.heute(), "profil": profil["name"], "gewichte": g, "filter": f,
           "rueckblick": rb, "waehrungsregel": profil.get("waehrungsregel"),
           "konzentration": profil.get("konzentration"),
           "anlagen": ergebnis, "rangliste": rangliste, "recherche": recherche}
    daten.schreib_json(os.path.join(daten.AUSGABE, "bewertung.json"), out)
    print("   -> ausgabe/bewertung.json")
    return out


if __name__ == "__main__":
    main()
