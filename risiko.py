"""Schritt 2: Risiko-Kennzahlen je Anlage und Korrelationen.

Alle Kurse sind vorher in Euro umgerechnet (daten.lade_kurse_eur).
Kennzahlen für eine einzelne Anlage nutzen immer deren eigene Kursreihe
(Krypto handelt 7 Tage, Börsen 5 Tage). Für Vergleiche zwischen Anlagen
(Beta, Korrelation) werden Wochen- bzw. Monatsrenditen auf gemeinsamen
Zeiträumen verwendet – so stören unterschiedliche Handelskalender nicht.
"""

import os

import numpy as np

import daten

MIN_MONATE_KORRELATION = 24


# ---------------------------------------------------------------- Grundbausteine

def jahre(tage):
    return float((tage[-1] - tage[0]).astype(int)) / 365.25


def perioden_pro_jahr(tage):
    j = jahre(tage)
    return (len(tage) - 1) / j if j > 0 else 252.0


def tagesrenditen(preise):
    return preise[1:] / preise[:-1] - 1.0


def periode_schluessel(tage, art):
    """Monats- ('M') oder Wochen-Schlüssel ('W', Wochenbeginn Montag)."""
    if art == "M":
        return tage.astype("datetime64[M]").astype(int)
    tage_int = tage.astype("datetime64[D]").astype(int)
    return (tage_int + 3) // 7          # 1970-01-01 war ein Donnerstag


def periodenkurse(tage, preise, art):
    """Letzter Kurs jeder Woche/jedes Monats -> (schluessel, preise)."""
    s = periode_schluessel(tage, art)
    letzte = np.r_[s[1:] != s[:-1], True]
    return s[letzte], preise[letzte]


def gemeinsame_renditen(reihen, art="M"):
    """reihen: Liste von (tage, preise). Gibt Renditen-Matrix (Zeit x Anlage)
    auf den gemeinsamen Perioden zurück."""
    stuecke = [periodenkurse(t, p, art) for t, p in reihen]
    gemeinsam = stuecke[0][0]
    for s, _ in stuecke[1:]:
        gemeinsam = np.intersect1d(gemeinsam, s)
    if len(gemeinsam) < 3:
        return gemeinsam[:0], np.empty((0, len(reihen)))
    spalten = []
    for s, p in stuecke:
        idx = np.searchsorted(s, gemeinsam)
        q = p[idx]
        spalten.append(q[1:] / q[:-1] - 1.0)
    return gemeinsam[1:], np.column_stack(spalten)


def gemeinsame_tageskurse(reihen):
    """Kurse auf den Tagen, an denen ALLE Anlagen gehandelt wurden."""
    tage = reihen[0][0]
    for t, _ in reihen[1:]:
        tage = np.intersect1d(tage, t)
    matrix = np.column_stack([p[np.searchsorted(t, tage)] for t, p in reihen]) if len(tage) else None
    return tage, matrix


def max_drawdown(tage, preise):
    hoch = np.maximum.accumulate(preise)
    dd = preise / hoch - 1.0
    i_tief = int(np.argmin(dd))
    i_hoch = int(np.argmax(preise[: i_tief + 1])) if i_tief > 0 else 0
    return float(dd[i_tief]), str(tage[i_hoch]), str(tage[i_tief]), float(dd[-1])


def var_cvar(renditen, niveau=0.95):
    if len(renditen) < 20:
        return None, None
    q = np.quantile(renditen, 1 - niveau)
    schlecht = renditen[renditen <= q]
    return float(-q), float(-schlecht.mean())


MIN_VOLA = 1e-9      # darunter gilt eine Anlage als "schwankt nicht" (Rundungsrauschen)
MIN_VARIANZ = 1e-14  # Tagesrenditen-Varianz darunter = keine echte Schwankung


def beta(r_anlage, r_markt):
    if len(r_anlage) < 20:
        return None
    v = np.var(r_markt, ddof=1)
    if v <= MIN_VARIANZ:  # Markt ohne echte Schwankung (nur Rundungsrauschen)
        return None
    return float(np.cov(r_anlage, r_markt, ddof=1)[0, 1] / v)


def risikofreier_zins(von, bis):
    """Durchschnitt des US-3-Monats-Zinses (^IRX) im Zeitraum, als Dezimalzahl."""
    irx = daten.lade_reihe("^IRX")
    if irx is None:
        return 0.02, "Annahme 2 % (^IRX fehlt)"
    t, w = irx
    m = (t >= von) & (t <= bis)
    if m.sum() < 20:
        return float(w[-1]) / 100, "^IRX aktuell"
    return float(np.mean(w[m])) / 100, "^IRX Durchschnitt"


def kurs_vor(tage, preise, tage_zurueck):
    ziel = tage[-1] - np.timedelta64(tage_zurueck, "D")
    i = np.searchsorted(tage, ziel, side="right") - 1
    return float(preise[i]) if i >= 0 else None


# ---------------------------------------------------------------- Kennzahlen einer Anlage

KURZ_JAHRE = 5


def kennzahlen_zeitraum(tage, preise, jahre_zurueck):
    """Rendite, Schwankung, Sharpe, Sortino und größter Verlust nur für die letzten
    `jahre_zurueck` Jahre (Zweit-Blick gegen Zufallstreffer in einem einzigen Zeitraum).
    Felder heißen z. B. rendite_5j. Zu kurze Daten -> None."""
    s = f"_{jahre_zurueck}j"
    leer = {f"rendite{s}": None, f"vola{s}": None, f"sharpe{s}": None, f"sortino{s}": None,
            f"max_drawdown{s}": None, f"risikofrei{s}": None}
    m = tage >= tage[-1] - np.timedelta64(int(365.25 * jahre_zurueck), "D")
    t, p = tage[m], preise[m]
    if len(p) < 60 or jahre(t) < 0.9 * jahre_zurueck:
        return leer
    r = tagesrenditen(p)
    ppy = perioden_pro_jahr(t)
    j = jahre(t)
    cagr = (p[-1] / p[0]) ** (1 / j) - 1
    vola = float(np.std(r, ddof=1) * np.sqrt(ppy))
    rf, _ = risikofreier_zins(t[0], t[-1])
    abw_unten = float(np.sqrt(np.mean(np.minimum(r, 0.0) ** 2)) * np.sqrt(ppy))
    return {f"rendite{s}": float(cagr), f"vola{s}": vola,
            f"sharpe{s}": float((cagr - rf) / vola) if vola > MIN_VOLA else 0.0,
            f"sortino{s}": float((cagr - rf) / abw_unten) if abw_unten > 0 else 0.0,
            f"max_drawdown{s}": max_drawdown(t, p)[0], f"risikofrei{s}": rf}


def kennzahlen(tage, preise, markt=None):
    r = tagesrenditen(preise)
    ppy = perioden_pro_jahr(tage)
    j = jahre(tage)
    cagr = (preise[-1] / preise[0]) ** (1 / j) - 1 if j > 0 else 0.0
    vola = float(np.std(r, ddof=1) * np.sqrt(ppy))
    rf, rf_info = risikofreier_zins(tage[0], tage[-1])
    unten = np.minimum(r, 0.0)
    abw_unten = float(np.sqrt(np.mean(unten ** 2)) * np.sqrt(ppy))
    sharpe = (cagr - rf) / vola if vola > MIN_VOLA else 0.0
    sortino = (cagr - rf) / abw_unten if abw_unten > 0 else 0.0
    mdd, dd_hoch, dd_tief, dd_jetzt = max_drawdown(tage, preise)
    var1, cvar1 = var_cvar(r)
    n_monat = max(int(round(ppy / 12)), 1)
    r_monat = preise[n_monat:] / preise[:-n_monat] - 1.0
    var_m, cvar_m = var_cvar(r_monat)
    sma200 = float(np.mean(preise[-200:])) if len(preise) >= 200 else None
    trend = preise[-1] / sma200 - 1 if sma200 else None
    p12 = kurs_vor(tage, preise, 365)
    mom12 = preise[-1] / p12 - 1 if p12 and (tage[-1] - tage[0]).astype(int) >= 365 else None
    letzte_jahr = tage >= tage[-1] - np.timedelta64(365, "D")
    r1 = tagesrenditen(preise[letzte_jahr])
    vola_1j = float(np.std(r1, ddof=1) * np.sqrt(ppy)) if len(r1) > 20 else None
    b = None
    if markt is not None:
        _, rr = gemeinsame_renditen([(tage, preise), markt], "W")
        if len(rr) >= 20:
            b = beta(rr[:, 0], rr[:, 1])
    kurz = kennzahlen_zeitraum(tage, preise, KURZ_JAHRE)
    return {
        **kurz,
        "start": str(tage[0]), "ende": str(tage[-1]), "datenjahre": round(j, 2),
        "anzahl_kurse": int(len(preise)), "handelstage_pro_jahr": round(ppy, 1),
        "letzter_kurs_eur": float(preise[-1]),
        "rendite_pa": float(cagr), "vola_pa": vola, "vola_1j": vola_1j,
        "risikofrei": rf, "risikofrei_info": rf_info,
        "sharpe": float(sharpe), "sortino": float(sortino),
        "max_drawdown": mdd, "drawdown_hoch": dd_hoch, "drawdown_tief": dd_tief,
        "abstand_zum_hoch": dd_jetzt,
        "var95_1t": var1, "cvar95_1t": cvar1, "var95_1m": var_m, "cvar95_1m": cvar_m,
        "beta": b, "trend_200": None if trend is None else float(trend),
        "momentum_12m": None if mom12 is None else float(mom12),
    }


def korrelationsmatrix(kurse, ticker):
    n = len(ticker)
    m = np.full((n, n), np.nan)
    for i in range(n):
        m[i, i] = 1.0
        for k in range(i + 1, n):
            a, b = kurse[ticker[i]], kurse[ticker[k]]
            _, rr = gemeinsame_renditen([(a["tage"], a["preise"]), (b["tage"], b["preise"])], "M")
            if len(rr) >= MIN_MONATE_KORRELATION:
                m[i, k] = m[k, i] = float(np.corrcoef(rr[:, 0], rr[:, 1])[0, 1])
    return [[None if np.isnan(x) else round(float(x), 4) for x in zeile] for zeile in m]


# ---------------------------------------------------------------- Hauptprogramm

def main():
    print("[2/6] Risiko-Kennzahlen berechnen")
    uni = daten.lade_universum()
    kurse, uebersprungen = daten.lade_kurse_eur()
    bench_t = uni.get("benchmark", "URTH")
    markt = (kurse[bench_t]["tage"], kurse[bench_t]["preise"]) if bench_t in kurse else None
    if markt is None:
        print(f"   ! Vergleichsindex {bench_t} fehlt – Beta wird nicht berechnet.")
    info = {a["ticker"]: a for a in uni["anlagen"]}
    anlagen = {}
    for t, k in kurse.items():
        if len(k["preise"]) < 60:
            uebersprungen.append({"ticker": t, "grund": "zu wenige Kurse für Kennzahlen"})
            continue
        z = kennzahlen(k["tage"], k["preise"], markt)
        a = info[t]
        z.update({"ticker": t, "name": a["name"], "klasse": a["klasse"], "region": a.get("region", ""),
                  "beschreibung": a.get("beschreibung", ""), "waehrung_original": k["waehrung_original"],
                  "breite": a.get("breite", "breit")})
        anlagen[t] = z
        print(f"   {t:<9} Rendite {z['rendite_pa']*100:6.1f} %  Schwankung {z['vola_pa']*100:5.1f} %  "
              f"max. Verlust {z['max_drawdown']*100:6.1f} %  Sharpe {z['sharpe']:5.2f}")
    ticker = list(anlagen)
    korr = korrelationsmatrix(kurse, ticker)
    ergebnis = {"stand": daten.heute(), "waehrung": "EUR", "benchmark": bench_t,
                "anlagen": anlagen, "korrelation": {"ticker": ticker, "matrix": korr,
                                                    "basis": "Monatsrenditen in EUR"},
                "uebersprungen": uebersprungen}
    daten.schreib_json(os.path.join(daten.AUSGABE, "kennzahlen.json"), ergebnis)
    print(f"   -> ausgabe/kennzahlen.json ({len(anlagen)} Anlagen)")
    return ergebnis


if __name__ == "__main__":
    main()
