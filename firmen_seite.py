"""Firmen-Radar-Seite (Phase F4, Teil 1): die großen Firmen der Welt (Liste firmen/liste.json), je 23 Bereiche.

    python firmen_seite.py      -> ausgabe/firmen.html (eine Datei, offline, ohne Internet)

Hier wird NICHTS heruntergeladen und nichts neu gerechnet. Die Seite zeigt, was schon gespeichert ist:
  firmen/liste.json            firmen.py liste   (Auswahl nach fester Regel, Protokoll)
  firmen/zahlen.json           firmen.py zahlen  (Bereiche 1–8 mit Quelle + Datum)
  recherche/firmen/<t>.json    Recherche-Agenten (Bereiche 9–23, danach Skeptiker)
Fehlt eine Recherche-Datei: „Recherche folgt“. Ungeprüfte Dateien (skeptiker.geprueft != true) werden gezeigt,
mit dem Hinweis „noch nicht geprüft“, zählen aber NICHT beim Urteil. Kaputte/halb geschriebene Dateien
gelten als fehlend. Fehlt eine Zahl: grau „keine Daten“ mit Grund – nie geschätzt.
`kurzfassung()` liefert die Zusammenfassung für die erste Seite (ergebnis.py).
Regeln: docs/firmen_radar.md · Aussehen: docs/design.md. Analyse, keine Anlageberatung, keine Garantie.
"""
import collections
import datetime as dt
import json
import os
import re
import sys
import time

import daten
import forschung
import firmen_plan
import firmen_signal
import ergebnis as eg
from ergebnis import e, link, zahl, datum, domain

LISTE_DATEI = os.path.join(daten.ORDNER, "firmen", "liste.json")
ZAHLEN_DATEI = os.path.join(daten.ORDNER, "firmen", "zahlen.json")
RECHERCHE_ORDNER = os.path.join(daten.ORDNER, "recherche", "firmen")
DATEI = os.path.join(daten.AUSGABE, "firmen.html")

REGIONEN = ("USA", "Europa", "Asien-Pazifik", "Rest der Welt")
REGION_FARBE = {"USA": "#1f5fa8", "Europa": "#5e5ce6", "Asien-Pazifik": "#c69026", "Rest der Welt": "#1d8a3a"}

# Recherche-Bereiche 9–23 (docs/firmen_radar.md): (Gruppe, ((key, nr, name), …))
GRUPPEN_R = (
    ("Ziele", (("ziele", 9, "Erklärte Ziele"), ("ziele_erreicht", 10, "Frühere Ziele erreicht?"),
               ("investitionen", 11, "Investitionen + Forschung"))),
    ("Änderungen", (("fuehrung", 12, "Chef- / Vorstandswechsel"), ("uebernahmen", 13, "Übernahmen / Verkäufe"),
                    ("stellen", 14, "Stellenabbau / Einstellungen"))),
    ("Aktuelle Aktivität", (("produkte", 15, "Neue Produkte / Projekte"),
                            ("nachrichten_90t", 16, "Wichtigste Nachrichten (90 Tage)"),
                            ("klagen", 17, "Klagen / Strafen / Skandale"))),
    ("Risiken", (("abhaengigkeit", 18, "Abhängigkeit von Land / Kunde"),
                 ("politik", 19, "Politik, Zölle, Regulierung"), ("konkurrenz_ki", 20, "Konkurrenz + KI-Wandel"))),
    ("Zukunft", (("ausblick", 21, "Ausblick der Firma"), ("analysten", 22, "Meinung der Analysten"),
                 ("gesamturteil", 23, "KI-Gesamturteil"))),
)
BEREICH_NAME = {k: n for _, bs in GRUPPEN_R for k, _, n in bs}
BEREICH_NR = {k: nr for _, bs in GRUPPEN_R for k, nr, _ in bs}
NEWS_BEREICHE = ("nachrichten_90t", "fuehrung", "uebernahmen")
NEWS_NAME = {"nachrichten_90t": "Nachricht", "fuehrung": "Führung", "uebernahmen": "Übernahme / Verkauf"}
# Themen für „Was die großen Firmen gerade vorhaben“: die Interessen sind freie Stichworte der Recherche
# („KI-Speicher HBM“, „Gemini KI-Modelle“) – gezählt wird je Thema, wie viele Firmen mindestens ein passendes
# Stichwort haben. Stichworte ohne Thema werden einzeln gezählt. Reihenfolge = Vorrang bei der Anzeige.
THEMEN = (
    ("KI", r"\bki\b|ki-|künstliche intelligenz|\bai\b|genai|llm|sprachmodell|chatbot|gemini|copilot|hunyuan|intelligence"),
    ("Rechenzentren + Cloud", r"rechenzent|cloud|data ?cent|azure|\baws\b"),
    ("Chips + Speicher", r"chip|halbleiter|speicher|\bhbm\b|prozessor|\bgpu|\btpu|foundry|dram|nand"),
    ("Fabriken + Produktion", r"fertigung|fabrik|produktion|automatisierung|werk\b|werke\b|lieferkette"),
    ("Zukäufe + Beteiligungen", r"übernahm|zukauf|zukäuf|beteiligung|fusion|akquisi"),
    ("Aktienrückkauf + Dividende", r"rückk|rueckk|dividend|buyback|ausschütt"),
    ("Öl + Gas", r"\böl|erdöl|\bgas\b|\blng\b|förder|raffin|offshore|ölfeld"),
    ("Strom + erneuerbare Energie", r"\bstrom|erneuerbar|solar|wind|wasserstoff|klima|co2|batterie|lithium|biodiesel|kraftwerk"),
    ("Elektroautos + Mobilität", r"elektroauto|e-auto|\bev\b|fahrzeug|autonom|robotaxi|mobilität|\bauto(?!mat)"),
    ("Gesundheit + Medikamente", r"medikament|pharma|abnehm|\bglp|krebs|onkolog|impf|gesundheit|medizin|hautpflege|nahrungserg"),
    ("Cybersicherheit", r"cyber|identitätsschutz|verschlüsselung|security|\bschutz"),
    ("Spiele + Unterhaltung", r"spiel|gaming|konsole|streaming|youtube|musik|film"),
    ("Geräte + Smartphones", r"iphone|smartphone|handy|gerät|wearable|brille|smart home|\bpc\b"),
    ("Abos + Dienste", r"\babo|dienste|services|abonnement"),
    ("Ausland + neue Märkte", r"ausland|international|expansion|indien|neue märkte|venezuela|irak|israel"),
    ("Kosten senken", r"kosten|effizienz|ersparnis|sparprogramm|stellenabbau|restruktur"),
    ("Banken + Zahlungen", r"zahlung|payment|bezahl|kredit|vermögensverwalt|\bzins"),
    ("Rüstung + Raumfahrt", r"rüstung|verteidigung|raumfahrt|satellit|militär"),
    ("Online-Handel + Werbung", r"online-handel|digitaler handel|e-commerce|werbung|marketing"),
)
_THEMEN_RE = [(n, re.compile(m, re.IGNORECASE)) for n, m in THEMEN]


def themen_von(interessen):
    """['KI-Speicher HBM', …] -> ['KI', 'Chips + Speicher', …] (jedes Thema einmal, feste Reihenfolge)."""
    return [n for n, rx in _THEMEN_RE if any(rx.search(w) for w in interessen or [])]


def ohne_thema(interessen):
    return [w for w in interessen or [] if not any(rx.search(w) for _, rx in _THEMEN_RE)]


LAND_DE = {"US": "USA", "CN": "China", "HK": "Hongkong", "DE": "Deutschland", "GB": "Großbritannien", "FR": "Frankreich",
           "JP": "Japan", "CA": "Kanada", "CH": "Schweiz", "ES": "Spanien", "NL": "Niederlande", "AU": "Australien",
           "IN": "Indien", "KR": "Südkorea", "TW": "Taiwan", "BE": "Belgien", "BR": "Brasilien", "DK": "Dänemark",
           "IE": "Irland", "IT": "Italien", "SA": "Saudi-Arabien", "SE": "Schweden", "NO": "Norwegen", "FI": "Finnland",
           "AT": "Österreich", "SG": "Singapur", "AE": "Vereinigte Arabische Emirate", "MX": "Mexiko", "ZA": "Südafrika",
           "IL": "Israel", "QA": "Katar", "LU": "Luxemburg", "PT": "Portugal", "PL": "Polen"}
BEWERTUNG_TEXT = {2: "sehr gut", 1: "gut", 0: "neutral", -1: "schlecht", -2: "sehr schlecht"}

# Zahlen-Bereiche 1–8: (nr, Titel, ((key, Beschriftung, Format), …))
ZAHLEN_BEREICHE = (
    (1, "Börsenwert", (("boersenwert_eur", "in Euro", "geld"), ("boersenwert_usd", "in US-Dollar (Rangliste)", "usd"))),
    (2, "Umsatz + Wachstum", (("umsatz", "Umsatz (letztes Geschäftsjahr)", "geld"),
                              ("umsatz_wachstum_3j_pa", "Wachstum pro Jahr (3 Jahre)", "prozent_v"))),
    (3, "Gewinn + Marge", (("gewinn", "Jahresgewinn", "geld"), ("marge", "Marge (Gewinn / Umsatz)", "prozent"))),
    (4, "Schulden", (("schulden_gesamt", "Finanzschulden", "geld"), ("netto_schulden", "Netto-Schulden", "geld"),
                     ("verschuldungsgrad", "Verschuldungsgrad (Schulden / Eigenkapital)", "faktor"))),
    (5, "Kurs-Entwicklung in Euro", (("kurs_1j_eur", "1 Jahr", "prozent_v"), ("kurs_5j_eur", "5 Jahre", "prozent_v"),
                                     ("kurs_5j_eur_pa", "5 Jahre, pro Jahr", "prozent_v"))),
    (6, "Schwankung + größter Absturz", (("schwankung_5j", "Schwankung pro Jahr (5 J.)", "prozent"),
                                         ("max_absturz_5j", "größter Absturz (5 J.)", "prozent_v"))),
    (7, "Dividendenrendite", (("dividendenrendite", "letzte 12 Monate", "prozent2"),)),
    (8, "Bewertung (KGV)", (("kgv", "Börsenwert / Jahresgewinn", "faktor1"),)),
)
FORMAT = {k: f for _, _, ws in ZAHLEN_BEREICHE for k, _, f in ws}

# Tabelle: (sort-key, Kopf, Haupt-Wert, Format, Neben-Wert, Neben-Format, Neben-Text)
SPALTEN = (
    ("boersenwert", "Börsenwert", "boersenwert_eur", None, None, ""),
    ("umsatz", "Umsatz", "umsatz", "umsatz_wachstum_3j_pa", "Wachstum", "/J."),
    ("gewinn", "Gewinn", "gewinn", "marge", "Marge", ""),
    ("schulden", "Netto-Schulden", "netto_schulden", "verschuldungsgrad", "Schulden/EK", ""),
    ("kurs1", "Kurs 1 J.", "kurs_1j_eur", "kurs_5j_eur", "5 J.", ""),
    ("schwankung", "Schwankung", "schwankung_5j", "max_absturz_5j", "Absturz", ""),
    ("dividende", "Dividende", "dividendenrendite", None, None, ""),
    ("kgv", "KGV", "kgv", None, None, ""),
)
KOPF_HILFE = {"boersenwert": "Börsenwert in Euro (Rangliste companiesmarketcap.com, umgerechnet)",
              "umsatz": "Umsatz letztes Geschäftsjahr in Euro · darunter: Wachstum pro Jahr über 3 Jahre",
              "gewinn": "Jahresgewinn in Euro · darunter: Marge = Gewinn / Umsatz",
              "schulden": "Finanzschulden minus Kasse (negativ = mehr Geld als Schulden) · darunter: Schulden / Eigenkapital",
              "kurs1": "Kurs-Veränderung in Euro inkl. Dividenden, 1 Jahr · darunter: 5 Jahre",
              "schwankung": "Schwankung pro Jahr (5 Jahre) · darunter: größter Absturz",
              "dividende": "Dividenden der letzten 12 Monate / Kurs", "kgv": "Kurs-Gewinn-Verhältnis: Börsenwert / Gewinn 12 Monate"}
# alles, wonach man sortieren kann (Auswahl-Feld, auch auf dem Handy)
SORTIERUNG = (("rang", "Rang in der Quelle"), ("name", "Name"), ("boersenwert", "Börsenwert"), ("umsatz", "Umsatz"),
              ("wachstum", "Umsatz-Wachstum"), ("gewinn", "Gewinn"), ("marge", "Marge"), ("schulden", "Netto-Schulden"),
              ("grad", "Verschuldungsgrad"), ("kurs1", "Kurs 1 Jahr"), ("kurs5", "Kurs 5 Jahre"),
              ("schwankung", "Schwankung"), ("absturz", "größter Absturz"), ("dividende", "Dividende"), ("kgv", "KGV"),
              ("urteil", "KI-Gesamturteil"))
SORT_WERT = {"boersenwert": "boersenwert_eur", "umsatz": "umsatz", "wachstum": "umsatz_wachstum_3j_pa",
             "gewinn": "gewinn", "marge": "marge", "schulden": "netto_schulden", "grad": "verschuldungsgrad",
             "kurs1": "kurs_1j_eur", "kurs5": "kurs_5j_eur", "schwankung": "schwankung_5j",
             "absturz": "max_absturz_5j", "dividende": "dividendenrendite", "kgv": "kgv"}


# ---------------------------------------------------------------- Laden + Prüfen

def datei_name(ticker):
    """'SAP.DE' -> 'SAP_DE.json' (Zeichen außer A–Z a–z 0–9 werden zu '_')."""
    return re.sub(r"[^A-Za-z0-9]", "_", str(ticker)) + ".json"


def _iso(s):
    try:
        return dt.date.fromisoformat(str(s)[:10]).isoformat()
    except (TypeError, ValueError):
        return None


def bewertung_ok(x):
    """−2…+2 als ganze Zahl; alles andere (Text, bool, 1.5, 7) -> None."""
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    if float(x) != int(x) or not -2 <= int(x) <= 2:
        return None
    return int(x)


def _text(x, n=1200):
    return str(x).strip()[:n] if isinstance(x, (str, int, float)) and not isinstance(x, bool) else ""


def quellen_ok(qs):
    aus = []
    for q in qs if isinstance(qs, list) else []:
        if isinstance(q, str):
            q = {"url": q}
        if not isinstance(q, dict):
            continue
        url = q.get("url") if isinstance(q.get("url"), str) else ""
        aus.append({"url": url.strip(), "titel": _text(q.get("titel"), 200), "datum": _iso(q.get("datum"))})
    return aus[:12]


def recherche_pruefen(roh):
    """Recherche-Datei auf das Format aus docs/firmen_radar.md bringen (fehlende Teile = leer, nie raten)."""
    if not isinstance(roh, dict):
        return None
    bereiche = {}
    rb = roh.get("bereiche") if isinstance(roh.get("bereiche"), dict) else {}
    for key in BEREICH_NAME:
        b = rb.get(key)
        if not isinstance(b, dict):
            continue
        qs = quellen_ok(b.get("quellen"))
        daten_q = sorted(q["datum"] for q in qs if q["datum"])
        bereiche[key] = {"bewertung": bewertung_ok(b.get("bewertung")), "text": _text(b.get("text")),
                         "quellen": qs, "neuestes": daten_q[-1] if daten_q else None}
    sk = roh.get("skeptiker") if isinstance(roh.get("skeptiker"), dict) else {}
    interessen = []
    for w in roh.get("interessen") if isinstance(roh.get("interessen"), list) else []:
        t = _text(w, 60)
        if t and t.lower() not in {x.lower() for x in interessen}:
            interessen.append(t)
    gestrichen = sk.get("gestrichen") if isinstance(sk.get("gestrichen"), list) else []
    return {"stand": _iso(roh.get("stand")), "kurzprofil": _text(roh.get("kurzprofil"), 600),
            "interessen": interessen[:8], "bereiche": bereiche,
            "geprueft": sk.get("geprueft") is True, "skeptiker_datum": _iso(sk.get("datum")),
            "befund": _text(sk.get("befund"), 800), "gestrichen": len(gestrichen)}


def lade_recherche(ticker, ordner=None):
    """(recherche oder None, status) – status: geprueft / ungeprueft / fehlt / unlesbar."""
    pfad = os.path.join(ordner or RECHERCHE_ORDNER, datei_name(ticker))
    if not os.path.exists(pfad):
        return None, "fehlt"
    try:
        with open(pfad, encoding="utf-8-sig") as f:
            roh = json.load(f)
    except (OSError, ValueError):
        return None, "unlesbar"            # z. B. wird gerade geschrieben – beim nächsten Lauf wieder versuchen
    rec = recherche_pruefen(roh)
    if rec is None:
        return None, "unlesbar"
    return rec, "geprueft" if rec["geprueft"] else "ungeprueft"


def lade(liste_pfad=None, zahlen_pfad=None, ordner=None, plan_ordner=None):
    """Liste + Zahlen + Recherche (+ Pläne, Bereiche 24–27) je Firma zusammenführen (nur lesen).
    Mit eigenem `ordner` (Tests) werden Pläne nur aus `plan_ordner` gelesen."""
    liste = daten.lies_json(liste_pfad or LISTE_DATEI)
    zahlen = daten.lies_json(zahlen_pfad or ZAHLEN_DATEI)
    liste = liste if isinstance(liste, dict) else {}
    zahlen = zahlen if isinstance(zahlen, dict) else {}
    zf = zahlen.get("firmen") if isinstance(zahlen.get("firmen"), dict) else {}
    firmen = []
    for f in liste.get("firmen") or []:
        if not isinstance(f, dict) or not f.get("ticker_yahoo"):
            continue
        t = f["ticker_yahoo"]
        werte = {}
        for b in ((zf.get(t) or {}).get("bereiche") or {}).values():
            for k, w in ((b or {}).get("werte") or {}).items():
                if isinstance(w, dict):
                    werte[k] = w
        rec, status = lade_recherche(t, ordner)
        firmen.append({"ticker": t, "name": f.get("name") or t, "land": f.get("land"),
                       "land_name": LAND_DE.get(f.get("land")) or f.get("land_name") or f.get("land"), "region": f.get("region"),
                       "branche": f.get("branche"), "branche_de": f.get("branche_de") or f.get("branche"),
                       "rang": f.get("rang_quelle"), "grund": f.get("grund"), "isin": f.get("isin"),
                       "boerse": f.get("boerse"), "werte": werte, "zahlen_da": t in zf, "rec": rec, "status": status})
    plaene = {}
    if ordner is None or plan_ordner is not None:
        plaene = firmen_plan.lade([f["ticker"] for f in firmen], plan_ordner)
    waehr = {x["waehrung"] for p in plaene.values() for x in p["geld"] + p["standorte"] if x.get("waehrung")}
    kurse = firmen_plan.kurse_eur(waehr) if waehr else {"EUR": 1.0}
    for f in firmen:
        f["plan"] = plaene.get(f["ticker"])
    return {"liste": liste, "zahlen": zahlen, "firmen": firmen, "plaene": plaene, "kurse": kurse}


# ---------------------------------------------------------------- Werte

def roh(w):
    """Zahl für Sortieren/Rechnen: Geld in EUR (wert_eur), sonst der Wert; None, wenn keine Daten."""
    if not isinstance(w, dict) or w.get("wert") is None or isinstance(w.get("wert"), bool):
        return None
    v = w["wert"]
    if not isinstance(v, (int, float)):
        return None
    return v


def geld_eur(w):
    if roh(w) is None:
        return None
    if w.get("einheit") == "EUR":
        return float(w["wert"])
    if isinstance(w.get("wert_eur"), (int, float)) and not isinstance(w.get("wert_eur"), bool):
        return float(w["wert_eur"])
    return None


def sort_zahl(firma, key):
    w = firma["werte"].get(key)
    if FORMAT.get(key) == "geld":
        return geld_eur(w)
    return roh(w)


def geld_text(v, zeichen="€"):
    a = abs(v)
    if a >= 1e12:
        return f"{zahl(v / 1e12, 2)} Bio. {zeichen}"
    if a >= 1e9:
        return f"{zahl(v / 1e9, 1 if a < 1e11 else 0)} Mrd. {zeichen}"
    if a >= 1e6:
        return f"{zahl(v / 1e6, 0)} Mio. {zeichen}"
    return f"{zahl(v, 0)} {zeichen}"


def prozent_text(v, vorzeichen=False, stellen=1):
    s = zahl(v * 100, stellen) + " %"
    if vorzeichen and s[0].isdigit() and s.strip("0, %"):
        s = "+" + s                       # „+39,6 %“ – aber kein „+0,0 %“
    return s


def wert_text(w, fmt):
    """Anzeige-Text oder None (= keine Daten)."""
    if fmt in ("geld",):
        v = geld_eur(w)
        return None if v is None else geld_text(v)
    v = roh(w)
    if v is None:
        return None
    if fmt == "usd":
        return geld_text(v, "USD")
    if fmt == "prozent":
        return prozent_text(v)
    if fmt == "prozent2":
        return prozent_text(v, stellen=2)
    if fmt == "prozent_v":
        return prozent_text(v, vorzeichen=True)
    if fmt == "faktor":
        return zahl(v, 2)
    if fmt == "faktor1":
        return zahl(v, 1)
    return e(v)


def grund(w):
    if isinstance(w, dict) and w.get("grund"):
        return str(w["grund"])
    return "nicht in firmen/zahlen.json" if not w else "keine Zahl in der Quelle"


def keine_daten(w, klein=False):
    g = grund(w)
    k = " nd-k" if klein else ""
    return f'<span class="nd{k}" title="{e(g)}">keine Daten</span>'


def ton(v, key):
    """Farbe nur, wo sie etwas bedeutet: Kurs-Veränderungen grün/rot."""
    if v is None or key not in ("kurs_1j_eur", "kurs_5j_eur", "kurs_5j_eur_pa", "umsatz_wachstum_3j_pa"):
        return ""
    return " plus" if v > 0 else (" minus" if v < 0 else "")


def pille(b, kurz=False):
    """Bewertung −2…+2 als farbige Pille; None = grau „ohne Bewertung“."""
    if b is None:
        return '<span class="bw bwn" title="nichts Belastbares gefunden">– ohne Bewertung</span>' if not kurz else \
            '<span class="bw bwn" title="ohne Bewertung">–</span>'
    zeichen = f"+{b}" if b > 0 else ("0" if b == 0 else f"−{abs(b)}")
    txt = zeichen if kurz else f"{zeichen} {BEWERTUNG_TEXT[b]}"
    return f'<span class="bw bw{b + 2}" title="Bewertung {zeichen}: {e(BEWERTUNG_TEXT[b])}">{e(txt)}</span>'


def status_kurz(status):
    """Kurze Marke für die Tabelle."""
    if status == "geprueft":
        return '<span class="st st-ok" title="vom Skeptiker geprüft">geprüft</span>'
    if status == "ungeprueft":
        return '<span class="st st-offen" title="noch nicht geprüft">ungeprüft</span>'
    return '<span class="st st-fehlt" title="Recherche folgt">folgt</span>'


def status_marke(status):
    if status == "geprueft":
        return '<span class="st st-ok">vom Skeptiker geprüft</span>'
    if status == "ungeprueft":
        return '<span class="st st-offen">noch nicht geprüft</span>'
    if status == "unlesbar":
        return '<span class="st st-fehlt" title="Datei unlesbar – wird beim nächsten Lauf neu gelesen">Recherche folgt</span>'
    return '<span class="st st-fehlt">Recherche folgt</span>'


def urteil(firma):
    rec = firma.get("rec") or {}
    return ((rec.get("bereiche") or {}).get("gesamturteil") or {}).get("bewertung")


# ---------------------------------------------------------------- Zusammenfassung (auch für die erste Seite)

def _kuerzen(t, n=170):
    t = " ".join(str(t).split())
    if len(t) <= n:
        return t
    return t[:n].rsplit(" ", 1)[0].rstrip(",;:.") + " …"


def _firma_kurz(f, mit_wert=None):
    d = {"ticker": f["ticker"], "name": f["name"], "land": f.get("land"), "land_name": f.get("land_name"),
         "region": f.get("region"), "branche_de": f.get("branche_de"),
         "boersenwert_eur": sort_zahl(f, "boersenwert_eur"), "kurs_1j": sort_zahl(f, "kurs_1j_eur"),
         "kurs_5j": sort_zahl(f, "kurs_5j_eur"), "status": f["status"], "urteil": urteil(f) if f["status"] == "geprueft" else None}
    return d


def kurzfassung(d, max_news=6, max_chips=14):
    """Zahlen für den Firmen-Block der ersten Seite (reines dict, keine HTML-Teile)."""
    firmen = d.get("firmen") or []
    liste, zahlen = d.get("liste") or {}, d.get("zahlen") or {}
    reg = collections.Counter(f.get("region") for f in firmen)
    regionen = [(r, reg[r]) for r in REGIONEN if reg[r]] + [(r, n) for r, n in reg.items() if r not in REGIONEN and r]
    mit_rec = [f for f in firmen if f.get("rec")]
    geprueft = [f for f in mit_rec if f["status"] == "geprueft"]
    # Interessen: je Firma einmal je Thema zählen; Stichworte ohne Thema einzeln (ohne Groß/klein)
    zaehler, schreibweise, wer = collections.Counter(), {}, {}
    for f in mit_rec:
        schluessel = [(t, t) for t in themen_von(f["rec"]["interessen"])]
        schluessel += [(w.lower(), w) for w in ohne_thema(f["rec"]["interessen"])]
        for k, w in dict(schluessel).items():
            zaehler[k] += 1
            schreibweise.setdefault(k, collections.Counter())[w] += 1
            wer.setdefault(k, []).append(f["name"])
    themen_namen = {n for n, _ in THEMEN}
    interessen = [(schreibweise[k].most_common(1)[0][0], n) for k, n in
                  sorted(zaehler.items(), key=lambda t: (-t[1], t[0] not in themen_namen, t[0]))[:max_chips]]
    interessen_wer = {schreibweise[k].most_common(1)[0][0]: wer[k] for k in zaehler}
    # neueste Änderungen: Nachrichten / Führung / Übernahmen, neuestes Quellen-Datum zuerst, höchstens 2 je Firma
    kandidaten = []
    for f in mit_rec:
        for key in NEWS_BEREICHE:
            b = f["rec"]["bereiche"].get(key)
            if not b or not b["text"]:
                continue
            if key != "nachrichten_90t" and re.match(r"(kein|keine|keinen|nichts)\b", b["text"], re.IGNORECASE):
                continue                    # „Kein Chefwechsel gefunden“ ist keine Änderung
            q = next((q for q in sorted(b["quellen"], key=lambda q: q["datum"] or "", reverse=True)
                      if q["url"].startswith(("https://", "http://"))), None)
            kandidaten.append({"ticker": f["ticker"], "name": f["name"], "bereich": key, "bereich_name": NEWS_NAME[key],
                               "datum": b["neuestes"] or f["rec"]["stand"], "text": _kuerzen(b["text"]),
                               "url": (q or {}).get("url", ""), "titel": (q or {}).get("titel", ""),
                               "geprueft": f["status"] == "geprueft", "bewertung": b["bewertung"]})
    kandidaten.sort(key=lambda k: (k["datum"] or "", k["geprueft"]), reverse=True)
    neu, je_firma = [], collections.Counter()
    for k in kandidaten:
        if je_firma[k["ticker"]] >= 2:
            continue
        je_firma[k["ticker"]] += 1
        neu.append(k)
        if len(neu) >= max_news:
            break
    u = {"positiv": 0, "neutral": 0, "negativ": 0, "ohne": 0, "von": len(geprueft)}
    u_region = {}
    for f in geprueft:
        b = urteil(f)
        k = "ohne" if b is None else ("positiv" if b > 0 else ("negativ" if b < 0 else "neutral"))
        u[k] += 1
        u_region.setdefault(f.get("region") or "?", {"positiv": 0, "neutral": 0, "negativ": 0, "ohne": 0})[k] += 1
    kurz = [_firma_kurz(f) for f in firmen]
    nach_wert = sorted((k for k in kurz if k["boersenwert_eur"] is not None), key=lambda k: -k["boersenwert_eur"])
    mit_kurs = sorted((k for k in kurz if k["kurs_1j"] is not None), key=lambda k: -k["kurs_1j"])
    return {"anzahl": len(firmen), "stand_liste": liste.get("stand"), "stand_zahlen": zahlen.get("stand"),
            "regionen": regionen, "recherchiert": len(mit_rec), "geprueft": len(geprueft),
            "interessen": interessen, "interessen_wer": interessen_wer, "neu": neu, "urteil": u, "urteil_region": u_region,
            "groesste": nach_wert[:8], "gewinner": mit_kurs[:5], "verlierer": list(reversed(mit_kurs[-5:])),
            "zahlen_da": sum(1 for f in firmen if f.get("zahlen_da")),
            "signal": firmen_signal.berechne(firmen, lambda f: sort_zahl(f, "boersenwert_eur"))}


# ---------------------------------------------------------------- HTML-Bausteine (auch von ergebnis.py benutzt)

def firma_link(ticker, text, ziel="firmen.html", klasse=""):
    k = f' class="{klasse}"' if klasse else ""
    return f'<a{k} href="{e(ziel)}#f={e(ticker)}" data-firma="{e(ticker)}">{e(text)}</a>'


def region_balken(regionen):
    gesamt = sum(n for _, n in regionen) or 1
    teile = "".join(f'<i style="flex:{n};background:{REGION_FARBE.get(r, "#8e8e93")}" title="{e(r)}: {n}"></i>'
                    for r, n in regionen)
    leg = "".join(f'<li><span class="dot" style="background:{REGION_FARBE.get(r, "#8e8e93")}"></span>'
                  f'<span>{e(r)}</span><b>{n}</b></li>' for r, n in regionen)
    return (f'<div class="rbar" role="img" aria-label="{e(", ".join(f"{r} {n}" for r, n in regionen))}" '
            f'data-summe="{gesamt}">{teile}</div><ul class="rleg">{leg}</ul>')


def chips_html(interessen, ziel="firmen.html", wer=None):
    wer = wer or {}
    return '<ul class="chips">' + "".join(
        f'<li><a class="chip" href="{e(ziel)}#q={e(w)}" title="{e(", ".join(wer.get(w) or []))}">{e(w)}'
        f'<b aria-label="{n} Firmen">{n}</b></a></li>' for w, n in interessen) + "</ul>"


def quelle_name(url, titel):
    """Anzeige-Name einer Quelle: bei Google-News-Links der Herausgeber aus dem Titel („… - Reuters“)."""
    d = domain(url)
    if d.endswith("news.google.com") and isinstance(titel, str) and " - " in titel:
        return titel.rsplit(" - ", 1)[1].strip()[:60] or d
    return d or titel or "Quelle"


def news_html(neu, ziel="firmen.html"):
    li = []
    for n in neu:
        quelle = link(n["url"], quelle_name(n["url"], n["titel"])) if n["url"] else '<span>ohne Link</span>'
        marke = "" if n["geprueft"] else ' <span class="st st-offen">noch nicht geprüft</span>'
        li.append(f'<li class="news"><div class="news-kopf">{firma_link(n["ticker"], n["name"], ziel, "news-firma")}'
                  f'<span class="news-art">{e(n["bereich_name"])}</span><time>{e(datum(n["datum"]))}</time></div>'
                  f'<p>{e(n["text"])}</p><p class="news-q">Quelle: {quelle}{marke}</p></li>')
    return f'<ul class="newsliste">{"".join(li)}</ul>'


def fortschritt_html(fk):
    n, r, g = fk["anzahl"] or 0, fk["recherchiert"], fk["geprueft"]
    w_r = 100 * r / n if n else 0
    w_g = 100 * g / n if n else 0
    return (f'<div class="fbar" role="img" aria-label="Recherche {r} von {n}, geprüft {g}">'
            f'<i class="g" style="width:{w_g:.1f}%"></i><i class="r" style="width:{max(0.0, w_r - w_g):.1f}%"></i></div>'
            f'<p class="klein">Recherche: <b>{r}</b> von {n} Firmen fertig · davon <b>{g}</b> vom Skeptiker geprüft</p>')


def urteil_html(u):
    if not u["von"]:
        return '<p class="klein">Urteil der Agenten: erst, wenn der Skeptiker Firmen geprüft hat.</p>'
    return (f'<div class="urteil"><span class="u-plus"><b>{u["positiv"]}</b> positiv</span>'
            f'<span class="u-null"><b>{u["neutral"]}</b> neutral</span>'
            f'<span class="u-minus"><b>{u["negativ"]}</b> negativ</span>'
            + (f'<span class="u-null"><b>{u["ohne"]}</b> ohne Urteil</span>' if u["ohne"] else "")
            + f'</div><p class="klein">KI-Gesamturteil (Bereich 23) der {u["von"]} geprüften Firmen</p>')


# ---------------------------------------------------------------- Seite

def zelle(f, key, fmt, neben_key=None, neben_label=None, neben_einheit=""):
    w = f["werte"].get(key)
    t = wert_text(w, fmt)
    v = sort_zahl(f, key)
    haupt = f'<span class="v{ton(v, key)}">{t}</span>' if t is not None else keine_daten(w)
    neben = ""
    if neben_key:
        wn = f["werte"].get(neben_key)
        tn = wert_text(wn, FORMAT.get(neben_key, ""))
        vn = sort_zahl(f, neben_key)
        neben = (f'<span class="sub">{e(neben_label)} <span class="{ton(vn, neben_key).strip()}">{tn}</span>{e(neben_einheit)}</span>'
                 if tn is not None else f'<span class="sub">{e(neben_label)} {keine_daten(wn, True)}</span>')
    return haupt + neben


def _attr_zahl(v):
    return "" if v is None else repr(float(v))


def zeile(f):
    suche = " ".join(str(x) for x in (f["name"], f["ticker"], f.get("land_name"), f.get("land"), f.get("branche_de"),
                                        f.get("region"), " ".join((f.get("rec") or {}).get("interessen") or []),
                                        " ".join(themen_von((f.get("rec") or {}).get("interessen")))) if x)
    attrs = [f'data-ticker="{e(f["ticker"])}"', f'data-region="{e(f.get("region"))}"',
             f'data-branche="{e(f.get("branche_de"))}"', f'data-status="{e(f["status"])}"',
             f'data-suche="{e(suche.lower())}"', f'data-s-rang="{_attr_zahl(f.get("rang"))}"',
             f'data-s-name="{e(f["name"].lower())}"']
    for k, wk in SORT_WERT.items():
        attrs.append(f'data-s-{k}="{_attr_zahl(sort_zahl(f, wk))}"')
    u = urteil(f) if f["status"] == "geprueft" else None
    attrs.append(f'data-s-urteil="{_attr_zahl(u)}"')
    zellen = [f'<td class="rang" data-label="Rang">{e(f.get("rang") or "–")}</td>',
              f'<td class="firma" data-label="Firma"><button type="button" class="fname" data-oeffne="{e(f["ticker"])}">'
              f'{e(f["name"])}</button><span class="sub">{e(f.get("land_name"))} · {e(f.get("branche_de"))}</span></td>']
    for key, kopf, haupt, neben, nlabel, neinheit in SPALTEN:
        zellen.append(f'<td class="num" data-label="{e(kopf)}">{zelle(f, haupt, FORMAT[haupt], neben, nlabel, neinheit)}</td>')
    rec_zelle = status_kurz(f["status"])
    if f.get("rec"):
        ub = urteil(f)
        rec_zelle = (pille(ub, kurz=True) if ub is not None else "") + rec_zelle
    zellen.append(f'<td class="rec" data-label="Recherche">{rec_zelle}</td>')
    return f'<tr class="fz" {" ".join(attrs)}>{"".join(zellen)}</tr>'


def quellen_liste(qs):
    if not qs:
        return '<p class="q-leer">ohne Quelle – zählt nicht</p>'
    li = []
    for q in qs:
        t = q["titel"] or domain(q["url"]) or q["url"] or "Quelle"
        d = f' · {e(datum(q["datum"]))}' if q["datum"] else " · ohne Datum"
        dom = f' <span class="dom">{e(domain(q["url"]))}</span>' if q["url"].startswith(("https://", "http://")) else ""
        li.append(f"<li>{link(q['url'], t)}{dom}{d}</li>")
    return f'<ul class="qs">{"".join(li)}</ul>'


def zahlen_block(f):
    if not f.get("zahlen_da"):
        return '<p class="leer">Noch keine Zahlen – Schritt „Firmen-Zahlen“ (firmen.py zahlen) ausführen.</p>'
    kacheln = []
    for nr, titel, ws in ZAHLEN_BEREICHE:
        zeilen = []
        quellen = []
        for key, label, fmt in ws:
            w = f["werte"].get(key)
            t = wert_text(w, fmt)
            v = sort_zahl(f, key)
            if t is None:
                wert = f'<span class="nd">keine Daten</span><span class="grund">{e(grund(w))}</span>'
            else:
                extra = ""
                if key == "max_absturz_5j" and w.get("hoch") and w.get("tief"):
                    extra = f'<span class="grund">Hoch {e(datum(w["hoch"]))} → Tief {e(datum(w["tief"]))}</span>'
                wert = f'<b class="v{ton(v, key)}">{t}</b>{extra}'
            zeilen.append(f'<li><span class="lbl">{e(label)}</span>{wert}</li>')
            if isinstance(w, dict) and w.get("quelle"):
                st = w.get("zeitraum") or (f"Stand {datum(w['stand'])}" if w.get("stand") else "")
                q = f"{w['quelle']}" + (f" · {st}" if st else "")
                if q not in quellen:
                    quellen.append(q)
        kacheln.append(f'<div class="zk"><div class="zk-kopf"><span class="nr">{nr}</span><h5>{e(titel)}</h5></div>'
                       f'<ul>{"".join(zeilen)}</ul><p class="zk-q">{"<br>".join(e(q) for q in quellen)}</p></div>')
    return f'<div class="zkacheln">{"".join(kacheln)}</div>'


def recherche_block(f):
    rec = f.get("rec")
    if not rec:
        hinweis = ("Die Datei wird gerade geschrieben oder ist beschädigt – beim nächsten Lauf wird sie neu gelesen."
                   if f["status"] == "unlesbar" else "Die Recherche-Agenten arbeiten gerade daran.")
        return (f'<div class="rec-folgt"><b>Recherche folgt</b><p>{hinweis} Danach prüft der Skeptiker jede '
                f'Aussage (Quelle + Datum).</p></div>')
    gruppen = []
    for gname, bs in GRUPPEN_R:
        karten = []
        for key, nr, name in bs:
            b = rec["bereiche"].get(key)
            if not b:
                karten.append(f'<div class="rb leer" data-bereich="{nr}"><div class="rb-kopf"><span class="nr">{nr}</span>'
                              f'<h5>{e(name)}</h5>{pille(None)}</div><p class="leer">nichts gefunden</p></div>')
                continue
            text = f"<p>{e(b['text'])}</p>" if b["text"] else '<p class="leer">kein Text</p>'
            karten.append(f'<div class="rb" data-bereich="{nr}"><div class="rb-kopf"><span class="nr">{nr}</span>'
                          f'<h5>{e(name)}</h5>{pille(b["bewertung"])}</div>{text}{quellen_liste(b["quellen"])}</div>')
        gruppen.append(f'<h4 class="rgruppe">{e(gname)}</h4><div class="rbs">{"".join(karten)}</div>')
    if rec["geprueft"]:
        teile = ["<b>Skeptiker-Prüfung</b>"]
        if rec["skeptiker_datum"]:
            teile.append(e(datum(rec["skeptiker_datum"])))
        if rec["befund"]:
            teile.append(e(rec["befund"]))
        if rec["gestrichen"]:
            teile.append(f'{rec["gestrichen"]} Aussagen gestrichen')
        sk = f'<div class="sk ok">{" · ".join(teile)}</div>'
    else:
        sk = ('<div class="sk offen"><b>Noch nicht geprüft.</b> Die Aussagen sind schon zu sehen, zählen aber erst nach '
              'der Skeptiker-Prüfung beim Urteil mit.</div>')
    return "".join(gruppen) + sk


def detail(f, kurse=None):
    rec = f.get("rec") or {}
    region = f.get("region") if f.get("region") != f.get("land_name") else None
    meta = " · ".join(e(x) for x in (f["ticker"], f.get("land_name"), region, f.get("branche_de"), f.get("boerse")) if x)
    aufnahme = f'Rang {e(f.get("rang"))} in der Quelle · aufgenommen als „{e(f.get("grund"))}“' if f.get("grund") else ""
    isin = f' · ISIN {e(f["isin"])}' if f.get("isin") else ""
    profil = f'<p class="profil">{e(rec["kurzprofil"])}</p>' if rec.get("kurzprofil") else ""
    inter = ""
    if rec.get("interessen"):
        inter = ('<div class="fd-int"><h4>Interessen <small>worauf die Firma gerade setzt</small></h4><ul class="chips">'
                 + "".join(f'<li><span class="chip">{e(w)}</span></li>' for w in rec["interessen"]) + "</ul></div>")
    stand = f' · Recherche vom {e(datum(rec["stand"]))}' if rec.get("stand") else ""
    return (f'<article class="fd" data-ticker="{e(f["ticker"])}" hidden>'
            f'<header class="fd-kopf"><h2>{e(f["name"])}</h2><p class="klein">{meta}</p>'
            f'<p class="klein">{aufnahme}{isin}{stand}</p><div class="fd-st">{status_marke(f["status"])}'
            f'{"<span class=st-urteil>Gesamturteil " + pille(urteil(f)) + "</span>" if rec else ""}</div></header>'
            f'{profil}{inter}'
            f'<h3 class="fd-h">Zahlen <small>Bereiche 1–8 · automatisch, mit Quelle + Datum</small></h3>{zahlen_block(f)}'
            f'<h3 class="fd-h">Recherche <small>Bereiche 9–23 · Agenten, jede Aussage mit Quelle + Datum</small></h3>'
            f'{recherche_block(f)}'
            f'<h3 class="fd-h">Pläne <small>Bereiche 24–27 · Ziele mit Jahr, Geld, Termine, neue Standorte</small></h3>'
            f'{firmen_plan.firma_html(f.get("plan"), kurse or {"EUR": 1.0})}</article>')


def auswahl_box(liste, firmen):
    if not liste:
        return '<p class="leer">Firmenliste fehlt – erst „python firmen.py liste“ ausführen.</p>'
    q = liste.get("quelle") or {}
    ein = liste.get("einstellungen") or {}
    z = liste.get("zaehlung") or {}
    schritte = []
    for p in (liste.get("protokoll") or {}).get("phasen") or []:
        if "minimum" in p:
            ok = "✓" if p.get("erfuellt") else "✗"
            kl = "ok" if p.get("erfuellt") else "nein"
            t = (f'<b>{e(p.get("phase"))}</b> – mindestens {e(p.get("minimum"))}: vorher {e(p.get("vorher"))}, '
                 f'nachher {e(p.get("nachher"))} <span class="ph-{kl}">{ok}</span>')
            if p.get("hinweis"):
                t += f' <span class="ph-hinweis">{e(p["hinweis"])}</span>'
        else:
            t = f'<b>{e(p.get("phase"))}</b>'
        schritte.append(f'<li>{t} <span class="ph-n">→ {e(p.get("anzahl_danach"))} Firmen</span></li>')
    de_name = {f.get("branche"): f.get("branche_de") for f in firmen}
    bmin = ein.get("branche_min", 6)
    br = sorted((z.get("branche") or {}).items(), key=lambda t: -t[1])
    branchen = "".join(f'<li class="{"unter" if n < bmin else ""}"><span>{e(de_name.get(b) or b)}</span><b>{n}</b></li>'
                       for b, n in br)
    unter = [f"{de_name.get(b) or b} ({n})" for b, n in br if n < bmin]
    reg = [(r, (z.get("region") or {}).get(r, 0)) for r in REGIONEN if (z.get("region") or {}).get(r)]
    quoten = " · ".join(f'{e(x.get("name"))} mind. {e(x.get("minimum"))}' for x in ein.get("quoten_region") or [])
    alle = "".join(f'<li><span class="ph-n">{e(s.get("nr"))}</span> {e(s.get("name"))} '
                   f'<span class="klein">({e(s.get("regel"))}, Rang {e(s.get("rang"))}, {e(s.get("land"))})</span></li>'
                   for s in (liste.get("protokoll") or {}).get("schritte") or [])
    unter_text = ""
    if unter:
        unter_text = (f'<div class="hinweis-box"><b>Warum haben {e(" und ".join(unter))} weniger als {e(bmin)} Firmen?</b> '
                      f'Die Regel sagt: Wenn sich Quoten widersprechen, gilt <b>„Region vor Branche“</b>. Die Höchstzahl '
                      f'{e((ein.get("erlaubt") or [130, 136])[-1])} war nach den Regionen-Quoten erreicht. Entscheidung der '
                      f'Leitung (28.12.2026): bei {e(liste.get("anzahl"))} bleiben – für alle Branchen ≥ {e(bmin)} wären '
                      f'141 Firmen nötig.</div>')
    return (f'<div class="auswahl-grid"><div class="card ab"><h3>So wurde ausgewählt</h3>'
            f'<p class="klein">Feste Regel (docs/firmen_radar.md, F1) – jedes Jahr neu prüfen. Wer die Regel mit derselben '
            f'Quelle wiederholt, bekommt dieselbe Liste.</p>'
            f'<p><b>Quelle:</b> {link(q.get("url"), q.get("name") or "Rangliste")} · abgerufen {e(datum(q.get("abgerufen")))}'
            f' · {e(q.get("zeilen"))} Zeilen · nur Firmen mit aktuellem Kurs ({e(ein.get("nutzbar") or "")})</p>'
            + (f'<p><b>Regel:</b> keine Höchstzahl („alles rein“, Wunsch des Nutzers 28.12.2026) – Ergebnis '
               f'<b>{e(liste.get("anzahl"))}</b> Firmen. ' if (ein.get("erlaubt") or [None, None])[-1] is None else
               f'<p><b>Ziel:</b> {e(ein.get("ziel"))} Firmen (erlaubt {e("–".join(str(x) for x in ein.get("erlaubt") or []))}). ')
            + f'Erst die Top {e(ein.get("top_fest"))} nach Börsenwert fest, dann mit der jeweils größten noch fehlenden Firma '
            f'auffüllen: {quoten}; je Branche (GICS, 11) mind. {e(bmin)}.</p>'
            f'<ol class="phasen">{"".join(schritte)}</ol>{unter_text}'
            f'<details class="k-quelle"><summary>Alle {e(liste.get("anzahl"))} Schritte des Protokolls</summary>'
            f'<ol class="alle">{alle}</ol></details></div>'
            f'<div class="card ab"><h3>Regionen</h3>{region_balken(reg)}'
            f'<h3 class="ab-h">Branchen <small>Ziel: mind. {e(bmin)} je Branche</small></h3><ul class="branchen">{branchen}</ul>'
            f'</div></div>')


def methode_html(zahlen):
    qs = []
    for k, t in (zahlen.get("quellen") or {}).items():
        teile = str(t).rsplit(" – ", 1)
        if len(teile) == 2 and teile[1].startswith("http"):
            qs.append(f"<li>{e(teile[0])} – {link(teile[1].split('{')[0], domain(teile[1]))}</li>")
        else:
            qs.append(f"<li>{e(t)}</li>")
    defs = "".join(f"<li><b>{e(k)}:</b> {e(v)}</li>" for k, v in (zahlen.get("definitionen") or {}).items())
    return (f'<div class="quellen zwei"><div><h3>Zahlen (Bereiche 1–8)</h3><ul class="qliste">{"".join(qs)}</ul>'
            f'<h3 class="ab-h">So wird gerechnet</h3><ul class="qliste">{defs}</ul></div>'
            f'<div><h3>Recherche (Bereiche 9–23)</h3><ul class="qliste">'
            f'<li>Recherche-Agenten in Gruppen à ~15 Firmen, Datei je Firma: recherche/firmen/&lt;Ticker&gt;.json.</li>'
            f'<li>Jede Aussage braucht mindestens eine Quelle mit Datum; Nachrichten nur aus den letzten 90 Tagen.</li>'
            f'<li>Bewertung je Bereich −2 (sehr schlecht für die Firma) bis +2 (sehr gut); „ohne Bewertung“, wenn nichts '
            f'Belastbares gefunden wurde.</li>'
            f'<li>Keine erfundenen Kursziele; Analysten nur, wenn öffentlich zitiert.</li>'
            f'<li>Danach prüft ein Skeptiker-Agent jede Aussage. Nur geprüfte Firmen zählen beim Urteil; ungeprüfte werden '
            f'gezeigt mit „noch nicht geprüft“.</li>'
            f'<li>Interessen = 3–6 Stichworte je Firma aus der Recherche; die Zählung oben zählt jede Firma einmal.</li>'
            f'</ul></div></div>')


def baue_seite(d, heute=None):
    heute = heute or dt.date.today()
    firmen = d.get("firmen") or []
    liste, zahlen = d.get("liste") or {}, d.get("zahlen") or {}
    fk = kurzfassung(d)
    n = len(firmen)
    regionen = sorted({f.get("region") for f in firmen if f.get("region")},
                      key=lambda r: (REGIONEN.index(r) if r in REGIONEN else 9, r))
    branchen = sorted({f.get("branche_de") for f in firmen if f.get("branche_de")})
    opt_r = "".join(f'<option value="{e(r)}">{e(r)}</option>' for r in regionen)
    opt_b = "".join(f'<option value="{e(b)}">{e(b)}</option>' for b in branchen)
    opt_s = "".join(f'<option value="{k}">{e(t)}</option>' for k, t in SORTIERUNG)
    kopf = ['<th class="rang"><button type="button" data-sort="rang">#</button></th>',
            '<th class="firma"><button type="button" data-sort="name">Firma</button></th>']
    for key, k, *_ in SPALTEN:
        kopf.append(f'<th class="num" title="{e(KOPF_HILFE.get(key, ""))}"><button type="button" data-sort="{key}">{e(k)}</button></th>')
    kopf.append('<th class="rec"><button type="button" data-sort="urteil">Recherche</button></th>')
    zeilen = "".join(zeile(f) for f in firmen) or \
        '<tr><td colspan="11" class="leer">Firmenliste fehlt – erst „python firmen.py“ ausführen.</td></tr>'
    if fk["recherchiert"]:
        vorhaben = chips_html(fk["interessen"], "", fk["interessen_wer"]) if fk["interessen"] else '<p class="leer">noch keine Stichworte</p>'
        news = news_html(fk["neu"], "") if fk["neu"] else '<p class="leer">noch keine Nachrichten</p>'
    else:
        vorhaben = f'<p class="laeuft">Recherche läuft – {fk["recherchiert"]} von {n} Firmen fertig.</p>'
        news = '<p class="leer">Sobald die ersten Firmen recherchiert sind, stehen hier die neuesten Änderungen.</p>'
    status = [f"<span>Liste vom <b>{e(datum(liste.get('stand')))}</b></span>" if liste.get("stand") else "",
              f"<span>Zahlen vom <b>{e(datum(zahlen.get('stand')))}</b></span>" if zahlen.get("stand") else
              "<span>Zahlen fehlen (Schritt „Firmen-Zahlen“)</span>",
              f"<span>Recherche <b>{fk['recherchiert']}</b>/{n} · geprüft <b>{fk['geprueft']}</b></span>",
              f"<span>Seite gebaut <b>{e(heute.strftime('%d.%m.%Y'))}</b></span>"]
    daten_js = {"anzahl": n, "tickers": [f["ticker"] for f in firmen]}
    json_text = json.dumps(daten_js, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    kurse = d.get("kurse") or {"EUR": 1.0}
    details = "".join(detail(f, kurse) for f in firmen)
    zf = firmen_plan.zusammen(firmen, d.get("plaene") or {}, kurse, heute)
    plan_sektion = firmen_plan.sektion_html(zf, lambda iso: LAND_DE.get(iso) or firmen_plan.LAND_NAME.get(iso) or iso)
    reg_text = " · ".join(f"{r} {k}" for r, k in fk["regionen"])
    return f"""<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>RisikoWerk · Firmen-Radar</title>
<style>{eg.CSS}{CSS}{firmen_plan.CSS}{forschung.STIL}</style>
</head>
<body>
<header class="kopfleiste"><div class="in">
 <a class="marke" href="start.html">RisikoWerk</a>
 <nav class="nav" aria-label="Seiten"><a href="start.html">Ergebnisse</a><a href="bericht.html">Dashboard</a><a href="laender.html">Länder-Radar</a><a href="firmen.html" aria-current="page">Firmen-Radar</a><a href="personen.html">Personen-Radar</a><a href="familien.html">Familien-Radar</a><a href="leben.html">Leben 1950–2033</a><a href="laenger.html">Länger leben</a><a href="../erklaerung.html">So funktioniert's</a><a class="klein-link" href="../agenten/zentrale.html">Agenten-Zentrale</a></nav>
</div></header>

<section class="hero fr-hero"><div class="wrap">
 <p class="eyebrow">RisikoWerk · Firmen-Radar</p>
 <h1>{n} große Firmen. Je 23 Bereiche.</h1>
 <p class="satz">Was haben die größten Firmen der Welt vor, was ändert sich, wie stehen sie da? Zahlen aus Börse und
 Geschäftsberichten, dazu Recherche mit Quelle und Datum.</p>
 <div class="status">{"".join(status)}</div>
 <p class="hinweis-pille">Analyse, keine Anlageberatung, keine Garantie</p>
 <div class="fr-kopf">
  <div class="card fr-k"><span class="gross">{n}</span><span class="klein">Firmen beobachtet</span>{region_balken(fk["regionen"])}</div>
  <div class="card fr-k">{fortschritt_html(fk)}{urteil_html(fk["urteil"])}</div>
 </div>
 <div class="fr-zwei">
  <div class="card fr-box"><h3>Was die großen Firmen gerade vorhaben</h3><p class="klein">Häufigste Interessen · Zahl = so viele Firmen</p>{vorhaben}</div>
  <div class="card fr-box"><h3>Neueste Änderungen</h3><p class="klein">Nachrichten, Führung, Übernahmen · neueste zuerst</p>{news}</div>
 </div>
</div></section>

{plan_sektion}

<section class="sektion weiss" id="liste"><div class="wrap">
 <h2>Alle Firmen <small>{e(reg_text)} · Klick auf eine Firma zeigt alle 23 Bereiche</small></h2>
 <div class="filter" role="search">
  <label>Region <select id="f-region"><option value="">alle</option>{opt_r}</select></label>
  <label>Branche <select id="f-branche"><option value="">alle</option>{opt_b}</select></label>
  <label>Recherche <select id="f-status"><option value="">alle</option><option value="mit">recherchiert</option><option value="geprueft">geprüft</option><option value="fehlt">Recherche folgt</option></select></label>
  <label>Sortieren <select id="f-sort">{opt_s}</select></label>
  <label class="suche">Suche <input id="f-suche" type="search" placeholder="Name, Land, Interesse …" autocomplete="off"></label>
 </div>
 <p class="klein treffer" id="treffer">{n} von {n} Firmen</p>
 <div class="tabelle-box"><table class="ftab" id="ftab"><thead><tr>{"".join(kopf)}</tr></thead><tbody>{zeilen}</tbody></table></div>
 <p class="klein">Geld in Euro (umgerechnet mit dem Tageskurs), Kurse inkl. Dividenden in Euro. Grau „keine Daten“: die
 Quelle hat keine Zahl – mit der Maus darauf steht der Grund. Nichts geschätzt.</p>
</div></section>

<section class="sektion" id="auswahl"><div class="wrap">
 <h2>Welche Firmen? <small>reproduzierbare Auswahl nach fester Regel</small></h2>
 {auswahl_box(liste, firmen)}
</div></section>

<section class="sektion weiss" id="methode"><div class="wrap">
 <h2>Methode und Quellen <small>jede Zahl mit Quelle und Datum · fehlt etwas: grau „keine Daten“</small></h2>
 {methode_html(zahlen)}
 <div class="disclaimer">Analyse, keine Anlageberatung, keine Garantie · Firmen-Nachrichten und Ausblicke können sich schnell ändern</div>
</div></section>

<div class="panel" id="panel" hidden><div class="panel-hg" data-zu></div>
 <div class="panel-in" role="dialog" aria-modal="true" aria-label="Firma im Detail"><button type="button" class="zu" data-zu aria-label="Schließen">×</button>{details}</div>
</div>
<script type="application/json" id="daten">{json_text}</script>
<script>{JS}</script>
</body>
</html>
"""


CSS = r"""
.fr-hero{padding-bottom:72px}
.fr-kopf{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:20px;margin-top:40px;text-align:left}
.fr-k{padding:24px 26px}
.fr-k .gross{display:block;font-size:48px;font-weight:600;letter-spacing:-.02em;line-height:1.05}
.fr-zwei{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.3fr);gap:20px;margin-top:20px;text-align:left}
.fr-box{padding:24px 26px;min-width:0}
.fr-box h3{font-size:21px;font-weight:600}
/* Filter + Tabelle */
.filter{display:flex;flex-wrap:wrap;gap:10px 14px;margin-top:28px;align-items:center}
.filter label{display:flex;align-items:center;gap:8px;font-size:14px;font-weight:600;color:var(--text2)}
.filter select,.filter input{font:inherit;font-size:14px;font-weight:500;color:var(--text);padding:7px 14px;border-radius:980px;
border:1px solid var(--linie);background:#fff;max-width:100%}
.filter .suche{flex:1 1 220px}.filter .suche input{flex:1;min-width:0}
.treffer{margin-top:12px}
.tabelle-box{margin-top:8px;overflow-x:auto;border-radius:18px;background:var(--bg)}
.ftab{width:100%;border-collapse:collapse;font-size:14px}
.ftab th{background:var(--bg);text-align:right;font-size:12px;color:var(--text2);font-weight:600;padding:10px 6px;
border-bottom:1px solid var(--linie);white-space:nowrap}
.ftab th:first-child,.ftab td:first-child{padding-left:14px}.ftab th:last-child,.ftab td:last-child{padding-right:14px}
.ftab th.firma,.ftab th.rec{text-align:left}
.ftab th button{all:unset;cursor:pointer}
.ftab th button:hover,.ftab th button:focus-visible{color:var(--blau)}
.ftab th[aria-sort] button{color:var(--text)}
.ftab th[aria-sort="ascending"] button::after{content:" ↑"}.ftab th[aria-sort="descending"] button::after{content:" ↓"}
.ftab td{padding:9px 6px;border-top:1px solid #e8e8ed;vertical-align:top;text-align:right;white-space:nowrap}
.ftab tbody tr:first-child td{border-top:0}
.ftab tr.fz{cursor:pointer;transition:background .15s}
.ftab tr.fz:hover{background:#fff}
.ftab td.rang{color:var(--text2);font-size:12px;width:28px}
.ftab td.firma{text-align:left;white-space:normal;min-width:150px}
.ftab td.rec{text-align:left;white-space:normal}
.ftab td.rec .bw{margin:0 4px 3px 0}
.fname{all:unset;cursor:pointer;font-weight:600;color:var(--text);line-height:1.3}
.fname:hover,.fname:focus-visible{color:var(--blau);text-decoration:underline}
.ftab .sub{display:block;font-size:12px;color:var(--text2);line-height:1.35}
.v{font-weight:600}
.nd{color:var(--text2);font-size:12px;font-weight:400;border-bottom:1px dotted var(--linie);cursor:help}
.nd-k{font-size:11px}
/* Auswahl-Regel */
.auswahl-grid{display:grid;grid-template-columns:minmax(0,3fr) minmax(0,2fr);gap:20px;margin-top:28px;align-items:start}
.ab{padding:26px 28px;min-width:0}
.ab h3{font-size:21px;font-weight:600}
.ab p{font-size:15px;margin:10px 0 0}
.ab-h{margin-top:24px!important}
.ab-h small,.fd-h small,.fd-int h4 small{font-size:13px;font-weight:400;color:var(--text2);margin-left:6px}
.phasen{margin:14px 0 0;padding-left:22px;font-size:14px}
.phasen li{margin:5px 0}
.ph-ok{color:var(--gruen-text);font-weight:700}.ph-nein{color:var(--rot);font-weight:700}
.ph-hinweis{display:block;font-size:12px;color:var(--orange)}
.ph-n{color:var(--text2);font-size:12px;white-space:nowrap}
.hinweis-box{margin-top:16px;padding:14px 16px;border-radius:12px;background:#fff7ef;font-size:14px;line-height:1.45}
.alle{columns:2;font-size:13px;padding-left:0;list-style:none;margin:10px 0 0}
.alle li{break-inside:avoid;margin:2px 0}
.branchen{list-style:none;margin:10px 0 0;padding:0;font-size:14px}
.branchen li{display:flex;justify-content:space-between;padding:5px 0;border-top:1px solid var(--zart)}
.branchen li.unter{color:var(--orange)}
.quellen.zwei{grid-template-columns:repeat(2,minmax(0,1fr))}
/* Detail-Ansicht */
.panel{position:fixed;inset:0;z-index:80}
.panel[hidden]{display:none}
.panel-hg{position:absolute;inset:0;background:rgba(0,0,0,.32)}
.panel-in{position:absolute;top:0;right:0;bottom:0;width:min(820px,100%);background:var(--bg);overflow-y:auto;padding:28px 32px 48px;
box-shadow:-8px 0 32px rgba(0,0,0,.12)}
.zu{position:sticky;top:0;float:right;width:36px;height:36px;border-radius:50%;border:0;background:#fff;box-shadow:var(--schatten);
font:400 24px/1 var(--sans);color:var(--text);cursor:pointer;z-index:2}
.zu:hover{color:var(--blau)}
.fd-kopf h2{font-size:34px;font-weight:700;letter-spacing:-.02em;line-height:1.1;padding-right:44px}
.fd-st{display:flex;flex-wrap:wrap;gap:8px 14px;align-items:center;margin-top:10px}
.st-urteil{font-size:13px;color:var(--text2);display:inline-flex;gap:6px;align-items:center}
.profil{font-size:17px;margin:16px 0 0;max-width:720px}
.fd-int{margin-top:16px}
.fd-int h4{font-size:15px;font-weight:600}
.fd-int .chip{background:#fff}
.fd-h{font-size:21px;font-weight:700;margin:32px 0 12px;letter-spacing:-.01em}
.zkacheln{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
.zk{background:#fff;border-radius:14px;padding:14px 16px;min-width:0}
.zk-kopf{display:flex;gap:8px;align-items:center}
.zk-kopf h5,.rb-kopf h5{margin:0;font-size:15px;font-weight:600}
.zk ul{list-style:none;margin:8px 0 0;padding:0}
.zk li{display:flex;justify-content:space-between;gap:10px;align-items:baseline;padding:3px 0;font-size:14px;flex-wrap:wrap}
.zk .lbl{color:var(--text2);font-size:13px}
.zk li b{font-weight:600}
.grund{display:block;width:100%;text-align:right;font-size:11px;color:var(--text2)}
.zk-q{font-size:11px;color:var(--text2);margin:8px 0 0;line-height:1.35;word-break:break-word}
.rgruppe{font-size:16px;font-weight:700;margin:22px 0 8px}
.rbs{display:grid;gap:10px}
.rb{background:#fff;border-radius:14px;padding:14px 16px}
.rb-kopf{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.rb-kopf .bw,.rb-kopf .bwn{margin-left:auto}
.rb p{margin:6px 0 0;font-size:14px;line-height:1.45}
.qs{margin:6px 0 0;padding-left:16px;font-size:12px;color:var(--text2)}
.qs li{margin:2px 0;word-break:break-word}
.qs a{color:var(--link-grau);text-decoration:none}.qs a:hover{text-decoration:underline}
.dom{color:var(--text2)}
.q-leer{font-size:12px;color:var(--orange)}
.rec-folgt{background:#fff;border-radius:14px;padding:18px 20px}
.rec-folgt p{margin:6px 0 0;font-size:14px;color:var(--text2)}
.sk{margin-top:16px;padding:12px 16px;border-radius:12px;font-size:14px}
.sk.ok{background:#e8f3ea}.sk.offen{background:#fff1e5}
body.offen{overflow:hidden}
@media (max-width:1000px){.fr-kopf,.fr-zwei,.auswahl-grid,.quellen.zwei{grid-template-columns:1fr}}
@media (max-width:760px){
.tabelle-box{background:none;overflow:visible}
.ftab,.ftab tbody{display:block}
.ftab thead{display:none}
.ftab tr.fz{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:2px 12px;background:var(--bg);border-radius:14px;padding:12px 14px;margin-bottom:10px}
.ftab td{display:block;border:0;padding:3px 0;text-align:left;white-space:normal;min-width:0}
.ftab td::before{content:attr(data-label);display:block;font-size:11px;color:var(--text2)}
.ftab td.firma{grid-column:1/-1;min-width:0}.ftab td.firma::before,.ftab td.rang{display:none}
.ftab td.rec{grid-column:1/-1}
.alle{columns:1}
.zkacheln{grid-template-columns:1fr}
.panel-in{padding:18px 16px 40px}
.fd-kopf h2{font-size:28px}
.fr-k,.fr-box,.ab{padding:20px}
.news time{margin-left:0}
}
"""

JS = r"""
(function(){
  var tab = document.getElementById('ftab'); if(!tab){ return; }
  var body = tab.tBodies[0];
  var zeilen = Array.prototype.slice.call(body.querySelectorAll('tr.fz'));
  var fR = document.getElementById('f-region'), fB = document.getElementById('f-branche'),
      fS = document.getElementById('f-status'), fQ = document.getElementById('f-suche'),
      fO = document.getElementById('f-sort'), treffer = document.getElementById('treffer');
  var panel = document.getElementById('panel');
  document.querySelectorAll('a[href^="http"]').forEach(function(a){ a.target = '_blank'; a.rel = 'noopener'; });

  function filtern(){
    var r = fR.value, b = fB.value, s = fS.value, q = (fQ.value || '').trim().toLowerCase(), n = 0;
    zeilen.forEach(function(z){
      var st = z.getAttribute('data-status');
      var ok = (!r || z.getAttribute('data-region') === r) && (!b || z.getAttribute('data-branche') === b) &&
        (!s || (s === 'mit' ? (st === 'geprueft' || st === 'ungeprueft') : (s === 'fehlt' ? (st === 'fehlt' || st === 'unlesbar') : st === s))) &&
        (!q || z.getAttribute('data-suche').indexOf(q) >= 0);
      z.hidden = !ok; if(ok){ n++; }
    });
    treffer.textContent = n + ' von ' + zeilen.length + ' Firmen';
  }
  var sortKey = 'rang', sortAuf = true;
  function sortieren(key, auf){
    sortKey = key; sortAuf = auf;
    var text = key === 'name';
    zeilen.sort(function(a, b){
      var x = a.getAttribute('data-s-' + key), y = b.getAttribute('data-s-' + key);
      if(x === '' && y === ''){ return 0; } if(x === ''){ return 1; } if(y === ''){ return -1; }
      var c = text ? x.localeCompare(y, 'de') : (parseFloat(x) - parseFloat(y));
      return auf ? c : -c;
    });
    zeilen.forEach(function(z){ body.appendChild(z); });
    tab.querySelectorAll('th').forEach(function(th){
      var btn = th.querySelector('button');
      if(btn && btn.getAttribute('data-sort') === key){ th.setAttribute('aria-sort', auf ? 'ascending' : 'descending'); }
      else { th.removeAttribute('aria-sort'); }
    });
    if(fO.value !== key){ fO.value = key; }
  }
  function standardRichtung(key){ return key === 'rang' || key === 'name'; }
  tab.querySelectorAll('th button').forEach(function(btn){
    btn.addEventListener('click', function(){
      var k = btn.getAttribute('data-sort');
      sortieren(k, k === sortKey ? !sortAuf : standardRichtung(k));
    });
  });
  fO.addEventListener('change', function(){ sortieren(fO.value, standardRichtung(fO.value)); });
  [fR, fB, fS].forEach(function(el){ el.addEventListener('change', filtern); });
  fQ.addEventListener('input', filtern);

  var zuletzt = null;
  function oeffne(t, merken){
    var gefunden = null;
    panel.querySelectorAll('.fd').forEach(function(d){ var ja = d.getAttribute('data-ticker') === t; d.hidden = !ja; if(ja){ gefunden = d; } });
    if(!gefunden){ return; }
    zuletzt = document.activeElement;
    panel.hidden = false; document.body.classList.add('offen');
    panel.querySelector('.panel-in').scrollTop = 0;
    panel.querySelector('.zu').focus({preventScroll:true});
    if(merken !== false && history.replaceState){ history.replaceState(null, '', '#f=' + encodeURIComponent(t)); }
  }
  function zu(){
    panel.hidden = true; document.body.classList.remove('offen');
    if(history.replaceState){ history.replaceState(null, '', location.pathname + location.search); }
    if(zuletzt && zuletzt.focus){ zuletzt.focus({preventScroll:true}); }
  }
  body.addEventListener('click', function(ev){
    if(ev.target.closest('a')){ return; }
    var z = ev.target.closest('tr.fz'); if(z){ oeffne(z.getAttribute('data-ticker')); }
  });
  document.addEventListener('click', function(ev){
    var a = ev.target.closest && ev.target.closest('[data-firma]');
    if(a && a.getAttribute('href').charAt(0) === '#'){ ev.preventDefault(); oeffne(a.getAttribute('data-firma')); return; }
    var c = ev.target.closest && ev.target.closest('a.chip');
    if(c && c.getAttribute('href').indexOf('#q=') === 0){ ev.preventDefault(); fQ.value = c.textContent.replace(/\d+$/, '').trim();
      filtern(); document.getElementById('liste').scrollIntoView({behavior:'smooth'}); return; }
    if(ev.target.closest && ev.target.closest('[data-zu]')){ zu(); }
  });
  document.addEventListener('keydown', function(ev){ if(ev.key === 'Escape' && !panel.hidden){ zu(); } });

  function hashLesen(){
    var h = decodeURIComponent((location.hash || '').slice(1));
    if(h.indexOf('f=') === 0){ oeffne(h.slice(2), false); }
    else if(h.indexOf('q=') === 0){ fQ.value = h.slice(2); filtern(); }
    else if(h.indexOf('r=') === 0){ fR.value = h.slice(2); filtern(); }
  }
  sortieren('rang', true); filtern(); hashLesen();
  window.addEventListener('hashchange', hashLesen);
})();
"""


# ---------------------------------------------------------------- Hauptprogramm

def main(argv=None):
    """Baut ausgabe/firmen.html aus firmen/*.json und recherche/firmen/*.json (kein Internet)."""
    d = lade()
    fk = kurzfassung(d)
    print("Firmen-Radar – Seite (je 23 Bereiche)")
    if not d["firmen"]:
        print("   !   firmen/liste.json fehlt – die Seite zeigt nur den Hinweis")
    if not d["zahlen"]:
        print("   !   firmen/zahlen.json fehlt – Zahlen erscheinen als „keine Daten“")
    seite = baue_seite(d)
    os.makedirs(os.path.dirname(DATEI), exist_ok=True)
    tmp = DATEI + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(seite)
    for versuch in range(10):              # Windows: Browser/Virenscanner hält die Datei kurz offen -> neu versuchen
        try:
            os.replace(tmp, DATEI)
            break
        except PermissionError:
            if versuch == 9:
                raise
            time.sleep(1 + versuch)
    unlesbar = [f["ticker"] for f in d["firmen"] if f["status"] == "unlesbar"]
    print(f"   {fk['anzahl']} Firmen · Zahlen für {fk['zahlen_da']} · Recherche {fk['recherchiert']} "
          f"(geprüft {fk['geprueft']})" + (f" · unlesbar: {', '.join(unlesbar)}" if unlesbar else ""))
    print(f"   fertig: ausgabe/firmen.html ({len(seite) // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
