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
# Rendite bis Fälligkeit (Anleihen-ETFs, Feld in recherche/anleihen.json): erlaubter Bereich in Prozent
# und höchstes Alter. Älter, unplausibel oder ungeprüft -> ignoriert (Warnung), dann zählt die Vergangenheit.
YTM_MIN, YTM_MAX = 0.0, 15.0
YTM_MAX_ALTER_TAGE = 45
NICHT_KAUFBAR_TEXT = "Vergleich – in der EU meist nicht kaufbar"

# Fach-Abteilungen: je Markt eine. "Anleihen & Gold" betreut zwei Klassen (zwei Recherche-Dateien).
ABTEILUNGEN = [
    {"id": "aktien", "name": "Aktien & ETFs", "klassen": ["aktien"]},
    {"id": "krypto", "name": "Krypto", "klassen": ["krypto"]},
    {"id": "immobilien", "name": "Immobilien", "klassen": ["immobilien"]},
    {"id": "anleihen_gold", "name": "Anleihen & Gold", "klassen": ["anleihen", "gold"]},
]
TEIL_NAMEN = {"rendite_pro_risiko": "Ertrag pro Risiko", "absicherung": "Crash-Schutz",
              "diversifikation": "Mischung", "trend": "Trend", "recherche": "Nachrichten"}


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
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None                     # true/"2" sind keine Stimmung (wie laender.zahl)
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
            "abteilungs_empfehlung": None, "warnungen": []}


def universum_klassen(uni=None):
    """TICKER (groß) -> (Ticker wie in universum.json, Klasse). None, wenn universum.json nicht lesbar ist."""
    if uni is None:
        try:
            uni = daten.lade_universum()
        except SystemExit:
            return None
    out = {}
    for a in (uni or {}).get("anlagen", []):
        if isinstance(a, dict) and isinstance(a.get("ticker"), str) and isinstance(a.get("klasse"), str):
            out[a["ticker"].strip().upper()] = (a["ticker"].strip(), a["klasse"])
    return out


def _abteilungs_empfehlung(roh, klasse, r, uni_klassen):
    """Feld 'abteilungs_empfehlung' prüfen: {"ticker", "begruendung", "vertrauen": 1-5, "gegenargumente": [..]}.
    Falsch aufgebaut, unbekannter Ticker oder Ticker aus einer anderen Klasse -> ignoriert (Warnung).
    'zaehlt' = nur nach Skeptiker-Prüfung und mit Quellen; nur dann darf sie bei Gleichstand helfen."""
    ae = roh.get("abteilungs_empfehlung")
    if ae is None:
        return None

    def weg(grund):
        r["warnungen"].append(f"Abteilungs-Empfehlung ignoriert: {grund}")
        return None
    if not isinstance(ae, dict):
        return weg("kein Objekt")
    t = ae.get("ticker")
    if not isinstance(t, str) or not t.strip():
        return weg("Ticker fehlt")
    if uni_klassen is None:
        return weg("universum.json nicht lesbar – Ticker nicht prüfbar")
    eintrag = uni_klassen.get(t.strip().upper())
    if eintrag is None:
        return weg(f"{_text(t, 20)} steht nicht in universum.json")
    ticker, ticker_klasse = eintrag
    if ticker_klasse != klasse:
        return weg(f"{ticker} gehört zu {ticker_klasse}, nicht zu {klasse}")
    v = ae.get("vertrauen")
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not float(v).is_integer() or not 1 <= v <= 5:
        return weg("Vertrauen muss eine ganze Zahl von 1 bis 5 sein")
    begruendung = _text(ae.get("begruendung"))
    if not begruendung:
        return weg("Begründung fehlt")
    gegen = ae.get("gegenargumente")
    if gegen is None:
        gegen = []
    if not isinstance(gegen, list):
        return weg("Gegenargumente sind keine Liste")
    zaehlt = r["geprueft_von_skeptiker"] and bool(r["quellen"])
    if not zaehlt:
        r["warnungen"].append("Abteilungs-Empfehlung zählt erst nach Skeptiker-Prüfung (mit Quellen)")
    return {"ticker": ticker, "begruendung": begruendung, "vertrauen": int(v),
            "gegenargumente": _textliste(gegen), "zaehlt": zaehlt}


def _rendite_bis_faelligkeit(x, ticker, klasse, r):
    """Feld 'rendite_bis_faelligkeit' einer Anlage prüfen: {"wert": 3.43, "stand": "YYYY-MM-DD", "quelle_url": "https://..."}.
    Gilt nur für Anleihen, nur nach Skeptiker-Prüfung, Wert 0–15 %, Stand höchstens 45 Tage alt und nicht in der
    Zukunft. Alles andere -> None + Warnung (dann zählt im Zins-Test wie bisher die Vergangenheit)."""
    if x is None:
        return None

    def weg(grund):
        r["warnungen"].append(f"Rendite bis Fälligkeit für {_text(ticker, 20)} ignoriert: {grund}")
        return None
    if klasse != "anleihen":
        return weg("nur für Anleihen")
    if not isinstance(x, dict):
        return weg("kein Objekt")
    w = x.get("wert")
    if isinstance(w, bool) or not isinstance(w, (int, float)) or not np.isfinite(w):
        return weg("Wert ist keine Zahl")
    if not YTM_MIN <= w <= YTM_MAX:
        return weg(f"Wert {w} liegt nicht zwischen {YTM_MIN:g} und {YTM_MAX:g} %")
    stand = _datum(x.get("stand"))
    if not stand:
        return weg("Datum fehlt oder ist falsch (YYYY-MM-DD)")
    alter = (dt.date.today() - dt.date.fromisoformat(stand)).days
    if alter < 0:
        return weg(f"Datum {stand} liegt in der Zukunft")
    if alter > YTM_MAX_ALTER_TAGE:
        return weg(f"Stand {stand} ist {alter} Tage alt (höchstens {YTM_MAX_ALTER_TAGE})")
    url = x.get("quelle_url")
    if not isinstance(url, str) or not re.match(r"^https?://\S+$", url.strip()):
        return weg("Quelle (quelle_url) fehlt")
    if not r["geprueft_von_skeptiker"]:
        return weg("Datei nicht vom Skeptiker geprüft")
    return {"wert": float(w), "stand": stand, "quelle_url": url.strip()}


def lade_recherche(klasse, uni=None):
    """Liest recherche/{klasse}.json und prüft jedes Feld. Kaputtes wird
    weggelassen und als Warnung vermerkt – das Programm bricht nie ab.
    uni: Inhalt von universum.json (sonst wird die Datei gelesen) – nur für die Abteilungs-Empfehlung."""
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
    r["skeptiker_notizen"] = _text(roh.get("skeptiker_notizen"), 2000)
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
        eintrag = {"stimmung": s, "begruendung": _text(a.get("begruendung")),
                   "risiken": _textliste(a.get("risiken")), "chancen": _textliste(a.get("chancen"))}
        ytm = _rendite_bis_faelligkeit(a.get("rendite_bis_faelligkeit"), a["ticker"].strip(), klasse, r)
        if ytm:
            eintrag["rendite_bis_faelligkeit"] = ytm
        r["anlagen"][a["ticker"].strip().upper()] = eintrag
    r["abteilungs_empfehlung"] = _abteilungs_empfehlung(roh, klasse, r, universum_klassen(uni))
    ae = r["abteilungs_empfehlung"]
    if ae:
        if uni is None:
            try:
                uni = daten.lade_universum()
            except SystemExit:
                uni = None
        info = next((x for x in (uni or {}).get("anlagen", []) if isinstance(x, dict) and x.get("ticker") == ae["ticker"]), {})
        if info.get("kaufbar_eu") is False:
            r["warnungen"].append(f"Tipp {ae['ticker']} ist in der EU meist nicht kaufbar – wird nicht empfohlen, "
                                  "solange die Kaufbarkeits-Regel (profil.json) an ist")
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


def nur_kaufbare_empfehlen(profil):
    """Kaufbarkeits-Regel aus profil.json (Standard: an). Nur ein echtes false schaltet sie aus."""
    return (profil.get("kaufbarkeit") or {}).get("nur_kaufbare_empfehlen", True) is not False


def zins_test(z, eintrag, profil):
    """Womit wird 'unter dem sicheren Zins' geprüft?
    Standard (und immer in der Prüf-Abteilung, die keine Recherche hat): vergangener Ertrag p. a. gegen den
    Durchschnitt des sicheren Zinses im selben Zeitraum. Für Anleihen-ETFs im echten Lauf: Gibt es eine geprüfte
    aktuelle Rendite bis Fälligkeit (lade_recherche hat sie schon geprüft) und wird der Fonds in der Anleger-Währung
    gehandelt, zählt sie – verglichen mit dem HEUTIGEN sicheren Zins. Denn bei Anleihen sagt die Rendite bis
    Fälligkeit mehr über die nächsten Jahre als ein Rückblick mit dem Zinsschock 2022."""
    vergangen = {"basis": "vergangenheit", "ertrag": z["rendite_pa"], "zins": z.get("risikofrei", 0)}
    ytm = (eintrag or {}).get("rendite_bis_faelligkeit")
    f = profil.get("filter") or {}
    waehrung = (profil.get("waehrungsregel") or {}).get("anlegerwaehrung", "EUR")
    if (not ytm or f.get("anleihen_rendite_bis_faelligkeit_nutzen", True) is False or z.get("klasse") != "anleihen"
            or z.get("waehrung_original") != waehrung or z.get("risikofrei_aktuell") is None):
        return vergangen
    return {"basis": "rendite_bis_faelligkeit", "ertrag": ytm["wert"] / 100, "zins": z["risikofrei_aktuell"],
            "stand": ytm["stand"], "quelle_url": ytm["quelle_url"],
            "ertrag_vergangenheit": z["rendite_pa"], "zins_vergangenheit": z.get("risikofrei", 0)}


def zins_test_text(b):
    """Ein Satz für Bericht/Abteilungen: warum 'unter dem sicheren Zins' (oder nicht)."""
    zt = b.get("zins_test") or {}

    def p(x, d):
        return f"{x * 100:.{d}f}".replace(".", ",").replace("-", "−")
    if zt.get("basis") == "rendite_bis_faelligkeit":
        s = zt["stand"]
        return (f"Rendite bis Fälligkeit heute {p(zt['ertrag'], 2)} % (Anbieter, Stand {s[8:10]}.{s[5:7]}.{s[:4]}) "
                f"{'unter' if zt['ertrag'] < zt['zins'] else 'über'} dem sicheren Zins von heute ({p(zt['zins'], 2)} %)")
    if zt:
        return (f"Ertrag der letzten Jahre {p(zt['ertrag'], 1)} % p. a. "
                f"{'unter' if zt['ertrag'] < zt['zins'] else 'über'} dem sicheren Zins im selben Zeitraum ({p(zt['zins'], 1)} %)")
    return ""


def bewerte(kz, profil, recherche, sz=None):
    """Score und Profil-Filter für alle Anlagen in kz – reine Rechnung ohne Dateien.
    Wird vom normalen Lauf und von der Prüf-Abteilung (mit neutraler Recherche) benutzt.
    Rückgabe: (ergebnis je Ticker, Rangliste der geeigneten Ticker)."""
    sz = sz or {"anlagen": {}}
    g = profil["score_gewichte"]
    f = profil["filter"]
    nur_kaufbare = nur_kaufbare_empfehlen(profil)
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
        e["domizil"] = z.get("domizil", "")
        e["kaufbar_eu"] = z.get("kaufbar_eu", True) is not False
        e["kaufbar_hinweis"] = z.get("kaufbar_hinweis", "")
        e["nur_vergleich"] = nur_kaufbare and not e["kaufbar_eu"]       # bleibt sichtbar, wird nie empfohlen
        e["zins_test"] = zins_test(z, eintrag, profil)
        e["unter_sicherem_zins"] = bool(e["zins_test"]["ertrag"] < e["zins_test"]["zins"])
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
        ergebnis[t]["score_ohne_abzug"] = round(gesamt_score(teile, g), 4)
        ergebnis[t]["score"] = round(gesamt_score(teile, g, ergebnis[t]["abzuege"]), 4)  # intern genau, Anzeige rundet selbst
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


# ---------------------------------------------------------------- Fach-Abteilungen (Ranglisten je Markt)

def _abteilungs_platz(b, nr):
    """Ein Podest-Platz: Score, die 2 stärksten Teil-Noten und alle Abzüge/Grenzen (aus bewerte())."""
    teile = b.get("teile") or {}
    # Stärken = die 2 besten Teil-Noten über dem Durchschnitt (0,5); neutrale Nachrichten (0,5) sind keine Stärke
    staerken = sorted(((k, v) for k, v in teile.items() if k in TEIL_NAMEN and v > 0.5), key=lambda x: -x[1])[:2]
    abzuege = [{"art": a["art"], "punkte": a["punkte"], "grund": a["grund"]} for a in b.get("abzuege") or []]
    if b.get("unter_sicherem_zins"):
        abzuege.append({"art": "zins", "punkte": 0.0,
                        "grund": "Ertrag unter dem sicheren Zins – nur wählbar, wenn die Klasse nichts Besseres hat"
                                 + (f" ({zins_test_text(b)})" if b.get("zins_test") else "")})
    if b.get("nur_vergleich"):
        abzuege.append({"art": "kaufbar", "punkte": 0.0,
                        "grund": f"{NICHT_KAUFBAR_TEXT}: {b.get('kaufbar_hinweis') or 'kein Basisinformationsblatt'}"})
    if str(b.get("max_anteil_grund", "")).startswith("größter Verlust"):
        abzuege.append({"art": "grenze", "punkte": 0.0,
                        "grund": f"höchstens {b['max_anteil']} % Anteil: {b['max_anteil_grund']}"})
    return {"platz": nr, "ticker": b["ticker"], "name": b["name"], "klasse": b["klasse"], "score": b["score"],
            "score_ohne_abzug": b.get("score_ohne_abzug"), "platz_gesamt": b.get("platz"),
            "max_anteil": b.get("max_anteil"), "kaufbar_eu": b.get("kaufbar_eu", True) is not False,
            "domizil": b.get("domizil", ""), "zins_basis": (b.get("zins_test") or {}).get("basis"),
            "staerken": [{"teil": k, "name": TEIL_NAMEN[k], "note": int(round(100 * v))} for k, v in staerken],
            "abzuege": abzuege}


def abteilungen(ergebnis, rangliste, recherche):
    """Rangliste je Fach-Abteilung (Top 3 nach Score) – nur aus den fertigen Bewertungs-Ergebnissen,
    es wird nichts neu gerechnet. "je_klasse" = Top 3 jeder Klasse (wichtig für "Anleihen & Gold":
    zwei Klassen, zwei Recherche-Dateien). Dazu je Klasse der Tipp der Fach-Agenten aus der Recherche.
    Kaufbarkeits-Regel an: aufs Podest kommen nur empfehlbare (in der EU kaufbare) Anlagen; die anderen stehen
    unter "vergleich" (je Klasse, nach Score) – sichtbar, aber nie empfohlen.
    ergebnis/rangliste wie von bewerte(); recherche: {klasse: lade_recherche(...)}."""
    out = []
    for ab in ABTEILUNGEN:
        klassen = ab["klassen"]
        alle = [t for t in rangliste if ergebnis[t]["klasse"] in klassen]
        liste = [t for t in alle if not ergebnis[t].get("nur_vergleich")]
        je_klasse, vergleich = {}, {}
        for k in klassen:
            lk = [t for t in liste if ergebnis[t]["klasse"] == k]
            je_klasse[k] = [_abteilungs_platz(ergebnis[t], nr) for nr, t in enumerate(lk[:3], 1)]
            vergleich[k] = [_abteilungs_platz(ergebnis[t], None) for t in alle
                            if ergebnis[t]["klasse"] == k and ergebnis[t].get("nur_vergleich")]
        tipps = []
        for k in klassen:
            ae = (recherche.get(k) or {}).get("abteilungs_empfehlung")
            if isinstance(ae, dict) and ae.get("ticker"):
                lk = [t for t in liste if ergebnis[t]["klasse"] == k]
                b = ergebnis.get(ae["ticker"]) or {}
                tipps.append(dict(ae, klasse=k, platz_in_klasse=lk.index(ae["ticker"]) + 1 if ae["ticker"] in lk else None,
                                  nur_vergleich=bool(b.get("nur_vergleich")),
                                  recherche_stand=(recherche.get(k) or {}).get("stand") or None))
        out.append({"id": ab["id"], "name": ab["name"], "klassen": klassen, "anzahl_bewertet": len(alle),
                    "top3": [_abteilungs_platz(ergebnis[t], nr) for nr, t in enumerate(liste[:3], 1)],
                    "je_klasse": je_klasse, "vergleich": vergleich,
                    "ausgeschlossen": [{"ticker": t, "grund": b["grund"]} for t, b in ergebnis.items()
                                       if b["klasse"] in klassen and b["ausgeschlossen"]],
                    "abteilungs_empfehlungen": tipps})
    return out


ABTEILUNGEN_DATEI_HINWEIS = ("Rangliste je Fach-Abteilung (Top 3 nach Score aus bewertung.json, nur in der EU kaufbare; "
                             "'vergleich' = in der EU meist nicht kaufbar, nie empfohlen). "
                             "abteilungs_empfehlungen = Tipp der Fach-Agenten aus recherche/{klasse}.json; "
                             "zaehlt=true nur nach Skeptiker-Prüfung. Wirkung: nur bei Gleichstand "
                             "(profil.json -> abteilungen.gleichstand_punkte).")


def schreibe_abteilungen(ab, profil, endauswahl=None):
    """ausgabe/abteilungen.json – liest die Fach-Agenten in /analyse (ihre Top 3).
    endauswahl (von empfehlung.py): {ticker: anteil} der 3 Gesamt-Empfehlungen + Gleichstand-Entscheidungen."""
    out = {"stand": daten.heute(), "hinweis": ABTEILUNGEN_DATEI_HINWEIS,
           "gleichstand_punkte": gleichstand_punkte(profil), "abteilungen": ab}
    if endauswahl is not None:
        out["endauswahl"] = endauswahl
    daten.schreib_json(os.path.join(daten.AUSGABE, "abteilungen.json"), out)
    return out


def gleichstand_punkte(profil):
    """Schwelle der Gleichstand-Regel aus profil.json (Standard 1,0 Score-Punkte; Unsinn -> 1,0)."""
    v = (profil.get("abteilungen") or {}).get("gleichstand_punkte", 1.0)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not np.isfinite(v) or v < 0:
        return 1.0
    return float(v)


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

    uni = daten.lade_universum()
    recherche = {k: lade_recherche(k, uni) for k in KLASSEN}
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
              + (f"   ({abz})" if abz else "") + ("   [nur Vergleich: in der EU meist nicht kaufbar]" if e["nur_vergleich"] else ""))
    for t, e in ergebnis.items():
        if e.get("zins_test", {}).get("basis") == "rendite_bis_faelligkeit":
            print(f"   Zins-Test {t:<9} {zins_test_text(e)}")
    for t, e in ergebnis.items():
        if e["ausgeschlossen"]:
            print(f"   –  {t:<9} ausgeschlossen: {e['grund']}")

    out = {"stand": daten.heute(), "profil": profil["name"], "gewichte": g, "filter": f,
           "rueckblick": rb, "waehrungsregel": profil.get("waehrungsregel"),
           "konzentration": profil.get("konzentration"), "kaufbarkeit": profil.get("kaufbarkeit"),
           "anlagen": ergebnis, "rangliste": rangliste, "recherche": recherche}
    daten.schreib_json(os.path.join(daten.AUSGABE, "bewertung.json"), out)
    ab = abteilungen(ergebnis, rangliste, recherche)
    schreibe_abteilungen(ab, profil)
    print("   Fach-Abteilungen (Top 3 je Markt):")
    for a in ab:
        top = " | ".join(", ".join(f"{x['ticker']} {x['score']:.1f}" for x in liste) or f"{k}: keine geeignete Anlage"
                         for k, liste in a["je_klasse"].items())
        tipp = "; ".join(f"Tipp {x['ticker']} ({x['vertrauen']}/5{'' if x['zaehlt'] else ', zählt noch nicht'})"
                         for x in a["abteilungs_empfehlungen"])
        print(f"   {a['name']:<16} {top}" + (f"   [{tipp}]" if tipp else ""))
    print("   -> ausgabe/bewertung.json, ausgabe/abteilungen.json")
    return out


if __name__ == "__main__":
    main()
