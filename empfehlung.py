"""Schritt 7: Genau 3 Empfehlungen + HTML-Dashboard.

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
import forschung
import risiko
import szenarien

KLASSEN_INFO = {
    "aktien": {"name": "Aktien & ETFs", "farbe": "#1f5fa8", "form": "kreis"},
    "krypto": {"name": "Krypto", "farbe": "#d4520c", "form": "raute"},
    "immobilien": {"name": "Immobilien", "farbe": "#1d8a3a", "form": "quadrat"},
    "anleihen": {"name": "Anleihen", "farbe": "#5e5ce6", "form": "dreieck"},
    "gold": {"name": "Gold", "farbe": "#c69026", "form": "dreieck_unten"},
}
PAKET_FARBE = "#1d1d1f"
BENCH_FARBE = "#86868b"
# Ampel-Farben (design.md): Grafik-Farbe und dunklere Schrift-Farbe (Kontrast WCAG AA auf Weiß)
GRUEN, GRUEN_TEXT, ORANGE, ROT = "#1d8a3a", "#187a33", "#b25000", "#d70015"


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


def minus(x):
    """−x, aber None bleibt None (z. B. VaR bei unter 20 gemeinsamen Tagen) – pct(None) zeigt dann „–“."""
    return None if x is None else -x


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
    # Kaufbarkeits-Regel: "nur_vergleich" (in der EU meist nicht kaufbar) wird nie empfohlen – steht aber in den Tabellen
    kandidaten = [t for t in bw["rangliste"] if not bw["anlagen"][t]["ausgeschlossen"]
                  and not bw["anlagen"][t].get("nur_vergleich")]
    gewaehlt, protokoll, doppelt, hinweise = [], [], [], []
    # Regel: unter dem sicheren Zins nur, wenn es in der Klasse nichts Besseres gibt
    if profil["filter"].get("unter_sicherem_zins_nur_wenn_keine_alternative", True):
        gefiltert = []
        for t in kandidaten:
            b = bw["anlagen"][t]
            gleiche = [o for o in kandidaten if bw["anlagen"][o]["klasse"] == b["klasse"]]
            if b.get("unter_sicherem_zins") and any(not bw["anlagen"][o].get("unter_sicherem_zins") for o in gleiche):
                continue
            gefiltert.append(t)
        kandidaten = gefiltert
    caps = {t: bw["anlagen"][t]["max_anteil"] for t in kandidaten}
    # Gleichstand-Regel (Fach-Abteilungen): Liegen zwei Kandidaten DERSELBEN Klasse höchstens
    # 'gleichstand_punkte' auseinander, bekommt der geprüfte Tipp der Abteilung den Vorzug.
    # Nur mit Recherche (bw["recherche"]) – die Prüf-Abteilung hat keine und rechnet daher unverändert.
    schwelle = bewertung.gleichstand_punkte(profil)
    vorzug = {}
    for kl, r in (bw.get("recherche") or {}).items():
        tipp = r.get("abteilungs_empfehlung") if isinstance(r, dict) else None
        if (isinstance(tipp, dict) and tipp.get("zaehlt") is True and tipp.get("ticker") in bw["anlagen"]
                and bw["anlagen"][tipp["ticker"]]["klasse"] == kl):
            vorzug[kl] = tipp["ticker"]
    gleichstand = {}

    def machbar(auswahl_bisher, t, frei_danach):
        """Können die Höchstanteile zusammen überhaupt 100 % erreichen?"""
        klassen = {bw["anlagen"][x]["klasse"] for x in auswahl_bisher + [t]}
        summe = sum(caps[x] for x in auswahl_bisher + [t])
        beste_rest = {}
        for o in kandidaten:
            k = bw["anlagen"][o]["klasse"]
            if k not in klassen:
                beste_rest[k] = max(beste_rest.get(k, 0), caps[o])
        return summe + sum(sorted(beste_rest.values(), reverse=True)[:frei_danach]) >= 100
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
        pool = [t for t in sauber if machbar(gewaehlt, t, frei - 1)] or sauber
        if len(offen) >= frei:                       # Pflicht-Gruppen müssen jetzt erfüllt werden
            erlaubt = set().union(*offen)
            pool = [t for t in pool if bw["anlagen"][t]["klasse"] in erlaubt] or pool
        if not pool:
            break
        bester, bester_score = None, -1
        scores = {}
        for t in pool:
            teile = dict(bw["anlagen"][t]["teile"])
            if gewaehlt:
                teile["diversifikation"], _ = bewertung.diversifikation(kz, t, gewaehlt)
            s = bewertung.gesamt_score(teile, g, bw["anlagen"][t].get("abzuege"))
            scores[t] = s
            if s > bester_score:
                bester, bester_score = t, s
        tipp = vorzug.get(bw["anlagen"][bester]["klasse"])
        if tipp and tipp != bester and tipp in scores and bester_score - scores[tipp] <= schwelle + 1e-9:
            gleichstand[tipp] = {"statt": bester, "score": round(scores[tipp], 1), "score_statt": round(bester_score, 1),
                                 "abstand": round(bester_score - scores[tipp], 2), "schwelle": schwelle}
            protokoll.append(f"Gleichstand: {tipp} liegt nur {bester_score - scores[tipp]:.2f} Punkte hinter {bester} "
                             f"(Grenze {schwelle:.1f}) – Tipp der Fach-Abteilung bekommt den Vorzug")
            bester, bester_score = tipp, scores[tipp]
        gewaehlt.append(bester)
        # "Schritt", nicht "Platz": Reihenfolge der Auswahl; Score inkl. Streuung zu den schon gewählten
        protokoll.append(f"Auswahl-Schritt {len(gewaehlt)}: {bester} (Score {bester_score:.1f} passend zu "
                         f"{', '.join(gewaehlt[:-1]) or 'noch keiner Wahl'}) aus {len(pool)} Kandidaten")
    if len(gewaehlt) < anzahl:
        raise SystemExit("FEHLER: Nicht genug geeignete Anlagen aus verschiedenen Klassen gefunden.")
    # Endgültige Scores: Diversifikation gegenüber den anderen beiden Empfehlungen
    final = {}
    for t in gewaehlt:
        teile = dict(bw["anlagen"][t]["teile"])
        teile["diversifikation"], mk = bewertung.diversifikation(kz, t, [o for o in gewaehlt if o != t])
        final[t] = {"teile": teile, "korr_mittel": mk,
                    "score": round(bewertung.gesamt_score(teile, g, bw["anlagen"][t].get("abzuege")), 1)}
        if t in gleichstand:
            final[t]["gleichstand"] = gleichstand[t]
        b = bw["anlagen"][t]
        if b.get("unter_sicherem_zins"):
            name = KLASSEN_INFO[b["klasse"]]["name"]
            wie = ("bietet heute (Rendite bis Fälligkeit) mehr als den sicheren Zins"
                   if (b.get("zins_test") or {}).get("basis") == "rendite_bis_faelligkeit"
                   else "hat in den letzten Jahren mehr als den sicheren Zins verdient")
            hinweise.append(f"{name}: Keine wählbare Anlage dieser Klasse {wie} – "
                            f"{t} ist die beste verfügbare. Sie steht hier als Stoßdämpfer, nicht als Gewinnbringer.")
    eindeutig = {d["ticker"]: d for d in doppelt}
    return gewaehlt, final, protokoll, list(eindeutig.values()), hinweise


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


def paket_waehlen(bw, kz, profil):
    """Auswahl + Anteile + Reihenfolge (größter Anteil zuerst) – genau so im normalen Lauf
    und in der Prüf-Abteilung. Rückgabe: gewaehlt, w, final, protokoll, doppelt, hinweise."""
    gewaehlt, final, protokoll, doppelt, hinweise_auswahl = auswahl(bw, kz, profil)
    w, hinweise = anteile(gewaehlt, bw, kz, final, profil)
    reihenfolge = sorted(range(len(gewaehlt)), key=lambda i: (-w[i], -final[gewaehlt[i]]["score"]))
    return ([gewaehlt[i] for i in reihenfolge], [w[i] for i in reihenfolge], final, protokoll, doppelt,
            hinweise_auswahl + hinweise)


# ================================================================ Gesamtpaket

def paket_hypothetisch(gewaehlt, gew, sz):
    """Gedachte Krisen fürs Paket = Anteil × geschätzte Wirkung je Anlage.
    Fehlt die Schätzung für eine Anlage (None, z. B. zu wenig gemeinsame Kurse), wird NICHT mit 0 % gerechnet
    (das würde den Verlust unterschätzen): das Szenario ist dann „unvollständig“ (Wert None) und
    hypo_fehlt[name] nennt die Anlagen ohne Schätzung.
    Rückgabe: (hypo {name: Wert oder None}, hypo_fehlt {name: [ticker]})."""
    namen = []
    for t in gewaehlt:                      # alle Szenarien, die bei irgendeiner der Anlagen vorkommen
        for name in (sz["anlagen"].get(t) or {}).get("hypothetisch", {}):
            if name not in namen:
                namen.append(name)
    hypo, fehlt = {}, {}
    for name in namen:
        werte = [((sz["anlagen"].get(t) or {}).get("hypothetisch") or {}).get(name) for t in gewaehlt]
        ohne = [t for t, v in zip(gewaehlt, werte) if v is None]
        if ohne:
            hypo[name], fehlt[name] = None, ohne
        else:
            hypo[name] = float(sum(g * v for g, v in zip(gew, werte)))
    return hypo, fehlt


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
    hypo, hypo_fehlt = paket_hypothetisch(gewaehlt, gew, sz)
    mc = profil["monte_carlo"]
    basis = tage >= tage[-1] - np.timedelta64(int(365.25 * mc["jahre"]), "D")
    m = szenarien.monte_carlo(np.diff(np.log(wert[basis])), int(round(k["handelstage_pro_jahr"] * mc["jahre"])),
                              mc["pfade"], mc["blocklaenge_tage"], mc["zufallszahl_start"])
    if m:
        m["basis_von"] = str(tage[basis][0])
    return {"kennzahlen": k, "historisch": hist, "hypothetisch": hypo, "hypothetisch_fehlt": hypo_fehlt,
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
                f"Gutes Verhältnis von Ertrag zu Schwankung: Ertrag pro Risiko {zahl(z['sharpe'], 2)} (Platz {platz_sharpe} von {n})"))
    if z["rendite_pa"] > 0:
        pro.append((min(1, z["rendite_pa"] / 0.15) * 0.8,
                    f"Bisher im Schnitt {pct(z['rendite_pa'])} pro Jahr in Euro (über {zahl(z['datenjahre'], 1)} Jahre)"))
    korr = [(bewertung.korrelation(kz, t, o), o) for o in gewaehlt if o != t]
    korr = [(c, o) for c, o in korr if c is not None]
    if korr:
        c, o = min(korr)
        if c < 0.5:
            pro.append((teile["diversifikation"] + 0.2,
                        f"Läuft oft anders als {kz['anlagen'][o]['name']} (Gleichlauf {zahl(c, 2)}) – das dämpft Verluste im Paket"))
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
        contra.append((0.85, f"Ertrag der letzten Jahre ({pct(z['rendite_pa'])} p. a.) lag unter dem sicheren Zins im selben "
                             f"Zeitraum (~{pct(z['risikofrei'])})"))
    zt = b.get("zins_test") or {}
    if zt.get("basis") == "rendite_bis_faelligkeit" and zt["ertrag"] >= zt["zins"]:
        pro.append((0.9, f"Heute: Rendite bis Fälligkeit {zahl(zt['ertrag'] * 100, 2)} % (Anbieter, Stand {datum(zt['stand'])}) – "
                         f"über dem sicheren Zins von heute ({zahl(zt['zins'] * 100, 2)} %)"))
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
    o = [f'<div class="chartwrap"><svg viewBox="0 0 {W} {H}" class="chart" role="img" aria-label="Kursverlauf">']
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
        dash = ' stroke-dasharray="6 5"' if s.get("gestrichelt") else ""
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
    return "".join(o) + "</div>"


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
    o = [f'<div class="chartwrap"><svg viewBox="0 0 {W} {H}" class="chart" role="img" aria-label="Risiko-Rendite-Karte">']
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
            o.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="13" fill="none" stroke="{info["farbe"]}" stroke-width="1.6"/>')
        o.append(form_svg(info["form"], x, y, 6.5 if gew else 5.5, info["farbe"],
                          f'stroke="#fff" stroke-width="1.5" data-tip="{e(tip)}" class="punkt"'))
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
    return "".join(o) + "</div>"


def farbe_korr(v):
    """Kalt (blau, gegenläufig) – neutral (hellgrau) – heiß (rot, gleichlaufend)."""
    if v is None:
        return "#e8e8ed"
    neutral = np.array([0xf2, 0xf2, 0xf2])
    ziel = np.array([0xd7, 0x00, 0x15]) if v > 0 else np.array([0x00, 0x71, 0xe3])
    c = (neutral + (ziel - neutral) * min(1.0, abs(v)) ** 1.2).round().astype(int)
    return "#%02x%02x%02x" % tuple(c)


def svg_heatmap(kz, gewaehlt):
    ordnung = list(KLASSEN_INFO)
    tk = sorted(kz["korrelation"]["ticker"], key=lambda t: (ordnung.index(kz["anlagen"][t]["klasse"]), t))
    n = len(tk)
    Z, L, T = 22, 84, 76
    W, H = L + n * Z + 40, T + n * Z + 56
    o = [f'<div class="chartwrap"><svg viewBox="0 0 {W} {H}" class="chart heat" role="img" aria-label="Korrelations-Heatmap">']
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
    return "".join(o) + "</div>"


def svg_faecher(mc, start, jahre):
    W, H, L, R, T, B = 620, 360, 78, 150, 16, 34
    f = mc["faecher"]
    xs = np.array(f["anteil_jahr"]) * jahre
    werte = {k: np.array(f[k]) * start for k in ("p5", "p25", "p50", "p75", "p95")}
    y0 = min(werte["p5"].min(), start) * 0.92
    y1 = werte["p95"].max() * 1.04
    fx = lambda v: L + v / jahre * (W - L - R)
    fy = lambda v: T + (1 - (v - y0) / (y1 - y0)) * (H - T - B)
    o = [f'<div class="chartwrap"><svg viewBox="0 0 {W} {H}" class="chart" role="img" aria-label="Monte-Carlo-Fächer">']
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
    o.append(f'<polyline points="{med}" fill="none" stroke="#1f5fa8" stroke-width="2"/>')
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
    return "".join(o) + "</div>"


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
        farbe, wort = GRUEN_TEXT, "RUHIG"
    elif wert < 0.15:
        farbe, wort = ORANGE, "MITTEL"
    else:
        farbe, wort = ROT, "WILD"
    o = ['<svg viewBox="0 0 220 200" class="gauge" role="img" aria-label="Schwankung des Pakets">', bogen(0, 1, "#e8e8ed", 14)]
    for lo, hi, c in ((0, 0.08, GRUEN), (0.08, 0.15, ORANGE), (0.15, max_wert, ROT)):
        o.append(bogen(lo / max_wert, hi / max_wert, c, 3, 'stroke-opacity=".7" stroke-linecap="butt"', r + 13))
    o.append(bogen(0, a, farbe, 14))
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


# ================================================================ Einfach-Modus (Bilder statt Fachwörter)

HILFE = {
    "rendite": "Durchschnittlicher Gewinn pro Jahr in Euro über die letzten 10 Jahre (Fachwort: Rendite p. a.). "
               "Das ist Vergangenheit, kein Versprechen.",
    "schwankung": "Wie stark der Kurs im Jahr hoch und runter springt (Fachwort: Volatilität). Wie Wellen auf dem See: "
                  "kleine Zahl = ruhiges Wasser, große Zahl = Sturm.",
    "verlust": "Der tiefste Absturz vom letzten Höchststand (Fachwort: Max. Drawdown). Wie die steilste Abfahrt "
               "einer Achterbahn, die schon gefahren ist.",
    "var": "Fachwort: VaR 95 %. An 19 von 20 Monaten war der Verlust kleiner als dieser Wert – nur in 1 von 20 "
           "Monaten war es schlimmer.",
    "var_tag": "Fachwort: VaR 95 % (1 Tag). An 19 von 20 Tagen war der Verlust kleiner als dieser Wert.",
    "cvar": "Fachwort: CVaR 95 %. Wenn es ein ganz schlechter Monat war (die schlimmsten 5 %), ging es im Schnitt so "
            "weit runter.",
    "sharpe": "Fachwort: Sharpe-Zahl (und Sortino). Wie viel Gewinn über dem sicheren Zins gab es für jedes bisschen "
              "Schwankung? Wie Kilometer pro Liter beim Auto – höher ist besser, unter 0 = schlechter als Tagesgeld.",
    "beta": "Fachwort: Beta. Läuft mit dem Weltmarkt mit: 1 = genau gleich, 0,5 = halb so stark, 0 = unabhängig, "
            "unter 0 = eher gegenläufig.",
    "korrelation": "Fachwort: Korrelation. 1 = bewegen sich immer gleich, 0 = unabhängig, −1 = genau gegenläufig. "
                   "Für ein gutes Paket: möglichst klein – dann fällt nicht alles gleichzeitig.",
    "score": "Gesamtnote 0–100: Ertrag pro Risiko, Crash-Schutz, Mischung, Trend und Nachrichten zusammen – "
             "minus Abzüge (z. B. Wechselkurs-Risiko oder wenig gestreut).",
    "simulation": "Fachwort: Monte-Carlo. Der Computer würfelt 5.000 mögliche Zukünfte aus echten Kursbewegungen der "
                  "letzten 5 Jahre zusammen. Schlecht = nur 1 von 20 Zukünften war noch schlechter, gut = nur 1 von 20 "
                  "war noch besser.",
    "trend": "Steigt der Kurs gerade? Verglichen mit dem Durchschnitt der letzten 200 Tage und mit vor 12 Monaten. "
             "Zählt nur wenig, damit nicht einfach gewinnt, was zuletzt lief.",
    "stimmung": "Einschätzung der Recherche-Agenten aus aktuellen Nachrichten: −2 sehr negativ bis +2 sehr positiv.",
    "mischung": "Läuft anders als die anderen beiden Empfehlungen – fällt die eine, fällt die andere nicht automatisch mit "
                "(Fachwort: Diversifikation).",
    "schutz": "Wie klein die Verluste in schlechten Zeiten waren (größter Absturz und schlechte Monate).",
    "verlustchance": "Anteil der 5.000 simulierten Zukünfte, in denen nach 5 Jahren weniger Geld da war als am Anfang.",
    "trend200": "Abstand des Kurses zum Durchschnitt der letzten 200 Handelstage. Plus = Aufwärtstrend.",
    "mom12": "Veränderung in den letzten 12 Monaten.",
    "max_anteil": "So viel darf diese Anlage höchstens vom Geld bekommen (Regel aus profil.json).",
    "abzug": "Punkte, die vom Score abgezogen werden: Anleihen in fremder Währung (Wechselkurs-Risiko) oder "
             "wenig gestreute Anlagen (nur eine Branche, ein Land oder eine Firma).",
}

ROLLE = {"aktien": "Motor · zum Wachsen", "anleihen": "Stoßdämpfer · macht ruhig", "gold": "Krisen-Schutz",
         "immobilien": "Mieten-Ertrag", "krypto": "Turbo · sehr riskant"}


def _eu_flagge():
    """Kleine EU-Flagge als SVG (Flaggen-Emojis zeigt Windows nur als Buchstaben 'EU')."""
    # 12 gelbe Sterne im Kreis, sparsam als gestrichelter Kreis (Umfang 2·π·3,6 ≈ 22,6 -> 12 Striche)
    return ('<svg class="euf" viewBox="0 0 18 12" aria-hidden="true"><rect width="18" height="12" rx="1.6" fill="#1d4fc4"/>'
            '<circle cx="9" cy="6" r="3.6" fill="none" stroke="#ffd400" stroke-width="1.2" stroke-dasharray="0.8 1.085"/></svg>')


EU_FLAGGE = _eu_flagge()


def kauf_badge(b, tip=True):
    """Badge „🇪🇺 kaufbar“ / „nicht in der EU kaufbar“. b: Eintrag aus bewertung.json oder ein Podest-Platz
    (Felder kaufbar_eu, kaufbar_hinweis, domizil). tip=False, wenn das umgebende Element schon eine Erklärung hat."""
    kaufbar = b.get("kaufbar_eu", True) is not False
    land = {"US": "USA", "IE": "Irland", "DE": "Deutschland", "LU": "Luxemburg", "NL": "Niederlande"}.get(b.get("domizil"), "")
    txt = (b.get("kaufbar_hinweis") or ("In der EU für Privatanleger kaufbar." if kaufbar else
                                       "In der EU für Privatanleger meist nicht kaufbar.")) + (f" Fondssitz: {land}." if land else "")
    attr = f' data-tip="{e(txt)}" tabindex="0"' if tip else ""
    if kaufbar:
        return f'<span class="kb ja"{attr} aria-label="in der EU kaufbar">{EU_FLAGGE}kaufbar</span>'
    return f'<span class="kb nein"{attr} aria-label="nicht in der EU kaufbar">nicht in der EU kaufbar</span>'


def hilfe(schluessel_oder_text):
    """Kleines „?“ – zeigt beim Drüberfahren oder Antippen eine Erklärung im Alltags-Deutsch."""
    txt = HILFE.get(schluessel_oder_text, schluessel_oder_text)
    return f'<span class="q" tabindex="0" role="note" aria-label="Erklärung: {e(txt)}" data-tip="{e(txt)}">?</span>'


def warum(t, kz, gewaehlt):
    """Ein Satz, höchstens 12 Wörter: warum diese Anlage im Paket ist."""
    z = kz["anlagen"][t]
    k = z["klasse"]
    korr = [bewertung.korrelation(kz, t, o) for o in gewaehlt if o != t]
    korr = [c for c in korr if c is not None]
    anders = bool(korr) and max(korr) < 0.3
    if k == "aktien":
        if z.get("breite") == "eng":
            satz = "Starke Firmen, aber wenig gestreut – darum mit Vorsicht."
        elif z.get("region") == "Welt":
            satz = "Über 1.000 Firmen weltweit – wächst langfristig mit der Weltwirtschaft."
        else:
            satz = f"Viele große Firmen ({z.get('region', '')}) – wächst mit der Wirtschaft."
    elif k == "anleihen":
        satz = ("Schwankt kaum, in Euro – macht das ganze Paket ruhiger." if z["waehrung_original"] == "EUR"
                else "Schwankt wenig – macht das Paket ruhiger, aber Wechselkurs-Risiko.")
    elif k == "gold":
        satz = ("Läuft oft anders als Aktien – Schutz, wenn die Börse fällt." if anders
                else "Echtes Gold – hält seinen Wert oft auch in Krisen.")
    elif k == "immobilien":
        satz = "Firmen mit vielen Häusern – verdienen an Mieten, laufen etwas anders."
    else:
        satz = "Kleine Beimischung: große Chance, aber auch großes Risiko."
    assert len(satz.replace("–", "").split()) <= 12, satz
    return satz


def svg_donut(gewaehlt, w, kz, start):
    cx = cy = 160
    r, sw = 100, 38
    umfang = 2 * math.pi * r
    o = [f'<svg viewBox="0 0 320 320" class="donut" role="img" aria-label="Aufteilung: '
         + e(", ".join(f"{w[i]} % {kz['anlagen'][t]['name']}" for i, t in enumerate(gewaehlt))) + '">',
         f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="#f0f0f3" stroke-width="{sw}"/>']
    luecke = 3.0
    pos = 0.0
    marker = []
    for i, t in enumerate(gewaehlt):
        z = kz["anlagen"][t]
        farbe = KLASSEN_INFO[z["klasse"]]["farbe"]
        laenge = umfang * w[i] / 100
        tip = f"{z['name']} ({t})\n{w[i]} % = {euro(start * w[i] / 100)} von {euro(start)}"
        o.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{farbe}" stroke-width="{sw}" '
                 f'stroke-dasharray="{max(0.1, laenge - luecke):.2f} {umfang:.2f}" stroke-dashoffset="{-pos:.2f}" '
                 f'transform="rotate(-90 {cx} {cy})" class="seg" data-tip="{e(tip)}"/>')
        mitte = (pos + laenge / 2) / umfang * 2 * math.pi - math.pi / 2
        mx, my = cx + r * math.cos(mitte), cy + r * math.sin(mitte)
        marker.append(f'<g transform="translate({mx - 15:.1f},{my - 15:.1f})" style="color:#fff" aria-hidden="true">'
                      f'<svg width="30" height="30" viewBox="0 0 32 32">{KLASSEN_ICON.get(z["klasse"], "")}</svg></g>')
        pos += laenge
    o += marker
    o.append(f'<text x="{cx}" y="{cy - 6}" text-anchor="middle" class="d-gross">{euro(start)}</text>'
             f'<text x="{cx}" y="{cy + 18}" text-anchor="middle" class="d-klein">so aufgeteilt</text></svg>')
    return "".join(o)


def svg_tacho(vola):
    """Halbkreis-Tacho: ruhig – mittel – wild."""
    cx, cy, r = 130, 132, 92

    def anteil(v):
        if v < 0.08:
            return v / 0.08 / 3
        if v < 0.15:
            return 1 / 3 + (v - 0.08) / 0.07 / 3
        return 2 / 3 + min(1.0, (v - 0.15) / 0.25) / 3

    def pkt(a, rr):
        th = math.pi * (1 - a)
        return cx + rr * math.cos(th), cy - rr * math.sin(th)

    o = ['<svg viewBox="-18 0 296 160" class="bildsvg" role="img" aria-label="Schwankung des Pakets auf einer Skala ruhig, mittel, wild">']
    zonen = [(0, 1 / 3, GRUEN, "ruhig"), (1 / 3, 2 / 3, ORANGE, "mittel"), (2 / 3, 1, ROT, "wild")]
    a_jetzt = max(0.0, min(1.0, anteil(vola)))
    for lo, hi, c, wort in zonen:
        x0, y0 = pkt(lo + 0.006, r)
        x1, y1 = pkt(hi - 0.006, r)
        aktiv = lo <= a_jetzt <= hi
        o.append(f'<path d="M{x0:.1f},{y0:.1f} A{r},{r} 0 0 1 {x1:.1f},{y1:.1f}" fill="none" stroke="{c}" '
                 f'stroke-width="22" stroke-opacity="{1 if aktiv else 0.22}"/>')
        lx, ly = pkt((lo + hi) / 2, r + 24)
        anker = "end" if hi <= 1 / 3 else ("start" if lo >= 2 / 3 else "middle")
        o.append(f'<text x="{lx:.1f}" y="{ly + 4:.1f}" text-anchor="{anker}" class="t-zone{" an" if aktiv else ""}"'
                 f'{f" fill={chr(34)}{GRUEN_TEXT if c == GRUEN else c}{chr(34)}" if aktiv else ""}>{wort}</text>')
    nx, ny = pkt(a_jetzt, r - 16)
    o.append(f'<line x1="{cx}" y1="{cy}" x2="{nx:.1f}" y2="{ny:.1f}" stroke="#1d1d1f" stroke-width="3" stroke-linecap="round" class="nadel"/>'
             f'<circle cx="{cx}" cy="{cy}" r="8" fill="#1d1d1f"/><circle cx="{cx}" cy="{cy}" r="3" fill="#fff"/></svg>')
    if vola < 0.08:
        return "".join(o), "RUHIG", GRUEN_TEXT
    if vola < 0.15:
        return "".join(o), "MITTEL", ORANGE
    return "".join(o), "WILD", ROT


def svg_muenzen(start, rest):
    """10 Münzstapel à 1.000 €: goldene Münzen = übrig, rote Umrisse = verloren."""
    stapel, je = 10, 5
    voll = int(round(rest * stapel * je))
    o = [f'<svg viewBox="0 0 360 150" class="bildsvg" role="img" aria-label="Von {euro(start)} wären {euro(start * rest)} übrig">']
    for s in range(stapel):
        x = 22 + s * 35
        for m in range(je):
            idx = s * je + m
            y = 118 - m * 11
            if idx < voll:
                o.append(f'<ellipse cx="{x}" cy="{y + 4}" rx="14" ry="5.5" fill="#a87a1f"/>'
                         f'<ellipse cx="{x}" cy="{y}" rx="14" ry="5.5" fill="#d8a640" stroke="#ecc66f" stroke-width="1"/>')
            else:
                o.append(f'<ellipse cx="{x}" cy="{y}" rx="14" ry="5.5" fill="none" stroke="#d70015" '
                         f'stroke-width="1.2" stroke-dasharray="3 2.5" opacity=".6"/>')
    o.append(f'<text x="180" y="144" text-anchor="middle" class="t-klein">1 Stapel = {euro(start / stapel)}</text></svg>')
    return "".join(o)


def svg_zukunft(start, m):
    werte = [("schlecht", m["p5"], ROT, "Nur 1 von 20 simulierten Zukünften war noch schlechter."),
             ("normal", m["p50"], "#1f5fa8", "Die Mitte: die Hälfte der Zukünfte lag darüber, die Hälfte darunter."),
             ("gut", m["p95"], GRUEN, "Nur 1 von 20 simulierten Zukünften war noch besser.")]
    oben, unten = 26, 150
    hoch = max(max(v for _, v, _, _ in werte), 1.0) * 1.12
    y = lambda v: unten - (unten - oben) * v / hoch
    o = ['<svg viewBox="0 0 300 186" class="bildsvg" role="img" aria-label="'
         + e("; ".join(f"{n}: {euro(start * v)}" for n, v, _, _ in werte)) + '">']
    for i, (name, v, farbe, erkl) in enumerate(werte):
        x = 36 + i * 88
        yt = y(v)
        o.append(f'<path d="M{x},{unten} V{yt + 4:.1f} Q{x},{yt:.1f} {x + 4},{yt:.1f} H{x + 52} Q{x + 56},{yt:.1f} {x + 56},{yt + 4:.1f} V{unten} Z" '
                 f'fill="{farbe}" fill-opacity=".9" class="balken" data-tip="{e(name + ": " + euro(start * v) + chr(10) + erkl)}"/>')
        o.append(f'<text x="{x + 28}" y="{yt - 8:.1f}" text-anchor="middle" class="t-wert">{euro(start * v)}</text>'
                 f'<text x="{x + 28}" y="{unten + 20}" text-anchor="middle" class="t-zone an">{name}</text>')
    ys = y(1.0)
    o.append(f'<line x1="22" x2="290" y1="{ys:.1f}" y2="{ys:.1f}" stroke="#6e6e73" stroke-width="1.5" stroke-dasharray="5 4"/>'
             f'<line x1="22" x2="290" y1="{unten}" y2="{unten}" stroke="#d2d2d7" stroke-width="1"/></svg>')
    return "".join(o)


SIM_SCHWELLE = 0.015     # ab 1,5 %-Punkten pro Jahr Unterschied gelten die letzten 5 Jahre als „besser“/„schwächer“


def simulation_vorsicht(gewaehlt, w, kz):
    """Satz zur 5-Jahres-Simulation – aus den Daten statt fest eingebaut: Die Simulation würfelt aus den Kurs-
    bewegungen der letzten 5 Jahre. Verglichen wird der Ø Ertrag pro Jahr der Paket-Anlagen (gewichtet mit den
    Anteilen) in den letzten 5 Jahren (rendite_5j) mit dem ganzen Rückblick (rendite_pa, bis 10 Jahre).
    Fehlt eine Zahl, bleibt nur der allgemeine Satz."""
    allgemein = "Die Simulation würfelt nur aus der Vergangenheit – keine Garantie."
    zeilen = []
    for t, anteil in zip(gewaehlt, w):
        z = kz["anlagen"].get(t) or {}
        r5, r10, j = z.get("rendite_5j"), z.get("rendite_pa"), z.get("datenjahre")
        if r5 is None or r10 is None or j is None:
            return allgemein
        zeilen.append((t, anteil / 100, r5, r10, j))
    if not zeilen or sum(x[1] for x in zeilen) <= 0:
        return allgemein
    r5 = sum(g * a for _, g, a, _, _ in zeilen)
    r10 = sum(g * b for _, g, _, b, _ in zeilen)
    kuerzeste = min(x[4] for x in zeilen)          # rendite_pa gilt je Anlage über ihre Datenjahre (höchstens 10)
    lang = "10 Jahre" if kuerzeste >= 9.5 else f"{zahl(kuerzeste, 0)}–10 Jahre"
    vergleich = f"Paket-Anlagen: letzte 5 Jahre Ø {pct(r5, 1)} pro Jahr, {lang} Ø {pct(r10, 1)}"
    diff = r5 - r10
    if diff > SIM_SCHWELLE:
        treiber = max(zeilen, key=lambda x: x[1] * (x[2] - x[3]))
        name = (kz["anlagen"].get(treiber[0]) or {}).get("name", treiber[0])
        return (f"Achtung: Die letzten 5 Jahre waren besser als der lange Schnitt (v. a. {name}; {vergleich}) – "
                f"die Simulation ist eher zu optimistisch. Keine Garantie.")
    if diff < -SIM_SCHWELLE:
        return (f"Die letzten 5 Jahre waren schwächer als der lange Schnitt ({vergleich}) – die Simulation ist "
                f"eher vorsichtig. Keine Garantie.")
    return (f"Die letzten 5 Jahre waren ähnlich wie der lange Schnitt ({vergleich}). Trotzdem: Die Simulation "
            f"würfelt nur aus der Vergangenheit – keine Garantie.")


def einfach_html(gewaehlt, w, paket, kz, bw, profil, hinweise):
    start = profil["monte_carlo"]["startbetrag_eur"]
    k = paket["kennzahlen"]
    m = paket["monte_carlo"] or {}

    # 1) Aufteilung
    zeilen = []
    for i, t in enumerate(gewaehlt):
        z = kz["anlagen"][t]
        info = KLASSEN_INFO[z["klasse"]]
        zeilen.append(
            f'<div class="pick" style="--k:{info["farbe"]}">{icon(z["klasse"])}<div class="pz">{w[i]} %</div>'
            f'<div><div class="rolle">{e(info["name"])} · {e(ROLLE.get(z["klasse"], ""))}</div>'
            f'<div class="pn">{e(z["name"])} <span class="ticker">{e(t)}</span> {kauf_badge(bw["anlagen"][t])}</div>'
            f'<div class="geld">= {euro(start * w[i] / 100)} von {euro(start)}</div>'
            f'<div class="warum"><b>Warum?</b> {e(warum(t, kz, gewaehlt))}</div></div></div>')
    teil1 = panel(f'<h3 class="titel">So würde RisikoWerk {euro(start)} aufteilen</h3>'
                  f'<div class="einfach"><div>{svg_donut(gewaehlt, w, kz, start)}</div><div>{"".join(zeilen)}</div></div>')

    # 2) Risiko in Bildern
    tacho, wort, farbe = svg_tacho(k["vola_pa"])
    jahr_euro = start * k["vola_pa"]
    bild1 = panel(f'<h3 class="titel">Wie wild ist das Paket? {hilfe("schwankung")}</h3>{tacho}'
                  f'<div class="gross" style="color:{farbe}">{wort}</div>'
                  f'<p>In einem normalen Jahr geht der Wert etwa <b>±{zahl(k["vola_pa"] * 100, 0)} %</b> hoch und runter – '
                  f'bei {euro(start)} also rund <b>±{euro(round(jahr_euro, -1))}</b>.</p>', glow=False)

    crash, crash_name = k["max_drawdown"], f"echter Absturz {datum(k['drawdown_hoch'])[3:]} bis {datum(k['drawdown_tief'])[3:]}"
    sch = paket.get("schlimmstes")
    if sch and sch["wert"] < crash - 1e-9:
        crash, crash_name = sch["wert"], f"gedachter Crash „{sch['name']}“"
    rest = max(0.0, 1 + crash)
    bild2 = panel(f'<h3 class="titel">Schlimmster Crash {hilfe("verlust")}</h3>{svg_muenzen(start, rest)}'
                  f'<div class="gross"><span class="pos">{euro(start * rest)}</span> übrig</div>'
                  f'<p>Von {euro(start)} wären im schlimmsten Crash bisher <b>{euro(start * rest)}</b> übrig gewesen '
                  f'(<span class="neg">−{euro(start * (1 - rest))}</span>, {e(crash_name)}). Das Paket hat sich danach wieder erholt.</p>',
                  glow=False)

    if m:
        bild3 = panel(f'<h3 class="titel">{euro(start)} in 5 Jahren? {hilfe("simulation")}</h3>{svg_zukunft(start, m)}'
                      f'<div class="t-legende"><svg viewBox="0 0 26 6" width="26" height="6" aria-hidden="true"><line x1="0" x2="26" y1="3" y2="3" stroke="#6e6e73" stroke-width="1.5" stroke-dasharray="5 4"/></svg> gestrichelt = Einsatz {euro(start)}</div>'
                      f'<p>In <b>{zahl((1 - m["verlust_wahrscheinlichkeit"]) * 100, 0)} von 100</b> simulierten Zukünften war nach 5 Jahren '
                      f'mehr Geld da als am Anfang. <span class="notiz">{e(simulation_vorsicht(gewaehlt, w, kz))}</span></p>', glow=False)
    else:
        bild3 = panel('<h3 class="titel">In 5 Jahren?</h3><p class="leer">zu wenig Daten</p>', glow=False)

    # 3) Spielregeln in einfachen Worten
    caps = profil["max_anteil_klasse"]
    cap_txt = ", ".join(f"{KLASSEN_INFO[kl]['name']} {v} %" for kl, v in sorted(caps.items(), key=lambda x: -x[1]))
    wr = profil.get("waehrungsregel") or {}
    ko = profil.get("konzentration") or {}
    rb = profil.get("rueckblick") or {}
    regeln = [
        ("var(--cyan)", "3 Töpfe", "Drei verschiedene Anlage-Arten: Fällt eine, halten die anderen das Paket."),
        ("var(--amber)", "Obergrenzen", f"Höchstens: {cap_txt}. So wird nichts zu groß."),
        ("var(--violet)", "Euro zuerst",
         f"Anleihen in Dollar bekommen {zahl(wr.get('abzug_punkte', 0), 0)} Punkte Abzug: Der Wechselkurs würde den "
         f"ruhigen Teil wackelig machen." if wr.get("abzug_punkte") else "Keine Währungsregel aktiv."),
        ("var(--magenta)", "Breit statt eng",
         f"Nur eine Branche oder ein Land (z. B. Nasdaq-100) bekommt {zahl(ko.get('abzug_punkte_eng', 0), 0)} Punkte Abzug – "
         f"gute Vergangenheit ist kein Versprechen." if ko.get("abzug_punkte_eng") else "Keine Konzentrationsregel aktiv."),
        ("var(--lime)", "Nicht nur das letzte Jahr",
         f"Gezählt werden 10 Jahre und die letzten 5 Jahre gemischt; der Trend der letzten Monate zählt nur wenig."
         if rb else "Gezählt werden die letzten 10 Jahre."),
        ("var(--green)", "Besser als Tagesgeld",
         "Was weniger brachte als der sichere Zins, kommt nur rein, wenn es in seiner Klasse nichts Besseres gibt."),
    ]
    if bewertung.nur_kaufbare_empfehlen(profil):
        regeln.append(("var(--blau)", "Nur was du kaufen kannst",
                       "Empfohlen wird nur, was Privatanleger in der EU kaufen können. US-Fonds ohne Basisinformationsblatt "
                       "(z. B. SPY, AGG) stehen nur grau zum Vergleich da."))
    if (profil.get("filter") or {}).get("anleihen_rendite_bis_faelligkeit_nutzen", True) is not False:
        regeln.append(("var(--cyan)", "Anleihen: was sie heute bringen",
                       "Bei Euro-Anleihen zählt für „besser als Tagesgeld“ die heutige Rendite bis Fälligkeit (vom Anbieter, "
                       "geprüft) – nicht der Rückblick mit dem Zinsschock 2022. Die Zeitmaschine nutzt nur die Vergangenheit."))
    regel_html = "".join(f'<div class="regel" style="--k:{c}"><div class="nr">{i + 1}</div><div><b>{e(n)}</b><br>{e(txt)}</div></div>'
                         for i, (c, n, txt) in enumerate(regeln))
    hin = "".join(f'<div class="warn">⚠ {e(h)}</div>' for h in hinweise)
    teil3 = panel(f'<h3 class="titel">Die Spielregeln – so wurde ausgewählt</h3><div class="regeln">{regel_html}</div>'
                  + (f'<div style="margin-top:10px">{hin}</div>' if hin else "")
                  + '<p class="erkl">Mehr Hintergrund: <a class="link" href="../erklaerung.html">So funktioniert\'s</a>. '
                    'Fahre mit der Maus über ein <span class="q" aria-hidden="true">?</span> für eine Erklärung.</p>', glow=False)

    return (teil1 + '<div class="abstand"></div><div class="drei">' + bild1 + bild2 + bild3 + '</div>'
            + '<div class="abstand"></div>' + teil3)


# ================================================================ Prüf-Abteilung (Zeitmaschine)

PRUEF_FARBEN = {"risikowerk": PAKET_FARBE, "welt": BENCH_FARBE, "mischung": "#af52de", "sechzig_vierzig": ORANGE}
PRUEF_KURZ = {"risikowerk": "RisikoWerk", "welt": "Weltmarkt", "mischung": "Gleich-Mix", "sechzig_vierzig": "60/40"}
PRUEF_ERKL = {
    "risikowerk": "Die 3 Empfehlungen, die RisikoWerk am Stichtag gegeben hätte.",
    "welt": "Nur MSCI World: rund 1.400 große Firmen aus Industrieländern (in Euro).",
    "mischung": "Jede Anlage-Klasse gleich viel (auch Krypto!), darin alle in der EU kaufbaren Anlagen gleich verteilt.",
    "sechzig_vierzig": "Klassiker: 60 % Weltaktien, 40 % Euro-Staatsanleihen.",
}
QUARTAL = {"01": "Q1", "04": "Q2", "07": "Q3", "10": "Q4"}


def pruefung_urteil(pr):
    """Große Zeile + ehrliche Sätze in Alltags-Deutsch, nur aus echten Zahlen."""
    z = pr["zusammenfassung"]
    n, tq, s = z["anzahl"], z["trefferquote"], z["strategien"]
    rw, we, sv, mi = s["risikowerk"], s["welt"], s["sechzig_vierzig"], s["mischung"]
    k = (pr.get("kette") or {}).get("kennzahlen") or {}
    gross = f"In {tq['welt']['besser']} von {n} Test-Zeiträumen war RisikoWerk besser als der Weltmarkt allein."
    saetze = []
    if rw["mittel"] >= we["mittel"]:
        saetze.append(f"Im Schnitt brachte RisikoWerk {pct(rw['mittel'], plus=True)} in 12 Monaten – mehr als der "
                      f"Weltmarkt ({pct(we['mittel'], plus=True)}).")
    else:
        saetze.append(f"Ehrlich gesagt: Mehr Gewinn als der Weltmarkt allein brachte RisikoWerk meistens nicht – im Schnitt "
                      f"{pct(rw['mittel'], plus=True)} statt {pct(we['mittel'], plus=True)} in 12 Monaten.")
    if k.get("risikowerk") and k.get("welt"):
        a, b = k["risikowerk"]["max_drawdown"], k["welt"]["max_drawdown"]
        if a > b + 0.005:
            wie = "deutlich" if a > b + 0.05 else "etwas"          # erst ab 5 %-Punkten "deutlich"
            saetze.append(f"Dafür war der größte Absturz {wie} kleiner: {pct(a, 0)} statt {pct(b, 0)}.")
        else:
            saetze.append(f"Und auch der größte Absturz war nicht kleiner: {pct(a, 0)} gegen {pct(b, 0)}.")
    saetze.append(f"Gegen die ähnlich vorsichtige Mischung 60/40 gewann RisikoWerk {tq['sechzig_vierzig']['besser']} von {n} Mal "
                  f"(im Schnitt {pct(rw['mittel'], plus=True)} statt {pct(sv['mittel'], plus=True)}).")
    if tq["mischung"]["besser"] < n / 2:
        kl = max((p.get("klassen_mischung") or 0) for p in pr["perioden"]) or 5
        satz = (f"Die Gleich-Mischung aller Klassen lag meist vorn ({n - tq['mischung']['besser']} von {n}) – sie hatte aber "
                f"1/{kl} Krypto (RisikoWerk erlaubt höchstens 10 %)")
        if k.get("mischung") and k.get("risikowerk"):
            satz += (f" und schwankte deutlich stärker (Schwankung {pct(k['mischung']['vola_pa'], 0)} statt "
                     f"{pct(k['risikowerk']['vola_pa'], 0)} pro Jahr)")
        saetze.append(satz + ".")
    return gross, saetze


LERN_ROLLE_TEXT = {
    "training": "Gelernt (Training): Auf diesem Zeitraum wurden die heutigen Einstellungen ausgesucht – Ergebnis zu freundlich.",
    "bestaetigung": "Gelernt (Bestätigung): Dieser Zeitraum hat über die Übernahme mitentschieden – Ergebnis zu freundlich.",
    "abstand": "Sicherheitsabstand: zählte beim Lernen nicht.",
}


def lern_rolle(herkunft, stichtag):
    """'training' / 'bestaetigung' / 'abstand' / None – siehe backtest.lern_rolle (hier ohne Import-Kreis)."""
    if not herkunft:
        return None
    import backtest     # erst hier: backtest benutzt dieses Modul
    return backtest.lern_rolle(herkunft, stichtag)


def pruef_streifen(pr, vergleich, herkunft=None):
    """Match-Verlauf: ein Kästchen je Test-Zeitraum, grün = RisikoWerk besser, rot = schlechter.
    Schraffiert = Zeitraum, auf dem die heute gültigen Einstellungen gelernt wurden (herkunft)."""
    o = []
    for p in pr["perioden"]:
        rolle = lern_rolle(herkunft, p["stichtag"])
        gelernt = " gelernt" if rolle in ("training", "bestaetigung") else ""
        zusatz = ("\n" + LERN_ROLLE_TEXT[rolle]) if rolle else ""
        if not p.get("gueltig"):
            o.append(f'<i class="leer{gelernt}" data-tip="{e("nicht gerechnet" + zusatz)}"></i>')
            continue
        a, b = p["rendite"]["risikowerk"], p["rendite"][vergleich]
        sieg = a > b
        tip = (f"Start {datum(p['stichtag'])}, 12 Monate\nRisikoWerk: {pct(a, 1, True)}\n{PRUEF_KURZ[vergleich]}: {pct(b, 1, True)}\n"
               + ("RisikoWerk besser" if sieg else "RisikoWerk schlechter") + zusatz)
        o.append(f'<i class="{"sieg" if sieg else "nieder"}{gelernt}" data-tip="{e(tip)}"></i>')
    return (f'<div class="streifen" style="--n:{max(1, len(o))}" role="img" aria-label="Verlauf der Test-Zeiträume: '
            f'{sum(1 for x in o if 'class="sieg"' in x)} von {len(o)} gewonnen">{"".join(o)}</div>')


def pruef_zeitstrahl(pr, herkunft=None):
    """Je Jahr eine Zeile, je Quartal eine Karte mit den 3 Empfehlungen (Icons) und dem Ergebnis.
    Schraffiert + „gelernt“ = Zeitraum, auf dem die heute gültigen Einstellungen gelernt wurden."""
    jahre = {}
    for p in pr["perioden"]:
        jahre.setdefault(p["stichtag"][:4], []).append(p)
    zeilen = []
    for jahr, liste in jahre.items():
        karten = []
        for p in liste:
            q = QUARTAL.get(p["stichtag"][5:7], p["stichtag"][5:7])
            rolle = lern_rolle(herkunft, p["stichtag"])
            gl = rolle in ("training", "bestaetigung")
            kl = "qkarte gelernt" if gl else "qkarte"
            marke = (f'<span class="qlern" data-tip="{e(LERN_ROLLE_TEXT[rolle])}">gelernt</span>' if gl else "")
            if not p["picks"]:
                karten.append(f'<div class="{kl}"><div class="qkopf"><span>{q}</span>{marke}</div>'
                              f'<div class="leer">keine Auswahl möglich</div></div>')
                continue
            chips = "".join(
                f'<div class="chip" style="--k:{KLASSEN_INFO[x["klasse"]]["farbe"]}" '
                f'data-tip="{e(x["name"] + " (" + x["ticker"] + ")" + chr(10) + KLASSEN_INFO[x["klasse"]]["name"] + ", " + str(x["anteil"]) + " %")}">'
                f'{icon(x["klasse"])}<b>{x["anteil"]} %</b><span>{e(x["ticker"].replace("-USD", ""))}</span></div>'
                for x in p["picks"])
            r = p["rendite"]
            erg = ""
            if p.get("gueltig"):
                a, b = r["risikowerk"], r["welt"]
                tip = (f"{datum(p['stichtag'])} bis {datum(p['ende'])}\n"
                       + "\n".join(f"{PRUEF_KURZ[s]}: {pct(r[s], 1, True)} (größter Verlust {pct(p['max_verlust'][s], 0)})"
                                   for s in PRUEF_KURZ))
                erg = (f'<span class="qerg {"pos" if a >= 0 else "neg"}" data-tip="{e(tip)}">{pct(a, 0, True)}</span>'
                       f'<span class="qvs {"sieg" if a > b else "nieder"}" data-tip="{e(tip)}">'
                       f'{"▲" if a > b else "▼"} Welt {pct(b, 0, True)}</span>')
            karten.append(f'<div class="{kl}"><div class="qkopf"><span>{q}</span>{marke}{erg}</div><div class="chips">{chips}</div></div>')
        zeilen.append(f'<div class="jahr"><div class="jz">{jahr}</div><div class="quartale">{"".join(karten)}</div></div>')
    return f'<div class="zeitstrahl">{"".join(zeilen)}</div>'


def klasse_legende_icons():
    return '<div class="legende">' + "".join(
        f'<span style="--k:{i["farbe"]}">{icon(kl)}{e(i["name"])}</span>' for kl, i in KLASSEN_INFO.items()) + "</div>"


def lern_hinweis_html(pr, herkunft):
    """Kasten oben in der Prüf-Abteilung: die gültigen Einstellungen wurden auf diesen Zeiträumen gelernt."""
    if not herkunft:
        return ""
    teile = []
    for b in herkunft.get("bereiche", []):
        name = "Training" if b["art"] == "training" else "Bestätigung"
        teile.append(f"{name}: Start {datum(b['von'])} bis {datum(b['bis'])}")
    n_ab = len(herkunft.get("sicherheitsabstand") or [])
    wann = datum(herkunft.get("datum") or "") + (f", {herkunft['zeit']} Uhr" if herkunft.get("zeit") else "")
    ab = herkunft.get("ehrlich_ab") or herkunft["gelernt_bis"]
    # ehrlich = Zeitraum überschneidet sich mit KEINEM gelernten 12-Monats-Zeitraum (Start ab Ende des letzten)
    danach = [p for p in pr.get("perioden", []) if p["stichtag"][:10] >= ab and p.get("gueltig")]
    if danach:
        sieg = sum(1 for p in danach if p["rendite"]["risikowerk"] > p["rendite"]["welt"])
        ehrlich = (f"Der ehrliche Teil danach: {len(danach)} Test-{'Zeitraum' if len(danach) == 1 else 'Zeiträume'} "
                   f"(ab Start {datum(danach[0]['stichtag'])}) – dort war RisikoWerk {sieg} von {len(danach)} Mal "
                   f"besser als der Weltmarkt.")
    else:
        ehrlich = ("Einen ehrlichen Teil danach gibt es noch nicht: Alle Test-Zeiträume hier liegen in dieser Zeit. "
                   "Ob die gelernten Einstellungen wirklich besser sind, zeigen erst die nächsten Quartale "
                   "(und die Bilanz der echten Empfehlungen).")
    return (f'<div class="lernwarn" role="note"><b>⚠ Achtung: selbst gelernt</b>{e(herkunft["satz"])}'
            f'<small>Die Lern-Abteilung hat die heutigen Einstellungen am {e(wann)} übernommen. Sie hat dafür '
            f'diese Zeiträume angeschaut – {e("; ".join(teile))} (unten <span class="schraffur"></span> schraffiert).'
            + (f' Der Sicherheitsabstand dazwischen ({n_ab} Zeiträume) zählte nicht.' if n_ab else "")
            + f' {e(ehrlich)}</small></div>')


def pruefung_html(pr, profil, herkunft=None):
    """herkunft: backtest.lern_herkunft(...) – nur Anzeige (Hinweis + Schraffur), die Rechnung bleibt gleich."""
    if not pr or not (pr.get("zusammenfassung") or {}).get("anzahl"):
        return panel('<h3 class="titel">Prüf-Abteilung</h3><p class="leer">Noch kein Prüf-Ergebnis – '
                     'bitte <b>python start.py</b> ausführen.</p>', "var(--amber)", glow=False)
    z, ein = pr["zusammenfassung"], pr["einstellungen"]
    n, tq = z["anzahl"], z["trefferquote"]
    start = profil["monte_carlo"]["startbetrag_eur"]
    gross, saetze = pruefung_urteil(pr)
    kopf = (f'<div class="zeitmaschine">'
            f'<svg viewBox="0 0 64 64" class="uhr" aria-hidden="true"><circle cx="34" cy="34" r="24" fill="none" stroke="currentColor" stroke-width="4"/>'
            f'<path d="M34 20 V34 L44 40" fill="none" stroke="currentColor" stroke-width="4" stroke-linecap="round"/>'
            f'<path d="M4 18 L8 6 L18 14" fill="none" stroke="currentColor" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/></svg>'
            f'<p><b>So funktioniert die Zeitmaschine:</b> RisikoWerk springt zurück an {n} Stichtage '
            f'({datum(ein["erster_stichtag"])} bis {datum(ein["letzter_stichtag"])}, jedes Quartal). Dort kennt es nur die Kurse bis zu diesem Tag, '
            f'wählt mit genau denselben Regeln wie heute seine 3 Empfehlungen – und dann schauen wir, was in den '
            f'<b>{ein["halte_monate"]} Monaten danach</b> wirklich passiert ist. Nachrichten gibt es in der Vergangenheit nicht: '
            f'die Recherche-Stimmung zählt dort als neutral.</p></div>')
    urteil = (f'{lern_hinweis_html(pr, herkunft)}<div class="urteil">{e(gross)}</div>'
              f'<ul class="liste punkte urteil-saetze">{"".join(f"<li>{e(x)}</li>" for x in saetze)}</ul>')
    duelle = "".join(
        f'<div class="duell" style="--k:{PRUEF_FARBEN[v]}"><div class="dkopf"><span>RisikoWerk gegen</span>'
        f'<b>{e(pr["strategien"][v])}</b></div>'
        f'<div class="dzahl"><b>{tq[v]["besser"]}</b><span>von {tq[v]["von"]} gewonnen</span></div>'
        f'{pruef_streifen(pr, v, herkunft)}<div class="notiz">{e(PRUEF_ERKL[v])}</div></div>'
        for v in pr["vergleiche"])
    teil1 = panel(f'<h3 class="titel">Urteil der Prüf-Abteilung</h3>{kopf}{urteil}<div class="duelle">{duelle}</div>'
                  '<p class="erkl">Jedes Kästchen = ein Test-Zeitraum von 12 Monaten, links der älteste. '
                  '<span class="pos">Grün</span> = RisikoWerk hatte mehr Gewinn, <span class="neg">Rot</span> = weniger. '
                  'Maus auf ein Kästchen = genaue Zahlen.'
                  + (' <span class="schraffur"></span> Schraffiert = Zeitraum, auf dem die heutigen Einstellungen gelernt '
                     'wurden (dort zu freundlich).' if herkunft else "") + '</p>', "var(--lime)")

    k = pr.get("kette")
    teil2 = ""
    if k:
        reihenfolge = ["risikowerk", "welt", "sechzig_vierzig", "mischung"]
        serien = []
        for s in reihenfolge:
            c = k["kurven"][s]
            serien.append({"name": pr["strategien"][s], "kurz": PRUEF_KURZ[s], "farbe": PRUEF_FARBEN[s],
                           "x": np.array(c["tage"], dtype="datetime64[D]"), "y": np.array(c["wert"], dtype=float),
                           "dick": 2.6 if s == "risikowerk" else 1.8, "gestrichelt": s == "welt"})
        legende = '<div class="legende">' + "".join(
            f'<span><svg viewBox="0 0 14 14"><line x1="0" y1="7" x2="14" y2="7" stroke="{x["farbe"]}" stroke-width="3"'
            f'{" stroke-dasharray=" + chr(34) + "3 2" + chr(34) if x.get("gestrichelt") else ""}/></svg>{e(x["name"])}</span>'
            for x in serien) + "</div>"
        kacheln = "".join(
            f'<div class="kachel" style="--k:{PRUEF_FARBEN[s]}"><small>{e(PRUEF_KURZ[s])}</small>'
            f'<b>{euro(start * k["kennzahlen"][s]["endwert"] / 100)}</b>'
            f'<span>{pct(k["kennzahlen"][s]["rendite_pa"], 1, True)} pro Jahr<br>größter Verlust {pct(k["kennzahlen"][s]["max_drawdown"], 0)}'
            f'<br>Ertrag pro Risiko {zahl(k["kennzahlen"][s]["sharpe"], 2)}</span></div>'
            for s in reihenfolge)
        teil2 = panel(
            f'<h3 class="titel">Was wäre aus {euro(start)} geworden? {datum(k["stichtage"][0])} bis {datum(k["ende"])} '
            f'{hilfe("Jedes Jahr am Stichtag neu gewählt (nur ein Zeitraum pro Jahr, damit nichts doppelt zählt) und 12 Monate gehalten. Start = 100.")}</h3>'
            f'<div class="kacheln">{kacheln}</div>{legende}{svg_linien(serien, "Wert (Start = 100)")}'
            '<p class="erkl">Die Linien zeigen, wie sich 100 € entwickelt hätten, wenn man jedes Jahr am Stichtag die damaligen '
            'Empfehlungen gekauft und 12 Monate gehalten hätte. „Ertrag pro Risiko“ (Sharpe) rechnet den sicheren Euro-Zins heraus: '
            'höher = mehr Gewinn für jedes bisschen Schwankung. Maus über das Diagramm = Werte am jeweiligen Tag.</p>'
            + (f'<p class="warn">⚠ {sum(1 for s in k["stichtage"] if lern_rolle(herkunft, s) in ("training", "bestaetigung"))} '
               f'von {len(k["stichtage"])} Jahren dieser Kurve liegen in den Zeiträumen, auf denen die heutigen Einstellungen '
               f'gelernt wurden – die RisikoWerk-Linie sieht dort zu gut aus.</p>'
               if herkunft and any(lern_rolle(herkunft, s) in ("training", "bestaetigung") for s in k["stichtage"]) else ""))

    teil3 = panel('<h3 class="titel">Zeitstrahl – was hätte RisikoWerk wann empfohlen?</h3>'
                  f'{klasse_legende_icons()}{pruef_zeitstrahl(pr, herkunft)}'
                  '<p class="erkl">Je Karte: die 3 Empfehlungen am Stichtag (Symbol = Anlage-Klasse, Zahl = Anteil) und daneben, wie viel '
                  'das Paket in den 12 Monaten danach gebracht hat – mit dem Weltmarkt zum Vergleich (▲ besser, ▼ schlechter).'
                  + (' Schraffierte Karten mit „gelernt“ = auf diesen Zeiträumen wurden die heutigen Einstellungen gelernt.'
                     if herkunft else "") + '</p>',
                  glow=False)
    warn = "".join(f"<li>{e(h)}</li>" for h in pr.get("hinweise", []))
    teil4 = panel(f'<h3 class="titel">Ehrlich bleiben – was dieser Test NICHT kann</h3><ul class="liste ehrlich">{warn}</ul>'
                  f'<p class="notiz">Sicherer Zins im Test: {e(ein.get("sicherer_zins", ""))} · Kurse bis {datum(ein.get("kurse_bis", ""))} · '
                  f'gerechnet am {datum(pr.get("stand", ""))}.</p>', "var(--amber)", glow=False)
    return (teil1 + '<div class="abstand"></div>' + teil2 + ('<div class="abstand"></div>' if teil2 else "")
            + teil3 + '<div class="abstand"></div>' + teil4)


# ================================================================ Fach-Abteilungen

ABTEILUNG_FARBE = {"aktien": "#1f5fa8", "krypto": "#d4520c", "immobilien": "#1d8a3a", "anleihen_gold": "#5e5ce6"}
FIRMA_SVG = ('<svg viewBox="0 0 64 64" class="kopfbild" aria-hidden="true"><rect x="10" y="14" width="26" height="44" fill="none" '
             'stroke="currentColor" stroke-width="3.5"/><rect x="36" y="28" width="18" height="30" fill="none" stroke="currentColor" '
             'stroke-width="3.5"/><path d="M16 22h4M26 22h4M16 31h4M26 31h4M16 40h4M26 40h4M42 36h6M42 45h6M20 58v-8h6v8" '
             'stroke="currentColor" stroke-width="3.5"/><path d="M23 14V6" stroke="currentColor" stroke-width="3"/></svg>')


def sterne(n):
    n = max(0, min(5, int(n or 0)))
    return (f'<span class="sterne" role="img" aria-label="Vertrauen {n} von 5">{"★" * n}'
            f'<i>{"★" * (5 - n)}</i></span>')


def kurz_text(txt, n=170):
    txt = str(txt or "")
    return txt if len(txt) <= n else txt[:n].rsplit(" ", 1)[0] + " …"


def podest_html(plaetze, im_paket, tipps):
    """Mini-Podest (2 – 1 – 3). Höhe nach Platz, Score als Zahl, Marken: im Paket / Abteilungs-Tipp."""
    nach_platz = {p["platz"]: p for p in plaetze}
    stufen = []
    for nr in (2, 1, 3):
        p = nach_platz.get(nr)
        if not p:
            stufen.append(f'<div class="stufe s{nr} frei"><div class="block"><b>{nr}</b></div></div>')
            continue
        t = p["ticker"]
        marken = ""
        if t in im_paket:
            marken += f'<span class="mpaket">★ {im_paket[t]} %</span>'
        if t in tipps:
            marken += '<span class="mtipp">🎯 Tipp</span>'
        tip = (f"{p['name']} ({t})\nScore {zahl(p["score"], 2)} · Platz {p.get('platz_gesamt') or '–'} von allen"
               + "".join(f"\n▲ {x['name']} {x['note']}/100" for x in p["staerken"])
               + "".join(f"\n▼ {('−' + zahl(a['punkte'], 0) + ' Punkte: ') if a['punkte'] else ''}{a['grund']}" for a in p["abzuege"])
               + (f"\nIm Paket mit {im_paket[t]} %" if t in im_paket else "")
               + ("\nIn der EU kaufbar" if p.get("kaufbar_eu", True) is not False else "\nIn der EU meist nicht kaufbar"))
        stufen.append(f'<div class="stufe s{nr}{" impaket" if t in im_paket else ""}" style="--kk:{KLASSEN_INFO[p["klasse"]]["farbe"]}" '
                      f'data-tip="{e(tip)}"><div class="marken">{marken}</div>'
                      f'<div class="pticker">{e(t.replace("-USD", ""))}</div>{kauf_badge(p, tip=False)}<div class="pscore">{zahl(p["score"])}</div>'
                      f'<div class="block"><b>{nr}</b></div></div>')
    return f'<div class="podest">{"".join(stufen)}</div>'


def abteilung_liste(plaetze):
    zeilen = []
    for p in plaetze:
        st = " · ".join(f"{e(x['name'])} {x['note']}" for x in p["staerken"]) or "keine Teil-Note über dem Durchschnitt"
        abz = "".join(f'<div class="abzug">▼ {("−" + zahl(a["punkte"], 0) + " · ") if a["punkte"] else ""}{e(a["grund"])}</div>'
                      for a in p["abzuege"])
        zeilen.append(f'<li><b class="pl">{p["platz"]}</b><div><div class="an">{e(p["name"])} <span class="ticker">{e(p["ticker"])}</span> {kauf_badge(p)}</div>'
                      f'<div class="ast">▲ {st}</div>{abz}</div></li>')
    return f'<ol class="aliste">{"".join(zeilen)}</ol>' if zeilen else '<p class="leer">keine geeignete Anlage</p>'


def abteilung_vergleich(plaetze, rangliste_klasse):
    """Graue Zeile unter dem Podest: Anlagen der Klasse, die in der EU meist nicht kaufbar sind (nie empfohlen)."""
    if not plaetze:
        return ""
    chips = []
    for p in plaetze:
        vor = sum(1 for x in rangliste_klasse if (x.get("score") or 0) > (p.get("score") or 0))
        tip = (f"{p['name']} ({p['ticker']})\nScore {zahl(p['score'], 1)} – wäre Platz {vor + 1} der kaufbaren Anlagen"
               + "".join(f"\n▼ {a['grund']}" for a in p["abzuege"] if a["art"] != "kaufbar")
               + f"\n{bewertung.NICHT_KAUFBAR_TEXT}")
        chips.append(f'<span class="vchip" data-tip="{e(tip)}" tabindex="0">{e(p["ticker"].replace("-USD", ""))} '
                     f'<i>{zahl(p["score"])}</i></span>')
    return (f'<div class="avgl"><div class="avgl-t">{kauf_badge({"kaufbar_eu": False}, tip=False)} Zum Vergleich '
            f'(werden nie empfohlen):</div>{"".join(chips)}</div>')


def abteilung_tipp(tipp, im_paket, schwelle):
    if not tipp:
        return ""
    t = tipp["ticker"]
    status = (f'<span class="badge gruen">zählt bei Gleichstand (≤ {zahl(schwelle, 1)} Punkte)</span>' if tipp.get("zaehlt")
              else '<span class="badge grau">zählt noch nicht – Skeptiker-Prüfung fehlt</span>')
    paket = (f'<span class="badge gruen">✔ im Paket ({im_paket[t]} %)</span>' if t in im_paket
             else '<span class="badge grau">nicht im Paket</span>')
    platz = f" · Platz {tipp['platz_in_klasse']} der Klasse" if tipp.get("platz_in_klasse") else ""
    gegen = "".join(f"<li>{e(g)}</li>" for g in tipp.get("gegenargumente", [])[:2])
    return (f'<div class="atipp"><div class="atkopf">🎯 <b>Tipp der Abteilung:</b> <span class="ticker">{e(t)}</span>'
            f'{sterne(tipp.get("vertrauen"))}<small>Vertrauen {tipp.get("vertrauen")}/5{platz}</small></div>'
            f'<p data-tip="{e(tipp.get("begruendung", ""))}">{e(kurz_text(tipp.get("begruendung")))}</p>'
            + (f'<ul class="liste minus">{gegen}</ul>' if gegen else "")
            + (f'<small class="atstand">Text der Abteilung vom {e(datum(tipp["recherche_stand"]))} – Zahlen darin (z. B. Scores) '
               f'können seitdem veraltet sein; die aktuellen Punkte zeigt das Podest.</small>' if tipp.get("recherche_stand") else "")
            + f'<div class="atbadges">{status}{paket}</div></div>')


def abteilungen_html(ab, gewaehlt, w, final, bw, profil):
    if not ab:
        return panel('<h3 class="titel">Abteilungen</h3><p class="leer">Noch keine Ranglisten – bitte <b>python start.py</b> ausführen.</p>',
                     glow=False)
    schwelle = bewertung.gleichstand_punkte(profil)
    im_paket = {t: w[i] for i, t in enumerate(gewaehlt)}
    klasse_von = {t: bw["anlagen"][t]["klasse"] for t in bw["anlagen"]}
    gleich = {t: f["gleichstand"] for t, f in final.items() if f.get("gleichstand")}
    karten, n_im = [], 0
    for a in ab:
        farbe = ABTEILUNG_FARBE.get(a["id"], "var(--cyan)")
        drin = [t for t in gewaehlt if klasse_von.get(t) in a["klassen"]]
        if drin:
            n_im += 1
            chips = []
            for t in drin:
                kl = klasse_von[t]
                rang_kl = [x for x in bw["rangliste"] if klasse_von.get(x) == kl]
                nr = rang_kl.index(t) + 1 if t in rang_kl else None
                auf_podest = any(p["ticker"] == t for p in a["je_klasse"].get(kl, []))
                chips.append(f"{e(t)} {im_paket[t]} %" + ("" if auf_podest or not nr else f" (Platz {nr})"))
            badge = '<span class="abadge im">✔ IM PAKET: ' + " · ".join(chips) + "</span>"
        else:
            badge = '<span class="abadge nicht">✖ diesmal nicht im Paket</span>'
        tipp_ticker = {x["ticker"] for x in a["abteilungs_empfehlungen"]}
        teile = []
        for kl, plaetze in a["je_klasse"].items():
            titel = (f'<div class="aklasse" style="--k:{KLASSEN_INFO[kl]["farbe"]}">{icon(kl)}{e(KLASSEN_INFO[kl]["name"])}</div>'
                     if len(a["klassen"]) > 1 else "")
            tipp = next((x for x in a["abteilungs_empfehlungen"] if x["klasse"] == kl), None)
            regel = ""
            for t, g in gleich.items():
                if klasse_von.get(t) == kl:
                    regel = (f'<div class="aregel an">⚖ Gleichstand-Regel angewendet: <b>{e(t)}</b> statt {e(g["statt"])} '
                             f'(nur {zahl(g["abstand"], 2)} Punkte Abstand, Grenze {zahl(g["schwelle"], 1)})</div>')
            if not regel and tipp and tipp.get("zaehlt"):
                t = tipp["ticker"]
                if t in im_paket:
                    grund = "der Tipp lag ohnehin vorn."
                elif (bw["anlagen"].get(t) or {}).get("nur_vergleich"):
                    grund = "der Tipp ist in der EU meist nicht kaufbar und darf darum nicht empfohlen werden."
                elif (bw["anlagen"].get(t) or {}).get("unter_sicherem_zins"):
                    grund = "der Tipp ist nicht wählbar (Ertrag unter dem sicheren Zins, die Klasse hat Besseres)."
                else:
                    grund = (f"der Abstand war größer als {zahl(schwelle, 1)} Punkte "
                             "(oder eine Paket-Regel passte nicht, z. B. fast gleicher Verlauf).")
                regel = f'<div class="aregel">⚖ Gleichstand-Regel nicht angewendet: {e(grund)}</div>'
            tipp_html = (abteilung_tipp(tipp, im_paket, schwelle) if tipp else
                         '<div class="atipp leer">🎯 Noch kein Tipp der Abteilung – kommt mit der nächsten Recherche '
                         '(<b>/analyse</b> in Claude Code).</div>')
            vgl = abteilung_vergleich((a.get("vergleich") or {}).get(kl, []), plaetze)
            teile.append(f'<div class="ateil">{titel}{podest_html(plaetze, im_paket, tipp_ticker)}{abteilung_liste(plaetze)}'
                         f'{vgl}{tipp_html}{regel}</div>')
        icons = "".join(f'<span style="--k:{KLASSEN_INFO[kl]["farbe"]}">{icon(kl)}</span>' for kl in a["klassen"])
        aus = ('<div class="notiz">Ausgeschlossen: ' + ", ".join(f'{e(x["ticker"])} ({e(x["grund"])})' for x in a["ausgeschlossen"])
               + "</div>") if a["ausgeschlossen"] else ""
        breit = " breit" if len(a["klassen"]) > 1 else ""
        karten.append(f'<div class="abteil{breit}" style="--k:{farbe}"><div class="frame"><div class="inner">'
                      f'<div class="akopf"><div class="aicons">{icons}</div><div><div class="aname">{e(a["name"])}</div>'
                      f'<div class="notiz">{a["anzahl_bewertet"]} Anlagen bewertet</div></div>{badge}</div>'
                      f'<div class="ateile">{"".join(teile)}</div>{aus}</div></div></div>')
    kopf = (f'<div class="kopfzeile" style="--k:var(--orange)">{FIRMA_SVG}<p><b>Vier Fach-Abteilungen – wie Spezialisten-Teams.</b> '
            'Jede schaut nur auf ihren Markt und zeigt ihre besten 3 nach Score (Podest). Die Fach-Agenten recherchieren dazu und '
            'geben einen <b>Tipp</b> ab (Vertrauen 1–5 Sterne). Der Tipp ist nur <b>Zünglein an der Waage</b>: Liegen zwei Anlagen '
            f'derselben Klasse höchstens <b>{zahl(schwelle, 1)} Punkte</b> auseinander, gewinnt der Tipp – sonst entscheidet allein der Score. '
            'Zählen darf ein Tipp erst, wenn der Skeptiker die Recherche geprüft hat. Am Ende wählt der Chef 3 Anlagen aus 3 verschiedenen Klassen. '
            'Aufs Podest kommen nur Anlagen, die man in der EU kaufen kann; US-Fonds stehen grau darunter zum Vergleich.</p></div>')
    urteil = (f'<div class="urteil orange">{n_im} von {len(ab)} Abteilungen sind im Paket vertreten.'
              '<small>★ = im Paket (mit Anteil) · 🎯 = Tipp der Abteilung · Maus auf einen Podest-Platz = Gründe und Abzüge</small></div>')
    return (panel(f'<h3 class="titel">So arbeiten die Abteilungen</h3>{kopf}{urteil}', "var(--orange)", glow=False)
            + f'<div class="abstand"></div><div class="abteilungen">{"".join(karten)}</div>')


# ================================================================ Offline-Hinweis

def offline_banner(status):
    """Gelbes Warnband ganz oben, wenn daten.py ohne Internet gelaufen ist (cache/status.json: "offline")."""
    status = status or {}
    schnell = status.get("schnell")
    if isinstance(schnell, dict):
        von, bis = str(schnell.get("kurse_von") or ""), str(schnell.get("kurse_bis") or "")
        wann = (f"Kurse vom {datum(von)}" if von == bis else f"Kurse vom {datum(von)} bis {datum(bis)}") if von else "gespeicherte Kurse"
        return (f'<div class="offline schnell" role="status"><b>⚡ SCHNELL-MODUS</b> · Ohne Download neu gerechnet – {e(wann)}. '
                f'<span>Für frische Kurse einfach ohne <b>--schnell</b> starten.</span></div>')
    if status.get("offline") is not True:
        return ""
    staende = sorted(str(a.get("stand")) for a in status.get("alter_cache_genutzt") or []
                     if isinstance(a, dict) and a.get("stand"))
    wann = f"Kurse vom {datum(staende[0][:10])} genutzt" if staende else "gespeicherte Kurse genutzt"
    return (f'<div class="offline" role="alert"><b>⚠ OFFLINE-MODUS</b> · Kein Internet – {e(wann)}. '
            f'<span>Die Zahlen sind so alt wie die gespeicherten Kurse. Mit Internet einfach noch einmal starten.</span></div>')


# ================================================================ Bilanz (Empfehlungs-Tagebuch)

HORIZONT_NAME = {1: "1 Monat", 3: "3 Monate", 6: "6 Monate", 12: "12 Monate"}

TAGEBUCH_SVG = ('<svg viewBox="0 0 64 64" class="kopfbild" aria-hidden="true"><rect x="12" y="6" width="40" height="52" rx="3" '
                'fill="none" stroke="currentColor" stroke-width="4"/><path d="M20 6 V58" stroke="currentColor" stroke-width="4"/>'
                '<path d="M28 20 H44 M28 30 H44 M28 40 H38" stroke="currentColor" stroke-width="3.5" stroke-linecap="round"/></svg>')
GEHIRN_SVG = ('<svg viewBox="0 0 64 64" class="kopfbild" aria-hidden="true"><path d="M30 10 C22 8 14 14 15 22 C8 24 7 34 13 38 '
              'C11 46 18 53 26 50 C28 55 32 56 32 56 V12 C32 11 31 10 30 10 Z M34 10 C42 8 50 14 49 22 C56 24 57 34 51 38 '
              'C53 46 46 53 38 50 C36 55 32 56 32 56" fill="none" stroke="currentColor" stroke-width="3.5" stroke-linejoin="round"/>'
              '<path d="M22 26 C26 26 27 30 27 33 M42 26 C38 26 37 30 37 33 M22 42 H27 M37 42 H42" fill="none" '
              'stroke="currentColor" stroke-width="3" stroke-linecap="round"/></svg>')


def bilanz_chips(picks):
    return "".join(
        f'<div class="chip" style="--k:{KLASSEN_INFO.get(p["klasse"], {}).get("farbe", "#86868b")}" '
        f'data-tip="{e(p["name"] + " (" + p["ticker"] + ")" + chr(10) + str(p["anteil"]) + " % · Kurs damals " + euro2(p.get("kurs_eur")) + (" am " + datum(p["kurs_datum"]) if p.get("kurs_datum") else ""))}">'
        f'{icon(p["klasse"])}<b>{p["anteil"]} %</b><span>{e(p["ticker"].replace("-USD", ""))}</span></div>'
        for p in picks)


def euro2(x):
    return "–" if x is None else zahl(x, 2) + " €"


def bilanz_meilensteine(eintrag):
    """Fortschritts-Leiste 1 · 3 · 6 · 12 Monate für einen Tagebuch-Eintrag."""
    offen = {o["monate"]: o["ab"] for o in eintrag.get("offen", [])}
    knoten = []
    for h in [1, 3, 6, 12]:
        r = eintrag["ergebnisse"].get(str(h))
        if r and r.get("auswertbar"):
            sieg = r["besser"]
            tip = (f"Nach {HORIZONT_NAME[h]} (bis {datum(r['bis'])})\nRisikoWerk: {pct(r['paket'], 1, True)}\n"
                   f"Weltmarkt: {pct(r['welt'], 1, True)}")
            knoten.append(f'<div class="mk fertig {"sieg" if sieg else "nieder"}" data-tip="{e(tip)}"><i><em>{"▲" if sieg else "▼"}</em></i>'
                          f'<b>{HORIZONT_NAME[h]}</b><span>{pct(r["paket"], 1, True)} · Welt {pct(r["welt"], 1, True)}</span></div>')
        elif r:
            knoten.append(f'<div class="mk fertig"><i><em>?</em></i><b>{HORIZONT_NAME[h]}</b><span>Kurse fehlen</span></div>')
        else:
            knoten.append(f'<div class="mk"><i><em>{h}</em></i><b>{HORIZONT_NAME[h]}</b><span>ab {datum(offen.get(h, ""))}</span></div>')
    return f'<div class="meilen">{"".join(knoten)}</div>'


def bilanz_zelle(eintrag, h):
    r = eintrag["ergebnisse"].get(str(h))
    if not r:
        ab = next((o["ab"] for o in eintrag.get("offen", []) if o["monate"] == h), "")
        return f'<td class="wartet" data-tip="Wird ab {e(datum(ab))} ausgewertet">ab {datum(ab)}</td>'
    if not r.get("auswertbar"):
        return '<td class="wartet">Kurse fehlen</td>'
    tip = f"Bis {datum(r['bis'])}\nRisikoWerk: {pct(r['paket'], 1, True)}\nWeltmarkt: {pct(r['welt'], 1, True)}"
    return (f'<td data-tip="{e(tip)}"><b class="{"pos" if r["paket"] >= 0 else "neg"}">{pct(r["paket"], 1, True)}</b>'
            f'<span class="{"sieg" if r["besser"] else "nieder"}">{"▲" if r["besser"] else "▼"} Welt {pct(r["welt"], 1, True)}</span></td>')


def bilanz_html(bil):
    kopf = (f'<div class="kopfzeile" style="--k:var(--amber)">{TAGEBUCH_SVG}<p><b>So funktioniert das Tagebuch:</b> Jede Analyse '
            'schreibt ihre 3 Empfehlungen mit Datum und Kurs auf (höchstens ein Eintrag pro Tag – die letzte Analyse des Tages zählt). '
            'Später schaut RisikoWerk nach, was <b>wirklich</b> daraus geworden ist: nach 1, 3, 6 und 12 Monaten – immer im Vergleich '
            'zum Weltmarkt im selben Zeitraum. Das ist der ehrlichste Test, den es gibt: echte Zukunft statt Zeitmaschine.</p></div>')
    if not bil or bil.get("status") == "leer" or not bil.get("eintraege"):
        return panel(f'<h3 class="titel">Bilanz</h3>{kopf}<div class="urteil gelb">Das Tagebuch ist noch leer.</div>'
                     '<p class="leer">Der nächste Lauf von <b>python start.py</b> schreibt den ersten Eintrag.</p>', "var(--amber)")
    neuester = bil["eintraege"][-1]
    zus = bil.get("zusammenfassung") or {}
    if bil["status"] == "wartet":
        erster = bil["eintraege"][0]
        n = bil["anzahl_eintraege"]
        gross = f'<div class="urteil gelb">📓 Bilanz startet – erste Auswertung in 1 Monat</div>'
        text = (f'<p class="bigtext">Am <b>{datum(bil.get("naechste_auswertung"))}</b> schaut RisikoWerk zum ersten Mal nach, was aus '
                f'der Empfehlung vom {datum(erster["datum"])} geworden ist. Bis dahin wird nur gesammelt'
                f'{f" ({n} Einträge im Tagebuch)" if n > 1 else ""}.</p>')
    else:
        n_b = sum(z["besser"] for z in zus.values())
        n_a = sum(z["anzahl"] for z in zus.values())
        gross = (f'<div class="urteil gelb">📓 Bisher {n_b} von {n_a} Auswertung{"en" if n_a != 1 else ""} besser als der Weltmarkt'
                 f'<small>{e(bil["text"])}</small></div>')
        text = ""
    kacheln = ""
    if zus:
        teile = []
        for h in [1, 3, 6, 12]:
            z = zus.get(str(h))
            if not z:
                teile.append(f'<div class="kachel leer" style="--k:#86868b"><small>Nach {HORIZONT_NAME[h]}</small><b>–</b>'
                             f'<span>noch nicht erreicht</span></div>')
                continue
            teile.append(f'<div class="kachel" style="--k:var(--amber)"><small>Nach {HORIZONT_NAME[h]}</small>'
                         f'<b>{z["besser"]} von {z["anzahl"]}</b><span>besser als der Weltmarkt<br>Ø RisikoWerk {pct(z["paket_mittel"], 1, True)}'
                         f' · Ø Welt {pct(z["welt_mittel"], 1, True)}</span></div>')
        kacheln = f'<div class="kacheln">{"".join(teile)}</div>'
    bisher = neuester.get("bisher")
    stand_txt = (f'Seit der Empfehlung ({bisher["tage"]} Tage): RisikoWerk {pct(bisher["paket"], 1, True)}, '
                 f'Weltmarkt {pct(bisher["welt"], 1, True)} – noch zu kurz für ein Urteil.' if bisher
                 else "Heute notiert – die Uhr läuft ab jetzt.")
    karte = (f'<div class="tbkarte"><div class="tbkopf"><span>Neuester Eintrag · {datum(neuester["datum"])}</span>'
             f'<small>{e(stand_txt)}</small></div><div class="chips">{bilanz_chips(neuester["empfehlungen"])}</div>'
             f'{bilanz_meilensteine(neuester)}</div>')
    zeilen = "".join(
        f'<tr><td class="dat">{datum(x["datum"])}</td><td><div class="chips">{bilanz_chips(x["empfehlungen"])}</div></td>'
        + "".join(bilanz_zelle(x, h) for h in [1, 3, 6, 12]) + "</tr>"
        for x in reversed(bil["eintraege"][-12:]))
    tabelle = (f'<div class="tabwrap"><table class="tagebuch"><thead><tr><th>Datum</th><th>Empfehlung (Anteil)</th>'
               + "".join(f"<th>nach {HORIZONT_NAME[h]}</th>" for h in [1, 3, 6, 12]) + f'</tr></thead><tbody>{zeilen}</tbody></table></div>')
    return panel(
        f'<h3 class="titel">Bilanz – echte Ergebnisse statt Zeitmaschine</h3>{kopf}{gross}{text}{kacheln}{karte}'
        f'<h3 class="titel unter">Tagebuch (neueste zuerst{", die letzten 12" if len(bil["eintraege"]) > 12 else ""})</h3>{tabelle}'
        '<p class="erkl">Gerechnet wie in der Prüf-Abteilung: Kauf zum letzten Kurs am Tag der Empfehlung, halten ohne Umschichten, '
        'in Euro, ohne Gebühren und Steuern. ▲ = besser als der Weltmarkt (MSCI World) im selben Zeitraum, ▼ = schlechter. '
        'Maus auf ein Feld = genaue Zahlen. Im Tagebuch steht nichts Persönliches – nur Datum, Anlagen, Anteile und Kurse.</p>',
        "var(--amber)")


# ================================================================ Lern-Abteilung

def lern_balken(k, alt, neu, gross):
    """Eine Zeile: Einstellung heute (grau) gegen Variante (cyan), gleiche Skala."""
    import lernen
    name = lernen.PARAMETER[k][1]
    geaendert = alt != neu
    w_alt, w_neu = max(0.0, alt / gross * 100), max(0.0, neu / gross * 100)
    return (f'<div class="lzeile{" geaendert" if geaendert else ""}"><div class="lname">{"◆ " if geaendert else ""}{e(name)}</div>'
            f'<div class="lbars"><div class="lb alt" data-tip="{e(name)}: heute {e(lernen.wert_text(k, alt))}"><i style="width:{w_alt:.1f}%"></i>'
            f'<span>{e(lernen.wert_text(k, alt))}</span></div>'
            f'<div class="lb neu" data-tip="{e(name)}: Variante {e(lernen.wert_text(k, neu))}"><i style="width:{w_neu:.1f}%"></i>'
            f'<span>{e(lernen.wert_text(k, neu))}</span></div></div></div>')


def lern_test(titel, teil, erg, namen=("heute", "Variante")):
    t = erg[teil]
    n_a, n_k = namen
    a, k = t["alt"], t["kandidat"]
    durch = not any(g.get("test") == teil for g in erg.get("pruefpunkte", []) if isinstance(g, dict))
    if erg["alt"] == erg["bester_kandidat"]:
        urteil = '<span class="badge grau">kein Herausforderer</span>'
    else:
        urteil = (f'<span class="badge {"gruen" if durch else "rot"}">{"✔ bestanden" if durch else "✘ nicht bestanden"}</span>')
    gross = max(abs(a["ziel"]), abs(k["ziel"]), 1e-9)

    def balken(wert, klasse, wer):
        return (f'<div class="lb {klasse}" data-tip="Ziel-Punkte {wer}: {zahl(wert, 2)}"><i style="width:{max(0.0, wert) / gross * 100:.1f}%"></i>'
                f'<span>{zahl(wert, 2)}</span></div>')
    gruende = "".join(f"<li>{e(g['text'])}</li>" for g in erg.get("pruefpunkte", [])
                      if isinstance(g, dict) and g.get("test") == teil and erg["alt"] != erg["bester_kandidat"])
    return (f'<div class="ltest"><div class="ltkopf"><b>{e(titel)}</b>{urteil}</div>'
            f'<div class="notiz">{datum(t["von"])} bis {datum(t["bis"])} · {t["anzahl"]} Test-Zeiträume à 12 Monate</div>'
            f'<div class="lzeile"><div class="lname">Ziel-Punkte</div><div class="lbars">{balken(a["ziel"], "alt", n_a)}'
            f'{balken(k["ziel"], "neu", n_k)}</div></div>'
            f'<table class="lwerte"><tr><th></th><th>{e(n_a)}</th><th>{e(n_k)}</th></tr>'
            f'<tr><td>Ertrag pro Risiko</td><td>{zahl(a["sharpe"], 2)}</td><td>{zahl(k["sharpe"], 2)}</td></tr>'
            f'<tr><td>Schlimmster Absturz</td><td>{pct(a["schlimmster_absturz"], 1)}</td><td>{pct(k["schlimmster_absturz"], 1)}</td></tr>'
            f'<tr><td>Ø größter Verlust</td><td>{pct(a.get("verlust_mittel"), 1)}</td><td>{pct(k.get("verlust_mittel"), 1)}</td></tr>'
            f'<tr><td>Ø Ergebnis in 12 Monaten</td><td>{pct(a["rendite_mittel"], 1, True)}</td><td>{pct(k["rendite_mittel"], 1, True)}</td></tr>'
            f'</table>{lern_rauschen(t.get("rausch_pruefung"))}{f"<ul class=liste-klein>{gruende}</ul>" if gruende else ""}</div>')


def lern_rauschen(pr):
    """Bild zur Zufalls-Prüfung eines Tests: Balken „Verbesserung“ mit Strich bei „nötig“, darunter die Jahrgänge
    als Punkte (grün = besser, grau = gleich, rot = schlechter). Alte Lern-Runden ohne diese Prüfung: nichts."""
    if not pr or pr.get("verbesserung") is None:
        return ""
    plus, noetig = float(pr["verbesserung"]), float(pr["noetig"])
    gross = max(noetig, plus, 1e-9) * 1.15
    ok = plus >= noetig - 1e-9
    zufall = pr.get("rauschen")
    tip = (f"Verbesserung der Ziel-Punkte: {zahl(plus, 2)}. Nötig: mindestens {zahl(noetig, 2)}. "
           + (f"Die Ziel-Punkte schwanken in diesem Test schon durch Zufall um etwa ±{zahl(zufall, 2)} "
              f"(geschätzt, indem die Test-Jahre viele Male neu gemischt wurden). Verlangt wird das {zahl(pr.get('faktor', 2), 1)}-Fache, "
              f"mindestens aber {zahl(pr.get('mindest', 0.05), 2)}." if zufall is not None else ""))
    leiste = (f'<div class="lrausch" data-tip="{e(tip)}"><div class="lrkopf"><span>Mehr als Zufall?</span>'
              f'<b class="{"ja" if ok else "nein"}">{"ja" if ok else "nein"}</b></div>'
              f'<div class="lmeter"><i class="{"ja" if ok else "nein"}" style="width:{max(0.0, plus) / gross * 100:.1f}%"></i>'
              f'<u style="left:{noetig / gross * 100:.1f}%"></u></div>'
              f'<div class="lrtext">Verbesserung {"+" if plus > 0 else ""}{zahl(plus, 2)} · nötig {zahl(noetig, 2)}'
              + (f' (Zufall ±{zahl(zufall, 2)})' if zufall is not None else "") + '</div></div>')
    j = pr.get("jahrgaenge")
    if j and j.get("bloecke"):
        wort = {"besser": "besser", "gleich": "gleich (dieselben Anlagen oder fast gleiches Ergebnis)", "schlechter": "schlechter"}
        punkte = "".join(f'<i class="lj {e(b["ergebnis"])}" data-tip="{e(datum(b["von"]) + " bis " + datum(b["bis"]) + ": Variante " + wort.get(b["ergebnis"], b["ergebnis"]))}"></i>'
                         for b in j["bloecke"])
        leiste += (f'<div class="ljahre"><span>Jahrgänge besser: <b>{j["besser"]} von {j["anzahl"]}</b>'
                   f'{" (nötig " + str(j["noetig"]) + ")" if pr.get("mehrheit") else ""}</span>{punkte}</div>')
    return leiste


def lern_zeitleiste(erg):
    """Bild: welche Stichtage waren Training, Sicherheitsabstand, Bestätigung?"""
    tr, be, ab = erg["training"], erg["bestaetigung"], erg.get("sicherheitsabstand") or []
    teile = [("training", tr["anzahl"], f"Training · {tr['von'][:4]}–{tr['bis'][:4]}",
              f"Training: {tr['anzahl']} Stichtage ({datum(tr['von'])} bis {datum(tr['bis'])}) – hier sucht die Lern-Abteilung die beste Variante."),
             ("abstand", len(ab), "Abstand", "Sicherheitsabstand: diese Zeiträume überschneiden sich mit dem zweiten Test und zählen nirgends."),
             ("bestaetigung", be["anzahl"], f"Bestätigung · {be['von'][:4]}–{be['bis'][:4]}",
              f"Bestätigung: {be['anzahl']} neueste Stichtage ({datum(be['von'])} bis {datum(be['bis'])}) – die Variante muss hier noch einmal gewinnen.")]
    return ('<div class="lzeit">' + "".join(
        f'<div class="lz {k}" style="flex:{max(n, 1)}" data-tip="{e(tip)}"><span>{e(txt) if n else ""}</span></div>'
        for k, n, txt, tip in teile if n) + '</div>')


def lernen_html(historie, profil):
    import lernen
    kopf = (f'<div class="kopfzeile" style="--k:var(--violet)">{GEHIRN_SVG}<p><b>So lernt RisikoWerk:</b> Die Lern-Abteilung probiert '
            'Varianten der Regeln aus (wie stark zählen Ertrag pro Risiko, Absicherung, Mischung und Trend? Wie hoch sind die Abzüge?). '
            'Jede Variante muss durch die Zeitmaschine. Erst <b>Training</b> mit den älteren Jahren, dann ein <b>zweiter Test</b> mit den '
            'neuesten Jahren, die beim Aussuchen nicht angeschaut wurden. Nur wenn beide Tests klar besser sind – ohne mehr Verlust-Risiko – '
            'wird die Regel übernommen. Sonst bleibt alles, wie es ist. Die Sicherheits-Grenzen (z. B. Krypto höchstens 10 %) ändert sie nie.</p></div>')
    if not historie:
        return panel(f'<h3 class="titel">Was hat das System gelernt?</h3>{kopf}<div class="urteil lila">Noch keine Lern-Runde.</div>'
                     '<p class="leer">Starten mit <b>python lernen.py</b> – oder automatisch alle 7 Tage über start.py.</p>', "var(--violet)")
    erg = historie[-1]
    uebernommen = erg["entscheidung"] == "uebernommen"
    zurueck = erg["entscheidung"] == "zurueckgenommen"
    if zurueck:
        z = erg.get("zurueckgenommen") or {}
        wann = datum(z.get("datum")) + (f', {z["zeit"]} Uhr' if z.get("zeit") else "")
        gross = (f'<div class="urteil gelb">↩ Änderung zurückgenommen'
                 f'<small>Nachprüfung vom {datum(erg["datum"])}{", " + e(erg["zeit"]) + " Uhr" if erg.get("zeit") else ""}: '
                 f'die Übernahme vom {e(wann)} hält der strengeren Regel nicht stand</small></div>'
                 f'<p class="bigtext">{e(erg["grund"])}</p>')
    else:
        gross = (f'<div class="urteil {"gruen" if uebernommen else "lila"}">{"✔ Neue Regel übernommen" if uebernommen else "■ Nichts geändert"}'
                 f'<small>Lern-Runde vom {datum(erg["datum"])}, {erg["kandidaten"]} Varianten getestet</small></div>'
                 f'<p class="bigtext">{e(erg["grund"])}</p>')
    alt, neu = erg["alt"], erg["bester_kandidat"]
    skala = {k: 60 for k in lernen.GEWICHTE + lernen.FEST}
    skala.update({"waehrung_abzug": 20, "eng_abzug": 20, "trend_deckel": 1.0})
    zeilen = "".join(lern_balken(k, alt[k], neu[k], skala[k]) for k in lernen.PARAMETER if k in alt and k in neu)
    if zurueck:
        legende = ('<div class="legende"><span><i class="lq alt"></i>zurückgenommen</span><span><i class="lq neu"></i>'
                   'wieder gültig (Stand vorher)</span><span>◆ = geändert</span></div>')
        links_titel = "Einstellungen: zurückgenommen gegen wieder gültig"
    else:
        legende = ('<div class="legende"><span><i class="lq alt"></i>heute</span><span><i class="lq neu"></i>'
                   f'{"neu (übernommen)" if uebernommen else "beste Variante im Training (nicht übernommen)"}</span>'
                   '<span>◆ = geändert</span></div>')
        links_titel = f'Einstellungen: heute gegen {"neu" if uebernommen else "Herausforderer"}'
    links = (f'<div><h3 class="titel">{links_titel}</h3>{legende}{zeilen}'
             '<p class="notiz">Das Recherche-Gewicht bleibt fest: In der Zeitmaschine gibt es keine Nachrichten, also kann es dort nicht geprüft werden.</p></div>')
    namen = ("vorher", "zurückgen.") if zurueck else ("heute", "Variante")
    pruef_titel = "Nachprüfung der Übernahme" if zurueck else "Zwei Prüfungen"
    rechts = (f'<div><h3 class="titel">{pruef_titel} {hilfe("Ziel-Punkte = Ertrag pro Risiko (Sharpe der 12-Monats-Ergebnisse über dem sicheren Zins) minus Strafe für den schlimmsten Absturz. Höher = besser. Nicht die reine Rendite!")}</h3>'
              f'{lern_zeitleiste(erg)}<div class="ltests">{lern_test("Test 1: Training", "training", erg, namen)}'
              f'{lern_test("Test 2: Bestätigung", "bestaetigung", erg, namen)}</div></div>')
    abstand = int(lernen.einstellungen(profil)["abstand_tage"])
    naechste = naechster_tag(erg["datum"], abstand)
    n_ae = sum(1 for h in historie if h.get("entscheidung") == "uebernommen")
    n_zurueck = sum(1 for h in historie if h.get("entscheidung") == "zurueckgenommen")
    farbe = {"uebernommen": "sieg", "zurueckgenommen": "zurueck"}
    streifen = "".join(f'<i class="{farbe.get(h.get("entscheidung"), "grau")}" '
                       f'data-tip="{e(datum(h.get("datum")) + chr(10) + (h.get("grund") or ""))}"></i>' for h in historie[-40:])
    r = erg.get("regel") or {}
    jetzt = lernen.einstellungen(profil)
    zufall_text = (f'Weil sich die 12-Monats-Zeiträume überschneiden (alle 3 Monate startet einer, jeder läuft 12 Monate), '
                   f'schwanken die Ziel-Punkte schon durch Zufall stark. Darum misst RisikoWerk in jedem Test, wie groß diese '
                   f'Zufalls-Schwankung ist, und verlangt eine Verbesserung von mindestens dem <b>{zahl(jetzt["rauschen_faktor"], 1)}-Fachen</b> '
                   f'davon (nie weniger als {zahl(jetzt["schwelle_ziel"], 2)} Punkte)'
                   + (' – und die neue Regel muss in der <b>Mehrheit der Jahrgänge</b> besser sein, nicht nur in einem.'
                      if jetzt["mehrheit_jahre"] else '.'))
    if zurueck:
        regel_text = (f'Seit 22.12.2026 gilt eine strengere Regel. {zufall_text} Die letzte Übernahme wurde damit nachgeprüft: '
                      f'Sie bestand den zweiten Test nicht, darum wurde sie zurückgenommen – es gelten wieder die Einstellungen von vorher. '
                      f'Außerdem darf eine neue Regel weder den schlimmsten Absturz noch den typischen Verlust um mehr als '
                      f'{pct(r.get("toleranz_absturz", 0.01), 0)}-Punkt vergrößern. ')
    elif "rauschen_faktor" in r:
        regel_text = (f'Regel: übernommen wird nur, was in beiden Tests klar mehr ist als Zufall. {zufall_text} Außerdem darf weder der '
                      f'schlimmste Absturz noch der typische Verlust um mehr als {pct(r.get("toleranz_absturz", 0.01), 0)}-Punkt größer werden. ')
    else:
        regel_text = (f'Regel dieser Lern-Runde: übernommen wurde, wenn die Variante in beiden Tests mindestens '
                      f'<b>{zahl(r.get("schwelle_ziel", 0.05), 2)}</b> Ziel-Punkte mehr hatte und weder der schlimmste Absturz noch der '
                      f'typische Verlust um mehr als {pct(r.get("toleranz_absturz", 0.01), 0)}-Punkt größer wurde. '
                      f'<b>Ab der nächsten Lern-Runde gilt eine strengere Regel:</b> {zufall_text} ')
    fuss = (f'<p class="erkl">{regel_text}'
            f'Bisher {len(historie) - n_zurueck} Lern-Runde{"n" if len(historie) - n_zurueck != 1 else ""}, '
            f'{n_ae} Änderung{"en" if n_ae != 1 else ""}'
            f'{f", davon {n_zurueck} wieder zurückgenommen" if n_zurueck else ""}. '
            f'Nächste Lern-Runde: ab {datum(naechste)} (alle {abstand} Tage, oder sofort mit <b>python lernen.py</b>). '
            f'Alle Entscheidungen stehen in lernen/historie.jsonl.</p>'
            f'<div class="lverlauf" aria-label="Verlauf der Lern-Runden"><span>Lern-Runden bisher (grün = Regel geändert, gelb = zurückgenommen):</span>{streifen}</div>')
    return panel(f'<h3 class="titel">Was hat das System gelernt?</h3>{kopf}{gross}<div class="zwei lernen">{links}{rechts}</div>{fuss}',
                 "var(--violet)")


def naechster_tag(tag, tage):
    try:
        return (dt.date.fromisoformat(str(tag)) + dt.timedelta(days=int(tage))).isoformat()
    except ValueError:
        return ""


# ================================================================ HTML

CSS = """
:root{--bg:#f5f5f7;--flaeche:#ffffff;--text:#1d1d1f;--text2:#6e6e73;--linie:#d2d2d7;--blau:#1f5fa8;--gruen:#1d8a3a;--rot:#d70015;--orange:#b25000;
--gruen-t:#187a33;--fein:#e8e8ed;--feld:#f5f5f7;--panel:#ffffff;--line:var(--linie);--muted:#6e6e73;
--cyan:var(--blau);--magenta:#af52de;--lime:var(--gruen);--amber:var(--orange);--violet:#5e5ce6;--red:var(--rot);--green:var(--gruen);
--sans:-apple-system,BlinkMacSystemFont,"SF Pro Display","SF Pro Text","Helvetica Neue","Segoe UI",Arial,sans-serif;
--mono:ui-monospace,"SF Mono",Consolas,monospace}
*{box-sizing:border-box}
/* --kt = Klassenfarbe für Schrift (dunkler, damit WCAG AA), --kg = für große Zahlen */
*{--kt:color-mix(in srgb,var(--k,var(--blau)) 72%,#000);--kg:color-mix(in srgb,var(--k,var(--blau)) 86%,#000)}
html{background:var(--bg);-webkit-text-size-adjust:100%;scroll-padding-top:64px}
body{margin:0;color:var(--text);font:17px/1.47 var(--sans);background:var(--bg);min-height:100vh;
-webkit-font-smoothing:antialiased;font-variant-numeric:tabular-nums}
.topbar{position:sticky;top:0;z-index:60;height:52px;background:rgba(251,251,253,.8);
-webkit-backdrop-filter:saturate(180%) blur(20px);backdrop-filter:saturate(180%) blur(20px);border-bottom:1px solid rgba(0,0,0,.08)}
.tb-in{max-width:1100px;margin:0 auto;height:100%;padding:0 22px;display:flex;align-items:center;gap:24px}
.tb-logo{font-weight:600;font-size:19px;letter-spacing:-.01em;color:var(--text);text-decoration:none;flex:none}
.tb-links{display:flex;gap:28px;margin-left:auto;overflow-x:auto;white-space:nowrap;scrollbar-width:none;min-width:0}
.tb-links::-webkit-scrollbar{display:none}
.tb-links a{font-size:13px;color:var(--text);opacity:.82;text-decoration:none;transition:opacity .2s,color .2s}
.tb-links a:hover{opacity:1;color:var(--blau)}
.tb-links a[aria-current]{opacity:1;font-weight:600}
.wrap{max-width:1100px;margin:0 auto;padding:0 22px 96px}
header.hero{padding:76px 0 0;text-align:center}
.top{display:flex;flex-direction:column;align-items:center;gap:16px;margin-bottom:36px}
.logo{font:700 56px/1.07 var(--sans);letter-spacing:-.02em;color:var(--text);margin:0}
.logo span{color:var(--text)}
.mission{font-size:21px;line-height:1.38;color:var(--text2);margin-top:12px}
.zeit{font-size:14px;color:var(--text2)}
.zeit b{font-weight:600;color:var(--text);margin-right:8px}
.status{font-size:14px;color:var(--text2);display:flex;flex-wrap:wrap;gap:8px 28px;align-items:center;justify-content:center}
.status .on{color:var(--gruen-t);font-weight:600}
.status .on::before{content:"";display:inline-block;width:8px;height:8px;border-radius:50%;background:var(--gruen);margin-right:8px;vertical-align:1px}
.status b{color:var(--text);font-weight:600}
.sprung{display:flex;gap:10px;flex-wrap:wrap;justify-content:center;margin:24px 0 0}
.sprung a{color:var(--blau);text-decoration:none;font-size:14px;padding:8px 18px;border-radius:980px;background:var(--flaeche);
box-shadow:0 1px 4px rgba(0,0,0,.06);transition:background .2s,color .2s}
.sprung a:hover{background:var(--blau);color:#fff}
h2{font:700 40px/1.1 var(--sans);letter-spacing:-.02em;color:var(--text);margin:112px 0 28px}
h2 small{display:block;font:400 19px/1.4 var(--sans);letter-spacing:0;color:var(--text2);margin-top:8px}
h2.profi{margin-top:128px;padding-top:64px;border-top:1px solid var(--linie)}
.profi-info{color:var(--text2);font-size:17px;margin:-14px 0 0;max-width:720px}
.profi-info+h2{margin-top:64px}
h3.titel{font:600 21px/1.24 var(--sans);letter-spacing:-.01em;color:var(--text);margin:0 0 18px}
h3.titel.unter{margin-top:32px}
.frame{background:var(--flaeche);border-radius:18px;box-shadow:0 2px 12px rgba(0,0,0,.06);height:100%}
.frame>.inner{padding:28px 32px;height:100%}
.summe{margin:24px 0 4px;font-size:17px;font-weight:600;color:var(--text)}
.summe .ok{color:var(--gruen-t)}
.karten{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:20px;align-items:stretch}
.karte .inner{padding:26px 24px 24px;display:flex;flex-direction:column;gap:16px}
.kopf{display:flex;align-items:center;gap:12px}
.rang{font:600 14px var(--sans);color:#fff;background:var(--kt);width:36px;height:36px;border-radius:50%;display:grid;place-items:center;flex:none}
.icon{width:32px;height:32px;color:var(--k);flex:none}
.klasse{font-size:14px;font-weight:600;color:var(--kt)}
.lvl{margin-left:auto;text-align:right;font-size:12px;color:var(--text2);white-space:nowrap}
.lvl b{display:block;font:600 30px/1.05 var(--sans);letter-spacing:-.01em;color:var(--text)}
.name{font:600 21px/1.24 var(--sans);letter-spacing:-.01em;margin:0}
.ticker{font-size:13px;font-weight:400;color:var(--text2)}
.anteil{display:flex;align-items:center;gap:14px;border-top:1px solid var(--fein);border-bottom:1px solid var(--fein);padding:14px 0}
.anteil b{font:600 48px/1 var(--sans);letter-spacing:-.02em;color:var(--kg)}
.anteil span{font-size:13px;line-height:1.4;color:var(--text2)}
.stats{display:grid;gap:9px}
.stat{display:grid;grid-template-columns:104px minmax(0,1fr) 30px;gap:10px;align-items:center;font-size:13px;color:var(--text2)}
.bar{height:6px;background:var(--fein);border-radius:3px;overflow:hidden}
.bar i{display:block;height:100%;background:var(--k);border-radius:3px}
.stat em{font-style:normal;font-weight:600;font-size:13px;color:var(--text);text-align:right}
.mini{display:grid;grid-template-columns:1fr 1fr;gap:12px 16px;font-size:12px;line-height:1.4;color:var(--text2)}
.mini b{display:block;font-size:17px;font-weight:600;color:var(--text);margin-top:2px}
.box{background:var(--feld);border-radius:12px;padding:12px 14px;font-size:14px}
.box h4{margin:0 0 6px;font:600 14px var(--sans);color:var(--text)}
.hp{height:8px;background:rgba(215,0,21,.16);border-radius:4px;margin:8px 0 4px;position:relative;overflow:hidden}
.hp i{position:absolute;inset:0 auto 0 0;background:var(--gruen);border-radius:4px}
.liste{margin:0;padding:0;list-style:none;font-size:14px;line-height:1.45}
.liste li{padding:3px 0 3px 18px;position:relative}
.liste.plus li::before{content:"▲";position:absolute;left:1px;color:var(--gruen);font-size:9px;top:8px}
.liste.minus li::before{content:"▼";position:absolute;left:1px;color:var(--rot);font-size:9px;top:8px}
.liste.punkte li::before{content:"";position:absolute;left:3px;top:11px;width:5px;height:5px;border-radius:50%;background:var(--k,var(--text2))}
.notiz{font-size:13px;color:var(--text2)}
.paket{display:grid;grid-template-columns:240px minmax(0,1fr);gap:28px;align-items:center}
.gauge{width:230px;height:auto;display:block;margin:0 auto}
.gauge-wert{font:600 30px var(--sans);fill:var(--text)}
.gauge-wort{font:600 13px var(--sans);letter-spacing:.06em}
.gauge .ax{fill:var(--text2);font:11px var(--sans)}
.werte{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px}
.wert{background:var(--feld);border-radius:12px;padding:12px 14px}
.wert small{display:block;color:var(--text2);font-size:12px;line-height:1.4;margin-bottom:2px}
.wert b{font-size:21px;font-weight:600;letter-spacing:-.01em}
.health{grid-column:1/-1}
.health .hp{height:12px;border-radius:6px}
.korr{border-collapse:separate;border-spacing:3px;font-size:13px;margin-top:6px}
.korr td,.korr th{padding:5px 10px;text-align:center;border-radius:6px}
.korr th{font-weight:600;color:var(--text2)}
.chart{width:100%;height:auto;display:block}
.chart .grid{stroke:var(--fein);stroke-width:1}
.chart .grid.v{stroke-dasharray:2 4}
.chart .base{stroke:#aeaeb2;stroke-width:1;stroke-dasharray:4 4}
.chart .ax{fill:var(--text2);font:12px var(--sans)}
.chart .lbl{fill:var(--text);font:12px var(--sans)}
.chart .lbl.dim{fill:var(--text2);font-size:11px}
.chart .lbl.strong{font-weight:600;fill:var(--text)}
.chart .hit{fill:transparent;cursor:crosshair}
.chart .xhair{stroke:rgba(0,0,0,.3);stroke-width:1;opacity:0;pointer-events:none}
.chart .zone{fill:rgba(212,82,12,.04);stroke:rgba(212,82,12,.3);stroke-dasharray:4 4}
.chart .band1{fill:rgba(31,95,168,.09);stroke:rgba(31,95,168,.22)}
.chart .band2{fill:rgba(31,95,168,.18)}
.chart .punkt,.chart .zelle{cursor:pointer}
.chart .zelle:hover,.chart .punkt:hover{stroke:var(--text);stroke-width:1.5}
.chart .rahmen{fill:none;stroke:var(--text);stroke-width:1;pointer-events:none}
.legende{display:flex;flex-wrap:wrap;gap:6px 18px;font-size:13px;color:var(--text2);margin:0 0 12px}
.legende span{display:inline-flex;align-items:center;gap:6px}
.legende svg{width:14px;height:14px}
.erkl{font-size:14px;line-height:1.5;color:var(--text2);margin:14px 0 0}
.wrap>.erkl{max-width:820px}
.zwei{display:grid;grid-template-columns:1fr 1fr;gap:20px}
.abstand{height:20px}
.tabwrap,.chartwrap{overflow-x:auto}
.atstand{display:block;margin:6px 0 2px;color:var(--text2);font-size:12px}
.zwei>*{min-width:0}
table.alle{width:100%;border-collapse:collapse;font-size:13px;white-space:nowrap}
table.alle th{position:sticky;top:0;background:var(--flaeche);color:var(--text2);font:600 12px/1.3 var(--sans);text-align:right;
padding:10px 8px;border-bottom:1px solid var(--linie);cursor:pointer;user-select:none;white-space:normal;vertical-align:bottom;transition:color .2s}
table.alle th:hover{color:var(--blau)}
table.alle th:nth-child(-n+4){text-align:left}
table.alle td{padding:8px;border-bottom:1px solid var(--fein);text-align:right}
table.alle td:nth-child(-n+4){text-align:left}
table.alle tr:hover td{background:var(--feld)}
table.alle tr.empf td{background:rgba(29,138,58,.07)}
table.alle tr.aus td,table.alle tr.vgl td{color:var(--text2)}
table.alle td .kb{margin-top:3px}
table.alle td:nth-child(3){white-space:normal;min-width:170px;max-width:230px}
.tabwrap.breit::before{content:"‹ breite Tabelle – seitlich scrollen ›";position:sticky;left:0;display:block;width:max-content;font-size:12px;color:var(--text2);padding:0 0 8px}
.neg{color:var(--rot)}.pos{color:var(--gruen-t)}
.tag{display:inline-block;padding:1px 9px;font:600 11px/1.6 var(--sans);letter-spacing:.02em;border-radius:980px;border:1px solid currentColor}
.dot{display:inline-block;width:9px;height:9px;margin-right:7px;border-radius:50%}
.rech{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(360px,100%),1fr));gap:20px;align-items:start}
.rech h3{margin:0 0 6px;font:600 21px/1.24 var(--sans);letter-spacing:-.01em;color:var(--text);display:flex;align-items:center;gap:10px}
.rech h3::before{content:"";width:10px;height:10px;border-radius:50%;background:var(--k);flex:none}
.rech h4{margin:18px 0 4px;font:600 15px var(--sans);color:var(--text)}
.rech p{margin:8px 0;font-size:15px}
.rech ul{margin:4px 0;padding-left:18px;font-size:14px}
.rech li{margin:3px 0}
.rech a{color:var(--blau);text-decoration:none;word-break:break-word}
.rech a:hover{text-decoration:underline}
.warn{color:var(--orange);font-size:13px}
.ok2{color:var(--gruen-t);font-size:13px}
.leer{color:var(--text2)}
.system{margin-top:96px}
.system .inner{font-size:14px;line-height:1.6;color:var(--text2)}
.system b{color:var(--text)}
#tip{position:fixed;z-index:100;pointer-events:none;opacity:0;white-space:pre-line;left:0;top:0;background:rgba(255,255,255,.97);
color:var(--text);font:13px/1.45 var(--sans);padding:10px 12px;border-radius:12px;border:1px solid rgba(0,0,0,.06);
box-shadow:0 8px 28px rgba(0,0,0,.14);max-width:min(340px,calc(100vw - 16px));transition:opacity .15s}
.q{display:inline-grid;place-items:center;width:17px;height:17px;border-radius:50%;border:1px solid #aeaeb2;color:var(--text2);
font:600 11px/1 var(--sans);cursor:help;margin-left:6px;vertical-align:2px;letter-spacing:0;text-transform:none;flex:none;transition:background .2s,color .2s,border-color .2s}
.q:hover,.q:focus{background:var(--blau);border-color:var(--blau);color:#fff;outline:none}
.einfach{display:grid;grid-template-columns:320px minmax(0,1fr);gap:40px;align-items:center}
.donut{width:100%;max-width:320px;display:block;margin:0 auto}
.donut .seg{cursor:pointer;transition:stroke-width .2s}
.donut .seg:hover{stroke-width:44}
.d-gross{font:600 30px var(--sans);letter-spacing:-.01em;fill:var(--text)}
.d-klein{font:14px var(--sans);fill:var(--text2)}
.pick{display:grid;grid-template-columns:44px 104px minmax(0,1fr);gap:4px 16px;align-items:center;padding:18px 0;border-bottom:1px solid var(--fein)}
.pick:last-child{border-bottom:0}
.pick .icon{width:40px;height:40px}
.pick .pz{font:600 40px/1 var(--sans);letter-spacing:-.02em;color:var(--kg)}
.pick .rolle{font-size:13px;font-weight:600;color:var(--kt)}
.pick .pn{font:600 19px/1.3 var(--sans);margin:2px 0}
.pick .geld{font-size:15px;color:var(--text)}
.pick .warum{color:var(--text2);font-size:15px;margin-top:4px}
.pick .warum b{color:var(--text);font-weight:600}
.drei{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:20px;align-items:stretch}
.drei>div{height:100%}
.drei .inner{display:flex;flex-direction:column;gap:8px}
.drei p{margin:6px 0 0;font-size:15px;color:var(--text2)}
.drei p b{color:var(--text)}
.bildsvg{width:100%;height:auto;display:block;max-height:190px}
.bildsvg .balken{cursor:pointer;transition:fill-opacity .2s}
.bildsvg .balken:hover{fill-opacity:1}
.t-zone{font:600 13px var(--sans);fill:var(--text2)}
.t-zone.an{fill:var(--text)}
.t-wert{font:600 14px var(--sans);fill:var(--text)}
.t-klein{font:12px var(--sans);fill:var(--text2)}
.t-legende{font-size:12px;color:var(--text2);text-align:center;display:flex;gap:8px;align-items:center;justify-content:center}
.gross{font:600 32px/1.1 var(--sans);letter-spacing:-.01em;text-align:center}
.regeln{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}
.regel{display:flex;gap:12px;align-items:flex-start;background:var(--feld);border-radius:14px;padding:16px;font-size:14px;line-height:1.45;color:var(--text2)}
.regel b{color:var(--text);font-weight:600}
.regel .nr{font:600 20px/1 var(--sans);color:var(--kt);min-width:16px}
a.link{color:var(--blau);text-decoration:none}
a.link:hover{text-decoration:underline}
.abzug{font-size:13px;color:var(--orange)}
.zeitmaschine,.kopfzeile{display:flex;gap:18px;align-items:flex-start;color:var(--text2);font-size:15px}
.zeitmaschine p,.kopfzeile p{margin:0}
.zeitmaschine b,.kopfzeile b{color:var(--text)}
.uhr,.kopfbild{width:48px;height:48px;flex:none;color:var(--k)}
.urteil{font:600 28px/1.25 var(--sans);letter-spacing:-.015em;color:var(--text);margin:28px 0 12px}
.urteil small{display:block;font:400 14px/1.45 var(--sans);letter-spacing:0;color:var(--text2);margin-top:6px}
.urteil-saetze li{font-size:15px;color:var(--text2)}
.duelle{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px;margin-top:20px}
.duell{background:var(--feld);border-radius:14px;padding:16px;display:flex;flex-direction:column;gap:10px}
.dkopf span{display:block;font-size:12px;color:var(--text2)}
.dkopf b{font:600 15px var(--sans);color:var(--text)}
.dzahl{display:flex;align-items:baseline;gap:8px}
.dzahl b{font:600 40px/1 var(--sans);letter-spacing:-.02em;color:var(--kg)}
.dzahl span{font-size:13px;color:var(--text2)}
.streifen{display:grid;grid-template-columns:repeat(var(--n),1fr);gap:2px}
.streifen i{height:18px;background:var(--fein);border-radius:3px;cursor:pointer}
.streifen i.sieg{background:var(--gruen)}
.streifen i.nieder{background:var(--rot);opacity:.85}
.streifen i:hover{outline:2px solid var(--text);outline-offset:1px}
.streifen i.gelernt{background-image:repeating-linear-gradient(135deg,rgba(255,255,255,.6) 0 2px,transparent 2px 5px)}
.qkarte.gelernt{background:repeating-linear-gradient(135deg,rgba(178,80,0,.07) 0 6px,#fff 6px 12px);border-color:rgba(178,80,0,.35)}
.qlern{font:600 10px/1.6 var(--sans);color:var(--orange);border:1px solid var(--orange);border-radius:980px;padding:0 6px;cursor:help}
.schraffur{display:inline-block;width:22px;height:12px;vertical-align:-1px;border:1px solid var(--orange);border-radius:3px;
background:repeating-linear-gradient(135deg,var(--orange) 0 2px,transparent 2px 5px)}
.lernwarn{margin:20px 0 6px;padding:16px 18px;border-radius:14px;background:rgba(178,80,0,.07);color:var(--text);font:400 16px/1.47 var(--sans)}
.lernwarn b{display:block;color:var(--orange);font:600 14px var(--sans);margin-bottom:4px}
.lernwarn small{display:block;font:400 14px/1.5 var(--sans);color:var(--text2);margin-top:6px}
.kacheln{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:8px 0 16px}
.kachel{background:var(--feld);border-radius:14px;padding:14px 16px}
.kachel small{display:block;font-size:13px;font-weight:600;color:var(--kt)}
.kachel b{display:block;font:600 26px/1.2 var(--sans);letter-spacing:-.01em;color:var(--text);margin:4px 0}
.kachel span{font-size:13px;color:var(--text2)}
.zeitstrahl{display:flex;flex-direction:column;gap:12px;margin-top:8px}
.jahr{display:grid;grid-template-columns:64px minmax(0,1fr);gap:14px;align-items:stretch}
.jz{font:600 19px var(--sans);color:var(--text);display:grid;place-items:center;border-right:1px solid var(--linie)}
.quartale{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px}
.qkarte{background:#fff;border:1px solid var(--fein);border-radius:12px;padding:10px}
.qkopf{display:flex;align-items:center;gap:8px;font-size:13px;font-weight:600;color:var(--text2);margin-bottom:6px}
.qerg{font-size:15px;font-weight:600;margin-left:auto;cursor:help}
.qvs{font:600 11px/1.6 var(--sans);padding:0 7px;border-radius:980px;border:1px solid currentColor;cursor:help;white-space:nowrap}
.qvs.sieg{color:var(--gruen-t)}.qvs.nieder{color:var(--rot)}
.chips{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px}
.chip{display:flex;flex-direction:column;align-items:center;gap:1px;padding:6px 2px;background:var(--feld);border-radius:10px}
.chip .icon{width:20px;height:20px}
.chip b{font-size:13px;font-weight:600;color:var(--kt)}
.chip span{font-size:11px;color:var(--text2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:100%}
.legende .icon{width:18px;height:18px}
.liste.ehrlich li{padding-left:24px;margin:4px 0;color:var(--text2)}
.liste.ehrlich li::before{content:"⚠";position:absolute;left:1px;color:var(--orange);font-size:13px;top:4px}
.offline{margin:24px 0 0;padding:14px 18px;border-radius:14px;background:rgba(178,80,0,.08);color:var(--orange);font:600 15px/1.45 var(--sans)}
.offline b{font-weight:700}
.offline span{display:block;font:400 14px var(--sans);color:var(--text2)}
.offline.schnell{background:rgba(31,95,168,.07);color:var(--blau)}
.bigtext{font-size:17px;color:var(--text);margin:8px 0 16px}
.kachel.leer b{color:var(--text2)}
.tbkarte{background:var(--feld);border-radius:14px;padding:16px 18px;margin-top:8px}
.tbkopf{display:flex;flex-wrap:wrap;gap:4px 16px;align-items:baseline;margin-bottom:10px}
.tbkopf span{font-size:15px;font-weight:600;color:var(--text)}
.tbkopf small{font-size:13px;color:var(--text2)}
.tbkarte .chips{max-width:420px}
.tbkarte .chip{background:#fff}
.meilen{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:0;margin-top:18px;position:relative}
.meilen::before{content:"";position:absolute;left:12.5%;right:12.5%;top:17px;height:2px;background:var(--linie)}
.mk{display:flex;flex-direction:column;align-items:center;gap:2px;position:relative;text-align:center}
.mk i{width:36px;height:36px;display:grid;place-items:center;font:600 14px var(--sans);font-style:normal;color:var(--text2);
background:#fff;border:2px solid var(--linie);border-radius:50%;margin-bottom:6px}
.mk i em{font-style:normal}
.mk b{font-size:13px;font-weight:600;color:var(--text)}
.mk span{font-size:12px;color:var(--text2)}
.mk.fertig i{color:#fff;background:var(--orange);border-color:var(--orange)}
.mk.fertig.sieg i{background:var(--gruen-t);border-color:var(--gruen-t)}
.mk.fertig.nieder i{background:var(--rot);border-color:var(--rot)}
table.tagebuch{width:100%;border-collapse:collapse;font-size:13px}
table.tagebuch th{color:var(--text2);font:600 12px var(--sans);text-align:left;padding:8px;border-bottom:1px solid var(--linie)}
table.tagebuch td{padding:8px;border-bottom:1px solid var(--fein);vertical-align:middle}
table.tagebuch td.dat{white-space:nowrap;color:var(--text)}
table.tagebuch td b{display:block;font-size:14px}
table.tagebuch td span{font-size:11px}
table.tagebuch td span.sieg{color:var(--gruen-t)}table.tagebuch td span.nieder{color:var(--rot)}
table.tagebuch td.wartet{color:var(--text2);font-size:12px}
table.tagebuch .chips{min-width:230px}
.zwei.lernen{margin-top:18px;align-items:start}
.lzeile{display:grid;grid-template-columns:190px minmax(0,1fr);gap:10px;align-items:center;padding:6px 0;border-bottom:1px solid var(--fein)}
.lzeile.geaendert .lname{color:var(--blau);font-weight:600}
.lname{font-size:13px;color:var(--text2)}
.lbars{display:grid;gap:3px}
.lb{display:grid;grid-template-columns:1fr 78px;gap:8px;align-items:center;cursor:default}
.lb i{display:block;height:8px;min-width:2px;border-radius:4px;font-style:normal}
.lb.alt i{background:#c7c7cc}
.lb.neu i{background:var(--blau)}
.lb span{font-size:12px;font-weight:600;color:var(--text);text-align:right;white-space:nowrap}
.lq{display:inline-block;width:14px;height:8px;border-radius:4px}
.lq.alt{background:#c7c7cc}.lq.neu{background:var(--blau)}
.lzeit{display:flex;gap:3px;margin:6px 0 14px;height:30px}
.lz{display:flex;align-items:center;justify-content:center;font:600 12px var(--sans);color:#fff;overflow:hidden;white-space:nowrap;cursor:help;border-radius:8px}
.lz.training{background:var(--blau)}
.lz.abstand{background:repeating-linear-gradient(135deg,#d2d2d7 0 6px,#e8e8ed 6px 12px);color:var(--text);font-size:10px}
.lz.bestaetigung{background:var(--gruen-t)}
.ltests{display:grid;grid-template-columns:1fr 1fr;gap:12px}
.ltest{background:var(--feld);border-radius:14px;padding:14px;display:flex;flex-direction:column;gap:8px}
.ltkopf{display:flex;justify-content:space-between;align-items:center;gap:8px}
.ltkopf b{font:600 15px var(--sans)}
.ltest .lzeile{grid-template-columns:86px minmax(0,1fr)}
.ltest .lb{grid-template-columns:1fr 48px}
.lrausch{margin-top:4px;padding-top:8px;border-top:1px dashed var(--linie);cursor:help}
.lrkopf{display:flex;justify-content:space-between;font-size:13px;color:var(--text2)}
.lrkopf b{font-size:13px;font-weight:600}.lrkopf b.ja{color:var(--gruen-t)}.lrkopf b.nein{color:var(--rot)}
.lmeter{position:relative;height:8px;background:var(--fein);border-radius:4px;margin:6px 0}
.lmeter i{position:absolute;left:0;top:0;bottom:0;border-radius:4px}.lmeter i.ja{background:var(--gruen)}.lmeter i.nein{background:#aeaeb2}
.lmeter u{position:absolute;top:-3px;bottom:-3px;width:2px;background:var(--orange)}
.lrtext{font-size:12px;color:var(--text2)}
.ljahre{display:flex;align-items:center;gap:5px;flex-wrap:wrap;font-size:13px;color:var(--text2)}
.ljahre span{margin-right:4px}
.lj{display:inline-block;width:12px;height:12px;border-radius:50%;cursor:help}
.lj.besser{background:var(--gruen)}.lj.gleich{background:#aeaeb2}.lj.schlechter{background:var(--rot)}
.badge{font:600 11px/1.6 var(--sans);padding:1px 8px;border-radius:980px;border:1px solid currentColor;white-space:nowrap}
.kb{display:inline-flex;align-items:center;gap:4px;font:600 11px/1.6 var(--sans);padding:0 7px;border-radius:980px;white-space:nowrap;vertical-align:middle}
.kb.ja{color:#0058b0;background:rgba(31,95,168,.09)}
.kb.nein{color:var(--text2);border:1px dashed #aeaeb2}
.kb .euf{width:16px;height:11px;flex:none}
.stufe .kb{margin:1px 0 2px;font-size:9.5px;padding:0 4px}
.avgl{margin-top:10px;padding:8px 10px;border:1px dashed var(--linie);border-radius:10px;display:flex;flex-wrap:wrap;gap:5px;align-items:center}
.avgl-t{font-size:12px;color:var(--text2);width:100%;display:flex;gap:6px;align-items:center;flex-wrap:wrap}
.vchip{font:600 12px/1.6 var(--sans);color:var(--text2);border:1px solid var(--linie);border-radius:980px;padding:0 8px;cursor:help;white-space:nowrap}
.vchip i{font-style:normal;font-weight:400}
.badge.gruen{color:var(--gruen-t)}.badge.rot{color:var(--rot)}.badge.grau{color:var(--text2)}
table.lwerte{width:100%;border-collapse:collapse;font-size:12px;color:var(--text2)}
table.lwerte th{font-weight:600;text-align:right;color:var(--text2);padding:2px 4px}
table.lwerte td{text-align:right;padding:2px 4px;color:var(--text);white-space:nowrap}
table.lwerte td:first-child{text-align:left;color:var(--text2);white-space:normal}
.liste-klein{margin:2px 0 0;padding-left:16px;font-size:12px;color:var(--orange)}
.lverlauf{display:flex;flex-wrap:wrap;gap:3px;margin-top:10px;align-items:center}
.lverlauf span{font-size:13px;color:var(--text2);margin-right:6px}
.lverlauf i{width:14px;height:14px;border-radius:3px;background:#d2d2d7;cursor:help}
.lverlauf i.zurueck{background:#c69026}
.lverlauf i.sieg{background:var(--gruen)}
.abteilungen{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:20px;align-items:stretch}
.abteil>.frame{height:100%}
.abteil.breit{grid-column:1/-1}
.abteil .inner{display:flex;flex-direction:column;gap:14px}
.akopf{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.aicons{display:flex;gap:4px}
.aicons span{color:var(--k)}
.aname{font:600 21px/1.24 var(--sans);letter-spacing:-.01em;color:var(--text)}
.abadge{margin-left:auto;font:600 12px/1.5 var(--sans);padding:3px 10px;border-radius:980px;max-width:100%}
.abadge.im{color:var(--gruen-t);background:rgba(29,138,58,.1)}
.abadge.nicht{color:var(--text2);background:var(--feld)}
.ateile{display:grid;grid-template-columns:minmax(0,1fr);gap:20px}
.abteil.breit .ateile{grid-template-columns:1fr 1fr;gap:28px}
.ateil{display:flex;flex-direction:column;gap:10px;min-width:0}
.aklasse{display:flex;align-items:center;gap:8px;font-size:15px;font-weight:600;color:var(--kt);border-bottom:1px solid var(--fein);padding-bottom:6px}
.aklasse .icon{width:22px;height:22px}
.podest{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;align-items:end;height:150px;padding:0 4px;border-bottom:1px solid var(--linie);width:100%;max-width:440px;margin:0 auto}
.stufe{display:flex;flex-direction:column;align-items:center;justify-content:flex-end;height:100%;min-width:0;cursor:help}
.stufe>*{flex-shrink:0}
.stufe .block{width:100%;display:grid;place-items:center;background:color-mix(in srgb,var(--kk,var(--k)) 20%,#fff);
border-top:3px solid var(--kk,var(--k));border-radius:8px 8px 0 0}
.stufe.s1 .block{height:62px}.stufe.s2 .block{height:44px}.stufe.s3 .block{height:30px}
.stufe .block b{font:600 18px var(--sans);color:var(--text)}
.stufe.s3 .block b{font-size:15px}
.stufe.frei .block{background:var(--feld);border-top-color:var(--linie)}
.stufe.frei .block b{color:var(--text2)}
.pticker{font-size:14px;font-weight:600;color:var(--text);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:100%}
.pscore{font-size:12px;color:var(--text2);margin-bottom:3px}
.marken{display:flex;flex-wrap:wrap;justify-content:center;gap:3px;min-height:18px;margin-bottom:2px}
.mpaket,.mtipp{font:600 10.5px/1.6 var(--sans);padding:0 6px;border-radius:980px;white-space:nowrap}
.mpaket{color:#fff;background:var(--gruen-t)}
.mtipp{color:var(--orange);border:1px solid var(--orange)}
.stufe.impaket .block{box-shadow:inset 0 0 0 2px var(--gruen)}
.aliste{list-style:none;margin:0;padding:0;display:grid;gap:8px}
.aliste li{display:grid;grid-template-columns:22px minmax(0,1fr);gap:8px;align-items:start;font-size:14px}
.aliste .pl{font-size:15px;font-weight:600;color:var(--kt);text-align:center}
.aliste .an{font-weight:600;color:var(--text);line-height:1.35}
.aliste .ast{color:var(--gruen-t);font-size:12px}
.aliste .abzug{font-size:12px}
.atipp{background:rgba(178,80,0,.06);border-radius:12px;padding:12px 14px;font-size:13px;color:var(--text2)}
.atipp.leer{background:var(--feld);color:var(--text2)}
.atipp p{margin:6px 0;color:var(--text);font-size:14px}
.atkopf{display:flex;flex-wrap:wrap;align-items:center;gap:6px 8px}
.atkopf b{color:var(--orange);font-weight:600}
.atkopf small{color:var(--text2);font-size:12px}
.atbadges{display:flex;flex-wrap:wrap;gap:6px;margin-top:6px}
.sterne{color:#9a6b12;letter-spacing:1px;font-size:15px}
.sterne i{font-style:normal;color:#c7c7cc}
.aregel{font-size:12px;color:var(--text2)}
.aregel.an{color:var(--orange)}
@media (prefers-reduced-motion:reduce){*,*::before,*::after{animation:none!important;transition:none!important}}
@media (max-width:1000px){.karten,.zwei,.drei,.einfach,.regeln,.duelle,.abteilungen,.abteil.breit .ateile{grid-template-columns:minmax(0,1fr)}.paket{grid-template-columns:minmax(0,1fr)}
.kacheln,.quartale,.ltests{grid-template-columns:repeat(2,minmax(0,1fr))}.lzeile{grid-template-columns:140px minmax(0,1fr)}
.regeln{grid-template-columns:repeat(2,minmax(0,1fr))}}
/* Handy: alles in eine Spalte, breite Diagramme/Tabellen seitlich wischbar statt Seite sprengen */
@media (max-width:600px){body{font-size:16px}.wrap{padding:0 16px 64px}.tb-in{padding:0 0 0 16px;gap:16px}.tb-logo{font-size:17px}.tb-links{gap:18px;padding-right:28px;-webkit-mask-image:linear-gradient(90deg,#000 calc(100% - 36px),transparent);mask-image:linear-gradient(90deg,#000 calc(100% - 36px),transparent)}
header.hero{padding:44px 0 0}.top{margin-bottom:28px;gap:12px}.logo{font-size:36px}.mission{font-size:17px;margin-top:8px}
.status{gap:6px 18px;font-size:13px}.sprung{gap:8px}.sprung a{font-size:13px;padding:7px 14px}
h2{font-size:28px;margin:64px 0 20px}h2 small{font-size:16px}h2.profi{margin-top:72px;padding-top:44px}.profi-info{font-size:16px;margin-top:-8px}.profi-info+h2{margin-top:48px}
h3.titel{font-size:19px}.frame>.inner{padding:20px 18px}.karte .inner{padding:20px 18px}.urteil{font-size:22px}
.regeln{grid-template-columns:minmax(0,1fr)}.einfach{gap:12px}.uhr,.kopfbild{width:36px;height:36px}.zeitmaschine,.kopfzeile{gap:12px}.kachel{padding:12px}.kachel span{font-size:12px}.kachel b{font-size:23px}.anteil b{font-size:42px}.lvl b{font-size:26px}
.jahr{grid-template-columns:minmax(0,1fr);gap:6px}.jz{place-items:start;border-right:0;border-bottom:1px solid var(--linie);font-size:17px;padding-bottom:2px}
.quartale{gap:8px}.qkopf{flex-wrap:wrap;gap:3px 8px}.qkarte{padding:8px}.pick{grid-template-columns:44px minmax(0,1fr);gap:4px 12px}.pick>div:last-child{grid-column:1/-1}.pick .pz{font-size:34px}
.ltests{grid-template-columns:minmax(0,1fr)}.lzeile{grid-template-columns:118px minmax(0,1fr)}
.lz{display:block;line-height:30px;text-align:center;text-overflow:ellipsis;padding:0 3px;font-size:10px}
.chartwrap .chart{min-width:640px}.chartwrap .chart.heat{min-width:600px}
.chartwrap::before,.tabwrap::before{content:"‹ seitlich wischen ›";position:sticky;left:0;display:block;width:max-content;font-size:12px;color:var(--text2);padding:0 0 8px}
.system{margin-top:64px}}
@media print{.topbar{position:static}}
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
  tip.style.left=Math.max(8,x)+'px';tip.style.top=Math.max(8,y)+'px';
  if(t.hasAttribute('data-x')){var svg=t.ownerSVGElement,l=svg&&svg.querySelector('.xhair');
    if(l){l.setAttribute('x1',t.getAttribute('data-x'));l.setAttribute('x2',t.getAttribute('data-x'));l.style.opacity=1;}}
});
document.addEventListener('focusin',function(ev){
  var t=ev.target.closest?ev.target.closest('[data-tip]'):null;if(!t)return;
  tip.textContent=t.getAttribute('data-tip');tip.style.opacity=1;
  var b=t.getBoundingClientRect(),r=tip.getBoundingClientRect(),x=b.left,y=b.bottom+8;
  if(x+r.width>innerWidth-8)x=innerWidth-r.width-8;if(y+r.height>innerHeight-8)y=b.top-r.height-8;
  tip.style.left=Math.max(8,x)+'px';tip.style.top=y+'px';
});
document.addEventListener('focusout',function(){tip.style.opacity=0});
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
    """glow bleibt als Parameter (Aufrufer), hat im ruhigen Stil keine Wirkung mehr."""
    return (f'<div class="{extra_klasse}" style="--k:{farbe}"><div class="frame">'
            f'<div class="inner">{inhalt}</div></div></div>')


def klasse_legende():
    return '<div class="legende">' + "".join(
        f'<span><svg viewBox="0 0 14 14">{form_svg(i["form"], 7, 7, 4.6, i["farbe"])}</svg>{e(i["name"])}</span>'
        for i in KLASSEN_INFO.values()) + '<span><svg viewBox="0 0 14 14"><circle cx="7" cy="7" r="5.5" fill="none" stroke="#1d1d1f" stroke-width="1.5"/></svg>Empfehlung</span></div>'


def karte_html(nr, t, anteil, kz, bw, sz, final, pro, contra, profil):
    z, b = kz["anlagen"][t], bw["anlagen"][t]
    info = KLASSEN_INFO[z["klasse"]]
    teile = final[t]["teile"]
    s = sz["anlagen"][t]
    m = s.get("monte_carlo") or {}
    start = profil["monte_carlo"]["startbetrag_eur"]
    sch = s.get("schlimmstes")
    stat_namen = [("Ertrag/Risiko", "rendite_pro_risiko", "sharpe"), ("Crash-Schutz", "absicherung", "schutz"),
                  ("Mischt gut", "diversifikation", "mischung"), ("Trend", "trend", "trend"),
                  ("Nachrichten", "recherche", "stimmung")]
    stats = "".join(
        f'<div class="stat" data-tip="{e(HILFE[h] + chr(10) + "Teil-Note 0–100")}"><span>{n}</span><div class="bar"><i style="width:{max(2, teile[k]*100):.0f}%"></i></div>'
        f'<em>{teile[k]*100:.0f}</em></div>' for n, k, h in stat_namen)
    abzug = "".join(f'<div class="abzug">−{zahl(a["punkte"], 0)} Punkte: {e(a["grund"])}</div>' for a in b.get("abzuege") or [])
    if b.get("unter_sicherem_zins"):
        abzug += (f'<div class="abzug">{e(bewertung.zins_test_text(b))} – gewählt, weil die Klasse '
                  f'keine bessere Anlage hat.</div>')
    hp = ""
    if sch:
        rest = max(0.0, 1 + sch["wert"])
        hp = (f'<div class="box schaden"><h4>Schadens-Test</h4>'
              f'<div>Schlimmstes Szenario: <b>{e(sch["name"])}</b> → <b class="neg" style="white-space:nowrap">{pct(sch["wert"])}</b></div>'
              f'<div class="hp"><i style="width:{rest*100:.0f}%"></i></div>'
              f'<div class="notiz">Von {euro(start)} wären {euro(start*rest)} übrig geblieben.</div></div>')
    mc = ""
    if m:
        mc = (f'<div class="box" style="--k:var(--cyan)"><h4>Zukunfts-Simulation 5 Jahre {hilfe("simulation")}</h4>'
              f'<div>{euro(start)} → schlecht <b>{euro(start*m["p5"])}</b> · Mitte <b>{euro(start*m["p50"])}</b> · gut <b>{euro(start*m["p95"])}</b></div>'
              f'<div class="notiz">Verlust-Chance nach 5 Jahren: {pct(m["verlust_wahrscheinlichkeit"], 0)} '
              f'(5 000 Verläufe aus den Kursbewegungen seit {datum(m.get("basis_von", ""))})</div></div>')
    var_m = z.get("var95_1m")
    return f"""
<div class="karte d{nr}{' nr1' if nr == 1 else ''}" style="--k:{info['farbe']}">
 <div class="frame" style="height:100%"><div class="inner">
  <div class="kopf"><div class="rang">#{nr}</div>{icon(z['klasse'])}
   <div><div class="klasse">{e(info['name'])}</div><div class="ticker">{e(t)} · {e(z['region'])}</div>{kauf_badge(b)}</div>
   <div class="lvl">Level{hilfe("score")}<b>{zahl(final[t]['score'], 0)}</b>Note / 100</div></div>
  <h3 class="name">{e(z['name'])}</h3>
  <div class="anteil"><b>{anteil} %</b><span>Anteil im Paket<br>erlaubt: höchstens {b['max_anteil']} %</span></div>
  <div class="stats">{stats}</div>{abzug}
  <div class="mini">
   <div>Ø Gewinn pro Jahr{hilfe("rendite")}<b class="{'pos' if z['rendite_pa'] >= 0 else 'neg'}">{pct(z['rendite_pa'])}</b></div>
   <div>Schwankung pro Jahr{hilfe("schwankung")}<b>{pct(z['vola_pa'])}</b></div>
   <div>Größter Verlust bisher{hilfe("verlust")}<b class="neg">{pct(z['max_drawdown'])}</b></div>
   <div>Ertrag pro Risiko{hilfe("sharpe")}<b>{zahl(z['sharpe'], 2)} / {zahl(z['sortino'], 2)}</b></div>
   <div>Schlechter Monat{hilfe("var")}<b>{pct(minus(var_m))}</b></div>
   <div>Läuft mit Weltmarkt{hilfe("beta")}<b>{zahl(z['beta'], 2)}</b></div>
  </div>
  {hp}{mc}
  <div class="box" style="--k:var(--gruen)"><h4>Stärken</h4><ul class="liste plus">{''.join(f'<li>{e(x)}</li>' for x in pro)}</ul></div>
  <div class="box" style="--k:var(--red)"><h4>Schwächen</h4><ul class="liste minus">{''.join(f'<li>{e(x)}</li>' for x in contra)}</ul></div>
  <div class="notiz">Nachrichten-Stimmung: <b>{b.get('stimmung', 0):+d}</b> (Skala −2 bis +2) · {e(b.get('recherche_notiz') or '')}</div>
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
    fehlt = paket.get("hypothetisch_fehlt") or {}
    hypo = "".join(
        f"<li>Gedacht: {e(n)} → <b class='{'neg' if v < 0 else 'pos'}'>{pct(v, 1, True)}</b></li>" if v is not None else
        f"<li>Gedacht: {e(n)} → <b class='leer'>–</b> <span class='warn'>unvollständig: keine Schätzung für "
        f"{e(', '.join(fehlt.get(n) or ['eine Anlage']))} – darum keine Paket-Zahl (0 % wäre zu freundlich)</span></li>"
        for n, v in paket["hypothetisch"].items())
    kopf = "".join(f"<th>{e(t.replace('-USD', ''))}</th>" for t in gewaehlt)
    zeilen = ""
    for a in gewaehlt:
        zeilen += f"<tr><th>{e(a.replace('-USD', ''))}</th>" + "".join(
            f'<td style="background:color-mix(in srgb,{farbe_korr(bewertung.korrelation(kz, a, b))} 55%,#fff)">'
            f'{zahl(bewertung.korrelation(kz, a, b), 2)}</td>'
            for b in gewaehlt) + "</tr>"
    mc_txt = (f"{euro(start*m['p5'])} / {euro(start*m['p50'])} / {euro(start*m['p95'])}" if m else "–")
    inhalt = f"""
 <div class="paket">
  <div>{svg_gauge(k['vola_pa'])}</div>
  <div class="werte">
   <div class="wert health"><small>Lebensbalken{hilfe("verlust")} · größter Verlust des Pakets bisher (vom {datum(k['drawdown_hoch'])} bis {datum(k['drawdown_tief'])})</small>
     <b class="neg">{pct(k['max_drawdown'])}</b> <span class="notiz">→ von {euro(start)} wären zwischendurch {euro(start*rest)} übrig gewesen</span>
     <div class="hp"><i style="width:{rest*100:.0f}%"></i></div></div>
   <div class="wert"><small>Ø Gewinn pro Jahr (Rückblick){hilfe("rendite")}</small><b class="{'pos' if k['rendite_pa'] >= 0 else 'neg'}">{pct(k['rendite_pa'])}</b></div>
   <div class="wert"><small>Ertrag pro Risiko{hilfe("sharpe")}</small><b>{zahl(k['sharpe'], 2)}</b></div>
   <div class="wert"><small>Schlechter Tag{hilfe("var_tag")}</small><b>{pct(minus(k.get('var95_1t')), 2)}</b></div>
   <div class="wert"><small>Schlechter Monat{hilfe("var")}</small><b>{pct(minus(k.get('var95_1m')))}</b></div>
   <div class="wert"><small>Sehr schlechter Monat{hilfe("cvar")}</small><b>{pct(minus(k.get('cvar95_1m')))}</b></div>
   <div class="wert"><small>Verlust-Chance nach 5 Jahren{hilfe("verlustchance")}</small><b>{pct(m.get('verlust_wahrscheinlichkeit'), 0)}</b></div>
   <div class="wert"><small>{euro(start)} nach 5 Jahren (schlecht / Mitte / gut){hilfe("simulation")}</small><b style="font-size:15px">{mc_txt}</b></div>
   <div class="wert"><small>Schlimmstes Szenario</small><b class="neg" style="font-size:16px">{e(sch['name']) + ': ' + pct(sch['wert']) if sch else '–'}</b>{'<span class="notiz"> (ohne unvollständige gedachte Krisen)</span>' if fehlt else ''}</div>
  </div>
 </div>
 <div class="zwei" style="margin-top:14px">
  <div class="box" style="--k:var(--magenta)"><h4>Stresstests für das Paket</h4><ul class="liste punkte">{hist}{hypo}</ul>
   <div class="notiz">Echte Krisen = tatsächliche Wertänderung im Zeitraum. Gedachte Krisen = geschätzt aus der bisherigen Reaktion jeder Anlage.</div></div>
  <div class="box" style="--k:var(--lime)"><h4>Wie stark laufen die 3 zusammen? (Gleichlauf){hilfe("korrelation")}</h4>
   <table class="korr"><tr><th></th>{kopf}</tr>{zeilen}</table>
   <div class="notiz">Nahe 0 oder negativ = gut gemischt. Nahe 1 = fallen meist gemeinsam.</div></div>
 </div>
 <p class="erkl">Schlechter Tag/Monat (VaR 95 %) = an 19 von 20 Tagen (bzw. Monaten) war der Verlust kleiner als dieser Wert.
 Sehr schlechter Monat (CVaR) = durchschnittlicher Verlust in den schlimmsten 5 %. Rückblick über {zahl(k['datenjahre'], 1)} Jahre ({datum(k['start'])} bis {datum(k['ende'])}), nur Tage, an denen alle drei gehandelt
 wurden; Anteile täglich auf {' / '.join(str(x) + ' %' for x in w)} gehalten (vereinfachte Annahme).</p>"""
    return panel(inhalt)


def tabelle_html(kz, bw, gewaehlt):
    spalten = [("Platz", None), ("Ticker", "Kürzel, unter dem die Anlage an der Börse gehandelt wird."), ("Name", None),
               ("Klasse", None), ("Note", "score"), ("Abzug", "abzug"), ("Ø Gewinn/Jahr", "rendite"),
               ("Schwankung", "schwankung"), ("Ertrag/Risiko", "sharpe"),
               ("Größter Verlust", "verlust"), ("Sehr schl. Monat", "cvar"), ("Mit Weltmarkt", "beta"),
               ("Trend 200 T", "trend200"), ("12 Monate", "mom12"), ("Nachrichten", "stimmung"),
               ("Max. Anteil", "max_anteil"), ("Jahre", "So viele Jahre Kursdaten gibt es."), ("Status", None)]
    kopf = "".join(f'<th data-tip="{e((HILFE.get(h, h) + chr(10)) if h else "")}Klicken zum Sortieren">{s}</th>' for s, h in spalten)
    reihen = []
    for t in sorted(kz["anlagen"], key=lambda t: (bw["anlagen"][t].get("platz") or 999)):
        z, b = kz["anlagen"][t], bw["anlagen"][t]
        info = KLASSEN_INFO[z["klasse"]]
        if t in gewaehlt:
            status, cls = '<span class="tag" style="color:var(--gruen-t)">EMPFOHLEN</span>', "empf"
        elif b["ausgeschlossen"]:
            status, cls = f'<span class="tag" style="color:var(--muted)" title="{e(b["grund"])}">AUSGESCHLOSSEN</span>', "aus"
        elif b.get("nur_vergleich"):
            status, cls = (f'<span class="tag" style="color:var(--muted)" data-tip="{e(bewertung.NICHT_KAUFBAR_TEXT)}">'
                           'VERGLEICH</span>'), "vgl"
        else:
            status, cls = "", ""

        def zelle(v, text, farbig=False):
            c = (' class="neg"' if v < 0 else ' class="pos"') if (farbig and v is not None) else ""
            return f'<td data-v="{"" if v is None else v}"{c}>{text}</td>'
        cvar = z.get("cvar95_1m")
        cvar = None if cvar is None else -cvar
        reihen.append(
            f'<tr class="{cls}"><td data-v="{b.get("platz") or 999}">{b.get("platz") or "–"}</td>'
            f'<td data-v="{e(t)}"><b>{e(t)}</b><br>{kauf_badge(b)}</td><td data-v="{e(z["name"])}">{e(z["name"])}</td>'
            f'<td data-v="{e(z["klasse"])}"><span class="dot" style="background:{info["farbe"]}"></span>{e(info["name"])}</td>'
            + zelle(b.get("score"), zahl(b.get("score"), 1))
            + (f'<td data-v="{-sum(a["punkte"] for a in b.get("abzuege") or [])}" class="neg" '
               f'data-tip="{e(chr(10).join(a["grund"] for a in b.get("abzuege") or []))}">'
               f'−{zahl(sum(a["punkte"] for a in b.get("abzuege") or []), 0)}</td>' if b.get("abzuege")
               else '<td data-v="0">–</td>')
            + zelle(z["rendite_pa"], pct(z["rendite_pa"]), True)
            + zelle(z["vola_pa"], pct(z["vola_pa"]))
            + zelle(z["sharpe"], zahl(z["sharpe"], 2), True)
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
        f'<div class="tabwrap breit"><table class="alle"><thead><tr>{kopf}</tr></thead><tbody>{"".join(reihen)}</tbody></table></div>'
        '<p class="erkl">Alle Zahlen in Euro. Maus auf einen Spaltenkopf = Erklärung, Klick = sortieren. Ø Gewinn/Jahr (Rendite p. a.) = '
        'durchschnittlicher Jahresgewinn. Schwankung (Volatilität) = wie stark der Kurs im Jahr hoch und runter springt. '
        'Ertrag/Risiko (Sharpe): höher ist besser. Größter Verlust (Drawdown) = tiefster Fall vom letzten Hoch. '
        'Sehr schl. Monat (CVaR) = Schnitt der schlimmsten 5 % aller Monate. Mit Weltmarkt (Beta): 1 = läuft genau wie der '
        'MSCI World. Abzug = Punkte für Wechselkurs-Risiko (Anleihen in Dollar) oder wenig Streuung. '
        'Grau mit „VERGLEICH“ = in der EU für Privatanleger meist nicht kaufbar (US-Fonds ohne Basisinformationsblatt) – '
        'wird nie empfohlen, steht nur zum Vergleich da.</p>',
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
        def ytm_txt(a):
            y = a.get("rendite_bis_faelligkeit")
            if not y:
                return ""
            return (f' <span class="ok2">· Rendite bis Fälligkeit {zahl(y["wert"], 2)} % (Stand {datum(y["stand"])}, '
                    f'<a href="{e(y["quelle_url"])}" target="_blank" rel="noopener noreferrer">Quelle</a>)</span>')
        anl = "".join(f'<li><b>{e(t)}</b> Stimmung {a["stimmung"]:+d}: {e(a["begruendung"])}{ytm_txt(a)}</li>'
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
    dp = (status or {}).get("datenpruefung")
    if isinstance(dp, dict) and dp.get("aktiv") and (dp.get("bereinigt") or dp.get("zu_pruefen")):
        welche = ", ".join(str(t) for t in dp.get("bereinigt_ticker") or [])
        teil1 += (f'<p class="notiz">Daten-Prüfung: {zahl(dp.get("bereinigt", 0), 0)} eindeutige Datenfehler beim Laden bereinigt'
                  f'{" (" + e(welche) + ")" if welche else ""}, {zahl(dp.get("zu_pruefen", 0), 0)} Sprünge ohne Gegenstück nur gemeldet'
                  f' – Liste: ausgabe/datenpruefung.json</p>')
    dop = "".join(f"<li><b>{e(d['ticker'])}</b> übersprungen – läuft fast gleich wie {e(d['wie'])} "
                  f"(Korrelation {zahl(d['korrelation'], 2)})</li>" for d in doppelt)
    teil2 = (f'<h3 class="titel" style="margin-top:14px">Doppelte gefiltert</h3>'
             f'<p class="notiz">Anlagen mit fast gleichem Verlauf (Korrelation über {zahl(max_korr, 1)}, z. B. zwei Gold-Fonds) werden nie '
             f'zusammen empfohlen.</p>' + (f'<ul class="liste punkte">{dop}</ul>' if dop else
                                           '<p class="notiz">Bei dieser Auswahl musste keine Anlage deswegen übersprungen werden.</p>'))
    return panel(teil1 + teil2, "var(--amber)", glow=False)


def regel_saetze(profil):
    """Je Regel ein Satz in einfachem Deutsch (aus profil.json)."""
    out = []
    wr = profil.get("waehrungsregel") or {}
    if wr.get("abzug_punkte"):
        out.append(f"Wer in {wr.get('anlegerwaehrung', 'EUR')} rechnet, trägt bei Anleihen in fremder Währung das Wechselkurs-Risiko – "
                   f"darum {zahl(wr['abzug_punkte'], 0)} Punkte Abzug, so gewinnen vergleichbare Euro-Anleihen.")
    ko = profil.get("konzentration") or {}
    if ko.get("abzug_punkte_eng"):
        out.append(f"Eng gestreute Anlagen (eine Branche, ein Land, eine Firma – z. B. Nasdaq-100) bekommen "
                   f"{zahl(ko['abzug_punkte_eng'], 0)} Punkte Abzug, weil gute Vergangenheit allein kein Grund ist, sie einem breiten Welt-Index vorzuziehen.")
    rb = profil.get("rueckblick") or {}
    if rb:
        out.append(f"Ertrag pro Risiko und der größte Verlust (Teil des Crash-Schutzes) mischen 10 Jahre und die letzten "
                   f"5 Jahre ({zahl(rb.get('anteil_letzte_5_jahre', 0) * 100, 0)} % Gewicht; der andere Teil, der Ø Verlust "
                   f"in den schlimmsten Monaten, zählt über den ganzen Rückblick), der Trend-Teil ist bei "
                   f"{zahl(rb.get('trend_deckel', 1) * 100, 0)} von 100 gedeckelt; liegt der Ertrag unter dem sicheren Zins, "
                   f"wird ruhigere Schwankung nicht mehr bestraft (Sharpe nach Israelsen).")
    if profil["filter"].get("unter_sicherem_zins_nur_wenn_keine_alternative", True):
        out.append("Anlagen mit weniger Ertrag als der sichere Zins werden nur empfohlen, wenn ihre Klasse keine bessere hat.")
    if profil["filter"].get("anleihen_rendite_bis_faelligkeit_nutzen", True) is not False:
        out.append("Bei Euro-Anleihen-ETFs zählt dafür im echten Lauf die vom Skeptiker geprüfte heutige Rendite bis Fälligkeit "
                   "(höchstens 45 Tage alt) im Vergleich zum heutigen sicheren Zins; die Zeitmaschine nutzt nur die Vergangenheit.")
    if bewertung.nur_kaufbare_empfehlen(profil):
        out.append("Empfohlen werden nur Anlagen, die Privatanleger in der EU kaufen können (kaufbar_eu in universum.json); "
                   "US-Fonds ohne Basisinformationsblatt bleiben grau als Vergleich sichtbar.")
    return " ".join(out)


def bericht(gewaehlt, w, final, paket, kz, bw, sz, profil, status, kurse, hinweise, texte_je, doppelt, pruefung=None,
            bilanz=None, historie=None, abteilungen=None):
    jetzt = dt.datetime.now()
    n_anlagen = len(daten.lade_universum()["anlagen"])
    n_geladen = len(kz["anlagen"])
    n_bewertet = len(bw["rangliste"])
    n_rech = sum(1 for r in bw["recherche"].values() if r.get("vorhanden"))
    n_quellen = sum(len(r.get("quellen", [])) for r in bw["recherche"].values())
    n_fehl = len((status or {}).get("fehlgeschlagen", [])) + len(kz.get("uebersprungen", []))
    start = profil["monte_carlo"]["startbetrag_eur"]
    max_korr = profil["paket_regeln"].get("max_korrelation_zwischen_empfehlungen", 0.9)

    herkunft = None
    try:                                 # Stammen die Einstellungen aus einer Lern-Übernahme? (nur Anzeige)
        import backtest                  # erst hier: backtest benutzt dieses Modul
        herkunft = backtest.lern_herkunft(profil, historie or [])
    except Exception as ex:              # noqa: BLE001 – ein Hinweis darf den Bericht nie verhindern
        print(f"   ! Lern-Herkunft nicht prüfbar: {ex}")
    karten = "".join(karte_html(i + 1, t, w[i], kz, bw, sz, final, *texte_je[t], profil) for i, t in enumerate(gewaehlt))
    summe = " + ".join(f'{w[i]} % {e(t)}' for i, t in enumerate(gewaehlt))

    # Kursverlauf: letzte 5 Jahre, Start = 100; erste Serie = Paket (Raster für Maus-Anzeige)
    ende = paket["tage"][-1]
    beginn = max(ende - np.timedelta64(int(365.25 * 5), "D"), paket["tage"][0])
    m = paket["tage"] >= beginn
    serien = [{"name": "Paket (alle 3 zusammen)", "kurz": "PAKET", "farbe": PAKET_FARBE, "x": paket["tage"][m],
               "y": paket["wert"][m] / paket["wert"][m][0] * 100, "dick": 2.6}]
    for t in gewaehlt:
        k = kurse[t]
        mm = k["tage"] >= beginn
        serien.append({"name": kz["anlagen"][t]["name"], "kurz": t.replace("-USD", ""),
                       "farbe": KLASSEN_INFO[kz["anlagen"][t]["klasse"]]["farbe"],
                       "x": k["tage"][mm], "y": k["preise"][mm] / k["preise"][mm][0] * 100, "dick": 1.8})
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
    if "Ersatz" in (kz.get("risikofrei_quelle") or ""):
        hinweise = hinweise + [f"Sicherer Zins: {kz['risikofrei_quelle']} (EZB war nicht erreichbar)."]
    hinweis_txt = "".join(f"<div class='warn'>⚠ {e(h)}</div>" for h in hinweise)
    kurse_bis = max(kz["anlagen"][t]["ende"] for t in kz["anlagen"])

    return f"""<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>RisikoWerk – Bericht {jetzt:%d.%m.%Y}</title><style>{CSS}{forschung.STIL}</style></head>
<body><div id="tip" role="tooltip"></div>
<nav class="topbar" aria-label="Seiten"><div class="tb-in"><a class="tb-logo" href="start.html">RisikoWerk</a>
 <div class="tb-links"><a class="zentrale" href="start.html">Ergebnisse</a><a href="bericht.html" aria-current="page">Dashboard</a><a class="zentrale" href="laender.html">Länder-Radar</a><a class="zentrale" href="firmen.html">Firmen-Radar</a><a class="zentrale" href="personen.html">Personen-Radar</a><a class="zentrale" href="familien.html">Familien-Radar</a><a class="zentrale" href="leben.html">Leben 1950–2033</a><a class="zentrale" href="laenger.html">Länger leben</a><a class="zentrale" href="../agenten/zentrale.html">Agenten-Zentrale</a><a class="zentrale" href="../erklaerung.html">So funktioniert's</a></div></div></nav>
<div class="wrap">
 {offline_banner(status)}
 <header class="hero">
  <div class="top">
   <div><h1 class="logo">Risiko<span>Werk</span></h1><div class="mission">Mission: Marktanalyse · Profil „{e(profil['name'])}“</div></div>
   <div class="zeit"><b>{jetzt:%d.%m.%Y}</b>{jetzt:%H:%M} Uhr · Kurse bis {datum(kurse_bis)}</div>
  </div>
  {panel(f'''<div class="status"><span class="on">Systeme online</span>
   <span><b>{n_geladen}</b>/{n_anlagen} Anlagen gescannt</span><span><b>{n_bewertet}</b> bewertet</span>
   <span><b>{n_rech}</b>/5 Recherche-Module · <b>{n_quellen}</b> Quellen</span>
   <span><b>{zahl((mc or {}).get('pfade', 0), 0)}</b> Zukunfts-Simulationen</span>
   <span><b>{n_fehl}</b> Ausfälle</span><span>Währung <b>EUR</b></span></div>''', glow=False)}
  <nav class="sprung"><a href="#einfach">Einfach erklärt</a><a href="#abteilungen">Abteilungen</a><a href="#pruefung">Prüf-Abteilung</a><a href="#bilanz">Bilanz</a><a href="#gelernt">Gelernt</a><a href="#profi">Profi-Details</a><a href="#tabelle">Alle Anlagen</a></nav>
 </header>

 <h2 id="einfach">Einfach erklärt <small>das Wichtigste auf einen Blick</small></h2>
 {einfach_html(gewaehlt, w, paket, kz, bw, profil, hinweise)}

 <h2 id="abteilungen" class="abteil">🏢 Abteilungen <small>4 Fach-Teams: wer ist in jedem Markt vorn?</small></h2>
 {abteilungen_html(abteilungen, gewaehlt, w, final, bw, profil)}

 <h2 id="pruefung" class="pruef">🧪 Prüf-Abteilung <small>Zeitmaschine: hätten die Empfehlungen früher funktioniert?</small></h2>
 {pruefung_html(pruefung, profil, herkunft)}

 <h2 id="bilanz" class="bilanz">📓 Bilanz <small>was ist aus früheren Empfehlungen wirklich geworden?</small></h2>
 {bilanz_html(bilanz)}

 <h2 id="gelernt" class="lernen">🧠 Was hat das System gelernt? <small>Lern-Abteilung: neue Regeln nur nach zwei bestandenen Tests</small></h2>
 {lernen_html(historie, profil)}

 <h2 class="profi" id="profi">Profi-Details <small>alle Zahlen, Fachbegriffe und Diagramme</small></h2>
 <p class="profi-info">Ab hier wird es genauer. Jedes <span class="q" aria-hidden="true">?</span> erklärt ein Fachwort.</p>

 <h2>Die 3 Empfehlungen im Detail <small>aus 3 verschiedenen Anlage-Klassen</small></h2>
 <div class="karten">{karten}</div>
 <p class="summe">Paket: {summe} = <span class="ok">100 %</span></p>
 <p class="erkl">Die drei Anteile ergeben zusammen genau 100 % des Anlagebetrags. Höchstanteile je Klasse:
 {", ".join(f"{KLASSEN_INFO[kl]['name']} {v} %" for kl, v in profil['max_anteil_klasse'].items())}; Anlagen, die früher mehr als
 {abs(profil['filter']['drawdown_grenze'])*100:.0f} % verloren haben, höchstens {profil['filter']['max_anteil_bei_drawdown']} %; keine zwei fast
 gleichen Anlagen (Gleichlauf über {zahl(max_korr, 1)}). Anteil-Regel: höherer Score und ruhigerer Kurs = größerer Anteil.</p>
 <p class="erkl"><b>Neue Regeln:</b> {e(regel_saetze(profil))}</p>{hinweis_txt}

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
         '<p class="erkl">Heiß (rot) = steigen und fallen meist gemeinsam. Kalt (blau) = laufen gegeneinander. Hellgrau = unabhängig. '
         'Dunkel umrahmt: die Empfehlungen. Maus auf ein Feld = genauer Wert.</p>')}
  {panel(f'<h3 class="titel">Monte-Carlo-Fächer – Paket, {euro(start)} über 5 Jahre</h3>'
         + (svg_faecher(mc, start, profil['monte_carlo']['jahre']) if mc else '<p class="leer">zu wenig Daten</p>')
         + f'<p class="erkl">{zahl((mc or {}).get("pfade", 0), 0)} mögliche Zukünfte, gebaut aus echten Tagesbewegungen des Pakets seit '
         f'{datum((mc or {}).get("basis_von", ""))}. Helles Band: 90 % aller Verläufe. Dunkleres Band: die mittleren 50 %. Linie: der mittlere Verlauf. '
         'Achtung: Waren die letzten 5 Jahre für eine Anlage außergewöhnlich gut (z. B. Gold), übernimmt die Simulation diesen Rückenwind – '
         'sie ist eher zu optimistisch. Keine Garantie – die echte Zukunft kann auch außerhalb liegen.</p>')}
 </div>

 <h2 id="tabelle">Alle Anlagen <small>vollständige Tabelle</small></h2>
 {tabelle_html(kz, bw, gewaehlt)}

 <h2>Markt-Recherche &amp; Quellen</h2>
 {recherche_html(bw)}

 <h2>Ausfälle &amp; übersprungene Anlagen</h2>
 {ausfall_html(status, kz, bw, doppelt, max_korr)}

 {panel(f'''<b>⚠ System-Hinweis</b><br>
  <b>Analyse, keine Anlageberatung, keine Garantie.</b> Alle Zahlen beruhen auf vergangenen Kursen (Yahoo Finance, CoinGecko)
  und auf öffentlich zugänglichen Quellen. Die Vergangenheit sagt die Zukunft nicht sicher voraus; Verluste – bei einzelnen Anlagen bis zum
  Totalverlust – sind möglich. Steuern, Gebühren und Inflation sind nicht berücksichtigt. Vor einer Entscheidung bitte selbst prüfen
  oder eine unabhängige Beratung nutzen.<br>
  <span class="notiz">Erstellt von RisikoWerk am {jetzt:%d.%m.%Y um %H:%M} Uhr · US-Dollar-Kurse mit dem Tageskurs EUR/USD in Euro umgerechnet ·
  sicherer Zins: {e(kz.get("risikofrei_quelle") or "unbekannt")} · Monte-Carlo: Block-Bootstrap, 20-Tage-Blöcke.</span>''', "var(--amber)", extra_klasse="system")}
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


def tagebuch_und_bilanz(profil, gewaehlt, w, kz, paket, schreiben):
    """Tagebuch-Eintrag (nur beim echten Lauf über start.py) + Bilanz + Lern-Historie für den Bericht.
    Fehler hier halten den Bericht nie auf (Hinweis in der Konsole)."""
    import lernen     # erst hier: lernen/tagebuch benutzen backtest, und backtest benutzt dieses Modul
    import tagebuch
    if schreiben:
        try:
            welt = tagebuch.welt_ticker(profil)
            k_tb, _ = daten.lade_kurse_eur(set(gewaehlt) | {welt}, rueckblick_jahre=None)
            picks = [{"ticker": t, "name": kz["anlagen"][t]["name"], "klasse": kz["anlagen"][t]["klasse"], "anteil": w[i]}
                     for i, t in enumerate(gewaehlt)]
            eintrag = tagebuch.eintrag_bauen(daten.heute(), profil, picks, k_tb, paket["kennzahlen"], welt,
                                             zeit=dt.datetime.now().strftime("%H:%M"))
            art = tagebuch.eintragen(eintrag)
            print(f"   Tagebuch: Eintrag vom {eintrag['datum']} {'ersetzt (gleicher Tag)' if art == 'ersetzt' else 'neu geschrieben'}"
                  f" -> lernen/tagebuch.jsonl")
        except Exception as ex:                      # noqa: BLE001 – Tagebuch darf den Bericht nie verhindern
            print(f"   ! Tagebuch konnte nicht geschrieben werden: {ex}")
    bilanz = None
    try:
        bilanz = tagebuch.bilanz_erstellen(profil)
        print(f"   {bilanz['text']}  -> ausgabe/bilanz.json")
    except Exception as ex:                          # noqa: BLE001
        print(f"   ! Bilanz konnte nicht gerechnet werden: {ex}")
    return bilanz, lernen.historie_lesen()


def main(tagebuch_schreiben=False):
    """tagebuch_schreiben=True nur beim echten Lauf (start.py) – `python empfehlung.py` allein
    baut nur den Bericht neu und lässt das Tagebuch unverändert."""
    print("Empfehlungen und Bericht")
    profil = daten.lade_profil()
    kz = daten.lies_json(os.path.join(daten.AUSGABE, "kennzahlen.json"))
    sz = daten.lies_json(os.path.join(daten.AUSGABE, "szenarien.json"))
    bw = daten.lies_json(os.path.join(daten.AUSGABE, "bewertung.json"))
    if not (kz and sz and bw):
        raise SystemExit("FEHLER: Zwischenergebnisse fehlen – bitte start.py ausführen.")
    status = daten.lies_json(daten.STATUS_DATEI, {})

    gewaehlt, w, final, protokoll, doppelt, hinweise = paket_waehlen(bw, kz, profil)
    for p in protokoll:
        print("   " + p)
    for d in doppelt:
        print(f"   (übersprungen: {d['ticker']} – fast gleich wie {d['wie']}, Korrelation {d['korrelation']:.2f})")

    bench = kz.get("benchmark", "URTH")
    kurse, _ = daten.lade_kurse_eur(set(gewaehlt) | {bench})
    markt = (kurse[bench]["tage"], kurse[bench]["preise"]) if bench in kurse else None
    paket = paket_berechnen(gewaehlt, w, kurse, kz, sz, profil, markt)
    texte_je = {t: texte(t, kz, bw, gewaehlt, final) for t in gewaehlt}
    ab = bewertung.abteilungen(bw["anlagen"], bw["rangliste"], bw.get("recherche") or {})
    gleichstand = [dict(final[t]["gleichstand"], ticker=t) for t in gewaehlt if final[t].get("gleichstand")]
    bewertung.schreibe_abteilungen(ab, profil, {"empfehlungen": {t: w[i] for i, t in enumerate(gewaehlt)},
                                                "gleichstand": gleichstand})

    print("   ----------------------------------------------------------")
    for i, t in enumerate(gewaehlt):
        print(f"   #{i+1}  {w[i]:>3} %  {t:<9} {kz['anlagen'][t]['name']}  ({kz['anlagen'][t]['klasse']}, End-Score {final[t]['score']:.1f})")
    print(f"   Summe: {sum(w)} %")
    k = paket["kennzahlen"]
    print(f"   Paket: Schwankung {pct(k['vola_pa'])}, größter Verlust {pct(k['max_drawdown'])}, "
          f"VaR 95 % 1 Monat {pct(minus(k.get('var95_1m')))}, Rendite p. a. {pct(k['rendite_pa'])}")

    ohne_faecher = lambda m: {a: b for a, b in (m or {}).items() if a != "faecher"}
    out = {"stand": daten.heute(), "profil": profil["name"],
           "empfehlungen": [{"platz": i + 1, "ticker": t, "name": kz["anlagen"][t]["name"],
                             "klasse": kz["anlagen"][t]["klasse"], "anteil_prozent": w[i],
                             "score": final[t]["score"], "teile": final[t]["teile"],
                             "kaufbar_eu": bw["anlagen"][t].get("kaufbar_eu", True),
                             "domizil": bw["anlagen"][t].get("domizil", ""),
                             "zins_test": bw["anlagen"][t].get("zins_test"),
                             "gruende": texte_je[t][0], "gegenargumente": texte_je[t][1],
                             "schlimmstes_szenario": sz["anlagen"][t]["schlimmstes"],
                             "monte_carlo": ohne_faecher(sz["anlagen"][t]["monte_carlo"])}
                            for i, t in enumerate(gewaehlt)],
           "summe_prozent": sum(w), "hinweise": hinweise, "auswahl_protokoll": protokoll,
           "doppelte_gefiltert": doppelt, "gleichstand_regel": gleichstand,
           "paket": {"kennzahlen": paket["kennzahlen"], "historisch": paket["historisch"],
                     "hypothetisch": paket["hypothetisch"], "hypothetisch_fehlt": paket.get("hypothetisch_fehlt") or {},
                     "schlimmstes": paket["schlimmstes"],
                     "monte_carlo": ohne_faecher(paket["monte_carlo"])}}
    daten.schreib_json(os.path.join(daten.AUSGABE, "empfehlung.json"), out)

    pfad = os.path.join(daten.AUSGABE, "bericht.html")
    pruefung = daten.lies_json(os.path.join(daten.AUSGABE, "pruefung.json"))
    bilanz, historie = tagebuch_und_bilanz(profil, gewaehlt, w, kz, paket, tagebuch_schreiben)
    seite = bericht(gewaehlt, w, final, paket, kz, bw, sz, profil, status, kurse, hinweise, texte_je, doppelt, pruefung,
                    bilanz, historie, ab)
    archivieren(pfad)
    with open(pfad, "w", encoding="utf-8") as f:
        f.write(seite)
    print(f"   -> ausgabe/empfehlung.json, ausgabe/abteilungen.json, ausgabe/bericht.html ({len(seite)//1024} KB)")
    return out


if __name__ == "__main__":
    main()
