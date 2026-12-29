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
   start.py      führt 1–7 nacheinander aus (dazu die Lern-Abteilung vor Schritt 5, falls fällig,
                 und am Ende das Länder-Radar -> ausgabe/laender.html)
8. bereich_investition.py / bereich_lq.py / bereich_zukunft.py   drei Säulen je 23 Bereiche
                 -> ausgabe/investition23.json, laender/lq23.json, laender/zukunft.json
9. firmen.py / firmen_seite.py   Firmen-Radar: 165 Firmen -> firmen/zahlen.json, ausgabe/firmen.html
                 firmen_signal.py = Punkte je Firma für die Ergebnis-Seite (nur Anzeige, ändert keine Gewichte)
                 firmen_plan.py   = Bereiche 24–27 aus recherche/firmen_plan/*.json (Ziele, Geld, Termine, Standorte)
                 Regeln: docs/firmen_radar.md
10. ergebnis.py  erste Seite „Ergebnisse“ (rechnet nichts, zeigt nur) -> ausgabe/start.html
```
`start.py --schnell` = ohne Download (gespeicherte Kurse; Länder-Radar und die drei Säulen mit `--offline`).
Freiwillige Schritte (Lern-Abteilung, Prüf-Abteilung, Länder-Radar, Investition 23, Lebensqualität 23,
Zukunft 23, Ergebnisse): scheitern sie, läuft der Rest weiter.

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
- Dollar → Euro (`daten.lade_kurse_eur`): Tagesdatum aus Yahoo-Zeitstempel + gmtoffset + 3 h Puffer
  (`yahoo_auswerten`, sonst landen Sommer-Devisenkurse einen Tag zu früh). Yahoo stempelt den EURUSD-Tageswert
  mit dem Kurs von ca. 4 Uhr früh; für einen US-Schlusskurs (22 Uhr) gilt darum der Wert des **nächsten**
  Devisen-Tags (`daten.devisen_abend`, Fr -> Mo früh, Lücke > 4 Tage = eigener Wert). Jeder Dollar-Kurs merkt sich
  `fx_tag` (Datum des benutzten Wechselkurses) und `preise_fx_roh` (mit dem eigenen, früheren Kurs). Die Zeitmaschine
  (`backtest.kurse_am`) nimmt am Stichtag für Kurse mit `fx_tag` > Stichtag den früheren Kurs – sonst kannte die Auswahl
  einen erst danach feststehenden Wechselkurs (Fund Code-Prüfung 2: 2 von 32 Auswahlen änderten sich). Yahoo-Tagesdaten
  werden außerdem nie nach „heute“ datiert (später Abruf). Geprüft am 22.12.2026:
  GLD in € 18,3 % -> 15,6 % Schwankung, Xetra-Gold 15,2 %; Gleichlauf GLD€/Xetra-Gold 0,66 -> 0,81
  (`docs/plausibilitaet.md`).
- Daten-Prüfung beim Laden (`daten.pruefe_reihe`, in `lade_kurse_eur` für jede Rohreihe und EURUSD=X vor der Umrechnung;
  Cache bleibt unverändert). Bereinigt nur Eindeutiges: isolierter Ausreißer (Sprung UND Rücksprung über der Klassen-Grenze,
  Rücksprung hebt ≥ 75 % auf, kommt höchstens 4 Kalendertage später, keine Parallelreihe bewegt sich mit) -> Tag weg.
  Ehrlich gesagt: Gibt es KEINE Parallelreihe mit Daten (EURUSD=X immer, VGK/EEM/VNQ 2008), entscheidet allein die
  Rücksprung-Regel – die 7 EURUSD-Fälle wurden deshalb von Hand gegen die EZB geprüft; ein Partner, dessen Daten vor dem
  Sprung enden, zählt als „kein Partner“. ≥ 5 gleiche Kurse am Anfang -> weg; bleibende Niveau-Sprünge nur mit Beleg in
  `profil.json` -> `datenpruefung.bestaetigte_spruenge` (kaputter Eintrag – Datum unlesbar, unbekannte `aktion` – wird
  gemeldet, nicht still übergangen). Rest nur gemeldet.
  `risiko.main` schreibt alle Funde nach `ausgabe/datenpruefung.json` und eine Kurzfassung nach `cache/status.json`
  (eine Zeile im Bericht unter „Ausfälle“). Stand 22.12.2026: 7 EURUSD-Fantasiewerte (2008, 2015), IWDA.AS-Füllwerte,
  SXR8.DE/SXRV.DE vor 11/2010 (Dollar-Kurse), VNA.DE vor 02.05.2022 (Yahoo-Anpassungsfehler). Tests: `tests/test_datenpruefung.py`.

## Anlage-Universum (`universum.json`, erweiterbar)
Jede Anlage: `ticker, name, klasse (aktien|krypto|immobilien|anleihen|gold), region, beschreibung`,
dazu `breite` (breit|eng), `domizil`, `isin`, `kaufbar_eu`, `kaufbar_hinweis` (siehe Erweiterung 2b).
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
**Maßgeblich sind immer die Zahlen in `profil.json`** – die Lern-Abteilung darf Score-Gewichte, die beiden Abzüge
und den Trend-Deckel dort ändern (siehe unten). Die Werte unten sind der Stand vom 22.12.2026.
Harte Filter (Ausschluss oder max. Gewicht, `profil.json` → `filter`):
- max. Drawdown schlechter als −60 % -> höchstens 10 % Anteil (betrifft Krypto)
- Datenlänge < 3 Jahre -> ausgeschlossen
Score (0–100) = gewichtete Summe von 5 Teil-Noten (je 0..1, Rang unter allen geeigneten Anlagen, 1 = bester;
`bewertung.rang`) minus Abzüge. Gewichte `profil.json` → `score_gewichte` (Stand: 40/25/15/10/10):
- `rendite_pro_risiko` (40): Mittel aus Rang Sharpe und Rang Sortino, je 10 Jahre und letzte 5 Jahre gemischt.
- `absicherung` (25): Mittel aus zwei Rängen (`bewertung.bewerte`, Teil-Noten):
  (a) größter Verlust (max. Drawdown), 10 Jahre und letzte 5 Jahre gemischt (`rueckblick.anteil_letzte_5_jahre`);
  (b) CVaR 95 % **über 1 Monat** (Ø Verlust der schlimmsten 5 % der Monats-Bewegungen) – nur über den ganzen
  Rückblick (bis 10 Jahre), ohne 5-Jahres-Mischung (dafür gibt es keine eigene 5-Jahres-Zahl).
  Weniger Verlust = besserer Rang. Der 1-Tages-CVaR und der VaR zählen nicht zum Score (nur Anzeige).
- `diversifikation` (15): niedrige Korrelation zu den anderen gewählten (in der Rangliste: zu anderen Klassen).
- `trend` (10): Mittel aus Rang 200-Tage-Linie und Rang Momentum 12 Monate, gedeckelt (`rueckblick.trend_deckel`, Stand 0,7).
- `recherche` (10): Recherche-Stimmung (−2..2 -> 0..1); in der Zeitmaschine immer neutral.
Zusätzlich (alles in `profil.json`):
- `rueckblick`: Rendite/Risiko und größter Verlust = Mischung aus 10 Jahren und letzten 5 Jahren (Stand je 50 %); Trend-Teil gedeckelt.
  Bei Ertrag unter dem sicheren Zins zählt (Ertrag − Zins) × Schwankung (Israelsen), damit ruhige Anlagen nicht bestraft werden.
- `waehrungsregel.abzug_punkte`: Anleihen in fremder Währung −Punkte (Stand 10; Euro-Anleger trägt sonst Wechselkurs-Risiko).
- `konzentration.abzug_punkte_eng`: Anlagen mit `"breite": "eng"` in `universum.json` (z. B. QQQ, DAX, Vonovia) −Punkte (Stand 8).
- `filter.unter_sicherem_zins_nur_wenn_keine_alternative`: Ertrag unter sicherem Zins nur, wenn die Klasse nichts Besseres hat (wird im Bericht genannt).
- Höchstanteile `max_anteil_klasse` (Stand: Aktien 60, Anleihen 40, Immobilien 25, Gold 20, Krypto 10 %). Die Auswahl nimmt
  bevorzugt nur Kombinationen, deren Höchstanteile zusammen 100 % erreichen können (`empfehlung.auswahl`, `machbar`).
  **Notweg** (damit trotzdem 3 Empfehlungen herauskommen): (1) Erfüllt keine der „sauberen“ Kandidaten (ohne Zwilling über
  der Korrelations-Grenze) diese Bedingung, wird aus allen sauberen gewählt (`... if machbar(...)] or sauber`); ebenso fällt
  die Pflicht-Gruppen-Regel (Wachstum/Stabilität) auf den ganzen Pool zurück, wenn sie ihn leeren würde.
  (2) Ergeben die Höchstanteile der 3 Gewählten zusammen unter 100 %, lockert `empfehlung.anteile` die „weichen“
  Klassengrenzen auf 100 % – hart bleiben Krypto und jede Grenze, die schon durch den Drawdown-Filter gesenkt wurde.
  Der Bericht nennt das („Klassengrenzen gelockert, damit die Summe 100 % erreicht“).

## Empfehlungen (empfehlung.py)
Genau 3 Empfehlungen, aus **unterschiedlichen Klassen**, die zusammen ein ausgewogenes Paket bilden.
Jede: Anlage, vorgeschlagener Anteil (%), Score, 3 Gründe dafür, 2 Gegenargumente, Kennzahlen,
schlimmstes Szenario, Monte-Carlo-Spanne. Dazu: Risiko des Gesamtpakets (Vol, Drawdown, VaR).
Robust bei fehlenden Zahlen: VaR/CVaR = None (unter 20 gemeinsamen Tagen) wird als „–“ gezeigt. Gedachte Krisen fürs Paket
(`empfehlung.paket_hypothetisch`) = Anteil × Schätzung je Anlage; fehlt die Schätzung für eine Anlage, wird NICHT mit 0 %
gerechnet, sondern das Szenario ist „unvollständig“ (Wert None, `hypothetisch_fehlt` nennt die Anlage, Anzeige „–“) und
zählt nicht beim schlimmsten Szenario. Der Vorsichts-Satz zur 5-Jahres-Simulation wird aus den Daten abgeleitet
(`empfehlung.simulation_vorsicht`: Ø Ertrag der Paket-Anlagen letzte 5 Jahre gegen ganzen Rückblick, Schwelle 1,5 %-Punkte).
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
**Gelernte Einstellungen (nur Anzeige):** `backtest.lern_herkunft(profil, historie)` prüft, ob die gültigen Stellschrauben
aus einer Lern-Übernahme stammen (`wirksame_uebernahmen`: jede „uebernommen“ auf einen Stapel, jede „zurueckgenommen“ nimmt
die genannte wieder herunter; zusätzlich muss profil.json noch genau deren `neu`-Werte haben). Dann zeigt die Prüf-Abteilung:
„Diese Einstellungen wurden auf den Zeiträumen bis <letzter Bestätigungs-Stichtag> gelernt – dort sieht das Ergebnis besser
aus, als es in Wirklichkeit wäre. Ehrlich ist nur der Teil danach.“ Training und Bestätigung (beide haben über die Übernahme
entschieden) werden in Match-Streifen und Zeitstrahl schraffiert („gelernt“), der Sicherheitsabstand nicht. Die Rechnung
bleibt unverändert. Steht die letzte Übernahme als zurückgenommen in der Historie (Stand 22.12.2026), gibt es keinen Hinweis.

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
**Rausch-Schwelle (seit 22.12.2026):** Quartals-Stichtage mit 12 Monaten Haltedauer überlappen (je 4 Nachbarn), die
Bestätigung (11 Stichtage) hat nur ~3 unabhängige Jahre, Sharpe-Werte > 3 sind aufgebläht und springen stark. Darum je Test:
Standardfehler der DIFFERENZ Ziel neu − alt per gepaartem Kreis-Block-Bootstrap (`lernen.rauschen`, Blöcke ≥ Haltedauer/Abstand
= 4 Stichtage, 1000 Ziehungen, fester Seed; robuste Schätzung = halbe Breite des 68-%-Bereichs); nötig =
max(`schwelle_ziel`, `rauschen_faktor` (2,0) × Standardfehler). Zusätzlich (`mehrheit_jahre`) muss die Variante in der
Mehrheit der „Jahrgänge“ besser sein (`lernen.jahrgaenge`: je 4 aufeinanderfolgende Stichtage, Wert je Zeitraum = Ertrag
über Zins + Strafe × größter Verlust; Gleichstand zählt nicht). Die Kennzahl selbst bleibt (vergleichbar mit der Historie;
eine Sharpe nur aus nicht überlappenden Zeiträumen hätte in der Bestätigung 3 Werte). Neue Historien-Felder:
`schwelle_rauschen`, `training/bestaetigung.rausch_pruefung`, `regel.rauschen_*`, `top5_training[].training_noetig`.
Dashboard zeigt je Test „Mehr als Zufall?“ (Balken mit Strich bei „nötig“) und Jahrgangs-Punkte. Tests: `TestRauschSchwelle`.
**Zurücknehmen:** `python lernen.py --zuruecknehmen [--trocken]` prüft die letzte Übernahme mit der geltenden Regel nach
(`lernen.nachpruefen`, gleiche Zeiträume/Ziehungen wie eine Lern-Runde); hält sie nicht, wird profil.json gesichert, nur die
Stellschrauben gehen auf den Stand davor (`lernen.zuruecknehmen`, prüft dass profil.json noch genau die übernommenen Werte hat)
und ein Historien-Eintrag `entscheidung: "zurueckgenommen"` mit `zurueckgenommen` {datum, zeit, profil_hash} und den Zahlen der
Nachprüfung wird angehängt (zählt für den 7-Tage-Rhythmus). Dashboard: gelbes „↩ Änderung zurückgenommen“, Verlauf-Kästchen gelb.
Am 22.12.2026, 16:55 so geschehen für die Übernahme von 16:08 (Bestätigung +0,24 < nötig +0,32, 1 von 3 Jahrgängen).

### Ablauf einer neuen Analyse (Befehl /analyse in Claude Code)
1. Kurse laden + Ranglisten je Abteilung  2. Fach-Agenten recherchieren (parallel)
3. Skeptiker prüfen  4. Bewertung + 3 Empfehlungen  5. Prüf-Abteilung  6. Lern-Abteilung
7. Dashboard + Tagebuch-Eintrag. Alles live in der Agenten-Zentrale sichtbar.

---

## Erweiterung 2b: Kaufbarkeit (PRIIPs/KID) und Anleihen-Zins nach vorn (Phase 7b, 2026-12-22)

### Kaufbarkeit
US-ETFs haben kein Basisinformationsblatt (PRIIPs-KID); seit 2018 bieten EU-Broker sie Privatanlegern meist nicht mehr an
(justETF, 06.03.2023: https://www.justetf.com/de/news/etf/etfs-aus-den-usa.html; justETF UK, 28.03.2018:
https://www.justetf.com/uk/news/etf/us-domiciled-etfs.html – dort auch: US-Fonds gelten in der EU als AIF).
- `universum.json`: jede Anlage hat `domizil` (US, IE, DE, … ; "-" = kein Fonds), `isin` (wo geprüft), `kaufbar_eu` (true/false)
  und `kaufbar_hinweis`. Krypto: kein Fonds → kein KID nötig, bei MiCA-zugelassenen Anbietern kaufbar → true
  (ESMA-MiCA-Seite: https://www.esma.europa.eu/esmas-activities/digital-finance-and-innovation/markets-crypto-assets-regulation-mica).
  Vonovia ist eine Aktie (für Aktien gibt es keine KID-Pflicht) → true.
- Regel `profil.json` → `kaufbarkeit.nur_kaufbare_empfehlen` (Standard true): `bewertung.bewerte` setzt `nur_vergleich`,
  `empfehlung.auswahl` nimmt solche Anlagen nie (auch nicht über den Abteilungs-Tipp). Sie bleiben in der Rangliste,
  in `bewertung.json` und in der Tabelle (grau, „VERGLEICH“); in `abteilungen.json` stehen sie unter `vergleich[klasse]`,
  aufs Podest (`je_klasse`, `top3`) kommen nur kaufbare. Gilt auch in der Prüf-Abteilung (Picks und Gleich-Mischung).
  Fehlt das Feld (alte Listen/Tests), gilt die Anlage als kaufbar.
- Bericht: Badge „EU-Flagge kaufbar“ / „nicht in der EU kaufbar“ an Aufteilung, Karten, Podest, Abteilungs-Liste, Tabelle;
  je eine Spielregel.
- `breite`: S&P 500 (SPY, SXR8.DE) und US-REITs (VNQ) sind jetzt „eng“ (nur ein Land) – so steht es in der Definition
  in universum.json/profil.json, und der DAX war schon „eng“. Folge: SXR8.DE liegt hinter IWDA.AS (Score bei Einführung 58,7 gegen 65,2;
  Stand 22.12.2026, Lauf 20:13: 58,1 gegen 65,6 – aktuelle Werte im Dashboard).

Geprüft am 22.12.2026 (Domizil, ISIN, TER; Yahoo-Ticker mit Tageskursen über die Chart-API):

| Ticker | Domizil | ISIN | TER | Quelle |
|---|---|---|---|---|
| URTH, AGG, TLT, IEF, EEM, IAU, REET | US | US4642863926, US4642872265, US4642874329, US4642874402, US4642872349, US4642852044, US46434V6478 | – | iShares-US-Produktdaten (`ishares.com/us/product-screener/...`, Felder isin/cusip) und Produktseiten z. B. https://www.ishares.com/us/products/239458/ |
| SPY | US | US78462F1030 | – | https://www.ssga.com/us/en/intermediary/etfs/state-street-spdr-sp-500-etf-trust-spy (UIT, NYSE Arca) |
| GLD | US | US78463V1070 | – | https://www.spdrgoldshares.com/usa/gld/ |
| QQQ | US | US46090E1038 (aus CUSIP 46090E103) | – | https://www.invesco.com/qqq-etf/en/about.html |
| VNQ, VGK | US | US9229085538, US9220428745 (aus CUSIP 922908553, 922042874) | – | https://investor.vanguard.com/investment-products/etfs/profile/vnq bzw. /vgk |
| IWDA.AS | IE | IE00B4L5Y983 | 0,20 % | https://www.ishares.com/de/privatanleger/de/produkte/251882/ |
| EXS1.DE | DE | DE0005933931 | 0,16 % | https://www.ishares.com/de/privatanleger/de/produkte/251464/ |
| IQQ6.DE | IE | IE00B1FZS350 | 0,59 % | https://www.ishares.com/de/privatanleger/de/produkte/251801/ |
| EUNH.DE | IE | IE00B4WXJJ64 | 0,07 % | https://www.ishares.com/de/privatanleger/de/produkte/251740/ |
| EXX6.DE | DE | DE000A0D8Q31 | 0,16 % | https://www.ishares.com/de/privatanleger/de/produkte/251775/ |
| IBGL.AS | IE | IE00B1FZS913 | 0,15 % | https://www.ishares.com/de/privatanleger/de/produkte/251735/ |
| EXHE.DE | DE | DE0002635265 | 0,10 % | https://www.ishares.com/de/privatanleger/de/produkte/251778/ |
| 4GLD.DE | DE | DE000A0S9GB0 | 0,00 % (justETF) | https://www.justetf.com/de/etf-profile.html?isin=DE000A0S9GB0 (Emittent Deutsche Börse Commodities GmbH) |
| VNA.DE | DE | DE000A1ML7J1 (WKN A1ML7J) | Aktie | https://investoren.vonovia.de/de/aktie/ |
| **neu** SXR8.DE (S&P 500) | IE | IE00B5BMR087 | 0,07 % | https://www.ishares.com/de/privatanleger/de/produkte/253743/ |
| **neu** SXRV.DE (Nasdaq-100) | IE | IE00B53SZB19 | 0,30 % | https://www.ishares.com/de/privatanleger/de/produkte/253741/ |
| **neu** EUNK.DE (MSCI Europe) | IE | IE00B4K48X80 | 0,12 % | https://www.ishares.com/de/privatanleger/de/produkte/251861/ |
| **neu** IS3N.DE (EM IMI) | IE | IE00BKM4GZ66 | 0,18 % | https://www.ishares.com/de/privatanleger/de/produkte/264659/ |
| **neu** SPYJ.DE (globale REITs) | IE | IE00B8GF1M35 | 0,40 % | https://www.ssga.com/de/de/intermediary/etfs/spdr-dow-jones-global-real-estate-ucits-etf-spyj-gy |
| **neu** EUNA.DE (Global Aggregate, EUR-hedged) | IE | IE00BDBRDM35 | 0,10 % | https://www.ishares.com/de/privatanleger/de/produkte/291770/ |
| **neu** EUN4.DE (Euro Aggregate ESG SRI) | IE | IE00B3DKXQ41 | 0,16 % | https://www.ishares.com/de/privatanleger/de/produkte/251725/ |

Alle IE/DE-Angaben zusätzlich mit justETF gegengeprüft (`https://www.justetf.com/de/etf-profile.html?isin=<ISIN>`).
Yahoo-Kurse ab: EUNA.DE 11/2017, EUN4.DE 2009, SXR8.DE 2010, SXRV.DE 2010, EUNK.DE 2009, IS3N.DE 2014, SPYJ.DE 2012.
Verworfen: AGGH.AS (erst ab 2021), EWG2.DE (kein Yahoo-Ticker), PPFB.DE (erst ab 2021), H4ZL.DE (erst ab 2023).

### Anleihen: „unter dem sicheren Zins“ nach vorn schauen (nur echter Lauf)
Optionales Feld je Anlage in `recherche/anleihen.json`:
`"rendite_bis_faelligkeit": {"wert": 3.43, "stand": "YYYY-MM-DD", "quelle_url": "https://..."}`.
`bewertung.lade_recherche` prüft: nur Klasse anleihen, Zahl 0–15 (Prozent), Datum gültig, nicht in der Zukunft und höchstens
45 Tage alt, `quelle_url` http(s), Datei vom Skeptiker geprüft – sonst ignoriert mit Warnung.
`bewertung.zins_test`: Für Anleihen in Anlegerwährung (EUR) mit gültigem Feld gilt im Test „unter sicherem Zins“
Rendite bis Fälligkeit < **heutiger** sicherer Zins (`risiko.aktueller_zins` = letzter am letzten Kurstag bekannter
Euribor-Monatswert, Feld `risikofrei_aktuell`). Sonst wie bisher: vergangener Ertrag p. a. < Durchschnittszins desselben
Zeitraums. Score, Sharpe usw. bleiben unverändert. Schalter: `profil.json` → `filter.anleihen_rendite_bis_faelligkeit_nutzen`.
Nicht eingetragen werden USD-Fonds (mit dem Euro-Zins nicht vergleichbar) und währungsgesicherte Fonds (Absicherungskosten
fehlen in der angezeigten Rendite). Die Prüf-Abteilung nutzt nie Recherche (`leere_recherche`) → immer nur die Vergangenheit
(Test `tests/test_kaufbarkeit.py`, Klasse `TestZeitmaschineOhneZukunftsRendite`).
Eingetragen am 22.12.2026 (iShares, „Durchschnittliche Endfälligkeitsrendite“ per 18.12.2026): EXHE.DE 3,43 %,
EUNH.DE 3,66 %, EXX6.DE 3,51 %, IBGL.AS 4,29 %, EUN4.DE 3,74 %; Euribor 3M November 2026: 2,79 %.

---

## Erweiterung 3: Länder-Radar Europa (Wunsch 2026-12-22)

Ziel: Karte + Tabellen für 30 Länder (EU-27 + GB, CH, NO): Lage, Lebensqualität, Kosten, Steuern und die
Einschätzung der KI-Agenten aus Nachrichten über Politik und Lage im Land. Eigene Seite `ausgabe/laender.html`
(Gaming-Stil, offline, eine Datei), verlinkt aus Dashboard, Agenten-Zentrale und Erklär-Seite.

Länder (ISO2): AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE GB CH NO
(Achtung Eurostat-Codes: Griechenland = EL, Großbritannien = UK.)

### Teil A – amtliche Zahlen (laender.py, ohne API-Key, Cache 7 Tage) -> laender/statistik.json
Quellen: Eurostat API (JSON-stat), Weltbank API, UNDP (HDI) – jeweils neuester verfügbarer Wert + Jahr + Quelle.
Kennzahlen u. a.: Inflation (HICP), Arbeitslosenquote, BIP-Wachstum, BIP pro Kopf (KKS), Staatsschulden in % BIP,
Preisniveau-Index (EU27 = 100) gesamt / Lebensmittel / Wohnen (Wohnung, Wasser, Strom) / Restaurants,
Lebenszufriedenheit, Lebenserwartung, HDI. Fehlt ein Wert: leer + Hinweis, nie erfinden.
Kartengeometrie: Natural Earth (gemeinfrei), vereinfacht, als SVG-Pfade in laender/karte.json.

### Teil B – Agenten-Recherche je Land: recherche/laender/{ISO2}.json
```json
{
  "iso2": "DE", "land": "Deutschland", "stand": "YYYY-MM-DD",
  "lage_zusammenfassung": "2-4 Sätze, einfache Sprache",
  "regierung": {"regierung": "Wer regiert (Parteien, Regierungschef)", "naechste_wahl": "YYYY-MM oder YYYY", "hinweis": "..."},
  "themen": [{"thema": "...", "einschaetzung": "... (Zahlen nur aus Quellen)", "wirkung": -1|0|1}],
  "bewertung": {
    "politische_stabilitaet": 1-5,   "wirtschaftsausblick": -2..2,   "sozialer_frieden": 1-5,
    "ki_gesamt": -2..2, "begruendung": "warum (2-4 Sätze)", "vertrauen": 1-5
  },
  "steuern": {"mwst_standard_prozent": 19.0, "einkommensteuer_spitze_prozent": 45.0,
              "koerperschaftsteuer_prozent": 29.9, "stand": "YYYY", "quellen_idx": [0, 1]},
  "kosten_hinweise": [{"thema": "Miete|Lebensmittel|Energie|...", "text": "...", "quellen_idx": [2]}],
  "risiken": ["..."], "chancen": ["..."],
  "quellen": [{"titel": "...", "url": "https://...", "datum": "YYYY-MM-DD"}],
  "geprueft_von_skeptiker": false, "skeptiker_notizen": ""
}
```
Regeln wie bei der Markt-Recherche: jede Aussage mit Quelle, nichts erfinden, Bewertungen vorsichtig
(unklar = Mitte), keine personenbezogenen Daten in Suchanfragen. Steuersätze bevorzugt aus amtlichen Quellen
(EU-Kommission "VAT rates", OECD, nationale Finanzministerien) oder großen Steuerberatern (PwC Tax Summaries).
Python-Loader prüft defensiv (Bereiche, Typen, Datum, nur skeptiker-geprüft zählt für die Karte; sonst grau + Hinweis).

### Umgesetzt (laender.py, 22.12.2026)
`python laender.py` holt die Zahlen (Speicher `cache/laender/`, 7 Tage), schreibt `laender/statistik.json` und baut
`ausgabe/laender.html` (eine Datei, offline). Schalter: `--neu` (Speicher ignorieren), `--offline`, `--karte` (Geometrie neu).
In `start.py` als letzter, freiwilliger Schritt „Länder-Radar“ eingehängt (scheitert er, läuft der Rest weiter);
mit `start.py --schnell` läuft er offline (`laender.main(["--offline"])`, nur gespeicherte Zahlen). Jede Zahl: `{wert, periode, quelle, art[, status, hinweis]}`,
fehlt sie: `{wert: null, grund}`. Vorrang je Kennzahl = Reihenfolge der Kandidaten; ist die Vorrang-Quelle ≥ 3 Jahre älter
als eine andere, gewinnt die neuere (z. B. Eurostat-Lebenserwartung GB 2018 -> Weltbank 2024). Andere Quelle als
Eurostat/UNDP wird in der Tabelle hochgestellt markiert (W = Weltbank, O = ONS, I = IMF).

Geprüfte Adressen (alle ohne Schlüssel; Eurostat jeweils `format=JSON&lang=EN` + `geo=` für alle 30 + `EU27_2020`):
- Achtung: Eurostat hat 2026 auf ECOICOP 2 / COICOP 2018 umgestellt. `prc_hicp_manr`, `prc_hicp_aind` und `prc_ppp_ind`
  enden mit 2025 bzw. 2024 – neu sind `prc_hicp_minr` und `prc_ppp_ind_1` (Dimension `coicop18` bzw. `ppp_cat18`).
- Inflation: `https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/prc_hicp_minr?coicop18=TOTAL&unit=RCH_A&lastTimePeriod=6`
  (GB fehlt -> ONS `https://www.ons.gov.uk/economy/inflationandpriceindices/timeseries/d7g7/mm23/data`, dann Weltbank FP.CPI.TOTL.ZG)
- Arbeitslosigkeit: `.../une_rt_m?s_adj=SA&age=TOTAL&sex=T&unit=PC_ACT&lastTimePeriod=6`, Ersatz `.../une_rt_a?age=Y15-74&sex=T&unit=PC_ACT`
  (CH nur jährlich bzw. monatlich verspätet), GB -> ONS `https://www.ons.gov.uk/employmentandlabourmarket/peoplenotinwork/unemployment/timeseries/mgsx/lms/data`
  (3-Monats-Durchschnitt, Zeitraum = letzter Monat des Fensters), dann Weltbank SL.UEM.TOTL.ZS
- BIP-Wachstum: `.../tec00115?unit=CLV_PCH_PRE&na_item=B1GQ&sinceTimePeriod=JJJJ-8` (GB -> Weltbank NY.GDP.MKTP.KD.ZG)
- BIP pro Kopf KKS (EU27 = 100): `.../tec00114` (enthält CH, NO, GB)
- Staatsschulden % BIP: `.../teina225?unit=PC_GDP&sector=S13&na_item=GD` (nur EU) -> CH/NO/GB aus
  `https://www.imf.org/external/datamapper/api/v1/GGXWDG_NGDP` (allgemeiner Staat, nur Jahre bis Vorjahr = keine Vorhersage;
  IMF verlangt Browser-Kennung **und** `Accept`-Kopfzeile, sonst HTTP 403)
- Preisniveau (EU27 = 100): `.../prc_ppp_ind_1?indic_ppp=PLI_EU27_2020&ppp_cat18=E011&ppp_cat18=A0101&ppp_cat18=A0104&ppp_cat18=A0111`
  (E011 = Konsum der Haushalte = „gesamt“ wie Tabelle tec00120; A0101 Lebensmittel; A0104 Wohnen/Wasser/Strom/Gas; A0111 Restaurants/Hotels)
- Lebenserwartung: `.../demo_mlexpec?sex=T&age=Y_LT1&unit=YR` (GB -> Weltbank SP.DYN.LE00.IN)
- Lebenszufriedenheit: `.../ilc_pw01?statinfo=AVG&unit=RTG&isced11=TOTAL&life_sat=LIFE&sex=T&age=Y_GE16` (GB nur 2018)
- Weltbank: `https://api.worldbank.org/v2/country/AT;BE;…;NO/indicator/{CODE}?format=json&date=JJJJ-8:JJJJ&per_page=1000`
- HDI: `https://hdr.undp.org/sites/default/files/2026_HDR/HDR26_Composite_indices_complete_time_series.csv`
  (Programm probiert Folgejahr, dann rückwärts bis `2023-24_HDR/HDR23-24_…`; Datei ist nicht immer UTF-8)
- Karte: `https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_50m_admin_0_countries.geojson`
  (3 MB, nur im Cache) -> Lambert flächentreu (Mitte 10° O / 52° N), Rahmen Irland–Zypern–Nordkap, Sutherland-Hodgman-Zuschnitt,
  Douglas-Peucker 0,45 px, relative SVG-Pfade -> `laender/karte.json` (~60 KB, im Projekt). Åland -> FI; Nachbarn grau.
  Malta/Luxemburg bekommen einen Klick-Kreis.

Lebensqualitäts-Index (0–100): Mittel aus Zufriedenheit (5,5 -> 0 … 8,5 -> 100), Lebenserwartung (72 -> 0 … 86 -> 100) und
HDI (0,80 -> 0 … 1,00 -> 100), feste Anker, abgeschnitten auf 0–100; Teile älter als 5 Jahre zählen nicht; mindestens 2 von 3.
Recherche-Loader: Bereiche/Typen (bool zählt nie als Zahl), Datum nicht in der Zukunft, > 60 Tage = „veraltet“, nur https-Quellen
(Position bleibt für `quellen_idx` erhalten), `naechste_wahl` JJJJ, JJJJ-MM oder „offen“, freiwillig `steuern.hinweis`.
Karten-Farben aus Recherche (KI, Stabilität, Steuern) nur bei `geprueft_von_skeptiker: true` + mind. 1 gültige Quelle, sonst
schraffiert „ungeprüft“. Feste Steuer-Fußnote Schweiz (Spitzensteuer = nur Bund; Firmensteuer = oberes Ende einer Spanne).
Seite: Ebenen-Knöpfe (😊 🤖 🏛️ 📈 👷 🛒 🏠 💶 💶), Legende mit EU-Strich, Rangliste, Steckbrief je Land (Tacho, Sterne,
Vergleichsbalken zur EU, Themen ▲▼, Risiken/Chancen, Quellen), zwei sortierbare Tabellen, Formel, „Ehrlich gesagt“, Quellenliste.
`laender.html?ebene=ki_gesamt#ES` öffnet direkt Ebene und Land. Tests: `tests/test_laender.py`.
