# -*- coding: utf-8 -*-
"""Gemeinsames Aussehen aller Seiten: „Modernes Dashboard“, Menü links (Regeln: docs/design.md).
STIL steht auf jeder Seite als LETZTES im <style> und überschreibt das alte Aussehen.
    python forschung.py   -> kopiert STIL in die festen Seiten erklaerung.html und agenten/zentrale.html"""
import html
import os
import re

HIER = os.path.dirname(os.path.abspath(__file__))
FESTE_SEITEN = ("erklaerung.html", os.path.join("agenten", "zentrale.html"))
ANFANG, ENDE = "/* FORSCHUNG-STIL ANFANG (aus forschung.py, nicht hier ändern) */", "/* FORSCHUNG-STIL ENDE */"
FIRMEN, MENSCHEN, FAMILIEN = "#b25000", "#1f5fa8", "#a8327a"   # mit dem Farbprüfer getestet
BILD = {"KI + Technik": "🤖", "Gesundheit": "💊", "Energie + Klima": "⚡", "Finanzen": "🏦", "Industrie + Rohstoffe": "🏭",
        "Verkehr + E-Autos": "🚗", "Raumfahrt + Rüstung": "🚀", "Konsum + Handel": "🛒", "Medien + Sport": "🎬",
        "Mehr Geld verdienen": "📈", "Bildung": "🎓", "Immobilien": "🏠"}
EINFACH = {"KI + Technik": "Kluge Computer, Chips und große Rechenzentren", "Gesundheit": "Neue Medikamente und Kliniken",
           "Energie + Klima": "Strom, Öl und weniger Abgase", "Finanzen": "Banken, Geld anlegen und bezahlen",
           "Industrie + Rohstoffe": "Fabriken, Maschinen und Bergbau", "Verkehr + E-Autos": "Autos, Schiffe und Flugzeuge",
           "Raumfahrt + Rüstung": "Raketen, Satelliten und Verteidigung", "Konsum + Handel": "Läden, Essen und Kleidung",
           "Medien + Sport": "Filme, Spiele und Sport-Klubs", "Mehr Geld verdienen": "Mehr Umsatz, mehr Gewinn, mehr für Aktionäre",
           "Bildung": "Schulen, Unis und Forschung", "Immobilien": "Häuser, Büros und Hotels"}

AKZENT = "#0f766e"

STIL = """
:root{--bg:#f5f6f8;--flaeche:#fff;--feld:#f5f6f8;--panel:#fff;--text:#1b1f27;--text2:#5b6473;--linie:#d9dde4;--zart:#e4e7ec;--fein:#e4e7ec;
--blau:#0f766e;--blau-hover:#0b5a54;--link-grau:#0f766e;--schatten:none;--spur:#e9ecf0}
body{background:var(--bg);letter-spacing:0}
h1,h2,h3,.marke,.tb-logo,.logo{font-family:"Segoe UI",system-ui,sans-serif!important;letter-spacing:-.01em!important}
/* Menü: links, auf schmalen Bildschirmen oben */
.kopfleiste,.topbar{background:#fff!important;-webkit-backdrop-filter:none!important;backdrop-filter:none!important;border-bottom:1px solid var(--zart)!important}
.marke,.tb-logo{color:var(--text)!important;font-weight:700}
.nav,.tb-links,.seitenlinks{display:flex!important;gap:4px!important;flex-wrap:nowrap!important;overflow-x:auto;white-space:nowrap}
.nav a,.tb-links a,.seitenlinks a{color:var(--text)!important;opacity:1!important;font-size:14px!important;padding:7px 11px!important;margin:0!important;border:0!important;border-radius:8px;text-decoration:none!important}
.nav a:hover,.tb-links a:hover,.seitenlinks a:hover{background:var(--feld)}
.nav a[aria-current],.tb-links a[aria-current],.seitenlinks a[aria-current]{background:#e3f2f0!important;color:#0b5a54!important;font-weight:600}
.nav a[href$="zentrale.html"],.tb-links a[href$="zentrale.html"],.seitenlinks a[href$="zentrale.html"]{order:8}
.nav a[href$="erklaerung.html"],.tb-links a[href$="erklaerung.html"],.seitenlinks a[href$="erklaerung.html"]{order:9}
@media(min-width:1000px){body{padding-left:220px}
.kopfleiste,.topbar{position:fixed!important;left:0;top:0;bottom:0;width:220px;height:auto!important;border-bottom:0!important;border-right:1px solid var(--zart)!important;overflow-y:auto}
.kopfleiste>div,.topbar>div{display:block!important;height:auto!important;padding:24px 14px!important;margin:0!important;max-width:none!important}
.marke,.tb-logo{display:block;font-size:19px!important;padding:0 11px;margin:0 0 22px!important}
.nav,.tb-links,.seitenlinks{flex-direction:column;align-items:stretch!important;margin:0!important}.nav a,.tb-links a,.seitenlinks a{font-size:15px!important;padding:9px 11px!important}
.wrap,main,header.titel{max-width:1240px!important;padding-left:32px!important;padding-right:32px!important}}
/* Titel und Abstände */
.top,.hero,header.hero,header.titel{text-align:left!important}.hero,header.hero,header.titel,.wrap>.top{padding-top:32px!important;padding-bottom:20px!important}
.top{align-items:flex-start;margin-bottom:14px}
.hero h1,.logo,header.titel h1,.hero .titel2{font-size:30px!important;line-height:1.2!important;font-weight:650!important}
.top .mission,.hero .satz,.hero .lead,header.titel .sub{margin-left:0!important;margin-right:0;max-width:760px;font-size:17px!important}
.hero .status,.status,.sprung{justify-content:flex-start!important;margin-left:0!important}
.sektion{padding:26px 0}.sektion.weiss{background:transparent}.sektion h2{font-size:23px!important}
.card,.kachel,.saeule,.frame,.panel:not([role="dialog"]){border-radius:12px}.card,.kachel,.saeule,.frame{border:1px solid var(--zart);box-shadow:none}
/* Rangliste mit Balken */
.zr{display:grid;grid-template-columns:minmax(150px,260px) minmax(0,1fr) 84px;gap:4px 20px;align-items:center;padding:12px 0;border-top:1px solid var(--zart);text-align:left}
.zr:first-child{border-top:0}.zr b.n{font-size:16px;display:block;font-weight:600}.zr small{color:var(--text2);font-size:13px;font-weight:400}
.zr .bahn{height:12px;background:var(--spur);border-radius:3px;overflow:hidden}.zr .bahn i{display:block;height:100%;background:var(--blau);border-radius:0 3px 3px 0}
.zr .wert{font-size:15px;white-space:nowrap;text-align:right}.zr .wert b{font-size:19px}
.zr .wer{grid-column:2/-1;display:flex;flex-wrap:wrap;gap:2px 18px;font-size:13px;color:var(--text2)}.zr .wer i{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:6px;vertical-align:-1px}
/* Jahres-Tabelle: kräftiger = mehr */
.jt{overflow-x:auto}.jt table{border-collapse:separate;border-spacing:3px;width:100%;font-size:15px}.jt th{font-size:13px;color:var(--text2);font-weight:600;padding:4px}.jt th:first-child,.jt tbody th{text-align:left;white-space:nowrap}
.jt tbody th{color:var(--text);font-weight:400;font-size:15px}.jt td{text-align:center;padding:8px 6px;border-radius:4px;font-variant-numeric:tabular-nums;min-width:46px}
@media(max-width:760px){.jt table{border-spacing:2px;font-size:13px}.jt tbody th{font-size:13px;white-space:normal}.jt td{min-width:0;padding:7px 2px}.hero h1,.logo,header.titel h1,.hero .titel2{font-size:26px!important}.zr{grid-template-columns:minmax(0,1fr) auto}.zr .bahn{grid-column:1/-1;grid-row:2}.zr .wer{grid-column:1/-1}}
"""


def e(x):
    return html.escape("" if x is None else str(x), quote=True)


def von_10(prozent):
    """61 % -> 6. Auf ganze Figuren gerundet; „fast keiner“ bleibt 0."""
    return int(prozent / 10 + 0.5)


def rangliste(zeilen, reihen):
    """Balken-Rangliste: zeilen = [(Thema, [Prozent je Reihe], Mittelwert)], reihen = [(Name, Farbe)]. „6 von 10“ statt Prozent."""
    return "".join(
        f'<div class="zr"><div><b class="n">{e(name)}</b><small>{e(EINFACH.get(name, ""))}</small></div>'
        f'<div class="bahn" title="{mittel:.0f} %"><i style="width:{mittel:.0f}%"></i></div><div class="wert"><b>{von_10(mittel)}</b> von 10</div>'
        '<div class="wer">' + "".join(f'<span title="{p:.0f} %"><i style="background:{r[1]}"></i>{e(r[0])}: {f"{von_10(p)} von 10" if von_10(p) else "fast keine"}</span>' for p, r in zip(proz, reihen)) + "</div></div>"
        for name, proz, mittel in zeilen)


def _hell(rgb):
    f = [(x / 255 / 12.92) if x / 255 <= .03928 else ((x / 255 + .055) / 1.055) ** 2.4 for x in rgb]
    return .2126 * f[0] + .7152 * f[1] + .0722 * f[2]


def feld(wert, groesster):
    """Farbe eines Feldes: von Weiß bis AKZENT; die Schrift ist immer die besser lesbare (hell oder dunkel)."""
    if not wert:
        return "color:var(--text2)"
    a = .12 + .88 * (wert / groesster) ** .5
    rgb = [round(255 + (int(AKZENT[k:k + 2], 16) - 255) * a) for k in (1, 3, 5)]
    h = _hell(rgb)
    weiss = 1.05 / (h + .05) >= (h + .05) / (_hell((27, 31, 39)) + .05)
    return "background:#%02x%02x%02x;color:%s" % (*rgb, "#fff" if weiss else "#1b1f27")


def jahrestabelle(jahre, zeilen):
    """Ziele je Jahr: zeilen = [(Thema, [Anzahl je Jahr])]. Je mehr, desto kräftiger die Farbe."""
    groesster = max((w for _, ws in zeilen for w in ws), default=0) or 1
    return ('<div class="jt"><table><thead><tr><th>Ziel</th>' + "".join(f'<th scope="col">{e(j)}</th>' for j in jahre) + "</tr></thead><tbody>" + "".join(
        f'<tr><th scope="row">{e(name)}</th>' + "".join(f'<td style="{feld(w, groesster)}">{w or "–"}</td>' for w in ws) + "</tr>" for name, ws in zeilen) + "</tbody></table></div>")


def mit_stil(seite):
    """STIL ans Ende des ersten <style>-Blocks setzen (einen alten Stand ersetzen)."""
    seite = re.sub(re.escape(ANFANG) + ".*?" + re.escape(ENDE) + r"\s*", "", seite, flags=re.S)
    return seite.replace("</style>", f"{ANFANG}{STIL}{ENDE}\n</style>", 1)


def main():
    for name in FESTE_SEITEN:
        pfad = os.path.join(HIER, name)
        with open(pfad, encoding="utf-8", newline="") as f:
            alt = f.read()
        nl = "\r\n" if "\r\n" in alt else "\n"
        neu = mit_stil(alt.replace("\r\n", "\n")).replace("\n", nl)
        if neu != alt:
            with open(pfad, "w", encoding="utf-8", newline="") as f:
                f.write(neu)
        print(f"Stil: {name} {'erneuert' if neu != alt else 'ist aktuell'}")


if __name__ == "__main__":
    main()
