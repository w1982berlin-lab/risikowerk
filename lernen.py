"""Lern-Abteilung: Probiert vorsichtig andere Einstellungen in der Zeitmaschine aus.

    python lernen.py            Lern-Runde rechnen, Entscheidung speichern
    python lernen.py --trocken  nur rechnen und anzeigen, nichts speichern
    python lernen.py --zuruecknehmen [--trocken]
                                letzte Übernahme mit der heutigen Regel nachprüfen und, wenn sie
                                nicht hält, zurücknehmen (Sicherung + Historien-Eintrag)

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
    klar besser ist und der schlimmste Absturz nicht größer wird. Sonst bleibt alles, wie es ist.
  - „Klar besser“ heißt (seit 22.12.2026, Rausch-Schwelle):
      1. Die Verbesserung muss größer sein als `rauschen_faktor` × Rauschen (mindestens aber
         `schwelle_ziel`). Rauschen = Standardfehler der DIFFERENZ neu − alt, geschätzt mit einem
         gepaarten Block-Bootstrap über die Zeiträume (Blöcke aus ≥ 4 aufeinanderfolgenden
         Stichtagen, weil sich 12-Monats-Zeiträume mit Quartalsabstand überlappen).
      2. Die Variante muss in der Mehrheit der „Jahrgänge“ besser sein (Jahrgang = Block aus
         aufeinanderfolgenden Stichtagen, die Jahrgänge teilen sich keinen Stichtag). Gleichstand zählt
         nicht als Sieg – wer fast immer dieselben Anlagen wählt, kann nichts beweisen.
    Grund: Durch die Überlappung gibt es in der Bestätigung (11 Stichtage) nur etwa 3 unabhängige
    Jahre; die Ziel-Punkte springen dort schon durch Zufall um mehrere Zehntel.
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
            "toleranz_absturz": 0.01, "strafe_absturz": 1.0, "zufallszahl_start": 2026,
            "rauschen_faktor": 2.0, "rauschen_blocklaenge": 4, "rauschen_ziehungen": 1000, "mehrheit_jahre": True}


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


def reihe(perioden, strategie="risikowerk"):
    """Die Einzelwerte je Test-Zeitraum (für messen und für die Rausch-Schätzung):
    stichtage, rendite, ueber (= Rendite − sicherer Zins im selben Zeitraum), verlust (größter Verlust).
    None, wenn weniger als 3 Zeiträume oder einer davon nicht rechenbar ist."""
    ok = [p for p in perioden if strategie in p["rendite"]]
    if len(ok) < 3 or len(ok) < len(perioden):
        return None
    r = np.array([p["rendite"][strategie] for p in ok])
    rf = []
    for p in ok:
        start, ende = np.datetime64(p["stichtag"], "D"), np.datetime64(p["ende"], "D")
        z, _ = risiko.risikofreier_zins(start, ende)
        rf.append((1 + z) ** ((ende - start).astype(int) / 365.25) - 1)
    return {"stichtage": [p["stichtag"] for p in ok], "rendite": r, "ueber": r - np.array(rf),
            "verlust": np.array([p["max_verlust"][strategie] for p in ok], dtype=float)}


def messen(perioden, strafe_absturz=1.0, strategie="risikowerk"):
    """Kennzahlen für eine Gruppe von Test-Zeiträumen:
    sharpe = Mittel(Rendite − sicherer Zins) / Streuung, schlimmster = größter Absturz in einem
    Zeitraum, ziel = sharpe + strafe × schlimmster (schlimmster ist negativ)."""
    x = reihe(perioden, strategie)
    if x is None:
        return None
    r, ueber, verluste = x["rendite"], x["ueber"], x["verlust"]
    streu = float(np.std(ueber, ddof=1))
    sharpe = float(np.mean(ueber) / streu) if streu > 1e-12 else 0.0
    dd = float(verluste.min())
    return {"anzahl": len(r), "von": x["stichtage"][0], "bis": x["stichtage"][-1],
            "rendite_mittel": round(float(r.mean()), 6), "sharpe": round(sharpe, 4),
            "schlimmster_absturz": round(dd, 6), "verlust_mittel": round(float(verluste.mean()), 6),
            "ziel": round(sharpe + strafe_absturz * dd, 4)}


# ---------------------------------------------------------------- Rausch-Schwelle
# Warum? Alle 3 Monate startet ein neuer 12-Monats-Zeitraum -> je 4 aufeinanderfolgende Zeiträume
# teilen sich Monate. Die 11 Bestätigungs-Zeiträume sind darum nur etwa 3 unabhängige Jahre, und die
# Ziel-Punkte (Sharpe) springen schon durch Zufall stark. Eine feste Schwelle von +0,05 ist dagegen
# winzig. Darum wird das Rauschen aus den Daten geschätzt.

def blocklaenge(e, profil):
    """Blocklänge für Bootstrap und Jahrgänge: mindestens so viele Stichtage, wie sich überlappen
    (Haltedauer / Abstand, z. B. 12 / 3 = 4) und mindestens `rauschen_blocklaenge`."""
    einst = profil.get("pruefung") or {}
    halte, abstand = int(einst.get("halte_monate", 12)), max(1, int(einst.get("abstand_monate", 3)))
    return max(1, int(e["rauschen_blocklaenge"]), -(-halte // abstand))


def ziehungen_indizes(n, laenge, ziehungen=1000, seed=2026):
    """Kreis-Block-Bootstrap (Politis/Romano): je Ziehung zufällige Blöcke aus `laenge`
    aufeinanderfolgenden Zeiträumen (am Ende geht es vorne weiter), bis n Werte da sind.
    Immer gleich bei gleichem seed. Rückgabe: Matrix (ziehungen × n) mit Positionen."""
    laenge = max(1, min(int(laenge), n))
    rng = np.random.default_rng(seed)
    bloecke = -(-n // laenge)
    starts = rng.integers(0, n, size=(int(ziehungen), bloecke))
    return ((starts[:, :, None] + np.arange(laenge)) % n).reshape(int(ziehungen), -1)[:, :n]


def ziel_ziehungen(x, idx, strafe_absturz=1.0):
    """Ziel-Punkte (wie messen) für jede Ziehung – alles auf einmal mit numpy."""
    u = x["ueber"][idx]
    m, s = u.mean(axis=1), u.std(axis=1, ddof=1)
    sharpe = np.divide(m, s, out=np.zeros_like(m), where=s > 1e-12)
    return sharpe + strafe_absturz * x["verlust"][idx].min(axis=1)


def rauschen(alt, neu, strafe_absturz=1.0, laenge=4, ziehungen=1000, seed=2026, idx=None):
    """Standardfehler der VERBESSERUNG (Ziel neu − Ziel alt), gepaart geschätzt: beide Regeln bekommen in
    jeder Ziehung dieselben Zeiträume. Robust: halbe Breite des mittleren 68-%-Bereichs (entspricht bei
    einer Normalverteilung genau dem Standardfehler, reagiert aber nicht auf einzelne Ausreißer-Ziehungen).
    None, wenn die beiden Reihen nicht dieselben Stichtage haben."""
    if not alt or not neu or list(alt["stichtage"]) != list(neu["stichtage"]):
        return None
    if idx is None:
        idx = ziehungen_indizes(len(alt["ueber"]), laenge, ziehungen, seed)
    d = ziel_ziehungen(neu, idx, strafe_absturz) - ziel_ziehungen(alt, idx, strafe_absturz)
    q16, q84 = np.percentile(d, [15.865, 84.135])
    return float((q84 - q16) / 2)


def jahrgaenge(alt, neu, strafe_absturz=1.0, laenge=4):
    """Vergleich in „Jahrgängen“: je `laenge` aufeinanderfolgende Stichtage bilden einen Jahrgang (die
    Jahrgänge teilen sich keinen Stichtag; ein kurzer Rest unter der halben Länge kommt zum vorigen).
    Wert je Zeitraum = Ertrag über dem Zins + Strafe × größter Verlust (Gedanke wie beim Ziel), je
    Jahrgang gemittelt. Ergebnis je Jahrgang: besser / schlechter / gleich (Unterschied < 0,01 %-Punkt)."""
    if not alt or not neu or list(alt["stichtage"]) != list(neu["stichtage"]):
        return None
    n = len(alt["ueber"])
    laenge = max(1, int(laenge))
    grenzen = list(range(0, n, laenge)) + [n]
    if len(grenzen) > 2 and (grenzen[-1] - grenzen[-2]) * 2 < laenge:
        grenzen.pop(-2)
    wa = alt["ueber"] + strafe_absturz * alt["verlust"]
    wn = neu["ueber"] + strafe_absturz * neu["verlust"]
    bloecke = []
    for a, b in zip(grenzen[:-1], grenzen[1:]):
        va, vn = float(np.mean(wa[a:b])), float(np.mean(wn[a:b]))
        erg = "gleich" if abs(vn - va) < 1e-4 else ("besser" if vn > va else "schlechter")
        bloecke.append({"von": alt["stichtage"][a], "bis": alt["stichtage"][b - 1], "alt": round(va, 6),
                        "neu": round(vn, 6), "ergebnis": erg})
    zahl = {k: sum(1 for x in bloecke if x["ergebnis"] == k) for k in ("besser", "schlechter", "gleich")}
    return dict(zahl, anzahl=len(bloecke), noetig=len(bloecke) // 2 + 1, bloecke=bloecke)


def pruefung_eines_tests(alt_r, neu_r, alt_m, neu_m, e, laenge, idx=None, seed=2026):
    """Alles, was die Rausch-Schwelle für EINEN Test braucht: Rauschen, nötige Verbesserung
    (= max(schwelle_ziel, rauschen_faktor × Rauschen)), Jahrgänge."""
    strafe, mindest, faktor = float(e["strafe_absturz"]), float(e["schwelle_ziel"]), float(e["rauschen_faktor"])
    se = rauschen(alt_r, neu_r, strafe, laenge, int(e["rauschen_ziehungen"]), seed, idx)
    noetig = max(mindest, faktor * se) if se is not None else mindest
    out = {"rauschen": None if se is None else round(se, 4), "noetig": round(noetig, 4),
           "faktor": faktor, "mindest": mindest, "mehrheit": bool(e["mehrheit_jahre"]),
           "jahrgaenge": jahrgaenge(alt_r, neu_r, strafe, laenge)}
    if alt_m and neu_m:
        out["verbesserung"] = round(neu_m["ziel"] - alt_m["ziel"], 4)
    return out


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


def entscheiden(basis, kandidat, schwelle=0.05, toleranz_absturz=0.01, pruefung=None):
    """Abnahme-Regel. basis/kandidat: {"training": messen(...), "bestaetigung": messen(...)}.
    pruefung (optional): {"training": pruefung_eines_tests(...), "bestaetigung": ...} – dann gilt je Test
    die Rausch-Schwelle `noetig` (= max(schwelle, Faktor × Rauschen)) statt der festen `schwelle`, und
    (wenn eingeschaltet) die Variante muss in der Mehrheit der Jahrgänge besser sein.
    Rückgabe (angenommen, gruende). Angenommen nur, wenn der Kandidat in BEIDEN Tests beim Ziel um
    mindestens die Schwelle besser ist und in keinem Test mehr Verlust-Risiko bringt (risiko_pruefen).
    gruende: Liste von {"test", "art" (fehlt|schwelle|mehrheit|absturz|verlust_mittel), "text"}."""
    gruende = []
    for teil in ("training", "bestaetigung"):
        b, k = basis.get(teil), kandidat.get(teil)
        if not b or not k:
            gruende.append({"test": teil, "art": "fehlt", "text": f"{TEST_NAME[teil]}: nicht rechenbar"})
            continue
        plus = k["ziel"] - b["ziel"]
        pr = (pruefung or {}).get(teil)
        noetig = max(schwelle, float(pr["noetig"])) if pr else schwelle
        if plus < noetig - 1e-9:
            if pr and pr.get("rauschen") is not None and noetig > schwelle + 1e-9:
                text = (f"{TEST_NAME[teil]}: Verbesserung {dz(plus, plus=True)} – nötig wären {dz(noetig, plus=True)}, weil die "
                        f"Ziel-Punkte hier schon durch Zufall um etwa ±{dz(pr['rauschen'])} schwanken "
                        f"(verlangt: {dz(pr['faktor'], 1)} × Zufalls-Schwankung)")
            else:
                text = f"{TEST_NAME[teil]}: Verbesserung {dz(plus, plus=True)} – kleiner als die Schwelle {dz(noetig, plus=True)}"
            gruende.append({"test": teil, "art": "schwelle", "text": text})
        j = pr.get("jahrgaenge") if pr else None
        if pr and pr.get("mehrheit") and j and j["besser"] < j["noetig"]:
            gruende.append({"test": teil, "art": "mehrheit",
                            "text": f"{TEST_NAME[teil]}: nur in {j['besser']} von {j['anzahl']} Jahrgängen besser "
                                    f"({j['gleich']} gleich, {j['schlechter']} schlechter) – verlangt ist die Mehrheit "
                                    f"(mindestens {j['noetig']})"})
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


def satz(angenommen, gruende, alt, bester, basis_m, best_m, pruefung=None):
    """Ein Satz in Alltags-Deutsch für den Bericht."""
    if bester == alt:
        return ("Nichts geändert, weil keine Variante im Training besser war als die heutigen Regeln "
                "(ohne mehr Verlust-Risiko).")
    ae = aenderungen(alt, bester)
    liste = ", ".join(f"{PARAMETER[k][1]} {wert_text(k, v['alt'])} → {wert_text(k, v['neu'])}" for k, v in ae.items())
    if angenommen:
        return (f"Neue Regel übernommen, weil sie im Training (Ziel {dz(basis_m['training']['ziel'])} → "
                f"{dz(best_m['training']['ziel'])}) UND im zweiten Test (Bestätigung {dz(basis_m['bestaetigung']['ziel'])} → "
                f"{dz(best_m['bestaetigung']['ziel'])}) klar besser war"
                f"{' – deutlich mehr als die Zufalls-Schwankung und in den meisten Jahrgängen' if pruefung else ''}"
                f", ohne mehr Verlust-Risiko: {liste}.")
    if any(g["test"] == "training" for g in gruende):
        return f"Nichts geändert, weil selbst die beste Variante ({liste}) schon im Training nicht klar genug besser war."
    arten = {g["art"] for g in gruende}
    if arten & {"absturz", "verlust_mittel"} and not arten & {"schwelle", "mehrheit"}:
        return (f"Nichts geändert, weil die beste Variante im Training ({liste}) im zweiten Test größere Verluste brachte – "
                f"das passt nicht zum Profil „mittel“.")
    pr = (pruefung or {}).get("bestaetigung") or {}
    j = pr.get("jahrgaenge")
    if "mehrheit" in arten and j:
        zusatz = (" Sie wählte dort fast immer dieselben Anlagen wie die heutigen Regeln – damit lässt sich nichts beweisen."
                  if j["gleich"] >= j["noetig"] else "")
        return (f"Nichts geändert: Die beste Variante im Training ({liste}) war im zweiten Test nur in {j['besser']} von "
                f"{j['anzahl']} Jahrgängen besser (Ziel {dz(basis_m['bestaetigung']['ziel'])} → "
                f"{dz(best_m['bestaetigung']['ziel'])}). Eine neue Regel muss in der Mehrheit der Jahre gewinnen, sonst kann "
                f"es Zufall sein.{zusatz}")
    if "schwelle" in arten and pr.get("rauschen") is not None and pr["noetig"] > pr["mindest"] + 1e-9:
        return (f"Nichts geändert, weil die Verbesserung im zweiten Test zu klein war: Die beste Variante im Training "
                f"({liste}) kam in der Bestätigung auf Ziel {dz(basis_m['bestaetigung']['ziel'])} → "
                f"{dz(best_m['bestaetigung']['ziel'])}. Die Ziel-Punkte schwanken dort schon durch Zufall um etwa "
                f"±{dz(pr['rauschen'])}; verlangt sind mindestens {dz(pr['noetig'], plus=True)} – vermutlich nur Zufall.")
    return (f"Nichts geändert, weil die Verbesserung im zweiten Test nicht hielt: Die beste Variante im Training "
            f"({liste}) war in der Bestätigung nicht klar besser "
            f"(Ziel {dz(basis_m['bestaetigung']['ziel'])} → {dz(best_m['bestaetigung']['ziel'])}) – vermutlich nur Zufall.")


def regel_beschreibung(e, laenge):
    """Die geltende Abnahme-Regel – steht in jedem Historien-Eintrag."""
    return {"schwelle_ziel": float(e["schwelle_ziel"]), "toleranz_absturz": float(e["toleranz_absturz"]),
            "strafe_absturz": float(e["strafe_absturz"]),
            "ziel": "Sharpe der 12-Monats-Ergebnisse (über dem sicheren Zins) + Strafe × schlimmster Absturz",
            "risiko": "schlimmster Absturz und Ø größter Verlust je Zeitraum dürfen nicht um mehr als die Toleranz wachsen",
            "rauschen_faktor": float(e["rauschen_faktor"]), "rauschen_blocklaenge": laenge,
            "rauschen_ziehungen": int(e["rauschen_ziehungen"]), "mehrheit_jahre": bool(e["mehrheit_jahre"]),
            "rauschen": "nötige Verbesserung je Test = max(schwelle_ziel, rauschen_faktor × Standardfehler der Differenz "
                        "neu − alt aus gepaartem Kreis-Block-Bootstrap über die Zeiträume); dazu Mehrheit der Jahrgänge"}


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
        ergebnisse.append({"param": param, "metrik": m, "abstand": [p["stichtag"] for p in ab],
                           "reihe": {"training": reihe(tr), "bestaetigung": reihe(be)}})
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
    # Rausch-Schwelle: dieselben Bootstrap-Ziehungen für alle Varianten (fester Zufalls-Start -> immer gleich).
    laenge, seed = blocklaenge(e, profil), int(e["zufallszahl_start"])
    idx = {teil: ziehungen_indizes(len(basis["reihe"][teil]["ueber"]), laenge, int(e["rauschen_ziehungen"]), [seed, nr])
           for nr, teil in enumerate(("training", "bestaetigung"), start=1)}

    def pruefung(x, teil):
        return pruefung_eines_tests(basis["reihe"][teil], x["reihe"][teil], basis["metrik"][teil], x["metrik"][teil],
                                    e, laenge, idx[teil])
    tr_pruefung = {id(x): pruefung(x, "training") for x in im_rahmen if x is not basis}

    def im_training_klar_besser(x):
        _, gr = entscheiden({"training": basis["metrik"]["training"]}, {"training": x["metrik"]["training"]},
                            schwelle, tol, {"training": tr_pruefung[id(x)]})
        return not any(g["test"] == "training" for g in gr)
    n_besser = sum(1 for x in im_rahmen if x is not basis and im_training_klar_besser(x))
    n_riskanter = len(rechenbar) - len(im_rahmen)
    pruef = None
    if bester is basis:
        angenommen = False
        gruende = [{"test": "training", "art": "keine", "text": "Keine Variante war im Training besser als die heutigen Regeln"}]
    else:
        # Die Bestätigung wird genau hier – einmal, nur für die ausgewählte Variante – angeschaut.
        pruef = {"training": tr_pruefung[id(bester)], "bestaetigung": pruefung(bester, "bestaetigung")}
        angenommen, gruende = entscheiden(basis["metrik"], bester["metrik"], schwelle, tol, pruef)
    neu_param = bester["param"] if angenommen else alt
    neues_profil = profil_mit(profil, neu_param)
    assert geschuetztes_gleich(profil, neues_profil), "Sicherheits-Grenzen dürfen nicht verändert werden"
    jetzt = dt.datetime.now()
    tr0, be0 = basis["metrik"]["training"], basis["metrik"]["bestaetigung"]
    erg = {
        "version": VERSION, "datum": str(heute), "zeit": jetzt.strftime("%H:%M"),
        "entscheidung": "uebernommen" if angenommen else "behalten",
        "grund": satz(angenommen, gruende, alt, bester["param"], basis["metrik"], bester["metrik"], pruef),
        "pruefpunkte": gruende,
        "alt": alt, "neu": neu_param, "bester_kandidat": bester["param"],
        "aenderungen_bester": aenderungen(alt, bester["param"]),
        "training": {"von": tr0["von"], "bis": tr0["bis"], "anzahl": tr0["anzahl"],
                     "alt": tr0, "kandidat": bester["metrik"]["training"], "rausch_pruefung": (pruef or {}).get("training")},
        "bestaetigung": {"von": be0["von"], "bis": be0["bis"], "anzahl": be0["anzahl"],
                         "alt": be0, "kandidat": bester["metrik"]["bestaetigung"],
                         "rausch_pruefung": (pruef or {}).get("bestaetigung")},
        "schwelle_rauschen": {t: p["noetig"] for t, p in pruef.items()} if pruef else None,
        "sicherheitsabstand": basis["abstand"],
        "regel": regel_beschreibung(e, laenge),
        "kandidaten": len(liste), "rechenbar": len(rechenbar), "im_training_klar_besser": n_besser,
        "im_training_riskanter": n_riskanter,
        "top5_training": [{"param": x["param"], "training_ziel": x["metrik"]["training"]["ziel"],
                           "bestaetigung_ziel": x["metrik"]["bestaetigung"]["ziel"],
                           "training_noetig": tr_pruefung[id(x)]["noetig"] if id(x) in tr_pruefung else None}
                          for x in rangliste[:5]],
        "profil_hash_alt": tagebuch.profil_hash(profil), "profil_hash_neu": tagebuch.profil_hash(neues_profil),
        "dauer_sek": round(time.time() - t0, 1),
    }
    return erg, neues_profil


# ---------------------------------------------------------------- Nachprüfen / Zurücknehmen

def nachpruefen(kurse, uni, profil, basis_param, kand_param, heute):
    """Prüft EINE frühere Änderung (basis_param -> kand_param) mit der heute geltenden Abnahme-Regel – genau wie
    eine Lern-Runde (gleiche Zeiträume, gleiche Bootstrap-Ziehungen), nur ohne Suche nach anderen Varianten.
    Rückgabe: {"angenommen", "pruefpunkte", "training", "bestaetigung", "sicherheitsabstand", "regel", "schwelle_rauschen"}.
    In training/bestaetigung ist "alt" = basis_param, "kandidat" = kand_param."""
    e = einstellungen(profil)
    kz_speicher, res = {}, {}
    for name, param in (("basis", basis_param), ("kand", kand_param)):
        perioden = backtest.perioden_rechnen(kurse, uni, profil_mit(profil, param), heute, kz_speicher, strategien=["risikowerk"])
        tr, be, ab = aufteilen(perioden, float(e["anteil_bestaetigung"]))
        res[name] = {"metrik": {"training": messen(tr, e["strafe_absturz"]), "bestaetigung": messen(be, e["strafe_absturz"])},
                     "reihe": {"training": reihe(tr), "bestaetigung": reihe(be)}, "abstand": [p["stichtag"] for p in ab]}
    b, k = res["basis"], res["kand"]
    if not all(b["metrik"].values()) or not all(k["metrik"].values()):
        raise RuntimeError("Zu wenige Test-Zeiträume – Nachprüfung nicht möglich.")
    laenge, seed = blocklaenge(e, profil), int(e["zufallszahl_start"])
    pruef = {}
    for nr, teil in enumerate(("training", "bestaetigung"), start=1):
        idx = ziehungen_indizes(len(b["reihe"][teil]["ueber"]), laenge, int(e["rauschen_ziehungen"]), [seed, nr])
        pruef[teil] = pruefung_eines_tests(b["reihe"][teil], k["reihe"][teil], b["metrik"][teil], k["metrik"][teil],
                                           e, laenge, idx)
    angenommen, gruende = entscheiden(b["metrik"], k["metrik"], float(e["schwelle_ziel"]), float(e["toleranz_absturz"]), pruef)
    out = {"angenommen": angenommen, "pruefpunkte": gruende, "sicherheitsabstand": b["abstand"],
           "regel": regel_beschreibung(e, laenge), "schwelle_rauschen": {t: p["noetig"] for t, p in pruef.items()}}
    for teil in ("training", "bestaetigung"):
        m0 = b["metrik"][teil]
        out[teil] = {"von": m0["von"], "bis": m0["bis"], "anzahl": m0["anzahl"], "alt": m0, "kandidat": k["metrik"][teil],
                     "rausch_pruefung": pruef[teil]}
    return out


def grund_zuruecknahme(eintrag_alt, nachpruefung):
    """Ein verständlicher Satz, warum eine frühere Änderung zurückgenommen wird – mit den Zahlen der Nachprüfung."""
    ae = aenderungen(eintrag_alt["alt"], eintrag_alt["neu"])
    liste = ", ".join(f"{PARAMETER[k][1]} {wert_text(k, v['alt'])} → {wert_text(k, v['neu'])}" for k, v in ae.items())
    wann = f"vom {dt.date.fromisoformat(eintrag_alt['datum']):%d.%m.%Y}" + (f", {eintrag_alt['zeit']} Uhr" if eintrag_alt.get("zeit") else "")
    teile = []
    for teil, name in (("training", "im Training"), ("bestaetigung", "im zweiten Test (Bestätigung)")):
        if not any(g.get("test") == teil for g in nachpruefung["pruefpunkte"]):
            continue
        pr = nachpruefung[teil]["rausch_pruefung"]
        j = pr.get("jahrgaenge") or {}
        satz_teil = (f"{name} war sie nur {dz(pr['verbesserung'], plus=True)} Ziel-Punkte besser – nötig wären "
                     f"{dz(pr['noetig'], plus=True)}, weil die Ziel-Punkte dort schon durch Zufall um etwa ±{dz(pr['rauschen'])} schwanken")
        if j:
            satz_teil += f" – und nur in {j['besser']} von {j['anzahl']} Jahrgängen besser"
            if j.get("gleich", 0) >= j.get("noetig", 99):
                satz_teil += " (sie wählte dort fast immer dieselben Anlagen wie vorher)"
        teile.append(satz_teil)
    warum = "; ".join(teile) if teile else "sie besteht die strengere Prüfung nicht"
    return (f"Änderung zurückgenommen: Die Übernahme {wann} ({liste}) hält der strengeren Prüfung nicht stand. "
            f"{warum[0].upper() + warum[1:]}. Darum gelten wieder die Einstellungen von vorher.")


def zuruecknehmen(eintrag_alt, grund, nachpruefung=None, profil=None, jetzt=None):
    """Baut den Historien-Eintrag „zurueckgenommen“ für eine frühere Übernahme und (wenn profil gegeben) das
    Profil mit den Stellschrauben von VOR dieser Übernahme. Schreibt keine Dateien (das macht main_zuruecknehmen).
    Prüft: der alte Eintrag war eine Übernahme, und das Profil hat heute genau deren neue Werte (sonst ValueError).
    Rückgabe: (eintrag, neues_profil oder None)."""
    if eintrag_alt.get("entscheidung") != "uebernommen":
        raise ValueError("Zurücknehmen geht nur für eine Lern-Runde mit Entscheidung 'uebernommen'.")
    weg, zurueck = dict(eintrag_alt["neu"]), dict(eintrag_alt["alt"])
    neues_profil = None
    if profil is not None:
        if parameter_lesen(profil) != weg:
            raise ValueError("profil.json hat nicht mehr die Werte dieser Übernahme – nichts zurückgenommen.")
        neues_profil = profil_mit(profil, zurueck)
        assert geschuetztes_gleich(profil, neues_profil), "Sicherheits-Grenzen dürfen nicht verändert werden"
    jetzt = jetzt or dt.datetime.now()
    np_ = nachpruefung or {}
    eintrag = {
        "version": VERSION, "datum": jetzt.date().isoformat(), "zeit": jetzt.strftime("%H:%M"),
        "entscheidung": "zurueckgenommen", "grund": grund,
        "zurueckgenommen": {"datum": eintrag_alt["datum"], "zeit": eintrag_alt.get("zeit"),
                            "profil_hash": eintrag_alt.get("profil_hash_neu")},
        # alt = Werte, die bis eben galten; neu = wieder eingesetzte Werte (Stand vor der Übernahme)
        "alt": weg, "neu": zurueck, "bester_kandidat": zurueck, "aenderungen_bester": aenderungen(weg, zurueck),
        "pruefpunkte": np_.get("pruefpunkte", []), "kandidaten": 1, "rechenbar": 1 if np_ else 0,
        "im_training_klar_besser": 0, "im_training_riskanter": 0,
    }
    for f in ("training", "bestaetigung", "sicherheitsabstand", "regel", "schwelle_rauschen"):
        if f in np_:
            eintrag[f] = np_[f]
    eintrag["nachpruefung"] = {"angenommen": bool(np_.get("angenommen")) if np_ else None,
                               "hinweis": "training/bestaetigung: 'alt' = Stand vor der Übernahme (jetzt wieder gültig), "
                                          "'kandidat' = zurückgenommene Werte"}
    if profil is not None:
        eintrag["profil_hash_alt"] = tagebuch.profil_hash(profil)
        eintrag["profil_hash_neu"] = tagebuch.profil_hash(neues_profil)
    return eintrag, neues_profil


def main_zuruecknehmen(trocken=False):
    """python lernen.py --zuruecknehmen: letzte Übernahme mit der heutigen Regel nachprüfen; hält sie nicht,
    profil.json sichern, Stellschrauben auf den Stand davor setzen und einen Eintrag in die Historie schreiben."""
    print("[Lern-Abteilung] Prüfe die letzte Übernahme mit der heutigen Regel nach …")
    historie = historie_lesen()
    letzte = next((h for h in reversed(historie) if h.get("entscheidung") in ("uebernommen", "zurueckgenommen")), None)
    if not letzte or letzte["entscheidung"] != "uebernommen":
        print("   Keine offene Übernahme – nichts zu tun.")
        return None
    profil, uni = daten.lade_profil(), daten.lade_universum()
    kurse, _ = daten.lade_kurse_eur(rueckblick_jahre=None)
    heute = np.datetime64(daten.heute(), "D")
    with risiko.zins_vorgeladen():
        np_ = nachpruefen(kurse, uni, profil, letzte["alt"], letzte["neu"], heute)
    for g in np_["pruefpunkte"]:
        print(f"   - {g['text']}")
    if np_["angenommen"]:
        print("   Die Übernahme besteht auch die heutige Regel – nichts zurückgenommen.")
        return None
    eintrag, neues_profil = zuruecknehmen(letzte, grund_zuruecknahme(letzte, np_), np_, profil)
    print(f"   {eintrag['grund']}")
    if trocken:
        print("   (Probelauf – nichts gespeichert)")
        return eintrag
    eintrag["sicherung"] = os.path.relpath(sichern(), daten.ORDNER).replace("\\", "/")
    profil_schreiben(neues_profil)
    historie_anhaengen(eintrag)
    print(f"   -> profil.json zurückgesetzt, alte Fassung gesichert: {eintrag['sicherung']}")
    print("   -> lernen/historie.jsonl")
    return eintrag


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
        wann = "heute" if tage == 0 else f"vor {tage} Tag{'en' if tage != 1 else ''}"
        print(f"[Lern-Abteilung] letzte Lern-Runde {wann} – nächste in "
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
    for name, t in (("Training", tr), ("Bestätigung", be)):
        pr = t.get("rausch_pruefung")
        if pr:
            j = pr.get("jahrgaenge") or {}
            print(f"   Rausch-Schwelle {name:<11} Verbesserung {pr.get('verbesserung', 0):+.3f}, nötig {pr['noetig']:+.3f} "
                  f"(Zufall ±{pr['rauschen'] if pr['rauschen'] is not None else 0:.3f} × {pr['faktor']:g}), "
                  f"Jahrgänge besser {j.get('besser', '?')}/{j.get('anzahl', '?')} (nötig {j.get('noetig', '?')})")
    for k, v in erg["aenderungen_bester"].items():
        print(f"     {PARAMETER[k][1]:<32} {wert_text(k, v['alt']):>10} -> {wert_text(k, v['neu'])}")
    print(f"   ENTSCHEIDUNG: {'ÜBERNOMMEN' if erg['entscheidung'] == 'uebernommen' else 'NICHTS GEÄNDERT'}")
    print(f"   {erg['grund']}")


if __name__ == "__main__":
    if "--zuruecknehmen" in sys.argv:
        main_zuruecknehmen(trocken="--trocken" in sys.argv)
    else:
        main(trocken="--trocken" in sys.argv)
