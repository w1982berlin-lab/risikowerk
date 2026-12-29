"""
F4 – Signal der großen Firmen für die Säulen Investition und Zukunft (docs/firmen_radar.md, Abschnitt F4).

Nur ANZEIGE: das Signal ändert keine Gewichte und keine Empfehlung (dafür müsste eine Regel erst in der
Zeitmaschine geprüft werden). Reines Rechnen, kein Netz, kein LLM.

Regeln (fest, überall gleich – unabhängig davon, welcher Agent eine Datei geprüft hat):
- Nur Firmen mit Skeptiker-Prüfung (skeptiker.geprueft = true) zählen.
- Firmen-Punkte = Mittel der Bewertungen (−2…+2) der Bereiche 9–22. Bereich 23 (KI-Gesamturteil) zählt NICHT,
  weil er selbst nur eine Zusammenfassung ist. Mindestens MIN_BEREICHE Bereiche mit Bewertung, sonst keine Punkte.
- Investition: Mittel der Firmen-Punkte, gewichtet nach Börsenwert (EUR) – für alle geprüften Firmen und getrennt
  für Firmen aus Industrieländern (Annäherung an den MSCI World, Baustein IWDA im Paket).
- Zukunft: Ausblick-Wert je Firma = Mittel aus Bereich 21 (Ausblick der Firma) und 22 (Analysten), was davon da ist.
  > 0 positiv, < 0 negativ, = 0 neutral. Je Region: Anteil positiv / neutral / negativ.
- Wort zum Wert: ≥ +0,5 „gesund“ / „eher positiv“, ≤ −0,5 „schwach“ / „eher negativ“, sonst „gemischt“.
- Zu wenig geprüft (weniger als MIN_FIRMEN): kein Signal, nur Hinweis.
"""
import collections

PUNKTE_BEREICHE = ("ziele", "ziele_erreicht", "investitionen", "fuehrung", "uebernahmen", "stellen", "produkte",
                   "nachrichten_90t", "klagen", "abhaengigkeit", "politik", "konkurrenz_ki", "ausblick", "analysten")
AUSBLICK_BEREICHE = ("ausblick", "analysten")
MIN_BEREICHE = 8
MIN_FIRMEN = 20
SCHWELLE = 0.5
# Industrieländer im MSCI World (Stand der MSCI-Länderliste); alles andere = Schwellenland
INDUSTRIELAENDER = {"US", "CA", "GB", "DE", "FR", "CH", "NL", "JP", "AU", "ES", "IT", "SE", "DK", "NO", "FI", "BE",
                    "IE", "AT", "PT", "HK", "SG", "IL", "NZ"}
REGIONEN = ("USA", "Europa", "Asien-Pazifik", "Rest der Welt")


# Automatische Zusammenfassungen / Aggregatoren: ein Bereich, der NUR auf solchen Quellen steht, zählt nicht für
# die Punkte (einheitlich für alle Firmen, egal wie streng der jeweilige Skeptiker war).
SCHWACHE_QUELLEN = ("ad-hoc-news.de", "boerse-global.de", "tipranks.com", "tikr.com", "simplywall.st",
                    "biggo.com", "tradingview.com", "aktiencheck.de", "insidermonkey.com", "marketbeat.com",
                    "quiverquant.com")


def schwache_quelle(url, titel=""):
    u = (url or "").lower()
    if any(d in u for d in SCHWACHE_QUELLEN):
        return True
    return "tipranks" in (titel or "").lower()        # TipRanks-Texte, nachgedruckt z. B. bei The Globe and Mail


def nur_schwach(bereich):
    qs = (bereich or {}).get("quellen") or []
    return bool(qs) and all(schwache_quelle(q.get("url"), q.get("titel")) for q in qs if isinstance(q, dict))


def _bewertungen(rec, keys):
    bereiche = (rec or {}).get("bereiche") or {}
    aus = []
    for k in keys:
        b = (bereiche.get(k) or {}).get("bewertung")
        if isinstance(b, int) and not isinstance(b, bool) and -2 <= b <= 2 and not nur_schwach(bereiche.get(k)):
            aus.append(b)
    return aus


def firmen_punkte(rec):
    """Mittel der Bereiche 9–22 (−2…+2) oder None, wenn weniger als MIN_BEREICHE bewertet sind."""
    w = _bewertungen(rec, PUNKTE_BEREICHE)
    return round(sum(w) / len(w), 3) if len(w) >= MIN_BEREICHE else None


def ausblick_wert(rec):
    w = _bewertungen(rec, AUSBLICK_BEREICHE)
    return sum(w) / len(w) if w else None


def wort(v, art="gesundheit"):
    if v is None:
        return "keine Daten"
    if art == "gesundheit":
        return "gesund" if v >= SCHWELLE else ("schwach" if v <= -SCHWELLE else "gemischt")
    return "eher positiv" if v >= SCHWELLE else ("eher negativ" if v <= -SCHWELLE else "gemischt")


def _gewichtet(paare):
    """paare = [(punkte, gewicht)] -> (Mittel, Summe Gewicht) oder (None, 0)."""
    paare = [(p, g) for p, g in paare if p is not None and g]
    s = sum(g for _, g in paare)
    return (round(sum(p * g for p, g in paare) / s, 3), s) if s else (None, 0)


def berechne(firmen, wert_von):
    """firmen = Liste aus firmen_seite.lade()["firmen"]; wert_von(f) -> Börsenwert in EUR oder None."""
    alle_wert = sum(wert_von(f) or 0 for f in firmen)
    geprueft = [f for f in firmen if f.get("status") == "geprueft" and f.get("rec")]
    zeilen = []
    for f in geprueft:
        zeilen.append({"ticker": f["ticker"], "name": f["name"], "land": f.get("land"), "region": f.get("region"),
                       "wert": wert_von(f), "punkte": firmen_punkte(f["rec"]), "ausblick": ausblick_wert(f["rec"])})
    mit_punkten = [z for z in zeilen if z["punkte"] is not None]
    genug = len(mit_punkten) >= MIN_FIRMEN

    gesamt, w_ges = _gewichtet([(z["punkte"], z["wert"]) for z in mit_punkten])
    ind, w_ind = _gewichtet([(z["punkte"], z["wert"]) for z in mit_punkten if z["land"] in INDUSTRIELAENDER])
    schw, w_schw = _gewichtet([(z["punkte"], z["wert"]) for z in mit_punkten if z["land"] not in INDUSTRIELAENDER])
    ungewichtet = round(sum(z["punkte"] for z in mit_punkten) / len(mit_punkten), 3) if mit_punkten else None

    regionen = []
    for r in REGIONEN + tuple(sorted({z["region"] for z in zeilen} - set(REGIONEN) - {None})):
        zs = [z for z in zeilen if z["region"] == r]
        if not zs:
            continue
        c = collections.Counter("ohne" if z["ausblick"] is None else
                                ("positiv" if z["ausblick"] > 0 else ("negativ" if z["ausblick"] < 0 else "neutral"))
                                for z in zs)
        mit = len(zs) - c["ohne"]
        regionen.append({"region": r, "firmen": len(zs), "mit_ausblick": mit,
                         "positiv": c["positiv"], "neutral": c["neutral"], "negativ": c["negativ"], "ohne": c["ohne"],
                         "anteil_positiv": round(c["positiv"] / mit, 3) if mit else None,
                         "anteil_negativ": round(c["negativ"] / mit, 3) if mit else None})
    top = sorted(mit_punkten, key=lambda z: (-z["punkte"], z["name"]))
    return {
        "genug": genug, "min_firmen": MIN_FIRMEN, "min_bereiche": MIN_BEREICHE, "schwelle": SCHWELLE,
        "firmen_gesamt": len(firmen), "geprueft": len(geprueft), "mit_punkten": len(mit_punkten),
        "abdeckung_wert": round(w_ges / alle_wert, 3) if alle_wert else None,
        "investition": {"gesamt": gesamt, "industrie": ind, "schwellen": schw, "ungewichtet": ungewichtet,
                        "wort": wort(gesamt), "wort_industrie": wort(ind), "wort_schwellen": wort(schw),
                        "n_industrie": sum(1 for z in mit_punkten if z["land"] in INDUSTRIELAENDER),
                        "n_schwellen": sum(1 for z in mit_punkten if z["land"] not in INDUSTRIELAENDER)},
        "zukunft": {"regionen": regionen},
        "staerkste": [{k: z[k] for k in ("ticker", "name", "punkte")} for z in top[:3]],
        "schwaechste": [{k: z[k] for k in ("ticker", "name", "punkte")} for z in top[-3:][::-1]],
        "regel": ("Firmen-Punkte = Mittel der Bewertungen −2…+2 der Bereiche 9–22 (ohne KI-Gesamturteil), "
                  f"mind. {MIN_BEREICHE} Bereiche; Bereiche nur mit automatischen Zusammenfassungen als Quelle "
                  "(z. B. TipRanks, ad-hoc-news) zählen nicht; nur vom Skeptiker geprüfte Firmen; gewichtet nach Börsenwert. "
                  f"Ab +{str(SCHWELLE).replace('.', ',')} „gesund“, ab −{str(SCHWELLE).replace('.', ',')} „schwach“, "
                  "dazwischen „gemischt“. Nur Anzeige – ändert keine Gewichte."),
    }
