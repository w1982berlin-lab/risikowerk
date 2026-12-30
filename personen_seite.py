# -*- coding: utf-8 -*-
"""Personen-Radar: Wo investieren bekannte Menschen, und welche Ziele haben sie?
    python personen_seite.py   -> ausgabe/personen.html (offline, aus personen/liste.json + recherche/personen/*.json)
Regeln und Schema: docs/personen_radar.md. Hier wird nur gezählt und gezeigt, nichts geschätzt."""
import collections
import datetime as dt
import html
import json
import os
import re
import time

import daten
import ergebnis as eg
import firmen_plan as fp
import forschung
import firmen_seite as fs

ORDNER = os.path.dirname(os.path.abspath(__file__))
LISTE = os.path.join(ORDNER, "personen", "liste.json")
RECHERCHE = os.path.join(ORDNER, "recherche", "personen")
DATEI = os.path.join(daten.AUSGABE, "personen.html")
BEREICH = {"technik": "Technik", "ki": "Künstliche Intelligenz", "finanzen": "Finanzen", "gesundheit": "Gesundheit",
           "energie": "Energie", "klima": "Klima", "konsum": "Konsum", "luxus": "Luxus", "immobilien": "Immobilien",
           "medien": "Medien", "sport": "Sport", "industrie": "Industrie", "raumfahrt": "Raumfahrt", "krypto": "Krypto",
           "rohstoffe": "Rohstoffe", "verkehr": "Verkehr", "bildung": "Bildung", "sonstiges": "Sonstiges"}
ART = {"aktie": "Aktie", "firma": "Firma", "startup": "Startup", "immobilie": "Immobilie", "fonds": "Fonds",
       "krypto": "Krypto", "spende": "Spende", "sonstiges": "Sonstiges"}
AKTION = {"neu": "neu", "aufgestockt": "aufgestockt", "reduziert": "reduziert", "verkauft": "verkauft",
          "gehalten": "gehalten", "unklar": "–"}
KAUF, VERKAUF = ("neu", "aufgestockt"), ("reduziert", "verkauft")

# Gemeinsame Themen: (Name, Themen der Firmen aus firmen_seite.THEMEN, Bereiche der Personen)
GEMEINSAM = (
    ("KI + Technik", {"KI", "Rechenzentren + Cloud", "Chips + Speicher", "Geräte + Smartphones", "Cybersicherheit"}, {"technik", "ki"}),
    ("Gesundheit", {"Gesundheit + Medikamente"}, {"gesundheit"}),
    ("Energie + Klima", {"Öl + Gas", "Strom + erneuerbare Energie"}, {"energie", "klima"}),
    ("Finanzen", {"Banken + Zahlungen"}, {"finanzen", "krypto"}),
    ("Industrie + Rohstoffe", {"Fabriken + Produktion"}, {"industrie", "rohstoffe"}),
    ("Verkehr + E-Autos", {"Elektroautos + Mobilität"}, {"verkehr"}),
    ("Raumfahrt + Rüstung", {"Rüstung + Raumfahrt"}, {"raumfahrt"}),
    ("Konsum + Handel", {"Online-Handel + Werbung"}, {"konsum", "luxus"}),
    ("Medien + Sport", {"Spiele + Unterhaltung"}, {"medien", "sport"}),
)
MIN_PERSONEN = 20
# Wörter der Seite; familien_seite.py nutzt dieselben Funktionen mit eigenen Wörtern.
WORTE = {"radar": "Personen-Radar", "datei": "personen.html", "titel": "Wo bekannte Menschen investieren.", "ein": "Person", "viele": "Personen",
         "menschen": "Menschen", "denkt": "So denkt die Person", "selbst": "nicht die Person selbst", "jede": "Jede Person genau", "farbe": forschung.MENSCHEN}
GEGEN = re.compile(r"wette gegen|verkaufs-?option|\bputs?\b|leerverkauf", re.IGNORECASE)   # im NAMEN der Zeile
GLEICH = {"GOOGL": "GOOG", "BRK.A": "BRK.B", "BRK-A": "BRK.B", "BRK-B": "BRK.B"}         # zwei Aktien-Arten, eine Firma


def dafuer(z):
    """True = heute wirklich investiert: nicht verkauft und keine Wette auf fallende Kurse."""
    return z["aktion"] != "verkauft" and not z["gegen"]


def e(x):
    return html.escape("" if x is None else str(x), quote=True)


def pruefe(roh):
    """Nur Zeilen mit gültiger Quelle und festen Werten; der Rest zählt als verworfen."""
    if not isinstance(roh, dict):
        return None
    aus = {k: fp._txt(roh.get(k), 260) for k in ("rolle", "firma")}
    aus.update(land=fp._txt(roh.get("land"), 2).upper(), stand=fp._iso(roh.get("stand")), investitionen=[], ziele=[],
               strategie=None, verworfen=0)

    def zeilen(k):
        return roh.get(k) if isinstance(roh.get(k), list) else []
    for z in zeilen("investitionen"):
        q = fp._quelle(z.get("quelle")) if isinstance(z, dict) else None
        if not q or not fp._txt(z.get("name")) or z.get("bereich") not in BEREICH or z.get("art") not in ART:
            aus["verworfen"] += 1
            continue
        betrag, waehrung = fp._int(z.get("betrag"), 1), fp._waehrung(z.get("waehrung"))
        ant = z.get("anteil_prozent")
        ant = ant if isinstance(ant, (int, float)) and not isinstance(ant, bool) and 0 < ant <= 100 else None
        aus["investitionen"].append({
            "name": fp._txt(z["name"], 90), "ticker": fp._txt(z.get("ticker"), 15), "bereich": z["bereich"], "art": z["art"],
            "land": fp._txt(z.get("land"), 2).upper(), "ueber": fp._txt(z.get("ueber"), 90),
            "betrag": betrag if waehrung else None, "waehrung": waehrung if betrag else None, "anteil": ant,
            "stichtag": fp._iso(z.get("stichtag")), "aktion": z.get("aktion") if z.get("aktion") in AKTION else "unklar",
            "gegen": bool(GEGEN.search(z["name"])), "text": fp._txt(z.get("text"), 320), "quelle": q})
    for z in zeilen("ziele"):
        q = fp._quelle(z.get("quelle")) if isinstance(z, dict) else None
        if not q or not fp._txt(z.get("was")) or z.get("bereich") not in BEREICH:
            aus["verworfen"] += 1
            continue
        aus["ziele"].append({"was": fp._txt(z["was"], 320), "bereich": z["bereich"],
                             "jahr": fp._int(z.get("jahr"), 2025, 2100), "quelle": q})
    s = roh.get("strategie")
    if isinstance(s, dict) and fp._quelle(s.get("quelle")) and fp._txt(s.get("text")):
        aus["strategie"] = {"text": fp._txt(s["text"], 420), "quelle": fp._quelle(s["quelle"])}
    aus["geprueft"] = (roh.get("skeptiker") or {}).get("geprueft") is True
    return aus


def lade(liste_pfad=LISTE, ordner=RECHERCHE):
    with open(liste_pfad, encoding="utf-8") as f:
        liste = json.load(f)
    personen = []
    for p in liste.get("personen") or liste["familien"]:
        rec, pfad = None, os.path.join(ordner, p["id"] + ".json")
        if os.path.exists(pfad):
            try:
                with open(pfad, encoding="utf-8") as f:
                    rec = pruefe(json.load(f))
            except (OSError, ValueError):
                rec = None                      # wird gerade geschrieben oder ist kaputt -> „Recherche läuft“
        personen.append({**p, "rec": rec})
    return liste["gruppen"], personen


def zusammen(personen):
    """Zählt PERSONEN, nicht Geld: Beträge haben verschiedene Stichtage und dürfen nicht addiert werden."""
    ber, ziel, land, wer = (collections.defaultdict(set) for _ in range(4))
    kauf, verkauf = collections.Counter(), collections.Counter()
    namen = {}
    for p in personen:
        r = p["rec"]
        if not r:
            continue
        for z in r["investitionen"]:
            if z["gegen"]:
                continue
            if z["aktion"] in KAUF:
                kauf[z["bereich"]] += 1
            elif z["aktion"] in VERKAUF:
                verkauf[z["bereich"]] += 1
            if not dafuer(z):
                continue
            ber[z["bereich"]].add(p["name"])
            if z["land"]:
                land[z["land"]].add(p["name"])
            if z["art"] == "spende":
                continue                        # Spenden sind keine gemeinsame Firma
            k = GLEICH.get(z["ticker"].upper(), z["ticker"].upper()) or z["name"].lower()
            wer[k].add(p["name"])
            namen.setdefault(k, z["name"])
        for z in r["ziele"]:
            ziel[z["bereich"]].add(p["name"])

    def sortiert(d):
        return sorted(((k, sorted(v)) for k, v in d.items()), key=lambda x: (-len(x[1]), x[0]))
    return {"bereiche": sortiert(ber), "ziele": sortiert(ziel), "laender": sortiert(land), "kauf": kauf, "verkauf": verkauf,
            "gemeinsam": [(namen[k], v) for k, v in sortiert(wer) if len(v) > 1]}


def interessen(personen, firmen):
    """Interessen-Punkte je Thema = Mittel aus Anteil der Personen und Anteil der Firmen (0–100, beide gleich viel wert).
    Person zählt, wenn sie dort investiert ist (nicht verkauft) oder ein Ziel hat; Firma, wenn sie das Thema als Interesse nennt.
    firmen = [Liste der Interessen je Firma]. Zu wenig Personen -> leere Liste."""
    da = [p["rec"] for p in personen if p["rec"]]
    themen = [set(fs.themen_von(i)) for i in firmen if i]
    if len(da) < MIN_PERSONEN or not themen:
        return []
    je_person = [{z["bereich"] for z in r["investitionen"] if dafuer(z)} | {z["bereich"] for z in r["ziele"]} for r in da]
    aus = []
    for name, f_themen, p_bereiche in GEMEINSAM:
        p = 100 * sum(bool(b & p_bereiche) for b in je_person) / len(da)
        f = 100 * sum(bool(t & f_themen) for t in themen) / len(themen)
        aus.append({"name": name, "personen": p, "firmen": f, "punkte": (p + f) / 2})
    return sorted(aus, key=lambda x: (-x["punkte"], x["name"]))


def lade_firmen(ordner=None):
    ordner = ordner or os.path.join(ORDNER, "recherche", "firmen")
    aus = []
    for n in sorted(os.listdir(ordner)) if os.path.isdir(ordner) else []:
        try:
            with open(os.path.join(ordner, n), encoding="utf-8") as f:
                i = json.load(f).get("interessen")
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(i, list):
            aus.append([x for x in i if isinstance(x, str)])
    return aus


def grafik_interessen(liste, w=WORTE):
    if not liste:
        return f'<p class="leer">Wird berechnet, sobald mindestens {MIN_PERSONEN} {w["viele"]} recherchiert sind.</p>'
    return (forschung.rangliste([(x["name"], [x["personen"], x["firmen"]], x["punkte"]) for x in liste],
                                [(w["menschen"], w["farbe"]), ("Firmen", forschung.FIRMEN)])
            + f'<p class="klein">Große Zahl = Mitte zwischen {w["menschen"]} und Firmen, gerundet. Viel Interesse heißt nicht, dass es sich lohnt.</p>')


def betrag_text(z):
    if z["betrag"] is None:
        return ""
    b = z["betrag"]
    for grenze, wort in ((10**12, "Bio."), (10**9, "Mrd."), (10**6, "Mio.")):
        if b >= grenze:
            return f"{b / grenze:.1f} {wort} {z['waehrung']}".replace(".", ",", 1).replace(",0 ", " ")
    return f"{b:,} {z['waehrung']}".replace(",", ".")


def datum(s):
    return dt.date.fromisoformat(s).strftime("%d.%m.%Y") if s else ""


def quelle(q):
    return (f'<a class="pq" href="{e(q["url"])}" target="_blank" rel="noopener" title="{e(q["titel"])}">Quelle</a>'
            + (f' <span class="klein">{e(datum(q["datum"]))}</span>' if q["datum"] else ""))


def aktion(a):
    k = "gut" if a in KAUF else "schlecht" if a in VERKAUF else "neutral"
    zeichen = "▲ " if a in KAUF else "▼ " if a in VERKAUF else ""
    return f'<span class="pa {k}">{zeichen}{e(AKTION[a])}</span>'


def vermoegen_text(p):
    """Schätzung aus familien/liste.json, z. B. „90–100 Mrd. $“; ohne Angabe leer."""
    v = p.get("vermoegen_mrd_usd")
    return "–".join(f"{x:g}".replace(".", ",") for x in v) + " Mrd. $" if v else ""


def vermoegen(p):
    t = vermoegen_text(p)
    return f'<br><span class="klein">ca. {e(t)}</span>' if t else ""


def uebersicht(gruppen, personen, w=WORTE):
    teile = []
    for g, titel in gruppen.items():
        zeilen = []
        for p in (p for p in personen if p["gruppe"] == g):
            r = p["rec"]
            if not r:
                zeilen.append(f'<tr><th>{e(p["name"])}{vermoegen(p)}</th><td colspan="4" class="leer">Recherche läuft</td></tr>')
                continue
            aktiv = [z for z in r["investitionen"] if dafuer(z)]
            bereiche = collections.Counter(z["bereich"] for z in aktiv).most_common(3)
            zeilen.append(
                f'<tr><th><a href="#{e(p["id"])}">{e(p["name"])}</a>{vermoegen(p)}</th><td>{e(r["rolle"])}</td>'
                f'<td>{e(", ".join(BEREICH[b] for b, _ in bereiche)) or "–"}</td>'
                f'<td>{e(", ".join(z["name"] for z in aktiv[:3])) or "–"}</td>'
                f'<td>{e(r["ziele"][0]["was"]) if r["ziele"] else "–"}</td></tr>')
        teile.append(f'<h3>{e(titel)}</h3><div class="tabelle-box"><table class="ptab"><thead><tr><th>{w["ein"]}</th><th>Wer ist das?</th>'
                     f'<th>Bereiche</th><th>Investiert zum Beispiel in</th><th>Wichtigstes Ziel</th></tr></thead>'
                     f'<tbody>{"".join(zeilen)}</tbody></table></div>')
    return "".join(teile)


def person_html(p, w=WORTE):
    r = p["rec"]
    inv = "".join(
        f'<tr><th>{e(z["name"])}</th><td>{e(BEREICH[z["bereich"]])}</td><td>{e(ART[z["art"]])}</td><td>{e(z["ueber"]) or "–"}</td>'
        f'<td class="num">{e(betrag_text(z)) or "–"}{("<br>" + e(f"{z["anteil"]:g} %".replace(".", ","))) if z["anteil"] else ""}</td>'
        f'<td>{e(datum(z["stichtag"])) or "–"}</td><td>{aktion(z["aktion"]) if not z["gegen"] else "Wette auf fallende Kurse"}</td><td>{e(z["text"])} {quelle(z["quelle"])}</td></tr>'
        for z in r["investitionen"])
    ziele = "".join(f'<tr><th>{z["jahr"] or "ohne Jahr"}</th><td>{e(BEREICH[z["bereich"]])}</td><td>{e(z["was"])} {quelle(z["quelle"])}</td></tr>'
                    for z in sorted(r["ziele"], key=lambda z: z["jahr"] or 9999))
    s = r["strategie"]
    return (f'<details class="card pers" id="{e(p["id"])}"><summary><b>{e(p["name"])}</b> <span class="klein">{e(r["rolle"])} · '
            f'{len(r["investitionen"])} Investitionen · {len(r["ziele"])} Ziele · {"geprüft" if r["geprueft"] else "noch nicht geprüft"}</span></summary>'
            + (f'<p><b>{w["denkt"]}:</b> {e(s["text"])} {quelle(s["quelle"])}</p>' if s else "")
            + '<h4>Wo investiert</h4>'
            + (f'<div class="tabelle-box"><table class="ptab"><thead><tr><th>Name</th><th>Bereich</th><th>Art</th><th>Über</th><th>Betrag / Anteil</th>'
               f'<th>Stand</th><th>Zuletzt</th><th>Einfach gesagt</th></tr></thead><tbody>{inv}</tbody></table></div>' if inv else '<p class="leer">Nichts Belegtes gefunden.</p>')
            + '<h4>Welche Ziele</h4>'
            + (f'<div class="tabelle-box"><table class="ptab"><thead><tr><th>Bis</th><th>Bereich</th><th>Ziel</th></tr></thead><tbody>{ziele}</tbody></table></div>'
               if ziele else '<p class="leer">Kein öffentliches Ziel belegt.</p>') + "</details>")


def _balken(paare, name, einheit, n=12):
    zeilen = [(name(k), len(v), f"{name(k)}: {len(v)} {einheit} – {', '.join(v)}") for k, v in paare[:n]]
    return fp._hbalken(zeilen, lambda w: f"{w}") or '<p class="leer">Noch keine Daten.</p>'


def grafik_kauf(z):
    alle = sorted(set(z["kauf"]) | set(z["verkauf"]), key=lambda b: (-(z["kauf"][b] + z["verkauf"][b]), b))[:12]
    if not alle:
        return '<p class="leer">Noch keine Daten.</p>'
    hoch = max(max(z["kauf"][b], z["verkauf"][b]) for b in alle)
    zeilen = "".join(
        f'<div class="kv" title="{e(BEREICH[b])}: {z["kauf"][b]} gekauft, {z["verkauf"][b]} verkauft"><span class="kv-l"><b>{z["verkauf"][b]}</b>'
        f'<i style="width:{z["verkauf"][b] / hoch * 80:.0f}%"></i></span><span class="kv-n">{e(BEREICH[b])}</span>'
        f'<span class="kv-r"><i style="width:{z["kauf"][b] / hoch * 80:.0f}%"></i><b>{z["kauf"][b]}</b></span></div>' for b in alle)
    return ('<div class="kv kopf"><span class="kv-l">▼ verkauft oder reduziert</span><span class="kv-n"></span>'
            f'<span class="kv-r">▲ neu oder aufgestockt</span></div>{zeilen}')


def grafiken(z, interesse=(), w=WORTE, extra=""):
    def karte(titel, unter, inhalt):
        return f'<div class="card pg"><h3>{titel} <small>{unter}</small></h3>{inhalt}</div>'
    v = w["viele"]
    return (f'<div class="card pg ip-karte"><h3>Gemeinsame Interessen: {w["menschen"]} und Firmen <small>Wie viele von 10 interessieren sich dafür?</small></h3>'
            + grafik_interessen(interesse, w) + f'</div><div class="card pg ip-karte"><h3>Diese Firmen haben mehrere gemeinsam <small>Zahl = {v}, mindestens 2</small></h3>'
            + _balken(z["gemeinsam"], str, v) + '</div>' + extra + '<div class="p-gitter">'
            + karte("Wo investieren sie?", f"Zahl = {v}", _balken(z["bereiche"], BEREICH.get, v))
            + karte("Welche Ziele haben sie?", f"Zahl = {v}", _balken(z["ziele"], BEREICH.get, v))
            + karte("Kaufen oder verkaufen?", "gemeldete Änderungen je Bereich", grafik_kauf(z))
            + karte("In welchen Ländern?", f"Zahl = {v}", _balken(z["laender"], lambda i: fp.LAND_NAME.get(i, i), v)) + "</div>")


CSS = """
.ptab{width:100%;border-collapse:collapse;font-size:14px}.ptab th,.ptab td{padding:10px 12px;text-align:left;vertical-align:top;border-bottom:1px solid var(--linie)}
.ptab thead th{color:var(--text2);font-weight:600;white-space:nowrap}.ptab tbody th{font-weight:600;min-width:110px}.ptab .num{white-space:nowrap}
.tabelle-box{overflow-x:auto}.pers{padding:18px 22px;margin:12px 0;text-align:left}.pers summary{cursor:pointer;font-size:18px}
.pq{color:var(--blau);white-space:nowrap}#personen h4{margin:18px 0 6px}#uebersicht h3{margin:28px 0 8px}#grafiken h2{margin-bottom:24px}.pa{white-space:nowrap}.pa.gut{color:var(--gruen)}.pa.schlecht{color:var(--rot)}.pa.neutral{color:var(--text2)}
.p-gitter{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,420px),1fr));gap:20px}.p-gitter .card{padding:24px 26px;text-align:left}
.kv{display:grid;grid-template-columns:1fr 150px 1fr;align-items:center;gap:8px;font-size:13px;margin:7px 0}.kv-n{text-align:center}
.kv span{min-width:0}.kv-l,.kv-r{display:flex;align-items:center;gap:6px}.kv-l{justify-content:flex-end}.kv i{height:10px;border-radius:4px;display:block}
.kv-l i{background:var(--rot)}.kv-r i{background:var(--gruen)}.kv.kopf{color:var(--text2)}
.ip-karte{padding:24px 26px;margin-bottom:20px;text-align:left}
@media(max-width:600px){.kv{grid-template-columns:1fr 100px 1fr}}
"""


AKTIV = ' aria-current="page"'


def baue_seite(gruppen, personen, heute=None, firmen=(), w=WORTE, extra="", hinweis=""):
    heute = heute or dt.date.today()
    da = [p for p in personen if p["rec"]]
    z = zusammen(personen)
    nav = "".join(f'<a href="{d}"{AKTIV if d == w["datei"] else ""}>{n}</a>'
                  for d, n in (("personen.html", "Personen-Radar"), ("familien.html", "Familien-Radar"), ("leben.html", "Leben 1950–2033"), ("laenger.html", "Länger leben")))
    n_inv, n_ziele = (sum(len(p["rec"][k]) for p in da) for k in ("investitionen", "ziele"))
    return f"""<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>RisikoWerk · {w["radar"]}</title><style>{eg.CSS}{fp.CSS}{CSS}{forschung.STIL}</style></head><body>
<header class="kopfleiste"><div class="in"><a class="marke" href="start.html">RisikoWerk</a>
<nav class="nav" aria-label="Seiten"><a href="start.html">Ergebnisse</a><a href="bericht.html">Dashboard</a><a href="laender.html">Länder-Radar</a><a href="firmen.html">Firmen-Radar</a>{nav}<a href="../agenten/zentrale.html">Agenten-Zentrale</a><a href="../erklaerung.html">So funktioniert's</a></nav></div></header>
<section class="hero"><div class="wrap"><p class="eyebrow">RisikoWerk · {w["radar"]}</p><h1>{w["titel"]}</h1>
<p class="satz">Und welche Ziele sie öffentlich nennen. Jede Zeile mit Quelle.</p>
<div class="status"><span>{w["viele"]} <b>{len(da)}</b>/{len(personen)} · geprüft <b>{sum(p["rec"]["geprueft"] for p in da)}</b></span><span><b>{n_inv}</b> Investitionen</span><span><b>{n_ziele}</b> Ziele</span><span>Seite gebaut <b>{heute.strftime("%d.%m.%Y")}</b></span></div>
<p class="hinweis-pille">Analyse, keine Anlageberatung, keine Garantie</p></div></section>
<section class="sektion" id="grafiken"><div class="wrap"><h2>Zusammenfassung in Grafiken <small>aus den Tabellen unten gezählt</small></h2>{grafiken(z, interessen(personen, firmen), w, extra)}
<p class="klein">Gezählt werden {w["viele"]}, nicht Geld: Die Beträge haben verschiedene Stichtage und Währungen. Die Auswahl der {len(personen)} {w["viele"]} ist nicht repräsentativ.</p></div></section>
<section class="sektion weiss" id="uebersicht"><div class="wrap"><h2>Alle auf einen Blick <small>Klick auf einen Namen zeigt die ganze Tabelle</small></h2>{hinweis}{uebersicht(gruppen, personen, w)}</div></section>
<section class="sektion" id="personen"><div class="wrap"><h2>{w["jede"]} <small>zum Aufklappen</small></h2>{"".join(person_html(p, w) for p in da)}
<p class="klein">„Über“ zeigt, wer wirklich gekauft hat: oft ein Fonds oder eine Firma, {w["selbst"]}. US-Fonds melden ihre Aktien bis zu 45 Tage später; Leerverkäufe stehen dort nicht. Nachkaufen ist deshalb riskant.</p>
<div class="disclaimer">Analyse, keine Anlageberatung, keine Garantie</div></div></section>
<script>function auf(){{var d=location.hash&&document.getElementById(location.hash.slice(1));if(d&&d.tagName==="DETAILS"){{d.open=true;d.scrollIntoView()}}}}addEventListener("hashchange",auf);auf()</script>
</body></html>"""


def speichere(seite, datei):
    os.makedirs(daten.AUSGABE, exist_ok=True)
    with open(datei + ".tmp", "w", encoding="utf-8") as f:
        f.write(seite)
    for versuch in range(10):
        try:
            os.replace(datei + ".tmp", datei)
            break
        except PermissionError:                 # Browser oder Virenscanner hält die Datei kurz fest
            if versuch == 9:
                raise
            time.sleep(1 + versuch)


def melde(personen, w=WORTE):
    da = [p for p in personen if p["rec"]]
    print(f"{w['radar']}: {len(da)} von {len(personen)} {w['viele']}, verworfen {sum(p['rec']['verworfen'] for p in da)} -> ausgabe/{w['datei']}")


def main(argv=None):
    gruppen, personen = lade()
    speichere(baue_seite(gruppen, personen, firmen=lade_firmen()), DATEI)
    melde(personen)


if __name__ == "__main__":
    main()
