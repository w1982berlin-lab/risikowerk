# -*- coding: utf-8 -*-
"""Leben 1950–2033: Wie war das Leben, wie ist es heute, was kommt? Welt, Europa, Deutschland.
    python leben.py --neu   lädt die Zahlen frisch (Our World in Data, kostenlos) und behält nur leben/daten.json
    python leben.py         baut ausgabe/leben.html aus leben/daten.json (ohne Internet)
Ab dem ersten Vorschau-Jahr sind Werte Vorhersagen der UN (mittlere Variante). Nichts wird geschätzt oder aufgefüllt."""
import csv
import datetime as dt
import io
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import daten
import ergebnis as eg
import forschung
from forschung import e

HIER = os.path.dirname(os.path.abspath(__file__))
DATEI = os.path.join(HIER, "leben", "daten.json")
VON, BIS = 1950, 2033
ORTE = (("Welt", ("World",), "#00897b"), ("Europa", ("Europe (UN)", "Europe"), "#d97706"), ("Deutschland", ("Germany",), "#4338ca"))
# Schlüssel: (Name bei Our World in Data, Spalten gemessen + Vorschau)
QUELLEN = {
    "alter": ("life-expectancy-at-birth-including-the-un-projections", (0, 1)),
    "menschen": ("population-with-un-projections", (0, 1)),
    "senioren": ("population-young-working-elderly-with-projections", (0, 1)),
    "arbeiter": ("population-young-working-elderly-with-projections", (2, 3)),
    "median": ("median-age", (0, 1)),
    "stadt": ("urban-population-share-2050", (0, 1)),
    "kindertod": ("child-mortality", (0,)),
    "kinder": ("children-per-woman-un", (0,)),
    "lesen": ("cross-country-literacy-rates", (0,)),
    "armut": ("share-of-population-in-extreme-poverty", (0,)),
    "stunden": ("annual-working-hours-per-worker", (0,)),
    "geld": ("gdp-per-capita-maddison", (0,)),
    "internet": ("share-of-individuals-using-the-internet", (0,)),
    "strom": ("share-electricity-renewables", (0,)),
}
KLIMA = (("Copernicus, Klima in Europa 2024", "https://climate.copernicus.eu/esotc/2024"),
         ("WMO, Vorhersage 2025–2029", "https://wmo.int/news/media-centre/global-climate-predictions-show-temperatures-expected-remain-or-near-record-levels-coming-5-years"),
         ("Statistisches Bundesamt, Vorausberechnung", "https://www.destatis.de/DE/Themen/Gesellschaft-Umwelt/Bevoelkerung/Bevoelkerungsvorausberechnung/_inhalt.html"))


# ---------------------------------------------------------------- Daten
def auswerten(text, spalten, von=VON, bis=BIS):
    """CSV -> {Ort: {"werte": {Jahr: Zahl}, "vorschau_ab": Jahr oder None}}; je Ort gilt der erste gefundene Name."""
    zeilen = list(csv.reader(io.StringIO(text)))
    kopf = zeilen[0]
    j = next(i for i, k in enumerate(kopf) if k.lower() == "year")
    aus = {}
    for ort, namen, _ in ORTE:
        for name in namen:
            werte, vor = {}, []
            for z in zeilen[1:]:
                if z[0] != name or not von <= int(z[j]) <= bis:
                    continue
                for n, s in enumerate(spalten):
                    if z[j + 1 + s] != "":
                        werte[int(z[j])] = float(z[j + 1 + s])
                        if n:
                            vor.append(int(z[j]))
                        break
            if werte:
                aus[ort] = {"werte": {k: round(v, 3) for k, v in sorted(werte.items())}, "vorschau_ab": min(vor) if vor else None}
                break
    return aus


def lade_neu(quellen=QUELLEN, datei=DATEI, von=VON, bis=BIS):
    namen = sorted({q for q, _ in quellen.values()})
    with ThreadPoolExecutor(5) as p:
        texte = dict(zip(namen, p.map(lambda n: daten.hole_url(f"https://ourworldindata.org/grapher/{n}.csv?csvType=full&useColumnShortNames=false", als_text=True), namen)))
    d = {"stand": dt.date.today().isoformat(), "reihen": {k: auswerten(texte[q], sp, von, bis) for k, (q, sp) in quellen.items()}}
    fehlt = [k for k, r in d["reihen"].items() if not r]
    if fehlt:
        raise RuntimeError("Keine Werte für: " + ", ".join(fehlt))      # alte Datei bleibt stehen
    os.makedirs(os.path.dirname(datei), exist_ok=True)
    with open(datei + ".tmp", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(datei + ".tmp", datei)


def lade(datei=DATEI):
    with open(datei, encoding="utf-8") as f:
        d = json.load(f)
    r = {k: {o: {"werte": {int(j): w for j, w in x["werte"].items()}, "vorschau_ab": x["vorschau_ab"]} for o, x in v.items()} for k, v in d["reihen"].items()}
    if "arbeiter" in r:                      # Menschen von 15 bis 64 je Mensch ab 65
        r["je_rentner"] = {o: {"werte": {j: r["arbeiter"][o]["werte"][j] / w for j, w in x["werte"].items() if j in r["arbeiter"][o]["werte"]},
                               "vorschau_ab": x["vorschau_ab"]} for o, x in r["senioren"].items() if o in r["arbeiter"]}
    return {"stand": d["stand"], "reihen": r}


def wert(r, key, ort, jahr):
    """(Wert, Jahr): genau dieses Jahr; für „heute“ sonst der letzte Wert davor (höchstens 5 Jahre alt)."""
    w = r[key].get(ort, {}).get("werte", {})
    j = max((k for k in w if jahr - 5 <= k <= jahr), default=None) if jahr not in (VON, BIS) else (jahr if jahr in w else None)
    return (w[j], j) if j is not None else (None, None)


def zahl(x, stellen=0):
    return "–" if x is None else f"{x:,.{stellen}f}".replace(",", " ").replace(".", ",").replace(" ", ".")


# ---------------------------------------------------------------- Bilder
CSS = """
.lb .kz{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:16px}.lb .kz div,.lb .wk{background:#fff;border:1px solid var(--zart);border-radius:12px;padding:18px 20px}
.lb .kz span{display:block;color:var(--text2);font-size:14px}.lb .kz b{display:block;font-size:22px;line-height:1.3;font-weight:650;margin:3px 0;white-space:nowrap}.lb .kz b i{font-style:normal;color:var(--text2);font-weight:400;font-size:17px;padding:0 6px}
.lb .zwei{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;margin:16px 0}.lb h2.t{font-size:23px!important;margin:0 0 2px}.lb h3{font-size:19px;font-weight:650;margin:0}.lb .k{color:var(--text2);font-size:15px;margin:2px 0 10px}
.lb svg{display:block;width:100%;height:auto;overflow:visible}.lb svg text{font:13px "Segoe UI",system-ui,sans-serif;fill:var(--text2)}.lb svg text.w{fill:var(--text);font-weight:600}
.lb .leg{display:flex;flex-wrap:wrap;gap:2px 18px;font-size:14px;margin:0 0 6px}.lb .leg i{display:inline-block;width:18px;height:3px;border-radius:2px;margin-right:7px;vertical-align:4px}
.lb .tb{overflow-x:auto}.lb table{width:100%;border-collapse:collapse;font-size:15px}.lb th{text-align:left;font-size:13px;font-weight:600;color:var(--text2);padding:6px 12px 6px 0;white-space:nowrap}.lb td{border-top:1px solid var(--zart);padding:10px 14px 10px 0;vertical-align:top}.lb td.z{white-space:nowrap;font-variant-numeric:tabular-nums}.lb td small{color:var(--text2);font-size:13px}
.lb .drei-z{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px;margin:16px 0}.lb .wk ul{margin:10px 0 0;padding-left:20px}.lb .wk li{margin:7px 0;font-size:15px;line-height:1.45}.lb .klein{color:var(--text2);font-size:13px;margin:12px 0 0}
.lb .mehr{display:inline-block;background:var(--blau);color:#fff;text-decoration:none;border-radius:8px;padding:9px 16px;font-weight:600;font-size:15px}
#lbtip{position:fixed;z-index:90;pointer-events:none;display:none;background:#fff;border:1px solid var(--linie);border-radius:8px;padding:8px 11px;font-size:14px;line-height:1.5;box-shadow:0 4px 16px rgba(0,0,0,.12)}#lbtip i{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:6px}
@media(max-width:1180px){.lb .kz{grid-template-columns:repeat(2,minmax(0,1fr))}.lb .zwei,.lb .drei-z{grid-template-columns:minmax(0,1fr)}}
@media(max-width:560px){.lb .kz{gap:10px}.lb .kz div,.lb .wk{padding:14px}.lb .kz b{font-size:17px;white-space:normal}.lb .kz b i{font-size:14px}}
"""
JS = """<script>(function(){if(document.getElementById('lbtip'))return;var t=document.createElement('div');t.id='lbtip';document.body.appendChild(t);
document.querySelectorAll('.lb svg[data-r]').forEach(function(s){var d=JSON.parse(s.dataset.r),l=s.querySelector('.zeiger');
function weg(){t.style.display='none';l.style.display='none'}
s.addEventListener('pointermove',function(ev){var b=s.getBoundingClientRect(),x=(ev.clientX-b.left)/b.width*460,j=Math.max(d.a,Math.min(d.b,Math.round(d.a+(x-34)/324*(d.b-d.a))));
var h='<b>'+j+(d.v&&j>=d.v?' (Vorschau)':'')+'</b>',n=0;d.o.forEach(function(o){var w=o.w[j-d.a];if(w!=null){n++;h+='<br><i style="background:'+o.f+'"></i>'+o.n+': <b>'+w.toLocaleString('de-DE',{minimumFractionDigits:d.s,maximumFractionDigits:d.s})+'</b>'}});
if(!n)return weg();t.innerHTML=h;t.style.display='block';l.style.display='';var X=34+(j-d.a)/(d.b-d.a)*324;l.setAttribute('x1',X);l.setAttribute('x2',X);
var w=t.offsetWidth;t.style.left=Math.max(8,Math.min(innerWidth-w-8,ev.clientX+14))+'px';t.style.top=Math.max(8,ev.clientY-t.offsetHeight-12)+'px'});
s.addEventListener('pointerleave',weg)})})()</script>"""


def linien(reihe, titel, stellen=0, oben=None, unten=0, von=VON, bis=BIS, marken=(1950, 1975, 2000, 2033)):
    """Linien von–bis für Welt, Europa, Deutschland. Vorschau gestrichelt auf grauem Feld, Endwerte direkt an der Linie."""
    L, R, O, U = 34, 358, 14, 214
    orte = [(o, f, reihe[o]) for o, _, f in ORTE if o in reihe]
    alle = [w for *_, x in orte for w in x["werte"].values()]
    oben = oben or max(alle) * 1.06
    px = lambda j: L + (j - von) / (bis - von) * (R - L)
    py = lambda w: U - (w - unten) / (oben - unten) * (U - O)
    vor = min((x["vorschau_ab"] for *_, x in orte if x["vorschau_ab"]), default=None)
    s = f'<rect x="{px(vor - 1):.1f}" y="{O}" width="{R - px(vor - 1):.1f}" height="{U - O}" fill="#eef0f3"/><text x="{R - 2}" y="{O - 4}" text-anchor="end">Vorschau</text>' if vor else ""
    schritt = next(k for k in (1, 2, 5, 10, 20, 25, 50, 100) if (oben - unten) / k <= 5)
    w = unten
    while w <= oben:
        s += f'<path d="M{L} {py(w):.1f}H{R}" stroke="#e4e7ec"/><text x="{L - 6}" y="{py(w) + 4:.1f}" text-anchor="end">{w:g}</text>'
        w += schritt
    s += "".join(f'<text x="{px(j):.1f}" y="{U + 18}" text-anchor="middle">{j}</text>' for j in marken)
    enden = []
    for o, f, x in orte:
        fest = [(j, w) for j, w in x["werte"].items() if not x["vorschau_ab"] or j < x["vorschau_ab"]]
        vors = fest[-1:] + [(j, w) for j, w in x["werte"].items() if x["vorschau_ab"] and j >= x["vorschau_ab"]]
        for p, strich in ((fest, ""), (vors, ' stroke-dasharray="4 4"')):
            if len(p) > 1:
                s += f'<polyline points="{" ".join(f"{px(j):.1f},{py(w):.1f}" for j, w in p)}" fill="none" stroke="{f}" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"{strich}/>'
        j, w = max(x["werte"].items())
        s += f'<circle cx="{px(j):.1f}" cy="{py(w):.1f}" r="4" fill="{f}" stroke="#fff" stroke-width="2"/>'
        enden.append([py(w), f"{o} {zahl(w, stellen)}"])
    enden.sort()
    for k in range(1, len(enden)):
        enden[k][0] = max(enden[k][0], enden[k - 1][0] + 16)
    zuviel = max(0, enden[-1][0] - U)
    s += "".join(f'<text class="w" x="{R + 9}" y="{y - zuviel + 4:.1f}">{e(t)}</text>' for y, t in enden)
    js = {"a": von, "b": bis, "v": vor, "s": stellen, "o": [{"n": o, "f": f, "w": [round(x["werte"][j], 2) if j in x["werte"] else None for j in range(von, bis + 1)]} for o, f, x in orte]}
    return (f'<svg viewBox="0 0 460 238" role="img" aria-label="{e(titel)}: {e(", ".join(t for _, t in enden))}" data-r="{e(json.dumps(js, separators=(",", ":")))}">{s}'
            f'<line class="zeiger" y1="{O}" y2="{U}" stroke="#5b6473" style="display:none"/></svg>')


def legende():
    return '<div class="leg">' + "".join(f'<span><i style="background:{f}"></i>{o}</span>' for o, _, f in ORTE) + "</div>"


def karte(titel, unter, bild):
    return f'<div class="wk"><h3>{titel}</h3><p class="k">{unter}</p>{legende()}{bild}</div>'


def kennzahlen(r, heute):
    def drei(key, ort, st, faktor=1, ende=True):
        ws = [wert(r, key, ort, j)[0] for j in ((VON, heute, BIS) if ende else (VON, heute))]
        return "<i>→</i>".join(zahl(None if w is None else w * faktor, st) for w in ws)
    jahre = f"{VON} → {heute} → {BIS}"
    kj = wert(r, "kindertod", "Welt", heute)[1]
    return '<div class="kz">' + "".join(f"<div><span>{a}</span><b>{b}</b><span>{c}</span></div>" for a, b, c in (
        ("So alt werden wir (Deutschland)", drei("alter", "Deutschland", 0) + " Jahre", jahre),
        ("Arbeiter je Rentner (Deutschland)", drei("je_rentner", "Deutschland", 1), jahre),
        ("Kinder, die vor 5 sterben (Welt)", drei("kindertod", "Welt", 0, ende=False) + " von 100", f"{VON} → {kj}"),
        ("Menschen auf der Welt", drei("menschen", "Welt", 1, 1e-9) + " Mrd.", jahre))) + "</div>"


def haupt_bilder(r):
    return ('<div class="zwei">' + karte("Wie alt werden die Menschen?", "Lebenserwartung bei der Geburt, in Jahren", linien(r["alter"], "Lebenserwartung", 0, 90, 40))
            + karte("Wie viele Arbeiter gibt es je Rentner?", "Menschen von 15 bis 64 Jahren je Mensch ab 65", linien(r["je_rentner"], "Arbeiter je Rentner", 1, 12.5)) + "</div>")


HINWEIS = "Grau und gestrichelt = Vorhersage der UN, kann anders kommen. „Europa“ ist der ganze Kontinent mit Russland."


def sektion_html(d, heute=None):
    """Block für die erste Seite – gleiche Zahlen wie auf der Seite leben.html."""
    r, heute = d["reihen"], (heute or dt.date.today()).year
    return f"""<style>{CSS}</style><section class="sektion lb" id="leben"><div class="wrap"><h2 class="t">Wie leben wir? 1950, heute und 2033</h2>
<p class="k">Welt, Europa und Deutschland im Vergleich</p>{kennzahlen(r, heute)}{haupt_bilder(r)}
<a class="mehr" href="leben.html">Alles über das Leben 1950–2033</a><p class="klein">{HINWEIS} Quelle: <a href="https://ourworldindata.org" target="_blank" rel="noopener">Our World in Data</a>, Stand {dt.date.fromisoformat(d["stand"]):%d.%m.%Y}.</p></div></section>{JS}"""


# ---------------------------------------------------------------- Seite
def _zeile(r, name, key, ort, heute, st=0, faktor=1, einheit="", start=VON):
    a, ja = (r[key][ort]["werte"].get(start), start) if start != VON else wert(r, key, ort, VON)
    b, jb = wert(r, key, ort, heute)
    c, _ = wert(r, key, ort, BIS)
    f = lambda w: "–" if w is None else zahl(w * faktor, st) + einheit
    klein = lambda w, j, soll: f" <small>({j})</small>" if w is not None and j != soll else ""
    return f'<tr><td>{name}</td><td>{ort}</td><td class="z">{f(a)}{klein(a, ja, VON)}</td><td class="z"><b>{f(b)}</b>{klein(b, jb, heute)}</td><td class="z">{f(c)}</td></tr>'


def tabelle(r, heute):
    H = " von 100"
    zeilen = [("Lebenserwartung", "alter", o, 0, 1, " Jahre") for o, *_ in ORTE] + [("Arbeiter je Rentner", "je_rentner", o, 1, 1, "") for o, *_ in ORTE]
    zeilen += [("Zahl der Menschen", "menschen", "Welt", 2, 1e-9, " Mrd."), ("Zahl der Menschen", "menschen", "Europa", 0, 1e-6, " Mio."), ("Zahl der Menschen", "menschen", "Deutschland", 1, 1e-6, " Mio.")]
    zeilen += [("Mittleres Alter", "median", o, 0, 1, " Jahre") for o, *_ in ORTE] + [("Kinder pro Frau", "kinder", o, 1, 1, "") for o, *_ in ORTE]
    zeilen += [("Leben in der Stadt", "stadt", o, 0, 1, H) for o, *_ in ORTE]
    zeilen += [("Kinder, die vor dem 5. Geburtstag sterben", "kindertod", "Welt", 0, 1, H), ("Erwachsene, die lesen können", "lesen", "Welt", 0, 1, H),
               ("Sehr arme Menschen (unter 3 $ am Tag)", "armut", "Welt", 0, 1, H, 1990), ("Arbeitsstunden im Jahr", "stunden", "Deutschland", 0, 1, ""),
               ("Wirtschaftsleistung pro Kopf (ohne Inflation)", "geld", "Deutschland", 0, 1, " $"), ("Nutzen das Internet", "internet", "Europa", 0, 1, H, 1990),
               ("Strom aus Sonne, Wind, Wasser …", "strom", "Deutschland", 0, 1, H, 1990)]
    return f'<div class="tb"><table><thead><tr><th>Was</th><th>Wo</th><th>{VON}</th><th>{heute}</th><th>{BIS} (Vorschau)</th></tr></thead><tbody>' + "".join(
        _zeile(r, n, k, o, heute, st, f, eh, *rest) for n, k, o, st, f, eh, *rest in zeilen if o in r[k]) + "</tbody></table></div>"


def geschichte(r, heute):
    w = lambda k, o, j, st=0, f=1: zahl((lambda x: None if x is None else x * f)(wert(r, k, o, j)[0]), st)
    d = lambda k, j: wert(r, k, "Deutschland", j)[0]
    weniger, mehr = (d("arbeiter", heute) - d("arbeiter", BIS)) / 1e6, (d("senioren", BIS) - d("senioren", heute)) / 1e6
    q = lambda k, t: f'<a href="{KLIMA[k][1]}" target="_blank" rel="noopener">{t}</a>'
    return f"""<div class="drei-z"><div class="wk"><h3>1950: wie war es?</h3><ul><li>Ein Mensch wurde auf der Welt im Schnitt {w("alter", "Welt", VON)} Jahre alt, in Deutschland {w("alter", "Deutschland", VON)}.</li>
<li>Von 100 Kindern auf der Welt starben {w("kindertod", "Welt", VON)} vor dem 5. Geburtstag.</li><li>Nur {w("lesen", "Welt", VON)} von 100 Erwachsenen konnten lesen.</li><li>In Deutschland arbeitete man {w("stunden", "Deutschland", VON)} Stunden im Jahr.</li></ul></div>
<div class="wk"><h3>{heute}: wie ist es heute?</h3><ul><li>Wir werden viel älter: {w("alter", "Welt", heute)} Jahre auf der Welt, {w("alter", "Deutschland", heute)} in Deutschland.</li>
<li>Von 100 Kindern auf der Welt sterben noch {w("kindertod", "Welt", heute)} vor dem 5. Geburtstag.</li><li>{w("lesen", "Welt", heute)} von 100 Erwachsenen können lesen.</li><li>In Deutschland arbeitet man {w("stunden", "Deutschland", heute)} Stunden im Jahr.</li></ul></div>
<div class="wk"><h3>{BIS}: was wartet auf uns?</h3><ul><li><b>Weniger Arbeiter:</b> in Deutschland {zahl(weniger, 1)} Mio. weniger im Arbeitsalter und {zahl(mehr, 1)} Mio. mehr ab 65 als {heute}. 2035 ist {q(2, "ein Viertel 67 oder älter")}.</li>
<li><b>Europa schrumpft</b> auf {w("menschen", "Europa", BIS, 0, 1e-6)} Mio., die Welt wächst auf {w("menschen", "Welt", BIS, 1, 1e-9)} Mrd. Menschen.</li>
<li><b>Mehr Hitze:</b> Europa wird seit den 1980ern {q(0, "doppelt so schnell warm wie die Welt")}. {q(1, "Mehr Hitzewellen und Starkregen")} sind zu erwarten.</li><li><b>KI verändert die Arbeit.</b> Wie stark, weiß niemand sicher. Darum steht hier keine Zahl.</li></ul></div></div>"""


def baue_seite(d, heute=None):
    tag = heute or dt.date.today()
    r, jahr = d["reihen"], tag.year
    nav = eg.menue("leben.html")
    return f"""<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>RisikoWerk · Leben 1950–2033</title><style>{eg.CSS}{CSS}{forschung.STIL}</style></head><body>
<header class="kopfleiste"><div class="in"><a class="marke" href="start.html">RisikoWerk</a>{nav}</div></header>
<section class="hero"><div class="wrap"><p class="eyebrow">RisikoWerk · Leben</p><h1>Das Leben von 1950 bis 2033.</h1><p class="satz">Wie war es, wie ist es heute und was wartet auf uns? Für Welt, Europa und Deutschland.</p>
<div class="status"><span>Zahlen vom <b>{dt.date.fromisoformat(d["stand"]):%d.%m.%Y}</b></span><span>Seite gebaut <b>{tag:%d.%m.%Y}</b></span></div></div></section>
<section class="sektion lb"><div class="wrap">{kennzahlen(r, jahr)}{geschichte(r, jahr)}{haupt_bilder(r)}
<div class="zwei">{karte("Wie viele Kinder sterben?", "Von 100 Kindern vor dem 5. Geburtstag. Für Europa und Deutschland beginnen die Zahlen später", linien(r["kindertod"], "Kindersterblichkeit", 1))}
{karte("Wie viele Kinder bekommt eine Frau?", "Im Schnitt. Ab etwa 2,1 bleibt die Bevölkerung ohne Zuzug gleich groß", linien(r["kinder"], "Kinder pro Frau", 1))}
{karte("Wie viele Menschen nutzen das Internet?", "Von 100 Menschen", linien(r["internet"], "Internet", 0, 100))}
{karte("Wie viel Strom ist erneuerbar?", "Von 100 Teilen Strom kommen so viele aus Sonne, Wind, Wasser und Biomasse", linien(r["strom"], "Erneuerbarer Strom", 0, 70))}</div>
<div class="wk"><h3>Alle Zahlen</h3><p class="k">Eine Jahreszahl in Klammern heißt: Der Wert ist aus diesem Jahr. Strich = keine Zahl</p>{tabelle(r, jahr)}</div>
<div class="wk" style="margin-top:16px"><h3>Was heißt das für uns?</h3><p class="k">Unsere Einschätzung, keine Vorhersage</p><ul><li><b>Handwerk, Technik und Pflege</b> bleiben gefragt, weil viele in Rente gehen.</li><li><b>Selbst vorsorgen</b> wird wichtiger, weil weniger Arbeiter die Renten bezahlen.</li><li><b>Gesundheit</b> wird wohl teurer, weil es mehr ältere Menschen gibt.</li></ul></div>
<p class="klein">{HINWEIS} Quellen: <a href="https://ourworldindata.org" target="_blank" rel="noopener">Our World in Data</a> (Zahlen von UN, Weltbank und anderen) · {" · ".join(f'<a href="{u}" target="_blank" rel="noopener">{e(t)}</a>' for t, u in KLIMA)}. Analyse, keine Anlageberatung, keine Garantie.</p></div></section>{JS}
</body></html>"""


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if "--neu" in argv:
        lade_neu()
    seite = baue_seite(lade())
    os.makedirs(daten.AUSGABE, exist_ok=True)
    ziel = os.path.join(daten.AUSGABE, "leben.html")
    with open(ziel + ".tmp", "w", encoding="utf-8") as f:
        f.write(seite)
    os.replace(ziel + ".tmp", ziel)
    print(f"Leben 1950–2033: fertig, ausgabe/leben.html ({len(seite) // 1024} KB)")


if __name__ == "__main__":
    main()
