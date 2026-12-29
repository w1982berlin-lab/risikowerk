"""Säule 2 – Lebensqualität in 23 Bereichen (30 Länder) -> laender/lq23.json

Aufruf (im Ordner risikowerk):
    python bereich_lq.py            Zahlen holen (Speicher 7 Tage in cache/laender), Datei schreiben
    python bereich_lq.py --neu      Zahlen sofort neu laden (Speicher ignorieren)
    python bereich_lq.py --offline  nur gespeicherte Zahlen benutzen (kein Internet)

Regeln (docs/drei_saeulen.md, "Grundregeln"):
- nur kostenlose, amtliche/anerkannte Quellen ohne Schlüssel (Eurostat, Weltbank, ONS …);
  jede Zahl trägt Quelle, Datensatz-Code, Zeitraum (Jahr/Monat/Halbjahr), Einheit und Richtung
- fehlt eine Zahl: null + Grund – nie schätzen, nie von anderen Ländern ableiten
- Punkte je Bereich = Rang-Perzentil unter den Ländern mit Daten (0–100, Richtung beachtet)
- Säulen-Punkte = Mittel der Bereiche mit Daten, nur wenn mindestens 18 von 23 Bereichen Daten haben

Abruf, Speicher und Parser kommen aus laender.py (gleiche Speicher-Regel, gleiche Länderliste).
Bereiche, die der Länder-Radar schon lädt (Arbeitslosigkeit, Lebenserwartung, Zufriedenheit,
Preisniveau), benutzen dieselben Speicher-Dateien – die Zahlen sind dann auf beiden Seiten gleich.
"""

import concurrent.futures as cf
import datetime as dt
import json
import os
import re
import sys

import daten
import laender
from daten import schreib_json

LQ_DATEI = os.path.join(laender.LAENDER_ORDNER, "lq23.json")
MIN_BEREICHE = 18             # Säulen-Punkte nur ab 18 von 23 Bereichen mit Daten
MIN_LAENDER = 5               # Bereich bekommt erst Punkte, wenn mindestens 5 Länder Daten haben
MAX_ALTER_JAHRE = 6           # ältere Werte (z. B. Großbritannien vor dem Brexit) zählen nicht
CCKP_URL = ("https://cckpapi.worldbank.org/cckp/v1/cru-x0.5_climatology_tas_climatology_annual_1991-2020_"
            "mean_historical_cru_ts{version}_mean/{laender}?_format=json")
CCKP_VERSIONEN = ("4.09", "4.08", "4.07")
CCKP_SEITE = "https://climateknowledgeportal.worldbank.org/"
RICHTUNG_TEXT = {"hoch_gut": "mehr = besser", "niedrig_gut": "weniger = besser"}

FORMEL_BEREICH = ("Punkte je Bereich (Rang-Perzentil) = 100 × (Anzahl Länder mit schlechterem Wert + 0,5 × Anzahl anderer Länder "
                  "mit gleichem Wert) ÷ (Anzahl Länder mit Daten − 1). Bestes Land = 100, schlechtestes = 0. "
                  "„Schlechter“ richtet sich nach der Richtung des Bereichs (bei „weniger = besser“ umgedreht). "
                  f"Nur Länder mit Daten zählen; ein Bereich bekommt erst Punkte, wenn mindestens {MIN_LAENDER} "
                  f"Länder Daten haben. Werte älter als {MAX_ALTER_JAHRE} Jahre zählen nicht.")
FORMEL_SAEULE = ("Lebensqualität = Mittelwert der Bereichs-Punkte aller Bereiche mit Daten. Gezeigt nur, wenn "
                 f"mindestens {MIN_BEREICHE} von 23 Bereichen Daten haben – sonst „zu wenig Daten (n/23)“.")


# ---------------------------------------------------------------- die 23 Bereiche
# Kandidaten in Vorrang-Reihenfolge, alle mit derselben Definition (sonst wäre die Rangliste unfair):
#   ("eurostat", datensatz, filter, fenster)   eigener Abruf; fenster "jahr" = ab Jahr-8, Zahl = letzte n Zeiträume
#   ("radar", schluessel, filter)              Eurostat-Abruf des Länder-Radars (laender.EUROSTAT, gleicher Speicher)
#   ("ons", schluessel)                        ONS-Reihe des Länder-Radars (nur Großbritannien)
#   ("weltbank", code)                         Weltbank-API (ISO2), neuester Wert der letzten 8 Jahre
#   ("cckp", "tas")                            Weltbank Climate Change Knowledge Portal, Klimanormal 1991–2020
#   ("recherche", "mwst_standard_prozent")     recherche/laender/{ISO2}.json, nur skeptiker-geprüft mit Quelle

BEREICHE = [
    {"nr": 1, "key": "netto_lohn", "name": "Netto-Lohn", "richtung": "hoch_gut", "einheit": "KKS/Jahr",
     "stellen": 0,
     "hilfe": "Was ein Single ohne Kinder mit Durchschnittslohn nach Steuern und Sozialabgaben im Jahr übrig hat – "
              "in Kaufkraftstandards (KKS), also um die Preise im Land bereinigt.",
     "kandidaten": [("eurostat", "earn_nt_net", {"currency": "PPS", "estruct": "NET", "ecase": "P1_NCH_AW100"},
                     "jahr")]},
    {"nr": 2, "key": "steuerkeil", "name": "Steuern + Abgaben auf den Lohn", "richtung": "niedrig_gut",
     "einheit": "% der Arbeitskosten", "stellen": 1,
     "hilfe": "Steuerkeil: Anteil von Lohnsteuer und Sozialabgaben (Arbeitnehmer + Arbeitgeber) an den gesamten "
              "Arbeitskosten. Eurostat-Definition: Single ohne Kinder mit 67 % des Durchschnittslohns.",
     "kandidaten": [("eurostat", "earn_nt_taxwedge", {"unit": "RT"}, "jahr")]},
    {"nr": 3, "key": "mwst", "name": "Mehrwertsteuer (Normalsatz)", "richtung": "niedrig_gut", "einheit": "%",
     "stellen": 1,
     "hilfe": "Normaler Mehrwertsteuer-Satz auf die meisten Einkäufe. Aus der Agenten-Recherche des Länder-Radars – "
              "zählt nur, wenn ein Skeptiker sie geprüft hat und eine Quelle mit Adresse dabei ist.",
     "kandidaten": [("recherche", "mwst_standard_prozent")]},
    {"nr": 4, "key": "kaufkraft", "name": "Kaufkraft (Einkommen je Kopf)", "richtung": "hoch_gut",
     "einheit": "KKS je Kopf", "stellen": 0,
     "hilfe": "Bereinigtes verfügbares Einkommen der Haushalte je Einwohner in Kaufkraftstandards – wie viel sich "
              "die Menschen im Schnitt wirklich leisten können.",
     "kandidaten": [("eurostat", "tec00113", {"unit": "PPS_EU27_2020_HAB", "na_item": "B7G",
                                              "sector": "S14_S15", "direct": "PAID"}, "jahr")]},
    {"nr": 5, "key": "wohnkosten", "name": "Wohnkosten-Überlastung", "richtung": "niedrig_gut",
     "einheit": "% der Bevölkerung", "stellen": 1,
     "hilfe": "Anteil der Menschen, die mehr als 40 % ihres verfügbaren Einkommens fürs Wohnen ausgeben.",
     "kandidaten": [("eurostat", "ilc_lvho07a", {"unit": "PC", "rskpovth": "TOTAL", "age": "TOTAL", "sex": "T"},
                     "jahr")]},
    {"nr": 6, "key": "lebensmittel_preise", "name": "Lebensmittel-Preise", "richtung": "niedrig_gut",
     "einheit": "EU=100", "stellen": 0,
     "hilfe": "Preisniveau für Lebensmittel und alkoholfreie Getränke. 100 = EU-Durchschnitt, 120 = etwa 20 % "
              "teurer (gleicher Wert wie im Länder-Radar).",
     "kandidaten": [("radar", "ppp", {"ppp_cat18": "A0101"})]},
    {"nr": 7, "key": "strompreis", "name": "Strompreis Haushalte", "richtung": "niedrig_gut", "einheit": "€/kWh",
     "stellen": 3,
     "hilfe": "Strompreis für Haushalte mit 2.500–5.000 kWh im Jahr (Verbrauchsband DC), mit allen Steuern und "
              "Abgaben, in Euro je Kilowattstunde. Eurostat veröffentlicht halbjährlich.",
     "kandidaten": [("eurostat", "nrg_pc_204", {"siec": "E7000", "nrg_cons": "KWH2500-4999", "unit": "KWH",
                                                "tax": "I_TAX", "currency": "EUR"}, 8)]},
    {"nr": 8, "key": "rente", "name": "Rente (Ersatzquote)", "richtung": "hoch_gut", "einheit": "Verhältnis",
     "stellen": 2,
     "hilfe": "Mittlere Rente der 65- bis 74-Jährigen geteilt durch das mittlere Arbeitseinkommen der 50- bis "
              "59-Jährigen. 0,6 heißt: Rentner haben etwa 60 % des Einkommens von Berufstätigen kurz vor der Rente.",
     "kandidaten": [("eurostat", "ilc_pnp3", {"sex": "T", "unit": "PC"}, "jahr")]},
    {"nr": 9, "key": "arbeitslosigkeit", "name": "Arbeitslosigkeit", "richtung": "niedrig_gut", "einheit": "%",
     "stellen": 1,
     "hilfe": "Anteil der Menschen, die Arbeit suchen, aber keine haben (Definition der Internationalen "
              "Arbeitsorganisation ILO; gleicher Wert wie im Länder-Radar).",
     "kandidaten": [("radar", "une_m", {}), ("radar", "une_a", {}), ("ons", "ons_une"),
                    ("weltbank", "SL.UEM.TOTL.ZS")]},
    {"nr": 10, "key": "arbeitsstunden", "name": "Arbeitsstunden pro Woche", "richtung": "niedrig_gut",
     "einheit": "Stunden", "stellen": 1,
     "hilfe": "Tatsächlich gearbeitete Stunden pro Woche im Hauptjob, alle Erwerbstätigen von 15 bis 64 Jahren "
              "(Voll- und Teilzeit). Weniger Stunden = mehr Freizeit.",
     "kandidaten": [("eurostat", "lfsa_ewhan2", {"unit": "HR", "nace_r2": "TOTAL", "wstatus": "EMP",
                                                 "worktime": "TOTAL", "age": "Y15-64", "sex": "T"}, "jahr")]},
    {"nr": 11, "key": "zufriedenheit", "name": "Lebenszufriedenheit", "richtung": "hoch_gut", "einheit": "von 10",
     "stellen": 1,
     "hilfe": "Umfrage: „Wie zufrieden sind Sie mit Ihrem Leben?“ – Durchschnitt auf einer Skala von 0 bis 10 "
              "(ab 16 Jahren).",
     "kandidaten": [("radar", "zufrieden", {})]},
    {"nr": 12, "key": "lebenserwartung", "name": "Lebenserwartung", "richtung": "hoch_gut", "einheit": "Jahre",
     "stellen": 1,
     "hilfe": "Wie alt ein Baby, das heute geboren wird, im Durchschnitt wird.",
     "kandidaten": [("radar", "lebenserw", {}), ("weltbank", "SP.DYN.LE00.IN")]},
    {"nr": 13, "key": "arztbedarf", "name": "Gesundheitssystem (unerfüllter Arztbedarf)", "richtung": "niedrig_gut",
     "einheit": "% ab 16 J.", "stellen": 1,
     "hilfe": "Anteil der Menschen ab 16, die eine nötige Untersuchung nicht bekommen haben – weil zu teuer, zu "
              "weit weg oder zu lange Wartezeit.",
     "kandidaten": [("eurostat", "tespm110", {"unit": "PC", "quant_inc": "TOTAL", "reason": "TXP_TFAR_WLIST",
                                              "age": "Y_GE16", "sex": "T"}, "jahr")]},
    {"nr": 14, "key": "feinstaub", "name": "Luftqualität (Feinstaub PM2,5)", "richtung": "niedrig_gut",
     "einheit": "µg/m³", "stellen": 1,
     "hilfe": "Mittlere Feinstaub-Belastung (PM2,5), der die Bevölkerung im Jahr ausgesetzt ist. Die WHO empfiehlt "
              "höchstens 5 µg/m³. (Der früher vorgeschlagene Eurostat-Datensatz sdg_11_50 wird nicht mehr "
              "veröffentlicht.)",
     "kandidaten": [("weltbank", "EN.ATM.PM25.MC.M3")]},
    {"nr": 15, "key": "toetungsdelikte", "name": "Sicherheit (Tötungsdelikte)", "richtung": "niedrig_gut",
     "einheit": "je 100.000 Einw.", "stellen": 2,
     "hilfe": "Von der Polizei erfasste vorsätzliche Tötungsdelikte je 100.000 Einwohner. Für Großbritannien gibt "
              "Eurostat keinen Landeswert – dort zählt der UNODC-Wert über die Weltbank (gleiche Definition).",
     "kandidaten": [("eurostat", "crim_off_cat", {"iccs": "ICCS0101", "unit": "P_HTHAB"}, "jahr"),
                    ("weltbank", "VC.IHR.PSRC.P5")]},
    {"nr": 16, "key": "korruption", "name": "Korruptionskontrolle / Rechtsstaat", "richtung": "hoch_gut",
     "einheit": "−2,5 bis +2,5", "stellen": 2,
     "hilfe": "Weltbank-Governance-Indikator „Control of Corruption“: wie gut Korruption eingedämmt wird. "
              "Höher = weniger Korruption.",
     "kandidaten": [("weltbank", "GOV_WGI_CC.EST")]},
    {"nr": 17, "key": "armut", "name": "Armuts- oder Ausgrenzungsrisiko", "richtung": "niedrig_gut",
     "einheit": "% der Bevölkerung", "stellen": 1,
     "hilfe": "Anteil der Menschen, die von Armut oder sozialer Ausgrenzung bedroht sind (EU-Indikator AROPE: "
              "wenig Einkommen, erhebliche Entbehrung oder fast kein Job im Haushalt).",
     "kandidaten": [("eurostat", "ilc_peps01n", {"unit": "PC", "age": "TOTAL", "sex": "T"}, "jahr")]},
    {"nr": 18, "key": "gini", "name": "Ungleichheit (Gini)", "richtung": "niedrig_gut", "einheit": "0–100",
     "stellen": 1,
     "hilfe": "Gini-Koeffizient der verfügbaren Einkommen: 0 = alle haben gleich viel, 100 = einer hat alles.",
     "kandidaten": [("eurostat", "ilc_di12", {"age": "TOTAL", "statinfo": "GINI_HND"}, "jahr")]},
    {"nr": 19, "key": "schulabbruch", "name": "Bildung (frühe Schulabgänger)", "richtung": "niedrig_gut",
     "einheit": "% der 18–24-J.", "stellen": 1,
     "hilfe": "Anteil der 18- bis 24-Jährigen ohne Abschluss nach der Mittelstufe, die auch keine Ausbildung "
              "machen.",
     "kandidaten": [("eurostat", "edat_lfse_14", {"unit": "PC", "sex": "T", "wstatus": "POP", "age": "Y18-24"},
                     "jahr")]},
    {"nr": 20, "key": "ueberbelegung", "name": "Wohnqualität (Überbelegung)", "richtung": "niedrig_gut",
     "einheit": "% der Bevölkerung", "stellen": 1,
     "hilfe": "Anteil der Menschen in überbelegten Wohnungen (zu wenige Zimmer für die Zahl der Bewohner).",
     "kandidaten": [("eurostat", "ilc_lvho05a", {"unit": "PC", "rskpovth": "TOTAL", "age": "TOTAL", "sex": "T"},
                     "jahr")]},
    {"nr": 21, "key": "gigabit", "name": "Internet (Gigabit-Abdeckung)", "richtung": "hoch_gut",
     "einheit": "% der Haushalte", "stellen": 1,
     "hilfe": "Anteil der Haushalte, die einen Anschluss mit mehr als 1 Gbit/s bekommen können (Abdeckung). "
              "Der früher vorgeschlagene Datensatz isoc_ci_it_h endet 2021.",
     "kandidaten": [("eurostat", "isoc_cbs", {"unit": "PC_HH", "inet_spd": "GBPS_GT1", "terrtypo": "TOTAL"},
                     "jahr")]},
    {"nr": 22, "key": "kinderbetreuung", "name": "Kinderbetreuung (unter 3 Jahren)", "richtung": "hoch_gut",
     "einheit": "% der Kinder", "stellen": 1,
     "hilfe": "Anteil der Kinder unter 3 Jahren, die mindestens 1 Stunde pro Woche in einer Kita/Krippe oder bei "
              "einer Tagesmutter betreut werden.",
     "kandidaten": [("eurostat", "tepsr_sp210", {"unit": "PC", "duration": "H_GE1", "age": "Y_LT3"}, "jahr")]},
    {"nr": 23, "key": "klima", "name": "Klima (mittlere Temperatur)", "richtung": "hoch_gut", "einheit": "°C",
     "stellen": 1, "anzeige": "neutral", "klimanormal": True,
     "hilfe": "Mittlere Jahrestemperatur im Land, Klimanormal 1991–2020 (CRU-Messdaten, Weltbank Climate Change "
              "Knowledge Portal). Wird neutral gezeigt; für die Punkte gilt wärmer = besser (als Ersatz für "
              "„mehr Sonne“ – Sonnenstunden je Land gibt es nicht als freie, saubere Quelle).",
     "kandidaten": [("cckp", "tas")]},
]
BZ = {b["key"]: b for b in BEREICHE}


# ---------------------------------------------------------------- Abruf-Aufträge

def _eurostat_url(ds, filter_, fenster, heute):
    teile = ["format=JSON", "lang=EN"]
    for a, b in filter_.items():
        for wert in (b if isinstance(b, list) else [b]):
            teile.append(f"{a}={wert}")
    teile += [f"geo={x[2]}" for x in laender.LAENDER]
    teile.append(f"lastTimePeriod={fenster}" if isinstance(fenster, int) else f"sinceTimePeriod={heute.year - 8}")
    return laender.EUROSTAT_BASIS + ds + "?" + "&".join(teile)


def eindeutig(eintraege):
    """Eurostat-Einträge prüfen: je Land darf es nur eine Dimensions-Kombination geben (Filter vollständig)."""
    kombi = {tuple(sorted(e.get("dims", {}).items())) for e in eintraege}
    if len(kombi) > 1:
        raise ValueError(f"Filter nicht eindeutig ({len(kombi)} Kombinationen)")
    return eintraege


def cckp_werte(roh):
    """CCKP-Antwort {data: {ISO3: {'1991-07': wert}}} -> {iso2: {zeit, wert}}."""
    d = (roh or {}).get("data") if isinstance(roh, dict) else None
    if not isinstance(d, dict) or not d:
        raise ValueError("keine CCKP-Daten")
    aus = {}
    for iso3, reihe in d.items():
        iso = laender.ISO3_ZU_ISO.get(iso3)
        if not iso or not isinstance(reihe, dict):
            continue
        werte = [laender.zahl(v) for v in reihe.values()]
        werte = [v for v in werte if v is not None]
        if len(werte) == 1:
            aus[iso] = {"zeit": "1991-2020", "wert": werte[0]}
    if len(aus) < 10:
        raise ValueError(f"CCKP: nur {len(aus)} Länder")
    return aus


def schluessel_von(kand):
    """Speicher-Schlüssel eines Kandidaten (Radar-Kandidaten teilen den Speicher des Länder-Radars)."""
    art = kand[0]
    if art == "eurostat":
        return f"lq23_eurostat_{kand[1]}"
    if art == "radar":
        return f"eurostat_{kand[1]}"
    if art == "ons":
        return kand[1]
    if art == "weltbank":
        return f"weltbank_{kand[1]}"
    if art == "cckp":
        return "lq23_cckp_tas"
    return None


def auftraege(heute):
    """{schluessel: (holen, beschreibung)} für alle Kandidaten aller Bereiche (ohne Recherche)."""
    aus = {}
    iso_liste = ";".join(laender.ISO2)
    for b in BEREICHE:
        for kand in b["kandidaten"]:
            s, art = schluessel_von(kand), kand[0]
            if s is None or s in aus:
                continue
            if art == "eurostat":
                url = _eurostat_url(kand[1], kand[2], kand[3], heute)
                aus[s] = ((lambda u=url: (eindeutig(laender.jsonstat_werte(daten.hole_url(u, versuche=2))), u)),
                          f"Eurostat {kand[1]}")
            elif art == "radar":
                url = laender.eurostat_url(kand[1], heute)
                aus[s] = ((lambda u=url: (laender.jsonstat_werte(daten.hole_url(u, versuche=2)), u)),
                          f"Eurostat {laender.EUROSTAT[kand[1]][0]} (Länder-Radar)")
            elif art == "ons":
                url = laender.ONS_URL[kand[1]]
                aus[s] = ((lambda u=url: (laender.ons_wert(daten.hole_url(u, versuche=2)), u)),
                          "ONS Arbeitslosenquote 16+ (MGSX)")
            elif art == "weltbank":
                url = laender.WELTBANK_BASIS.format(laender=iso_liste, code=kand[1], von=heute.year - 8,
                                                    bis=heute.year)
                aus[s] = ((lambda u=url: (laender.weltbank_werte(daten.hole_url(u, versuche=2)), u)),
                          f"Weltbank {kand[1]}")
            elif art == "cckp":
                def holen():
                    fehler = []
                    iso3 = ",".join(laender.ISO_ZU_ISO3[i] for i in laender.ISO2)
                    for v in CCKP_VERSIONEN:
                        u = CCKP_URL.format(version=v, laender=iso3)
                        try:
                            return {"version": v, "werte": cckp_werte(json.loads(laender._hole_text(u)))}, u
                        except Exception as e:          # noqa: BLE001
                            fehler.append(f"{v}: {e}")
                            if daten.ist_offline():
                                break
                    raise RuntimeError("; ".join(fehler))
                aus[s] = (holen, "Weltbank Climate Change Knowledge Portal, CRU TS, Temperatur 1991–2020")
    return aus


def hole_quellen(erzwingen=False, heute=None, parallel=4):
    heute = heute or laender.heute_datum()
    os.makedirs(laender.CACHE_L, exist_ok=True)
    ergebnis = {}
    with cf.ThreadPoolExecutor(max_workers=max(1, parallel)) as pool:
        laufend = [(s, text, pool.submit(laender.mit_speicher, s, h, erzwingen, heute))
                   for s, (h, text) in auftraege(heute).items()]
        for s, text, f in laufend:
            d, info, abgerufen, url = f.result()
            ergebnis[s] = {"daten": d, "info": info, "abgerufen": abgerufen, "url": url, "text": text}
    return ergebnis


# ---------------------------------------------------------------- Werte je Land

ES_CODE = {x[0]: x[2] for x in laender.LAENDER}


def _jahr(periode):
    m = re.match(r"(\d{4})", str(periode or ""))
    return int(m.group(1)) if m else None


def _jahr_ende(periode):
    """Für Zeiträume wie '1991-2020' zählt das letzte Jahr."""
    jahre = re.findall(r"(?<!\d)(\d{4})(?!\d)", str(periode or ""))
    return int(jahre[-1]) if jahre else None


def _quelle_eurostat(ds):
    return {"quelle": "Eurostat", "datensatz": ds,
            "seite": f"https://ec.europa.eu/eurostat/databrowser/view/{ds}/default/table"}


def kandidat_wert(quellen, kand, iso, recherche=None):
    """Wert eines Kandidaten für ein Land -> (zelle|None, grund|None). zelle hat wert, periode, quelle, datensatz."""
    art = kand[0]
    if art == "recherche":
        r = (recherche or {}).get(iso)
        if not r:
            return None, "keine Agenten-Recherche"
        st = r.get("steuern") or {}
        w = laender.zahl(st.get(kand[1]))
        if w is None:
            return None, "Recherche ohne Mehrwertsteuer-Satz"
        if not r.get("geprueft_von_skeptiker"):
            return None, "Recherche noch nicht vom Skeptiker geprüft"
        qs = [r["quellen"][i] for i in st.get("quellen_idx") or []
              if 0 <= i < len(r.get("quellen") or []) and r["quellen"][i]]
        if not qs:
            return None, "Steuersatz ohne Quelle"
        jahr = _jahr(st.get("stand")) or _jahr(qs[0].get("datum"))
        if jahr is None:
            return None, "Steuersatz ohne Jahr"
        return {"wert": w, "periode": str(jahr), "quelle": "Agenten-Recherche (skeptiker-geprüft): " + qs[0]["titel"],
                "datensatz": f"recherche/laender/{iso}.json · steuern.{kand[1]}",
                "seite": qs[0]["url"], "belege": [q["url"] for q in qs[:4]], "art": "recherche"}, None

    s = schluessel_von(kand)
    q = quellen.get(s) or {}
    if q.get("daten") is None:
        return None, f"{q.get('text', s)}: {q.get('info', 'nicht geladen')}"
    if art in ("eurostat", "radar"):
        ds = kand[1] if art == "eurostat" else laender.EUROSTAT[kand[1]][0]
        filt = (kand[2] or None) if art == "radar" else None
        e = laender.neueste(q["daten"], filt).get(ES_CODE[iso])
        if not e:
            return None, f"Eurostat {ds}: kein Wert"
        z = {"wert": e["wert"], "periode": e["zeit"], **_quelle_eurostat(ds), "api": q.get("url", ""),
             "art": "eurostat"}
        if e.get("status"):
            z["status"] = e["status"]
            z["status_text"] = laender.STATUS_TEXT.get(e["status"], e["status"])
        return z, None
    if art == "ons":
        if iso != "GB":
            return None, None
        e = q["daten"]
        z = {"wert": laender.zahl(e.get("wert")), "periode": str(e.get("zeit", "")),
             "quelle": "ONS (britisches Statistikamt)", "datensatz": "MGSX (LMS)",
             "seite": q.get("url", "").removesuffix("/data"), "api": q.get("url", ""), "art": "ons"}
        if e.get("hinweis"):
            z["hinweis"] = e["hinweis"]
        return (z, None) if z["wert"] is not None else (None, "ONS: kein Wert")
    if art in ("weltbank", "cckp"):
        werte = q["daten"].get("werte") if art == "cckp" else q["daten"]
        e = werte.get(iso) if isinstance(werte, dict) else None
        if not isinstance(e, dict) or laender.zahl(e.get("wert")) is None:
            return None, f"{q.get('text', s)}: kein Wert"
        if art == "weltbank":
            meta = {"quelle": "Weltbank" + (" (UNODC)" if kand[1] == "VC.IHR.PSRC.P5" else "")
                    + (" Worldwide Governance Indicators" if kand[1].startswith("GOV_WGI") else ""),
                    "datensatz": kand[1], "seite": f"https://data.worldbank.org/indicator/{kand[1]}"}
        else:
            meta = {"quelle": "Weltbank Climate Change Knowledge Portal (CRU TS "
                              f"{q['daten'].get('version', '?')})",
                    "datensatz": "cru-x0.5 climatology tas annual 1991-2020", "seite": CCKP_SEITE}
        return {"wert": laender.zahl(e["wert"]), "periode": str(e.get("zeit", "")), **meta,
                "api": q.get("url", ""), "art": art}, None
    return None, f"unbekannte Quelle {art}"


def bereich_wert(quellen, bereich, iso, recherche=None, heute=None):
    """Wert eines Bereichs für ein Land: erster Kandidat, außer er ist >= laender.VERALTET_JAHRE älter als ein
    anderer. Ohne Quelle oder Jahr -> keine Zahl. Zu alt -> keine Zahl (Grund nennt den alten Wert)."""
    heute = heute or laender.heute_datum()
    treffer, gruende = [], []
    for kand in bereich["kandidaten"]:
        z, grund = kandidat_wert(quellen, kand, iso, recherche)
        if z and z.get("wert") is not None and z.get("quelle") and _jahr(z.get("periode")):
            treffer.append(z)
        elif z:
            gruende.append("Wert ohne Quelle oder Jahr verworfen")
        elif grund and grund not in gruende:
            gruende.append(grund)
    basis = {"einheit": bereich["einheit"], "richtung": bereich["richtung"]}
    if not treffer:
        return {"wert": None, **basis, "grund": "; ".join(gruende) or "keine Quelle"}
    neuestes = max(_jahr_ende(z["periode"]) for z in treffer)
    z = next(z for z in treffer if _jahr_ende(z["periode"]) > neuestes - laender.VERALTET_JAHRE)
    jahr = _jahr_ende(z["periode"])
    if not bereich.get("klimanormal") and jahr < heute.year - MAX_ALTER_JAHRE:
        return {"wert": None, **basis,
                "grund": f"nur alter Wert {laender.fmt(z['wert'], bereich['stellen'])} ({z['periode']}, "
                         f"{z['quelle']} {z['datensatz']}) – älter als {MAX_ALTER_JAHRE} Jahre"}
    z["wert"] = round(z["wert"], bereich["stellen"] + 1)
    z["jahr"] = jahr
    z.update(basis)
    return z


# ---------------------------------------------------------------- Punkte

def perzentil_punkte(werte, richtung, min_laender=MIN_LAENDER):
    """{land: wert|None} -> {land: punkte 0–100|None}. Rang-Perzentil (Mittelrang bei Gleichstand)."""
    gueltig = {k: laender.zahl(v) for k, v in werte.items()}
    gueltig = {k: v for k, v in gueltig.items() if v is not None}
    aus = {k: None for k in werte}
    n = len(gueltig)
    if n < max(2, min_laender):
        return aus
    vorzeichen = 1 if richtung == "hoch_gut" else -1
    for k, v in gueltig.items():
        schlechter = sum(1 for w in gueltig.values() if vorzeichen * w < vorzeichen * v)
        gleich = sum(1 for w in gueltig.values() if w == v) - 1
        aus[k] = round(100.0 * (schlechter + 0.5 * gleich) / (n - 1), 1)
    return aus


def saeulen_punkte(bereichs_punkte, mindestens=MIN_BEREICHE):
    """[punkte|None, …] -> (mittel|None, anzahl). Mittel nur, wenn mindestens `mindestens` Bereiche Punkte haben."""
    da = [p for p in bereichs_punkte if laender.zahl(p) is not None]
    if len(da) < mindestens:
        return None, len(da)
    return round(sum(da) / len(da), 1), len(da)


def baue_lq(quellen, recherche=None, heute=None):
    heute = heute or laender.heute_datum()
    werte = {iso: {b["key"]: bereich_wert(quellen, b, iso, recherche, heute) for b in BEREICHE}
             for iso in laender.ISO2}
    bereiche = []
    for b in BEREICHE:
        punkte = perzentil_punkte({iso: werte[iso][b["key"]]["wert"] for iso in laender.ISO2}, b["richtung"])
        for iso, p in punkte.items():
            werte[iso][b["key"]]["punkte"] = p
        genutzt = {}
        for iso in laender.ISO2:
            z = werte[iso][b["key"]]
            if z["wert"] is None:
                continue
            if z.get("art") == "recherche":          # je Land eine eigene Beleg-Seite -> eine Sammel-Zeile
                k, kopf = "recherche", {"quelle": "Agenten-Recherche (skeptiker-geprüft), Beleg je Land",
                                        "datensatz": "recherche/laender/*.json · steuern.mwst_standard_prozent",
                                        "seite": None}
            else:
                k, kopf = (z["quelle"], z["datensatz"]), {"quelle": z["quelle"], "datensatz": z["datensatz"],
                                                          "seite": z.get("seite")}
            g = genutzt.setdefault(k, {**kopf, "laender": [], "zeitraeume": set()})
            g["laender"].append(iso)
            g["zeitraeume"].add(z["periode"])
        quellen_liste = [{**g, "zeitraeume": sorted(g["zeitraeume"])} for g in genutzt.values()]
        bereiche.append({k: v for k, v in b.items() if k != "kandidaten"}
                        | {"richtung_text": RICHTUNG_TEXT[b["richtung"]],
                           "laender_mit_daten": sum(1 for iso in laender.ISO2 if werte[iso][b["key"]]["wert"]
                                                    is not None),
                           "quellen": quellen_liste})
    ergebnis = {}
    for iso in laender.ISO2:
        p, n = saeulen_punkte([werte[iso][b["key"]].get("punkte") for b in BEREICHE])
        n_daten = sum(1 for b in BEREICHE if werte[iso][b["key"]]["wert"] is not None)
        e = {"name": laender.NAME[iso], "punkte": p, "bereiche_mit_punkten": n, "bereiche_mit_daten": n_daten,
             "rang": None, "werte": werte[iso]}
        if p is None:
            e["grund"] = f"zu wenig Daten ({n}/{len(BEREICHE)})"
        ergebnis[iso] = e
    rangliste = sorted((e["punkte"], iso) for iso, e in ergebnis.items() if e["punkte"] is not None)
    rangliste.reverse()
    for p, iso in rangliste:                      # gleiche Punkte = gleicher Platz
        ergebnis[iso]["rang"] = 1 + sum(1 for q, _ in rangliste if q > p)
    abrufe = [q["abgerufen"] for q in quellen.values() if q.get("abgerufen")]
    return {
        "version": 1,
        "saeule": "lebensqualitaet",
        "titel": "Lebensqualität in 23 Bereichen",
        "hinweis": "Analyse aus amtlichen Statistiken, keine Anlage- oder Umzugsberatung. Fehlende Zahlen sind "
                   "„keine Daten“ – nichts ist geschätzt.",
        "erstellt": dt.datetime.now().isoformat(timespec="minutes"),
        "datenstand": max(abrufe) if abrufe else None,
        "offline": daten.ist_offline(),
        "formel": {"bereich": FORMEL_BEREICH, "saeule": FORMEL_SAEULE, "mindestens_bereiche": MIN_BEREICHE,
                   "mindestens_laender_je_bereich": MIN_LAENDER, "max_alter_jahre": MAX_ALTER_JAHRE,
                   "anzahl_bereiche": len(BEREICHE)},
        "bereiche": bereiche,
        "laender": ergebnis,
        "rangliste": [iso for _, iso in rangliste],
        "quellen": {s: {"text": q["text"], "url": q["url"], "info": q["info"], "abgerufen": q["abgerufen"]}
                    for s, q in quellen.items()},
    }


# ---------------------------------------------------------------- Start

def zusammenfassung(lq):
    zeilen = ["", "Bereich                                         Länder  Quelle (Zeitraum)"]
    for b in lq["bereiche"]:
        q = "; ".join(f"{g['quelle']} {g['datensatz']} ({', '.join(g['zeitraeume'][-2:])})" for g in b["quellen"])
        zeilen.append(f"{b['nr']:>2} {b['name'][:44]:<44} {b['laender_mit_daten']:>3}/30  {q[:110]}")
    zeilen.append("")
    for iso in laender.ISO2:
        e = lq["laender"][iso]
        p = laender.fmt(e["punkte"], 1) if e["punkte"] is not None else e.get("grund", "–")
        zeilen.append(f"  {iso} {e['name'][:24]:<24} {e['bereiche_mit_daten']:>2}/23  Punkte {p}"
                      + (f"  Rang {e['rang']}" if e["rang"] else ""))
    return "\n".join(zeilen)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if "--offline" in argv:
        daten.setze_offline(True)
    erzwingen = "--neu" in argv
    heute = laender.heute_datum()
    print("Lebensqualität in 23 Bereichen – Zahlen holen" + (" (offline)" if daten.ist_offline() else ""))
    quellen = hole_quellen(erzwingen=erzwingen, heute=heute)
    for s, q in quellen.items():
        if q["info"] not in ("speicher", "neu"):
            print(f"  ! {s}: {q['info']}")
    recherche, _ = laender.lade_recherche_laender(heute=heute)
    lq = baue_lq(quellen, recherche, heute)
    schreib_json(LQ_DATEI, lq)
    print(zusammenfassung(lq))
    print(f"\ngeschrieben: {os.path.relpath(LQ_DATEI, daten.ORDNER)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
