"""Schritt 6: Genau 3 Empfehlungen + HTML-Dashboard.

Regeln (aus profil.json):
- 3 Anlagen aus 3 VERSCHIEDENEN Klassen
- keine fast gleichen Anlagen (Korrelation der Monatsrenditen > 0,9 wird übersprungen)
- mindestens eine Wachstums-Anlage und mindestens eine Stabilitäts-Anlage
- Anteile zusammen genau 100 %, Grenzen pro Klasse (z. B. Krypto höchstens 10 %)
Ergebnis: ausgabe/empfehlung.json und ausgabe/bericht.html (ältere Berichte -> ausgabe/archiv/)
"""

import datetime as dt
import html
import math
import os
import shutil

import numpy as np

import bewertung
import daten
import risiko
import szenarien

KLASSEN_INFO = {
    "aktien": {"name": "Aktien & ETFs", "farbe": "#22d3ee", "form": "kreis"},
    "krypto": {"name": "Krypto", "farbe": "#ff4fd8", "form": "raute"},
    "immobilien": {"name": "Immobilien", "farbe": "#a3e635", "form": "quadrat"},
    "anleihen": {"name": "Anleihen", "farbe": "#8b9cff", "form": "dreieck"},
    "gold": {"name": "Gold", "farbe": "#fbbf24", "form": "dreieck_unten"},
}
PAKET_FARBE = "#f8fafc"
BENCH_FARBE = "#7d8fb0"


# ================================================================ Formatierung (deutsch)

def zahl(x, d=1):
    if x is None or (isinstance(x, float) and not math.isfinite(x)):
        return "–"
    if round(x, d) == 0:
        x = 0.0                                  # kein "−0,00"
    s = f"{x:,.{d}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return s.replace("-", "−")


def pct(x, d=1, plus=False):
    if x is None:
        return "–"
    s = zahl(x * 100, d) + " %"
    if plus and x > 0:
        s = "+" + s
    return s


def datum(s):
    """2021-12-27 -> 27.12.2021"""
    s = str(s or "")
    return f"{s[8:10]}.{s[5:7]}.{s[:4]}" if len(s) >= 10 and s[4] == "-" else s


def euro(x):
    return "–" if x is None else zahl(x, 0) + " €"


def e(x):
    return html.escape(str(x), quote=True)


# ================================================================ Auswahl der 3 Empfehlungen

def auswahl(bw, kz, profil):
    regeln = profil["paket_regeln"]
    anzahl = regeln.get("anzahl_empfehlungen", 3)
    max_korr = regeln.get("max_korrelation_zwischen_empfehlungen", 0.9)
    g = profil["score_gewichte"]
    gruppen = [set(regeln.get("mindestens_eine_aus_wachstum", [])),
               set(regeln.get("mindestens_eine_aus_stabilitaet", []))]
    gruppen = [x for x in gruppen if x]
    kandidaten = [t for t in bw["rangliste"] if not bw["anlagen"][t]["ausgeschlossen"]]
    gewaehlt, protokoll, doppelt = [], [], []
    while len(gewaehlt) < anzahl:
        benutzt = {bw["anlagen"][t]["klasse"] for t in gewaehlt}
        offen = [gr for gr in gruppen if not (gr & benutzt)]
        frei = anzahl - len(gewaehlt)
        pool = [t for t in kandidaten if bw["anlagen"][t]["klasse"] not in benutzt]
        # fast gleiche Anlagen (z. B. zwei Gold-Fonds) nie zusammen empfehlen
        sauber = []
        for t in pool:
            zwilling = next((o for o in gewaehlt if (bewertung.korrelation(kz, t, o) or 0) > max_korr), None)
            if zwilling:
                doppelt.append({"ticker": t, "wie": zwilling, "korrelation": bewertung.korrelation(kz, t, zwilling)})
            else:
                sauber.append(t)
        pool = sauber
        if len(offen) >= frei:                       # Pflicht-Gruppen müssen jetzt erfüllt werden
            erlaubt = set().union(*offen)
            pool = [t for t in pool if bw["anlagen"][t]["klasse"] in erlaubt] or pool
        if not pool:
            break
        bester, bester_score = None, -1
        for t in pool:
            teile = dict(bw["anlagen"][t]["teile"])
            if gewaehlt:
                teile["diversifikation"], _ = bewertung.diversifikation(kz, t, gewaehlt)
            s = bewertung.gesamt_score(teile, g)
            if s > bester_score:
                bester, bester_score = t, s
        gewaehlt.append(bester)
        protokoll.append(f"Platz {len(gewaehlt)}: {bester} (Score {bester_score:.1f}) aus {len(pool)} Kandidaten")
    if len(gewaehlt) < anzahl:
        raise SystemExit("FEHLER: Nicht genug geeignete Anlagen aus verschiedenen Klassen gefunden.")
    # Endgültige Scores: Diversifikation gegenüber den anderen beiden Empfehlungen
    final = {}
    for t in gewaehlt:
        teile = dict(bw["anlagen"][t]["teile"])
        teile["diversifikation"], mk = bewertung.diversifikation(kz, t, [o for o in gewaehlt if o != t])
        final[t] = {"teile": teile, "score": round(bewertung.gesamt_score(teile, g), 1), "korr_mittel": mk}
    eindeutig = {d["ticker"]: d for d in doppelt}
    return gewaehlt, final, protokoll, list(eindeutig.values())


def anteile(gewaehlt, bw, kz, final, profil):
    """Anteil ~ Score geteilt durch Wurzel der Schwankung (halbe Risiko-Parität),
    dann Obergrenzen beachten und auf ganze Prozent runden (Summe genau 100)."""
    staerke = profil.get("risiko_ausgleich_staerke", 0.5)
    mn = profil.get("min_anteil_empfehlung", 5)
    roh = np.array([final[t]["score"] / kz["anlagen"][t]["vola_pa"] ** staerke for t in gewaehlt])
    cap = np.array([bw["anlagen"][t]["max_anteil"] for t in gewaehlt], dtype=float)
    hinweise = []
    if cap.sum() < 100:   # Grenzen lassen keine 100 % zu -> weiche Klassengrenzen lockern
        harte = np.array([bw["anlagen"][t]["klasse"] == "krypto" or
                          bw["anlagen"][t]["max_anteil"] < profil["max_anteil_klasse"].get(bw["anlagen"][t]["klasse"], 100)
                          for t in gewaehlt])
        cap = np.where(harte, cap, 100.0)
        hinweise.append("Klassengrenzen gelockert, damit die Summe 100 % erreicht")
    w = roh / roh.sum() * 100
    w = np.maximum(w, mn)
    w = w / w.sum() * 100
    for _ in range(10):                      # Überschuss an die Nicht-Begrenzten verteilen
        ueber = w > cap + 1e-9
        if not ueber.any():
            break
        rest = (w[ueber] - cap[ueber]).sum()
        w[ueber] = cap[ueber]
        frei = w < cap - 1e-9
        if not frei.any():
            break
        w[frei] += rest * w[frei] / w[frei].sum()
    # ganze Prozent, Summe genau 100
    ganz = np.floor(w + 1e-9).astype(int)
    reihenfolge = np.argsort(-(w - ganz))
    i = 0
    while ganz.sum() < 100 and i < 300:
        k = reihenfolge[i % len(w)]
        if ganz[k] < cap[k]:
            ganz[k] += 1
        i += 1
    while ganz.sum() > 100:
        ganz[int(np.argmax(ganz))] -= 1
    assert ganz.sum() == 100, "Anteile ergeben nicht 100 %"
    assert all(ganz[i] <= cap[i] for i in range(len(ganz))), "Obergrenze verletzt"
    return [int(x) for x in ganz], hinweise


# ================================================================ Gesamtpaket

def paket_berechnen(gewaehlt, w, kurse, kz, sz, profil, markt):
    gew = np.array(w, dtype=float) / 100
    reihen = [(kurse[t]["tage"], kurse[t]["preise"]) for t in gewaehlt]
    tage, M = risiko.gemeinsame_tageskurse(reihen)
    R = M[1:] / M[:-1] - 1
    rp = R @ gew
    wert = np.r_[1.0, np.cumprod(1 + rp)]
    k = risiko.kennzahlen(tage, wert, markt)
    hist = {s["name"]: szenarien.historischer_test(tage, wert, s["von"], s["bis"])
            for s in profil["szenarien"]["historisch"]}
    hypo = {}
    for name in sz["anlagen"][gewaehlt[0]]["hypothetisch"]:
        werte = [sz["anlagen"][t]["hypothetisch"].get(name) for t in gewaehlt]
        hypo[name] = float(sum(g * (v or 0) for g, v in zip(gew, werte)))
    mc = profil["monte_carlo"]
    basis = tage >= tage[-1] - np.timedelta64(int(365.25 * mc["jahre"]), "D")
    m = szenarien.monte_carlo(np.diff(np.log(wert[basis])), int(round(k["handelstage_pro_jahr"] * mc["jahre"])),
                              mc["pfade"], mc["blocklaenge_tage"], mc["zufallszahl_start"])
    if m:
        m["basis_von"] = str(tage[basis][0])
    return {"kennzahlen": k, "historisch": hist, "hypothetisch": hypo,
            "schlimmstes": szenarien.schlimmstes(hist, hypo), "monte_carlo": m,
            "tage": tage, "wert": wert}


# ================================================================ Gründe und Gegenargumente

def texte(t, kz, bw, gewaehlt, final):
    z = kz["anlagen"][t]
    b = bw["anlagen"][t]
    teile = final[t]["teile"]
    geeignet = list(bw["rangliste"])
    n = len(geeignet)
    werte = sorted((kz["anlagen"][x]["sharpe"] for x in geeignet), reverse=True)
    platz_sharpe = werte.index(z["sharpe"]) + 1 if z["sharpe"] in werte else None

    pro, contra = [], []
    for c in b.get("chancen", [])[:1]:
        pro.append((0.95, f"Recherche: {c}"))
    pro.append((teile["rendite_pro_risiko"],
                f"Gutes Verhältnis von Ertrag zu Schwankung: Sharpe {zahl(z['sharpe'], 2)} (Platz {platz_sharpe} von {n})"))
    if z["rendite_pa"] > 0:
        pro.append((min(1, z["rendite_pa"] / 0.15) * 0.8,
                    f"Bisher im Schnitt {pct(z['rendite_pa'])} pro Jahr in Euro (über {zahl(z['datenjahre'], 1)} Jahre)"))
    korr = [(bewertung.korrelation(kz, t, o), o) for o in gewaehlt if o != t]
    korr = [(c, o) for c, o in korr if c is not None]
    if korr:
        c, o = min(korr)
        if c < 0.5:
            pro.append((teile["diversifikation"] + 0.2,
                        f"Läuft oft anders als {kz['anlagen'][o]['name']} (Korrelation {zahl(c, 2)}) – das dämpft Verluste im Paket"))
    if teile["absicherung"] >= 0.6:
        pro.append((teile["absicherung"],
                    f"Vergleichsweise kleiner größter Verlust: {pct(z['max_drawdown'], 0)} (viele andere fielen tiefer)"))
    if (z.get("trend_200") or 0) > 0 and (z.get("momentum_12m") or 0) > 0:
        pro.append((teile["trend"] * 0.9,
                    f"Aufwärtstrend: Kurs {pct(z['trend_200'], 0)} über dem 200-Tage-Schnitt, {pct(z['momentum_12m'], 0, True)} in 12 Monaten"))
    if b.get("stimmung", 0) > 0 and b.get("recherche_notiz"):
        pro.append((0.7, f"Positive Markt-Recherche: {b['recherche_notiz']}"))

    for r in b.get("risiken", [])[:1]:
        contra.append((0.95, f"Recherche: {r}"))
    contra.append((1 - teile["absicherung"] + 0.1,
                   f"Größter Verlust bisher {pct(z['max_drawdown'], 0)} (vom {datum(z['drawdown_hoch'])} bis {datum(z['drawdown_tief'])})"))
    if z["vola_pa"] > 0.15:
        contra.append((min(1, z["vola_pa"] / 0.4), f"Starke Schwankungen: typisch ±{pct(z['vola_pa'], 0)} im Jahr"))
    if z["rendite_pa"] < z["risikofrei"]:
        contra.append((0.85, f"Ertrag ({pct(z['rendite_pa'])} p. a.) lag unter dem sicheren Zins (~{pct(z['risikofrei'])})"))
    if (z.get("trend_200") or 0) < 0:
        contra.append((0.7, f"Abwärtstrend: Kurs {pct(z['trend_200'], 0)} unter dem 200-Tage-Schnitt"))
    if z["waehrung_original"] == "USD":
        contra.append((0.4, "Wird in US-Dollar gehandelt – der Wechselkurs schwankt mit (Zahlen hier in Euro)"))
    if b.get("stimmung", 0) < 0 and b.get("recherche_notiz"):
        contra.append((0.8, f"Vorsichtige Markt-Recherche: {b['recherche_notiz']}"))
    if (z.get("trend_200") or 0) > 0.15:
        contra.append((0.6, f"Schon stark gestiegen ({pct(z['trend_200'], 0)} über dem 200-Tage-Schnitt) – Rücksetzer möglich"))

    def top(liste, k):
        gesehen, out = set(), []
        for _, txt in sorted(liste, key=lambda x: -x[0]):
            if txt not in gesehen:
                out.append(txt)
                gesehen.add(txt)
            if len(out) == k:
                break
        return out
    return top(pro, 3), top(contra, 2)


# ================================================================ SVG-Diagramme

def ticks(lo, hi, n=5):
    if hi <= lo:
        hi = lo + 1
    roh = (hi - lo) / n
    mag = 10 ** math.floor(math.log10(roh))
    schritt = next(s * mag for s in (1, 2, 2.5, 5, 10) if s * mag >= roh)
    v = math.ceil(lo / schritt) * schritt
    out = []
    while v <= hi + 1e-9:
        out.append(round(v, 10))
        v += schritt
    return out


def svg_linien(serien, titel_y="Wert (Start = 100)"):
    """serien: Liste von dicts {name, kurz, farbe, x (datetime64[D]), y, dick, gestrichelt}.
    Die erste Serie liefert das Raster für die Maus-Anzeige."""
    W, H, L, R, T, B = 980, 380, 56, 160, 22, 34
    x0 = min(int(s["x"][0].astype(int)) for s in serien)
    x1 = max(int(s["x"][-1].astype(int)) for s in serien)
    ys = np.concatenate([s["y"] for s in serien])
    y0, y1 = float(np.nanmin(ys)), float(np.nanmax(ys))
    pad = (y1 - y0) * 0.06
    y0, y1 = y0 - pad, y1 + pad
    fx = lambda d: L + (d - x0) / max(x1 - x0, 1) * (W - L - R)
    fy = lambda v: T + (1 - (v - y0) / (y1 - y0)) * (H - T - B)
    o = [f'<svg viewBox="0 0 {W} {H}" class="chart" role="img" aria-label="Kursverlauf">']
    for v in ticks(y0, y1, 6):
        y = fy(v)
        o.append(f'<line x1="{L}" x2="{W-R}" y1="{y:.1f}" y2="{y:.1f}" class="grid"/>'
                 f'<text x="{L-8}" y="{y+4:.1f}" class="ax" text-anchor="end">{zahl(v, 0)}</text>')
    jahr0 = int(str(np.datetime64(x0, "D"))[:4])
    jahr1 = int(str(np.datetime64(x1, "D"))[:4])
    for j in range(jahr0 + 1, jahr1 + 1):
        x = fx(int(np.datetime64(f"{j}-01-01").astype(int)))
        o.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{T}" y2="{H-B}" class="grid v"/>'
                 f'<text x="{x:.1f}" y="{H-B+18}" class="ax" text-anchor="middle">{j}</text>')
    if y0 < 100 < y1:
        o.append(f'<line x1="{L}" x2="{W-R}" y1="{fy(100):.1f}" y2="{fy(100):.1f}" class="base"/>')
    o.append(f'<text x="{L}" y="{T-8}" class="ax">{e(titel_y)}</text>')
    labels = []
    for s in reversed(serien):                 # Paket (erste Serie) zuletzt = oben
        xs = s["x"].astype(int)
        pts = " ".join(f"{fx(d):.1f},{fy(v):.1f}" for d, v in zip(xs, s["y"]) if np.isfinite(v))
        dash = ' stroke-dasharray="6 5"' if s.get("gestrichelt") else ' filter="url(#glow)"'
        o.append(f'<polyline points="{pts}" fill="none" stroke="{s["farbe"]}" stroke-width="{s.get("dick", 2)}"'
                 f' stroke-linejoin="round" stroke-linecap="round"{dash}/>')
        labels.append([fy(s["y"][-1]), s])
    labels.sort(key=lambda a: a[0])
    for i in range(1, len(labels)):            # Endbeschriftungen nicht überlappen lassen
        if labels[i][0] - labels[i - 1][0] < 15:
            labels[i][0] = labels[i - 1][0] + 15
    for y, s in labels:
        xe, ye = fx(int(s["x"][-1].astype(int))), fy(s["y"][-1])
        o.append(f'<circle cx="{xe:.1f}" cy="{ye:.1f}" r="3.5" fill="{s["farbe"]}"/>'
                 f'<line x1="{xe+4:.1f}" y1="{ye:.1f}" x2="{W-R+8:.1f}" y2="{y:.1f}" stroke="{s["farbe"]}" stroke-opacity=".45"/>'
                 f'<text x="{W-R+12:.1f}" y="{y+4:.1f}" class="lbl">{e(s["kurz"])} {zahl(s["y"][-1], 0)}</text>')
    raster = serien[0]["x"].astype(int)
    pos = raster[::max(1, len(raster) // 120)]
    for i, d in enumerate(pos):
        xa = fx(d)
        breite = (fx(pos[i + 1]) - xa) if i + 1 < len(pos) else (fx(pos[i]) - fx(pos[i - 1]) if i else 4)
        zeilen = [str(np.datetime64(int(d), "D"))]
        for s in serien:
            j = np.searchsorted(s["x"].astype(int), d, side="right") - 1
            if j >= 0:
                zeilen.append(f"{s['kurz']}: {zahl(s['y'][j], 1)}")
        o.append(f'<rect x="{xa - breite/2:.1f}" y="{T}" width="{max(breite, 1):.1f}" height="{H-T-B}" class="hit"'
                 f' data-x="{xa:.1f}" data-tip="{e(chr(10).join(zeilen))}"/>')
    o.append(f'<line class="xhair" x1="0" x2="0" y1="{T}" y2="{H-B}"/></svg>')
    return "".join(o)


def form_svg(form, x, y, r, farbe, extra=""):
    if form == "kreis":
        return f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{farbe}" {extra}/>'
    if form == "quadrat":
        return f'<rect x="{x-r*0.9:.1f}" y="{y-r*0.9:.1f}" width="{r*1.8:.1f}" height="{r*1.8:.1f}" fill="{farbe}" {extra}/>'
    if form == "raute":
        pts = f"{x:.1f},{y-r*1.3:.1f} {x+r*1.3:.1f},{y:.1f} {x:.1f},{y+r*1.3:.1f} {x-r*1.3:.1f},{y:.1f}"
    elif form == "dreieck":
        pts = f"{x:.1f},{y-r*1.25:.1f} {x+r*1.15:.1f},{y+r*0.85:.1f} {x-r*1.15:.1f},{y+r*0.85:.1f}"
    else:
        pts = f"{x:.1f},{y+r*1.25:.1f} {x+r*1.15:.1f},{y-r*0.85:.1f} {x-r*1.15:.1f},{y-r*0.85:.1f}"
    return f'<polygon points="{pts}" fill="{farbe}" {extra}/>'


def svg_karte(kz, bw, gewaehlt):
    """Risiko-Rendite-Karte. Sehr wilde Anlagen (Schwankung > 50 %) stehen
    in einer eigenen Zone rechts, damit der Rest lesbar bleibt."""
    W, H, L, R, T, B = 980, 470, 62, 14, 22, 46
    ZONE, GRENZE = 120, 0.50
    pts = [(t, z["vola_pa"], z["rendite_pa"], z["klasse"]) for t, z in kz["anlagen"].items()]
    normal = [p for p in pts if p[1] <= GRENZE] or pts
    x0, x1 = 0.0, max(0.30, max(p[1] for p in normal) * 1.08)
    ys = [p[2] for p in normal]
    y0, y1 = min(ys + [0]) - 0.02, max(ys) + 0.03
    plot_r = W - R - ZONE
    fx = lambda v: L + (v - x0) / (x1 - x0) * (plot_r - L)
    fy = lambda v: T + (1 - (min(max(v, y0), y1) - y0) / (y1 - y0)) * (H - T - B)
    o = [f'<svg viewBox="0 0 {W} {H}" class="chart" role="img" aria-label="Risiko-Rendite-Karte">']
    for v in ticks(y0, y1, 6):
        y = fy(v)
        o.append(f'<line x1="{L}" x2="{plot_r}" y1="{y:.1f}" y2="{y:.1f}" class="grid"/>'
                 f'<text x="{L-8}" y="{y+4:.1f}" class="ax" text-anchor="end">{zahl(v*100, 0)} %</text>')
    for v in ticks(x0, x1, 6):
        x = fx(v)
        o.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{T}" y2="{H-B}" class="grid v"/>'
                 f'<text x="{x:.1f}" y="{H-B+18}" class="ax" text-anchor="middle">{zahl(v*100, 0)} %</text>')
    o.append(f'<line x1="{L}" x2="{plot_r}" y1="{fy(0):.1f}" y2="{fy(0):.1f}" class="base"/>')
    zx = plot_r + 12 + (ZONE - 12) / 2
    o.append(f'<rect x="{plot_r+12}" y="{T}" width="{ZONE-12}" height="{H-T-B}" class="zone"/>'
             f'<text x="{zx}" y="{H-B+18}" class="ax" text-anchor="middle">über 50 %</text>'
             f'<text x="{zx}" y="{T+14}" class="ax" text-anchor="middle">EXTREM-ZONE</text>')
    o.append(f'<text x="{(L+plot_r)/2}" y="{H-6}" class="ax" text-anchor="middle">Schwankung pro Jahr (Risiko) →</text>'
             f'<text transform="translate(14 {(T+H-B)/2}) rotate(-90)" class="ax" text-anchor="middle">Rendite pro Jahr (in Euro) →</text>')
    reihenfolge = sorted(pts, key=lambda p: (p[0] not in gewaehlt, -(bw["anlagen"][p[0]].get("score") or 0)))
    lage, boxen = {}, []
    extrem = sorted([p for p in pts if p[1] > GRENZE], key=lambda p: -p[2])
    for t, vx, vy, kl in pts:
        if vx > GRENZE:          # in der Extrem-Zone gleichmäßig untereinander
            i = [p[0] for p in extrem].index(t)
            lage[t] = (zx - 30, T + 40 + i * ((H - T - B - 60) / max(len(extrem), 1)))
        else:
            lage[t] = (fx(vx), fy(vy))
        x, y = lage[t]
        boxen.append((x - 6, y - 6, x + 6, y + 6))
    for t, vx, vy, kl in reihenfolge:
        x, y = lage[t]
        info = KLASSEN_INFO[kl]
        gew = t in gewaehlt
        tip = (f"{t} · {kz['anlagen'][t]['name']}\nKlasse: {info['name']}\nRendite p. a.: {pct(vy)}\n"
               f"Schwankung p. a.: {pct(vx)}\nScore: {zahl(bw['anlagen'][t].get('score'), 1)}"
               + ("\nEMPFOHLEN" if gew else ""))
        if gew:
            o.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="13" fill="none" stroke="{info["farbe"]}" stroke-width="2" class="pulsring" filter="url(#glow)"/>')
        o.append(form_svg(info["form"], x, y, 6.5 if gew else 5.5, info["farbe"],
                          f'stroke="#05080f" stroke-width="1.5" data-tip="{e(tip)}" class="punkt"'))
        if vx > GRENZE:
            text = f"{t.replace('-USD', '')} {zahl(vx*100, 0)}|{zahl(vy*100, 0)} %"
            o.append(f'<text x="{x+11:.1f}" y="{y+4:.1f}" class="lbl {"strong" if gew else "dim"}">{e(text)}</text>')
            continue
        text = t.replace("-USD", "")
        bw_ = 6.6 * len(text) + 4
        for dx, dy, anker in ((9, -6, "start"), (9, 14, "start"), (-9, -6, "end"), (-9, 14, "end"),
                              (0, -13, "middle"), (0, 23, "middle")):
            bx0 = x + dx if anker == "start" else (x + dx - bw_ if anker == "end" else x - bw_ / 2)
            box = (bx0, y + dy - 11, bx0 + bw_, y + dy + 2)
            if box[2] > plot_r or box[0] < L:
                continue
            if all(box[2] < b[0] or box[0] > b[2] or box[3] < b[1] or box[1] > b[3] for b in boxen):
                boxen.append(box)
                o.append(f'<text x="{x+dx:.1f}" y="{y+dy:.1f}" class="lbl {"strong" if gew else "dim"}" text-anchor="{anker}">{e(text)}</text>')
                break
    o.append("</svg>")
    return "".join(o)


def farbe_korr(v):
    """Kalt (cyan, gegenläufig) – neutral (dunkel) – heiß (rot-pink, gleichlaufend)."""
    if v is None:
        return "#141c2c"
    neutral = np.array([0x1a, 0x24, 0x38])
    ziel = np.array([0xff, 0x4d, 0x6d]) if v > 0 else np.array([0x22, 0xd3, 0xee])
    c = (neutral + (ziel - neutral) * min(1.0, abs(v)) ** 0.9).round().astype(int)
    return "#%02x%02x%02x" % tuple(c)


def svg_heatmap(kz, gewaehlt):
    ordnung = list(KLASSEN_INFO)
    tk = sorted(kz["korrelation"]["ticker"], key=lambda t: (ordnung.index(kz["anlagen"][t]["klasse"]), t))
    n = len(tk)
    Z, L, T = 22, 84, 76
    W, H = L + n * Z + 40, T + n * Z + 56
    o = [f'<svg viewBox="0 0 {W} {H}" class="chart heat" role="img" aria-label="Korrelations-Heatmap">']
    for i, a in enumerate(tk):
        kl = kz["anlagen"][a]["klasse"]
        cls = "lbl strong" if a in gewaehlt else "lbl dim"
        kurz = e(a.replace("-USD", ""))
        o.append(f'<text x="{L-9}" y="{T+i*Z+Z/2+4}" class="{cls}" text-anchor="end">{kurz}</text>'
                 f'<rect x="{L-6}" y="{T+i*Z+3}" width="3" height="{Z-6}" fill="{KLASSEN_INFO[kl]["farbe"]}"/>'
                 f'<text transform="translate({L+i*Z+Z/2+3} {T-7}) rotate(-60)" class="{cls}">{kurz}</text>')
        for k, b in enumerate(tk):
            v = bewertung.korrelation(kz, a, b)
            tip = f"{a} ↔ {b}\nKorrelation: {zahl(v, 2) if v is not None else 'zu wenig Daten'}"
            o.append(f'<rect x="{L+k*Z+1}" y="{T+i*Z+1}" width="{Z-2}" height="{Z-2}" rx="2" fill="{farbe_korr(v)}" '
                     f'data-tip="{e(tip)}" class="zelle"/>')
    for a in gewaehlt:
        if a in tk:
            i = tk.index(a)
            o.append(f'<rect x="{L}" y="{T+i*Z}" width="{n*Z}" height="{Z}" class="rahmen"/>'
                     f'<rect x="{L+i*Z}" y="{T}" width="{Z}" height="{n*Z}" class="rahmen"/>')
    ly, lw = T + n * Z + 18, min(320, n * Z)
    for j in range(60):
        o.append(f'<rect x="{L + j*lw/60:.1f}" y="{ly}" width="{lw/60+0.6:.1f}" height="10" fill="{farbe_korr(-1 + 2*j/59)}"/>')
    o.append(f'<text x="{L}" y="{ly+26}" class="ax">−1 gegenläufig</text>'
             f'<text x="{L+lw/2}" y="{ly+26}" class="ax" text-anchor="middle">0</text>'
             f'<text x="{L+lw}" y="{ly+26}" class="ax" text-anchor="end">+1 gleichlaufend</text></svg>')
    return "".join(o)


def svg_faecher(mc, start, jahre):
    W, H, L, R, T, B = 620, 360, 78, 150, 16, 34
    f = mc["faecher"]
    xs = np.array(f["anteil_jahr"]) * jahre
    werte = {k: np.array(f[k]) * start for k in ("p5", "p25", "p50", "p75", "p95")}
    y0 = min(werte["p5"].min(), start) * 0.92
    y1 = werte["p95"].max() * 1.04
    fx = lambda v: L + v / jahre * (W - L - R)
    fy = lambda v: T + (1 - (v - y0) / (y1 - y0)) * (H - T - B)
    o = [f'<svg viewBox="0 0 {W} {H}" class="chart" role="img" aria-label="Monte-Carlo-Fächer">']
    for v in ticks(y0, y1, 6):
        y = fy(v)
        o.append(f'<line x1="{L}" x2="{W-R}" y1="{y:.1f}" y2="{y:.1f}" class="grid"/>'
                 f'<text x="{L-8}" y="{y+4:.1f}" class="ax" text-anchor="end">{zahl(v, 0)} €</text>')
    for j in range(0, jahre + 1):
        o.append(f'<text x="{fx(j):.1f}" y="{H-B+18}" class="ax" text-anchor="middle">{"heute" if j == 0 else f"{j} J."}</text>')

    def band(a, b, klasse):
        oben = " ".join(f"{fx(x):.1f},{fy(v):.1f}" for x, v in zip(xs, werte[b]))
        unten = " ".join(f"{fx(x):.1f},{fy(v):.1f}" for x, v in zip(xs[::-1], werte[a][::-1]))
        return f'<polygon points="{oben} {unten}" class="{klasse}"/>'
    o.append(band("p5", "p95", "band1"))
    o.append(band("p25", "p75", "band2"))
    o.append(f'<line x1="{L}" x2="{W-R}" y1="{fy(start):.1f}" y2="{fy(start):.1f}" class="base"/>'
             f'<text x="{L+6}" y="{fy(start)+16:.1f}" class="ax">Einsatz {euro(start)}</text>')
    med = " ".join(f"{fx(x):.1f},{fy(v):.1f}" for x, v in zip(xs, werte["p50"]))
    o.append(f'<polyline points="{med}" fill="none" stroke="#22d3ee" stroke-width="2.5" filter="url(#glow)"/>')
    labels = [[fy(werte["p95"][-1]), "Gut (95 %)", werte["p95"][-1]],
              [fy(werte["p50"][-1]), "Mitte", werte["p50"][-1]],
              [fy(werte["p5"][-1]), "Schlecht (5 %)", werte["p5"][-1]]]
    for i in range(1, 3):
        if labels[i][0] - labels[i - 1][0] < 30:
            labels[i][0] = labels[i - 1][0] + 30
    for y, name, v in labels:
        o.append(f'<text x="{W-R+10}" y="{y:.1f}" class="ax">{name}</text>'
                 f'<text x="{W-R+10}" y="{y+14:.1f}" class="lbl strong">{euro(v)}</text>')
    bw_ = (W - L - R) / max(len(xs) - 1, 1)
    for i, x in enumerate(xs):
        xa = fx(x)
        monate = int(round(x * 12))
        tip = (f"nach {monate // 12} J. {monate % 12} Mon.\nGut (95 %): {euro(werte['p95'][i])}\n"
               f"Eher gut (75 %): {euro(werte['p75'][i])}\nMitte (50 %): {euro(werte['p50'][i])}\n"
               f"Eher schlecht (25 %): {euro(werte['p25'][i])}\nSchlecht (5 %): {euro(werte['p5'][i])}")
        o.append(f'<rect x="{xa-bw_/2:.1f}" y="{T}" width="{bw_:.1f}" height="{H-T-B}" class="hit" data-x="{xa:.1f}" data-tip="{e(tip)}"/>')
    o.append(f'<line class="xhair" x1="0" x2="0" y1="{T}" y2="{H-B}"/></svg>')
    return "".join(o)


def svg_gauge(wert, max_wert=0.40):
    """Rundes Messgerät (270°) für die Schwankung des Pakets."""
    cx, cy, r = 110, 104, 84

    def punkt(anteil, rr=r):
        w = math.pi * (0.75 + 1.5 * anteil)
        return cx + rr * math.cos(w), cy + rr * math.sin(w)

    def bogen(a, b, farbe, breite, extra="", rr=r):
        x0, y0 = punkt(a, rr)
        x1, y1 = punkt(b, rr)
        gross = 1 if (b - a) * 270 > 180 else 0
        return (f'<path d="M{x0:.1f},{y0:.1f} A{rr},{rr} 0 {gross} 1 {x1:.1f},{y1:.1f}" fill="none" '
                f'stroke="{farbe}" stroke-width="{breite}" stroke-linecap="round" {extra}/>')
    a = max(0.005, min(1.0, wert / max_wert))
    if wert < 0.08:
        farbe, wort = "#34d399", "RUHIG"
    elif wert < 0.15:
        farbe, wort = "#fbbf24", "MITTEL"
    else:
        farbe, wort = "#ff5d6c", "WILD"
    o = ['<svg viewBox="0 0 220 200" class="gauge" role="img" aria-label="Schwankung des Pakets">', bogen(0, 1, "#1a2438", 14)]
    for lo, hi, c in ((0, 0.08, "#34d399"), (0.08, 0.15, "#fbbf24"), (0.15, max_wert, "#ff5d6c")):
        o.append(bogen(lo / max_wert, hi / max_wert, c, 3, 'stroke-opacity=".7" stroke-linecap="butt"', r + 13))
    o.append(bogen(0, a, farbe, 14, 'filter="url(#glow)"'))
    for v in (0, 0.1, 0.2, 0.3, 0.4):
        x, y = punkt(v / max_wert, r - 24)
        o.append(f'<text x="{x:.1f}" y="{y+4:.1f}" class="ax" text-anchor="middle">{int(v*100)}</text>')
    o.append(f'<text x="{cx}" y="{cy+8}" class="gauge-wert" text-anchor="middle">{zahl(wert*100, 1)} %</text>'
             f'<text x="{cx}" y="{cy+30}" class="gauge-wort" text-anchor="middle" fill="{farbe}">{wort}</text>'
             f'<text x="{cx}" y="{cy+86}" class="ax" text-anchor="middle">Schwankung pro Jahr</text></svg>')
    return "".join(o)


KLASSEN_ICON = {
    "aktien": '<path d="M4 26 L12 17 L18 21 L28 8" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/><path d="M22 8 H28 V14" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"/>',
    "krypto": '<circle cx="16" cy="16" r="12" fill="none" stroke="currentColor" stroke-width="2.4"/><text x="16" y="21.5" text-anchor="middle" font-size="15" font-weight="700" fill="currentColor">₿</text>',
    "immobilien": '<path d="M5 15 L16 6 L27 15 V27 H5 Z" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linejoin="round"/><rect x="13" y="18" width="6" height="9" fill="currentColor"/>',
    "anleihen": '<path d="M16 4 L27 8 V16 C27 22 22 26 16 28 C10 26 5 22 5 16 V8 Z" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linejoin="round"/><path d="M11 16 L15 20 L21 12" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/>',
    "gold": '<path d="M4 25 L8 16 H24 L28 25 Z" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linejoin="round"/><path d="M10 15 L13 8 H19 L22 15" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linejoin="round"/>',
}


def icon(klasse):
    return f'<svg viewBox="0 0 32 32" class="icon" aria-hidden="true">{KLASSEN_ICON.get(klasse, "")}</svg>'


# ================================================================ HTML

CSS = """
:root{--bg:#05080f;--panel:#0a1120;--panel2:#0e182b;--line:#1c2a44;--text:#e8f1ff;--text2:#a9bbd6;--muted:#8193b3;
--cyan:#22d3ee;--magenta:#ff4fd8;--lime:#a3e635;--amber:#fbbf24;--violet:#8b9cff;--red:#ff5d6c;--green:#34d399;
--mono:Consolas,"Cascadia Mono","Courier New",monospace;--sans:"Segoe UI","Segoe UI Variable",Tahoma,Arial,sans-serif}
*{box-sizing:border-box}
html{background:var(--bg)}
body{margin:0;color:var(--text);font:15px/1.5 var(--sans);min-height:100vh;
background:radial-gradient(1200px 600px at 15% -10%,rgba(34,211,238,.12),transparent 60%),
radial-gradient(900px 500px at 100% 0%,rgba(255,79,216,.10),transparent 60%),
linear-gradient(rgba(34,211,238,.045) 1px,transparent 1px) 0 0/32px 32px,
linear-gradient(90deg,rgba(34,211,238,.045) 1px,transparent 1px) 0 0/32px 32px,var(--bg)}
body::after{content:"";position:fixed;inset:0;pointer-events:none;z-index:50;
background:repeating-linear-gradient(0deg,rgba(255,255,255,.022) 0 1px,transparent 1px 3px)}
.wrap{max-width:1240px;margin:0 auto;padding:22px 20px 60px}
h2{font:700 15px/1.2 var(--mono);letter-spacing:.22em;text-transform:uppercase;color:var(--cyan);margin:44px 0 14px;
text-shadow:0 0 10px rgba(34,211,238,.6);display:flex;align-items:center;gap:12px}
h2::before{content:"";width:10px;height:10px;background:var(--cyan);box-shadow:0 0 10px var(--cyan);transform:rotate(45deg);flex:none}
h2::after{content:"";flex:1;height:1px;background:linear-gradient(90deg,rgba(34,211,238,.6),transparent)}
h2 small{font:400 13px var(--sans);letter-spacing:0;text-transform:none;color:var(--text2);text-shadow:none}
h3.titel{font:700 12.5px var(--mono);letter-spacing:.16em;text-transform:uppercase;color:var(--cyan);margin:0 0 8px}
.cut{--c:14px;clip-path:polygon(var(--c) 0,100% 0,100% calc(100% - var(--c)),calc(100% - var(--c)) 100%,0 100%,0 var(--c))}
.frame{padding:1px;background:linear-gradient(135deg,var(--k,var(--cyan)),rgba(120,150,200,.18) 30%,rgba(120,150,200,.18) 70%,var(--k,var(--cyan)))}
.frame>.inner{background:linear-gradient(180deg,var(--panel2),var(--panel));padding:18px 20px;height:100%}
.glow{filter:drop-shadow(0 0 9px color-mix(in srgb,var(--k,var(--cyan)) 30%,transparent))}
.top{display:grid;grid-template-columns:1fr auto;gap:16px;align-items:end;margin-bottom:16px}
.logo{font:800 46px/1 var(--mono);letter-spacing:.18em;color:#fff;margin:0;
text-shadow:0 0 6px rgba(34,211,238,.9),0 0 22px rgba(34,211,238,.55),0 0 44px rgba(255,79,216,.35)}
.logo span{color:var(--cyan)}
.mission{font:600 14px var(--mono);letter-spacing:.28em;color:var(--magenta);text-transform:uppercase;margin-top:10px;text-shadow:0 0 8px rgba(255,79,216,.6)}
.zeit{text-align:right;font:13px var(--mono);color:var(--text2)}
.zentrale{display:inline-block;margin-top:6px;color:var(--magenta);text-decoration:none;font:700 12px var(--mono);letter-spacing:.14em;
text-transform:uppercase;border:1px solid rgba(255,79,216,.5);padding:2px 8px}
.zentrale:hover{background:rgba(255,79,216,.12);text-shadow:0 0 8px var(--magenta)}
.zeit b{display:block;font-size:24px;color:var(--text);letter-spacing:.08em}
.status{font:13px var(--mono);color:var(--text2);letter-spacing:.04em;display:flex;flex-wrap:wrap;gap:6px 22px;align-items:center}
.status .on{color:var(--green);text-shadow:0 0 8px var(--green);font-weight:700}
.status .on::before{content:"● ";animation:blink 1.6s infinite}
.status b{color:var(--text)}
.summe{margin:18px 0 4px;font:700 16px var(--mono);color:var(--text);letter-spacing:.03em}
.summe .ok{color:var(--green);text-shadow:0 0 8px var(--green)}
.karten{display:grid;grid-template-columns:repeat(3,1fr);gap:20px;align-items:stretch}
.karte .inner{padding:18px 18px 16px;display:flex;flex-direction:column;gap:12px}
.karte.nr1{animation:puls 3.2s ease-in-out infinite}
.kopf{display:flex;align-items:center;gap:12px}
.rang{font:800 21px var(--mono);color:#05080f;background:var(--k);width:54px;height:46px;display:grid;place-items:center;flex:none;
clip-path:polygon(25% 0,75% 0,100% 50%,75% 100%,25% 100%,0 50%)}
.icon{width:34px;height:34px;color:var(--k);filter:drop-shadow(0 0 6px var(--k));flex:none}
.klasse{font:700 12px var(--mono);letter-spacing:.16em;text-transform:uppercase;color:var(--k)}
.lvl{margin-left:auto;text-align:right;font:11px var(--mono);color:var(--text2);letter-spacing:.14em}
.lvl b{display:block;font-size:28px;line-height:1.05;color:var(--text);letter-spacing:0;text-shadow:0 0 10px var(--k)}
.name{font:700 20px/1.25 var(--sans);margin:0}
.ticker{font:12.5px var(--mono);color:var(--muted)}
.anteil{display:flex;align-items:center;gap:12px;border-top:1px solid var(--line);border-bottom:1px solid var(--line);padding:8px 0}
.anteil b{font:800 50px/1 var(--mono);color:var(--k);text-shadow:0 0 16px color-mix(in srgb,var(--k) 70%,transparent)}
.anteil span{font-size:13px;color:var(--text2)}
.stats{display:grid;gap:7px}
.stat{display:grid;grid-template-columns:112px 1fr 30px;gap:8px;align-items:center;font-size:12.5px;color:var(--text2)}
.bar{height:9px;background:#141e33;clip-path:polygon(0 0,100% 0,calc(100% - 5px) 100%,0 100%)}
.bar i{display:block;height:100%;background:linear-gradient(90deg,color-mix(in srgb,var(--k) 45%,transparent),var(--k))}
.stat em{font:700 12.5px var(--mono);font-style:normal;color:var(--text);text-align:right}
.mini{display:grid;grid-template-columns:1fr 1fr;gap:7px 14px;font-size:12px;color:var(--text2)}
.mini b{display:block;font:700 15px var(--mono);color:var(--text)}
.box{background:rgba(255,255,255,.03);border-left:3px solid var(--k,var(--cyan));padding:8px 11px}
.box h4{margin:0 0 4px;font:700 11.5px var(--mono);letter-spacing:.18em;text-transform:uppercase;color:var(--text2)}
.box.schaden{--k:var(--red)}
.hp{height:10px;background:rgba(255,93,108,.28);margin:6px 0 3px;position:relative;clip-path:polygon(0 0,100% 0,calc(100% - 6px) 100%,0 100%)}
.hp i{position:absolute;inset:0 auto 0 0;background:linear-gradient(90deg,#15803d,var(--green))}
.liste{margin:0;padding:0;list-style:none;font-size:13.5px}
.liste li{padding:3px 0 3px 20px;position:relative}
.liste.plus li::before{content:"▲";position:absolute;left:1px;color:var(--lime);font-size:10px;top:7px}
.liste.minus li::before{content:"▼";position:absolute;left:1px;color:var(--red);font-size:10px;top:7px}
.liste.punkte li::before{content:"◆";position:absolute;left:1px;color:var(--k,var(--cyan));font-size:10px;top:7px}
.notiz{font-size:12.5px;color:var(--muted)}
.paket{display:grid;grid-template-columns:240px 1fr;gap:22px;align-items:center}
.gauge{width:230px;height:auto;display:block;margin:0 auto}
.gauge-wert{font:800 30px var(--mono);fill:var(--text)}
.gauge-wort{font:700 13px var(--mono);letter-spacing:.3em}
.gauge .ax{fill:var(--text2);font:11px var(--mono)}
.werte{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:10px}
.wert{background:rgba(255,255,255,.03);padding:9px 12px;border-left:2px solid var(--line)}
.wert small{display:block;color:var(--text2);font-size:12px}
.wert b{font:700 20px var(--mono)}
.health{grid-column:1/-1}
.health .hp{height:16px}
.korr{border-collapse:collapse;font:13px var(--mono);margin-top:4px}
.korr td,.korr th{padding:4px 10px;border:1px solid var(--line);text-align:center}
.chart{width:100%;height:auto;display:block}
.chart .grid{stroke:#1a2740;stroke-width:1}
.chart .grid.v{stroke-dasharray:2 4}
.chart .base{stroke:#56698c;stroke-width:1;stroke-dasharray:4 4}
.chart .ax{fill:var(--text2);font:12px var(--mono)}
.chart .lbl{fill:var(--text);font:12px var(--mono)}
.chart .lbl.dim{fill:var(--text2);font-size:11px}
.chart .lbl.strong{font-weight:700;fill:#fff}
.chart .hit{fill:transparent;cursor:crosshair}
.chart .xhair{stroke:rgba(232,241,255,.55);stroke-width:1;opacity:0;pointer-events:none}
.chart .zone{fill:rgba(255,79,216,.06);stroke:rgba(255,79,216,.35);stroke-dasharray:4 4}
.chart .band1{fill:rgba(34,211,238,.12);stroke:rgba(34,211,238,.35)}
.chart .band2{fill:rgba(34,211,238,.24)}
.chart .punkt,.chart .zelle{cursor:pointer}
.chart .zelle:hover,.chart .punkt:hover{stroke:#fff;stroke-width:1.5}
.chart .rahmen{fill:none;stroke:rgba(255,255,255,.5);stroke-width:1;pointer-events:none}
.legende{display:flex;flex-wrap:wrap;gap:6px 18px;font-size:13px;color:var(--text2);margin:0 0 8px}
.legende span{display:inline-flex;align-items:center;gap:6px}
.legende svg{width:14px;height:14px}
.erkl{font-size:13px;color:var(--text2);margin:8px 0 0}
.zwei{display:grid;grid-template-columns:1fr 1fr;gap:18px}
.abstand{height:18px}
.tabwrap{overflow-x:auto}
table.alle{width:100%;border-collapse:collapse;font-size:13px;white-space:nowrap}
table.alle th{position:sticky;top:0;background:#0f1b30;color:var(--cyan);font:700 11px var(--mono);letter-spacing:.08em;
text-transform:uppercase;text-align:right;padding:8px;border-bottom:1px solid var(--cyan);cursor:pointer;user-select:none}
table.alle th:nth-child(-n+4){text-align:left}
table.alle td{padding:6px 8px;border-bottom:1px solid var(--line);text-align:right;font-family:var(--mono)}
table.alle td:nth-child(-n+4){text-align:left;font-family:var(--sans)}
table.alle tr:hover td{background:rgba(34,211,238,.07)}
table.alle tr.empf td{background:rgba(163,230,53,.08)}
table.alle tr.aus td{color:var(--muted)}
.neg{color:#ff8a95}.pos{color:#86efac}
.tag{display:inline-block;padding:1px 7px;font:700 11px var(--mono);letter-spacing:.06em;border:1px solid currentColor}
.dot{display:inline-block;width:9px;height:9px;margin-right:7px;transform:rotate(45deg)}
.rech{display:grid;grid-template-columns:repeat(auto-fit,minmax(360px,1fr));gap:16px}
.rech h3{margin:0 0 6px;font:700 14px var(--mono);letter-spacing:.14em;text-transform:uppercase;color:var(--k)}
.rech h4{margin:10px 0 2px;font:700 11.5px var(--mono);letter-spacing:.14em;text-transform:uppercase;color:var(--text2)}
.rech p{margin:6px 0;font-size:13.5px}
.rech ul{margin:4px 0;padding-left:18px;font-size:13px}
.rech a{color:var(--cyan);text-decoration:none;word-break:break-word}
.rech a:hover{text-decoration:underline}
.warn{color:var(--amber);font-size:12.5px}
.ok2{color:var(--green);font-size:12.5px}
.leer{color:var(--muted)}
.system{margin-top:40px;font:13.5px/1.65 var(--mono);color:var(--text)}
.system .inner{border-left:4px solid var(--amber);background:repeating-linear-gradient(135deg,rgba(251,191,36,.06) 0 12px,transparent 12px 24px),var(--panel)}
.system b{color:var(--amber);letter-spacing:.2em}
#tip{position:fixed;z-index:100;pointer-events:none;opacity:0;white-space:pre-line;background:rgba(5,8,15,.96);left:0;top:0;
border:1px solid var(--cyan);box-shadow:0 0 14px rgba(34,211,238,.45);color:var(--text);font:12.5px/1.45 var(--mono);padding:8px 10px;max-width:340px}
.fade{animation:einblenden .7s ease-out both}
.d1{animation-delay:.05s}.d2{animation-delay:.18s}.d3{animation-delay:.31s}
.karte.nr1{animation:einblenden .7s ease-out both,puls 3.2s ease-in-out .8s infinite}
@keyframes einblenden{from{opacity:0;transform:translateY(12px)}to{opacity:1;transform:none}}
@keyframes puls{0%,100%{filter:drop-shadow(0 0 8px color-mix(in srgb,var(--k) 30%,transparent))}50%{filter:drop-shadow(0 0 22px color-mix(in srgb,var(--k) 70%,transparent))}}
@keyframes blink{50%{opacity:.3}}
.pulsring{animation:blink 2.4s infinite}
@media (prefers-reduced-motion:reduce){*,*::before,*::after{animation:none!important;transition:none!important}}
@media (max-width:1000px){.karten,.zwei{grid-template-columns:1fr}.paket{grid-template-columns:1fr}.top{grid-template-columns:1fr}.zeit{text-align:left}}
@media print{body::after{display:none}}
"""

JS = """
(function(){
var tip=document.getElementById('tip');
document.addEventListener('mousemove',function(ev){
  var t=ev.target.closest?ev.target.closest('[data-tip]'):null;
  document.querySelectorAll('.xhair').forEach(function(l){l.style.opacity=0});
  if(!t){tip.style.opacity=0;return;}
  tip.textContent=t.getAttribute('data-tip');tip.style.opacity=1;
  var r=tip.getBoundingClientRect(),x=ev.clientX+16,y=ev.clientY+16;
  if(x+r.width>innerWidth-8)x=ev.clientX-r.width-16;
  if(y+r.height>innerHeight-8)y=ev.clientY-r.height-16;
  tip.style.left=x+'px';tip.style.top=y+'px';
  if(t.hasAttribute('data-x')){var svg=t.ownerSVGElement,l=svg&&svg.querySelector('.xhair');
    if(l){l.setAttribute('x1',t.getAttribute('data-x'));l.setAttribute('x2',t.getAttribute('data-x'));l.style.opacity=1;}}
});
document.querySelectorAll('table.alle th').forEach(function(th,i){
  th.addEventListener('click',function(){
    var tb=th.closest('table').tBodies[0],rows=[].slice.call(tb.rows),auf=th.dataset.auf!=='1';
    th.parentNode.querySelectorAll('th').forEach(function(h){h.dataset.auf=''});th.dataset.auf=auf?'1':'0';
    rows.sort(function(a,b){var x=a.cells[i].dataset.v,y=b.cells[i].dataset.v,nx=parseFloat(x),ny=parseFloat(y);
      if(!isNaN(nx)&&!isNaN(ny))return auf?nx-ny:ny-nx;
      if(isNaN(nx)!==isNaN(ny))return isNaN(nx)?1:-1;
      return auf?String(x).localeCompare(y):String(y).localeCompare(x);});
    rows.forEach(function(r){tb.appendChild(r)});
  });
});
})();
"""


def panel(inhalt, farbe="var(--cyan)", glow=True, extra_klasse=""):
    return (f'<div class="{"glow " if glow else ""}{extra_klasse}" style="--k:{farbe}"><div class="frame cut">'
            f'<div class="inner cut">{inhalt}</div></div></div>')


def klasse_legende():
    return '<div class="legende">' + "".join(
        f'<span><svg viewBox="0 0 14 14">{form_svg(i["form"], 7, 7, 4.6, i["farbe"])}</svg>{e(i["name"])}</span>'
        for i in KLASSEN_INFO.values()) + '<span><svg viewBox="0 0 14 14"><circle cx="7" cy="7" r="5.5" fill="none" stroke="#fff" stroke-width="1.5"/></svg>Empfehlung</span></div>'


def karte_html(nr, t, anteil, kz, bw, sz, final, pro, contra, profil):
    z, b = kz["anlagen"][t], bw["anlagen"][t]
    info = KLASSEN_INFO[z["klasse"]]
    teile = final[t]["teile"]
    s = sz["anlagen"][t]
    m = s.get("monte_carlo") or {}
    start = profil["monte_carlo"]["startbetrag_eur"]
    sch = s.get("schlimmstes")
    stat_namen = [("Rendite/Risiko", "rendite_pro_risiko"), ("Stabilität", "absicherung"),
                  ("Diversifikation", "diversifikation"), ("Trend", "trend"), ("Stimmung", "recherche")]
    stats = "".join(
        f'<div class="stat" title="Teil-Note 0–100"><span>{n}</span><div class="bar"><i style="width:{max(2, teile[k]*100):.0f}%"></i></div>'
        f'<em>{teile[k]*100:.0f}</em></div>' for n, k in stat_namen)
    hp = ""
    if sch:
        rest = max(0.0, 1 + sch["wert"])
        hp = (f'<div class="box schaden"><h4>Schadens-Test</h4>'
              f'<div>Schlimmstes Szenario: <b>{e(sch["name"])}</b> → <b class="neg">{pct(sch["wert"])}</b></div>'
              f'<div class="hp"><i style="width:{rest*100:.0f}%"></i></div>'
              f'<div class="notiz">Von {euro(start)} wären {euro(start*rest)} übrig geblieben.</div></div>')
    mc = ""
    if m:
        mc = (f'<div class="box" style="--k:var(--cyan)"><h4>Zukunfts-Simulation 5 Jahre</h4>'
              f'<div>{euro(start)} → schlecht <b>{euro(start*m["p5"])}</b> · Mitte <b>{euro(start*m["p50"])}</b> · gut <b>{euro(start*m["p95"])}</b></div>'
              f'<div class="notiz">Verlust-Chance nach 5 Jahren: {pct(m["verlust_wahrscheinlichkeit"], 0)} '
              f'(5 000 Verläufe aus den Kursbewegungen seit {datum(m.get("basis_von", ""))})</div></div>')
    var_m = z.get("var95_1m")
    return f"""
<div class="karte glow fade d{nr}{' nr1' if nr == 1 else ''}" style="--k:{info['farbe']}">
 <div class="frame cut" style="height:100%"><div class="inner cut">
  <div class="kopf"><div class="rang">#{nr}</div>{icon(z['klasse'])}
   <div><div class="klasse">{e(info['name'])}</div><div class="ticker">{e(t)} · {e(z['region'])}</div></div>
   <div class="lvl">LEVEL<b>{zahl(final[t]['score'], 0)}</b>Score / 100</div></div>
  <h3 class="name">{e(z['name'])}</h3>
  <div class="anteil"><b>{anteil} %</b><span>Anteil im Paket<br>erlaubt: höchstens {b['max_anteil']} %</span></div>
  <div class="stats">{stats}</div>
  <div class="mini">
   <div>Rendite pro Jahr<b class="{'pos' if z['rendite_pa'] >= 0 else 'neg'}">{pct(z['rendite_pa'])}</b></div>
   <div>Schwankung pro Jahr<b>{pct(z['vola_pa'])}</b></div>
   <div>Größter Verlust bisher<b class="neg">{pct(z['max_drawdown'])}</b></div>
   <div>Sharpe / Sortino<b>{zahl(z['sharpe'], 2)} / {zahl(z['sortino'], 2)}</b></div>
   <div>VaR 95 % (1 Monat)<b>{pct(-var_m if var_m is not None else None)}</b></div>
   <div>Beta zum Weltmarkt<b>{zahl(z['beta'], 2)}</b></div>
  </div>
  {hp}{mc}
  <div class="box" style="--k:var(--lime)"><h4>Stärken</h4><ul class="liste plus">{''.join(f'<li>{e(x)}</li>' for x in pro)}</ul></div>
  <div class="box" style="--k:var(--red)"><h4>Schwächen</h4><ul class="liste minus">{''.join(f'<li>{e(x)}</li>' for x in contra)}</ul></div>
  <div class="notiz">Recherche-Stimmung: <b>{b.get('stimmung', 0):+d}</b> (Skala −2 bis +2) · {e(b.get('recherche_notiz') or '')}</div>
 </div></div>
</div>"""


def paket_html(paket, gewaehlt, w, kz, profil):
    k = paket["kennzahlen"]
    m = paket["monte_carlo"] or {}
    start = profil["monte_carlo"]["startbetrag_eur"]
    rest = max(0.0, 1 + k["max_drawdown"])
    sch = paket["schlimmstes"]
    hist = "".join(f"<li>{e(n)}: <b class='{'neg' if v and v['veraenderung'] < 0 else 'pos'}'>"
                   f"{pct(v['veraenderung'], 1, True) if v else 'keine Daten'}</b>"
                   f"{(' · tiefster Punkt ' + pct(v['tiefpunkt'])) if v else ''}</li>"
                   for n, v in paket["historisch"].items())
    hypo = "".join(f"<li>Gedacht: {e(n)} → <b class='{'neg' if v < 0 else 'pos'}'>{pct(v, 1, True)}</b></li>"
                   for n, v in paket["hypothetisch"].items())
    kopf = "".join(f"<th>{e(t.replace('-USD', ''))}</th>" for t in gewaehlt)
    zeilen = ""
    for a in gewaehlt:
        zeilen += f"<tr><th>{e(a.replace('-USD', ''))}</th>" + "".join(
            f'<td style="background:{farbe_korr(bewertung.korrelation(kz, a, b))}">{zahl(bewertung.korrelation(kz, a, b), 2)}</td>'
            for b in gewaehlt) + "</tr>"
    mc_txt = (f"{euro(start*m['p5'])} / {euro(start*m['p50'])} / {euro(start*m['p95'])}" if m else "–")
    inhalt = f"""
 <div class="paket">
  <div>{svg_gauge(k['vola_pa'])}</div>
  <div class="werte">
   <div class="wert health"><small>LEBENSBALKEN · größter Verlust des Pakets bisher (vom {datum(k['drawdown_hoch'])} bis {datum(k['drawdown_tief'])})</small>
     <b class="neg">{pct(k['max_drawdown'])}</b> <span class="notiz">→ von {euro(start)} wären zwischendurch {euro(start*rest)} übrig gewesen</span>
     <div class="hp"><i style="width:{rest*100:.0f}%"></i></div></div>
   <div class="wert"><small>Rendite pro Jahr (Rückblick)</small><b class="{'pos' if k['rendite_pa'] >= 0 else 'neg'}">{pct(k['rendite_pa'])}</b></div>
   <div class="wert"><small>Sharpe-Zahl (Gewinn pro Risiko)</small><b>{zahl(k['sharpe'], 2)}</b></div>
   <div class="wert"><small>VaR 95 % · 1 Tag</small><b>{pct(-k['var95_1t'], 2)}</b></div>
   <div class="wert"><small>VaR 95 % · 1 Monat</small><b>{pct(-k['var95_1m'])}</b></div>
   <div class="wert"><small>CVaR 95 % · 1 Monat</small><b>{pct(-k['cvar95_1m'])}</b></div>
   <div class="wert"><small>Verlust-Chance nach 5 Jahren</small><b>{pct(m.get('verlust_wahrscheinlichkeit'), 0)}</b></div>
   <div class="wert"><small>{euro(start)} nach 5 Jahren (schlecht / Mitte / gut)</small><b style="font-size:15px">{mc_txt}</b></div>
   <div class="wert"><small>Schlimmstes Szenario</small><b class="neg" style="font-size:16px">{e(sch['name']) if sch else '–'}: {pct(sch['wert']) if sch else ''}</b></div>
  </div>
 </div>
 <div class="zwei" style="margin-top:14px">
  <div class="box" style="--k:var(--magenta)"><h4>Stresstests für das Paket</h4><ul class="liste punkte">{hist}{hypo}</ul>
   <div class="notiz">Echte Krisen = tatsächliche Wertänderung im Zeitraum. Gedachte Krisen = geschätzt aus der bisherigen Reaktion jeder Anlage.</div></div>
  <div class="box" style="--k:var(--lime)"><h4>Wie stark laufen die 3 zusammen? (Korrelation)</h4>
   <table class="korr"><tr><th></th>{kopf}</tr>{zeilen}</table>
   <div class="notiz">Nahe 0 oder negativ = gut gemischt. Nahe 1 = fallen meist gemeinsam.</div></div>
 </div>
 <p class="erkl">VaR 95 % = an 19 von 20 Tagen (bzw. Monaten) war der Verlust kleiner als dieser Wert. CVaR = durchschnittlicher Verlust in den
 schlimmsten 5 %. Rückblick über {zahl(k['datenjahre'], 1)} Jahre ({datum(k['start'])} bis {datum(k['ende'])}), nur Tage, an denen alle drei gehandelt
 wurden; Anteile täglich auf {' / '.join(str(x) + ' %' for x in w)} gehalten (vereinfachte Annahme).</p>"""
    return panel(inhalt)


def tabelle_html(kz, bw, gewaehlt):
    spalten = ["Platz", "Ticker", "Name", "Klasse", "Score", "Rendite p. a.", "Schwankung", "Sharpe", "Sortino",
               "Größter Verlust", "CVaR 1 M", "Beta", "Trend 200T", "12 Monate", "Stimmung", "Max. Anteil", "Jahre", "Status"]
    kopf = "".join(f'<th title="Klicken zum Sortieren">{s}</th>' for s in spalten)
    reihen = []
    for t in sorted(kz["anlagen"], key=lambda t: (bw["anlagen"][t].get("platz") or 999)):
        z, b = kz["anlagen"][t], bw["anlagen"][t]
        info = KLASSEN_INFO[z["klasse"]]
        if t in gewaehlt:
            status, cls = '<span class="tag" style="color:var(--lime)">EMPFOHLEN</span>', "empf"
        elif b["ausgeschlossen"]:
            status, cls = f'<span class="tag" style="color:var(--muted)" title="{e(b["grund"])}">AUSGESCHLOSSEN</span>', "aus"
        else:
            status, cls = "", ""

        def zelle(v, text, farbig=False):
            c = (' class="neg"' if v < 0 else ' class="pos"') if (farbig and v is not None) else ""
            return f'<td data-v="{"" if v is None else v}"{c}>{text}</td>'
        cvar = z.get("cvar95_1m")
        cvar = None if cvar is None else -cvar
        reihen.append(
            f'<tr class="{cls}"><td data-v="{b.get("platz") or 999}">{b.get("platz") or "–"}</td>'
            f'<td data-v="{e(t)}"><b>{e(t)}</b></td><td data-v="{e(z["name"])}">{e(z["name"])}</td>'
            f'<td data-v="{e(z["klasse"])}"><span class="dot" style="background:{info["farbe"]}"></span>{e(info["name"])}</td>'
            + zelle(b.get("score"), zahl(b.get("score"), 1))
            + zelle(z["rendite_pa"], pct(z["rendite_pa"]), True)
            + zelle(z["vola_pa"], pct(z["vola_pa"]))
            + zelle(z["sharpe"], zahl(z["sharpe"], 2), True)
            + zelle(z["sortino"], zahl(z["sortino"], 2), True)
            + zelle(z["max_drawdown"], pct(z["max_drawdown"]), True)
            + zelle(cvar, pct(cvar), True)
            + zelle(z.get("beta"), zahl(z.get("beta"), 2))
            + zelle(z.get("trend_200"), pct(z.get("trend_200"), 1, True), True)
            + zelle(z.get("momentum_12m"), pct(z.get("momentum_12m"), 1, True), True)
            + f'<td data-v="{b.get("stimmung", 0)}" title="{e(b.get("recherche_notiz", ""))}">{b.get("stimmung", 0):+d}</td>'
            + zelle(b["max_anteil"], f'{b["max_anteil"]} %')
            + zelle(z["datenjahre"], zahl(z["datenjahre"], 1))
            + f'<td data-v="{cls}">{status}</td></tr>')
    return panel(
        f'<div class="tabwrap"><table class="alle"><thead><tr>{kopf}</tr></thead><tbody>{"".join(reihen)}</tbody></table></div>'
        '<p class="erkl">Alle Zahlen in Euro. Rendite p. a. = durchschnittlicher Jahresgewinn. Schwankung = wie stark der Kurs '
        'typischerweise im Jahr hin und her geht. Sharpe/Sortino = Gewinn pro Risiko (höher ist besser). Größter Verlust = '
        'tiefster Fall vom letzten Hoch. CVaR 1 M = durchschnittlicher Verlust in den schlimmsten 5 % aller Monate. '
        'Beta = wie stark die Anlage mit dem Weltaktienmarkt (MSCI World) mitgeht. Trend 200T = Abstand zum Durchschnitt '
        'der letzten 200 Kurse. Stimmung = Einschätzung der Markt-Recherche (−2 bis +2). Spaltenkopf anklicken zum Sortieren.</p>',
        glow=False)


def recherche_html(bw):
    teile = []
    for k, info in KLASSEN_INFO.items():
        r = bw["recherche"].get(k) or {}
        if not r.get("vorhanden"):
            warn = "".join(f'<div class="warn">⚠ {e(w)}</div>' for w in r.get("warnungen", []) if w != "keine Recherche")
            teile.append(panel(f'<h3>{e(info["name"])}</h3>{warn}<p class="leer">Keine Recherche vorhanden – '
                               f'Stimmung für diese Klasse = 0 (neutral).</p>', info["farbe"], glow=False))
            continue
        makro = "".join(f'<li><b>{e(m["thema"])}</b> (Wirkung {m["wirkung"]:+d}): {e(m["einschaetzung"])}</li>'
                        for m in r.get("makro", []))
        anl = "".join(f'<li><b>{e(t)}</b> Stimmung {a["stimmung"]:+d}: {e(a["begruendung"])}</li>'
                      for t, a in r.get("anlagen", {}).items())
        qs = []
        for q in r.get("quellen", []):
            titel = e(q["titel"])
            link = f'<a href="{e(q["url"])}" target="_blank" rel="noopener noreferrer">{titel}</a>' if q["url"] else titel
            qs.append(f'<li>{link} <span class="notiz">({e(q["datum"]) or "ohne Datum"})</span></li>')
        pruef = ('<span class="ok2">✔ vom Skeptiker geprüft</span>' if r.get("geprueft_von_skeptiker")
                 else '<span class="warn">⚠ (noch) nicht vom Skeptiker geprüft – Stimmung höchstens ±1</span>')
        warn = "".join(f'<div class="warn">⚠ {e(w)}</div>' for w in r.get("warnungen", []) if "Skeptiker" not in w)
        teile.append(panel(
            f'<h3>{e(info["name"])}</h3><div class="notiz">Stand: {e(r.get("stand") or "unbekannt")} · {pruef}</div>{warn}'
            f'<p>{e(r.get("zusammenfassung", ""))}</p>'
            + (f'<h4>Wirtschaftslage</h4><ul>{makro}</ul>' if makro else "")
            + (f'<h4>Einschätzung je Anlage</h4><ul>{anl}</ul>' if anl else "")
            + (f'<p class="notiz"><b>Skeptiker:</b> {e(r["skeptiker_notizen"])}</p>' if r.get("skeptiker_notizen") else "")
            + f'<h4>Quellen ({len(qs)})</h4><ul>{"".join(qs) or "<li class=leer>keine</li>"}</ul>',
            info["farbe"], glow=False))
    return '<div class="rech">' + "".join(teile) + "</div>"


def ausfall_html(status, kz, bw, doppelt, max_korr):
    zeilen = []
    for f in (status or {}).get("fehlgeschlagen", []):
        zeilen.append(f"<li><b>{e(f['ticker'])}</b> – Download fehlgeschlagen: {e(f['grund'])}</li>")
    for f in kz.get("uebersprungen", []):
        zeilen.append(f"<li><b>{e(f['ticker'])}</b> – {e(f['grund'])}</li>")
    for t, b in bw["anlagen"].items():
        if b["ausgeschlossen"]:
            zeilen.append(f"<li><b>{e(t)}</b> – aus der Bewertung genommen: {e(b['grund'])}</li>")
    for a in (status or {}).get("alter_cache_genutzt", []):
        zeilen.append(f"<li><b>{e(a['ticker'])}</b> – neuer Abruf misslang, ältere Daten vom {e(a.get('stand'))} genutzt</li>")
    teil1 = (f'<ul class="liste punkte">{"".join(zeilen)}</ul>' if zeilen
             else '<span class="ok2">✔ Keine Ausfälle – alle Anlagen wurden geladen und geprüft.</span>')
    dop = "".join(f"<li><b>{e(d['ticker'])}</b> übersprungen – läuft fast gleich wie {e(d['wie'])} "
                  f"(Korrelation {zahl(d['korrelation'], 2)})</li>" for d in doppelt)
    teil2 = (f'<h3 class="titel" style="margin-top:14px">Doppelte gefiltert</h3>'
             f'<p class="notiz">Anlagen mit fast gleichem Verlauf (Korrelation über {zahl(max_korr, 1)}, z. B. zwei Gold-Fonds) werden nie '
             f'zusammen empfohlen.</p>' + (f'<ul class="liste punkte">{dop}</ul>' if dop else
                                           '<p class="notiz">Bei dieser Auswahl musste keine Anlage deswegen übersprungen werden.</p>'))
    return panel(teil1 + teil2, "var(--amber)", glow=False)


def bericht(gewaehlt, w, final, paket, kz, bw, sz, profil, status, kurse, hinweise, texte_je, doppelt):
    jetzt = dt.datetime.now()
    n_anlagen = len(daten.lade_universum()["anlagen"])
    n_geladen = len(kz["anlagen"])
    n_bewertet = len(bw["rangliste"])
    n_rech = sum(1 for r in bw["recherche"].values() if r.get("vorhanden"))
    n_quellen = sum(len(r.get("quellen", [])) for r in bw["recherche"].values())
    n_fehl = len((status or {}).get("fehlgeschlagen", [])) + len(kz.get("uebersprungen", []))
    start = profil["monte_carlo"]["startbetrag_eur"]
    max_korr = profil["paket_regeln"].get("max_korrelation_zwischen_empfehlungen", 0.9)

    karten = "".join(karte_html(i + 1, t, w[i], kz, bw, sz, final, *texte_je[t], profil) for i, t in enumerate(gewaehlt))
    summe = " + ".join(f'{w[i]} % {e(t)}' for i, t in enumerate(gewaehlt))

    # Kursverlauf: letzte 5 Jahre, Start = 100; erste Serie = Paket (Raster für Maus-Anzeige)
    ende = paket["tage"][-1]
    beginn = max(ende - np.timedelta64(int(365.25 * 5), "D"), paket["tage"][0])
    m = paket["tage"] >= beginn
    serien = [{"name": "Paket (alle 3 zusammen)", "kurz": "PAKET", "farbe": PAKET_FARBE, "x": paket["tage"][m],
               "y": paket["wert"][m] / paket["wert"][m][0] * 100, "dick": 3.2}]
    for t in gewaehlt:
        k = kurse[t]
        mm = k["tage"] >= beginn
        serien.append({"name": kz["anlagen"][t]["name"], "kurz": t.replace("-USD", ""),
                       "farbe": KLASSEN_INFO[kz["anlagen"][t]["klasse"]]["farbe"],
                       "x": k["tage"][mm], "y": k["preise"][mm] / k["preise"][mm][0] * 100, "dick": 2})
    bench = kz.get("benchmark", "URTH")
    if bench in kurse:
        k = kurse[bench]
        mb = k["tage"] >= beginn
        serien.append({"name": "Vergleich: MSCI World", "kurz": "MSCI World", "farbe": BENCH_FARBE, "x": k["tage"][mb],
                       "y": k["preise"][mb] / k["preise"][mb][0] * 100, "dick": 1.6, "gestrichelt": True})
    linien_legende = '<div class="legende">' + "".join(
        f'<span><svg viewBox="0 0 14 14"><line x1="0" y1="7" x2="14" y2="7" stroke="{s["farbe"]}" stroke-width="3"'
        f'{" stroke-dasharray=" + chr(34) + "3 2" + chr(34) if s.get("gestrichelt") else ""}/></svg>{e(s["name"])}</span>'
        for s in serien) + "</div>"

    mc = paket["monte_carlo"]
    hinweis_txt = "".join(f"<div class='warn'>⚠ {e(h)}</div>" for h in hinweise)
    kurse_bis = max(kz["anlagen"][t]["ende"] for t in kz["anlagen"])

    return f"""<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>RisikoWerk – Bericht {jetzt:%d.%m.%Y}</title><style>{CSS}</style></head>
<body><div id="tip" role="tooltip"></div>
<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs>
<filter id="glow" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="2.4" result="b"/>
<feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter></defs></svg>
<div class="wrap">
 <header>
  <div class="top">
   <div><h1 class="logo">RISIKO<span>WERK</span></h1><div class="mission">Mission: Marktanalyse · Profil „{e(profil['name'])}“</div></div>
   <div class="zeit"><b>{jetzt:%d.%m.%Y}</b>{jetzt:%H:%M} Uhr · Kurse bis {datum(kurse_bis)}<br><a class="zentrale" href="../agenten/zentrale.html">▸ Agenten-Zentrale</a></div>
  </div>
  {panel(f'''<div class="status"><span class="on">SYSTEME ONLINE</span>
   <span><b>{n_geladen}</b>/{n_anlagen} Anlagen gescannt</span><span><b>{n_bewertet}</b> bewertet</span>
   <span><b>{n_rech}</b>/5 Recherche-Module · <b>{n_quellen}</b> Quellen</span>
   <span><b>{zahl((mc or {}).get('pfade', 0), 0)}</b> Zukunfts-Simulationen</span>
   <span><b>{n_fehl}</b> Ausfälle</span><span>Währung <b>EUR</b></span></div>''', glow=False)}
 </header>

 <h2>Die 3 Empfehlungen <small>aus 3 verschiedenen Anlage-Klassen</small></h2>
 <div class="karten">{karten}</div>
 <p class="summe">PAKET: {summe} = <span class="ok">100 %</span></p>
 <p class="erkl">Die drei Anteile ergeben zusammen genau 100 % des Anlagebetrags. Regeln des Profils: Krypto höchstens
 {profil['max_anteil_klasse'].get('krypto', 10)} %; Anlagen, die früher mehr als {abs(profil['filter']['drawdown_grenze'])*100:.0f} % verloren haben,
 ebenfalls höchstens {profil['filter']['max_anteil_bei_drawdown']} %; keine zwei fast gleichen Anlagen (Korrelation über {zahl(max_korr, 1)}).
 Anteil-Regel: höherer Score und ruhigerer Kurs = größerer Anteil.</p>{hinweis_txt}

 <h2>Paket-Risiko <small>alle 3 Empfehlungen zusammen</small></h2>
 {paket_html(paket, gewaehlt, w, kz, profil)}

 <h2>Diagramme</h2>
 {panel(f'<h3 class="titel">Kursverlauf – letzte 5 Jahre, Start = 100 (in Euro)</h3>{linien_legende}{svg_linien(serien)}'
        '<p class="erkl">Zeigt, was aus 100 € geworden wäre. Gestrichelt zum Vergleich: der Weltaktienmarkt (MSCI World). Maus über das Diagramm = Werte am jeweiligen Tag.</p>')}
 <div class="abstand"></div>
 {panel(f'<h3 class="titel">Risiko-Rendite-Karte – alle Anlagen</h3>{klasse_legende()}{svg_karte(kz, bw, gewaehlt)}'
        '<p class="erkl">Oben links ist ideal (viel Ertrag, wenig Schwankung). Die Empfehlungen haben einen Ring. Anlagen mit mehr als 50 % '
        'Schwankung stehen rechts in der Extrem-Zone (Zahlen: Schwankung | Rendite). Maus auf einen Punkt = Details.</p>')}
 <div class="abstand"></div>
 <div class="zwei">
  {panel(f'<h3 class="titel">Korrelations-Heatmap (Monatsrenditen)</h3>{svg_heatmap(kz, gewaehlt)}'
         '<p class="erkl">Heiß (rot) = steigen und fallen meist gemeinsam. Kalt (cyan) = laufen gegeneinander. Dunkel = unabhängig. '
         'Weiß umrahmt: die Empfehlungen. Maus auf ein Feld = genauer Wert.</p>')}
  {panel(f'<h3 class="titel">Monte-Carlo-Fächer – Paket, {euro(start)} über 5 Jahre</h3>'
         + (svg_faecher(mc, start, profil['monte_carlo']['jahre']) if mc else '<p class="leer">zu wenig Daten</p>')
         + f'<p class="erkl">{zahl((mc or {}).get("pfade", 0), 0)} mögliche Zukünfte, gebaut aus echten Tagesbewegungen des Pakets seit '
         f'{datum((mc or {}).get("basis_von", ""))}. Helles Band: 90 % aller Verläufe. Dunkleres Band: die mittleren 50 %. Linie: der mittlere Verlauf. '
         'Achtung: Waren die letzten 5 Jahre für eine Anlage außergewöhnlich gut (z. B. Gold), übernimmt die Simulation diesen Rückenwind – '
         'sie ist eher zu optimistisch. Keine Garantie – die echte Zukunft kann auch außerhalb liegen.</p>')}
 </div>

 <h2>Alle Anlagen <small>vollständige Tabelle</small></h2>
 {tabelle_html(kz, bw, gewaehlt)}

 <h2>Markt-Recherche &amp; Quellen</h2>
 {recherche_html(bw)}

 <h2>Ausfälle &amp; übersprungene Anlagen</h2>
 {ausfall_html(status, kz, bw, doppelt, max_korr)}

 {panel(f'''<b>⚠ SYSTEM-HINWEIS</b><br>
  <b style="letter-spacing:.05em">Analyse, keine Anlageberatung, keine Garantie.</b> Alle Zahlen beruhen auf vergangenen Kursen (Yahoo Finance, CoinGecko)
  und auf öffentlich zugänglichen Quellen. Die Vergangenheit sagt die Zukunft nicht sicher voraus; Verluste – bei einzelnen Anlagen bis zum
  Totalverlust – sind möglich. Steuern, Gebühren und Inflation sind nicht berücksichtigt. Vor einer Entscheidung bitte selbst prüfen
  oder eine unabhängige Beratung nutzen.<br>
  <span class="notiz">Erstellt von RisikoWerk am {jetzt:%d.%m.%Y um %H:%M} Uhr · US-Dollar-Kurse mit dem Tageskurs EUR/USD in Euro umgerechnet ·
  risikofreier Zins: US-3-Monats-Zins (^IRX) · Monte-Carlo: Block-Bootstrap, 20-Tage-Blöcke.</span>''', "var(--amber)", extra_klasse="system")}
</div>
<script>{JS}</script>
</body></html>"""


# ================================================================ Hauptprogramm

def archivieren(pfad):
    if os.path.exists(pfad):
        archiv = os.path.join(daten.AUSGABE, "archiv")
        os.makedirs(archiv, exist_ok=True)
        zeit = dt.datetime.fromtimestamp(os.path.getmtime(pfad)).strftime("%Y-%m-%d_%H%M%S")
        shutil.move(pfad, os.path.join(archiv, f"bericht_{zeit}.html"))


def main():
    print("[6/6] Empfehlungen und Bericht")
    profil = daten.lade_profil()
    kz = daten.lies_json(os.path.join(daten.AUSGABE, "kennzahlen.json"))
    sz = daten.lies_json(os.path.join(daten.AUSGABE, "szenarien.json"))
    bw = daten.lies_json(os.path.join(daten.AUSGABE, "bewertung.json"))
    if not (kz and sz and bw):
        raise SystemExit("FEHLER: Zwischenergebnisse fehlen – bitte start.py ausführen.")
    status = daten.lies_json(daten.STATUS_DATEI, {})

    gewaehlt, final, protokoll, doppelt = auswahl(bw, kz, profil)
    w, hinweise = anteile(gewaehlt, bw, kz, final, profil)
    for p in protokoll:
        print("   " + p)
    for d in doppelt:
        print(f"   (übersprungen: {d['ticker']} – fast gleich wie {d['wie']}, Korrelation {d['korrelation']:.2f})")

    bench = kz.get("benchmark", "URTH")
    kurse, _ = daten.lade_kurse_eur(set(gewaehlt) | {bench})
    markt = (kurse[bench]["tage"], kurse[bench]["preise"]) if bench in kurse else None
    paket = paket_berechnen(gewaehlt, w, kurse, kz, sz, profil, markt)
    texte_je = {t: texte(t, kz, bw, gewaehlt, final) for t in gewaehlt}

    print("   ----------------------------------------------------------")
    for i, t in enumerate(gewaehlt):
        print(f"   #{i+1}  {w[i]:>3} %  {t:<9} {kz['anlagen'][t]['name']}  ({kz['anlagen'][t]['klasse']}, Score {final[t]['score']})")
    print(f"   Summe: {sum(w)} %")
    k = paket["kennzahlen"]
    print(f"   Paket: Schwankung {pct(k['vola_pa'])}, größter Verlust {pct(k['max_drawdown'])}, "
          f"VaR 95 % 1 Monat {pct(-k['var95_1m'])}, Rendite p. a. {pct(k['rendite_pa'])}")

    ohne_faecher = lambda m: {a: b for a, b in (m or {}).items() if a != "faecher"}
    out = {"stand": daten.heute(), "profil": profil["name"],
           "empfehlungen": [{"platz": i + 1, "ticker": t, "name": kz["anlagen"][t]["name"],
                             "klasse": kz["anlagen"][t]["klasse"], "anteil_prozent": w[i],
                             "score": final[t]["score"], "teile": final[t]["teile"],
                             "gruende": texte_je[t][0], "gegenargumente": texte_je[t][1],
                             "schlimmstes_szenario": sz["anlagen"][t]["schlimmstes"],
                             "monte_carlo": ohne_faecher(sz["anlagen"][t]["monte_carlo"])}
                            for i, t in enumerate(gewaehlt)],
           "summe_prozent": sum(w), "hinweise": hinweise, "auswahl_protokoll": protokoll,
           "doppelte_gefiltert": doppelt,
           "paket": {"kennzahlen": paket["kennzahlen"], "historisch": paket["historisch"],
                     "hypothetisch": paket["hypothetisch"], "schlimmstes": paket["schlimmstes"],
                     "monte_carlo": ohne_faecher(paket["monte_carlo"])}}
    daten.schreib_json(os.path.join(daten.AUSGABE, "empfehlung.json"), out)

    pfad = os.path.join(daten.AUSGABE, "bericht.html")
    seite = bericht(gewaehlt, w, final, paket, kz, bw, sz, profil, status, kurse, hinweise, texte_je, doppelt)
    archivieren(pfad)
    with open(pfad, "w", encoding="utf-8") as f:
        f.write(seite)
    print(f"   -> ausgabe/empfehlung.json, ausgabe/bericht.html ({len(seite)//1024} KB)")
    return out


if __name__ == "__main__":
    main()
