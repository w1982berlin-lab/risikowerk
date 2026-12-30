# -*- coding: utf-8 -*-
"""Länger leben 2000–2050: Was hat sich geändert, wie alt werden Menschen, die heute leben, und was sagt die Forschung?
    python laenger.py --neu   lädt die Zeitreihen frisch (Our World in Data) nach laenger/daten.json
    python laenger.py         baut ausgabe/laenger.html (ohne Internet)
laenger/kohorten.json  = Auszug aus den Kohortensterbetafeln 1926–2026 des Statistischen Bundesamts (3 Varianten)
laenger/forschung.json = Forschungen, jede an der Quelle gelesen. stufe: b belegt · z Zusammenhang · f früher Versuch · t nur Tiere · n kein Nutzen"""
import datetime as dt
import json
import os
import sys

import daten
import ergebnis as eg
import forschung
import leben
from forschung import e
from leben import karte, linien, wert, zahl

ORDNER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "laenger")
DATEI, KOHORTEN, STUDIEN = (os.path.join(ORDNER, n) for n in ("daten.json", "kohorten.json", "forschung.json"))
VON, BIS, MARKEN = 2000, 2050, (2000, 2010, 2020, 2030, 2040, 2050)
QUELLEN = {
    "alter": ("life-expectancy-at-birth-including-the-un-projections", (0, 1)),
    "gesund": ("healthy-life-expectancy-at-birth", (0,)),
    "herz": ("death-rate-from-cardiovascular-disease-age-standardized-ghe", (0,)),
    "rauchen": ("share-of-adults-who-smoke", (0,)),
    "dick": ("share-of-adults-defined-as-obese", (0,)),
}
STUFEN = {"b": ("Gut belegt", "Große Versuche oder klare Daten bei Menschen"), "z": ("Zusammenhang", "Beobachtet oder berechnet, kein strenger Beweis"),
          "f": ("Noch früh", "Erste, kleine oder geplante Versuche"), "t": ("Nur Tiere", "Bei Menschen nicht gezeigt"), "n": ("Kein Nutzen", "Hat nicht geholfen oder ist unklar")}
HINWEIS = ("Vorhersagen können anders kommen. Durchschnitt heißt: Viele leben kürzer, viele länger. Das ist keine medizinische Beratung. "
           "Medikamente nur mit einem Arzt besprechen.")


def lade():
    d = leben.lade(DATEI)
    for name, pfad in (("kohorten", KOHORTEN), ("forschung", STUDIEN)):
        with open(pfad, encoding="utf-8") as f:
            d[name] = json.load(f)
    return d


CSS = """
.lj .z2{font-variant-numeric:tabular-nums;white-space:nowrap}.lj td small{display:block;white-space:nowrap}
.lj .rech{display:flex;flex-wrap:wrap;gap:12px 22px;align-items:end;margin-top:8px}.lj .rech label{font-size:14px;color:var(--text2)}.lj .rech input,.lj .rech select{display:block;margin-top:4px;font:600 17px "Segoe UI",system-ui,sans-serif;padding:8px 10px;border:1px solid #8a94a3;border-radius:8px;background:#fff;color:var(--text);width:140px}
.lj .rech output{font-size:17px;line-height:1.5;flex:1 1 320px}.lj .rech output b{font-size:26px}
.lj .st{display:inline-block;border-radius:6px;padding:2px 9px;font-size:13px;font-weight:600;white-space:nowrap}.lj .st-b{background:#0f766e;color:#fff}.lj .st-z{background:#d3ebe8;color:#0b4f49}.lj .st-f{background:#fdebc8;color:#6b4300}.lj .st-t{background:#e6e3fb;color:#3a2f9c}.lj .st-n{background:#e4e7ec;color:#3c4452}
.lj .stufen{display:flex;flex-wrap:wrap;gap:8px 22px;font-size:14px;margin:8px 0 0}.lj .fo td:first-child{width:220px}.lj .fo td:nth-child(3){width:130px}.lj .fo{margin-top:16px}
@media(max-width:700px){.lj .fo table,.lj .fo tbody,.lj .fo tr,.lj .fo td{display:block;width:auto!important}.lj .fo thead{display:none}.lj .fo tr{border-top:1px solid var(--zart);padding:12px 0}.lj .fo td{border:0;padding:2px 0}}
"""


def _alt(k, g, alter):
    """(niedrig, mittel, hoch) erreichtes Alter und Chance auf 100 (mittel, von 100 Personen)."""
    x = k["alter"][g][str(alter)]
    return x["alt"], x["p100"][1]


def kennzahlen(d, heute):
    r, k = d["reihen"], d["kohorten"]
    a = "<i>→</i>".join(zahl(wert(r, "alter", "Deutschland", j)[0] if j != VON else r["alter"]["Deutschland"]["werte"][VON]) for j in (VON, heute)) + "<i>→</i>" + zahl(r["alter"]["Deutschland"]["werte"][BIS])
    g = r["gesund"]["Deutschland"]["werte"]
    (m, m100), (w, w100) = _alt(k, "m", 0), _alt(k, "w", 0)
    return '<div class="kz">' + "".join(f"<div><span>{x}</span><b>{y}</b><span>{z}</span></div>" for x, y, z in (
        ("Lebenserwartung (Deutschland)", a + " Jahre", f"{VON} → {heute} → {BIS}"),
        ("Davon gesunde Jahre (Deutschland)", f"{zahl(g[VON])}<i>→</i>{zahl(g[max(g)])} Jahre", f"{VON} → {max(g)}"),
        ("Ein Baby von heute wird etwa", f"{zahl(m[1])} / {zahl(w[1])} Jahre", "Junge / Mädchen, Deutschland"),
        ("Es wird 100 Jahre alt", f"{zahl(m100)} / {zahl(w100)} von 100", "Jungen / Mädchen, Deutschland"))) + "</div>"


def alters_tabelle(k, alter=(0, 20, 30, 40, 50, 60, 70, 80)):
    zeilen = ""
    for j in alter:
        z = "".join(f'<td class="z2"><b>{zahl(m)} Jahre</b><small>{zahl(n)} bis {zahl(h)}</small></td>' for (n, m, h), _ in (_alt(k, g, j) for g in "mw"))
        z += f'<td class="z2">{zahl(_alt(k, "m", j)[1])} / {zahl(_alt(k, "w", j)[1])}</td>'
        zeilen += f'<tr><td class="z2">{"Neugeboren" if not j else f"{j} Jahre"}</td>{z}</tr>'
    return ('<div class="tb"><table><thead><tr><th>Alter heute</th><th>Mann wird</th><th>Frau wird</th><th>100 werden *</th></tr></thead>'
            f"<tbody>{zeilen}</tbody></table></div>"
            '<p class="klein">* Von 100 Männern / von 100 Frauen. Die Werte sind höher als die normale Lebenserwartung, weil künftige Fortschritte mitgerechnet sind.</p>')


def grafik_alter(r):
    return karte("Wie alt werden wir bis 2050?", "Lebenserwartung bei der Geburt, in Jahren", linien(r["alter"], "Lebenserwartung", 0, 90, 60, VON, BIS, MARKEN))


def sektion_html(d, heute=None):
    """Block für die erste Seite – gleiche Zahlen wie auf laenger.html."""
    jahr = (heute or dt.date.today()).year
    alle = [s for g in d["forschung"]["gruppen"] for s in g["studien"]]
    zaehl = " · ".join(f'{sum(s["stufe"] == k for s in alle)} {n}' for k, (n, _) in STUFEN.items())
    return f"""<style>{leben.CSS}{CSS}</style><section class="sektion lb lj" id="laenger"><div class="wrap"><h2 class="t">Wie lange leben wir? 2000, heute und 2050</h2>
<p class="k">Und wie alt werden Menschen, die heute schon leben?</p>{kennzahlen(d, jahr)}
<div class="zwei">{grafik_alter(d["reihen"])}<div class="wk"><h3>So alt werden Menschen, die heute leben</h3><p class="k">Deutschland, Durchschnitt. Klein darunter: vorsichtig bis optimistisch gerechnet</p>{alters_tabelle(d["kohorten"], (0, 20, 40, 60, 80))}</div></div>
<a class="mehr" href="laenger.html">Alters-Rechner und alle {len(alle)} Forschungen</a><p class="klein">Forschungen: {zaehl}. {HINWEIS} Quellen: <a href="{e(d["kohorten"]["quelle"]["url"])}" target="_blank" rel="noopener">Statistisches Bundesamt</a>, <a href="https://ourworldindata.org" target="_blank" rel="noopener">Our World in Data</a> (UN, WHO).</p></div></section>{leben.JS}"""


def geaendert(r):
    def z(name, key, st, einheit, gut):
        x = r[key]["Deutschland"]["werte"]
        a, b, j = x[VON], x[max(x)], max(x)
        return f'<tr><td>{name}<small style="white-space:normal">{gut}</small></td><td class="z2">{zahl(a, st)}{einheit}</td><td class="z2"><b>{zahl(b, st)}{einheit}</b> <small style="display:inline">({j})</small></td></tr>'
    herz = r["herz"]["Deutschland"]["werte"]
    weniger = zahl((1 - herz[max(herz)] / herz[VON]) * 100)
    return ('<div class="wk"><h3>Was hat sich seit 2000 geändert?</h3><p class="k">Deutschland</p><div class="tb"><table><thead><tr><th>Was</th><th>2000</th><th>Zuletzt</th></tr></thead><tbody>'
            + z("Tote durch Herz und Kreislauf, je 100.000 Menschen", "herz", 0, "", f"{weniger} % weniger. Das ist ein großer Grund, warum wir länger leben")
            + z("Erwachsene, die rauchen", "rauchen", 0, " von 100", "Besser: weniger Krebs und Herzkrankheiten")
            + z("Erwachsene mit starkem Übergewicht", "dick", 0, " von 100", "Schlechter: bremst den Fortschritt")
            + z("Gesunde Lebensjahre", "gesund", 0, " Jahre", "Steigt langsamer als die Lebensdauer: mehr Jahre mit Krankheit") + "</tbody></table></div></div>")


def mit65(k):
    f = lambda g, j: zahl(k["mit65"][g][str(j)][1] - 65)
    return ('<div class="wk"><h3>Wie lange lebt man noch, wenn man 65 ist?</h3><p class="k">Deutschland, Durchschnitt in Jahren</p><div class="tb"><table><thead><tr><th>65 im Jahr</th><th>Mann</th><th>Frau</th></tr></thead><tbody>'
            + "".join(f'<tr><td>{j}</td><td class="z2"><b>noch {f("m", j)} Jahre</b></td><td class="z2"><b>noch {f("w", j)} Jahre</b></td></tr>' for j in (2000, 2026, 2050)) + "</tbody></table></div>"
            '<p class="klein">2026 und 2050 sind Vorhersagen, mittlere Variante.</p></div>')


def rechner(k):
    js = json.dumps({g: [[*x["alt"], x["p100"][1]] for _, x in sorted(k["alter"][g].items(), key=lambda t: int(t[0]))] for g in "mw"}, separators=(",", ":"))
    return f"""<div class="wk" id="rechner"><h3>Wie alt werde ich im Durchschnitt?</h3><p class="k">Alter eingeben. Nichts wird gespeichert oder gesendet</p>
<div class="rech"><label>Mein Alter<input id="lj-a" type="number" min="0" max="95" value="40" inputmode="numeric"></label><label>Geschlecht<select id="lj-g"><option value="m">Mann</option><option value="w">Frau</option></select></label><output id="lj-o" aria-live="polite"></output></div></div>
<script>(function(){{var D={js},a=document.getElementById('lj-a'),g=document.getElementById('lj-g'),o=document.getElementById('lj-o');
function r(){{var n=parseInt(a.value,10),x=D[g.value][n];if(!x||n<0){{o.textContent='Bitte ein Alter von 0 bis 95 eingeben.';return}}
o.innerHTML='Etwa <b>'+Math.round(x[1])+' Jahre</b>, also noch rund '+Math.round(x[1]-n)+' Jahre.<br>Vorsichtig gerechnet '+Math.round(x[0])+', optimistisch '+Math.round(x[2])+'. 100 Jahre alt werden etwa '+Math.round(x[3])+' von 100.'}}
a.addEventListener('input',r);g.addEventListener('change',r);r()}})()</script>"""


def studien_html(f):
    legende = "".join(f'<span><span class="st st-{k}">{n}</span> {t}</span>' for k, (n, t) in STUFEN.items())
    aus = f'<div class="wk" id="forschung"><h3>Alle Forschungen</h3><p class="k">So sicher ist das Ergebnis:</p><div class="stufen">{legende}</div></div>'
    for g in f["gruppen"]:
        aus += (f'<div class="wk fo"><h3>{e(g["name"])}</h3><table><thead><tr><th>Forschung</th><th>Was kam heraus?</th><th>Wie sicher?</th></tr></thead><tbody>' + "".join(
            f'<tr><td><b>{e(s["titel"])}</b><small>{e(s["wer"])}, {s["jahr"]}</small></td><td>{e(s["ergebnis"])} <a href="{e(s["url"])}" target="_blank" rel="noopener">Quelle</a></td>'
            f'<td><span class="st st-{s["stufe"]}">{STUFEN[s["stufe"]][0]}</span></td></tr>' for s in g["studien"]) + "</tbody></table></div>")
    return aus


def baue_seite(d, heute=None):
    tag = heute or dt.date.today()
    r, k = d["reihen"], d["kohorten"]
    bild = lambda key, titel, unter, st, oben, unten=0: karte(titel, unter, linien(r[key], titel, st, oben, unten, VON, BIS, MARKEN))
    return f"""<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>RisikoWerk · Länger leben</title><style>{eg.CSS}{leben.CSS}{CSS}{forschung.STIL}</style></head><body>
<header class="kopfleiste"><div class="in"><a class="marke" href="start.html">RisikoWerk</a>{eg.menue("laenger.html")}</div></header>
<section class="hero"><div class="wrap"><p class="eyebrow">RisikoWerk · Länger leben</p><h1>Wie lange leben wir? 2000 bis 2050.</h1><p class="satz">Was hat sich geändert, wie alt werden Menschen, die heute leben, und was kann die Forschung wirklich?</p>
<div class="status"><span>Zahlen vom <b>{dt.date.fromisoformat(d["stand"]):%d.%m.%Y}</b></span><span>Forschungen <b>{sum(len(g["studien"]) for g in d["forschung"]["gruppen"])}</b></span><span>Seite gebaut <b>{tag:%d.%m.%Y}</b></span></div></div></section>
<section class="sektion lb lj"><div class="wrap">{kennzahlen(d, tag.year)}<div style="height:16px"></div>{rechner(k)}
<div class="zwei">{grafik_alter(r)}<div class="wk"><h3>So alt werden Menschen, die heute leben</h3><p class="k">Deutschland, Durchschnitt. Klein darunter: vorsichtig bis optimistisch gerechnet</p>{alters_tabelle(k)}</div>
{geaendert(r)}{mit65(k)}
{bild("herz", "Wie viele sterben an Herz und Kreislauf?", "Je 100.000 Menschen im Jahr, gleiche Altersmischung", 0, None)}
{bild("gesund", "Wie viele Jahre bleiben wir gesund?", "Gesunde Lebensjahre. 2020 und 2021 drückte Corona die Werte. Für ganz Europa gibt es hier keine Zahl", 0, 75, 50)}</div>
{studien_html(d["forschung"])}
<div class="wk" style="margin-top:16px"><h3>Kurz gesagt</h3><p class="k">Unsere Einschätzung</p><ul><li><b>Bis 2050</b> kommen in Deutschland wahrscheinlich 3 bis 4 Jahre dazu, kein Sprung auf 120.</li><li><b>Am meisten bringt heute</b> das Einfache: nicht rauchen, bewegen, Blutdruck, Gewicht, Vorsorge.</li><li><b>Verjüngung</b> ist spannend, aber bei Menschen noch nicht bewiesen. Klappt sie, kann es mehr werden als hier berechnet.</li></ul></div>
<p class="klein">{HINWEIS} Quellen: <a href="{e(k["quelle"]["url"])}" target="_blank" rel="noopener">{e(k["quelle"]["titel"])}</a> · <a href="https://ourworldindata.org" target="_blank" rel="noopener">Our World in Data</a> (Zahlen von UN und WHO) · Forschungen: Link in jeder Zeile.</p></div></section>{leben.JS}
</body></html>"""


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if "--neu" in argv:
        leben.lade_neu(QUELLEN, DATEI, VON, BIS)
    seite = baue_seite(lade())
    os.makedirs(daten.AUSGABE, exist_ok=True)
    ziel = os.path.join(daten.AUSGABE, "laenger.html")
    with open(ziel + ".tmp", "w", encoding="utf-8") as f:
        f.write(seite)
    os.replace(ziel + ".tmp", ziel)
    print(f"Länger leben 2000–2050: fertig, ausgabe/laenger.html ({len(seite) // 1024} KB)")


if __name__ == "__main__":
    main()
