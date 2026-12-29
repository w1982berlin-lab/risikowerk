# Firmen-Radar: die großen Firmen der Welt (165), je 23 Bereiche

Nutzer-Wunsch 28.12.2026: ca. 133 große Firmen weltweit beobachten (Ziele, Änderungen, aktuelle Aktivität und
mehr), damit die Ergebnisse sauberer werden. Entscheidungen des Nutzers:
- Auswahl: **größte der Welt, gemischt** – nach Börsenwert, aber alle Regionen und Branchen vertreten.
- **23 Bereiche** je Firma (Liste unten).
- **Eigene Seite** „Firmen-Radar“ **und** ein Signal für die Säulen Investition und Zukunft (`docs/drei_saeulen.md`).
Aussehen nach `docs/design.md`. Analyse, keine Anlageberatung, keine Garantie. Keine Personendaten in Anfragen.

## Phasen
| Phase | Was | Wer | Ergebnis |
|---|---|---|---|
| F1 | Firmenliste nach fester Regel | Python + Agent | `firmen/liste.json` |
| F2 | Zahlen-Bereiche 1–8 automatisch (Börse/amtlich) | Python (`firmen.py`) | `firmen/zahlen.json` (Cache) |
| F3 | Recherche-Bereiche 9–23 (Ziele, Änderungen, Nachrichten, Risiken, Zukunft) | Agenten in Gruppen à ~15 Firmen, danach Skeptiker | `recherche/firmen/<ticker>.json` |
| F4 | Seite `ausgabe/firmen.html` + Signal in die Säulen | Python | Seite + Felder in Säulen-JSON |

## F1 – Auswahl-Regel (fest, jedes Jahr neu prüfen)
1. Ausgangsliste: weltweit größte börsennotierte Firmen nach Börsenwert aus einer kostenlosen öffentlichen Quelle
   (Quelle + Abrufdatum speichern).
2. Ziel 133 Firmen. Erst die Top 80 nach Börsenwert fest. Dann Quoten auffüllen, jeweils mit der größten noch
   fehlenden Firma: je Region mind. USA 45 · Europa 35 (davon DE mind. 8) · Asien-Pazifik 30 (CN/HK, JP, IN, KR,
   TW, AU) · Rest der Welt 8 (z. B. Saudi-Arabien, Brasilien, Kanada); je Branche (GICS-Sektoren, 11) mind. 6.
   Wenn Quoten sich widersprechen: Region vor Branche. Genaue Zahl darf 130–136 sein, wenn eine Quote es verlangt.
3. Je Firma: Name, Börsen-Ticker (Yahoo-Format, Heimatbörse bevorzugt), ISIN wenn frei verfügbar, Land, Region,
   Branche, Börsenwert (USD, Datum), Grund der Aufnahme (Top 80 / Quote Region / Quote Branche).

## Die 23 Bereiche
**Zahlen (F2, automatisch, mit Quelle + Datum)** – 1 Börsenwert · 2 Umsatz + Wachstum (3 Jahre) · 3 Gewinn +
Marge · 4 Schulden (Netto-Schulden bzw. Verschuldungsgrad) · 5 Kurs-Entwicklung 1 und 5 Jahre (in EUR) ·
6 Schwankung + größter Absturz · 7 Dividendenrendite · 8 Bewertung (KGV).
Quellen-Vorschläge: Kurse über die vorhandene Yahoo-Chart-Anbindung (`daten.py`); Bilanzzahlen kostenlos ohne
Schlüssel (z. B. SEC EDGAR companyfacts für US-Firmen, Yahoo fundamentals-timeseries, Geschäftsberichte). Fehlt
eine Zahl: null + Grund, nie schätzen.

**Recherche (F3, Agenten, jede Aussage mit Quelle + Datum, Skeptiker-geprüft)**
- Ziele: 9 erklärte Ziele der Firma (mittelfristig) · 10 frühere Ziele erreicht? · 11 Investitionen + Forschung
- Änderungen: 12 Chef-/Vorstandswechsel · 13 Übernahmen/Verkäufe · 14 Stellenabbau/Einstellungen
- Aktuelle Aktivität: 15 neue Produkte/Projekte · 16 wichtigste Nachrichten der letzten 90 Tage ·
  17 Klagen/Strafen/Skandale
- Risiken: 18 Abhängigkeit von einem Land/Kunden · 19 Politik, Zölle, Regulierung · 20 Konkurrenz + KI-Wandel
- Zukunft: 21 Ausblick der Firma (Guidance) · 22 Meinung der Analysten (nur öffentlich zitierbar) ·
  23 KI-Gesamturteil −2…+2 mit Begründung (nach Skeptiker-Prüfung)
Bewertung je Recherche-Bereich: −2…+2 mit 1–2 Sätzen und Quellen-Links. Format wie `recherche/laender/*.json`
(`stand`, `quellen`, `skeptiker`).

## F4 – Signal für die Säulen
- Investition: „Gesundheit der großen Firmen“ – Mittel der Firmen-Punkte, gewichtet nach Börsenwert, getrennt für
  die Firmen im MSCI World (Paket-Baustein IWDA) → Hinweis-Zeile, keine automatische Änderung der Gewichte.
- Zukunft: Anteil Firmen mit positivem / negativem Ausblick (Bereiche 21–23), je Region.
- Formel sichtbar, Schwellen dokumentiert. Das Signal ändert die Empfehlung nur über eine dokumentierte Regel, die
  vorher in der Zeitmaschine geprüft wurde (sonst nur Anzeige).

**Umgesetzt 29.12.2026 (`firmen_signal.py`, Anzeige auf `ausgabe/start.html`):**
- Firmen-Punkte = Mittel der Bewertungen −2…+2 der Bereiche 9–22, **ohne** Bereich 23 (KI-Gesamturteil) – so gilt
  überall dieselbe Formel, egal welcher Skeptiker das Gesamturteil gesetzt hat. Mindestens 8 bewertete Bereiche.
- Investition: Mittel gewichtet nach Börsenwert (EUR) – alle geprüften, Industrieländer (MSCI-World-Länderliste),
  Schwellenländer; dazu Abdeckung (Anteil am Börsenwert aller Firmen). ≥ +0,5 „gesund“, ≤ −0,5 „schwach“.
- Zukunft: Ausblick-Wert = Mittel aus Bereich 21 + 22; je Region Anzahl positiv / neutral / negativ.
- Ein Bereich, dessen Quellen ALLE automatische Zusammenfassungen/Aggregatoren sind (TipRanks, ad-hoc-news,
  boerse-global, TIKR, Simply Wall St, BigGo, TradingView, AktienCheck …), zählt nicht für die Punkte – einheitlich,
  egal wie streng der jeweilige Skeptiker war (Liste: `firmen_signal.SCHWACHE_QUELLEN`).
- Erst ab 20 geprüften Firmen mit Punkten sichtbar. Nur Anzeige, keine Gewichts-Änderung. Tests: `tests/test_firmen_signal.py`.

## Stand 28.12.2026 nach F1/F2
136 Firmen (USA 59 · Europa 38 · Asien-Pazifik 31 · Rest 8). Entscheidung Leitung: bei 136 bleiben, Versorger (5) und
Immobilien (2) bleiben unter 6 – Regel „Region vor Branche“; für alle Branchen ≥ 6 wären 141 nötig.

## Regel-Änderung 28.12.2026 (Nutzer: „guck nicht die Zahlen, pack alles rein“)
BlackRock (Rang 105) und 23 weitere große US-Firmen fehlten, weil die US-Quote nach den Top 80 schon voll war.
Neue Regel: **die 136 größten fest**, dann **alle** Regionen- und Branchen-Quoten auffüllen, **keine Höchstzahl**.
Ergebnis: 165 Firmen (USA 87 · Europa 38 · Asien-Pazifik 32 · Rest 8; jede Branche ≥ 6). Die alten 136 behalten
ihre Position in `firmen/liste.json` (Recherche-Gruppen arbeiten mit Positionen), die 29 neuen stehen hinten
(Feld `neu_seit`).

## Format der Recherche (F3) – `recherche/firmen/<datei>.json`
Dateiname = Yahoo-Ticker, Zeichen außer A–Z a–z 0–9 durch `_` ersetzt (z. B. `SAP_DE.json`, `2330_TW.json`).
```json
{
  "ticker": "SAP.DE", "name": "SAP", "stand": "2026-12-28",
  "kurzprofil": "1–2 Sätze: was die Firma macht und womit sie Geld verdient",
  "interessen": ["3–6 Stichworte: worauf die Firma gerade setzt, z. B. 'Cloud', 'KI-Assistenten'"],
  "bereiche": {
    "ziele":            {"bewertung": 1, "text": "…", "quellen": [{"url": "https://…", "titel": "…", "datum": "2026-10-21"}]},
    "ziele_erreicht":   {…}, "investitionen": {…}, "fuehrung": {…}, "uebernahmen": {…}, "stellen": {…},
    "produkte": {…}, "nachrichten_90t": {…}, "klagen": {…}, "abhaengigkeit": {…}, "politik": {…},
    "konkurrenz_ki": {…}, "ausblick": {…}, "analysten": {…}, "gesamturteil": {…}
  },
  "skeptiker": {"geprueft": false, "datum": null, "befund": null, "gestrichen": []}
}
```
`bewertung` −2…+2 (für die Firma: −2 sehr schlecht … +2 sehr gut), `null` wenn nichts Belastbares gefunden.
`text` 1–3 einfache deutsche Sätze. Jede Aussage braucht ≥ 1 Quelle mit Datum; Nachrichten nur aus den letzten
90 Tagen vor `stand`. Keine Kursziele erfinden; Analysten nur, wenn öffentlich zitiert (mit Quelle).
Nur Skeptiker-geprüfte Dateien (`geprueft: true`) fließen in Punkte/Signal ein; ungeprüfte werden angezeigt mit
Hinweis „noch nicht geprüft“.

## Strenge Quellen-Regel (gilt für jede Recherche und jeden Skeptiker, ab 28.12.2026)
1. **Primärquelle Pflicht** für `ziele`, `ziele_erreicht`, `investitionen`, `ausblick` (wenn nicht `null`):
   mindestens eine geöffnete Firmenquelle (Pressemitteilung/Investor-Relations, SEC 8-K/10-Q/10-K/6-K/20-F,
   Börsen-Mitteilung HKEX/SSE/TSE/LSE usw.).
2. **Nur Original-URLs** des Verlags/der Firma speichern – keine `news.google.com`-/Bing-Weiterleitungen.
   Lässt sich ein Link nicht auflösen: Quelle weglassen, Text anpassen.
3. **Jede Zahl im `text` muss im geöffneten Seitentext stehen** (nicht nur in einer Schlagzeile).
   Nicht bestätigte Zahlen streichen oder umschreiben. Bezahlschranken-Quellen nur für Aussagen ohne Zahl
   oder wenn eine zweite, geöffnete Quelle die Zahl bestätigt.
4. Nichts Belastbares gefunden → `bewertung: null` mit kurzem `text` („keine belastbare Meldung gefunden“), nie raten.
5. Suchanfragen nur mit Firmen-/Markt-Begriffen, keine persönlichen Daten. Kein API-Schlüssel, nur kostenlose Quellen.
6. Skeptiker: prüft jede Datei gegen 1–5, öffnet die Quellen selbst, korrigiert/streicht, trägt in
   `skeptiker` ein: `geprueft: true` nur wenn danach alles hält, `datum`, `befund` (1–3 Sätze), `gestrichen`
   (Liste gestrichener Aussagen mit Grund). `gesamturteil` an die geprüften Bereiche anpassen.

## Pläne der Firmen – 4 neue Bereiche 24–27 (Nutzer 29.12.2026: „damit wir unsere Zukunft besser planen und weniger Verlust haben“)
Eigene Datei je Firma: `recherche/firmen_plan/<datei>.json` (gleicher Dateiname wie in `recherche/firmen/`).
Getrennt von der Recherche, damit Agenten sich nicht gegenseitig überschreiben.

| Nr | Bereich | Inhalt |
|---|---|---|
| 24 | Ziel-Fahrplan | jedes erklärte Ziel mit Kennzahl, Zielwert und Zieljahr, Ausgangswert, Status (auf Kurs / hinten / erreicht / unklar) |
| 25 | Geld-Plan | geplante Investitionen (Capex), Forschung, Aktienrückkauf, Dividende – Betrag + Währung + Jahr |
| 26 | Termine | nächste wichtige Daten: Quartalszahlen, Kapitalmarkttag, Hauptversammlung, Produktstart, Werk-Eröffnung, Zulassung |
| 27 | Neue Standorte | neue Werke, Rechenzentren, Forschungszentren, Minen … mit Land (ISO-2), Betrag, Jahr, Status |

```json
{
  "ticker": "MSFT", "name": "Microsoft", "stand": "2026-12-29",
  "ziele": [
    {"was": "Klimaneutral (CO2-negativ)", "kategorie": "klima", "kennzahl": "CO2-Bilanz", "zielwert": "negativ",
     "zahl": null, "einheit": null, "zieljahr": 2030, "ausgang": "…", "status": "auf_kurs",
     "status_grund": "1 Satz, warum", "quelle": {"url": "https://…", "titel": "…", "datum": "2026-05-01"}}
  ],
  "geld": [
    {"art": "investitionen", "betrag": 120000000000, "waehrung": "USD", "jahr": 2027, "zeitraum": "Geschäftsjahr 2027",
     "text": "1 Satz", "quelle": {…}}
  ],
  "termine": [
    {"datum": "2027-01-28", "genau": true, "art": "zahlen", "was": "Zahlen Q2 GJ2027", "quelle": {…}}
  ],
  "standorte": [
    {"land": "DE", "ort": "Rheinisches Revier", "art": "rechenzentrum", "betrag": 3200000000, "waehrung": "EUR",
     "jahr": 2026, "status": "im_bau", "text": "1 Satz", "quelle": {…}}
  ],
  "skeptiker": {"geprueft": false, "datum": null, "befund": null, "gestrichen": []}
}
```
Feste Werte:
- `kategorie`: umsatz, gewinn, marge, rendite (ROE/ROIC), wachstum, ki, klima, produktion, kunden, rueckgabe (Dividende/Rückkauf), schulden, sonstiges.
- `status`: auf_kurs, hinten, erreicht, unklar. `art` (geld): investitionen, forschung, rueckkauf, dividende, firmenkauf (Übernahme/Anteilskauf; zählt nie als Investition).
- `art` (termine): zahlen, kapitalmarkttag, hauptversammlung, produkt, werk, zulassung, sonstiges. `genau: false`,
  wenn nur Monat/Quartal bekannt ist (dann `datum` = erster Tag des Monats/Quartals).
- `art` (standorte): werk, rechenzentrum, forschung, buero, mine, energie, sonstiges; `status`: geplant, im_bau, eroeffnet.
- `betrag` als ganze Zahl in der Originalwährung (keine „Mrd.“-Texte), `waehrung` ISO-Code; Python rechnet in Euro um.
- `zieljahr` / `jahr` als ganze Zahl. Termine nur ab `stand` (Zukunft) bis 12 Monate danach; Standorte nur, wenn
  Bekanntgabe ≤ 24 Monate alt oder noch nicht eröffnet.
- Jede Zeile braucht eine Quelle mit Datum; Ziele, Geld-Plan und Standorte bevorzugt aus Firmenquellen.
  Strenge Quellen-Regel (oben) gilt genauso. Nichts gefunden → leere Liste, nie raten.

**Einheitliche Regeln für die Pläne (29.12.2026, nach den ersten Gruppen):**
- Ziel ohne genanntes Jahr: Hat die Firma einen Plan-Zeitraum (z. B. „Plan 2026–2028“, „mittelfristig bis 2030“),
  gilt dessen Endjahr; jährliche Dauer-Ziele („jedes Jahr 17 %+“) bekommen das nächste Geschäftsjahr und im `was`
  den Zusatz „(jährlich)“. Aus Wörtern wie „mittelfristig“ selbst ein Jahr ableiten ist NICHT erlaubt – dann weglassen.
  Auch „X Monate nach Abschluss“ eines noch offenen Kaufs ergibt kein Zieljahr – weglassen.
- Beträge nur für ein Jahr, das höchstens 7 Tage vor dem Ende steht („Geschäftsjahr 2026“ am 29.12.2026), bleiben in
  der Datei, zählen aber nicht in der Grafik (`firmen_plan.zeitraum_vorbei`). Geht das Geschäftsjahr weiter, das Ende dazuschreiben.
- Geld-Plan nur für Zukünftiges: schon gezahlte Dividenden, abgeschlossene Rückkäufe und Ist-Ausgaben gehören nicht
  hinein. Rest eines laufenden Rückkaufprogramms ist erlaubt (Text: „verbleibend“).
- Spanne: `betrag` = unteres Ende, `text` nennt die ganze Spanne.
- Kalender-Seiten ohne Datum: `quelle.datum` = Abrufdatum.
