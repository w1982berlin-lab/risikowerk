"""Schritt 6: Prüf-Abteilung („Zeitmaschine“) – hätten die Empfehlungen früher funktioniert?

An vielen Stichtagen der Vergangenheit (jedes Quartal ab 2018) wird die komplette Auswahl
gerechnet – mit GENAU denselben Funktionen wie im normalen Lauf (risiko.berechne,
bewertung.bewerte, empfehlung.paket_waehlen), aber nur mit Kursen bis zu diesem Tag.
Die 3 Empfehlungen werden dann 12 Monate gehalten (ohne Umschichten) und verglichen mit:
  - MSCI World allein,
  - gleichgewichteter Mischung aller Klassen (jede Klasse gleich viel, darin alle Anlagen gleich),
  - 60/40 (60 % MSCI World, 40 % Euro-Staatsanleihen).
Für die Vergangenheit gibt es keine Nachrichten: die Recherche-Stimmung zählt als neutral (0).

Das Ergebnis (ausgabe/pruefung.json) wird nur neu gerechnet, wenn sich Kurse, Zins,
profil.json, universum.json oder die Rechen-Programme geändert haben.
"""

import hashlib
import inspect
import json
import os
import sys
import time

import numpy as np

import bewertung
import daten
import empfehlung
import risiko

VERSION = 1
DATEI = os.path.join(daten.AUSGABE, "pruefung.json")
STRATEGIEN = {
    "risikowerk": "RisikoWerk (3 Empfehlungen)",
    "welt": "MSCI World allein",
    "mischung": "Gleich-Mischung aller Klassen",
    "sechzig_vierzig": "60/40 Welt-Aktien / Euro-Anleihen",
}
VERGLEICHE = ["welt", "mischung", "sechzig_vierzig"]
TOLERANZ_TAGE = 10      # so alt darf der letzte Kurs vor Kauf/Verkauf höchstens sein

HINWEISE = [
    "Vergangenheit ist keine Garantie: Was früher funktioniert hat, kann in Zukunft anders laufen.",
    "Keine Nachrichten in der Zeitmaschine: Für frühere Stichtage gibt es keine Recherche – die Stimmung "
    "zählt dort immer als neutral (0). Im echten Lauf zählt sie mit 10 % zum Score.",
    "Heute ausgesuchte Anlagen (Survivorship): Die Anlagen-Liste wurde heute zusammengestellt – mit dem "
    "Wissen, dass es diese Fonds und Coins noch gibt und z. B. Bitcoin groß geworden ist. Das macht den "
    "Test eher zu freundlich.",
    "Kauf zum letzten Kurs am Stichtag, 12 Monate halten, ohne Umschichten. Gebühren, Steuern und "
    "Wechselkosten sind nicht eingerechnet.",
    "Die Test-Zeiträume überlappen sich (Start jedes Quartal, Dauer 12 Monate) – sie sind nicht "
    "unabhängig voneinander. Die Ketten-Kurve nutzt deshalb nur einen Zeitraum pro Jahr.",
    "Wer am Stichtag noch keine 3 Jahre Kurse hatte (z. B. Solana vor Mitte 2023), konnte nicht gewählt werden "
    "– genau wie im echten Lauf.",
    "Nur in der EU kaufbare Anlagen (Kaufbarkeits-Regel): US-Fonds ohne Basisinformationsblatt werden auch in der "
    "Vergangenheit nie gewählt und zählen nicht zur Gleich-Mischung. Anleihen werden hier nur nach ihrem vergangenen "
    "Ertrag beurteilt – die heutige Rendite bis Fälligkeit kannte man damals nicht.",
]


# ---------------------------------------------------------------- Zeit-Hilfen

def monat_plus(tag, monate):
    """Gleicher Tag, `monate` Monate später (bzw. früher); bei kürzeren Monaten der letzte Tag."""
    tag = np.datetime64(tag, "D")
    monat = tag.astype("datetime64[M]")
    versatz = tag - monat.astype("datetime64[D]")
    ziel = monat + np.timedelta64(int(monate), "M")
    letzter = (ziel + np.timedelta64(1, "M")).astype("datetime64[D]") - np.timedelta64(1, "D")
    return min(ziel.astype("datetime64[D]") + versatz, letzter)


def stichtage(erster, bis, abstand_monate=3):
    """Monatsanfänge ab `erster` (auf den Monatsanfang gerundet) im Abstand von
    `abstand_monate`, solange sie nicht nach `bis` liegen."""
    s = np.datetime64(erster, "M")
    bis = np.datetime64(bis, "D")
    out = []
    while s.astype("datetime64[D]") <= bis:
        out.append(s.astype("datetime64[D]"))
        s = s + np.timedelta64(int(abstand_monate), "M")
    return out


# ---------------------------------------------------------------- Auswahl am Stichtag

def kurse_am(kurse, stichtag, jahre=daten.RUECKBLICK_JAHRE):
    """Nur Kurse bis zum Stichtag – danach dasselbe Fenster wie im normalen Lauf
    (letzte `jahre` Jahre vor dem letzten bekannten Kurs, wie daten.lade_kurse_eur)."""
    out = {}
    stichtag = np.datetime64(stichtag, "D")
    for t, k in kurse.items():
        m = k["tage"] <= stichtag
        tage, preise = k["tage"][m], k["preise"][m]
        if "fx_tag" in k:
            # Dollar-Anlagen: Abend-Wechselkurse, die erst NACH dem Stichtag feststehen (Fr -> Mo früh),
            # durch den damals bekannten Kurs ersetzen – sonst kennt die Auswahl einen späteren Kurs.
            spaet = k["fx_tag"][m] > stichtag
            if spaet.any():
                preise = np.where(spaet, k["preise_fx_roh"][m], preise)
        if not len(tage):
            continue
        tage, preise = daten.kuerzen(tage, preise, tage[-1], jahre)
        out[t] = {"tage": tage, "preise": preise, "waehrung_original": k["waehrung_original"]}
    return out


def kennzahlen_am(kurse, uni, stichtag, jahre=daten.RUECKBLICK_JAHRE):
    """Kennzahlen und Korrelationen am Stichtag – nur mit Kursen bis dahin.
    Hängt nicht von den Score-Gewichten ab; die Lern-Abteilung rechnet sie darum
    nur einmal je Stichtag und probiert dann viele Gewichte damit aus."""
    return risiko.berechne(kurse_am(kurse, stichtag, jahre), uni)


def auswahl_am(kurse, uni, profil, stichtag, jahre=daten.RUECKBLICK_JAHRE, kz=None):
    """Die 3 Empfehlungen, die RisikoWerk am Stichtag gegeben hätte – nur mit Daten bis dahin.
    Recherche-Stimmung = 0 (für die Vergangenheit gibt es keine Nachrichten).
    kz: schon gerechnete Kennzahlen am Stichtag (kennzahlen_am) – spart Zeit bei vielen Versuchen."""
    if kz is None:
        kz = kennzahlen_am(kurse, uni, stichtag, jahre)
    recherche = {kl: bewertung.leere_recherche(kl) for kl in bewertung.KLASSEN}
    anlagen, rangliste = bewertung.bewerte(kz, profil, recherche)
    bw = {"anlagen": anlagen, "rangliste": rangliste}
    erg = {"stichtag": str(stichtag), "geeignet": list(rangliste),
           "empfehlbar": [t for t in rangliste if not anlagen[t].get("nur_vergleich")],   # Kaufbarkeits-Regel
           "picks": [], "fehler": None,
           "hinweise": [], "klassen": {t: anlagen[t]["klasse"] for t in rangliste}}
    try:
        gewaehlt, w, final, _, _, hinweise = empfehlung.paket_waehlen(bw, kz, profil)
    except SystemExit as e:
        erg["fehler"] = str(e)
        return erg
    erg["hinweise"] = hinweise
    erg["picks"] = [{"ticker": t, "name": kz["anlagen"][t]["name"], "klasse": kz["anlagen"][t]["klasse"],
                     "anteil": int(w[i]), "score": final[t]["score"]} for i, t in enumerate(gewaehlt)]
    return erg


# ---------------------------------------------------------------- Halten und messen

def halten(kurse, gewichte, start, ende, toleranz_tage=TOLERANZ_TAGE):
    """Kauf am Stichtag (letzter Kurs am oder vor `start`), halten bis `ende`, ohne Umschichten.
    gewichte: dict ticker -> Anteil (wird auf 1 normiert).
    Rückgabe: {"rendite", "max_verlust", "tage", "wert"} – wert startet bei 1,0 – oder None,
    wenn für eine Anlage Kurse fehlen."""
    start, ende = np.datetime64(start, "D"), np.datetime64(ende, "D")
    tol = np.timedelta64(int(toleranz_tage), "D")
    ticker = [t for t, g in gewichte.items() if g > 0]
    if not ticker:
        return None
    w = np.array([gewichte[t] for t in ticker], dtype=float)
    w = w / w.sum()
    einstieg, stuecke = [], []
    for t in ticker:
        k = kurse.get(t)
        if k is None or not len(k["tage"]):
            return None
        tg = k["tage"]
        i0 = int(np.searchsorted(tg, start, side="right")) - 1
        if i0 < 0 or start - tg[i0] > tol or tg[-1] < ende - tol:
            return None
        einstieg.append(float(k["preise"][i0]))
        stuecke.append(tg[(tg > start) & (tg <= ende)])
    tage = np.unique(np.concatenate(stuecke))
    spalten = [daten.kurs_am(kurse[t]["tage"], kurse[t]["preise"], tage) / einstieg[i]
               for i, t in enumerate(ticker)]
    wert = np.r_[1.0, np.column_stack(spalten) @ w] if len(tage) else np.array([1.0])
    tage = np.r_[np.array([start]), tage]
    hoch = np.maximum.accumulate(wert)
    return {"rendite": float(wert[-1] - 1), "max_verlust": float((wert / hoch - 1).min()),
            "tage": tage, "wert": wert}


def vergleichs_gewichte(auswahl, einst, kurse, uni):
    """Gewichte der drei Vergleiche am Stichtag."""
    welt = einst.get("vergleich_welt", "IWDA.AS")
    if welt not in kurse:
        welt = uni.get("benchmark", "URTH")
    anl = einst.get("vergleich_anleihen", "EUNH.DE")
    a = float(einst.get("anteil_aktien_60_40", 60)) / 100
    klassen = {}
    # Gleich-Mischung nur aus Anlagen, die ein Anleger in der EU auch kaufen kann (Kaufbarkeits-Regel)
    for t in auswahl.get("empfehlbar", auswahl["geeignet"]):
        klassen.setdefault(auswahl["klassen"][t], []).append(t)
    mischung = {}
    for kl, liste in klassen.items():
        for t in liste:
            mischung[t] = 1.0 / len(klassen) / len(liste)
    return {"welt": {welt: 1.0}, "mischung": mischung, "sechzig_vierzig": {welt: a, anl: 1 - a}}


# ---------------------------------------------------------------- Auswertung

def zusammenfassung(perioden):
    """Durchschnitt, schlechtester Zeitraum, Trefferquoten – nur über Zeiträume,
    in denen alle Strategien gerechnet werden konnten."""
    gueltig = [p for p in perioden if p["gueltig"]]
    out = {"anzahl": len(gueltig), "strategien": {}, "trefferquote": {}}
    if not gueltig:
        return out
    for s in STRATEGIEN:
        r = np.array([p["rendite"][s] for p in gueltig])
        dd = np.array([p["max_verlust"][s] for p in gueltig])
        i_min, i_max = int(np.argmin(r)), int(np.argmax(r))
        out["strategien"][s] = {
            "mittel": float(r.mean()), "median": float(np.median(r)), "streuung": float(r.std(ddof=1)) if len(r) > 1 else 0.0,
            "schlechtester": float(r[i_min]), "schlechtester_stichtag": gueltig[i_min]["stichtag"],
            "bester": float(r[i_max]), "bester_stichtag": gueltig[i_max]["stichtag"],
            "anteil_plus": float(np.mean(r > 0)),
            "max_verlust_mittel": float(dd.mean()), "max_verlust_schlimmster": float(dd.min()),
        }
    rw = np.array([p["rendite"]["risikowerk"] for p in gueltig])
    for v in VERGLEICHE:
        rv = np.array([p["rendite"][v] for p in gueltig])
        besser = int(np.sum(rw > rv))
        out["trefferquote"][v] = {"besser": besser, "von": len(gueltig), "quote": besser / len(gueltig),
                                  "mittlerer_vorsprung": float(np.mean(rw - rv))}
    alle = int(sum(all(p["rendite"]["risikowerk"] > p["rendite"][v] for v in VERGLEICHE) for p in gueltig))
    out["besser_als_alle"] = {"besser": alle, "von": len(gueltig)}
    return out


def kette(perioden, schritt):
    """Ketten-Kurve: nicht überlappende Zeiträume (jeder `schritt`-te Stichtag) hintereinander.
    Startwert 100. Bricht beim ersten ungültigen Zeitraum ab."""
    auswahl = []
    for p in perioden[::schritt]:
        if not p["gueltig"]:
            break
        auswahl.append(p)
    if not auswahl:
        return None
    kurven = {}
    for s in STRATEGIEN:
        tage, wert, stand = [], [], 100.0
        for nr, p in enumerate(auswahl):
            t, w = p["_pfad"][s]
            if nr:
                t, w = t[1:], w[1:]          # Startpunkt = Endpunkt des vorigen Zeitraums
            tage.append(t)
            wert.append(stand * w)
            stand = float(stand * p["_pfad"][s][1][-1])
        kurven[s] = (np.concatenate(tage), np.concatenate(wert))
    return {"stichtage": [p["stichtag"] for p in auswahl], "ende": auswahl[-1]["ende"], "kurven": kurven}


def wochenpunkte(tage, wert):
    """Für das Diagramm: erster Punkt + letzter Punkt jeder Woche."""
    s = risiko.periode_schluessel(tage, "W")
    letzte = np.r_[s[1:] != s[:-1], True]
    letzte[0] = True
    return [str(d) for d in tage[letzte]], [round(float(v), 3) for v in wert[letzte]]


def stichtag_liste(kurse, profil, heute):
    """Alle Stichtage, deren Haltezeit schon vorbei ist (bis heute und bis zum Ende der Vergleichs-Kurse)."""
    einst = profil.get("pruefung") or {}
    halte = int(einst.get("halte_monate", 12))
    abstand = int(einst.get("abstand_monate", 3))
    welt = einst.get("vergleich_welt", "IWDA.AS")
    anl = einst.get("vergleich_anleihen", "EUNH.DE")
    ende_daten = min(kurse[t]["tage"][-1] for t in (welt, anl) if t in kurse) if (welt in kurse or anl in kurse) \
        else max(k["tage"][-1] for k in kurse.values())
    letzter = min(monat_plus(heute, -halte), monat_plus(ende_daten, -halte))
    return stichtage(einst.get("erster_stichtag", "2018-01-01"), letzter, abstand)


def perioden_rechnen(kurse, uni, profil, heute, kz_speicher=None, strategien=None):
    """Für jeden Stichtag: Auswahl mit Daten bis dahin, dann halten und messen.
    kz_speicher: dict Stichtag -> Kennzahlen (wird gefüllt/wiederverwendet, z. B. von lernen.py).
    strategien: nur diese Strategien messen (Standard: alle); fehlende zählen als ungültig.
    Rückgabe: Liste der Zeiträume (mit '_pfad' für Kurven)."""
    einst = profil.get("pruefung") or {}
    halte = int(einst.get("halte_monate", 12))
    strategien = list(strategien or STRATEGIEN)
    perioden = []
    for s in stichtag_liste(kurse, profil, heute):
        ende = monat_plus(s, halte)
        kz = None
        if kz_speicher is not None:
            kz = kz_speicher.get(str(s))
            if kz is None:
                kz = kz_speicher[str(s)] = kennzahlen_am(kurse, uni, s)
        a = auswahl_am(kurse, uni, profil, s, kz=kz)
        gew = vergleichs_gewichte(a, einst, kurse, uni)
        if a["picks"]:
            gew["risikowerk"] = {p["ticker"]: p["anteil"] for p in a["picks"]}
        p = {"stichtag": str(s), "ende": str(ende), "picks": a["picks"], "fehler": a["fehler"],
             "anzahl_geeignet": len(a["geeignet"]), "klassen_mischung": len(set(a["klassen"].values())),
             "rendite": {}, "max_verlust": {}, "_pfad": {}}
        for strat in strategien:
            h = halten(kurse, gew[strat], s, ende) if strat in gew else None
            if h:
                p["rendite"][strat] = h["rendite"]
                p["max_verlust"][strat] = h["max_verlust"]
                p["_pfad"][strat] = (h["tage"], h["wert"])
        p["gueltig"] = len(p["rendite"]) == len(strategien)
        perioden.append(p)
    return perioden


def rechnen(kurse, uni, profil, heute):
    """Komplette Prüfung. kurse: alle Kurse in EUR (ungekürzt, ab 2005)."""
    einst = profil.get("pruefung") or {}
    halte = int(einst.get("halte_monate", 12))
    abstand = int(einst.get("abstand_monate", 3))
    welt = einst.get("vergleich_welt", "IWDA.AS")
    anl = einst.get("vergleich_anleihen", "EUNH.DE")
    tage_liste = stichtag_liste(kurse, profil, heute)
    perioden = perioden_rechnen(kurse, uni, profil, heute)
    zus = zusammenfassung(perioden)
    k = kette(perioden, max(1, halte // abstand))
    kette_out = None
    if k:
        kette_out = {"stichtage": k["stichtage"], "ende": k["ende"], "kurven": {}, "kennzahlen": {}}
        for s, (t, w) in k["kurven"].items():
            kz = risiko.kennzahlen(t, w)
            kette_out["kennzahlen"][s] = {"rendite_pa": kz["rendite_pa"], "vola_pa": kz["vola_pa"],
                                          "max_drawdown": kz["max_drawdown"], "sharpe": kz["sharpe"],
                                          "endwert": float(w[-1]), "risikofrei": kz["risikofrei"]}
            x, y = wochenpunkte(t, w)
            kette_out["kurven"][s] = {"tage": x, "wert": y}
    for p in perioden:
        p.pop("_pfad")
        p["rendite"] = {s: round(v, 6) for s, v in p["rendite"].items()}
        p["max_verlust"] = {s: round(v, 6) for s, v in p["max_verlust"].items()}
    zins = risiko.lade_zinsreihe()
    return {"stand": daten.heute(), "version": VERSION,
            "einstellungen": {"erster_stichtag": str(tage_liste[0]) if tage_liste else None,
                              "letzter_stichtag": str(tage_liste[-1]) if tage_liste else None,
                              "abstand_monate": abstand, "halte_monate": halte,
                              "rueckblick_jahre": daten.RUECKBLICK_JAHRE, "vergleich_welt": welt,
                              "vergleich_anleihen": anl, "anteil_aktien_60_40": einst.get("anteil_aktien_60_40", 60),
                              "recherche_stimmung": 0, "sicherer_zins": zins[2] if zins else "Annahme 2 %",
                              "kurse_bis": str(max(k_["tage"][-1] for k_ in kurse.values()))},
            "strategien": STRATEGIEN, "vergleiche": VERGLEICHE, "hinweise": HINWEISE,
            "zusammenfassung": zus, "kette": kette_out, "perioden": perioden}


# ---------------------------------------------------------------- Herkunft der Einstellungen (nur Anzeige)

def wirksame_uebernahmen(historie):
    """Lern-Übernahmen, die heute noch gelten: jede „uebernommen“ kommt auf einen Stapel, jede
    „zurueckgenommen“ nimmt die genannte (sonst die letzte) wieder herunter."""
    stapel = []
    for h in historie or []:
        ent = h.get("entscheidung")
        if ent == "uebernommen":
            stapel.append(h)
        elif ent == "zurueckgenommen" and stapel:
            z = h.get("zurueckgenommen") or {}
            treffer = [i for i, u in enumerate(stapel) if z.get("datum") and u.get("datum") == z.get("datum")
                       and (z.get("zeit") is None or u.get("zeit") == z.get("zeit"))]
            stapel.pop(treffer[-1] if treffer else -1)
    return stapel


def lern_herkunft(profil, historie):
    """Stammen die heute gültigen Stellschrauben aus einer Lern-Übernahme, die nicht zurückgenommen wurde?
    Dann wurden sie auf (einem Teil) derselben Zeitmaschinen-Zeiträume ausgesucht – dort sieht das Ergebnis
    zu gut aus. Rückgabe None (kein Hinweis) oder ein dict mit den Zeiträumen und dem Hinweis-Satz.
    Ändert nichts an der Rechnung – nur für die Anzeige."""
    import lernen          # erst hier: lernen benutzt dieses Modul
    stapel = wirksame_uebernahmen(historie)
    if not stapel:
        return None
    letzte = stapel[-1]
    try:
        jetzt = lernen.parameter_lesen(profil)
    except (KeyError, TypeError):
        return None
    if letzte.get("neu") and jetzt != letzte["neu"]:
        return None        # profil.json wurde danach von Hand geändert -> nicht mehr die gelernten Werte
    teile = []
    for u in stapel:
        tr, be = u.get("training") or {}, u.get("bestaetigung") or {}
        if tr.get("von") and tr.get("bis"):
            teile.append(("training", tr["von"], tr["bis"]))
        if be.get("von") and be.get("bis"):
            teile.append(("bestaetigung", be["von"], be["bis"]))
    if not teile:
        return None
    bis = max(t[2] for t in teile)
    abstand = sorted({str(s) for u in stapel for s in (u.get("sicherheitsabstand") or [])})
    tag = f"{bis[8:10]}.{bis[5:7]}.{bis[:4]}"
    # Der letzte gelernte Zeitraum startet am `bis` und läuft noch halte_monate weiter: ehrlich (ohne jede
    # Überschneidung mit Gelerntem) sind erst Zeiträume, die NACH dessen Ende starten.
    halte = int((profil.get("pruefung") or {}).get("halte_monate", 12))
    ehrlich_ab = str(monat_plus(bis, halte))
    return {"datum": letzte.get("datum"), "zeit": letzte.get("zeit"), "gelernt_bis": bis, "ehrlich_ab": ehrlich_ab,
            "bereiche": [{"art": a, "von": v, "bis": b} for a, v, b in teile], "sicherheitsabstand": abstand,
            "satz": (f"Diese Einstellungen wurden auf den Zeiträumen bis {tag} gelernt – dort sieht das Ergebnis "
                     f"besser aus, als es in Wirklichkeit wäre. Ehrlich ist nur der Teil danach.")}


def lern_rolle(herkunft, stichtag):
    """Welche Rolle spielte dieser Stichtag beim Lernen? 'training', 'bestaetigung', 'abstand' oder None."""
    if not herkunft:
        return None
    s = str(stichtag)[:10]
    for art in ("training", "bestaetigung"):
        if any(b["art"] == art and b["von"] <= s <= b["bis"] for b in herkunft.get("bereiche", [])):
            return art
    if s in herkunft.get("sicherheitsabstand", []):
        return "abstand"
    return None


# ---------------------------------------------------------------- Zwischenspeicher

def schluessel(kurse, uni, profil, zins, heute):
    """Fingerabdruck aller Eingaben: Kurse, Zins, Profil, Universum, Rechen-Code, Datum der
    letzten möglichen Prüfung. Gleicher Fingerabdruck = gleiches Ergebnis."""
    h = hashlib.sha256()
    h.update(f"v{VERSION}|{monat_plus(heute, -int((profil.get('pruefung') or {}).get('halte_monate', 12)))}".encode())
    h.update(json.dumps(profil, sort_keys=True, ensure_ascii=False).encode("utf-8"))
    h.update(json.dumps(uni, sort_keys=True, ensure_ascii=False).encode("utf-8"))
    for t in sorted(kurse):
        h.update(t.encode())
        h.update(kurse[t]["tage"].astype("datetime64[D]").astype(np.int64).tobytes())
        h.update(np.asarray(kurse[t]["preise"], dtype=np.float64).tobytes())
    if zins:
        h.update(zins[2].encode("utf-8"))
        h.update(zins[0].astype("datetime64[D]").astype(np.int64).tobytes())
        h.update(np.asarray(zins[1], dtype=np.float64).tobytes())
    h.update(f"{daten.RUECKBLICK_JAHRE}|{daten.LANG_AB}".encode())   # Einstellungen, nicht nur Quelltext
    code = [sys.modules[__name__], risiko, bewertung, empfehlung.auswahl, empfehlung.anteile,
            empfehlung.paket_waehlen, daten.kuerzen, daten.kurs_am, daten.lade_kurse_eur]
    for obj in code:
        h.update(inspect.getsource(obj).encode("utf-8"))
    return h.hexdigest()


# ---------------------------------------------------------------- Hauptprogramm

def main(erzwingen=False):
    t0 = time.time()
    print("[6/7] Prüf-Abteilung (Zeitmaschine): Hätten die Empfehlungen früher funktioniert?")
    profil, uni = daten.lade_profil(), daten.lade_universum()
    kurse, _ = daten.lade_kurse_eur(rueckblick_jahre=None)
    if not kurse:
        print("   ! Keine Kurse – Prüfung übersprungen.")
        return None
    heute = np.datetime64(daten.heute(), "D")
    with risiko.zins_vorgeladen() as zins:
        key = schluessel(kurse, uni, profil, zins, heute)
        alt = daten.lies_json(DATEI)
        if alt and alt.get("schluessel") == key and not erzwingen:
            print(f"   Kurse und Regeln unverändert – Ergebnis aus dem Speicher ({time.time() - t0:.1f} s)")
            zeige(alt)
            herkunft_melden(profil)
            return alt
        erg = rechnen(kurse, uni, profil, heute)
    erg["schluessel"] = key
    erg["dauer_sek"] = round(time.time() - t0, 1)
    daten.schreib_json(DATEI, erg)
    zeige(erg)
    herkunft_melden(profil)
    print(f"   -> ausgabe/pruefung.json (neu gerechnet in {erg['dauer_sek']:.1f} s)")
    return erg


def herkunft_melden(profil):
    """Warnung in der Konsole, wenn die gültigen Einstellungen auf diesen Zeiträumen gelernt wurden."""
    try:
        import lernen
        h = lern_herkunft(profil, lernen.historie_lesen())
    except Exception as ex:                          # noqa: BLE001 – nur ein Hinweis, darf nie aufhalten
        print(f"   ! Lern-Herkunft nicht prüfbar: {ex}")
        return None
    if h:
        print(f"   ! {h['satz']}")
    return h


def zeige(erg):
    z = erg["zusammenfassung"]
    n = z.get("anzahl", 0)
    if not n:
        print("   ! Keine gültigen Test-Zeiträume.")
        return
    e = erg["einstellungen"]
    print(f"   {n} Test-Zeiträume ({e['erster_stichtag']} bis {e['letzter_stichtag']}, je {e['halte_monate']} Monate halten,"
          f" Recherche-Stimmung = 0)")
    for s, name in erg["strategien"].items():
        w = z["strategien"][s]
        print(f"   {name:<36} Ø {w['mittel']*100:6.1f} %   schlechtester {w['schlechtester']*100:6.1f} % "
              f"({w['schlechtester_stichtag']})   Ø größter Verlust {w['max_verlust_mittel']*100:6.1f} %")
    for v in erg["vergleiche"]:
        t = z["trefferquote"][v]
        print(f"   besser als {erg['strategien'][v]:<34} {t['besser']:>2} von {t['von']}")
    k = erg.get("kette")
    if k:
        for s, name in erg["strategien"].items():
            w = k["kennzahlen"][s]
            print(f"   Kette {k['stichtage'][0][:7]}..{k['ende'][:7]} {name:<34} 100 -> {w['endwert']:6.1f}  "
                  f"({w['rendite_pa']*100:5.1f} % p. a., größter Verlust {w['max_drawdown']*100:6.1f} %, Sharpe {w['sharpe']:.2f})")


if __name__ == "__main__":
    main(erzwingen="--neu" in sys.argv)
