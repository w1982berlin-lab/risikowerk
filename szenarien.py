"""Schritt 3: Stresstests und Monte-Carlo-Simulation.

- Historische Stresstests: Was wäre in echten Krisen passiert?
- Gedachte Krisen: Aktien -35 %, Krypto -70 %, Zinsen +2 Prozentpunkte
  (geschätzt über die bisherige Reaktion jeder Anlage).
- Monte-Carlo: 5 000 mögliche Verläufe über 5 Jahre, gebaut aus echten
  Tagesbewegungen der letzten 5 Jahre (in 20-Tage-Blöcken, damit ruhige und wilde
  Phasen zusammenbleiben).
"""

import os

import numpy as np

import daten
import risiko


# ---------------------------------------------------------------- Bausteine

def historischer_test(tage, preise, von, bis):
    von, bis = np.datetime64(von), np.datetime64(bis)
    if tage[0] > von + np.timedelta64(5, "D") or tage[-1] < bis:
        return None
    i0 = np.searchsorted(tage, von, side="right") - 1
    i1 = np.searchsorted(tage, bis, side="right") - 1
    if i0 < 0:
        i0 = 0
    if i1 <= i0:
        return None
    start = preise[i0]
    fenster = preise[i0: i1 + 1]
    return {"veraenderung": float(preise[i1] / start - 1),
            "tiefpunkt": float(fenster.min() / start - 1)}


def sensitivitaet(tage, preise, faktor_tage, faktor_werte, als_rendite=True):
    """Wie stark bewegt sich die Anlage (Wochenrendite) pro Einheit des Faktors?"""
    s_a, p_a = risiko.periodenkurse(tage, preise, "W")
    s_f, p_f = risiko.periodenkurse(faktor_tage, faktor_werte, "W")
    gem = np.intersect1d(s_a, s_f)
    if len(gem) < 52:
        return None
    a = p_a[np.searchsorted(s_a, gem)]
    f = p_f[np.searchsorted(s_f, gem)]
    ra = a[1:] / a[:-1] - 1
    rf = f[1:] / f[:-1] - 1 if als_rendite else np.diff(f)
    v = np.var(rf, ddof=1)
    if v <= 0:
        return None
    return float(np.cov(ra, rf, ddof=1)[0, 1] / v)


def monte_carlo(log_renditen, schritte, pfade=5000, block=20, seed=42, punkte=61):
    """Block-Bootstrap. Gibt Endwert-Perzentile (als Faktor, 1 = Startwert),
    Verlustwahrscheinlichkeit und einen 'Fächer' für das Diagramm zurück."""
    r = np.asarray(log_renditen, dtype=np.float64)
    r = r[np.isfinite(r)]
    if len(r) < block * 3:
        return None
    rng = np.random.default_rng(seed)
    n_bloecke = int(np.ceil(schritte / block))
    starts = rng.integers(0, len(r) - block + 1, size=(pfade, n_bloecke))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]).reshape(pfade, -1)[:, :schritte]
    kum = np.cumsum(r[idx].astype(np.float32), axis=1)
    del idx
    end = np.exp(kum[:, -1].astype(np.float64))
    pos = np.linspace(0, schritte - 1, punkte).round().astype(int)
    werte = np.exp(kum[:, pos].astype(np.float64))
    faecher = {f"p{q}": np.percentile(werte, q, axis=0).round(4).tolist() for q in (5, 25, 50, 75, 95)}
    faecher["anteil_jahr"] = (pos + 1) / schritte
    faecher["anteil_jahr"] = faecher["anteil_jahr"].round(4).tolist()
    # Wie tief geht es zwischendurch? (mittlerer schlimmster Rückgang je Pfad)
    hoch = np.maximum.accumulate(np.maximum(kum, 0), axis=1)
    tiefster = np.exp((kum - hoch).min(axis=1).astype(np.float64)) - 1
    return {
        "p5": float(np.percentile(end, 5)), "p50": float(np.percentile(end, 50)),
        "p95": float(np.percentile(end, 95)),
        "verlust_wahrscheinlichkeit": float(np.mean(end < 1.0)),
        "rueckgang_median": float(np.median(tiefster)),
        "pfade": pfade, "schritte": schritte, "faecher": faecher,
    }


def schlimmstes(hist, hypo):
    kandidaten = []
    for name, w in hist.items():
        if w:
            kandidaten.append((w["tiefpunkt"], name))
    for name, w in hypo.items():
        if w is not None:
            kandidaten.append((w, name))
    if not kandidaten:
        return None
    wert, name = min(kandidaten)
    return {"name": name, "wert": float(wert)}


# ---------------------------------------------------------------- Hauptprogramm

def main():
    print("[3/7] Stresstests und Monte-Carlo")
    profil = daten.lade_profil()
    sz, mc = profil["szenarien"], profil["monte_carlo"]
    kz = daten.lies_json(os.path.join(daten.AUSGABE, "kennzahlen.json"))
    if not kz:
        raise SystemExit("FEHLER: ausgabe/kennzahlen.json fehlt – erst risiko.py ausführen.")
    kurse, _ = daten.lade_kurse_eur(set(kz["anlagen"]))
    tnx = daten.lade_reihe("^TNX")
    btc = kurse.get("BTC-USD")
    h = sz["hypothetisch"]
    ergebnis = {}
    for t, k in kurse.items():
        z = kz["anlagen"][t]
        tage, preise = k["tage"], k["preise"]
        hist = {s["name"]: historischer_test(tage, preise, s["von"], s["bis"]) for s in sz["historisch"]}
        hypo = {}
        b = z.get("beta")
        hypo[f"Aktien {h['aktien_crash']*100:.0f} %"] = (
            float(max(-1.0, b * h["aktien_crash"])) if b is not None else None)
        if btc is not None:
            bk = 1.0 if t == "BTC-USD" else sensitivitaet(tage, preise, btc["tage"], btc["preise"])
            hypo[f"Krypto {h['krypto_crash']*100:.0f} %"] = (
                float(max(-1.0, bk * h["krypto_crash"])) if bk is not None else None)
        if tnx is not None:
            sz_z = sensitivitaet(tage, preise, tnx[0], tnx[1], als_rendite=False)
            hypo[f"Zinsen +{h['zins_anstieg_prozentpunkte']:.0f} %-Punkte"] = (
                float(max(-1.0, sz_z * h["zins_anstieg_prozentpunkte"])) if sz_z is not None else None)
        # Monte-Carlo nur mit den letzten Jahren (so lang wie der Anlagehorizont),
        # damit frühe Extremjahre (z. B. Krypto 2017) nicht alles verzerren.
        basis = tage >= tage[-1] - np.timedelta64(int(365.25 * mc["jahre"]), "D")
        lr = np.diff(np.log(preise[basis]))
        ppy = z["handelstage_pro_jahr"]
        m = monte_carlo(lr, int(round(ppy * mc["jahre"])), mc["pfade"], mc["blocklaenge_tage"],
                        mc["zufallszahl_start"])
        if m:
            m["basis_von"] = str(tage[basis][0])
        ergebnis[t] = {"historisch": hist, "hypothetisch": hypo,
                       "schlimmstes": schlimmstes(hist, hypo), "monte_carlo": m}
        s = ergebnis[t]["schlimmstes"]
        print(f"   {t:<9} schlimmstes: {s['name'] if s else '-':<22} {s['wert']*100 if s else 0:7.1f} %   "
              + (f"MC 5 J.: {m['p5']:.2f} / {m['p50']:.2f} / {m['p95']:.2f}  Verlust-Chance {m['verlust_wahrscheinlichkeit']*100:.0f} %"
                 if m else "MC 5 J.: zu wenig Daten"))
    out = {"stand": daten.heute(), "definition": sz, "monte_carlo_einstellungen": mc, "anlagen": ergebnis}
    daten.schreib_json(os.path.join(daten.AUSGABE, "szenarien.json"), out)
    print("   -> ausgabe/szenarien.json")
    return out


if __name__ == "__main__":
    main()
