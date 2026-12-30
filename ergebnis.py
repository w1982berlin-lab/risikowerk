"""Erste Seite „Ergebnisse“: drei Säulen – Investition · Lebensqualität · Zukunft (je 23 Bereiche).

    python ergebnis.py      -> ausgabe/start.html (eine Datei, offline, ohne Internet)

Hier wird NICHTS neu gerechnet. Die Seite zeigt nur, was die drei Säulen-Module schon geschrieben haben:
  ausgabe/investition23.json   bereich_investition.py  (Paket gegen MSCI World und 60/40, Ampeln)
  laender/lq23.json            bereich_lq.py           (Lebensqualität, 30 Länder × 23 Bereiche)
  laender/zukunft.json         bereich_zukunft.py      (Zukunft, 19 Länder-Bereiche + 4 Paket-Bereiche)
  ausgabe/empfehlung.json      empfehlung.py           (das empfohlene Paket: Bausteine und Anteile)

Eine Ausnahme, mit derselben Regel wie bereich_investition.py: Bereich 11 („schlechteste 12 Monate“)
zeigt als Hauptwert die schlechtesten 12 Monate der HEUTIGEN festen Mischung (rollend, aus
investition23.json → zusatz.rollend_feste_mischung). Die Ampel dazu kommt aus bereich_investition.ampel
mit der Toleranz des Bereichs. Der Zeitmaschinen-Wert (frühere Auswahl, auch mit Krypto) steht als
zweite Zeile darunter. Die Ampel-Zählung auf der Seite zählt Bereich 11 mit dem Hauptwert.

Fehlt eine Zahl: grau „keine Daten“ – nie geschätzt. Fehlt eine ganze Datei: die Säule sagt, welcher
Schritt fehlt. Das Agenten-Team steht NICHT auf dieser Seite (nur ein kleiner Link zur Agenten-Zentrale).
Analyse, keine Anlageberatung, keine Garantie.
"""
import datetime as dt
import decimal
import html
import importlib
import json
import os
import sys

import daten
import forschung
import bereich_investition as bi
from daten import lies_json

DATEI = os.path.join(daten.AUSGABE, "start.html")
INVEST_DATEI = os.path.join(daten.AUSGABE, "investition23.json")
LQ_DATEI = os.path.join(daten.ORDNER, "laender", "lq23.json")
ZUKUNFT_DATEI = os.path.join(daten.ORDNER, "laender", "zukunft.json")
EMP_DATEI = os.path.join(daten.AUSGABE, "empfehlung.json")

START_LAND = "DE"
SPALTEN = ("paket", "msci_world", "sechzig_vierzig")
SPALTEN_NAME = {"paket": "Paket", "msci_world": "MSCI World", "sechzig_vierzig": "60/40"}
VERGLEICHE = ("msci_world", "sechzig_vierzig")
AMPELN = ("besser", "ähnlich", "schlechter")
AMPEL_KLASSE = {"besser": "gut", "ähnlich": "gleich", "schlechter": "schlecht"}
GRUPPEN_INV = ("Ertrag", "Risiko", "Krisen", "Aufbau")
GRUPPEN_INV_TEXT = {"Ertrag": "Wie viel kam heraus?", "Risiko": "Wie unruhig und wie tief ging es?",
                    "Krisen": "Wie lief es in echten Krisen?", "Aufbau": "Wie ist das Paket gebaut?"}
ZEITMASCHINE_IDS = (3, 4, 5, 6)
KLASSE_FARBE = {"aktien": "#1f5fa8", "anleihen": "#5e5ce6", "gold": "#c69026", "immobilien": "#1d8a3a",
                "krypto": "#d4520c"}
KLASSE_NAME = {"aktien": "Aktien", "anleihen": "Anleihen", "gold": "Gold", "immobilien": "Immobilien",
               "krypto": "Krypto"}
# Lebensqualität: Gruppen nach Bereichs-Nummer (docs/drei_saeulen.md, Säule 2)
GRUPPEN_LQ = (("Geld", range(1, 8)), ("Arbeit", range(8, 11)), ("Glück + Gesundheit", range(11, 15)),
              ("Sicherheit + Staat", range(15, 19)), ("Alltag", range(19, 24)))
GRUPPEN_ZK = (("Wirtschaft – Prognosen des IWF", range(1, 8)), ("Bevölkerung", range(8, 12)),
              ("Forschung, Bildung, Energie", range(12, 17)), ("KI-Einschätzung der Recherche-Agenten", range(17, 20)))
KLIMA_NAME = "Durchschnittstemperatur (Ersatz für Sonnenstunden)"
SCHNELL = (("netto_lohn", "Wo verdient man am meisten netto?", "💶"),
           ("steuerkeil", "Wo zahlt man am wenigsten Steuern + Abgaben?", "🧾"),
           ("zufriedenheit", "Wo sind die Menschen am glücklichsten?", "😊"),
           ("wohnkosten", "Wo wohnt man am günstigsten?", "🏠"))
SCHNELL_NEBEN = {"wohnkosten": "am wenigsten Menschen mit zu hohen Wohnkosten",
                 "steuerkeil": "Steuern + Sozialabgaben auf den Durchschnittslohn",
                 "netto_lohn": "Single, Durchschnittslohn, um Preise bereinigt",
                 "zufriedenheit": "Lebenszufriedenheit, Skala 0–10"}


# ---------------------------------------------------------------- kleine Helfer

def e(x):
    return html.escape("" if x is None else str(x), quote=True)


def link(url, text, klasse=""):
    """Nur http(s)-Adressen werden zu Links – alles andere bleibt Text. (Neuer Tab: setzt das JavaScript.)"""
    k = f' class="{klasse}"' if klasse else ""
    if isinstance(url, str) and url.startswith(("https://", "http://")):
        return f'<a{k} href="{e(url)}">{e(text)}</a>'
    return f"<span{k}>{e(text)}</span>"


def zahl(x, stellen=1):
    """Deutsche Schreibweise: 33.630 · 2,5 · echtes Minus."""
    if x is None or isinstance(x, bool):
        return "keine Daten"
    try:
        # kaufmännisch runden auf die Stellen der gespeicherten Zahl (0,95 -> 1,0; 2,325 -> 2,33)
        d = decimal.Decimal(repr(float(x))).quantize(decimal.Decimal(1).scaleb(-int(stellen)),
                                                     rounding=decimal.ROUND_HALF_UP)
    except (TypeError, ValueError, decimal.InvalidOperation):
        return e(x)
    if d == 0:
        d = abs(d)                                   # kein „−0,0“
    s = f"{d:,.{int(stellen)}f}".replace(",", "§").replace(".", ",").replace("§", ".")
    return s.replace("-", "−")


def domain(url):
    """'https://taxsummaries.pwc.com/germany/…' -> 'taxsummaries.pwc.com'."""
    if not isinstance(url, str) or "://" not in url:
        return ""
    return url.split("://", 1)[1].split("/", 1)[0]


def datum(s):
    """'2026-12-28' -> '28.12.2026' (alles andere unverändert)."""
    s = str(s or "")
    try:
        return dt.date.fromisoformat(s[:10]).strftime("%d.%m.%Y")
    except ValueError:
        return s


def punkte_text(p):
    return "–" if p is None else str(int(round(float(p))))


def balken(p, klasse=""):
    """Punkte 0–100 als dünner Balken; ohne Punkte grau schraffiert."""
    k = f" {klasse}" if klasse else ""
    if p is None:
        return f'<span class="bar leer{k}"></span>'
    w = max(0.0, min(100.0, float(p)))
    return f'<span class="bar{k}"><i style="width:{w:.1f}%"></i></span>'


def tip(text):
    return f'<button type="button" class="q" data-tip="{e(text)}" aria-label="Erklärung">?</button>'


def tip_k(schluessel):
    return f'<button class="q" data-k="{e(schluessel)}">?</button>'


def lade(pfad):
    d = lies_json(pfad)
    return d if isinstance(d, dict) else None


# ---------------------------------------------------------------- Säule 1: Investition

def invest_bereiche(inv):
    """Anzeige-Liste der 23 Bereiche. Bereich 11: Hauptwert = rollende schlechteste 12 Monate der festen
    Mischung (Ampel mit derselben Toleranz-Regel), Zeitmaschine als Nebenzeile."""
    aus = []
    for b in (inv or {}).get("bereiche") or []:
        d = {"b": b, "werte": {s: b.get(s) for s in SPALTEN},
             "anzeige": {s: (b.get("anzeige") or {}).get(s) or bi.anzeige(b.get(s), b.get("format"), b.get("von"))
                         for s in SPALTEN},
             "ampel": {v: b.get(f"ampel_{v}") for v in VERGLEICHE}, "neben": None, "rollend": False}
        z = b.get("zusatz") or {}
        if b.get("key") == "schlechteste_12m" or b.get("id") == 11:
            roll = {s: bi.zahl_oder_none((z.get(s) or {}).get("rollend_feste_mischung")) for s in SPALTEN}
            if roll["paket"] is not None:
                d["neben"] = {"anzeige": dict(d["anzeige"]), "ampel": dict(d["ampel"])}
                d["werte"] = roll
                d["anzeige"] = {s: bi.anzeige(roll[s], "prozent") for s in SPALTEN}
                d["ampel"] = {v: bi.ampel(roll["paket"], roll[v], b.get("richtung", "mehr_besser"), b.get("toleranz"))
                              for v in VERGLEICHE}
                d["rollend"] = True
        aus.append(d)
    return aus


def zaehle(bereiche):
    z = {v: {"besser": 0, "ähnlich": 0, "schlechter": 0, "ohne": 0} for v in VERGLEICHE}
    for d in bereiche:
        for v in VERGLEICHE:
            a = d["ampel"].get(v)
            z[v][a if a in AMPELN else "ohne"] += 1
    return z


def ampel_html(a, gegen):
    if a not in AMPELN:
        return '<span class="amp ohne" title="keine Ampel">–</span>'
    return (f'<span class="amp {AMPEL_KLASSE[a]}" title="Paket gegen {e(gegen)}: {e(a)}">'
            f'<i aria-hidden="true"></i>{e(a)}</span>')


def leer_grund(d):
    b = d["b"]
    if b.get("key") == "krise_2008":
        return "keine Daten (Kurse erst ab 2009)"
    return "keine Daten"


def quelle_html(d, inv):
    b = d["b"]
    zeilen = []
    for s in SPALTEN:
        q = (b.get("quelle") or {}).get(s) or {}
        if not q:
            continue
        t = f"{q.get('datei', '')} → {q.get('feld', '')}"
        if q.get("rechnung"):
            t += f" ({q['rechnung']})"
        zeilen.append(f"<li><b>{SPALTEN_NAME[s]}:</b> {e(t)}</li>")
    if d["rollend"]:
        zeilen.insert(0, "<li><b>Hauptwert:</b> ausgabe/investition23.json → zusatz.rollend_feste_mischung "
                         "(schlechteste 365 Tage der heutigen festen Mischung, 10 Jahre, Start an jedem Handelstag). "
                         "Die Zeilen darunter gelten für die Zeitmaschine.</li>")
    for t, bs in ((b.get("zusatz") or {}).get("bausteine") or {}).items():
        if isinstance(bs, dict) and bs.get("quelle_url"):
            zeilen.append(f"<li>{e(t)}: {link(bs['quelle_url'], 'Anbieter-Seite')} "
                          f"(abgerufen {e(datum(bs.get('abgerufen')))})</li>")
    if b.get("key") == "ertrag_real" and (inv.get("inflation") or {}).get("seite"):
        i = inv["inflation"]
        zeilen.append(f"<li>Inflation: {link(i['seite'], i.get('quelle') or 'Eurostat')}</li>")
    tol = (b.get("toleranz") or {}).get("text")
    extra = f"<p>{e(b['hinweis'])}</p>" if b.get("hinweis") else ""
    if tol:
        extra += f"<p>„Ähnlich“, wenn der Unterschied höchstens {e(tol)} ist.</p>"
    return f'<details class="k-quelle"><summary>Quelle und Rechnung</summary><ul>{"".join(zeilen)}</ul>{extra}</details>'


def einheit_kurz(b):
    """Einheit neben dem großen Wert ohne Doppelung („7,4 %“ + „pro Jahr“, nicht „% pro Jahr“)."""
    u, fmt = str(b.get("einheit") or ""), b.get("format")
    if fmt in ("anzahl", "tage", "janein") or u in ("%", "Zahl"):
        return ""
    if fmt in ("prozent", "prozent2") and u.startswith("% "):
        return u[2:]
    return u


def kachel(d, inv):
    b = d["b"]
    nr = b.get("id")
    marke = ""
    if nr in ZEITMASCHINE_IDS:
        marke = '<span class="marke-zm">Zeitmaschine (frühere Auswahl)</span>'
    elif d["rollend"]:
        marke = '<span class="marke-fest">heutiges Paket, rollend 10 Jahre</span>'
    werte, anz = d["werte"], d["anzeige"]
    if werte["paket"] is None:
        paket = f'<span class="wert leer">{e(leer_grund(d))}</span>'
    else:
        paket = f'<span class="wert">{e(anz["paket"])}</span>'
    vgl = []
    for v in VERGLEICHE:
        if werte[v] is None:
            bezug = b.get(f"ampel_{v}_bezug")
            w = (f'<span class="w leer">Bezug: {zahl(bezug, 0)} von {zahl(b.get("von"), 0)} (die Hälfte)</span>'
                 if bezug is not None and b.get("von") else '<span class="w leer">keine Daten</span>')
        else:
            w = f'<span class="w">{e(anz[v])}</span>'
        vgl.append(f'<li><span class="lbl">{SPALTEN_NAME[v]}</span>{w}{ampel_html(d["ampel"].get(v), SPALTEN_NAME[v])}</li>')
    neben = ""
    if d["neben"]:
        n = d["neben"]["anzeige"]
        neben = (f'<p class="k-neben"><b>Zeitmaschine (frühere Auswahl, auch mit Krypto):</b> Paket {e(n["paket"])} · '
                 f'MSCI World {e(n["msci_world"])} · 60/40 {e(n["sechzig_vierzig"])}</p>')
    ek = einheit_kurz(b) if werte["paket"] is not None else ""
    einheit = f'<span class="einheit">{e(ek)}</span>' if ek else ""
    return (f'<article class="kachel" id="inv-{e(nr)}" data-bereich="{e(nr)}">'
            f'<div class="k-kopf"><span class="nr">{e(nr)}</span><h4>{e(b.get("name"))}{tip(b.get("erklaerung") or "")}</h4></div>'
            f'{marke}<div class="k-paket"><span class="lbl">Paket</span>{paket}{einheit}</div>'
            f'<ul class="k-vgl">{"".join(vgl)}</ul>{neben}{quelle_html(d, inv)}</article>')


def zaehl_balken(z):
    gesamt = sum(z.values()) or 1
    teile = "".join(f'<i class="{AMPEL_KLASSE[a]}" style="flex:{z[a]}"></i>' for a in AMPELN if z[a])
    if z["ohne"]:
        teile += f'<i class="ohne" style="flex:{z["ohne"]}"></i>'
    text = " · ".join(f"<b>{z[a]}</b> {a}" for a in AMPELN)
    if z["ohne"]:
        text += f" · {z['ohne']} ohne Ampel"
    return f'<div class="zbar" role="img" aria-label="{e(text)}" data-summe="{gesamt}">{teile}</div><p class="ztext">{text}</p>'


def paket_balken(emp):
    teile, legende = [], []
    for x in (emp or {}).get("empfehlungen") or []:
        farbe = KLASSE_FARBE.get(x.get("klasse"), "#8e8e93")
        anteil = x.get("anteil_prozent") or 0
        teile.append(f'<i style="flex:{float(anteil):g};background:{farbe}" title="{e(x.get("name"))} {e(anteil)} %"></i>')
        legende.append(f'<li><span class="dot" style="background:{farbe}"></span><b>{e(anteil)} %</b>'
                       f'<span>{e(x.get("name"))} <small>{e(KLASSE_NAME.get(x.get("klasse"), x.get("klasse") or ""))}</small></span></li>')
    if not teile:
        return '<p class="leer">Noch kein Paket – erst start.py ausführen.</p>'
    return f'<div class="pbar">{"".join(teile)}</div><ul class="pleg">{"".join(legende)}</ul>'


def paket_kurz(emp):
    t = [f"{x.get('anteil_prozent')} % {KLASSE_NAME.get(x.get('klasse'), x.get('klasse') or '')}"
         for x in (emp or {}).get("empfehlungen") or []]
    return " / ".join(t)


def kurz_fazit(bereiche):
    """Ein Satz aus den Daten: Ertrag (Bereich 1) und Schwankung (Bereich 8) gegen MSCI World."""
    nach_key = {d["b"].get("key"): d for d in bereiche}
    er, sw = nach_key.get("ertrag_10j"), nach_key.get("schwankung")
    if not er or not sw or None in (er["werte"]["paket"], er["werte"]["msci_world"], sw["werte"]["paket"],
                                    sw["werte"]["msci_world"]):
        return ""
    a_er, a_sw = er["ampel"].get("msci_world"), sw["ampel"].get("msci_world")
    ertrag = {"besser": "mehr Ertrag", "schlechter": "weniger Ertrag", "ähnlich": "ähnlich viel Ertrag"}.get(a_er)
    ruhe = {"besser": "ruhiger", "schlechter": "unruhiger", "ähnlich": "ähnlich unruhig"}.get(a_sw)
    if not ertrag or not ruhe:
        return ""
    return (f"Kurz: {ertrag} als MSCI World ({er['anzeige']['paket']} statt {er['anzeige']['msci_world']} pro Jahr), "
            f"dafür {ruhe} (Schwankung {sw['anzeige']['paket']} statt {sw['anzeige']['msci_world']}).")


def sektion_investition(inv, bereiche, zahl_amp, signal=None):
    if not inv:
        return ('<section class="sektion weiss" id="investition"><div class="wrap"><h2>💶 Investition</h2>'
                '<p class="leer">Noch keine Daten – Schritt „Investition 23“ (bereich_investition.py) ausführen.</p>'
                '</div></section>')
    gruppen = []
    alle_gruppen = list(GRUPPEN_INV) + sorted({d["b"].get("gruppe") for d in bereiche} - set(GRUPPEN_INV) - {None})
    for g in alle_gruppen:
        ds = [d for d in bereiche if d["b"].get("gruppe") == g]
        if not ds:
            continue
        gruppen.append(f'<h3 class="gruppe">{e(g)} <small>{e(GRUPPEN_INV_TEXT.get(g, ""))}</small></h3>'
                       f'<div class="kacheln">{"".join(kachel(d, inv) for d in ds)}</div>')
    rb = inv.get("rueckblick") or {}
    vg = inv.get("vergleiche") or {}
    formel = (f'<div class="formel card"><h3>So wird gerechnet</h3>'
              f'<p><b>Vergleich:</b> das empfohlene Paket gegen MSCI World ({e((vg.get("msci_world") or {}).get("text") or "IWDA.AS")}) '
              f'und gegen 60/40 ({e((vg.get("sechzig_vierzig") or {}).get("text") or "60 % Aktien, 40 % Anleihen")}).</p>'
              f'<p><b>Ampel:</b> {e(inv.get("ampel_regel") or "")}</p>'
              f'<p><b>Rückblick:</b> {e(datum(rb.get("start")))} bis {e(datum(rb.get("ende")))}, in Euro. '
              f'<b>Zeitmaschine</b> (Bereiche 3–6): an 32 Stichtagen wurde die DAMALIGE Auswahl gekauft und 12 Monate '
              f'gehalten – das ist die Regel von RisikoWerk, nicht das heutige Paket.</p>'
              f'<p><b>Bereich 11:</b> Hauptwert = schlechteste 12 Monate des heutigen Pakets (feste Mischung, rollend über '
              f'10 Jahre); die Ampel nutzt dieselbe Toleranz-Regel. Der Zeitmaschinen-Wert steht darunter. '
              f'Die Zählung oben zählt Bereich 11 mit dem Hauptwert.</p></div>')
    legende = ('<div class="legende"><span><b>Paket</b> = empfohlene Mischung</span>'
               '<span>Punkt neben dem Vergleich = so schneidet das Paket dagegen ab:</span>'
               '<span class="amp gut"><i></i>besser</span><span class="amp gleich"><i></i>ähnlich</span>'
               '<span class="amp schlecht"><i></i>schlechter</span></div>')
    zm, zs = zahl_amp["msci_world"], zahl_amp["sechzig_vierzig"]
    return (f'<section class="sektion weiss" id="investition"><div class="wrap">'
            f'<h2>💶 Investition <small>23 Bereiche · Paket gegen MSCI World und 60/40</small></h2>'
            f'<p class="lead">Gegen MSCI World ist das Paket in <b>{zm["besser"]}</b> Bereichen besser, in <b>{zm["schlechter"]}</b> '
            f'schlechter. Gegen 60/40 in <b>{zs["besser"]}</b> besser, in <b>{zs["schlechter"]}</b> schlechter. '
            f'{e(kurz_fazit(bereiche))}</p>'
            f'{legende}{"".join(gruppen)}{firmen_signal_inv_html(signal)}{formel}</div></section>')


# ---------------------------------------------------------------- Säule 2 + 3: Länder

def land_name(laender_dict, iso):
    return (laender_dict.get(iso) or {}).get("name") or iso


def rangliste_html(laender_dict, rang, punkte_key, n_key, von, ziel):
    """Balken-Rangliste. Länder ohne Punkte unten grau: „zu wenig Daten (n/von)“."""
    ohne = [i for i in laender_dict if i not in rang]
    zeilen = []
    for pos, iso in enumerate(list(rang) + ohne, start=1):
        land = laender_dict.get(iso) or {}
        p = land.get(punkte_key)
        de = " de" if iso == START_LAND else ""
        if p is None or iso not in rang:
            n = land.get(n_key)
            txt = f"zu wenig Daten ({n}/{von})" if n is not None else "zu wenig Daten"
            zeilen.append(f'<li class="rr leer{de}"><button type="button" data-land="{e(iso)}" data-ziel="{e(ziel)}">'
                          f'<span class="pl">–</span><span class="ln">{e(land_name(laender_dict, iso))}</span>'
                          f'{balken(None)}<span class="pt klein">{e(txt)}</span></button></li>')
            continue
        zeilen.append(f'<li class="rr{de}"><button type="button" data-land="{e(iso)}" data-ziel="{e(ziel)}">'
                      f'<span class="pl">{pos}</span><span class="ln">{e(land_name(laender_dict, iso))}</span>'
                      f'{balken(p)}<span class="pt">{zahl(p, 1)}</span></button></li>')
    return f'<ol class="rangliste">{"".join(zeilen)}</ol>'


def top_liste(laender_dict, rang, punkte_key, n=5):
    zeilen = []
    for pos, iso in enumerate(rang[:n], start=1):
        p = (laender_dict.get(iso) or {}).get(punkte_key)
        zeilen.append(f'<li><span class="pl">{pos}</span><span class="ln">{e(land_name(laender_dict, iso))}</span>'
                      f'{balken(p)}<span class="pt">{zahl(p, 1)}</span></li>')
    return f'<ol class="top">{"".join(zeilen)}</ol>'


def de_zeile(laender_dict, rang, punkte_key, n_key, von):
    land = laender_dict.get(START_LAND)
    if not land:
        return ""
    if START_LAND in rang and land.get(punkte_key) is not None:
        return (f'<p class="de-zeile"><b>Deutschland:</b> Platz <b>{rang.index(START_LAND) + 1}</b> von {len(rang)} · '
                f'{zahl(land.get(punkte_key), 1)} Punkte</p>')
    return f'<p class="de-zeile"><b>Deutschland:</b> zu wenig Daten ({e(land.get(n_key))}/{von})</p>'


def wert_text(w, b, stellen):
    """Wert + Einheit, deutsch formatiert."""
    v = w.get("wert")
    if v is None:
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        s = zahl(v, stellen)
    else:
        s = e(v)
    einheit = w.get("einheit") or b.get("einheit") or ""
    return f"{s} <small>{e(einheit)}</small>" if einheit else s


def zeit_text(w):
    p = w.get("periode")
    if not p:
        return ""
    if len(str(p)) == 10 and str(p)[4] == "-" and str(p)[7] == "-":
        return f"Stand {datum(p)}"
    return str(p)


def zeile_html(b, w, praefix, stellen, name=None, marken=""):
    """Eine Bereichs-Zeile im Länder-Steckbrief."""
    name = name or b.get("name")
    wt = wert_text(w, b, stellen)
    if wt is None:
        grund = w.get("grund")
        wert = f'<div class="z-wert leer">keine Daten{f" <small>{e(grund)}</small>" if grund else ""}</div>'
        bar = f'<div class="z-bar">{balken(None)}<b class="leer">–</b></div>'
        q = '<div class="z-q leer">–</div>'
    else:
        zt = zeit_text(w)
        st = f" · {e(w['status_text'])}" if w.get("status_text") else ""
        wert = f'<div class="z-wert">{wt}<span class="jahr">{e(zt)}{st}</span></div>'
        bar = f'<div class="z-bar">{balken(w.get("punkte"))}<b>{punkte_text(w.get("punkte"))}</b></div>'
        qtext = str(w.get("quelle") or "")
        code = str(w.get("datensatz") or w.get("code") or "")
        if code and code not in qtext and len(code) <= 24:
            qtext = f"{qtext} {code}".strip()
        url = w.get("seite") or w.get("link")
        if w.get("art") == "recherche":
            qtext = "Agenten-Recherche, Beleg: " + (domain(url) or "recherche/laender")
        elif w.get("art") == "ki":
            qtext = "Recherche-Agenten (" + str(w.get("datei") or "recherche/laender").split("/")[-1] + ")"
        q = f'<div class="z-q">{link(url, qtext)}</div>'
    return (f'<li class="zeile"><div class="z-name"><span class="znr">{e(b.get("nr"))}</span>'
            f'<span>{e(name)}{tip_k(praefix + str(b.get("key")))}{marken}</span></div>{wert}{bar}{q}</li>')


def gruppiert(bereiche, gruppen):
    """[(gruppen_name, [bereiche])] nach Bereichs-Nummer; nicht zugeordnete -> „Weitere“."""
    aus, gesehen = [], set()
    for name, nrs in gruppen:
        bs = [b for b in bereiche if b.get("nr") in nrs]
        gesehen.update(id(b) for b in bs)
        if bs:
            aus.append((name, bs))
    rest = [b for b in bereiche if id(b) not in gesehen]
    if rest:
        aus.append(("Weitere", rest))
    return aus


def lq_steckbrief(lq, iso):
    land = lq["laender"][iso]
    werte = land.get("werte") or {}
    teile = []
    for gname, bs in gruppiert(lq.get("bereiche") or [], GRUPPEN_LQ):
        zeilen = []
        for b in bs:
            w = werte.get(b.get("key")) or {}
            marken = ""
            name = b.get("name")
            if b.get("key") == "klima":
                name = KLIMA_NAME
            if w.get("art") in ("recherche", "ki"):
                marken += '<span class="marke-ki">KI-Recherche, vom Skeptiker geprüft</span>'
            zeilen.append(zeile_html(b, w, "lq:", b.get("stellen", 1), name, marken))
        teile.append(f'<h4 class="zgruppe">{e(gname)}</h4><ul class="zeilen">{"".join(zeilen)}</ul>')
    rang = lq.get("rangliste") or []
    if land.get("punkte") is not None and iso in rang:
        kopf = (f'<span class="gross">{zahl(land["punkte"], 1)}</span><span>Punkte · Platz <b>{rang.index(iso) + 1}</b> '
                f'von {len(rang)} · {e(land.get("bereiche_mit_daten"))}/23 Bereiche mit Daten</span>')
    else:
        kopf = (f'<span class="gross leer">–</span><span>{e(land.get("grund") or "zu wenig Daten")} – '
                f'keine Gesamt-Punkte (nötig: 18 von 23)</span>')
    return (f'<div class="land-detail" data-land="{e(iso)}"{"" if iso == START_LAND else " hidden"}>'
            f'<div class="ld-kopf"><h3>{e(land.get("name") or iso)}</h3><div class="ld-punkte">{kopf}</div></div>'
            f'<div class="zeilen-kopf"><span>Bereich</span><span>Wert · Jahr</span><span>Punkte 0–100</span><span>Quelle</span></div>'
            f'{"".join(teile)}</div>')


def land_auswahl(laender_dict, rang, sel_id, ziel):
    reihenfolge = list(rang) + [i for i in laender_dict if i not in rang]
    reihenfolge = sorted(reihenfolge, key=lambda i: land_name(laender_dict, i))
    opt = "".join(f'<option value="{e(i)}"{" selected" if i == START_LAND else ""}>{e(land_name(laender_dict, i))}</option>'
                  for i in reihenfolge)
    return (f'<label class="auswahl" for="{sel_id}">Land wählen <select id="{sel_id}" data-ziel="{e(ziel)}">{opt}</select></label>')


def schnell_antworten(lq):
    bereiche = {b.get("key"): b for b in lq.get("bereiche") or []}
    karten = []
    for key, frage, icon in SCHNELL:
        b = bereiche.get(key)
        if not b:
            continue
        werte = [(iso, (l.get("werte") or {}).get(key) or {}) for iso, l in lq["laender"].items()]
        werte = [(iso, w) for iso, w in werte if isinstance(w.get("wert"), (int, float)) and not isinstance(w.get("wert"), bool)]
        werte.sort(key=lambda t: t[1]["wert"], reverse=b.get("richtung") == "hoch_gut")
        zeilen = "".join(f'<li><span class="pl">{i}</span><span class="ln">{e(land_name(lq["laender"], iso))}</span>'
                         f'<span class="pt">{zahl(w["wert"], b.get("stellen", 1))} <small>{e(b.get("einheit"))}</small></span></li>'
                         for i, (iso, w) in enumerate(werte[:3], start=1))
        if not zeilen:
            zeilen = '<li class="leer">keine Daten</li>'
        karten.append(f'<div class="sa card"><div class="sa-icon">{icon}</div><h4>{e(frage)}</h4>'
                      f'<p class="klein">{e(SCHNELL_NEBEN.get(key, b.get("name")))}</p><ol>{zeilen}</ol></div>')
    return f'<div class="schnell">{"".join(karten)}</div>' if karten else ""


def sektion_lq(lq):
    if not lq or not lq.get("laender"):
        return ('<section class="sektion" id="lebensqualitaet"><div class="wrap"><h2>😊 Lebensqualität</h2>'
                '<p class="leer">Noch keine Daten – Schritt „Lebensqualität 23“ (bereich_lq.py) ausführen.</p></div></section>')
    rang = lq.get("rangliste") or []
    f = lq.get("formel") or {}
    formel = (f'<div class="formel card"><h3>So wird gerechnet</h3><p>{e(f.get("bereich"))}</p><p>{e(f.get("saeule"))}</p>'
              f'<p>Klima: gezeigt wird die {e(KLIMA_NAME)}; für die Punkte gilt wärmer = besser. '
              f'Die Mehrwertsteuer stammt aus der Agenten-Recherche (KI, vom Skeptiker geprüft, mit Quelle).</p></div>')
    details = "".join(lq_steckbrief(lq, iso) for iso in lq["laender"])
    return (f'<section class="sektion" id="lebensqualitaet"><div class="wrap">'
            f'<h2>😊 Lebensqualität <small>{len(lq["laender"])} Länder · 23 Bereiche · amtliche Statistiken</small></h2>'
            f'<p class="lead">Wo lebt es sich gut? Jedes Land bekommt in jedem Bereich 0–100 Punkte (100 = bestes Land). '
            f'Der Gesamtwert ist der Durchschnitt.</p>'
            f'{schnell_antworten(lq)}'
            f'<div class="zweispaltig"><div class="card spalte-rang"><h3>Rangliste</h3>'
            f'<p class="klein">Punkte 0–100 · Klick auf ein Land zeigt alle 23 Bereiche</p>'
            f'{rangliste_html(lq["laender"], rang, "punkte", "bereiche_mit_daten", 23, "lq")}</div>'
            f'<div class="card spalte-detail" id="lq-detail">{land_auswahl(lq["laender"], rang, "lq-land", "lq")}'
            f'<div class="details" data-gruppe="lq">{details}</div></div></div>{formel}</div></section>')


def zk_steckbrief(zk, iso):
    land = zk["laender"][iso]
    werte = land.get("bereiche") or {}
    teile = []
    land_bereiche = [b for b in zk.get("bereiche") or [] if b.get("gruppe", "land") == "land"]
    for gname, bs in gruppiert(land_bereiche, GRUPPEN_ZK):
        zeilen = []
        for b in bs:
            w = werte.get(b.get("key")) or {}
            marken = ""
            if w.get("art") == "ki" or b.get("art") == "ki":
                marken += '<span class="marke-ki">KI-Einschätzung, keine amtliche Zahl</span>'
            if w.get("prognose"):
                marken += '<span class="marke-prog">Prognose</span>'
            if w.get("veraltet"):
                marken += '<span class="marke-alt">veraltet</span>'
            # Kinder je Frau und die Ø-Prognosen (Mittel aus 4 Jahren) mit 2 Stellen, sonst 1
            stellen = 2 if b.get("einheit") == "Kinder je Frau" or str(w.get("periode") or "").startswith("Ø") else 1
            name = b.get("name")
            if "KI-Einschätzung" in marken:
                name = str(name).replace(" (KI-Einschätzung)", "")
            zeilen.append(zeile_html(b, w, "zk:", stellen, name, marken))
        teile.append(f'<h4 class="zgruppe">{e(gname)}</h4><ul class="zeilen">{"".join(zeilen)}</ul>')
    rang = zk.get("rangliste") or []
    von = len(land_bereiche) or 19
    if land.get("zukunft_punkte") is not None and iso in rang:
        kopf = (f'<span class="gross">{zahl(land["zukunft_punkte"], 1)}</span><span>Punkte · Platz <b>{rang.index(iso) + 1}</b> '
                f'von {len(rang)} · {e(land.get("anzahl_mit_daten"))}/{von} Bereiche mit Daten</span>')
    else:
        kopf = (f'<span class="gross leer">–</span><span>zu wenig Daten ({e(land.get("anzahl_mit_daten"))}/{von}) – '
                f'keine Gesamt-Punkte</span>')
    return (f'<div class="land-detail" data-land="{e(iso)}"{"" if iso == START_LAND else " hidden"}>'
            f'<div class="ld-kopf"><h3>{e(land.get("name") or iso)}</h3><div class="ld-punkte">{kopf}</div></div>'
            f'<div class="zeilen-kopf"><span>Bereich</span><span>Wert · Jahr</span><span>Punkte 0–100</span><span>Quelle</span></div>'
            f'{"".join(teile)}</div>')


def geld_wert(w, b):
    """Anzeige eines Paket-Bereichs (20–23)."""
    v = w.get("wert")
    if v is None:
        return '<span class="wert leer">keine Daten</span>', ""
    vgl = w.get("vergleich_msci_world") or {}
    einheit = w.get("einheit") or b.get("einheit")
    if einheit == "Faktor":
        start = w.get("startbetrag_eur") or 10000
        haupt = f'<span class="wert">{zahl(v * start, 0)} €</span>'
        neben = f"aus {zahl(start, 0)} € · {'+' if v >= 1 else ''}{zahl((v - 1) * 100, 1)} %"
        if vgl.get("wert") is not None:
            neben += f" · MSCI World allein: {zahl(vgl['wert'] * start, 0)} €"
        return haupt, neben
    haupt = f'<span class="wert">{zahl(v, 2 if abs(v) < 10 and (w.get("code") or "").endswith("wahrscheinlichkeit") else 1)} %</span>'
    neben = ""
    if vgl.get("wert") is not None:
        neben = f"MSCI World allein: {zahl(vgl['wert'], 1)} %"
    if w.get("szenario"):
        neben = f"Schlimmstes Szenario: {w['szenario']}."
        andere = {k: x for k, x in (w.get("alle_szenarien_prozent") or {}).items() if k != w["szenario"]}
        if andere:
            neben += " Andere: " + ", ".join(f"{k} {zahl(x, 1)} %" for k, x in andere.items())
    return haupt, neben


def geld_kacheln(zk):
    geld = zk.get("geldanlage") or {}
    werte = geld.get("bereiche") or {}
    karten = []
    for b in [b for b in zk.get("bereiche") or [] if b.get("gruppe") == "geldanlage"]:
        w = werte.get(b.get("key")) or {}
        haupt, neben = geld_wert(w, b)
        karten.append(f'<article class="kachel geld"><div class="k-kopf"><span class="nr">{e(b.get("nr"))}</span>'
                      f'<h4>{e(b.get("name"))}{tip_k("zk:" + str(b.get("key")))}</h4></div>'
                      f'<span class="marke-prog">Simulation aus vergangenen Kursen</span>'
                      f'<div class="k-paket">{haupt}</div><p class="k-neben">{e(neben)}</p>'
                      f'<p class="klein quelle-klein">{e(w.get("periode") or b.get("periode") or "")} · '
                      f'{e(w.get("quelle") or b.get("quelle") or "")} → {e(w.get("code") or b.get("code") or "")}</p></article>')
    if not karten:
        return ""
    paket = " · ".join(f"{p.get('anteil_prozent')} % {p.get('name')}" for p in geld.get("paket") or [])
    return (f'<div class="geld-block"><h3 class="gruppe">Geldanlage – das empfohlene Paket <small>Bereiche 20–23 · gelten '
            f'nicht je Land</small></h3><p class="klein">{e(paket)}. {e(geld.get("hinweis") or "")}</p>'
            f'<div class="kacheln vier">{"".join(karten)}</div></div>')


def sektion_zukunft(zk, signal=None):
    if not zk or not zk.get("laender"):
        return ('<section class="sektion weiss" id="zukunft"><div class="wrap"><h2>🔭 Zukunft</h2>'
                '<p class="leer">Noch keine Daten – Schritt „Zukunft 23“ (bereich_zukunft.py) ausführen.</p></div></section>')
    rang = zk.get("rangliste") or []
    f = zk.get("formel") or {}
    von = len([b for b in zk.get("bereiche") or [] if b.get("gruppe", "land") == "land"]) or 19
    formel = ('<div class="formel card"><h3>So wird gerechnet</h3>'
              + "".join(f"<p>{e(t)}</p>" for t in f.values() if isinstance(t, str)) + "</div>")
    details = "".join(zk_steckbrief(zk, iso) for iso in zk["laender"])
    return (f'<section class="sektion weiss" id="zukunft"><div class="wrap">'
            f'<h2>🔭 Zukunft <small>{len(zk["laender"])} Länder · {von} Länder-Bereiche + 4 Bereiche Geldanlage</small></h2>'
            f'<p class="lead">Wie gut ist ein Land für die nächsten Jahre aufgestellt? Prognosen des IWF, '
            f'Bevölkerungs-Vorausberechnungen von Eurostat und drei KI-Einschätzungen. Prognosen können sich ändern.</p>'
            f'<div class="zweispaltig"><div class="card spalte-rang"><h3>Rangliste</h3>'
            f'<p class="klein">Punkte 0–100 · Klick auf ein Land zeigt alle {von} Bereiche</p>'
            f'{rangliste_html(zk["laender"], rang, "zukunft_punkte", "anzahl_mit_daten", von, "zk")}</div>'
            f'<div class="card spalte-detail" id="zk-detail">{land_auswahl(zk["laender"], rang, "zk-land", "zk")}'
            f'<div class="details" data-gruppe="zk">{details}</div></div></div>'
            f'{geld_kacheln(zk)}{firmen_signal_zk_html(signal)}{formel}</div></section>')


# ---------------------------------------------------------------- F4: Signal der großen Firmen (firmen_signal.py)

def _punkte_zeichen(v):
    if v is None:
        return "keine Daten"
    t = zahl(abs(v), 2)
    return ("+" if v > 0 else ("−" if v < 0 else "")) + t


def _signal_klasse(w):
    return {"gesund": "gut", "eher positiv": "gut", "schwach": "schlecht", "eher negativ": "schlecht"}.get(w, "gleich")


def firmen_signal_inv_html(sg):
    """Hinweis-Karte in der Investition: Gesundheit der großen Firmen (nur Anzeige)."""
    kopf = '<h3>🏢 Gesundheit der großen Firmen <small>Firmen-Radar · nur Anzeige, ändert keine Gewichte</small></h3>'
    if not sg:
        return f'<div class="signal card" id="firmen-signal-inv">{kopf}<p class="leer">Firmen-Radar noch nicht da.</p></div>'
    if not sg.get("genug"):
        return (f'<div class="signal card" id="firmen-signal-inv">{kopf}<p class="leer">Noch zu wenig geprüfte Firmen '
                f'({sg.get("mit_punkten", 0)} von mind. {sg.get("min_firmen")}) – Signal folgt.</p></div>')
    iv = sg["investition"]
    def feld(titel, v, w, n=None):
        n_t = f'<span class="klein">{n} Firmen</span>' if n is not None else ""
        return (f'<div class="sg-feld"><span class="sg-titel">{e(titel)}</span>'
                f'<span class="sg-wert amp {_signal_klasse(w)}"><i></i>{e(_punkte_zeichen(v))}</span>'
                f'<span class="sg-wort">{e(w)}</span>{n_t}</div>')
    ab = sg.get("abdeckung_wert")
    ab_t = f"{zahl(ab * 100, 0)} % des Börsenwerts aller {sg['firmen_gesamt']} Firmen" if ab is not None else ""
    st = ", ".join(f'{e(z["name"])} {e(_punkte_zeichen(z["punkte"]))}' for z in sg.get("staerkste") or [])
    sw = ", ".join(f'{e(z["name"])} {e(_punkte_zeichen(z["punkte"]))}' for z in sg.get("schwaechste") or [])
    return (f'<div class="signal card" id="firmen-signal-inv">{kopf}'
            f'<p class="klein">{sg["mit_punkten"]} geprüfte Firmen ({e(ab_t)}). Skala −2 (sehr schlecht) bis +2 (sehr gut).</p>'
            f'<div class="sg-felder">{feld("Alle geprüften", iv["gesamt"], iv["wort"])}'
            f'{feld("Industrieländer (≈ MSCI World)", iv["industrie"], iv["wort_industrie"], iv["n_industrie"])}'
            f'{feld("Schwellenländer", iv["schwellen"], iv["wort_schwellen"], iv["n_schwellen"])}</div>'
            f'<p class="klein"><b>Am stärksten:</b> {st}. <b>Am schwächsten:</b> {sw}.</p>'
            f'<p class="klein">{e(sg["regel"])} <a href="{FIRMEN_SEITE}">Alle Firmen ›</a></p></div>')


def firmen_signal_zk_html(sg):
    """Karte in der Zukunft: Anteil Firmen mit positivem / negativem Ausblick je Region."""
    kopf = '<h3>🏢 Ausblick der großen Firmen <small>je Region · Bereiche 21 + 22 des Firmen-Radars</small></h3>'
    if not sg:
        return ""
    if not sg.get("genug"):
        return (f'<div class="signal card" id="firmen-signal-zk">{kopf}<p class="leer">Noch zu wenig geprüfte Firmen '
                f'({sg.get("mit_punkten", 0)} von mind. {sg.get("min_firmen")}) – Signal folgt.</p></div>')
    zeilen = []
    for r in sg["zukunft"]["regionen"]:
        mit = r["mit_ausblick"]
        if not mit:
            zeilen.append(f'<div class="sg-reg"><b>{e(r["region"])}</b><span class="nd">keine Daten</span></div>')
            continue
        bp, bn = r["positiv"] / mit * 100, r["negativ"] / mit * 100
        bz = 100 - bp - bn
        ohne = f' · {r["ohne"]} ohne Bewertung' if r["ohne"] else ""
        zeilen.append(
            f'<div class="sg-reg"><b>{e(r["region"])}</b>'
            f'<span class="sg-balken" role="img" aria-label="{r["positiv"]} positiv, {r["neutral"]} neutral, {r["negativ"]} negativ">'
            f'<i class="p" style="width:{bp:.1f}%"></i><i class="z" style="width:{bz:.1f}%"></i><i class="n" style="width:{bn:.1f}%"></i></span>'
            f'<span class="klein">{r["positiv"]} positiv · {r["neutral"]} neutral · {r["negativ"]} negativ'
            f'{ohne} (von {r["firmen"]})</span></div>')
    return (f'<div class="signal card" id="firmen-signal-zk">{kopf}'
            f'<p class="klein">Ausblick-Wert je geprüfter Firma = Mittel aus „Ausblick der Firma“ und „Meinung der Analysten“ '
            f'(−2…+2): über 0 positiv, unter 0 negativ. Firmen sind beim eigenen Ausblick meist optimistisch – '
            f'darum zählt vor allem der Vergleich zwischen den Regionen. Nur Anzeige.</p>{"".join(zeilen)}</div>')


# ---------------------------------------------------------------- Firmen (Firmen-Radar, firmen_seite.py)

FIRMEN_SEITE = "firmen.html"


def firmen_karte_html(fk):
    """4. Ergebnis-Block direkt unter den drei Säulen: was die großen Firmen vorhaben, was sich ändert."""
    import firmen_seite as fs
    kopf = ('<div class="kt-kopf"><span class="icon">🏢</span><div><h3>Firmen</h3>'
            '<p class="klein">Die großen Firmen der Welt – was sie vorhaben und was sich ändert</p></div></div>')
    if not fk or not fk.get("anzahl"):
        return (f'<div class="firmen-karte card" id="firmen-kurz">{kopf}<p class="leer">Firmenliste fehlt – Schritt '
                f'„Firmen-Zahlen“ (python firmen.py) ausführen.</p>'
                f'<a class="mehr" href="{FIRMEN_SEITE}">Zum Firmen-Radar ›</a></div>')
    n = fk["anzahl"]
    if fk["recherchiert"] and fk["interessen"]:
        vorhaben = fs.chips_html(fk["interessen"], FIRMEN_SEITE, fk.get("interessen_wer"))
    else:
        vorhaben = f'<p class="laeuft">Recherche läuft – {fk["recherchiert"]} von {n} Firmen fertig.</p>'
    if fk["neu"]:
        news = fs.news_html(fk["neu"], FIRMEN_SEITE)
    else:
        news = (f'<p class="laeuft">Recherche läuft – {fk["recherchiert"]} von {n} Firmen fertig.</p>'
                '<p class="klein">Sobald die Agenten fertig sind, stehen hier die neuesten Nachrichten, Chefwechsel '
                'und Übernahmen – mit Firma, Datum und Quelle.</p>')
    return (f'<div class="firmen-karte card" id="firmen-kurz">'
            f'<div class="fk-links">{kopf}'
            f'<div class="fk-zahl"><span class="gross">{n}</span><span>Firmen beobachtet · je 23 Bereiche</span></div>'
            f'{fs.region_balken(fk["regionen"])}'
            f'<div class="fk-block">{fs.fortschritt_html(fk)}{fs.urteil_html(fk["urteil"])}</div>'
            f'<h4>Was die großen Firmen gerade vorhaben</h4><p class="klein">Häufigste Interessen · Zahl = so viele Firmen</p>'
            f'{vorhaben}</div>'
            f'<div class="fk-rechts"><h4>Neueste Änderungen</h4>'
            f'<p class="klein">Nachrichten, Chefwechsel, Übernahmen · neueste zuerst</p>{news}</div>'
            f'<div class="fk-fuss"><a class="pille-link" href="{FIRMEN_SEITE}">Alle {n} Firmen ›</a>'
            f'<a class="mehr-link" href="#firmen">Größte, Gewinner, Verlierer ›</a></div></div>')


def _firmen_tabelle(firmen, mit_wert=True):
    import firmen_seite as fs
    zeilen = []
    for i, k in enumerate(firmen, start=1):
        bw = fs.geld_text(k["boersenwert_eur"]) if k.get("boersenwert_eur") is not None else "keine Daten"
        if k.get("kurs_1j") is None:
            kurs = '<span class="leer">keine Daten</span>'
        else:
            ton = "plus" if k["kurs_1j"] > 0 else ("minus" if k["kurs_1j"] < 0 else "")
            kurs = f'<span class="{ton}">{fs.prozent_text(k["kurs_1j"], vorzeichen=True)}</span>'
        wert = f'<td class="num">{e(bw)}</td>' if mit_wert else ""
        zeilen.append(f'<tr><td class="pl">{i}</td><td>{fs.firma_link(k["ticker"], k["name"], FIRMEN_SEITE)}'
                      f'<span class="sub">{e(k.get("land_name") or k.get("land") or "")} · {e(k.get("branche_de") or "")}</span></td>'
                      f'{wert}<td class="num">{kurs}</td></tr>')
    if not zeilen:
        return '<p class="leer">keine Daten</p>'
    kopf = "<th></th><th>Firma</th>" + ('<th class="num">Börsenwert</th>' if mit_wert else "") + '<th class="num">Kurs 1 J.</th>'
    return f'<table class="ftab-klein"><thead><tr>{kopf}</tr></thead><tbody>{"".join(zeilen)}</tbody></table>'


def sektion_firmen(fk):
    if not fk or not fk.get("anzahl"):
        return ('<section class="sektion" id="firmen"><div class="wrap"><h2>🏢 Firmen</h2>'
                '<p class="leer">Firmenliste fehlt – Schritt „Firmen-Zahlen“ (python firmen.py) ausführen.</p></div></section>')
    n = fk["anzahl"]
    u_reg = fk.get("urteil_region") or {}
    if u_reg:
        import firmen_seite as fs
        reihen = "".join(f'<tr><td>{e(r)}</td><td class="num plus">{x["positiv"]}</td><td class="num">{x["neutral"]}</td>'
                         f'<td class="num minus">{x["negativ"]}</td></tr>'
                         for r, x in sorted(u_reg.items(), key=lambda t: (fs.REGIONEN.index(t[0]) if t[0] in fs.REGIONEN else 9)))
        urteil = (f'<table class="ftab-klein"><thead><tr><th>Region</th><th class="num">positiv</th><th class="num">neutral</th>'
                  f'<th class="num">negativ</th></tr></thead><tbody>{reihen}</tbody></table>')
    else:
        urteil = (f'<p class="laeuft">Noch keine geprüfte Firma – Recherche {fk["recherchiert"]} von {n} fertig.</p>'
                  f'<p class="klein">Gezählt wird erst, wenn der Skeptiker eine Firma geprüft hat.</p>')
    return (f'<section class="sektion" id="firmen"><div class="wrap">'
            f'<h2>🏢 Firmen <small>{n} große Firmen der Welt · 23 Bereiche je Firma</small></h2>'
            f'<p class="lead">Zahlen aus Börse und Geschäftsberichten (Bereiche 1–8) und Recherche der Agenten mit Quelle '
            f'und Datum (Bereiche 9–23). Hier die wichtigsten Listen – alle Firmen mit allen Bereichen stehen im Firmen-Radar.</p>'
            f'<div class="firmen-grid">'
            f'<div class="card fg"><h3>Die größten nach Börsenwert</h3><p class="klein">in Euro · Kurs inkl. Dividenden</p>'
            f'{_firmen_tabelle(fk.get("groesste") or [])}</div>'
            f'<div class="card fg"><h3>Gewinner 1 Jahr</h3><p class="klein">Kurs in Euro, inkl. Dividenden</p>'
            f'{_firmen_tabelle(fk.get("gewinner") or [], False)}'
            f'<h3 class="fg-h">Verlierer 1 Jahr</h3>{_firmen_tabelle(fk.get("verlierer") or [], False)}</div>'
            f'<div class="card fg"><h3>Urteil der Agenten</h3><p class="klein">KI-Gesamturteil (Bereich 23), nur geprüfte Firmen</p>'
            f'{urteil}</div></div>'
            f'<p class="fg-fuss"><a class="pille-link" href="{FIRMEN_SEITE}">Zum Firmen-Radar – alle {n} Firmen ›</a></p>'
            f'</div></section>')


# ---------------------------------------------------------------- Kopf, Karten, Quellen

def karten_html(inv, zahl_amp, emp, lq, zk):
    if inv:
        zm, zs = zahl_amp["msci_world"], zahl_amp["sechzig_vierzig"]
        inv_inhalt = (f'<p class="kt-sub">Das empfohlene Paket</p>{paket_balken(emp)}'
                      f'<h4>gegen MSCI World</h4>{zaehl_balken(zm)}<h4>gegen 60/40</h4>{zaehl_balken(zs)}')
    else:
        inv_inhalt = '<p class="leer">Noch keine Daten (Schritt „Investition 23“).</p>'
    if lq and lq.get("laender"):
        r = lq.get("rangliste") or []
        lq_inhalt = (f'<p class="kt-sub">Beste von {len(r)} Ländern · Punkte 0–100</p>'
                     f'{top_liste(lq["laender"], r, "punkte")}{de_zeile(lq["laender"], r, "punkte", "bereiche_mit_daten", 23)}')
    else:
        lq_inhalt = '<p class="leer">Noch keine Daten (Schritt „Lebensqualität 23“).</p>'
    if zk and zk.get("laender"):
        r = zk.get("rangliste") or []
        g = (zk.get("geldanlage") or {}).get("bereiche") or {}
        sim = ""
        mit, schl = g.get("paket_mittel") or {}, g.get("paket_schlecht") or {}
        if mit.get("wert") is not None or schl.get("wert") is not None:
            start = mit.get("startbetrag_eur") or schl.get("startbetrag_eur") or 10000

            def eur(w):
                return f"{zahl(w['wert'] * start, 0)} €" if w.get("wert") is not None else "keine Daten"
            sim = (f'<div class="sim"><p class="klein">Paket in 5 Jahren, aus {zahl(start, 0)} € (Simulation):</p>'
                   f'<div class="sim-z"><span>mittlerer Fall</span><b>{eur(mit)}</b></div>'
                   f'<div class="sim-z"><span>schlechter Fall (5 %)</span><b>{eur(schl)}</b></div></div>')
        zk_inhalt = (f'<p class="kt-sub">Beste von {len(r)} Ländern · Punkte 0–100</p>{top_liste(zk["laender"], r, "zukunft_punkte")}'
                     f'{de_zeile(zk["laender"], r, "zukunft_punkte", "anzahl_mit_daten", 19)}{sim}')
    else:
        zk_inhalt = '<p class="leer">Noch keine Daten (Schritt „Zukunft 23“).</p>'
    karte = ('<a class="saeule card" href="#{id}"><div class="kt-kopf"><span class="icon">{icon}</span><div>'
             '<h3>{titel}</h3><p class="klein">{sub}</p></div></div>{inhalt}<span class="mehr">Alle 23 Bereiche ›</span></a>')
    return ('<div class="saeulen">'
            + karte.format(id="investition", icon="💶", titel="Investition", sub="Paket gegen MSCI World und 60/40",
                           inhalt=inv_inhalt)
            + karte.format(id="lebensqualitaet", icon="😊", titel="Lebensqualität", sub="Wo lebt es sich gut?",
                           inhalt=lq_inhalt)
            + karte.format(id="zukunft", icon="🔭", titel="Zukunft", sub="Länder und Geldanlage in 5 Jahren",
                           inhalt=zk_inhalt)
            + "</div>")


def satz(inv, zahl_amp, lq, zk):
    teile = []
    if inv:
        zm, zs = zahl_amp["msci_world"], zahl_amp["sechzig_vierzig"]
        teile.append(f"Das Paket ist in {zm['besser']} von 23 Bereichen besser als MSCI World und in {zs['besser']} "
                     f"besser als 60/40")
    if lq and lq.get("rangliste"):
        r = lq["rangliste"]
        t = f"beste Lebensqualität: {land_name(lq['laender'], r[0])}"
        if START_LAND in r:
            t += f" (Deutschland Platz {r.index(START_LAND) + 1})"
        teile.append(t)
    if zk and zk.get("rangliste"):
        r = zk["rangliste"]
        t = f"beste Zukunft: {land_name(zk['laender'], r[0])}"
        if START_LAND in r:
            t += f" (Deutschland Platz {r.index(START_LAND) + 1})"
        teile.append(t)
    if not teile:
        return "Noch keine Ergebnisse – bitte einmal start.py ausführen."
    if len(teile) == 1:
        return teile[0][0].upper() + teile[0][1:] + "."
    if inv:
        rest = ", ".join(teile[1:])
        return f"{teile[0]}. {rest[0].upper()}{rest[1:]}."
    return ", ".join(teile)[0].upper() + ", ".join(teile)[1:] + "."


def status_html(inv, lq, zk, emp, heute):
    t = []
    if emp and emp.get("stand"):
        t.append(f"<span>Empfehlung vom <b>{e(datum(emp['stand']))}</b></span>")
    if inv:
        t.append(f"<span>Kurse bis <b>{e(datum((inv.get('rueckblick') or {}).get('kurse_stand')))}</b></span>")
    for name, d in (("Lebensqualität", lq), ("Zukunft", zk)):
        if d:
            off = " (aus dem Speicher)" if d.get("offline") else ""
            t.append(f"<span>{name}: Zahlen vom <b>{e(datum(d.get('datenstand')))}</b>{off}</span>")
    t.append(f"<span>Seite gebaut <b>{e(heute.strftime('%d.%m.%Y'))}</b></span>")
    return f'<div class="status">{"".join(t)}</div>'


def quellen_html(inv, lq, zk):
    spalten = []
    if inv:
        dateien = sorted({(q or {}).get("datei") for b in inv.get("bereiche") or [] for q in (b.get("quelle") or {}).values()
                          if (q or {}).get("datei")})
        li = [f"<li>{e(d)}</li>" for d in dateien]
        i = inv.get("inflation") or {}
        if i.get("seite"):
            li.append(f"<li>Inflation: {link(i['seite'], i.get('quelle') or 'Eurostat HICP')}</li>")
        for b in inv.get("bereiche") or []:
            for t, bs in ((b.get("zusatz") or {}).get("bausteine") or {}).items():
                if isinstance(bs, dict) and bs.get("quelle_url"):
                    li.append(f"<li>Kosten {e(t)}: {link(bs['quelle_url'], 'Anbieter-Seite')}</li>")
        spalten.append(f'<div><h3>💶 Investition</h3><ul class="qliste">{"".join(li)}</ul></div>')
    if lq:
        li = []
        for b in lq.get("bereiche") or []:
            qs = " · ".join(link(q.get("seite"), " ".join(x for x in (q.get("quelle"), q.get("datensatz")) if x))
                            for q in b.get("quellen") or [])
            li.append(f"<li><b>{e(b.get('nr'))} {e(b.get('name'))}:</b> {qs or 'keine Daten'}</li>")
        spalten.append(f'<div><h3>😊 Lebensqualität</h3><ul class="qliste">{"".join(li)}</ul></div>')
    if zk:
        li = []
        for b in zk.get("bereiche") or []:
            links = []
            for land in (zk.get("laender") or {}).values():
                w = (land.get("bereiche") or {}).get(b.get("key")) or {}
                if w.get("link") and (w.get("quelle"), w["link"]) not in links:
                    links.append((w.get("quelle"), w["link"]))
            if links:
                qs = " · ".join(link(u, q or u) for q, u in links)
            else:
                qs = e(", ".join(b.get("quellen_benutzt") or []) or b.get("quelle") or "")
            li.append(f"<li><b>{e(b.get('nr'))} {e(b.get('name'))}:</b> {qs or 'keine Daten'}</li>")
        spalten.append(f'<div><h3>🔭 Zukunft</h3><ul class="qliste">{"".join(li)}</ul></div>')
    return f'<div class="quellen">{"".join(spalten)}</div>'


def hilfe_daten(lq, zk):
    h = {}
    for b in (lq or {}).get("bereiche") or []:
        h[f"lq:{b.get('key')}"] = b.get("hilfe") or b.get("name") or ""
    for b in (zk or {}).get("bereiche") or []:
        t = b.get("hilfe") or b.get("name") or ""
        if b.get("ki_hinweis"):
            t += f" ({b['ki_hinweis']})"
        h[f"zk:{b.get('key')}"] = t
    return h


AKTIV = ' aria-current="page"'
SEITEN = (("start.html", "Ergebnisse"), ("bericht.html", "Dashboard"), ("laender.html", "Länder-Radar"), ("firmen.html", "Firmen-Radar"),
          ("personen.html", "Personen-Radar"), ("familien.html", "Familien-Radar"), ("leben.html", "Leben 1950–2033"), ("laenger.html", "Länger leben"),
          ("../agenten/zentrale.html", "Agenten-Zentrale"), ("../erklaerung.html", "So funktioniert's"))


def menue(aktiv):
    return '<nav class="nav" aria-label="Seiten">' + "".join(
        f'<a href="{d}"{AKTIV if d == aktiv else ""}>{n}</a>' for d, n in SEITEN) + "</nav>"


def baue_seite(inv, lq, zk, emp, heute=None, firmen=None, welt=""):
    """firmen = firmen_seite.kurzfassung(...) oder None (dann Hinweis „Firmenliste fehlt“); welt = fertiger Block aus welt.py."""
    heute = heute or dt.date.today()
    bereiche = invest_bereiche(inv)
    zahl_amp = zaehle(bereiche)
    daten_js = {"start_land": START_LAND, "hilfe": hilfe_daten(lq, zk)}
    # jedes "<" als \u003c: gültiges JSON, und weder "</script" noch "<!--" können den Script-Block beenden
    json_text = json.dumps(daten_js, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    return f"""<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>RisikoWerk · Ergebnisse</title>
<style>{CSS}{forschung.STIL}</style>
</head>
<body>
<header class="kopfleiste"><div class="in">
 <a class="marke" href="start.html">RisikoWerk</a>
 {menue("start.html")}
</div></header>

{welt}
<section class="hero"><div class="wrap">
 <p class="eyebrow">RisikoWerk · Ergebnisse</p>
 {"<h2 class=titel2>" if welt else "<h1>"}Drei Fragen, je 23 Bereiche.{"</h2>" if welt else "</h1>"}
 <p class="satz">{e(satz(inv, zahl_amp, lq, zk))}</p>
 {status_html(inv, lq, zk, emp, heute)}
 <p class="hinweis-pille">Analyse, keine Anlageberatung, keine Garantie</p>
 {karten_html(inv, zahl_amp, emp, lq, zk)}
 {firmen_karte_html(firmen)}
</div></section>

{sektion_investition(inv, bereiche, zahl_amp, (firmen or {}).get("signal"))}
{sektion_lq(lq)}
{sektion_zukunft(zk, (firmen or {}).get("signal"))}
{sektion_firmen(firmen)}

<section class="sektion weiss" id="quellen"><div class="wrap">
 <h2>Quellen <small>jede Zahl mit Quelle, Datensatz und Jahr · fehlt etwas: grau „keine Daten“, nie geschätzt</small></h2>
 {quellen_html(inv, lq, zk)}
 <div class="disclaimer">Analyse, keine Anlageberatung, keine Garantie · Vergangenheit und Prognosen sind kein Versprechen für die Zukunft</div>
</div></section>
<div id="tip" role="tooltip"></div>
<script type="application/json" id="daten">{json_text}</script>
<script>{JS}</script>
</body>
</html>
"""


CSS = r"""
:root{--bg:#f5f5f7;--flaeche:#ffffff;--text:#1d1d1f;--text2:#6e6e73;--linie:#d2d2d7;--blau:#1f5fa8;--blau-hover:#0077ed;
--gruen:#1d8a3a;--rot:#d70015;--orange:#b25000;--zart:#f0f0f2;--gruen-text:#17762f;--link-grau:#0066cc;--grau:#8e8e93;
--schatten:0 2px 12px rgba(0,0,0,.06);
--sans:-apple-system,BlinkMacSystemFont,"SF Pro Display","SF Pro Text","Helvetica Neue","Segoe UI",Arial,sans-serif}
*{box-sizing:border-box}
html{background:var(--bg);scroll-behavior:smooth;scroll-padding-top:64px;-webkit-text-size-adjust:100%}
body{margin:0;color:var(--text);background:var(--bg);font:17px/1.47 var(--sans);min-height:100vh;
-webkit-font-smoothing:antialiased;letter-spacing:-.01em;font-variant-numeric:tabular-nums}
a{color:var(--blau)}
h1,h2,h3,h4{margin:0}
.kopfleiste{position:sticky;top:0;z-index:60;height:52px;background:rgba(251,251,253,.8);
-webkit-backdrop-filter:saturate(180%) blur(20px);backdrop-filter:saturate(180%) blur(20px);border-bottom:1px solid rgba(0,0,0,.08)}
.kopfleiste .in{max-width:1100px;height:100%;margin:0 auto;padding:0 22px;display:flex;align-items:center;gap:20px}
.marke{font-weight:600;font-size:19px;color:var(--text);text-decoration:none;letter-spacing:-.02em;white-space:nowrap}
.nav{margin-left:auto;display:flex;gap:22px;min-width:0;overflow-x:auto;scrollbar-width:none;white-space:nowrap;align-items:center}
.nav::-webkit-scrollbar{display:none}
.nav a{font-size:13px;color:var(--text);text-decoration:none;opacity:.8;transition:opacity .2s,color .2s}
.nav a:hover{opacity:1;color:var(--blau)}
.nav a[aria-current]{opacity:1;font-weight:600}
.nav a.klein-link{font-size:12px;color:var(--text2);opacity:1;padding-left:14px;border-left:1px solid var(--linie)}
.wrap{max-width:1100px;margin:0 auto;padding:0 22px}
.card{background:var(--flaeche);border-radius:18px;box-shadow:var(--schatten)}
.klein{font-size:13px;color:var(--text2);margin:2px 0 0}
.leer{color:var(--text2)}
/* Kopf */
.hero{padding:72px 0 96px;text-align:center}
.eyebrow{font-size:17px;font-weight:600;color:var(--text2);margin:0 0 8px}
.hero h1{font-size:56px;line-height:1.07;font-weight:700;letter-spacing:-.02em}
.satz{font-size:21px;line-height:1.38;color:var(--text);margin:18px auto 0;max-width:820px}
.status{font-size:14px;color:var(--text2);display:flex;flex-wrap:wrap;justify-content:center;gap:4px 22px;margin:18px auto 0;max-width:900px}
.status b{color:var(--text);font-weight:600}
.hinweis-pille{display:inline-block;margin:18px 0 0;padding:6px 16px;border-radius:980px;background:#fff;box-shadow:var(--schatten);
font-size:14px;font-weight:600}
/* drei Säulen-Karten */
.saeulen{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:20px;margin-top:48px;text-align:left}
.saeule{display:flex;flex-direction:column;padding:26px 26px 22px;color:var(--text);text-decoration:none;transition:box-shadow .2s,transform .2s;min-width:0}
.saeule:hover{box-shadow:0 6px 24px rgba(0,0,0,.10);transform:translateY(-2px)}
.kt-kopf{display:flex;gap:14px;align-items:center;margin-bottom:16px}
.kt-kopf .icon{font-size:40px;line-height:1}
.kt-kopf h3{font-size:24px;font-weight:700;letter-spacing:-.02em}
.kt-sub{font-size:14px;color:var(--text2);margin:0 0 10px}
.saeule h4{font-size:14px;font-weight:600;margin:16px 0 6px}
.saeule .mehr{margin-top:auto;padding-top:18px;color:var(--blau);font-size:15px;font-weight:600}
.pbar{display:flex;gap:2px;height:14px;border-radius:4px;overflow:hidden}
.pbar i{display:block;min-width:4px}
.pleg{list-style:none;margin:10px 0 0;padding:0;font-size:14px}
.pleg li{display:grid;grid-template-columns:9px 40px minmax(0,1fr);gap:8px;align-items:baseline;padding:2px 0;line-height:1.35}
.pleg b{white-space:nowrap;text-align:right}
.pleg small{color:var(--text2)}
.dot{display:inline-block;width:9px;height:9px;border-radius:50%;flex:none;transform:translateY(-1px)}
.zbar{display:flex;gap:2px;height:10px;border-radius:4px;overflow:hidden;background:var(--zart)}
.zbar i{display:block;min-width:3px}
.zbar .gut{background:var(--gruen)}.zbar .gleich{background:var(--grau)}.zbar .schlecht{background:var(--rot)}
.zbar .ohne{background:repeating-linear-gradient(45deg,#e8e8ed 0 3px,#d2d2d7 3px 5px)}
.ztext{font-size:13px;color:var(--text2);margin:5px 0 0}
.ztext b{color:var(--text)}
.top{list-style:none;margin:0;padding:0}
.top li{display:grid;grid-template-columns:20px minmax(0,1fr) 72px 40px;gap:8px;align-items:center;padding:4px 0;font-size:15px}
.pl{color:var(--text2);font-size:13px;text-align:right}
.ln{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.pt{text-align:right;font-weight:600}
.pt.klein{font-weight:400;font-size:12px;color:var(--text2);margin:0;white-space:normal;line-height:1.2}
.bar{display:block;height:8px;border-radius:4px;background:var(--zart);overflow:hidden}
.bar i{display:block;height:100%;background:var(--blau);border-radius:0 4px 4px 0}
.bar.leer{background:repeating-linear-gradient(45deg,#e8e8ed 0 3px,#d2d2d7 3px 5px)}
.de-zeile{margin:10px 0 0;padding-top:10px;border-top:1px solid var(--zart);font-size:15px}
.sim{margin-top:14px;padding:12px 14px;border-radius:12px;background:var(--bg)}
.sim .klein{margin:0 0 4px}
.sim-z{display:flex;justify-content:space-between;gap:10px;font-size:15px}
.sim-z b{font-weight:600}
/* Abschnitte */
.sektion{padding:96px 0}
.sektion.weiss{background:#fff}
.sektion h2{font-size:40px;line-height:1.1;font-weight:700;letter-spacing:-.02em}
.sektion h2 small{display:block;font-size:19px;font-weight:400;color:var(--text2);letter-spacing:-.01em;margin-top:8px}
.lead{font-size:19px;line-height:1.42;max-width:760px;margin:18px 0 0;color:var(--text)}
.legende{display:flex;flex-wrap:wrap;gap:6px 18px;align-items:center;font-size:14px;color:var(--text2);margin:22px 0 0}
.legende b{color:var(--text)}
h3.gruppe{font-size:24px;font-weight:700;letter-spacing:-.02em;margin:44px 0 16px}
h3.gruppe small{font-size:15px;font-weight:400;color:var(--text2);margin-left:8px;letter-spacing:0}
.kacheln{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px}
.kacheln.vier{grid-template-columns:repeat(4,minmax(0,1fr))}
.kachel{background:var(--flaeche);border-radius:18px;box-shadow:var(--schatten);padding:20px 22px;min-width:0;display:flex;flex-direction:column}
.weiss .kachel{background:var(--bg);box-shadow:none}
.k-kopf{display:flex;gap:10px;align-items:flex-start}
.nr{flex:none;display:inline-grid;place-items:center;width:24px;height:24px;border-radius:50%;background:var(--zart);color:var(--text2);
font-size:12px;font-weight:600;margin-top:1px}
.k-kopf h4{font-size:17px;font-weight:600;line-height:1.3}
.marke-zm,.marke-fest,.marke-ki,.marke-prog,.marke-alt{display:inline-block;align-self:flex-start;font-size:11px;font-weight:600;
padding:2px 8px;border-radius:980px;margin:8px 0 0;line-height:1.5;letter-spacing:0}
.marke-zm{background:#f2effd;color:#4b49b8}
.marke-fest{background:#e8f3ea;color:var(--gruen-text)}
.marke-ki{background:#fff1e5;color:var(--orange);margin:3px 0 0 6px}
.marke-prog{background:#eaf2fd;color:var(--link-grau);margin:3px 0 0 6px}
.kachel .marke-prog{margin-left:0}
.marke-alt{background:#fdebed;color:var(--rot);margin:3px 0 0 6px}
.k-paket{display:flex;align-items:baseline;gap:8px;flex-wrap:wrap;margin:14px 0 8px}
.k-paket .lbl{font-size:13px;color:var(--text2);font-weight:600}
.k-paket .wert{font-size:34px;font-weight:600;letter-spacing:-.02em;line-height:1.1}
.k-paket .wert.leer{font-size:17px;font-weight:600;color:var(--text2)}
.einheit{font-size:13px;color:var(--text2)}
.k-vgl{list-style:none;margin:0;padding:0;font-size:15px}
.k-vgl li{display:grid;grid-template-columns:84px minmax(0,1fr) auto;gap:8px;align-items:center;padding:5px 0;border-top:1px solid var(--zart)}
.k-vgl .lbl{color:var(--text2);font-size:13px}
.k-vgl .w{font-weight:500}
.k-vgl .w.leer{font-weight:400;font-size:13px;color:var(--text2)}
.amp{display:inline-flex;align-items:center;gap:5px;font-size:13px;font-weight:600;white-space:nowrap}
.amp i{display:inline-block;width:9px;height:9px;border-radius:50%}
.amp.gut{color:var(--gruen-text)}.amp.gut i{background:var(--gruen)}
.amp.gleich{color:var(--text2)}.amp.gleich i{background:var(--grau)}
.amp.schlecht{color:var(--rot)}.amp.schlecht i{background:var(--rot)}
.amp.ohne{color:var(--text2);font-weight:400}
.k-neben{font-size:13px;color:var(--text2);margin:8px 0 0;line-height:1.4}
.k-neben b{color:var(--text);font-weight:600}
.k-quelle{margin-top:auto;padding-top:10px;font-size:13px;color:var(--text2)}
.k-quelle summary{cursor:pointer;color:var(--link-grau);font-weight:500;list-style:none}
.k-quelle summary::-webkit-details-marker{display:none}
.k-quelle summary::after{content:" ›"}
.k-quelle[open] summary::after{content:" ˅"}
.k-quelle ul{margin:8px 0 0;padding-left:16px}
.k-quelle li{margin:3px 0;word-break:break-word}
.k-quelle p{margin:6px 0 0}
.k-quelle a,.qliste a,.z-q a{color:var(--link-grau);text-decoration:none;word-break:break-word}
.k-quelle a:hover,.qliste a:hover,.z-q a:hover{text-decoration:underline}
.formel{padding:24px 28px;margin-top:40px;max-width:900px}
.signal{padding:24px 28px;margin-top:40px;max-width:900px}
.signal h3{font-size:19px;font-weight:600;margin-bottom:6px}.signal h3 small{font-size:13px;font-weight:400;color:var(--text2);margin-left:6px}
.signal .klein{margin-top:8px}
.sg-felder{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin:14px 0 4px}
.sg-feld{display:flex;flex-direction:column;gap:2px;padding:14px 16px;border:1px solid var(--linie);border-radius:14px}
.sg-titel{font-size:13px;color:var(--text2)}.sg-wert{font-size:26px;font-weight:600}.sg-wert i{width:11px;height:11px}
.sg-wort{font-size:15px;font-weight:600}
.sg-reg{display:grid;grid-template-columns:120px minmax(0,1fr);gap:4px 14px;align-items:center;margin-top:12px}
.sg-reg .klein{grid-column:2;margin:0}
.sg-balken{display:flex;height:12px;border-radius:6px;overflow:hidden;background:var(--linie)}
.sg-balken i{display:block;height:100%}.sg-balken .p{background:var(--gruen)}.sg-balken .z{background:#d2d2d7}.sg-balken .n{background:var(--rot)}
@media (max-width:700px){.sg-felder{grid-template-columns:1fr}.sg-reg{grid-template-columns:1fr}.sg-reg .klein{grid-column:1}.signal{padding:20px}}
.weiss .formel{background:var(--bg);box-shadow:none}
.formel h3{font-size:19px;font-weight:600;margin-bottom:6px}
.formel p{font-size:15px;margin:8px 0 0;color:var(--text)}
/* Länder */
.schnell{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:16px;margin-top:32px}
.sa{padding:20px 20px 16px;min-width:0}
.weiss .sa{background:var(--bg);box-shadow:none}
.sa-icon{font-size:26px;line-height:1}
.sa h4{font-size:16px;font-weight:600;line-height:1.3;margin-top:8px}
.sa ol{list-style:none;margin:10px 0 0;padding:0}
.sa li{display:grid;grid-template-columns:16px minmax(0,1fr) auto;gap:8px;font-size:14px;padding:3px 0;align-items:baseline}
.sa .pt small{font-weight:400;color:var(--text2);font-size:11px}
.zweispaltig{display:grid;grid-template-columns:minmax(0,5fr) minmax(0,8fr);gap:20px;margin-top:24px;align-items:start}
.weiss .zweispaltig .card{background:var(--bg);box-shadow:none}
.spalte-rang{padding:22px 18px;position:sticky;top:68px}
.spalte-rang h3,.spalte-detail h3{font-size:21px;font-weight:600}
.rangliste{list-style:none;margin:12px 0 0;padding:0}
.rr button{all:unset;box-sizing:border-box;width:100%;display:grid;grid-template-columns:22px minmax(0,1fr) minmax(40px,90px) 72px;gap:8px;
align-items:center;padding:4px 6px;border-radius:8px;cursor:pointer;font-size:14px}
.rr button:hover,.rr button:focus-visible{background:rgba(31,95,168,.08)}
.rr.aktiv button{background:rgba(31,95,168,.12)}
.rr.de .ln{font-weight:700}
.rr.leer .ln{color:var(--text2)}
.spalte-detail{padding:22px 24px;min-width:0}
.auswahl{display:flex;align-items:center;gap:10px;font-size:15px;font-weight:600;flex-wrap:wrap}
.auswahl select{font:inherit;font-weight:500;padding:7px 34px 7px 14px;border-radius:980px;border:1px solid var(--linie);background:#fff;color:var(--text);
max-width:100%;appearance:none;-webkit-appearance:none;
background-image:linear-gradient(45deg,transparent 50%,var(--text2) 50%),linear-gradient(135deg,var(--text2) 50%,transparent 50%);
background-position:calc(100% - 18px) 55%,calc(100% - 13px) 55%;background-size:5px 5px;background-repeat:no-repeat}
.ld-kopf{margin-top:18px;padding-bottom:12px;border-bottom:1px solid var(--linie)}
.ld-kopf h3{font-size:28px;font-weight:700;letter-spacing:-.02em}
.ld-punkte{display:flex;gap:12px;align-items:baseline;flex-wrap:wrap;font-size:14px;color:var(--text2);margin-top:4px}
.ld-punkte .gross{font-size:40px;font-weight:600;color:var(--text);letter-spacing:-.02em;line-height:1.1}
.ld-punkte b{color:var(--text)}
.zeilen-kopf{display:grid;grid-template-columns:minmax(0,1.5fr) minmax(0,1.1fr) 96px minmax(0,1fr);gap:12px;font-size:12px;color:var(--text2);padding:10px 0 0}
.zgruppe{font-size:15px;font-weight:700;margin:20px 0 4px}
.zeilen{list-style:none;margin:0;padding:0}
.zeile{display:grid;grid-template-columns:minmax(0,1.5fr) minmax(0,1.1fr) 96px minmax(0,1fr);gap:12px;align-items:start;padding:9px 0;
border-top:1px solid var(--zart);font-size:14px}
.z-name{display:flex;gap:8px;align-items:flex-start;line-height:1.35}
.znr{flex:none;font-size:11px;color:var(--text2);width:18px;text-align:right;padding-top:2px}
.z-wert{font-weight:600;line-height:1.3}
.z-wert small{font-weight:400;color:var(--text2);font-size:12px}
.z-wert .jahr{display:block;font-weight:400;font-size:12px;color:var(--text2)}
.z-wert.leer{font-weight:500;color:var(--text2)}
.z-wert.leer small{display:block}
.z-bar{display:grid;grid-template-columns:minmax(0,1fr) 26px;gap:6px;align-items:center;padding-top:5px}
.z-bar b{font-size:13px;text-align:right}
.z-q{font-size:12px;color:var(--text2);line-height:1.35;word-break:break-word}
.geld-block{margin-top:48px}
.geld-block .klein{max-width:820px}
.geld-block .kacheln{margin-top:16px}
.geld .k-paket .wert{font-size:28px}
.quelle-klein{word-break:break-word;margin-top:auto;padding-top:8px}
/* Quellen */
.quellen{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:28px;margin-top:28px}
.quellen h3{font-size:19px;font-weight:600}
.qliste{margin:10px 0 0;padding-left:18px;font-size:13px;color:var(--text2)}
.qliste li{margin-bottom:6px;word-break:break-word}
.qliste b{color:var(--text);font-weight:600}
.disclaimer{margin-top:56px;padding:18px 24px;background:#fff;box-shadow:var(--schatten);border-radius:18px;color:var(--text);font-size:15px;font-weight:600;text-align:center}
.q{display:inline-grid;place-items:center;width:17px;height:17px;border-radius:50%;border:1px solid currentColor;color:var(--blau);background:none;padding:0;
font:600 11px/1 var(--sans);cursor:help;margin-left:6px;vertical-align:1px;letter-spacing:0;flex:none;transition:background .2s,color .2s}
.q:hover,.q:focus{background:var(--blau);border-color:var(--blau);color:#fff;outline:none}
#tip{position:fixed;z-index:100;pointer-events:none;opacity:0;white-space:pre-line;left:0;top:0;background:rgba(255,255,255,.97);
border-radius:12px;box-shadow:0 4px 24px rgba(0,0,0,.14);color:var(--text);font:13px/1.45 var(--sans);padding:10px 12px;max-width:320px;transition:opacity .15s}
/* Firmen-Block (erste Seite + Firmen-Radar) */
/* Regionen-Balken, Fortschritt, Urteil, Chips, Nachrichten (auch auf der ersten Seite) */
.rbar{display:flex;gap:2px;height:12px;border-radius:4px;overflow:hidden;margin-top:14px}
.rbar i{display:block;min-width:4px}
.rleg{list-style:none;margin:10px 0 0;padding:0;display:flex;flex-wrap:wrap;gap:4px 16px;font-size:14px}
.rleg li{display:flex;align-items:center;gap:6px}
.rleg b{font-weight:600}
.fbar{display:flex;height:10px;border-radius:5px;overflow:hidden;background:var(--zart);margin-top:4px}
.fbar i{display:block;height:100%}.fbar .g{background:var(--gruen)}.fbar .r{background:#86b7ef}
.urteil{display:flex;flex-wrap:wrap;gap:6px 18px;margin-top:16px;font-size:15px}
.urteil b{font-size:28px;font-weight:600;margin-right:4px;letter-spacing:-.02em}
.u-plus{color:var(--gruen-text)}.u-minus{color:var(--rot)}.u-null{color:var(--text2)}
.u-null b{color:var(--text)}
.chips{list-style:none;margin:14px 0 0;padding:0;display:flex;flex-wrap:wrap;gap:8px}
.chip{display:inline-flex;align-items:center;gap:8px;padding:6px 12px;border-radius:980px;background:var(--bg);color:var(--text);
font-size:14px;font-weight:500;text-decoration:none;transition:background .2s}
a.chip:hover{background:#e6effa;color:var(--blau)}
.chip b{font-size:12px;font-weight:600;color:var(--text2);background:#fff;border-radius:980px;padding:0 7px;line-height:1.6}
.weiss .chip,.card .chip{background:var(--bg)}
.newsliste{list-style:none;margin:12px 0 0;padding:0}
.news{padding:10px 0;border-top:1px solid var(--zart)}
.news:first-child{border-top:0}
.news-kopf{display:flex;flex-wrap:wrap;gap:4px 10px;align-items:baseline;font-size:14px}
.news-firma{font-weight:600;color:var(--text);text-decoration:none}
.news-firma:hover{color:var(--blau)}
.news-art{font-size:12px;color:var(--text2)}
.news time{margin-left:auto;font-size:12px;color:var(--text2)}
.news p{margin:3px 0 0;font-size:14px;line-height:1.42}
.news .news-q{font-size:12px;color:var(--text2)}
.news-q a{color:var(--link-grau);text-decoration:none}
.st{display:inline-block;font-size:11px;font-weight:600;padding:2px 8px;border-radius:980px;line-height:1.5;white-space:nowrap;letter-spacing:0}
.st-ok{background:#e8f3ea;color:var(--gruen-text)}
.st-offen{background:#fff1e5;color:var(--orange)}
.st-fehlt{background:var(--zart);color:var(--text2)}
.bw{display:inline-block;font-size:12px;font-weight:600;padding:2px 9px;border-radius:980px;white-space:nowrap;line-height:1.5}
.bw0{background:var(--rot);color:#fff}.bw1{background:#fdebed;color:var(--rot)}.bw2{background:var(--zart);color:var(--text)}
.bw3{background:#e8f3ea;color:var(--gruen-text)}.bw4{background:var(--gruen-text);color:#fff}.bwn{background:#fff;color:var(--text2);border:1px solid var(--linie)}
.laeuft{margin:14px 0 0;padding:12px 16px;border-radius:12px;background:var(--bg);font-weight:600}
.plus{color:var(--gruen-text)}.minus{color:var(--rot)}
.firmen-karte{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.15fr);gap:8px 36px;margin-top:20px;padding:26px 28px 22px;
text-align:left;color:var(--text)}
.firmen-karte>.kt-kopf,.firmen-karte>.leer{grid-column:1/-1}
.fk-links,.fk-rechts{min-width:0}
.fk-links .kt-kopf{margin-bottom:10px}
.fk-zahl{display:flex;align-items:baseline;gap:10px;flex-wrap:wrap;font-size:15px;color:var(--text2)}
.fk-zahl .gross{font-size:48px;font-weight:600;color:var(--text);letter-spacing:-.02em;line-height:1.05}
.fk-block{margin-top:16px;padding-top:14px;border-top:1px solid var(--zart)}
.firmen-karte h4{font-size:17px;font-weight:600;margin:18px 0 0}
.fk-rechts h4{margin-top:4px}
.fk-rechts{padding-left:28px;border-left:1px solid var(--zart)}
.fk-fuss{grid-column:1/-1;display:flex;flex-wrap:wrap;gap:10px 22px;align-items:center;margin-top:14px;padding-top:16px;border-top:1px solid var(--zart)}
.pille-link{display:inline-block;padding:9px 20px;border-radius:980px;background:var(--blau);color:#fff;font-size:15px;font-weight:600;text-decoration:none;transition:background .2s}
.pille-link:hover{background:var(--blau-hover)}
.mehr-link{color:var(--blau);font-size:15px;font-weight:600;text-decoration:none}
.firmen-karte>.mehr{color:var(--blau);font-weight:600;text-decoration:none}
.firmen-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:20px;margin-top:28px;align-items:start}
.fg{padding:22px 22px 18px;min-width:0}
.fg h3{font-size:19px;font-weight:600}
.fg-h{margin-top:22px!important}
.fg-fuss{margin:28px 0 0}
.ftab-klein{width:100%;border-collapse:collapse;font-size:14px;margin-top:10px}
.ftab-klein th{font-size:12px;font-weight:600;color:var(--text2);text-align:left;padding:4px 6px;border-bottom:1px solid var(--linie)}
.ftab-klein td{padding:6px;border-top:1px solid var(--zart);vertical-align:top}
.ftab-klein tbody tr:first-child td{border-top:0}
.ftab-klein .num{text-align:right;white-space:nowrap}
.ftab-klein td.pl{width:18px;padding-left:0}
.ftab-klein a{color:var(--text);font-weight:600;text-decoration:none}
.ftab-klein a:hover{color:var(--blau)}
.ftab-klein .sub{display:block;font-size:12px;color:var(--text2)}
@media (max-width:1000px){.saeulen{grid-template-columns:1fr;max-width:560px;margin-left:auto;margin-right:auto}
.kacheln{grid-template-columns:repeat(2,minmax(0,1fr))}.kacheln.vier{grid-template-columns:repeat(2,minmax(0,1fr))}
.schnell{grid-template-columns:repeat(2,minmax(0,1fr))}.zweispaltig{grid-template-columns:1fr}.spalte-rang{position:static}
.quellen{grid-template-columns:1fr}
.firmen-karte{grid-template-columns:1fr;max-width:560px;margin-left:auto;margin-right:auto}.fk-rechts{padding-left:0;border-left:0;border-top:1px solid var(--zart);padding-top:12px}
.firmen-grid{grid-template-columns:1fr;max-width:560px}}
@media (max-width:640px){body{font-size:16px}.kopfleiste .in{padding:0 14px;gap:14px}.marke{font-size:17px}.nav{gap:16px}.nav a{font-size:12px}
.nav a.klein-link{font-size:11px;padding-left:10px}
.nav{padding-right:24px;-webkit-mask-image:linear-gradient(90deg,#000 calc(100% - 28px),transparent);mask-image:linear-gradient(90deg,#000 calc(100% - 28px),transparent)}
.wrap{padding:0 16px}.hero{padding:44px 0 56px}.hero h1{font-size:34px}.satz{font-size:17px}.status{font-size:13px;gap:2px 14px}
.saeulen{margin-top:32px;gap:14px}.saeule{padding:22px 20px 18px}
.sektion{padding:56px 0}.sektion h2{font-size:28px}.sektion h2 small{font-size:16px}.lead{font-size:17px}
h3.gruppe{font-size:21px;margin:36px 0 12px}h3.gruppe small{display:block;margin:4px 0 0}
.kacheln,.kacheln.vier,.schnell{grid-template-columns:1fr}.kachel{padding:18px}
.spalte-rang{padding:18px 12px}.spalte-detail{padding:18px 16px}
.zeilen-kopf{display:none}
.zeile{grid-template-columns:minmax(0,1fr) 110px;gap:4px 10px}
.z-name{grid-column:1/-1}.z-wert{padding-left:26px}.z-q{grid-column:1/-1;padding-left:26px}
.formel{padding:20px}.disclaimer{margin-top:40px}
.firmen-karte{padding:22px 20px 18px}.news time{margin-left:0}}
"""

JS = r"""
(function(){
  var D = JSON.parse(document.getElementById('daten').textContent || '{}');
  var H = D.hilfe || {};
  var tipEl = document.getElementById('tip'), offen = null;
  function text(el){ return el.getAttribute('data-tip') || H[el.getAttribute('data-k')] || ''; }
  function zeige(el){
    var t = text(el); if(!t){ return; }
    tipEl.textContent = t; tipEl.style.opacity = '1';
    var r = el.getBoundingClientRect(), w = tipEl.offsetWidth, h = tipEl.offsetHeight;
    var x = Math.min(Math.max(8, r.left + r.width / 2 - w / 2), window.innerWidth - w - 8);
    var y = r.bottom + 8; if(y + h > window.innerHeight - 8){ y = r.top - h - 8; }
    tipEl.style.left = x + 'px'; tipEl.style.top = Math.max(8, y) + 'px'; offen = el;
  }
  function weg(){ tipEl.style.opacity = '0'; offen = null; }
  document.addEventListener('mouseover', function(ev){ var q = ev.target.closest && ev.target.closest('.q'); if(q){ zeige(q); } });
  document.addEventListener('mouseout', function(ev){ var q = ev.target.closest && ev.target.closest('.q'); if(q){ weg(); } });
  document.addEventListener('focusin', function(ev){ if(ev.target.classList && ev.target.classList.contains('q')){ zeige(ev.target); } });
  document.addEventListener('focusout', function(ev){ if(ev.target.classList && ev.target.classList.contains('q')){ weg(); } });
  window.addEventListener('scroll', weg, {passive:true});
  document.querySelectorAll('a[href^="http"]').forEach(function(a){ a.target = '_blank'; a.rel = 'noopener'; });

  function waehle(gruppe, iso){
    var box = document.querySelector('.details[data-gruppe="' + gruppe + '"]'); if(!box){ return; }
    box.querySelectorAll('.land-detail').forEach(function(d){ d.hidden = d.getAttribute('data-land') !== iso; });
    document.querySelectorAll('.rr button[data-ziel="' + gruppe + '"]').forEach(function(b){
      b.parentNode.classList.toggle('aktiv', b.getAttribute('data-land') === iso); });
    var sel = document.querySelector('select[data-ziel="' + gruppe + '"]'); if(sel && sel.value !== iso){ sel.value = iso; }
  }
  document.querySelectorAll('select[data-ziel]').forEach(function(sel){
    sel.addEventListener('change', function(){ waehle(sel.getAttribute('data-ziel'), sel.value); });
    waehle(sel.getAttribute('data-ziel'), sel.value);
  });
  document.addEventListener('click', function(ev){
    var q = ev.target.closest && ev.target.closest('.q');
    if(q){ ev.preventDefault(); ev.stopPropagation(); if(offen === q){ weg(); } else { zeige(q); } return; }
    var b = ev.target.closest && ev.target.closest('.rr button');
    if(b){ var g = b.getAttribute('data-ziel'); waehle(g, b.getAttribute('data-land'));
      var ziel = document.getElementById(g + '-detail');
      if(ziel && window.matchMedia('(max-width:1000px)').matches){ ziel.scrollIntoView({behavior:'smooth', block:'start'}); } }
  });
})();
"""


# ---------------------------------------------------------------- Hauptprogramm

def lade_firmen():
    """Zusammenfassung des Firmen-Radars (firmen/*.json, recherche/firmen/*.json) – Fehler stoppen die Seite nie."""
    try:
        import firmen_seite
        return firmen_seite.kurzfassung(firmen_seite.lade())
    except Exception as ex:                      # noqa: BLE001 – die erste Seite soll immer entstehen
        print(f"   !   Firmen-Radar nicht lesbar ({type(ex).__name__}: {ex}) – Block zeigt „Firmenliste fehlt“")
        return None


def lade_welt():
    """Welt-Grafik über alle Abteilungen (welt.py) – Fehler stoppen die Seite nie."""
    try:
        import welt
        return welt.sektion_html(welt.lade())
    except Exception as ex:                      # noqa: BLE001 – die erste Seite soll immer entstehen
        print(f"   !   Welt-Grafik fehlt ({type(ex).__name__}: {ex})")
        return ""


def lade_leben():
    """Blöcke „Wie leben wir?“ (leben.py) und „Wie lange leben wir?“ (laenger.py) – Fehler stoppen die Seite nie."""
    aus = ""
    for name in ("leben", "laenger"):
        try:
            m = importlib.import_module(name)
            aus += m.sektion_html(m.lade())
        except Exception as ex:                  # noqa: BLE001 – die erste Seite soll immer entstehen
            print(f"   !   Block {name} fehlt ({type(ex).__name__}: {ex})")
    return aus


def main(argv=None):
    """Baut ausgabe/start.html aus den gespeicherten Ergebnissen (kein Internet, keine Rechnung)."""
    inv, lq, zk, emp = lade(INVEST_DATEI), lade(LQ_DATEI), lade(ZUKUNFT_DATEI), lade(EMP_DATEI)
    print("Ergebnisse – erste Seite (Investition · Lebensqualität · Zukunft)")
    for name, d in (("ausgabe/investition23.json", inv), ("laender/lq23.json", lq), ("laender/zukunft.json", zk),
                    ("ausgabe/empfehlung.json", emp)):
        if not d:
            print(f"   !   {name} fehlt – diese Säule zeigt „noch keine Daten“")
    firmen = lade_firmen()
    seite = baue_seite(inv, lq, zk, emp, firmen=firmen, welt=lade_welt() + lade_leben())
    os.makedirs(os.path.dirname(DATEI), exist_ok=True)
    tmp = DATEI + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(seite)
    os.replace(tmp, DATEI)
    z = zaehle(invest_bereiche(inv))
    if inv:
        print("   Investition gegen MSCI World: " + ", ".join(f"{k} {v}" for k, v in z["msci_world"].items()))
        print("   Investition gegen 60/40:      " + ", ".join(f"{k} {v}" for k, v in z["sechzig_vierzig"].items()))
    if lq and lq.get("rangliste"):
        print(f"   Lebensqualität: {len(lq['rangliste'])} Länder mit Wert, vorn {', '.join(lq['rangliste'][:3])}")
    if zk and zk.get("rangliste"):
        print(f"   Zukunft: {len(zk['rangliste'])} Länder mit Wert, vorn {', '.join(zk['rangliste'][:3])}")
    if firmen and firmen.get("anzahl"):
        print(f"   Firmen: {firmen['anzahl']} beobachtet, Recherche {firmen['recherchiert']} (geprüft {firmen['geprueft']})")
    print(f"   fertig: ausgabe/start.html ({len(seite) // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
