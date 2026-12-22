# RisikoWerk – Bauplan

Lokale Risiko-Analyse-Software (Aladdin-Prinzip) für einen Privatanleger.
Profil: **Markt durchsuchen**, Horizont **5+ Jahre**, Risiko **mittel** (Schwankungen ok, kein Totalverlust-Risiko).
Märkte: Aktien & ETFs, Krypto, Immobilien (REITs / Immobilien-Aktien), Anleihen & Gold.
Ergebnis: **genau 3 Empfehlungen** mit Begründung, Risikozahlen und Gegenargumenten.

Keine API-Keys, keine großen Server. Python 3.14 + numpy (nur stdlib + numpy, kein pandas/yfinance).
Sprache der Oberfläche und Berichte: Deutsch, einfache Worte.

## Ablauf (Pipeline)

```
1. daten.py      Kurse laden (Yahoo chart API, CoinGecko)  -> cache/kurse/*.json
2. risiko.py     Kennzahlen je Anlage + Korrelationen       -> ausgabe/kennzahlen.json
3. szenarien.py  Stresstests + Monte-Carlo                  -> ausgabe/szenarien.json
4. recherche/    Agenten schreiben Markt-Recherche (JSON)   -> recherche/*.json
5. bewertung.py  Score = Zahlen + Recherche, Profilfilter   -> ausgabe/bewertung.json
6. backtest.py  Prüf-Abteilung (Zeitmaschine)              -> ausgabe/pruefung.json
7. empfehlung.py 3 Empfehlungen + HTML-Dashboard            -> ausgabe/bericht.html
   start.py      führt 1–7 nacheinander aus
```

## Datenquellen (ohne Key, getestet)
- Yahoo: `https://query1.finance.yahoo.com/v8/finance/chart/{TICKER}?range=10y&interval=1d`
  (Header `User-Agent: Mozilla/5.0`, `adjclose` verwenden, Pause zwischen Abrufen, Cache 1 Tag)
- CoinGecko: `https://api.coingecko.com/api/v3/coins/markets?vs_currency=eur&per_page=20` (Marktkapitalisierung)
- Zinsen über Yahoo: `^TNX` (US 10J), `^IRX` (US 3M, nur Ersatz). FRED ist oft zu langsam -> nur optional.
- Sicherer Euro-Zins: EZB Data Portal, 3-Monats-Euribor monatlich
  `https://data-api.ecb.europa.eu/service/data/FM/M.U2.EUR.RT.MM.EURIBOR3MD_.HSTA?format=csvdata&detail=dataonly`
  (Wert gilt ab Monatsende, Cache 1 Tag; fehlt er, wird ^IRX genommen und im Bericht genannt).
- Kurse werden ab 2005 geladen (`period1`/`period2`, `range=max` liefert nur Monatswerte); der normale Lauf
  kürzt mit `daten.kuerzen` auf die letzten 10 Jahre, die Prüf-Abteilung auf das Fenster vor dem Stichtag.

## Anlage-Universum (`universum.json`, erweiterbar)
Jede Anlage: `ticker, name, klasse (aktien|krypto|immobilien|anleihen|gold), region, beschreibung`.
Startliste u. a.: URTH (MSCI World), SPY, EXS1.DE (DAX), EEM, VGK, QQQ, BTC-USD, ETH-USD, SOL-USD,
VNQ (US-REITs), VNA.DE (Vonovia), REET (globale REITs), TLT, IEF, IBGL/ Bund-ETF (z. B. EXHE.DE), GLD, IAU.
Benchmark für Beta: URTH.

## Kennzahlen (risiko.py) – pro Anlage
Rendite p.a. (CAGR), Volatilität p.a., Sharpe (risikofrei = 3-Monats-Euribor, `profil.json` → `sicherer_zins`), Sortino, max. Drawdown,
VaR 95 % und CVaR 95 % (1 Tag und 1 Monat, historisch), Beta zu URTH, Trend (Kurs vs. 200-Tage-Linie),
Momentum 12M, Datenlänge in Jahren. Korrelationsmatrix (Monatsrenditen).

## Szenarien (szenarien.py)
Historische Stresstests (Verlust je Anlage im Zeitfenster, falls Daten vorhanden):
Corona-Crash 2020-02-19..2020-03-23, Zinsschock 2022-01-01..2022-10-31, Krypto-Winter 2021-11-10..2022-11-21.
Hypothetisch: Aktien −35 %, Krypto −70 %, Zinsen +2 %-Punkte (über Beta/Korrelation geschätzt).
Monte-Carlo: Block-Bootstrap der Tagesrenditen, 5 Jahre, 5 000 Pfade -> Perzentile 5/50/95 und
Wahrscheinlichkeit für Verlust nach 5 Jahren.

## Recherche-Schema (recherche/{klasse}.json) – von Agenten erstellt
```json
{
  "klasse": "aktien",
  "stand": "2026-12-21",
  "zusammenfassung": "2-4 Sätze Marktlage",
  "makro": [{"thema": "Zinsen EZB", "einschaetzung": "...", "wirkung": -1|0|1}],
  "anlagen": [{"ticker": "URTH", "stimmung": -2..2, "begruendung": "...", "risiken": ["..."], "chancen": ["..."]}],
  "quellen": [{"titel": "...", "url": "...", "datum": "YYYY-MM-DD"}],
  "geprueft_von_skeptiker": true,
  "skeptiker_notizen": "..."
}
```
Regeln: nur Aussagen mit Quelle, keine erfundenen Zahlen, Datum jeder Quelle angeben,
`stimmung` vorsichtig vergeben (0 wenn unklar).

## Bewertung (bewertung.py) für Profil "lang, mittel"
Harte Filter (Ausschluss oder max. Gewicht):
- max. Drawdown schlechter als −60 % -> höchstens 10 % Anteil (betrifft Krypto)
- Datenlänge < 3 Jahre -> ausgeschlossen
Score (0–100) aus: Sharpe/Sortino (40 %), Drawdown & CVaR (25 %), Diversifikation = niedrige Korrelation
zu den anderen gewählten (15 %), Trend/Momentum (10 %), Recherche-Stimmung (10 %).
Gewichtung transparent in `profil.json`, damit sie änderbar ist.
Zusätzlich (alles in `profil.json`):
- `rueckblick`: Rendite/Risiko und Absicherung = Mischung aus 10 Jahren und letzten 5 Jahren; Trend-Teil gedeckelt.
  Bei Ertrag unter dem sicheren Zins zählt (Ertrag − Zins) × Schwankung (Israelsen), damit ruhige Anlagen nicht bestraft werden.
- `waehrungsregel`: Anleihen in fremder Währung −10 Punkte (Euro-Anleger trägt sonst Wechselkurs-Risiko).
- `konzentration`: Anlagen mit `"breite": "eng"` in `universum.json` (z. B. QQQ, DAX, Vonovia) −8 Punkte.
- `filter.unter_sicherem_zins_nur_wenn_keine_alternative`: Ertrag unter sicherem Zins nur, wenn die Klasse nichts Besseres hat (wird im Bericht genannt).
- Höchstanteile „lang, mittel“: Aktien 60, Anleihen 40, Immobilien 25, Gold 20, Krypto 10 %. Die Auswahl nimmt nur Kombinationen, deren Höchstanteile zusammen 100 % erreichen können.

## Empfehlungen (empfehlung.py)
Genau 3 Empfehlungen, aus **unterschiedlichen Klassen**, die zusammen ein ausgewogenes Paket bilden.
Jede: Anlage, vorgeschlagener Anteil (%), Score, 3 Gründe dafür, 2 Gegenargumente, Kennzahlen,
schlimmstes Szenario, Monte-Carlo-Spanne. Dazu: Risiko des Gesamtpakets (Vol, Drawdown, VaR).
HTML-Dashboard (`ausgabe/bericht.html`): oben „Einfach erklärt“ (Torte, Tacho, Münzstapel, 3 Zukunfts-Balken, Spielregeln, „?“-Erklärungen), darunter „Profi-Details“; eine Datei, kein Internet nötig, inline SVG-Charts
(Kursverlauf, Risiko-Rendite-Karte, Korrelations-Heatmap, Monte-Carlo-Fächer), Hinweis
"Analyse, keine Anlageberatung, keine Garantie". Ältere Berichte in `ausgabe/archiv/` mit Datum.

---

## Erweiterung 2: Abteilungen, Prüf-Abteilung, Lern-Abteilung (Wunsch 2026-12-21)

### Fach-Abteilungen (je Markt eine)
Aktien & ETFs · Krypto · Immobilien · Anleihen & Gold.
Jede Abteilung liefert pro Analyse ihre **Rangliste** (Top 3 der Klasse) und **eine Abteilungs-Empfehlung**
mit Begründung (Zahlen + Recherche). Technisch: Python berechnet die Rangliste je Klasse
(`ausgabe/abteilungen.json`), die Fach-Agenten (Claude Code) recherchieren gezielt zu ihren Top-Kandidaten
und ergänzen `recherche/{klasse}.json` um ein Feld:
```json
"abteilungs_empfehlung": {"ticker": "...", "begruendung": "...", "vertrauen": 1-5, "gegenargumente": ["..."]}
```
Der Chef (empfehlung.py) baut daraus die 3 Gesamt-Empfehlungen. Dashboard zeigt einen Bereich
"Abteilungen" mit je einer Karte pro Abteilung.
Umgesetzt: `bewertung.abteilungen` nimmt die fertigen Ergebnisse von `bewerte` (kein zweites Rechnen) -> je Abteilung
`top3` und `je_klasse` (wichtig für "Anleihen & Gold": zwei Klassen, zwei Dateien, je ein Tipp) mit Stärken (Teil-Noten > 50)
und Abzügen (Währung, eng, unter sicherem Zins, Verlust-Grenze). `lade_recherche` prüft den Tipp (Ticker in universum.json
und in dieser Klasse, Vertrauen ganze Zahl 1–5, Begründung Text, Gegenargumente Liste – sonst ignoriert mit Warnung);
`zaehlt` nur mit Skeptiker-Prüfung und Quellen. Wirkung nur als Gleichstand-Regel in `empfehlung.auswahl`: Liegt der Tipp im
Auswahl-Schritt höchstens `gleichstand_punkte` (profil.json, Standard 1,0) hinter dem Besten derselben Klasse, wird er genommen
(alle anderen Regeln gelten vorher). Die Prüf-Abteilung hat keine Recherche -> unverändert; die Regel steckt in
`empfehlung.auswahl`, das im Zwischenspeicher-Schlüssel steht. Ergebnis zusätzlich in `ausgabe/abteilungen.json`
(`endauswahl`), Bericht-Bereich "🏢 Abteilungen". Tests: `tests/test_abteilungen.py`.

### Prüf-Abteilung (backtest.py) – alles lokal
"Zeitmaschine": an vielen Stichtagen der Vergangenheit (z. B. jedes Quartal ab 2018) wird die
komplette Bewertung **nur mit Daten bis zu diesem Tag** gerechnet (kein Blick in die Zukunft),
3 Empfehlungen gewählt und 12 Monate gehalten. Gemessen: Rendite, größter Verlust, Trefferquote
gegen Vergleiche (MSCI World allein, gleichgewichtete Mischung aller Klassen, 60/40 Aktien/Anleihen).
Recherche-Stimmung gibt es für die Vergangenheit nicht -> im Backtest = 0 (wird so ausgewiesen).
Ergebnis: `ausgabe/pruefung.json` + Dashboard-Bereich "Prüf-Abteilung" (Grafik: Paket vs. Vergleiche).
Umgesetzt (backtest.py): nutzt `risiko.berechne`, `bewertung.bewerte`, `empfehlung.paket_waehlen` – dieselben
Funktionen wie der normale Lauf. Kauf zum letzten Kurs am Stichtag, 12 Monate halten ohne Umschichten.
Vergleiche: IWDA.AS; Gleich-Mischung (jede Klasse gleich, darin gleich; nur am Stichtag wählbare Anlagen);
60 % IWDA.AS / 40 % EUNH.DE. Ketten-Kurve = jeder 4. Stichtag (nicht überlappend). Zwischenspeicher:
SHA-256 über Kurse, Zins, profil.json, universum.json und Rechen-Code. Tests: `tests/test_backtest.py`.

### Empfehlungs-Tagebuch (lernen/tagebuch.jsonl)
Jede echte Analyse speichert ihre 3 Empfehlungen mit Datum und Kursen. Spätere Läufe rechnen aus,
wie sich frühere Empfehlungen tatsächlich entwickelt haben (1, 3, 6, 12 Monate) -> "Bilanz" im Dashboard.
Umgesetzt (tagebuch.py): ein Eintrag pro Kalendertag (gleicher Tag = ersetzen), Inhalt: Datum, Uhrzeit, Profil-Hash,
3 Empfehlungen (Anteil, Euro-Kurs + Kursdatum), Paket-Kennzahlen, Vergleichskurs IWDA.AS – nichts Persönliches.
Bilanz rechnet mit `backtest.halten` (Kauf zum letzten Kurs am Empfehlungstag) aus den aktuellen Kursreihen,
nur für schon erreichte Horizonte -> `ausgabe/bilanz.json`. Geschrieben wird nur beim Lauf über start.py.

### Lern-Abteilung (lernen.py)
Testet Varianten der Score-Gewichte (profil.json) in der Zeitmaschine:
Training auf älterem Zeitraum, Bestätigung auf neuerem Zeitraum (gegen Überanpassung).
Neue Gewichte werden nur übernommen, wenn sie im Bestätigungs-Zeitraum klar besser sind
(Rendite pro Risiko) und nicht nur Glück. Jede Änderung wird protokolliert (`lernen/historie.jsonl`)
mit alt/neu/Grund; Dashboard zeigt "Was hat das System gelernt?". Später fließt auch die Bilanz aus dem
Tagebuch ein.
Umgesetzt (lernen.py): Stellschrauben = 4 Score-Gewichte (Recherche-Gewicht fest, weil die Zeitmaschine keine
Nachrichten hat), Währungs-Abzug, Eng-Abzug, Trend-Deckel; 48 feste Varianten (Gewichte ±10 Punkte, Summe 100).
Kennzahlen je Stichtag werden einmal gerechnet (`backtest.kennzahlen_am`), dann `backtest.perioden_rechnen` je Variante.
Training = Zeiträume, die vor dem ersten Bestätigungs-Stichtag enden (Sicherheitsabstand), Bestätigung = neueste ~1/3.
Ziel = Sharpe der 12-Monats-Ergebnisse über dem Euro-Zins + 1,0 × schlimmster Absturz. Auswahl nur im Training (nur
Varianten ohne mehr Verlust-Risiko), dann genau ein Blick in die Bestätigung: übernommen bei ≥ +0,05 Ziel in beiden Tests
und weder schlimmster Absturz noch Ø größter Verlust um mehr als 1 %-Punkt größer. Einstellungen: profil.json → "lernen".

### Ablauf einer neuen Analyse (Befehl /analyse in Claude Code)
1. Kurse laden + Ranglisten je Abteilung  2. Fach-Agenten recherchieren (parallel)
3. Skeptiker prüfen  4. Bewertung + 3 Empfehlungen  5. Prüf-Abteilung  6. Lern-Abteilung
7. Dashboard + Tagebuch-Eintrag. Alles live in der Agenten-Zentrale sichtbar.
