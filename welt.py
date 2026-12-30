# -*- coding: utf-8 -*-
"""Welt-Grafik für die erste Seite: Was wollen ALLE gemeinsam, und wo wollen sie in 5 Jahren sein?
Zählt aus allen Abteilungen (Firmen, Menschen, Familien …). Nichts wird geschätzt, Geld wird nicht addiert.

NEUE ABTEILUNG ANSCHLIESSEN: lade_…() schreiben (Liste von {"name", "themen", "ziele", "geprueft"}) und
eine Zeile in ABTEILUNGEN ergänzen. Grafiken, Punkte und Texte rechnen sie dann automatisch mit."""
import datetime as dt
import glob
import json
import os
import re

import familien_seite
import firmen_plan as fp
import firmen_seite as fs
import forschung
import personen_seite as ps
from ergebnis import e

JAHRE = 5
SCHWER = re.compile(r"scope|ebit|marge|basispunkt|rating|\bgj\b|bereinigt|roic|cash|quote|rendite|organisch|governmental|embedded", re.IGNORECASE)
MIN_STELLEN = 20                                  # kleinere Abteilungen zählen noch nicht mit
GELD = "Mehr Geld verdienen"
GELD_KAT = {"umsatz", "gewinn", "marge", "rendite", "wachstum", "rueckgabe", "schulden"}
KAT_THEMA = {"klima": "Energie + Klima", "ki": "KI + Technik"}
# Nur bei den Zielen, nicht bei den Interessen-Punkten: dafür nennen Firmen kein passendes Interesse.
EXTRA = {"bildung": "Bildung", "immobilien": "Immobilien"}


def _firmen_themen(worte):
    gefunden = set(fs.themen_von(worte))
    return {name for name, f_themen, _ in ps.GEMEINSAM if gefunden & f_themen}


def _bereich_themen(bereich):
    return {name for name, _, b in ps.GEMEINSAM if bereich in b} | ({EXTRA[bereich]} if bereich in EXTRA else set())


def lade_firmen(ordner=None):
    aus = []
    for pfad in sorted(glob.glob(os.path.join(ordner or os.path.join(ps.ORDNER, "recherche", "firmen"), "*.json"))):
        try:
            with open(pfad, encoding="utf-8-sig") as f:
                roh = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(roh, dict) or not isinstance(roh.get("interessen"), list) or not roh.get("ticker"):
            continue
        plan = fp.lade([roh["ticker"]]).get(roh["ticker"]) or {"ziele": [], "geprueft": False}
        ziele = []
        for z in plan["ziele"]:
            if z["status"] == "erreicht":
                continue
            themen = _firmen_themen([z["was"]]) | ({KAT_THEMA[z["kategorie"]]} if z["kategorie"] in KAT_THEMA else set())
            if not themen and z["kategorie"] in GELD_KAT:
                themen = {GELD}
            ziele.append({"was": z["was"], "jahr": z["zieljahr"], "themen": themen, "quelle": z["quelle"]})
        aus.append({"name": str(roh.get("name") or roh["ticker"]), "geprueft": plan["geprueft"], "ziele": ziele,
                    "themen": _firmen_themen([i for i in roh["interessen"] if isinstance(i, str)])})
    return aus


def _aus_radar(leute):
    """wer = Kennung: Familie Arnault und Bernard Arnault haben dieselbe und zählen bei den Zielen nur einmal."""
    aus = []
    for p in leute:
        r = p["rec"]
        if not r:
            continue
        bereiche = {z["bereich"] for z in r["investitionen"] if ps.dafuer(z)} | {z["bereich"] for z in r["ziele"]}
        aus.append({"name": p["name"], "wer": p.get("person") or p["id"], "geprueft": r["geprueft"], "themen": set().union(*map(_bereich_themen, bereiche)),
                    "ziele": [{"was": z["was"], "jahr": z["jahr"], "themen": _bereich_themen(z["bereich"]), "quelle": z["quelle"]}
                              for z in r["ziele"]]})
    return aus


def lade_personen():
    return _aus_radar(ps.lade()[1])


def lade_familien():
    return _aus_radar(familien_seite.lade()[1])


# (Name, Seite, Farbe, Lade-Funktion) – Farben mit dem Farbprüfer getestet (auch für Farbenblinde unterscheidbar)
ABTEILUNGEN = (
    ("Firmen", "firmen.html", forschung.FIRMEN, lade_firmen),
    ("Menschen", "personen.html", forschung.MENSCHEN, lade_personen),
    ("Familien", "familien.html", forschung.FAMILIEN, lade_familien),
)


def lade():
    """[{name, seite, farbe, stellen}] – eine kaputte Abteilung stoppt die anderen nicht."""
    aus = []
    for name, seite, farbe, hole in ABTEILUNGEN:
        try:
            stellen = hole()
        except Exception as ex:                  # noqa: BLE001 – die erste Seite soll immer entstehen
            print(f"   !   Welt-Grafik: {name} nicht lesbar ({type(ex).__name__}: {ex})")
            continue
        if len(stellen) >= MIN_STELLEN:
            aus.append({"name": name, "seite": seite, "farbe": farbe, "stellen": stellen})
    return aus


def interessen(abt):
    """Punkte je Thema = Mittel der Prozent-Werte aller Abteilungen (jede Abteilung zählt gleich viel)."""
    aus = []
    for thema, _, _ in ps.GEMEINSAM:
        proz = [100 * sum(thema in s["themen"] for s in a["stellen"]) / len(a["stellen"]) for a in abt]
        aus.append({"thema": thema, "prozent": proz, "punkte": sum(proz) / len(proz) if proz else 0})
    return sorted(aus, key=lambda x: (-x["punkte"], x["thema"]))


def ziele_5_jahre(abt, heute):
    """Je Thema und Zieljahr: wie viele verschiedene Stellen (Firma, Mensch, Familie) haben dort ein Ziel?"""
    jahre = list(range(heute.year + 1, heute.year + 1 + JAHRE))
    wer, ohne = {}, 0
    for a in abt:
        for s in a["stellen"]:
            for z in s["ziele"]:
                ohne += z["jahr"] is None
                if z["jahr"] in jahre:
                    for t in z["themen"]:
                        wer.setdefault(t, {}).setdefault(z["jahr"], set()).add(s.get("wer") or (a["name"], s["name"]))
    zeilen = [{"thema": t, "jahre": [len(j.get(x, ())) for x in jahre], "alle": len(set().union(*j.values()))} for t, j in wer.items()]
    return {"jahre": jahre, "ohne_jahr": ohne, "zeilen": sorted(zeilen, key=lambda z: (-z["alle"], z["thema"]))}


def beispiele(abt, thema, heute):
    """Je Abteilung ein genaues Ziel: geprüft zuerst, dann ohne schwere Fachwörter, dann das späteste Jahr und mit Zahl im Text."""
    aus, schon = [], set()
    for a in abt:
        k = [(not s["geprueft"], bool(SCHWER.search(z["was"])) or len(z["was"]) > 170, -z["jahr"], not any(c.isdigit() for c in z["was"].replace(str(z["jahr"]), "")), len(z["was"]), s["name"], z["was"], z)
             for s in a["stellen"] for z in s["ziele"]
             if thema in z["themen"] and not {s.get("wer") or s["name"], z["was"], z["quelle"]["url"]} & schon and z["jahr"] and heute.year < z["jahr"] <= heute.year + JAHRE]
        if k:
            b = min(k, key=lambda x: x[:7])
            z, s = b[7], next(s for s in a["stellen"] if s["name"] == b[5])
            schon |= {s.get("wer") or s["name"], z["was"], z["quelle"]["url"]}
            aus.append({"abteilung": a["name"], "farbe": a["farbe"], "wer": b[5], "ziel": b[7], "geprueft": not b[0]})
    return aus




CSS = """
#welt{padding:32px 0 10px}#welt h1{font-size:30px;font-weight:650;line-height:1.2;margin:0 0 2px}#welt .daten{color:var(--text2);margin:0 0 20px;font-size:16px}
#welt .kz{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:16px}#welt .wk,#welt .kz div{background:#fff;border:1px solid var(--zart);border-radius:12px;padding:18px 20px}
#welt .kz span{display:block;color:var(--text2);font-size:14px}#welt .kz b{display:block;font-size:22px;line-height:1.25;font-weight:650;margin:3px 0}
#welt .zwei{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;margin:16px 0}#welt h2{font-size:19px!important;font-weight:650;margin:0}#welt .k{color:var(--text2);font-size:15px;margin:2px 0 12px}
#welt .bk{display:grid;grid-template-columns:172px minmax(0,1fr) 72px;gap:4px 14px;align-items:center;padding:6px 0;font-size:15px}#welt .bk .bahn{height:12px;background:var(--spur);border-radius:3px;overflow:hidden}
#welt .bk i{display:block;height:100%;background:var(--blau);border-radius:0 3px 3px 0}#welt .bk small{grid-column:2/-1;display:flex;flex-wrap:wrap;gap:0 16px;color:var(--text2);font-size:13px;margin-top:-4px}#welt .bk b{text-align:right;font-weight:600;white-space:nowrap}
#welt .tb{overflow-x:auto}#welt .tb table{width:100%;border-collapse:collapse;font-size:15px}#welt .tb th{text-align:left;font-size:13px;font-weight:600;color:var(--text2);padding:6px 10px 6px 0}#welt .tb td{border-top:1px solid var(--zart);padding:10px 14px 10px 0;vertical-align:top}
#welt .tb small{display:block;color:var(--text2);font-size:13px}#welt .bsp td:first-child{width:220px}#welt .p{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:7px}
#welt details{margin-top:12px}#welt summary{cursor:pointer;color:var(--blau);font-weight:600;font-size:15px}#welt .klein{color:var(--text2);font-size:13px;margin:12px 0 0}
@media(max-width:1180px){#welt .kz{grid-template-columns:repeat(2,minmax(0,1fr))}#welt .zwei{grid-template-columns:minmax(0,1fr)}}
@media(max-width:560px){#welt .kz{gap:10px}#welt .kz div,#welt .wk{padding:14px}#welt .kz b{font-size:18px}#welt .bk{grid-template-columns:118px minmax(0,1fr) 66px;gap:10px;font-size:14px}#welt .bsp td:first-child{width:auto}}
"""


def kennzahlen(abt, punkte, plan):
    """Vier Antworten ganz oben – alles aus den gezählten Werten."""
    aus = [("Beobachtet", sum(len(a["stellen"]) for a in abt), " · ".join(f'{len(a["stellen"])} {e(a["name"])}' for a in abt))]
    if punkte:
        aus.append(("Größtes Interesse", e(punkte[0]["thema"]), f'{forschung.von_10(punkte[0]["punkte"])} von 10 machen mit'))
    if plan["zeilen"]:
        z = plan["zeilen"][0]
        aus.append((f"Häufigstes Ziel bis {plan['jahre'][-1]}", e(z["thema"]), f"{z['alle']} haben es sich vorgenommen"))
        for z in plan["zeilen"]:
            if z["thema"] != GELD:
                n = max(z["jahre"])
                aus.append(("Wichtigstes Jahr", plan["jahre"][z["jahre"].index(n)], f"{n} haben dann ein Ziel bei {e(z['thema'])}"))
                break
    return "".join(f"<div><span>{a}</span><b>{b}</b><span>{c}</span></div>" for a, b, c in aus)


def _beispiel_tabelle(zeilen):
    return ('<div class="tb bsp"><table><thead><tr><th>Wer</th><th>Was genau</th><th>Bis</th><th>Beleg</th></tr></thead><tbody>' + "".join(
        f'<tr><td><span class="p" style="background:{x["farbe"]}"></span><b>{e(x["wer"])}</b><small>{e(thema)}</small></td><td>{e(x["ziel"]["was"])}{"" if x["geprueft"] else " <i>(noch nicht geprüft)</i>"}</td>'
        f'<td>{x["ziel"]["jahr"]}</td><td><a href="{e(x["ziel"]["quelle"]["url"])}" target="_blank" rel="noopener">Quelle</a></td></tr>' for thema, x in zeilen) + "</tbody></table></div>")


def sektion_html(abt, heute=None):
    if not abt:
        return ""
    heute = heute or dt.date.today()
    punkte, plan = interessen(abt), ziele_5_jahre(abt, heute)
    alle = sum(len(a["stellen"]) for a in abt)
    offen = sum(not s["geprueft"] for a in abt for s in a["stellen"])
    umfang = " · ".join(f'<a href="{e(a["seite"])}">{len(a["stellen"])} {e(a["name"])}</a>' for a in abt)
    balken = "".join(f'<div class="bk"><span>{e(x["thema"])}</span><div class="bahn" title="{x["punkte"]:.0f} %"><i style="width:{x["punkte"]:.0f}%"></i></div><b>{forschung.von_10(x["punkte"])} von 10</b><small>' + "".join(f'<span title="{e(a["name"])}: {p:.0f} %"><span class="p" style="background:{a["farbe"]}"></span>{e(a["name"])} {forschung.von_10(p) or "fast keine"}</span>' for a, p in zip(abt, x["prozent"])) + "</small></div>" for x in punkte)
    punkt = '<span class="p" style="background:{}"></span>{}'
    erste, rest = [], []
    for z in plan["zeilen"]:
        for k, x in enumerate(beispiele(abt, z["thema"], heute)):
            (rest if k else erste).append((z["thema"], x))
    mehr = f"<details><summary>Noch {len(rest)} Beispiele zeigen</summary>{_beispiel_tabelle(rest)}</details>" if rest else ""
    legende = " · ".join(punkt.format(a["farbe"], e(a["name"])) for a in abt)
    return f"""<style>{CSS}</style>
<section class="sektion" id="welt"><div class="wrap">
 <h1>Was will die Welt?</h1><p class="daten">Ausgewertet: {umfang}</p>
 <div class="kz">{kennzahlen(abt, punkte, plan)}</div>
 <div class="zwei"><div class="wk"><h2>Was wollen alle gemeinsam?</h2><p class="k">So viele von 10 interessieren sich dafür</p>{balken}
 <p class="klein">Gerundet. Jede Gruppe zählt gleich viel. Viel Interesse heißt nicht, dass es sich lohnt.</p></div>
 <div class="wk"><h2>Wo wollen sie in 5 Jahren sein?</h2><p class="k">So viele haben in diesem Jahr ein Ziel (kräftiger = mehr)</p>
 {forschung.jahrestabelle(plan["jahre"], [(z["thema"], z["jahre"]) for z in plan["zeilen"]])}
 <p class="klein">Die meisten Ziele kommen von Firmen, weil sie öfter ein Jahr nennen. {plan["ohne_jahr"]} Ziele ohne Jahr fehlen hier.</p></div></div>
 <div class="wk"><h2>Was wollen sie genau?</h2><p class="k tb">Ein Beispiel je Ziel, mit Quelle. {legende}</p>{_beispiel_tabelle(erste)}{mehr}</div>
 <p class="klein">Geprüft: {alle - offen} von {alle}. Ziele sind Pläne und können scheitern. Analyse, keine Anlageberatung, keine Garantie.</p>
</div></section>"""
