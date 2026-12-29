"""Zukunft in 23 Bereichen (Säule 3, siehe docs/drei_saeulen.md).

Länder (30 wie im Länder-Radar, 19 Bereiche):
  1–7   IMF World Economic Outlook (DataMapper-API): amtliche Prognosen bis 2030
  8–16  Eurostat (Bevölkerungsprojektion EUROPOP2023 und neueste amtliche Werte);
        wo Eurostat für ein Land fehlt (meist Vereinigtes Königreich), bei gleichem Begriff die Weltbank
  17–19 KI-Einschätzung aus recherche/laender/<land>.json (skeptiker-geprüft) – KEINE amtliche Zahl
Geldanlage (empfohlenes Paket, 4 Bereiche):
  20–23 aus ausgabe/empfehlung.json (paket.monte_carlo, paket.schlimmstes) – hier wird nichts neu gerechnet.

Punkte je Länder-Bereich: Rang-Perzentil unter den Ländern mit Daten (0–100, Richtung beachtet,
Inflation: Nähe zu 2 %). Zukunfts-Punkte eines Landes = Mittel der Bereiche mit Daten, nur wenn
mindestens 15 von 19 Bereichen Daten haben. Fehlt eine Zahl: null – nie schätzen.

Aufruf:  python bereich_zukunft.py            (lädt, Speicher 7 Tage in cache/laender/zukunft_*.json)
         python bereich_zukunft.py --offline  (nur aus dem Speicher)
Ergebnis: laender/zukunft.json
"""
import argparse
import concurrent.futures as cf
import datetime as dt
import json
import os
import re
import sys

import daten
import laender
from daten import lies_json, schreib_json

ZUKUNFT_DATEI = os.path.join(laender.LAENDER_ORDNER, "zukunft.json")
EMPFEHLUNG_DATEI = os.path.join(daten.AUSGABE, "empfehlung.json")
SZENARIEN_DATEI = os.path.join(daten.AUSGABE, "szenarien.json")

MINDESTENS = 15                  # Bereiche mit Daten (von 19), sonst kein Zukunfts-Wert
PROGNOSE_JAHRE = (2027, 2028, 2029, 2030)
ZIELJAHR = 2030
PPP_BASIS = 2025                 # Wohlstand je Kopf: Veränderung 2025 -> 2030
PROJ_BASIS, PROJ_ZIEL = 2025, 2050
MAX_ALTER = 5                    # neueste amtliche Werte: älter als (Jahr heute − 5) zählen nicht
INFLATION_ZIEL = 2.0
KI_HINWEIS = "KI-Einschätzung, keine amtliche Zahl"

IMF_ABFRAGE = "?periods=" + ",".join(str(j) for j in range(PPP_BASIS, ZIELJAHR + 1))
IMF_INDIKATOREN_URL = "https://www.imf.org/external/datamapper/api/v1/indicators"
IMF_SEITE = "https://www.imf.org/external/datamapper/{code}@WEO"
EUROSTAT_SEITE = "https://ec.europa.eu/eurostat/databrowser/view/{ds}/default/table?lang=en"
WELTBANK_SEITE = "https://data.worldbank.org/indicator/{code}"

# ---------------------------------------------------------------- die 23 Bereiche
# art: amtlich | ki | paket.  richtung: hoch_gut | niedrig_gut | nahe_2
# imf: (code, rechnung)  rechnung: mittel (Ø 2027–2030) | ziel (Wert 2030) | wachstum (2025 -> 2030 in %)
# eurostat: (datensatz, filter, rechnung)  rechnung: neueste | projektion_ziel | projektion_aenderung
# weltbank: Ersatz-Quelle nur bei gleichem Begriff (hinweis sagt, was abweicht)

BEREICHE = [
    {"nr": 1, "key": "wachstum", "name": "Wirtschaftswachstum, Prognose Ø 2027–2030", "einheit": "% pro Jahr",
     "richtung": "hoch_gut", "art": "amtlich", "imf": ("NGDP_RPCH", "mittel"),
     "hilfe": "Um wie viel die Wirtschaft (BIP, preisbereinigt) laut IWF-Prognose in den Jahren 2027 bis 2030 "
              "im Durchschnitt pro Jahr wächst."},
    {"nr": 2, "key": "inflation", "name": "Inflation, Prognose Ø 2027–2030", "einheit": "% pro Jahr",
     "richtung": "nahe_2", "art": "amtlich", "imf": ("PCPIPCH", "mittel"),
     "hilfe": "Erwartete Teuerung (Verbraucherpreise) 2027–2030. Am besten sind etwa 2 % – das Ziel der "
              "Zentralbanken. Zu viel und zu wenig (Deflation) sind beide schlecht."},
    {"nr": 3, "key": "arbeitslosigkeit", "name": "Arbeitslosigkeit, Prognose 2030", "einheit": "%",
     "richtung": "niedrig_gut", "art": "amtlich", "imf": ("LUR", "ziel"),
     "hilfe": "Erwarteter Anteil der Arbeitslosen an allen Erwerbspersonen im Jahr 2030 (IWF)."},
    {"nr": 4, "key": "schulden", "name": "Staatsschulden, Prognose 2030", "einheit": "% des BIP",
     "richtung": "niedrig_gut", "art": "amtlich", "imf": ("GGXWDG_NGDP", "ziel"),
     "hilfe": "Bruttoschulden des Staates im Verhältnis zur Wirtschaftsleistung im Jahr 2030 (IWF-Prognose)."},
    {"nr": 5, "key": "haushalt", "name": "Haushaltssaldo, Prognose 2030", "einheit": "% des BIP",
     "richtung": "hoch_gut", "art": "amtlich", "imf": ("GGXCNL_NGDP", "ziel"),
     "hilfe": "Einnahmen minus Ausgaben des Staates 2030. Minus = der Staat macht neue Schulden."},
    {"nr": 6, "key": "leistungsbilanz", "name": "Leistungsbilanz, Prognose 2030", "einheit": "% des BIP",
     "richtung": "hoch_gut", "art": "amtlich", "imf": ("BCA_NGDPD", "ziel"),
     "hilfe": "Plus = das Land verdient mit dem Ausland mehr als es ausgibt (Exporte, Erträge)."},
    {"nr": 7, "key": "wohlstand", "name": "Wohlstand je Kopf: Wachstum 2025–2030", "einheit": "% gesamt",
     "richtung": "hoch_gut", "art": "amtlich", "imf": ("PPPPC", "wachstum"),
     "hilfe": "Um wie viel Prozent das BIP pro Kopf (in Kaufkraft, internationale Dollar) von 2025 bis 2030 "
              "laut IWF steigt. Laufende Preise: die Dollar-Teuerung steckt mit drin, sie ist für alle Länder "
              "gleich – die Rangfolge zeigt also das echte Wachstum."},
    {"nr": 8, "key": "bevoelkerung", "name": "Bevölkerung 2050 gegenüber 2025", "einheit": "% Veränderung",
     "richtung": "hoch_gut", "art": "amtlich",
     "eurostat": ("proj_23np", {"projection": "BSL", "sex": "T", "age": "TOTAL", "unit": "PER"},
                  "projektion_aenderung"),
     "hilfe": "Amtliche Bevölkerungsprojektion (EUROPOP2023, Grundvariante): wie stark die Bevölkerung bis 2050 "
              "wächst oder schrumpft. Schrumpfen ist ein Risiko für Wirtschaft und Renten."},
    {"nr": 9, "key": "alterung", "name": "Alterung: Ältere je 100 Erwerbsfähige 2050", "einheit": "je 100",
     "richtung": "niedrig_gut", "art": "amtlich",
     "eurostat": ("proj_23ndbi", {"indic_de": "OLDDEP1", "projection": "BSL"}, "projektion_ziel"),
     "hilfe": "Menschen ab 65 Jahren je 100 Menschen von 15 bis 64 Jahren im Jahr 2050 (EUROPOP2023). "
              "Je höher, desto weniger Beitragszahler je Rentner."},
    {"nr": 10, "key": "geburtenrate", "name": "Geburtenrate", "einheit": "Kinder je Frau",
     "richtung": "hoch_gut", "art": "amtlich",
     "eurostat": ("tps00199", {"indic_de": "TOTFERRT"}, "neueste"),
     "weltbank": ("SP.DYN.TFRT.IN", "Weltbank (Daten der Statistikämter/UN), gleicher Begriff"),
     "hilfe": "Durchschnittliche Zahl der Kinder je Frau (zusammengefasste Geburtenziffer). "
              "Etwa 2,1 hält die Bevölkerung ohne Zuwanderung stabil."},
    {"nr": 11, "key": "zuwanderung", "name": "Netto-Zuwanderung je 1.000 Einwohner", "einheit": "je 1.000",
     "richtung": "hoch_gut", "art": "amtlich",
     "eurostat": ("tps00019", {"indic_de": "CNMIGRATRT"}, "neueste"),
     "hilfe": "Zuzüge minus Fortzüge je 1.000 Einwohner (Eurostat, inkl. statistischer Bereinigung). Neutral "
              "gemeint; Punkte: mehr = besser, weil Zuwanderung Arbeitskräfte bringt."},
    {"nr": 12, "key": "forschung", "name": "Forschung & Entwicklung", "einheit": "% des BIP",
     "richtung": "hoch_gut", "art": "amtlich",
     "eurostat": ("rd_e_gerdtot", {"sectperf": "TOTAL", "unit": "PC_GDP"}, "neueste"),
     "weltbank": ("GB.XPD.RSDV.GD.ZS", "Weltbank (UNESCO-Institut für Statistik), gleicher Begriff (GERD)"),
     "hilfe": "Alle Ausgaben für Forschung und Entwicklung (Staat, Firmen, Hochschulen) im Verhältnis zur "
              "Wirtschaftsleistung."},
    {"nr": 13, "key": "erneuerbare", "name": "Erneuerbare Energie (Anteil)", "einheit": "%",
     "richtung": "hoch_gut", "art": "amtlich",
     "eurostat": ("nrg_ind_ren", {"nrg_bal": "REN", "unit": "PC"}, "neueste"),
     "weltbank": ("EG.FEC.RNEW.ZS", "Weltbank (IEA/IRENA/UN): Anteil am Endenergieverbrauch – Eurostat misst "
                                    "am Brutto-Endenergieverbrauch, leicht andere Abgrenzung"),
     "hilfe": "Anteil erneuerbarer Energie (Wind, Sonne, Wasser, Biomasse) am gesamten Energieverbrauch."},
    {"nr": 14, "key": "energieimport", "name": "Energie-Abhängigkeit vom Import", "einheit": "%",
     "richtung": "niedrig_gut", "art": "amtlich",
     "eurostat": ("nrg_ind_id", {"siec": "TOTAL", "unit": "PC"}, "neueste"),
     "weltbank": ("EG.IMP.CONS.ZS", "Weltbank (IEA): Netto-Energieimporte in % des Energieverbrauchs – "
                                    "ähnlicher Begriff wie Eurostat (Netto-Importe / Bruttoverfügbarkeit)"),
     "hilfe": "Welcher Anteil der Energie netto aus dem Ausland kommt. Negativ = das Land exportiert Energie."},
    {"nr": 15, "key": "digital", "name": "Digitale Fähigkeiten (mind. Grundkenntnisse)", "einheit": "% der 16–74-J.",
     "richtung": "hoch_gut", "art": "amtlich",
     "eurostat": ("tepsr_sp410", {"ind_type": "IND_TOTAL", "indic_is": "I_DSK2_BAB", "unit": "PC_IND"}, "neueste"),
     "hilfe": "Anteil der Menschen von 16 bis 74 Jahren mit mindestens grundlegenden digitalen Fähigkeiten."},
    {"nr": 16, "key": "hochschule", "name": "Junge Erwachsene mit Hochschulabschluss", "einheit": "% der 25–34-J.",
     "richtung": "hoch_gut", "art": "amtlich",
     "eurostat": ("edat_lfse_03", {"sex": "T", "age": "Y25-34", "isced11": "ED5-8", "unit": "PC"}, "neueste"),
     "hilfe": "Anteil der 25- bis 34-Jährigen mit Hochschul- oder gleichwertigem Abschluss (ISCED 5–8)."},
    {"nr": 17, "key": "ki_stabilitaet", "name": "Politische Stabilität (KI-Einschätzung)", "einheit": "1–5",
     "richtung": "hoch_gut", "art": "ki", "ki_feld": "politische_stabilitaet",
     "hilfe": "Einschätzung der Recherche-Agenten (1 = sehr instabil, 5 = sehr stabil), vom Skeptiker geprüft. "
              "Keine amtliche Zahl."},
    {"nr": 18, "key": "ki_ausblick", "name": "Wirtschaftsausblick (KI-Einschätzung)", "einheit": "−2 bis +2",
     "richtung": "hoch_gut", "art": "ki", "ki_feld": "wirtschaftsausblick",
     "hilfe": "Einschätzung der Recherche-Agenten (−2 = deutlich negativ, +2 = deutlich positiv), vom Skeptiker "
              "geprüft. Keine amtliche Zahl."},
    {"nr": 19, "key": "ki_frieden", "name": "Sozialer Frieden (KI-Einschätzung)", "einheit": "1–5",
     "richtung": "hoch_gut", "art": "ki", "ki_feld": "sozialer_frieden",
     "hilfe": "Einschätzung der Recherche-Agenten (1 = viele Konflikte/Streiks, 5 = sehr ruhig), vom Skeptiker "
              "geprüft. Keine amtliche Zahl."},
    {"nr": 20, "key": "paket_mittel", "name": "Simulation 5 Jahre, mittlerer Fall", "einheit": "Faktor",
     "richtung": "hoch_gut", "art": "paket",
     "hilfe": "Was aus 1 € nach 5 Jahren in der Hälfte der 5.000 simulierten Verläufe mindestens wird (Median)."},
    {"nr": 21, "key": "paket_schlecht", "name": "Simulation 5 Jahre, schlechter Fall (5 %)", "einheit": "Faktor",
     "richtung": "hoch_gut", "art": "paket",
     "hilfe": "Nur in 5 von 100 simulierten Verläufen ist das Ergebnis nach 5 Jahren schlechter als dieser Wert."},
    {"nr": 22, "key": "paket_verlust", "name": "Wahrscheinlichkeit für Verlust nach 5 Jahren", "einheit": "%",
     "richtung": "niedrig_gut", "art": "paket",
     "hilfe": "Anteil der simulierten Verläufe, die nach 5 Jahren unter dem Startbetrag liegen."},
    {"nr": 23, "key": "paket_stress", "name": "Schlimmstes Krisen-Szenario (Stresstest)", "einheit": "%",
     "richtung": "hoch_gut", "art": "paket",
     "hilfe": "Der größte Verlust des Pakets in den nachgespielten Krisen (z. B. Corona-Crash) und "
              "angenommenen Schocks (Aktien −35 %, Zinsen +2 Prozentpunkte, Krypto −70 %)."},
]
B = {b["key"]: b for b in BEREICHE}
LAND_BEREICHE = [b for b in BEREICHE if b["art"] != "paket"]
PAKET_BEREICHE = [b for b in BEREICHE if b["art"] == "paket"]

FORMEL = {
    "punkte": "Punkte je Bereich = 100 × (Rang − 1) / (n − 1); n = Länder mit Daten in diesem Bereich, Rang 1 = "
              "schlechtester Wert (bei 'weniger ist besser' umgedreht); gleiche Werte bekommen den mittleren Rang; "
              "nur 1 Land mit Daten = 50 Punkte.",
    "inflation": "Bereich 2 (Inflation): Rang nach Abstand zu 2 % – je näher an 2 %, desto mehr Punkte "
                 "(|Inflation − 2| klein = gut).",
    "land": f"Zukunfts-Punkte eines Landes = Mittel der Punkte der Bereiche 1–19 mit Daten, nur wenn mindestens "
            f"{MINDESTENS} von 19 Bereichen Daten haben, sonst null ('zu wenig Daten (n/19)').",
    "fehlende_daten": "Fehlt eine Zahl, bleibt sie null (grau 'keine Daten'); nichts wird geschätzt oder von "
                      "anderen Ländern abgeleitet.",
    "alter": f"Neueste amtliche Werte (Bereiche 10–16) zählen nur, wenn sie aus dem Jahr (heute − {MAX_ALTER}) "
             f"oder neuer sind.",
    "ki": f"Bereiche 17–19: {KI_HINWEIS}; zählen nur, wenn die Recherche vom Skeptiker geprüft ist und "
          f"gültige Quellen hat.",
    "rundung": "IMF DataMapper liefert die Jahreswerte auf 0,1 gerundet; Mittelwerte (Bereiche 1–2) können darum "
               "um bis zu 0,05 Prozentpunkte von der ungerundeten WEO-Datenbank abweichen "
               "(siehe docs/plausibilitaet_zukunft.md).",
    "geldanlage": "Bereiche 20–23 gelten für das empfohlene Paket (nicht je Land) und bekommen keine Länder-Punkte.",
}
MIN_MAX_HINWEIS = "Analyse, keine Anlageberatung, keine Garantie. Prognosen können sich deutlich ändern."


# ---------------------------------------------------------------- Abruf-Aufträge

def eurostat_url(ds, filter_, rechnung, heute):
    teile = ["format=JSON", "lang=EN"] + [f"{a}={b}" for a, b in filter_.items()]
    teile += [f"geo={x[2]}" for x in laender.LAENDER]
    if rechnung.startswith("projektion"):
        teile += [f"time={PROJ_BASIS}", f"time={PROJ_ZIEL}"]
    else:
        teile.append(f"sinceTimePeriod={heute.year - MAX_ALTER - 3}")
    return laender.EUROSTAT_BASIS + ds + "?" + "&".join(teile)


def imf_reihen(roh, code):
    """IMF DataMapper -> {iso2: {jahr: wert}} (nur die 30 Länder, Prognosen bleiben drin)."""
    reihe = ((roh or {}).get("values") or {}).get(code) if isinstance(roh, dict) else None
    if not isinstance(reihe, dict):
        raise ValueError("keine IMF-Daten")
    aus = {}
    for iso3, jahre in reihe.items():
        iso = laender.ISO3_ZU_ISO.get(iso3)
        if not iso or not isinstance(jahre, dict):
            continue
        werte = {str(j): laender.zahl(w) for j, w in jahre.items()
                 if re.fullmatch(r"\d{4}", str(j)) and int(j) >= PPP_BASIS - 1}
        werte = {j: w for j, w in werte.items() if w is not None}
        if werte:
            aus[iso] = werte
    if not aus:
        raise ValueError("IMF-Antwort ohne eines der 30 Länder")
    return aus


def imf_metadaten(roh):
    ind = (roh or {}).get("indicators") if isinstance(roh, dict) else None
    if not isinstance(ind, dict):
        raise ValueError("keine IMF-Indikatorliste")
    codes = {b["imf"][0] for b in BEREICHE if "imf" in b}
    return {c: {k: ind[c].get(k) for k in ("label", "source", "unit", "last-modified")}
            for c in codes if isinstance(ind.get(c), dict)}


def weltbank_reihe(roh):
    """Weltbank -> {iso2: {zeit, wert}} – nutzt den Parser aus laender.py."""
    return laender.weltbank_werte(roh)


def auftraege(heute):
    """Liste (schluessel, holen, beschreibung). Speicher-Schlüssel beginnen mit 'zukunft_'."""
    aus = []
    for b in BEREICHE:
        if "imf" in b:
            code = b["imf"][0]
            url = laender.IMF_URL.format(code=code) + IMF_ABFRAGE
            aus.append((f"zukunft_imf_{code}",
                        (lambda u=url, c=code: (imf_reihen(json.loads(laender._hole_text(u)), c), u)),
                        f"IMF World Economic Outlook {code}"))
        if "eurostat" in b:
            ds, filter_, rechnung = b["eurostat"]
            url = eurostat_url(ds, filter_, rechnung, heute)
            aus.append((f"zukunft_eurostat_{ds}",
                        (lambda u=url: (laender.jsonstat_werte(daten.hole_url(u, versuche=2)), u)),
                        f"Eurostat {ds}"))
        if "weltbank" in b:
            code = b["weltbank"][0]
            url = laender.WELTBANK_BASIS.format(laender=";".join(laender.ISO2), code=code,
                                                von=heute.year - MAX_ALTER - 3, bis=heute.year)
            aus.append((f"zukunft_weltbank_{code}",
                        (lambda u=url: (weltbank_reihe(daten.hole_url(u, versuche=2)), u)),
                        f"Weltbank {code}"))
    aus.append(("zukunft_imf_indikatoren",
                (lambda: (imf_metadaten(json.loads(laender._hole_text(IMF_INDIKATOREN_URL))), IMF_INDIKATOREN_URL)),
                "IMF DataMapper: Indikator-Beschreibung (WEO-Ausgabe)"))
    return aus


def hole_quellen(erzwingen=False, heute=None, parallel=4):
    heute = heute or laender.heute_datum()
    os.makedirs(laender.CACHE_L, exist_ok=True)
    erg = {}
    with cf.ThreadPoolExecutor(max_workers=max(1, parallel)) as pool:
        laufend = [(s, t, pool.submit(laender.mit_speicher, s, h, erzwingen, heute)) for s, h, t in auftraege(heute)]
        for s, t, f in laufend:
            d, info, abgerufen, url = f.result()
            erg[s] = {"daten": d, "info": info, "abgerufen": abgerufen, "url": url, "text": t}
    return erg


# ---------------------------------------------------------------- Werte je Land und Bereich

def _leer(b, grund, quelle=None, code=None):
    return {"wert": None, "punkte": None, "grund": grund, "quelle": quelle, "code": code, "periode": None,
            "einheit": b["einheit"], "richtung": b["richtung"], "art": b["art"]}


def _imf_wert(quellen, b, iso):
    code, rechnung = b["imf"]
    meta = ((quellen.get("zukunft_imf_indikatoren") or {}).get("daten") or {}).get(code) or {}
    quelle = "IMF " + (meta.get("source") or "World Economic Outlook")
    q = quellen.get(f"zukunft_imf_{code}") or {}
    if q.get("daten") is None:
        return _leer(b, f"IMF {code} {q.get('info', 'fehlt')}", quelle, code)
    reihe = q["daten"].get(iso) if isinstance(q["daten"], dict) else None
    reihe = {str(j): laender.zahl(w) for j, w in (reihe or {}).items()}
    if rechnung == "mittel":
        werte = [reihe.get(str(j)) for j in PROGNOSE_JAHRE]
        if any(w is None for w in werte):
            return _leer(b, f"IMF {code}: nicht alle Jahre {PROGNOSE_JAHRE[0]}–{PROGNOSE_JAHRE[-1]} vorhanden",
                         quelle, code)
        wert, periode = sum(werte) / len(werte), f"Ø {PROGNOSE_JAHRE[0]}–{PROGNOSE_JAHRE[-1]}"
    elif rechnung == "ziel":
        wert, periode = reihe.get(str(ZIELJAHR)), str(ZIELJAHR)
        if wert is None:
            return _leer(b, f"IMF {code}: kein Wert für {ZIELJAHR}", quelle, code)
    else:   # wachstum
        a, z = reihe.get(str(PPP_BASIS)), reihe.get(str(ZIELJAHR))
        if a is None or z is None or a <= 0:
            return _leer(b, f"IMF {code}: Wert {PPP_BASIS} oder {ZIELJAHR} fehlt", quelle, code)
        wert, periode = (z / a - 1.0) * 100.0, f"{PPP_BASIS}–{ZIELJAHR}"
    return {"wert": round(wert, 3), "punkte": None, "quelle": quelle, "code": code, "periode": periode,
            "einheit": b["einheit"], "richtung": b["richtung"], "art": "amtlich", "prognose": True,
            "link": IMF_SEITE.format(code=code)}


def _eurostat_wert(quellen, b, iso, heute):
    ds, filter_, rechnung = b["eurostat"]
    quelle = f"Eurostat {ds}"
    q = quellen.get(f"zukunft_eurostat_{ds}") or {}
    if q.get("daten") is None:
        return None, f"Eurostat {ds} {q.get('info', 'fehlt')}"
    geo = next(x[2] for x in laender.LAENDER if x[0] == iso)
    eintraege = [e for e in q["daten"] if e.get("geo") == geo
                 and all(e.get("dims", {}).get(a, b_) == b_ for a, b_ in filter_.items())]
    extra = {"link": EUROSTAT_SEITE.format(ds=ds)}
    if rechnung.startswith("projektion"):
        jahr = {e["zeit"]: e for e in eintraege}
        z = jahr.get(str(PROJ_ZIEL))
        if rechnung == "projektion_ziel":
            if not z:
                return None, f"Eurostat {ds}: kein Wert für {PROJ_ZIEL}"
            w, periode = z["wert"], f"{PROJ_ZIEL} (EUROPOP2023, Grundvariante)"
        else:
            a = jahr.get(str(PROJ_BASIS))
            if not a or not z or a["wert"] <= 0:
                return None, f"Eurostat {ds}: Wert {PROJ_BASIS} oder {PROJ_ZIEL} fehlt"
            w, periode = (z["wert"] / a["wert"] - 1.0) * 100.0, f"{PROJ_BASIS}–{PROJ_ZIEL} (EUROPOP2023, Grundvariante)"
        extra["prognose"] = True
        status = (z or {}).get("status")
    else:
        e = laender.neueste(eintraege).get(geo)
        if not e:
            return None, f"Eurostat {ds}: kein Wert"
        if (laender._jahr(e["zeit"]) or 0) < heute.year - MAX_ALTER:
            return None, f"Eurostat {ds}: neuester Wert von {e['zeit']} ist zu alt"
        w, periode, status = e["wert"], e["zeit"], e.get("status")
    erg = {"wert": round(w, 3), "punkte": None, "quelle": quelle, "code": ds, "periode": periode,
           "einheit": b["einheit"], "richtung": b["richtung"], "art": "amtlich", **extra}
    if status:
        erg["status"] = status
        erg["status_text"] = ", ".join(laender.STATUS_TEXT.get(c, c) for c in status)   # z. B. "ep"
    return erg, None


def _weltbank_wert(quellen, b, iso, heute):
    code, hinweis = b["weltbank"]
    q = quellen.get(f"zukunft_weltbank_{code}") or {}
    if q.get("daten") is None:
        return None, f"Weltbank {code} {q.get('info', 'fehlt')}"
    e = q["daten"].get(iso) if isinstance(q["daten"], dict) else None
    if not isinstance(e, dict) or laender.zahl(e.get("wert")) is None:
        return None, f"Weltbank {code}: kein Wert"
    if (laender._jahr(e.get("zeit")) or 0) < heute.year - MAX_ALTER:
        return None, f"Weltbank {code}: neuester Wert von {e.get('zeit')} ist zu alt"
    return {"wert": round(laender.zahl(e["wert"]), 3), "punkte": None, "quelle": f"Weltbank {code}", "code": code,
            "periode": str(e["zeit"]), "einheit": b["einheit"], "richtung": b["richtung"], "art": "amtlich",
            "hinweis": "Ersatz-Quelle, weil Eurostat für dieses Land keinen aktuellen Wert hat: " + hinweis,
            "link": WELTBANK_SEITE.format(code=code)}, None


def _amtlich_wert(quellen, b, iso, heute):
    """Eurostat zuerst; nur wenn dort kein (aktueller) Wert, die Weltbank-Ersatzquelle."""
    w, grund = _eurostat_wert(quellen, b, iso, heute)
    if w:
        return w
    gruende = [grund]
    if "weltbank" in b:
        w2, grund2 = _weltbank_wert(quellen, b, iso, heute)
        if w2:
            return w2
        gruende.append(grund2)
    return _leer(b, "; ".join(g for g in gruende if g), f"Eurostat {b['eurostat'][0]}", b["eurostat"][0])


def _ki_wert(recherche, b, iso):
    feld = b["ki_feld"]
    quelle = "RisikoWerk-Recherche-Agenten (recherche/laender), " + KI_HINWEIS
    datei = f"recherche/laender/{iso}.json"
    r = recherche.get(iso)
    if not r:
        return {**_leer(b, "keine gültige Recherche-Datei", quelle, f"bewertung.{feld}"), "ki": True,
                "ki_hinweis": KI_HINWEIS, "datei": datei}
    stand = r.get("stand")
    basis = {"quelle": quelle, "datei": datei, "code": f"bewertung.{feld}", "einheit": b["einheit"], "richtung": b["richtung"],
             "art": "ki", "ki": True, "ki_hinweis": KI_HINWEIS, "recherche_stand": stand,
             "geprueft_von_skeptiker": bool(r.get("geprueft_von_skeptiker")), "veraltet": bool(r.get("veraltet"))}
    w = laender.zahl((r.get("bewertung") or {}).get(feld))
    if not r.get("zaehlt"):
        return {**basis, "wert": None, "punkte": None, "periode": None,
                "grund": "Recherche nicht vom Skeptiker geprüft oder ohne gültige Quelle – zählt nicht"}
    if w is None:
        return {**basis, "wert": None, "punkte": None, "periode": None, "grund": f"bewertung.{feld} fehlt"}
    if not stand:
        return {**basis, "wert": None, "punkte": None, "periode": None, "grund": "Recherche ohne gültiges Datum"}
    return {**basis, "wert": w, "punkte": None, "periode": stand}


# ---------------------------------------------------------------- Punkte (Rang-Perzentil)

def rang_punkte(werte, richtung):
    """{iso: wert|None} -> {iso: punkte|None}. Rang-Perzentil 0–100 unter den Ländern mit Wert,
    gleiche Werte = mittlerer Rang. richtung: hoch_gut | niedrig_gut | nahe_2."""
    gut = {}
    for iso, w in werte.items():
        w = laender.zahl(w)
        if w is None:
            continue
        if richtung == "hoch_gut":
            gut[iso] = w
        elif richtung == "niedrig_gut":
            gut[iso] = -w
        elif richtung == "nahe_2":
            gut[iso] = -abs(w - INFLATION_ZIEL)
        else:
            raise ValueError(f"unbekannte Richtung {richtung}")
    aus = {iso: None for iso in werte}
    n = len(gut)
    if n == 0:
        return aus
    if n == 1:
        aus[next(iter(gut))] = 50.0
        return aus
    sortiert = sorted(gut.values())
    for iso, g in gut.items():
        # mittlerer Rang (1-basiert) bei Gleichstand; auf 9 Stellen gerundet gegen Gleitkomma-Rauschen
        unter = sum(1 for x in sortiert if round(x, 9) < round(g, 9))
        gleich = sum(1 for x in sortiert if round(x, 9) == round(g, 9))
        rang = unter + (gleich + 1) / 2.0
        aus[iso] = round(100.0 * (rang - 1) / (n - 1), 1)
    return aus


def land_score(bereiche):
    """{key: zelle} -> (score|None, anzahl, grund|None) aus den 19 Länder-Bereichen."""
    punkte = [z["punkte"] for k, z in bereiche.items()
              if k in B and B[k]["art"] != "paket" and laender.zahl(z.get("punkte")) is not None]
    n = len(punkte)
    if n < MINDESTENS:
        return None, n, f"zu wenig Daten ({n}/{len(LAND_BEREICHE)})"
    return round(sum(punkte) / n, 1), n, None


# ---------------------------------------------------------------- Geldanlage (empfohlenes Paket)

PAKET_BENOETIGT = {
    "paket_mittel": "empfehlung.json → paket.monte_carlo.p50",
    "paket_schlecht": "empfehlung.json → paket.monte_carlo.p5",
    "paket_verlust": "empfehlung.json → paket.monte_carlo.verlust_wahrscheinlichkeit",
    "paket_stress": "empfehlung.json → paket.schlimmstes (aus paket.historisch + paket.hypothetisch)",
}


def baue_geldanlage(empfehlung, szenarien=None):
    """Bereiche 20–23 aus der gespeicherten Paket-Simulation. Fehlt etwas: null + was nötig wäre."""
    emp = empfehlung if isinstance(empfehlung, dict) else {}
    paket = emp.get("paket") if isinstance(emp.get("paket"), dict) else {}
    mc = paket.get("monte_carlo") if isinstance(paket.get("monte_carlo"), dict) else {}
    einst = (szenarien or {}).get("monte_carlo_einstellungen") if isinstance(szenarien, dict) else None
    einst = einst if isinstance(einst, dict) else {}
    start = laender.zahl(einst.get("startbetrag_eur"))
    jahre = laender.zahl(einst.get("jahre"))
    stand = emp.get("stand")
    basis = f"Kurse ab {mc.get('basis_von')}" if mc.get("basis_von") else None
    periode = f"{int(jahre) if jahre else 5} Jahre ab {stand}" if stand else None
    teile = [{"ticker": e.get("ticker"), "name": e.get("name"), "anteil_prozent": e.get("anteil_prozent")}
             for e in emp.get("empfehlungen") or [] if isinstance(e, dict)]
    vergleich_mc = (((szenarien or {}).get("anlagen") or {}).get("IWDA.AS") or {}).get("monte_carlo") \
        if isinstance(szenarien, dict) else None
    vergleich_mc = vergleich_mc if isinstance(vergleich_mc, dict) else {}

    def zelle(b, wert, roh_feld, extra=None):
        q = "RisikoWerk-Simulation (ausgabe/empfehlung.json)"
        if wert is None:
            return {"wert": None, "punkte": None, "quelle": q, "code": roh_feld, "periode": None,
                    "einheit": b["einheit"], "richtung": b["richtung"], "art": "paket",
                    "grund": f"nicht gespeichert – nötig wäre: {PAKET_BENOETIGT[b['key']]}"}
        z = {"wert": wert, "punkte": None, "quelle": q, "code": roh_feld, "periode": periode,
             "einheit": b["einheit"], "richtung": b["richtung"], "art": "paket", "rechenbasis": basis}
        z.update(extra or {})
        return z

    aus = {}
    for key, feld in (("paket_mittel", "p50"), ("paket_schlecht", "p5")):
        w = laender.zahl(mc.get(feld))
        extra = {}
        if w is not None:
            w = round(w, 4)
            extra["veraenderung_prozent"] = round((w - 1.0) * 100.0, 1)
            if start:
                extra["euro_aus_start"] = round(w * start)
                extra["startbetrag_eur"] = start
            v = laender.zahl(vergleich_mc.get(feld))
            if v is not None:
                extra["vergleich_msci_world"] = {"wert": round(v, 4), "ticker": "IWDA.AS",
                                                 "quelle": "ausgabe/szenarien.json → anlagen.IWDA.AS.monte_carlo"}
        aus[key] = zelle(B[key], w, f"paket.monte_carlo.{feld}", extra)
    w = laender.zahl(mc.get("verlust_wahrscheinlichkeit"))
    extra = {}
    if w is not None:
        v = laender.zahl(vergleich_mc.get("verlust_wahrscheinlichkeit"))
        if v is not None:
            extra["vergleich_msci_world"] = {"wert": round(v * 100.0, 2), "ticker": "IWDA.AS",
                                             "quelle": "ausgabe/szenarien.json → anlagen.IWDA.AS.monte_carlo"}
    aus["paket_verlust"] = zelle(B["paket_verlust"], None if w is None else round(w * 100.0, 2),
                                 "paket.monte_carlo.verlust_wahrscheinlichkeit", extra)
    sch = paket.get("schlimmstes") if isinstance(paket.get("schlimmstes"), dict) else {}
    w = laender.zahl(sch.get("wert"))
    extra = {}
    if w is not None:
        alle = {}
        for n, v in (paket.get("historisch") or {}).items():
            vv = laender.zahl((v or {}).get("tiefpunkt") if isinstance(v, dict) else v)
            if vv is not None:
                alle[n] = round(vv * 100.0, 1)
        for n, v in (paket.get("hypothetisch") or {}).items():
            vv = laender.zahl(v)
            if vv is not None:
                alle[n] = round(vv * 100.0, 1)
        extra = {"szenario": sch.get("name"), "alle_szenarien_prozent": alle}
    z = zelle(B["paket_stress"], None if w is None else round(w * 100.0, 1), "paket.schlimmstes", extra)
    if w is not None:
        z["periode"] = "Stresstest (historische Krisen + angenommene Schocks)" + (f", Stand {stand}" if stand else "")
    aus["paket_stress"] = z
    fehlt = [{"bereich": B[k]["nr"], "key": k, "noetig": PAKET_BENOETIGT[k]} for k, z in aus.items()
             if z["wert"] is None]
    return {"stand": stand, "profil": emp.get("profil"), "paket": teile,
            "simulation": {"pfade": mc.get("pfade"), "jahre": jahre, "startbetrag_eur": start,
                           "basis_von": mc.get("basis_von")} if mc else None,
            "bereiche": aus, "fehlt": fehlt,
            "hinweis": "Simulation aus vergangenen Kursen (Block-Bootstrap) – keine Prognose, keine Garantie. "
                       "Keine Länder-Punkte, weil es nur ein Paket gibt."}


# ---------------------------------------------------------------- alles zusammen

def baue_zukunft(quellen, recherche, empfehlung=None, szenarien=None, heute=None):
    heute = heute or laender.heute_datum()
    laender_aus = {}
    for iso in laender.ISO2:
        zellen = {}
        for b in LAND_BEREICHE:
            if "imf" in b:
                zellen[b["key"]] = _imf_wert(quellen, b, iso)
            elif "eurostat" in b:
                zellen[b["key"]] = _amtlich_wert(quellen, b, iso, heute)
            else:
                zellen[b["key"]] = _ki_wert(recherche or {}, b, iso)
        laender_aus[iso] = {"name": laender.NAME[iso], "bereiche": zellen}
    bereiche_info = []
    for b in LAND_BEREICHE:
        pkt = rang_punkte({iso: laender_aus[iso]["bereiche"][b["key"]]["wert"] for iso in laender.ISO2},
                          b["richtung"])
        for iso, p in pkt.items():
            laender_aus[iso]["bereiche"][b["key"]]["punkte"] = p
    for iso, l in laender_aus.items():
        score, n, grund = land_score(l["bereiche"])
        l["zukunft_punkte"] = score
        l["anzahl_mit_daten"] = n
        l["grund"] = grund
    geld = baue_geldanlage(empfehlung, szenarien)
    for b in BEREICHE:
        info = {k: b[k] for k in ("nr", "key", "name", "einheit", "richtung", "art", "hilfe")}
        info["gruppe"] = "geldanlage" if b["art"] == "paket" else "land"
        if b["art"] == "paket":
            z = geld["bereiche"][b["key"]]
            info.update({"quelle": z["quelle"], "code": z["code"], "periode": z.get("periode"),
                         "mit_daten": 1 if z["wert"] is not None else 0})
        else:
            zellen = [laender_aus[iso]["bereiche"][b["key"]] for iso in laender.ISO2]
            mit = [z for z in zellen if z["wert"] is not None]
            info["mit_daten"] = len(mit)
            info["von"] = len(zellen)
            info["quellen_benutzt"] = sorted({z["quelle"] for z in mit})
            info["perioden"] = sorted({z["periode"] for z in mit})
            if "imf" in b:
                info["code"] = b["imf"][0]
            elif "eurostat" in b:
                info["code"] = b["eurostat"][0]
                if "weltbank" in b:
                    info["ersatz_code"] = b["weltbank"][0]
            else:
                info["code"] = f"bewertung.{b['ki_feld']}"
                info["ki_hinweis"] = KI_HINWEIS
        bereiche_info.append(info)
    rang = sorted((iso for iso in laender.ISO2 if laender_aus[iso]["zukunft_punkte"] is not None),
                  key=lambda i: (-laender_aus[i]["zukunft_punkte"], laender.NAME[i]))
    abrufe = [q["abgerufen"] for q in quellen.values() if q.get("abgerufen")]
    return {
        "titel": "Zukunft in 23 Bereichen",
        "hinweis": MIN_MAX_HINWEIS,
        "erstellt": dt.datetime.now().isoformat(timespec="minutes"),
        "datenstand": max(abrufe) if abrufe else None,
        "offline": daten.ist_offline(),
        "formel": FORMEL,
        "mindestens": MINDESTENS,
        "bereiche": bereiche_info,
        "quellen": {s: {"text": q.get("text"), "url": q.get("url"), "info": q.get("info"),
                        "abgerufen": q.get("abgerufen")} for s, q in quellen.items()},
        "laender": laender_aus,
        "rangliste": rang,
        "unter_schwelle": {iso: laender_aus[iso]["anzahl_mit_daten"] for iso in laender.ISO2
                           if laender_aus[iso]["zukunft_punkte"] is None},
        "geldanlage": geld,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="Zukunft in 23 Bereichen -> laender/zukunft.json")
    ap.add_argument("--offline", action="store_true", help="nur aus dem Speicher rechnen")
    ap.add_argument("--neu", action="store_true", help="Speicher ignorieren, alles neu laden")
    a = ap.parse_args(argv)
    if a.offline:
        daten.setze_offline(True)
    heute = laender.heute_datum()
    quellen = hole_quellen(erzwingen=a.neu and not a.offline, heute=heute)
    recherche, _ = laender.lade_recherche_laender(heute=heute)
    erg = baue_zukunft(quellen, recherche, lies_json(EMPFEHLUNG_DATEI), lies_json(SZENARIEN_DATEI), heute)
    schreib_json(ZUKUNFT_DATEI, erg)
    for s, q in quellen.items():
        if q["daten"] is None or not str(q["info"]).startswith(("speicher", "neu")):
            print(f"  Hinweis {s}: {q['info']}")
    print(f"Zukunft: {len(erg['rangliste'])} von {len(laender.ISO2)} Ländern mit Wert -> {ZUKUNFT_DATEI}")
    for b in erg["bereiche"]:
        print(f"  {b['nr']:>2} {b['name'][:48]:<48} {b.get('mit_daten')}/{b.get('von', 1)}")
    if erg["unter_schwelle"]:
        print("  zu wenig Daten:", ", ".join(f"{i} ({n}/19)" for i, n in erg["unter_schwelle"].items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
