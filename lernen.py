"""Lern-Abteilung: Probiert vorsichtig andere Einstellungen in der Zeitmaschine aus.

    python lernen.py            Lern-Runde rechnen, Entscheidung speichern
    python lernen.py --trocken  nur rechnen und anzeigen, nichts speichern

Was wird ausprobiert? Nur wenige Stellschrauben (damit sich das System nicht an die
Vergangenheit „anpasst“ und nur Zufall lernt):
  - 4 Score-Gewichte: Rendite pro Risiko, Absicherung, Diversifikation, Trend
    (das 5. Gewicht „Recherche“ bleibt fest: die Zeitmaschine hat keine Nachrichten,
    es kann dort also gar nicht geprüft werden),
  - Abzug für Anleihen in fremder Währung, Abzug für eng gestreute Anlagen,
  - Deckel für den Trend-Teil.
Die harten Sicherheits-Grenzen (Krypto höchstens 10 %, Höchstanteile je Klasse, Filter,
Paket-Regeln) werden NIE verändert.

Wie wird geprüft?
  - Jede Variante läuft durch die Zeitmaschine (backtest.perioden_rechnen – dieselbe Rechnung
    wie die Prüf-Abteilung).
  - TRAINING = ältere Stichtage, BESTÄTIGUNG = neueste ~1/3 der Stichtage. Dazwischen bleibt
    ein Sicherheitsabstand: Training zählt nur Zeiträume, die vor dem ersten Bestätigungs-
    Stichtag schon zu Ende waren (sonst würden sich die beiden Tests überschneiden).
  - Ziel = Ertrag pro Risiko (Sharpe der 12-Monats-Ergebnisse über dem sicheren Zins)
    minus Strafe für den schlimmsten Absturz. Nicht die reine Rendite!
  - Die beste Variante im TRAINING wird übernommen, wenn sie dort UND in der BESTÄTIGUNG
    um mindestens die Schwelle besser ist und der schlimmste Absturz nicht größer wird.
    Sonst bleibt alles, wie es ist.
Jede Entscheidung steht in lernen/historie.jsonl; vor einer Änderung wird profil.json in
lernen/sicherung/ gesichert.
"""

import copy
import datetime as dt
import json
import os
import sys
import time

import numpy as np

import backtest
import daten
import risiko
import tagebuch

LERNEN = tagebuch.LERNEN
HISTORIE = os.path.join(LERNEN, "historie.jsonl")
SICHERUNG = os.path.join(LERNEN, "sicherung")
PROFIL = os.path.join(daten.ORDNER, "profil.json")
VERSION = 1

# Stellschrauben: Schlüssel -> (Pfad in profil.json, Name für Menschen)
PARAMETER = {
    "rendite_pro_risiko": (("score_gewichte", "rendite_pro_risiko"), "Gewicht Rendite pro Risiko"),
    "absicherung": (("score_gewichte", "absicherung"), "Gewicht Absicherung"),
    "diversifikation": (("score_gewichte", "diversifikation"), "Gewicht Diversifikation"),
    "trend": (("score_gewichte", "trend"), "Gewicht Trend"),
    "recherche": (("score_gewichte", "recherche"), "Gewicht Recherche (fest)"),
    "waehrung_abzug": (("waehrungsregel", "abzug_punkte"), "Abzug Fremdwährungs-Anleihen"),
    "eng_abzug": (("konzentration", "abzug_punkte_eng"), "Abzug eng gestreut"),
    "trend_deckel": (("rueckblick", "trend_deckel"), "Deckel Trend-Teil"),
}
GEWICHTE = ["rendite_pro_risiko", "absicherung", "diversifikation", "trend"]   # werden variiert
FEST = ["recherche"]                                                           # bleibt immer gleich
EINHEIT = {"waehrung_abzug": "Punkte", "eng_abzug": "Punkte", "trend_deckel": ""}
GRENZEN = {"waehrung_abzug": (0, 20), "eng_abzug": (0, 20), "trend_deckel": (0.3, 1.0)}
STUFEN = {"waehrung_abzug": [5, 10, 15], "eng_abzug": [4, 8, 12], "trend_deckel": [0.5, 0.7, 0.9]}
GEWICHT_SCHRITT, GEWICHT_MAX_ABWEICHUNG, GEWICHT_MIN = 5, 10, 5

STANDARD = {"abstand_tage": 7, "kandidaten": 48, "anteil_bestaetigung": 0.33, "schwelle_ziel": 0.05,
            "toleranz_absturz": 0.01, "strafe_absturz": 1.0, "zufallszahl_start": 2026}


def einstellungen(profil):
    e = dict(STANDARD)
    e.update({k: v for k, v in (profil.get("lernen") or {}).items() if k in STANDARD})
    return e


# ---------------------------------------------------------------- Parameter lesen / setzen

def parameter_lesen(profil):
    out = {}
    for k, (pfad, _) in PARAMETER.items():
        out[k] = profil[pfad[0]][pfad[1]]
    return out


def profil_mit(profil, param):
    """Kopie von profil mit den Stellschrauben aus `param` – sonst unverändert."""
    neu = copy.deepcopy(profil)
    for k, v in param.items():
        pfad = PARAMETER[k][0]
        neu[pfad[0]][pfad[1]] = v
    return neu


def ohne_stellschrauben(profil):
    """Profil ohne die erlaubten Stellschrauben (und ohne den Lern-Abschnitt) – zum Vergleich:
    dieser Rest darf sich durch das Lernen nie ändern."""
    p = copy.deepcopy(profil)
    for k, (pfad, _) in PARAMETER.items():
        if k not in FEST:
            p[pfad[0]].pop(pfad[1], None)
    p.pop("lernen", None)
    return p


def geschuetztes_gleich(alt, neu):
    return json.dumps(ohne_stellschrauben(alt), sort_keys=True) == json.dumps(ohne_stellschrauben(neu), sort_keys=True)


def gueltig(param, basis):
    """Ist eine Variante erlaubt? Gewichte ganze Prozent, Summe 100, Recherche unverändert,
    Abzüge/Deckel in sinnvollen Grenzen."""
    summe = sum(param[k] for k in GEWICHTE + FEST)
    if summe != 100:
        return False
    for k in GEWICHTE + FEST:
        if not isinstance(param[k], int) or isinstance(param[k], bool) or not 0 <= param[k] <= 100:
            return False
    if any(param[k] != basis[k] for k in FEST):
        return False
    for k, (lo, hi) in GRENZEN.items():
        if not lo <= param[k] <= hi:
            return False
    return True


def kandidaten(basis, anzahl=48, seed=2026):
    """Varianten rund um die heutigen Werte – immer gleich (fester Zufalls-Start).
    1) heutige Werte, 2) je eine Stellschraube eine Stufe hoch/runter, 3) 5 Gewichts-Punkte
    von einem Teil zu einem anderen, 4) zufällige Kombinationen (Gewichte höchstens ±10 Punkte)."""
    liste, gesehen = [], set()

    def dazu(p):
        key = json.dumps(p, sort_keys=True)
        if key not in gesehen and gueltig(p, basis) and len(liste) < anzahl:
            gesehen.add(key)
            liste.append(p)

    dazu(dict(basis))
    for k, stufen in STUFEN.items():
        for v in stufen:
            if v != basis[k]:
                dazu(dict(basis, **{k: v}))
    for a in GEWICHTE:
        for b in GEWICHTE:
            if a != b and basis[a] - GEWICHT_SCHRITT >= GEWICHT_MIN:
                dazu(dict(basis, **{a: basis[a] - GEWICHT_SCHRITT, b: basis[b] + GEWICHT_SCHRITT}))
    rng = np.random.default_rng(seed)
    schritte = np.arange(-GEWICHT_MAX_ABWEICHUNG, GEWICHT_MAX_ABWEICHUNG + 1, GEWICHT_SCHRITT)
    for _ in range(20000):
        if len(liste) >= anzahl:
            break
        p = dict(basis)
        d = [int(x) for x in rng.choice(schritte, len(GEWICHTE) - 1)]
        d.append(-sum(d))
        if abs(d[-1]) > GEWICHT_MAX_ABWEICHUNG:
            continue
        for k, dk in zip(GEWICHTE, d):
            p[k] = int(basis[k] + dk)
        if min(p[k] for k in GEWICHTE) < GEWICHT_MIN:
            continue
        for k, stufen in STUFEN.items():
            p[k] = stufen[int(rng.integers(len(stufen)))]
        dazu(p)
    return liste


# ---------------------------------------------------------------- Messen

def aufteilen(perioden, anteil_bestaetigung=0.33):
    """(training, bestaetigung, abstand): Bestätigung = neueste ~1/3 der Stichtage. Training = nur
    Zeiträume, die vor dem ersten Bestätigungs-Stichtag zu Ende waren. abstand = dazwischen (zählt nirgends)."""
    n = len(perioden)
    n_b = max(1, int(round(n * anteil_bestaetigung)))
    if n < 4:
        return [], [], list(perioden)
    best = perioden[n - n_b:]
    grenze = best[0]["stichtag"]
    training = [p for p in perioden[:n - n_b] if p["ende"] <= grenze]
    abstand = [p for p in perioden[:n - n_b] if p["ende"] > grenze]
    return training, best, abstand


def messen(perioden, strafe_absturz=1.0, strategie="risikowerk"):
    """Kennzahlen für eine Gruppe von Test-Zeiträumen:
    sharpe = Mittel(Rendite − sicherer Zins) / Streuung, schlimmster = größter Absturz in einem
    Zeitraum, ziel = sharpe + strafe × schlimmster (schlimmster ist negativ)."""
    ok = [p for p in perioden if strategie in p["rendite"]]
    if len(ok) < 3 or len(ok) < len(perioden):
        return None
    r = np.array([p["rendite"][strategie] for p in ok])
    rf = []
    for p in ok:
        start, ende = np.datetime64(p["stichtag"], "D"), np.datetime64(p["ende"], "D")
        z, _ = risiko.risikofreier_zins(start, ende)
        rf.append((1 + z) ** ((ende - start).astype(int) / 365.25) - 1)
    ueber = r - np.array(rf)
    streu = float(np.std(ueber, ddof=1))
    sharpe = float(np.mean(ueber) / streu) if streu > 1e-12 else 0.0
    verluste = np.array([p["max_verlust"][strategie] for p in ok])
    dd = float(verluste.min())
    return {"anzahl": len(ok), "von": ok[0]["stichtag"], "bis": ok[-1]["stichtag"],
            "rendite_mittel": round(float(r.mean()), 6), "sharpe": round(sharpe, 4),
            "schlimmster_absturz": round(dd, 6), "verlust_mittel": round(float(verluste.mean()), 6),
            "ziel": round(sharpe + strafe_absturz * dd, 4)}


TEST_NAME = {"training": "Training", "bestaetigung": "Bestätigung"}


def dz(x, d=2, plus=False):
    """Zahl mit deutschem Komma (für Texte im Bericht)."""
    return (f"{x:+.{d}f}" if plus else f"{x:.{d}f}").replace(".", ",").replace("-", "−")


def risiko_pruefen(teil, b, k, toleranz_absturz=0.01):
    """Profil „mittel“: Eine neue Regel darf weder den schlimmsten Absturz noch den typischen
    Verlust (Ø größter Verlust je Zeitraum) um mehr als `toleranz_absturz` vergrößern."""
    out = []
    if k["schlimmster_absturz"] < b["schlimmster_absturz"] - toleranz_absturz - 1e-9:
        out.append({"test": teil, "art": "absturz",
                    "text": f"{TEST_NAME[teil]}: schlimmster Absturz größer ({dz(k['schlimmster_absturz']*100, 1)} % statt "
                            f"{dz(b['schlimmster_absturz']*100, 1)} %)"})
    if k["verlust_mittel"] < b["verlust_mittel"] - toleranz_absturz - 1e-9:
        out.append({"test": teil, "art": "verlust_mittel",
                    "text": f"{TEST_NAME[teil]}: typischer Verlust größer (Ø {dz(k['verlust_mittel']*100, 1)} % statt "
                            f"{dz(b['verlust_mittel']*100, 1)} %)"})
    return out


def entscheiden(basis, kandidat, schwelle=0.05, toleranz_absturz=0.01):
    """Abnahme-Regel. basis/kandidat: {"training": messen(...), "bestaetigung": messen(...)}.
    Rückgabe (angenommen, gruende). Angenommen nur, wenn der Kandidat in BEIDEN Tests beim Ziel um
    mindestens `schwelle` besser ist und in keinem Test mehr Verlust-Risiko bringt (risiko_pruefen).
    gruende: Liste von {"test", "art" (fehlt|schwelle|absturz|verlust_mittel), "text"}."""
    gruende = []
    for teil in ("training", "bestaetigung"):
        b, k = basis.get(teil), kandidat.get(teil)
        if not b or not k:
            gruende.append({"test": teil, "art": "fehlt", "text": f"{TEST_NAME[teil]}: nicht rechenbar"})
            continue
        plus = k["ziel"] - b["ziel"]
        if plus < schwelle - 1e-9:
            gruende.append({"test": teil, "art": "schwelle",
                            "text": f"{TEST_NAME[teil]}: Verbesserung {dz(plus, plus=True)} – kleiner als die Schwelle {dz(schwelle, plus=True)}"})
        gruende += risiko_pruefen(teil, b, k, toleranz_absturz)
    return not gruende, gruende


def aenderungen(alt, neu):
    return {k: {"alt": alt[k], "neu": neu[k]} for k in PARAMETER if alt[k] != neu[k]}


def wert_text(k, v):
    if k in GEWICHTE + FEST:
        return f"{v} %"
    if k == "trend_deckel":
        return f"{v:.1f}".replace(".", ",")
    return f"{v:g} {EINHEIT[k]}"


def satz(angenommen, gruende, alt, bester, basis_m, best_m):
    """Ein Satz in Alltags-Deutsch für den Bericht."""
    if bester == alt:
        return ("Nichts geändert, weil keine Variante im Training besser war als die heutigen Regeln "
                "(ohne mehr Verlust-Risiko).")
    ae = aenderungen(alt, bester)
    liste = ", ".join(f"{PARAMETER[k][1]} {wert_text(k, v['alt'])} → {wert_text(k, v['neu'])}" for k, v in ae.items())
    if angenommen:
        return (f"Neue Regel übernommen, weil sie im Training (Ziel {dz(basis_m['training']['ziel'])} → "
                f"{dz(best_m['training']['ziel'])}) UND im zweiten Test (Bestätigung {dz(basis_m['bestaetigung']['ziel'])} → "
                f"{dz(best_m['bestaetigung']['ziel'])}) klar besser war, ohne mehr Verlust-Risiko: {liste}.")
    if any(g["test"] == "training" for g in gruende):
        return f"Nichts geändert, weil selbst die beste Variante ({liste}) schon im Training nicht klar genug besser war."
    arten = {g["art"] for g in gruende}
    if arten & {"absturz", "verlust_mittel"} and "schwelle" not in arten:
        return (f"Nichts geändert, weil die beste Variante im Training ({liste}) im zweiten Test größere Verluste brachte – "
                f"das passt nicht zum Profil „mittel“.")
    return (f"Nichts geändert, weil die Verbesserung im zweiten Test nicht hielt: Die beste Variante im Training "
            f"({liste}) war in der Bestätigung nicht klar besser "
            f"(Ziel {dz(basis_m['bestaetigung']['ziel'])} → {dz(best_m['bestaetigung']['ziel'])}) – vermutlich nur Zufall.")


def lernrunde(kurse, uni, profil, heute, melde=print):
    """Komplette Lern-Runde ohne Dateien zu schreiben. Rückgabe: Ergebnis (dict) und neues Profil
    (gleich dem alten, wenn nichts übernommen wird)."""
    t0 = time.time()
    e = einstellungen(profil)
    alt = parameter_lesen(profil)
    liste = kandidaten(alt, int(e["kandidaten"]), int(e["zufallszahl_start"]))
    kz_speicher = {}
    ergebnisse = []
    for nr, param in enumerate(liste):
        pr = profil_mit(profil, param)
        perioden = backtest.perioden_rechnen(kurse, uni, pr, heute, kz_speicher, strategien=["risikowerk"])
        tr, be, ab = aufteilen(perioden, float(e["anteil_bestaetigung"]))
        m = {"training": messen(tr, e["strafe_absturz"]), "bestaetigung": messen(be, e["strafe_absturz"])}
        ergebnisse.append({"param": param, "metrik": m, "abstand": [p["stichtag"] for p in ab]})
        if nr == 0:
            melde(f"   Zeitmaschine vorbereitet: {len(perioden)} Stichtage, Kennzahlen gerechnet in {time.time() - t0:.1f} s")
    basis = ergebnisse[0]
    if not (basis["metrik"]["training"] and basis["metrik"]["bestaetigung"]):
        raise RuntimeError("Zu wenige Test-Zeiträume – die Lern-Abteilung kann nicht prüfen.")
    rechenbar = [x for x in ergebnisse if x["metrik"]["training"] and x["metrik"]["bestaetigung"]]
    schwelle, tol = float(e["schwelle_ziel"]), float(e["toleranz_absturz"])
    # Auswahl NUR mit dem Training: beste Variante, die dort kein größeres Verlust-Risiko hat.
    # Die Bestätigung wird danach genau einmal angeschaut (sonst wäre sie kein ehrlicher zweiter Test).
    im_rahmen = [x for x in rechenbar
                 if x is basis or not risiko_pruefen("training", basis["metrik"]["training"], x["metrik"]["training"], tol)]
    rangliste = sorted(im_rahmen, key=lambda x: (-x["metrik"]["training"]["ziel"], x is not basis))
    bester = rangliste[0]
    n_besser = sum(1 for x in im_rahmen
                   if x["metrik"]["training"]["ziel"] >= basis["metrik"]["training"]["ziel"] + schwelle - 1e-9)
    n_riskanter = len(rechenbar) - len(im_rahmen)
    if bester is basis:
        angenommen = False
        gruende = [{"test": "training", "art": "keine", "text": "Keine Variante war im Training besser als die heutigen Regeln"}]
    else:
        angenommen, gruende = entscheiden(basis["metrik"], bester["metrik"], schwelle, tol)
    neu_param = bester["param"] if angenommen else alt
    neues_profil = profil_mit(profil, neu_param)
    assert geschuetztes_gleich(profil, neues_profil), "Sicherheits-Grenzen dürfen nicht verändert werden"
    jetzt = dt.datetime.now()
    tr0, be0 = basis["metrik"]["training"], basis["metrik"]["bestaetigung"]
    erg = {
        "version": VERSION, "datum": str(heute), "zeit": jetzt.strftime("%H:%M"),
        "entscheidung": "uebernommen" if angenommen else "behalten",
        "grund": satz(angenommen, gruende, alt, bester["param"], basis["metrik"], bester["metrik"]),
        "pruefpunkte": gruende,
        "alt": alt, "neu": neu_param, "bester_kandidat": bester["param"],
        "aenderungen_bester": aenderungen(alt, bester["param"]),
        "training": {"von": tr0["von"], "bis": tr0["bis"], "anzahl": tr0["anzahl"],
                     "alt": tr0, "kandidat": bester["metrik"]["training"]},
        "bestaetigung": {"von": be0["von"], "bis": be0["bis"], "anzahl": be0["anzahl"],
                         "alt": be0, "kandidat": bester["metrik"]["bestaetigung"]},
        "sicherheitsabstand": basis["abstand"],
        "regel": {"schwelle_ziel": schwelle, "toleranz_absturz": tol, "strafe_absturz": float(e["strafe_absturz"]),
                  "ziel": "Sharpe der 12-Monats-Ergebnisse (über dem sicheren Zins) + Strafe × schlimmster Absturz",
                  "risiko": "schlimmster Absturz und Ø größter Verlust je Zeitraum dürfen nicht um mehr als die Toleranz wachsen"},
        "kandidaten": len(liste), "rechenbar": len(rechenbar), "im_training_klar_besser": n_besser,
        "im_training_riskanter": n_riskanter,
        "top5_training": [{"param": x["param"], "training_ziel": x["metrik"]["training"]["ziel"],
                           "bestaetigung_ziel": x["metrik"]["bestaetigung"]["ziel"]} for x in rangliste[:5]],
        "profil_hash_alt": tagebuch.profil_hash(profil), "profil_hash_neu": tagebuch.profil_hash(neues_profil),
        "dauer_sek": round(time.time() - t0, 1),
    }
    return erg, neues_profil


# ---------------------------------------------------------------- Dateien

def historie_lesen(pfad=None):
    pfad = pfad or HISTORIE
    out = []
    try:
        with open(pfad, encoding="utf-8") as f:
            for zeile in f:
                try:
                    e = json.loads(zeile)
                except ValueError:
                    continue
                if isinstance(e, dict) and e.get("datum") and e.get("entscheidung"):
                    out.append(e)
    except OSError:
        return []
    return out


def historie_anhaengen(eintrag, pfad=None):
    pfad = pfad or HISTORIE
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    with open(pfad, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(eintrag, ensure_ascii=False, sort_keys=True) + "\n")


def profil_schreiben(profil, pfad=None):
    pfad = pfad or PROFIL
    tmp = pfad + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(profil, indent=2, ensure_ascii=False))
    os.replace(tmp, pfad)


def sichern(pfad=None, ordner=None):
    pfad, ordner = pfad or PROFIL, ordner or SICHERUNG
    os.makedirs(ordner, exist_ok=True)
    ziel = os.path.join(ordner, f"profil_{dt.datetime.now():%Y-%m-%d_%H%M%S}.json")
    with open(pfad, encoding="utf-8") as f, open(ziel, "w", encoding="utf-8", newline="\n") as g:
        g.write(f.read())
    return ziel


def tage_seit_letzter_runde(heute=None, pfad=None):
    h = historie_lesen(pfad)
    if not h:
        return None
    heute = dt.date.fromisoformat(heute or daten.heute())
    return (heute - dt.date.fromisoformat(h[-1]["datum"])).days


# ---------------------------------------------------------------- Hauptprogramm

def main(trocken=False):
    t0 = time.time()
    print("[Lern-Abteilung] Probiere andere Einstellungen in der Zeitmaschine aus …")
    profil, uni = daten.lade_profil(), daten.lade_universum()
    kurse, _ = daten.lade_kurse_eur(rueckblick_jahre=None)
    if not kurse:
        print("   ! Keine Kurse – Lern-Runde übersprungen.")
        return None
    heute = np.datetime64(daten.heute(), "D")
    with risiko.zins_vorgeladen():
        erg, neues_profil = lernrunde(kurse, uni, profil, heute)
    zeige(erg)
    if trocken:
        print(f"   (Probelauf – nichts gespeichert, {time.time() - t0:.1f} s)")
        return erg
    if erg["entscheidung"] == "uebernommen":
        erg["sicherung"] = os.path.relpath(sichern(), daten.ORDNER).replace("\\", "/")
        profil_schreiben(neues_profil)
        print(f"   -> profil.json geändert, alte Fassung gesichert: {erg['sicherung']}")
    erg["dauer_sek"] = round(time.time() - t0, 1)
    historie_anhaengen(erg)
    print(f"   -> lernen/historie.jsonl  (Lern-Runde dauerte {erg['dauer_sek']:.1f} s)")
    return erg


def falls_faellig():
    """Für start.py: Lern-Runde nur, wenn die letzte länger als `abstand_tage` (profil.json, Abschnitt
    'lernen') her ist. So bleibt der normale Lauf schnell."""
    t0 = time.time()
    abstand = int(einstellungen(daten.lade_profil())["abstand_tage"])
    tage = tage_seit_letzter_runde()
    if tage is not None and tage < abstand:
        print(f"[Lern-Abteilung] letzte Lern-Runde vor {tage} Tag{'en' if tage != 1 else ''} – nächste in "
              f"{abstand - tage} Tag{'en' if abstand - tage != 1 else ''} (übersprungen, {time.time() - t0:.1f} s)")
        return None
    erg = main()
    print(f"   Lern-Abteilung fertig in {time.time() - t0:.1f} s")
    return erg


def zeige(erg):
    tr, be = erg["training"], erg["bestaetigung"]
    print(f"   {erg['kandidaten']} Varianten getestet ({erg['rechenbar']} rechenbar), "
          f"{erg['im_training_klar_besser']} davon im Training klar besser, {erg['im_training_riskanter']} mit mehr Verlust-Risiko aussortiert")
    print(f"   Training    {tr['von']} .. {tr['bis']} ({tr['anzahl']} Zeiträume)   heute: Ziel {tr['alt']['ziel']:.3f} "
          f"(Sharpe {tr['alt']['sharpe']:.2f}, Absturz {tr['alt']['schlimmster_absturz']*100:.1f} %)   "
          f"beste: Ziel {tr['kandidat']['ziel']:.3f}")
    print(f"   Bestätigung {be['von']} .. {be['bis']} ({be['anzahl']} Zeiträume)   heute: Ziel {be['alt']['ziel']:.3f} "
          f"(Sharpe {be['alt']['sharpe']:.2f}, Absturz {be['alt']['schlimmster_absturz']*100:.1f} %)   "
          f"beste: Ziel {be['kandidat']['ziel']:.3f}")
    for k, v in erg["aenderungen_bester"].items():
        print(f"     {PARAMETER[k][1]:<32} {wert_text(k, v['alt']):>10} -> {wert_text(k, v['neu'])}")
    print(f"   ENTSCHEIDUNG: {'ÜBERNOMMEN' if erg['entscheidung'] == 'uebernommen' else 'NICHTS GEÄNDERT'}")
    print(f"   {erg['grund']}")


if __name__ == "__main__":
    main(trocken="--trocken" in sys.argv)
