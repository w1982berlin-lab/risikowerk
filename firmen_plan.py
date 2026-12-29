"""
Pläne der Firmen – Bereiche 24–27 (docs/firmen_radar.md, Abschnitt „Pläne der Firmen“).

Liest recherche/firmen_plan/<datei>.json, prüft das Format (falsche Werte -> weg, nie raten), rechnet Beträge mit
dem letzten Yahoo-Kurs in Euro um und baut vier Grafiken (reines HTML/CSS, keine Bibliothek):
  24 Ziel-Fahrplan    Ziele je Zieljahr, geteilt nach Status (auf Kurs / hinten / erreicht / unklar)
  25 Geld-Plan        geplante Investitionen, Forschung, Rückkauf, Dividende – Summe in Euro, je Art und je Branche
  26 Termine          die nächsten 6 Monate, je Monat
  27 Neue Standorte   wo die Firmen neu bauen – je Land (Anzahl + Euro)
Nur Anzeige. Kein Netz beim Rechnen (Kurse kommen aus dem Speicher von firmen.py), kein LLM.
"""
import collections
import datetime as dt
import json
import os
import re

from ergebnis import e, zahl

HIER = os.path.dirname(os.path.abspath(__file__))
PLAN_ORDNER = os.path.join(HIER, "recherche", "firmen_plan")

KATEGORIEN = {"umsatz": "Umsatz", "gewinn": "Gewinn", "marge": "Marge", "rendite": "Rendite", "wachstum": "Wachstum",
              "ki": "KI", "klima": "Klima", "produktion": "Produktion", "kunden": "Kunden",
              "rueckgabe": "Dividende + Rückkauf", "schulden": "Schulden", "sonstiges": "Sonstiges"}
STATUS = {"auf_kurs": "auf Kurs", "erreicht": "erreicht", "hinten": "hinten dran", "unklar": "unklar"}
STATUS_FOLGE = ("auf_kurs", "erreicht", "hinten", "unklar")
GELD_ART = {"investitionen": "Investitionen", "forschung": "Forschung", "rueckkauf": "Aktienrückkauf",
            "dividende": "Dividende", "firmenkauf": "Firmenkäufe"}
TERMIN_ART = {"zahlen": "Quartalszahlen", "kapitalmarkttag": "Kapitalmarkttag", "hauptversammlung": "Hauptversammlung",
              "produkt": "Produktstart", "werk": "Werk-Eröffnung", "zulassung": "Zulassung", "sonstiges": "Sonstiges"}
STANDORT_ART = {"werk": "Werk", "rechenzentrum": "Rechenzentrum", "forschung": "Forschung", "buero": "Büro",
                "mine": "Mine", "energie": "Energie", "sonstiges": "Sonstiges"}
STANDORT_STATUS = {"geplant": "geplant", "im_bau": "im Bau", "eroeffnet": "eröffnet"}
MONATE = ("Jan.", "Feb.", "März", "Apr.", "Mai", "Juni", "Juli", "Aug.", "Sep.", "Okt.", "Nov.", "Dez.")
JAHR_MIN, JAHR_MAX = 2025, 2060
# Ländernamen für die Standort-Grafik (ISO-2 -> Deutsch); fehlt eins, steht das Kürzel da
LAND_NAME = {
    "US": "USA", "CA": "Kanada", "MX": "Mexiko", "BR": "Brasilien", "AR": "Argentinien", "CL": "Chile", "PE": "Peru",
    "CO": "Kolumbien", "GY": "Guyana", "PR": "Puerto Rico", "DE": "Deutschland", "FR": "Frankreich", "GB": "Großbritannien",
    "IE": "Irland", "NL": "Niederlande", "BE": "Belgien", "LU": "Luxemburg", "CH": "Schweiz", "AT": "Österreich",
    "IT": "Italien", "ES": "Spanien", "PT": "Portugal", "DK": "Dänemark", "SE": "Schweden", "NO": "Norwegen",
    "FI": "Finnland", "PL": "Polen", "CZ": "Tschechien", "HU": "Ungarn", "RO": "Rumänien", "GR": "Griechenland",
    "TR": "Türkei", "RS": "Serbien", "SK": "Slowakei", "IS": "Island", "CN": "China", "HK": "Hongkong", "TW": "Taiwan",
    "JP": "Japan", "KR": "Südkorea", "IN": "Indien", "SG": "Singapur", "MY": "Malaysia", "TH": "Thailand",
    "VN": "Vietnam", "ID": "Indonesien", "PH": "Philippinen", "AU": "Australien", "NZ": "Neuseeland",
    "SA": "Saudi-Arabien", "AE": "Ver. Arab. Emirate", "QA": "Katar", "KW": "Kuwait", "OM": "Oman", "IL": "Israel",
    "EG": "Ägypten", "MA": "Marokko", "ZA": "Südafrika", "NG": "Nigeria", "KE": "Kenia", "GN": "Guinea",
    "MN": "Mongolei", "KZ": "Kasachstan", "PK": "Pakistan", "BD": "Bangladesch", "PG": "Papua-Neuguinea",
    "MZ": "Mosambik", "AO": "Angola", "NA": "Namibia", "GH": "Ghana", "CI": "Elfenbeinküste", "RU": "Russland",
    "UA": "Ukraine", "IQ": "Irak", "BH": "Bahrain", "DZ": "Algerien", "SN": "Senegal", "TZ": "Tansania", "ZM": "Sambia",
}


def datei_name(ticker):
    return re.sub(r"[^A-Za-z0-9]", "_", str(ticker)) + ".json"


def _iso(s):
    try:
        return dt.date.fromisoformat(str(s)[:10]).isoformat()
    except (TypeError, ValueError):
        return None


def _txt(x, n=300):
    return " ".join(str(x).split())[:n] if isinstance(x, (str, int, float)) and not isinstance(x, bool) else ""


def _int(x, lo=None, hi=None):
    if isinstance(x, bool) or not isinstance(x, (int, float)) or x != x:
        return None
    if isinstance(x, float) and not x.is_integer():
        return None
    x = int(x)
    if (lo is not None and x < lo) or (hi is not None and x > hi):
        return None
    return x


def _quelle(q):
    if not isinstance(q, dict):
        return None
    url = q.get("url") if isinstance(q.get("url"), str) else ""
    if not url.startswith(("https://", "http://")) or "news.google." in url or "bing.com/news" in url:
        return None
    return {"url": url.strip(), "titel": _txt(q.get("titel"), 200), "datum": _iso(q.get("datum"))}


def _waehrung(w):
    return w.upper() if isinstance(w, str) and re.fullmatch(r"[A-Za-z]{3}", w) else None


def pruefe(roh, heute=None):
    """Plan-Datei aufs Format bringen. Zeilen ohne gültige Quelle oder mit falschen festen Werten fallen weg."""
    if not isinstance(roh, dict):
        return None
    heute = heute or dt.date.today()
    aus = {"stand": _iso(roh.get("stand")), "ziele": [], "geld": [], "termine": [], "standorte": [], "verworfen": 0}

    def liste(k):
        return roh.get(k) if isinstance(roh.get(k), list) else []

    for z in liste("ziele"):
        q = _quelle((z or {}).get("quelle")) if isinstance(z, dict) else None
        jahr = _int(z.get("zieljahr"), JAHR_MIN, JAHR_MAX) if q else None
        if not q or not _txt(z.get("was")) or z.get("kategorie") not in KATEGORIEN or jahr is None:
            aus["verworfen"] += 1
            continue
        aus["ziele"].append({"was": _txt(z["was"], 160), "kategorie": z["kategorie"], "zieljahr": jahr,
                             "zielwert": _txt(z.get("zielwert"), 60), "kennzahl": _txt(z.get("kennzahl"), 80),
                             "status": z.get("status") if z.get("status") in STATUS else "unklar",
                             "status_grund": _txt(z.get("status_grund"), 240), "quelle": q})
    for g in liste("geld"):
        q = _quelle((g or {}).get("quelle")) if isinstance(g, dict) else None
        betrag = _int(g.get("betrag"), 1) if q else None
        if not q or g.get("art") not in GELD_ART or betrag is None or not _waehrung(g.get("waehrung")):
            aus["verworfen"] += 1
            continue
        aus["geld"].append({"art": g["art"], "betrag": betrag, "waehrung": _waehrung(g["waehrung"]),
                            "jahr": _int(g.get("jahr"), JAHR_MIN, JAHR_MAX), "zeitraum": _txt(g.get("zeitraum"), 60),
                            "text": _txt(g.get("text"), 240), "quelle": q})
    for t in liste("termine"):
        q = _quelle((t or {}).get("quelle")) if isinstance(t, dict) else None
        d = _iso(t.get("datum")) if q else None
        if not q or not d or t.get("art") not in TERMIN_ART or not _txt(t.get("was")):
            aus["verworfen"] += 1
            continue
        aus["termine"].append({"datum": d, "genau": t.get("genau") is not False, "art": t["art"],
                               "was": _txt(t["was"], 160), "quelle": q})
    for s in liste("standorte"):
        q = _quelle((s or {}).get("quelle")) if isinstance(s, dict) else None
        land = s.get("land") if q and isinstance(s.get("land"), str) and re.fullmatch(r"[A-Z]{2}", s.get("land")) else None
        if not q or not land or s.get("art") not in STANDORT_ART:
            aus["verworfen"] += 1
            continue
        betrag = _int(s.get("betrag"), 1)
        aus["standorte"].append({"land": land, "ort": _txt(s.get("ort"), 80), "art": s["art"],
                                 "betrag": betrag, "waehrung": _waehrung(s.get("waehrung")) if betrag else None,
                                 "jahr": _int(s.get("jahr"), 2020, JAHR_MAX),
                                 "status": s.get("status") if s.get("status") in STANDORT_STATUS else "geplant",
                                 "text": _txt(s.get("text"), 240), "quelle": q})
    sk = roh.get("skeptiker") if isinstance(roh.get("skeptiker"), dict) else {}
    aus["geprueft"] = sk.get("geprueft") is True
    return aus


def lade(tickers, ordner=None, heute=None):
    """ticker -> geprüfter Plan (oder fehlt im dict)."""
    ordner = ordner or PLAN_ORDNER
    aus = {}
    for t in tickers:
        p = os.path.join(ordner, datei_name(t))
        if not os.path.exists(p):
            continue
        try:
            with open(p, encoding="utf-8-sig") as f:
                plan = pruefe(json.load(f), heute)
        except (OSError, ValueError):
            continue
        if plan:
            aus[t] = plan
    return aus


def kurse_eur(waehrungen, offline=True):
    """Währung -> Einheiten je 1 EUR (letzter Kurs aus dem Speicher von firmen.py). Fehlt einer: Betrag ohne Euro."""
    try:
        import firmen
        fx, _ = firmen.lade_fx(set(waehrungen) - {"EUR"}, offline=offline)
        aus = {"EUR": 1.0}
        for w in waehrungen:
            k, _ = firmen.je_eur(fx, w)
            if k:
                aus[w] = k
        return aus
    except Exception:                       # Kurse fehlen -> nur Euro-Beträge zählen
        return {"EUR": 1.0}


def in_eur(betrag, waehrung, kurse):
    k = kurse.get(waehrung)
    return betrag / k if betrag and k else None


# ---------------------------------------------------------------- Zusammenfassen

_NUR_JAHR = re.compile(r"^(?:Geschäftsjahr|Kalenderjahr|Rest von|[1-4]\. Quartal) (20\d\d)\b")


def zeitraum_vorbei(g, heute):
    """True, wenn der Betrag nur für ein Jahr gilt, das (bis auf höchstens 7 Tage) vorbei ist.
    Nennt der Zeitraum ein späteres Jahr (z. B. „April 2026 – März 2027“), läuft er noch."""
    zr = g["zeitraum"] or ""
    m = _NUR_JAHR.match(zr)
    if not m:
        return False
    jahr = max(int(x) for x in re.findall(r"20\d\d", zr))
    return (dt.date(jahr, 12, 31) - heute).days <= 7


def zusammen(firmen, plaene, kurse, heute=None, monate=6):
    """firmen = firmen_seite.lade()["firmen"]; plaene = lade(...)."""
    heute = heute or dt.date.today()
    name = {f["ticker"]: f["name"] for f in firmen}
    branche = {f["ticker"]: f.get("branche_de") or "?" for f in firmen}
    # 24 Ziel-Fahrplan: je Zieljahr, Status gestapelt
    jahre = collections.defaultdict(collections.Counter)
    ziele_liste = []
    kat = collections.Counter()
    for t, p in plaene.items():
        for z in p["ziele"]:
            j = z["zieljahr"] if z["zieljahr"] <= 2035 else 2036          # 2036 = „später“
            jahre[j][z["status"]] += 1
            kat[z["kategorie"]] += 1
            ziele_liste.append({**z, "ticker": t, "name": name.get(t, t)})
    # 25 Geld-Plan: je Art und (Investitionen + Forschung) je Branche, in Euro; je Firma nur das nächste Jahr je Art
    geld_art, geld_branche, ohne_kurs = collections.Counter(), collections.Counter(), 0
    groesste_inv, vorbei = [], []
    for t, p in plaene.items():
        naechstes = {}
        for g in p["geld"]:
            if g["art"] == "firmenkauf":           # jeder Kauf ist ein eigenes Geschäft -> alle zählen, nie als Investition
                eur = in_eur(g["betrag"], g["waehrung"], kurse)
                if eur is None:
                    ohne_kurs += 1
                else:
                    geld_art["firmenkauf"] += eur
                continue
            if zeitraum_vorbei(g, heute):          # Jahr fast vorbei -> kein Plan mehr, nur als Hinweis
                eur = in_eur(g["betrag"], g["waehrung"], kurse)
                if eur is not None and g["art"] == "investitionen":
                    vorbei.append({"ticker": t, "name": name.get(t, t), "eur": eur, "zeitraum": g["zeitraum"]})
                continue
            j = g["jahr"] or 9999
            if g["art"] not in naechstes or j < (naechstes[g["art"]]["jahr"] or 9999):
                naechstes[g["art"]] = g
        for art, g in naechstes.items():
            eur = in_eur(g["betrag"], g["waehrung"], kurse)
            if eur is None:
                ohne_kurs += 1
                continue
            geld_art[art] += eur
            if art in ("investitionen", "forschung"):
                geld_branche[branche.get(t, "?")] += eur
            if art == "investitionen":
                groesste_inv.append({"ticker": t, "name": name.get(t, t), "eur": eur, "jahr": g["jahr"],
                                     "zeitraum": g["zeitraum"]})
    groesste_inv.sort(key=lambda x: -x["eur"])
    vorbei.sort(key=lambda x: -x["eur"])
    # 26 Termine: ab heute, die nächsten <monate> Monate
    start_j, start_m = heute.year, heute.month
    naechster = dt.date(heute.year + heute.month // 12, heute.month % 12 + 1, 1)
    if (naechster - heute).days <= 7:          # Monat fast vorbei -> Grafik beginnt mit dem nächsten Monat
        start_j, start_m = naechster.year, naechster.month
    ende_j, ende_m = start_j + (start_m - 1 + monate) // 12, (start_m - 1 + monate) % 12 + 1
    ende = dt.date(ende_j, ende_m, 1)
    termine = []
    for t, p in plaene.items():
        for x in p["termine"]:
            d = dt.date.fromisoformat(x["datum"])
            if heute <= d < ende:
                termine.append({**x, "ticker": t, "name": name.get(t, t)})
    termine.sort(key=lambda x: (x["datum"], x["name"]))
    je_monat = collections.OrderedDict()
    j, m = start_j, start_m
    for _ in range(monate):
        je_monat[(j, m)] = []
        j, m = (j + 1, 1) if m == 12 else (j, m + 1)
    for x in termine:
        d = dt.date.fromisoformat(x["datum"])
        if (d.year, d.month) in je_monat:
            je_monat[(d.year, d.month)].append(x)
    # 27 Standorte: je Land
    land = collections.defaultdict(lambda: {"anzahl": 0, "eur": 0.0, "firmen": set(), "arten": collections.Counter()})
    for t, p in plaene.items():
        for s in p["standorte"]:
            L = land[s["land"]]
            L["anzahl"] += 1
            L["firmen"].add(name.get(t, t))
            L["arten"][s["art"]] += 1
            eur = in_eur(s["betrag"], s["waehrung"], kurse) if s["betrag"] else None
            if eur:
                L["eur"] += eur
    laender = sorted(({"land": k, "anzahl": v["anzahl"], "eur": v["eur"] or None, "firmen": sorted(v["firmen"]),
                       "arten": v["arten"].most_common()} for k, v in land.items()),
                     key=lambda x: (-x["anzahl"], -(x["eur"] or 0), x["land"]))
    return {
        "firmen_mit_plan": len(plaene), "firmen_gesamt": len(firmen),
        "geprueft": sum(1 for p in plaene.values() if p["geprueft"]),
        "ziele": {"anzahl": len(ziele_liste), "jahre": {j: dict(c) for j, c in sorted(jahre.items())},
                  "kategorien": kat.most_common(), "liste": sorted(ziele_liste, key=lambda z: (z["zieljahr"], z["name"]))},
        "geld": {"art": dict(geld_art), "branche": geld_branche.most_common(), "groesste_inv": groesste_inv[:8], "vorbei": vorbei,
                 "ohne_kurs": ohne_kurs},
        "termine": {"anzahl": len(termine), "monate": [{"jahr": j, "monat": m, "liste": l} for (j, m), l in je_monat.items()]},
        "standorte": {"anzahl": sum(x["anzahl"] for x in laender), "laender": laender},
    }


# ---------------------------------------------------------------- HTML

STATUS_KLASSE = {"auf_kurs": "s-ok", "erreicht": "s-er", "hinten": "s-hi", "unklar": "s-un"}


def mrd(eur):
    if eur is None:
        return "–"
    if eur >= 1e12:
        return f"{zahl(eur / 1e12, 2)} Bio. €"
    if eur >= 1e9:
        return f"{zahl(eur / 1e9, 0 if eur >= 1e11 else 1)} Mrd. €"
    return f"{zahl(eur / 1e6, 0)} Mio. €"


def _leer(text):
    return f'<p class="leer">{e(text)}</p>'


def grafik_ziele(z):
    jahre = z["jahre"]
    if not jahre:
        return _leer("Noch keine Ziele gesammelt – die Agenten arbeiten daran.")
    hoch = max(sum(c.values()) for c in jahre.values())
    saeulen = []
    for j, c in jahre.items():
        n = sum(c.values())
        teile = "".join(f'<i class="{STATUS_KLASSE[s]}" style="height:{c.get(s, 0) / hoch * 100:.1f}%" '
                        f'title="{c.get(s, 0)} {STATUS[s]}"></i>' for s in reversed(STATUS_FOLGE) if c.get(s))
        jt = "später" if j == 2036 else str(j)
        tip = f"{jt}: {n} Ziele – " + ", ".join(f"{c[s]} {STATUS[s]}" for s in STATUS_FOLGE if c.get(s))
        saeulen.append(f'<div class="zs" title="{e(tip)}"><span class="zs-n">{n}</span>'
                       f'<div class="zs-bar">{teile}</div><span class="zs-j">{e(jt)}</span></div>')
    legende = "".join(f'<span><i class="{STATUS_KLASSE[s]}"></i>{e(STATUS[s])}</span>' for s in STATUS_FOLGE)
    kat = " · ".join(f"{e(KATEGORIEN[k])} {n}" for k, n in z["kategorien"][:8])
    return (f'<div class="zs-legende">{legende}</div><div class="zs-wrap" role="img" '
            f'aria-label="Ziele je Zieljahr">{"".join(saeulen)}</div>'
            f'<p class="klein">Worum es geht: {kat}</p>')


def _hbalken(zeilen, wert_text):
    """zeilen = [(name, wert, tip)] – ein Farbton, längster Balken = 100 %."""
    if not zeilen:
        return ""
    hoch = max(w for _, w, _ in zeilen) or 1
    return '<div class="hb">' + "".join(
        f'<div class="hb-z" title="{e(tip)}"><span class="hb-n">{e(n)}</span>'
        f'<span class="hb-b"><i style="width:{max(w / hoch * 100, 1.5):.1f}%"></i></span>'
        f'<span class="hb-w">{e(wert_text(w))}</span></div>' for n, w, tip in zeilen) + "</div>"


def grafik_geld(g):
    if not g["art"]:
        return _leer("Noch keine Geld-Pläne gesammelt.")
    arten = [(GELD_ART[a], g["art"][a], f"{GELD_ART[a]}: {mrd(g['art'][a])} "
              + ("(angekündigte Käufe, zum Teil mit Aktien bezahlt)" if a == "firmenkauf"
                 else "(nächster Plan je Firma, zum Teil über mehrere Jahre)"))
             for a in GELD_ART if g["art"].get(a)]
    branchen = [(b, w, f"{b}: {mrd(w)} Investitionen + Forschung") for b, w in g["branche"][:8]]
    gross = " · ".join(f"{e(x['name'])} {e(mrd(x['eur']))}" for x in g["groesste_inv"][:5])
    hinweis = f" {g['ohne_kurs']} Beträge ohne Euro-Kurs nicht mitgezählt." if g["ohne_kurs"] else ""
    alt = g.get("vorbei") or []
    alt_text = ""
    if alt:
        alt_text = (f'<p class="klein"><b>Nicht mitgezählt:</b> {len(alt)} Investitions-Beträge gelten nur für ein Jahr, '
                    'das fast vorbei ist. Die größten: '
                    + " · ".join(f"{e(x['name'])} {e(mrd(x['eur']))}" for x in alt[:4]) + ".</p>")
    return (f'<h4>Wofür</h4>{_hbalken(arten, mrd)}'
            f'<h4>Investitionen + Forschung je Branche</h4>{_hbalken(branchen, mrd)}'
            f'<p class="klein"><b>Größte Investitions-Pläne:</b> {gross}. Manche Beträge gelten für mehrere Jahre.{e(hinweis)}</p>{alt_text}')


def grafik_termine(t, max_je_monat=6):
    if not t["anzahl"]:
        return _leer("Noch keine Termine gesammelt.")
    spalten = []
    for m in t["monate"]:
        eintraege = "".join(
            f'<li><time>{"" if not x["genau"] else int(x["datum"][8:10])}{"." if x["genau"] else "~"}</time> '
            f'<b>{e(x["name"])}</b> <span class="klein">{e(TERMIN_ART[x["art"]])}</span></li>'
            for x in m["liste"][:max_je_monat])
        mehr = f'<li class="klein">+ {len(m["liste"]) - max_je_monat} weitere</li>' if len(m["liste"]) > max_je_monat else ""
        spalten.append(f'<div class="tm"><h5>{MONATE[m["monat"] - 1]} {m["jahr"]} <span>{len(m["liste"])}</span></h5>'
                       f'<ul>{eintraege}{mehr}</ul></div>')
    return f'<div class="tm-wrap">{"".join(spalten)}</div><p class="klein">„~“ = nur Monat bekannt.</p>'


def grafik_standorte(s, land_name=None, max_laender=16):
    land_name = land_name or (lambda iso: LAND_NAME.get(iso, iso))
    if not s["laender"]:
        return _leer("Noch keine neuen Standorte gesammelt.")
    zeilen = [(land_name(x["land"]), x["anzahl"],
               f"{land_name(x['land'])}: {x['anzahl']} neue Standorte"
               + (f", {mrd(x['eur'])}" if x["eur"] else "") + " – " + ", ".join(x["firmen"][:6]))
              for x in s["laender"][:max_laender]]
    return (_hbalken(zeilen, lambda n: f"{n}").replace('class="hb"', 'class="hb zwei"', 1) +
            '<p class="klein">Zahl = neue Werke, Rechenzentren, Forschungszentren … (geplant, im Bau oder eröffnet). '
            'Wo viel gebaut wird, entstehen Arbeitsplätze – passt zum Länder-Radar.</p>')


def sektion_html(zf, land_name=None, id_="plaene"):
    """Block „Was die Firmen planen“ mit vier Grafiken."""
    n, ges = zf["firmen_mit_plan"], zf["firmen_gesamt"]
    geprueft = f" · {zf['geprueft']} geprüft" if zf["geprueft"] else " · noch nicht geprüft"
    return (f'<section class="sektion" id="{id_}"><div class="wrap">'
            f'<h2>🗓️ Was die Firmen planen <small>Bereiche 24–27 · {n} von {ges} Firmen gesammelt{geprueft}</small></h2>'
            f'<p class="lead">Ziele mit Jahreszahl, geplantes Geld, die nächsten Termine und neue Standorte – '
            f'damit man sieht, wohin die großen Firmen gehen. Jede Zeile hat eine Quelle (Firmen-Seite des Radars).</p>'
            f'<div class="plan-grid">'
            f'<div class="card pg"><h3>Ziel-Fahrplan <small>{zf["ziele"]["anzahl"]} Ziele · je Zieljahr</small></h3>'
            f'{grafik_ziele(zf["ziele"])}</div>'
            f'<div class="card pg"><h3>Geld-Plan <small>in Euro, nächster Plan je Firma, zum Teil über mehrere Jahre</small></h3>{grafik_geld(zf["geld"])}</div>'
            f'<div class="card pg breit"><h3>Termine <small>{zf["termine"]["anzahl"]} in den nächsten 6 Monaten</small></h3>'
            f'{grafik_termine(zf["termine"])}</div>'
            f'<div class="card pg breit"><h3>Neue Standorte <small>{zf["standorte"]["anzahl"]} · je Land</small></h3>'
            f'{grafik_standorte(zf["standorte"], land_name)}</div>'
            f'</div><p class="hinweis">Pläne können sich ändern. Analyse, keine Anlageberatung, keine Garantie.</p>'
            f'</div></section>')


def firma_html(plan, kurse):
    """Plan-Teil in der Detail-Ansicht einer Firma."""
    if not plan:
        return '<div class="plan-firma"><h4>Pläne (Bereiche 24–27)</h4><p class="leer">Pläne folgen.</p></div>'

    def q(x):
        return f' <a class="q" href="{e(x["quelle"]["url"])}" target="_blank" rel="noopener">Quelle</a>'
    teile = []
    if plan["ziele"]:
        teile.append("<h5>24 Ziel-Fahrplan</h5><ul>" + "".join(
            f'<li><b>{z["zieljahr"]}</b> {e(z["was"])}{(" – " + e(z["zielwert"])) if z["zielwert"] else ""} '
            f'<span class="st-p {STATUS_KLASSE[z["status"]]}" title="{e(z["status_grund"])}">{e(STATUS[z["status"]])}</span>{q(z)}</li>'
            for z in sorted(plan["ziele"], key=lambda z: z["zieljahr"])) + "</ul>")
    if plan["geld"]:
        teile.append("<h5>25 Geld-Plan</h5><ul>" + "".join(
            f'<li><b>{e(GELD_ART[g["art"]])}</b> {e(mrd(in_eur(g["betrag"], g["waehrung"], kurse)))} '
            f'<span class="klein">({e(g["zeitraum"] or g["jahr"] or "")})</span>{q(g)}</li>' for g in plan["geld"]) + "</ul>")
    if plan["termine"]:
        teile.append("<h5>26 Termine</h5><ul>" + "".join(
            f'<li><b>{e(x["datum"] if x["genau"] else x["datum"][:7])}</b> {e(x["was"])}{q(x)}</li>'
            for x in sorted(plan["termine"], key=lambda x: x["datum"])) + "</ul>")
    if plan["standorte"]:
        teile.append("<h5>27 Neue Standorte</h5><ul>" + "".join(
            f'<li><b>{e(s["land"])}</b> {e(s["ort"])} – {e(STANDORT_ART[s["art"]])}, {e(STANDORT_STATUS[s["status"]])}'
            f'{(" · " + e(mrd(in_eur(s["betrag"], s["waehrung"], kurse)))) if s["betrag"] and in_eur(s["betrag"], s["waehrung"], kurse) else ""}'
            f'{q(s)}</li>' for s in plan["standorte"]) + "</ul>")
    marke = "" if plan["geprueft"] else ' <span class="st st-offen">noch nicht geprüft</span>'
    return f'<div class="plan-firma"><h4>Pläne (Bereiche 24–27){marke}</h4>{"".join(teile) or "<p class=leer>nichts gefunden</p>"}</div>'


CSS = """
.plan-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:20px;margin-top:24px}
.pg{padding:24px 26px}.pg.breit{grid-column:1/-1}.pg h3{font-size:19px;font-weight:600}.pg h3 small{font-size:13px;font-weight:400;color:var(--text2);margin-left:6px}
.pg h4{font-size:14px;font-weight:600;margin:16px 0 6px;color:var(--text2)}
.zs-legende{display:flex;flex-wrap:wrap;gap:6px 14px;font-size:13px;color:var(--text2);margin:12px 0}
.zs-legende i{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:5px;vertical-align:-1px}
.zs-wrap{display:flex;align-items:flex-end;gap:6px;height:200px;padding-top:18px;border-bottom:1px solid var(--linie)}
.zs{flex:1;display:flex;flex-direction:column;align-items:center;height:100%;justify-content:flex-end;min-width:0}
.zs-bar{width:70%;max-width:38px;height:calc(100% - 40px);display:flex;flex-direction:column;justify-content:flex-end;gap:2px}
.zs-bar i{display:block;width:100%;border-radius:4px 4px 0 0}.zs-bar i+i{border-radius:0}
.zs-n{font-size:12px;font-weight:600;color:var(--text)}.zs-j{font-size:12px;color:var(--text2);margin-top:4px;white-space:nowrap}
.s-ok{background:var(--gruen)}.s-er{background:var(--blau)}.s-hi{background:var(--orange)}.s-un{background:#c7c7cc}
.hb{display:flex;flex-direction:column;gap:8px}.hb.zwei{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px 32px}
.hb-z{display:grid;grid-template-columns:minmax(90px,34%) minmax(0,1fr) auto;gap:10px;align-items:center;font-size:14px}
.hb-n{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.hb-w{font-variant-numeric:tabular-nums;color:var(--text);font-weight:600;font-size:13px}
.hb-b{height:12px;background:#f0f0f3;border-radius:6px;overflow:hidden}.hb-b i{display:block;height:100%;background:var(--blau);border-radius:0 4px 4px 0}
.tm-wrap{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:12px;margin-top:12px}
.tm h5{font-size:14px;font-weight:600;border-bottom:1px solid var(--linie);padding-bottom:6px;margin:0 0 6px}
.tm h5 span{font-weight:400;color:var(--text2);margin-left:4px}.tm ul{list-style:none;padding:0;margin:0;font-size:13px}
.tm li{padding:3px 0;line-height:1.35}.tm time{display:inline-block;min-width:24px;color:var(--text2);font-variant-numeric:tabular-nums}
.plan-firma h5{font-size:14px;font-weight:600;margin:12px 0 4px}.plan-firma ul{margin:0;padding-left:18px;font-size:14px}
.st-p{font-size:12px;padding:1px 7px;border-radius:9px;color:#fff;margin-left:4px}.st-p.s-un{color:var(--text)}
@media (max-width:900px){.plan-grid{grid-template-columns:1fr}.hb.zwei{grid-template-columns:1fr}.tm-wrap{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media (max-width:520px){.tm-wrap{grid-template-columns:1fr}.zs-j{font-size:10px}}
"""
