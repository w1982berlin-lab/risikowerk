# RisikoWerk – 24-Stunden-Plan

Start: 2026-12-21 ca. 21:45 · Ende: 2026-12-22 ca. 21:45 (dann Bericht an den Nutzer, Herzschlag beenden)
Auftrag des Nutzers: ohne Fragen weiterarbeiten · fehlende Werkzeuge bauen · Bearbeitungsprozess verkürzen ·
saubere Arbeit ohne Fehler ("Millimeterarbeit").

## Arbeitsregeln (für jeden Schritt)
1. Jeder Agent bekommt klaren Auftrag + schreibt ins Logbuch (Agenten-Zentrale).
2. Nach jeder Rückgabe prüft der Chef selbst: `python -m unittest` grün · `python start.py` läuft ·
   Screenshot angesehen (Chrome headless) · Zahlen plausibel. Erst dann Commit.
3. Nach jedem geprüften Meilenstein: `git push` ins private Repo w1982berlin-lab/risikowerk.
4. Keine zwei Agenten gleichzeitig an derselben Datei.
5. Keine Daten des Nutzers nach außen. Zusätzliche Infos: kostenlose öffentliche Daten aus dem Internet holen (vom Nutzer erlaubt).
6. Fehler werden nicht versteckt: im Logbuch als `fehler`, dann behoben.
7. Alles für den Nutzer verständlich: Bilder statt Fachtext.

## Phasen (Status: [ ] offen · [~] läuft · [x] fertig & geprüft)

### Phase 1 – Abschluss Verbesserer
- [x] Bessere Auswahl (Euro statt Dollar, Klassen-Grenzen, Schutz vor "nur Vergangenheit") + Einfach-Modus
- [x] Prüfen (Screenshot, Lauf, Zahlen) · Commit · erster Push zu GitHub

### Phase 2 – Fundament für fehlerfreie Arbeit
- [x] Automatische Tests (`tests/`, nur stdlib unittest): Kennzahlen mit bekannten Werten,
      Gewichte = 100 %, Grenzen eingehalten, Recherche-Schema, Dashboard-HTML gültig & offline
- [x] `python start.py` bricht nie ab: Fehlerbilder abgefangen und im Bericht gezeigt

### Phase 3 – Prüf-Abteilung (Zeitmaschine)
- [x] backtest.py: Stichtage quartalsweise ab 2018, nur Daten bis Stichtag, 12 Monate halten
- [x] Vergleich: MSCI World · gleichgewichtete Mischung · 60/40
- [x] Test "kein Blick in die Zukunft" (automatisch)
- [x] Dashboard-Bereich "Prüf-Abteilung" mit Grafik

### Phase 4 – Tagebuch + Lern-Abteilung
- [x] lernen/tagebuch.jsonl: jede Analyse speichert ihre Empfehlungen · Bilanz früherer Empfehlungen
- [x] lernen.py: Gewichte testen (Training alt / Bestätigung neu), nur bei echter Verbesserung übernehmen
- [x] Dashboard: "Bilanz" + "Was hat das System gelernt?"

### Phase 5 – Fach-Abteilungen + /analyse
- [x] Ranglisten je Klasse (ausgabe/abteilungen.json) + Abteilungs-Karten im Dashboard
- [x] Feld `abteilungs_empfehlung` in recherche/*.json (Schema + Prüfung)
- [x] Claude-Code-Befehl `/analyse` (.claude/skills/analyse/SKILL.md): kompletter Ablauf mit
      4 Fach-Agenten parallel → Skeptiker → Rechnen → Prüfen → Lernen → Dashboard

### Phase 6 – Prozess verkürzen
- [x] `RisikoWerk.bat`: Doppelklick = Analyse rechnen + Dashboard + Agenten-Zentrale öffnen
- [x] Offline-Modus (ohne Internet 5,7 s statt 20 min, 5 Tests) 
- [x] Downloads parallel (68 s -> 16,5 s beim ersten Lauf des Tages, gemessen)
- [x] `start.py --schnell` (nur neu rechnen, kein Download) – nach Lern-Abteilung (start.py belegt)
- [x] Agenten-Zentrale zeigt Fortschrittsbalken (Missions-Anzeige + Panel PROGRAMMLAUF aus ausgabe/fortschritt.json, d87d516)

### Phase 7 – Erster kompletter /analyse-Lauf
- [x] Frische Recherche durch 4 Fach-Agenten + Skeptiker, Ergebnis prüfen, Tagebuch-Eintrag (149 Quellen, 0 Warnungen)

### Phase 7b – Kaufbarkeit (Fund der Aktien-Abteilung, 14:45) – HOHE PRIORITÄT
- [x] Belegen: US-ETFs (SPY, URTH, AGG, VNQ, GLD, IAU, TLT, IEF, QQQ, EEM, VGK, REET) für EU-Privatanleger wegen PRIIPs/KID meist nicht kaufbar
- [x] universum.json: Feld "kaufbar_eu"; Regel: nur kaufbare Anlagen dürfen empfohlen werden (übrige bleiben als Vergleich sichtbar)
- [x] UCITS-Ersatz aufnehmen (z. B. Euro-/Global-Aggregate-Anleihen EUR-hedged, UCITS-REIT-ETF), Yahoo-Ticker prüfen
- [x] Anleihen: Regel "unter sicherem Zins" schaut nur zurück (10 J., 2022 −13 %) – heute Rendite bis Fälligkeit EXHE 3,43 % / EUNH 3,66 % > Euribor 2,79 %.
      Lösung: für Anleihen aktuelle Rendite bis Fälligkeit (aus geprüfter Recherche/Anbieter) statt Vergangenheit verwenden; im Backtest weiter nur Vergangenheit (kein Blick in die Zukunft)
- [x] Zeitmaschine + Lern-Abteilung neu rechnen, ehrlich berichten

### Phase 9 – Länder-Radar Europa (Wunsch 15:50) – 30 Länder
- [x] laender.py: amtliche Zahlen (Eurostat/Weltbank/UNDP) + Kartengeometrie (Natural Earth) + Seite ausgabe/laender.html
- [x] 5 Länder-Agenten recherchieren Politik/Lage/Steuern/Kosten (recherche/laender/*.json)
- [x] 3 Skeptiker prüfen die Länder-Dateien (12 + 13 + 5) – 30/30 geprüft
- [x] Einbau: Links aus Dashboard/Zentrale/Erklär-Seite, Tests, Screenshot-Prüfung, Push

### Phase 8 – Qualitätsschleifen (bis Ende der 24 h wiederholen)
- [x] Unabhängige Code-Prüfung (Agent ohne Vorwissen) → Funde beheben → Tests → Commit
  - [x] Euro-Dollar-Datum (Sommerzeit), quellen_idx 1.0, BOM, Backtest-Fingerabdruck, Stimmung nur Zahlen, live.py nur Freigaben
  - [x] Kurse mit --neu neu laden (EURUSD), danach Voll-Lauf
  - [x] Zeitmaschine: Hinweis „Gewichte auf diesen Zeiträumen gelernt“; Stresstest None ≠ 0 %; fester Satz „letzte 5 Jahre gut (Gold)“; ARCHITEKTUR-Abgleich
- [x] Lern-Schwelle robust: Rausch-Schwelle (Block-Bootstrap, 2×) + Mehrheit der Jahrgänge → Übernahme 16:08 nicht gestützt → zurückgenommen 16:55 (ee7927b)
- [x] Dashboard-Durchsicht (Desktop + Handy-Breite) → Darstellungsfehler beheben (gemessen 390 px, alle 4 Seiten)
- [x] Rechen-Plausibilität gegen unabhängige Werte prüfen (docs/plausibilitaet.md; Wechselkurs-Zeitpunkt behoben add829a)
- [x] README-Zahlen (Zeitmaschine Ø 8,2 %, Kette 18.915 €) + Dashboard-Bild nach Design-Check aktualisieren
- [x] README mit Bildern für den Nutzer (7 Bilder, 2 Mermaid; Dashboard + Zeitmaschine neu fotografiert)

## Protokoll (Chef trägt nach jedem Meilenstein ein)
- 21:45 Plan erstellt. Stand: Pipeline, Gaming-Dashboard, geprüfte Recherche (85 Quellen),
  Agenten-Zentrale, Erklär-Seite fertig. Verbesserer läuft.
- 22:05 Phase 1 geprüft: neue Empfehlung IWDA.AS 40 % / EXHE.DE 40 % / 4GLD.DE 20 %, Einfach-Modus ok (Screenshot). Erster Push (main).
- 22:15 Phase 2: 105 Tests von Test-Abteilung, 4 echte Fehler gefunden -> vom Chef behoben, 106 Tests grün, Push.
  Szenarien-Regressionstest: 14:26 durch echten Mock-Test von main() ersetzt (erledigt).
- 22:15 Phase 3 gestartet (Prüf-Abteilung + Euro-Zins als sicherer Zins).
- 23:25 Herzschlag: Prüf-Abteilung läuft noch (Zeitmaschine 32 Zeiträume fertig, baut Bericht). Chef: Missions-Anzeige in Zentrale + Überlauf-Fehler behoben (Screenshot geprüft).
- 00:25 Prüf-Abteilung geprüft: 132 Tests grün, Screenshot ok. Ergebnis ehrlich: nur 12/32 besser als MSCI World (Ø +8,8 % vs +13,4 %),
  dafür kleinerer Absturz (−24 % vs −34 %), Sharpe 0,71 vs 0,68. Euro-Zins (Euribor 3M) aktiv -> Empfehlung jetzt IWDA 41 / AGG 39 / Gold 20.
- 00:25–13:40 Lücke: Internet weg (PC-Standby?). Lauf brauchte 1244 s wegen Download-Wiederholungen -> Offline-Modus nötig.
- 13:45 Phase 4 (Tagebuch + Lern-Abteilung) gestartet; Chef baut Offline-Modus in daten.py.
- 13:48 Offline-Modus fertig + geprüft (simuliert: 5,7 s; online 9 s), 137 Tests grün, Push. Lern-Abteilung läuft.
- 13:52 Parallele Downloads gemessen 68 s -> 16,5 s, 27/27 Reihen ok, 137 Tests grün, Push.
- 14:10 Phase 4 geprüft: 181 Tests grün, Lauf 6 s, Screenshot Lern-Bereich ok. Lern-Runde: 48 Varianten, nichts übernommen
  (Bestätigung +0,00 < 0,05). Offen für Phase 8: Schwelle 0,05 ist klein gegen das Rauschen (11 überlappende Zeiträume) -> prüfen.
- 14:10 Phase 5 gestartet (Fach-Abteilungen, /analyse, start.py --schnell).
- 14:26 Herzschlag: Abteilungs-Bauer läuft. Chef: Szenarien-Regressionstest echt gemacht, commit.
- 14:33 Phase 5 geprüft: 212 Tests grün, Lauf 7–9 s, Abteilungs-Bereich im Screenshot sauber. --schnell ok (kein Netz).
  Score-Rundung: 14:39 behoben (intern 4 Stellen; AGG 47,014 / EXHE 47,001).
  szenarien.py ~7 s -> Monte-Carlo beschleunigen.
- 14:35 Phase 7 gestartet: erster kompletter /analyse-Lauf (4 Fach-Agenten parallel).
- 14:39 4 Fach-Abteilungen recherchieren parallel. Chef: Score-Rundung behoben (212 Tests grün).
- 14:45 Abteilung-Aktien fertig (Tipp IWDA.AS 3/5, 31 Quellen). Fund: US-ETFs für EU-Privatanleger meist nicht kaufbar (PRIIPs) -> Phase 7b.
- 14:46 Abteilung-Krypto fertig (Tipp BTC-USD 3/5, 29 Quellen). Skeptiker-1 (aktien+krypto) gestartet; Immobilien + Anleihen/Gold laufen noch.
- 14:48 Abteilung-Immobilien fertig (Tipp IQQ6.DE 3/5 statt Score-Erster REET – wegen PRIIPs/Kaufbarkeit; 29 Quellen). Bestätigt Phase 7b. Wartet auf Anleihen/Gold für Skeptiker-2.
- 14:56 Abteilung-Anleihen-Gold fertig (Tipps EXHE.DE 3/5, 4GLD.DE 4/5; 46 Quellen). Fund: Zins-Regel benachteiligt Euro-Anleihen (rückwärts gerichtet) -> Phase 7b. Skeptiker-2 gestartet.
- 15:03 Skeptiker-1 fertig: aktien (34 Q.) + krypto (35 Q.) geprüft, 0 Warnungen; BTC-Vertrauen 3->2. Warte auf Skeptiker-2.

- 15:27 Herzschlag: Protokoll-Uhrzeiten an Logbuch angeglichen (waren geschätzt). Skeptiker-2 läuft.- 15:40 /analyse fertig + geprüft: 212 Tests, Invarianten ok, Screenshot ok, Push. Paket unverändert IWDA 41/AGG 39/4GLD 20. Phase 7b gestartet.
- 15:50 Nutzer-Wunsch: Länder-Radar Europa (Karte, Lebensqualität, KI-Einschätzung Politik, Tabellen Steuern/Miete/Lebensmittel). Bauplan Erweiterung 3; Phase 9 gestartet.
- 15:55 Phase 9: Länder-Bauer + 5 Länder-Agenten (Mitte, West-Nord, Süd, Mittelost, Ost) gestartet; parallel läuft Kaufbarkeits-Prüfer (7b).
- 16:02 Länder: Süd (6, 96 Q.), Mitte (6, 69 Q.), Mittelost (6, 68 Q.) fertig; Länder-Skeptiker-1 prüft Mitte+Süd. Warten auf West-Nord, Ost.
- 16:03 West-Nord fertig (7 Länder, 78 Q.). Länder-Skeptiker-2 prüft West-Nord + Mittelost (13). Ost läuft noch.
- 16:06 Ost fertig (5 Länder, 69 Q.) -> alle 30 Länder recherchiert (380 Quellen). Länder-Skeptiker-3 prüft Ost.
- 16:26 Phase 7b geprüft: 242 Tests, Paket IWDA.AS 40 / EXHE.DE 40 / 4GLD.DE 20 (alle kaufbar IE/DE), Karten-Screenshot ok
  (Gold-Karte blass = Einblende-Animation, mit Wartezeit geprüft). Zeitmaschine: 10/32 vs MSCI World, Ø +8,6 %, Sharpe 0,83.
  Lern-Runde übernahm neue Gewichte. Offen Phase 8: Lern-Schwelle 0,05 zu klein (Sharpe-Werte >3 durch überlappende Zeiträume) -> robuster machen;
  Ermessen "eng" für S&P 500 (SPY/SXR8) dokumentiert.
- 16:34 Phase 9: laender.py fertig (360/360 amtliche Zahlen, Eurostat ECOICOP 2 + Weltbank/IMF/ONS/UNDP, Karte 60 KB, 37 Tests).
  Skeptiker Ost (5) + West-Nord/Mittelost (13) fertig: u. a. FI-Spitzensteuer 52->45 %, LT 3. Premier, EE-Wählerzahl korrigiert, RO-Miete +37,87 % = INS-Indexposition.
  start.py baut Länder-Radar mit (freiwilliger Schritt, --schnell = offline), Links in Dashboard/Zentrale/Erklärung. 280 Tests ok, Screenshots ok. Push 8378cbf.
- 16:42 Phase 9 fertig: Skeptiker Mitte+Süd (12) geprüft – u. a. PT-Mieten +300 % -> ~+200 %, AT-Handelsstreiks ergänzt, IT-Inflation 5,4 %, ES-Festnahmen korrigiert.
  Radar: 30/30 geprüft, Screenshot ok, 280 Tests ok. Phase 8 läuft: Lern-Schwelle robust + unabhängige Code-Prüfung (Agenten).
- 16:51 Code-Prüfung: 3 mittlere + 6 kleine Funde. Behoben: EURUSD lag im Sommer 1 Tag zu früh (gmtoffset), quellen_idx 1.0 -> Absturz, BOM,
  Backtest-Fingerabdruck, Stimmung true/"2", live.py lieferte ganzen Ordner (.git) -> nur Freigaben + Host-Prüfung. Lern-Regel robust (e1e811d):
  Übernahme 16:08 war in der Bestätigung Zufall -> Rücknahme beauftragt. Tests 299 ok.
- 17:02 Rücknahme geprüft (Gewichte 40/25/15/10/10, Abzüge 10/8, Deckel 0,7; 306 Tests). Voll-Lauf mit --neu 54 s, EURUSD nur noch Mo–Fr.
  Paket unverändert IWDA.AS 40 / EXHE.DE 40 / 4GLD.DE 20. Zeitmaschine mit alten Gewichten schlechter: 2021/22 Nasdaq 50 % + BTC 10 % -> 2022-01 −28,1 %,
  Kette Sharpe 0,65 (MSCI World 0,68), 17/32 besser als 60/40. Ehrlich: gelernte Gewichte vermieden das, aber nur im Trainingszeitraum.
  Protokoll 'Platz' -> 'Auswahl-Schritt' (war Wahl-Reihenfolge, keine Rangliste). Feinschliff-Agent für Restfunde gestartet.
- 17:19 Restfunde behoben (cbaedfb): Lern-Hinweis in Zeitmaschine (nur wenn Übernahme wirksam), Stresstest None = unvollständig, Gold-Satz aus Daten, VaR None.
  328 Tests ok, Demo-Screenshots geprüft. Gestartet: Design-Prüfer (Desktop+Handy, 4 Seiten) + README-Bauer (Bilder in docs/bilder).
- 17:27 Herzschlag: README geprüft (Bilder vorhanden, keine persönlichen Daten, Diagramme ok), gepusht. Design-Prüfer läuft; Plausi-Prüfer gestartet.
- 17:56 Plausi-Prüfung: Renditen/Drawdown/Euribor passen zu justETF/EZB/SSGA/Bitstamp. Fehler bestätigt + selbst nachgerechnet:
  Yahoo-EURUSD = 4-Uhr-Kurs -> Dollar-Anlagen mit 18 h altem Kurs umgerechnet (GLD€ Vola 18,3 % statt 15,6 %, Gleichlauf zu Xetra-Gold 0,66 -> 0,81).
  Behoben mit daten.devisen_abend (Abendkurs = nächster Devisen-Tag früh). 329 Tests, Paket unverändert, Zeitmaschine Ø 8,2 %, Sharpe 0,67.
- 18:09 Design-Prüfer brach ab (Verbindungsfehler); seine Änderungen geprüft (nur CSS/HTML), Hilfsserver Port 8799 beendet,
  Länder-Formeltabelle selbst behoben. Messung im echten 390-px-Rahmen: alle 4 Seiten ohne Überlauf; Handy-Bilder angesehen.
  README: Zahlen nach Wechselkurs-Fix (Ø 8,2 %, 18.915 €), Dashboard-Bild ohne Schnell-Band, Zeitmaschine-Bild neu. 329 Tests ok.
- 18:19 Recherche-Texte nannten veraltete Scores (z. B. BTC 35,8 statt 33,7; „alle drei ohne Abzüge“ falsch): Dashboard nennt jetzt das
  Text-Datum mit Hinweis, Anleihen/Immobilien-Zahlen entfernt, /analyse-Regel „keine Scores in Texten“. Test dazu, Screenshot ok, Push.
  Gestartet: Fortschritt-Bauer (Programmlauf-Balken in der Zentrale, letzter offener Plan-Punkt).
- 18:32 Fortschritt-Panel geprüft: 340 Tests, normaler Lauf 22 s, fortschritt.json 9/9 fertig, Screenshot über live.py ok.
  Logbuch: Design-Prüfer als abgebrochen vermerkt (stand fälschlich auf „aktiv“). Alle Plan-Punkte erledigt -> Phase 8 Runde 2:
  zweite unabhängige Code-Prüfung nur der heute neuen Teile (laender.py, Lern-Regel/Rücknahme, devisen_abend, Fortschritt, live.py-Freigabe).
- 19:01 Code-Prüfung 2 (heutige Teile): 5 Funde, 4 behoben + getestet: Zeitmaschine kannte am Stichtag späteren Wechselkurs
  (2/32 Auswahlen anders, beide zu Ungunsten -> Ø 8,1 %), Länder-Seite durch <!-- lahmlegbar, „ehrlicher Teil“ überschnitt sich
  mit Gelerntem, später Abruf datierte auf morgen. Bewusst gelassen: Rücknahme zählt als Lern-Termin (vom Lern-Prüfer so
  entschieden, verhindert sofortiges Wieder-Übernehmen). 345 Tests, Lauf ok, README/Bild aktualisiert, Push.
  Nächste Runde: Länder-Zahlen gegen offizielle Quellen (Stichprobe) -> docs/plausibilitaet_laender.md.
- 19:21 Länder-Plausi: 72 Zahlen (8 Länder) + 24 Steuersätze = amtliche Quellen (Eurostat/ONS/IMF/Weltbank/UNDP/PwC), Abweichung 0;
  LQ-Index für DE/RO/GB von Hand nachgerechnet = Seite. Stichprobe selbst gegen statistik.json geprüft. Fußnote „I“ nennt jetzt
  IMF-Definition der Schulden (nicht Maastricht). docs/plausibilitaet_laender.md. Tests ok, Push.
- 19:49 Daten-Prüfung (89af49d): Yahoo-EURUSD hatte 2008 Fantasiewerte (selbst gegen EZB geprüft: 08.12.2008 Yahoo 1,4918, EZB 1,2854)
  -> Scheinstürze bei allen Dollar-Anlagen; SXR8/SXRV vor 11/2010 unbrauchbar (Kurs tagelang gleich, dann −25 %), IWDA-Füllwerte 2009,
  VNA.DE Sprung 05/2022 (VONOY-Gegenprobe). Bereinigung beim Laden (Cache unverändert), Funde in ausgabe/datenpruefung.json + Dashboard.
  Echte Crashs bleiben (getestet). 375 Tests, Lauf ok, Paket unverändert. Zeitmaschine: Ø 9,0 %, 11/32 vs Welt, 19/32 vs 60/40,
  Kette 19.657 € (Sharpe 0,71). README + Bild aktualisiert.
- 20:05 Erklär-Seite (1f359df): neue Abschnitte Kursfehler-Filter, Wechselkurs-Uhrzeit + Zeitmaschine-Ergebnis, Lernen „Zufall oder echt?“,
  Länder-Radar, Programmlauf live; Trichter 31 Anlagen / 12 nicht kaufbar (selbst gegen universum.json geprüft).
  Korrigiert: „380 Quellen“ -> 446 (gezählt in recherche/laender). Desktop-Bild ganz angesehen, 375 Tests ok, Push.

- 20:13 Konsole = Zentrale: start.py zeigt jetzt [1/9] … [9/9] (vorher feste [1/7]…[7/7] in den Modulen, Lern-Abteilung und Länder-Radar
  ohne Nummer, Recherche-Hinweis nannte falschen Schritt). „vor 0 Tagen“ -> „heute“. Neuer Test, 376 Tests ok, Schnell-Lauf ok.
- 20:23 Zahlen-Abgleich (4a1582b): ~60 Zahlen auf README, Erklär-Seite, Zentrale, ARCHITEKTUR, Plausi-Docs gegen ausgabe/*.json,
  universum.json, profil.json verglichen – alles gleich bis auf 1 Stelle in ARCHITEKTUR.md (SXR8/IWDA-Score, jetzt mit Datum;
  selbst gegen bewertung.json geprüft: 58,09 / 65,56). Offen, nicht geprüft: Firmenzahl MSCI World steht als „rund 1.400“
  (universum.json), „rund 1.250“ (Recherche) und „über 1.000“ (Dashboard) – amtliche Zahl konnte nicht gelesen werden
  (MSCI-PDF nicht lesbar), darum nichts geändert. 376 Tests ok.
- 20:38 Review Kursfehler-Filter (unabhängiger Agent, nur lesen): keine Zahl falsch, Arrays synchron, echte Crashs bleiben.
  3 kleine Fehler behoben (heute nicht ausgelöst): unsortierte Eingabe kam unsortiert zurück; kaputter Eintrag in
  bestaetigte_spruenge wurde still übergangen (jetzt gemeldet); Partner mit endenden Daten galt als „bewegt sich nicht“.
  Dazu: Rücksprung zählt nur bis 4 Kalendertage. Ohne Partner entscheidet allein die Rücksprung-Regel – bleibt so
  (EURUSD-Fälle gegen EZB geprüft), steht jetzt ehrlich in ARCHITEKTUR.md. 5 neue Tests (alle rot ohne Fix, grün mit),
  381 Tests ok, datenpruefung.json vorher = nachher (236 Funde gleich), Schnell-Lauf ok, Dashboard-Bild angesehen.
- 20:46 Neuling-Test (Agent, frische Kopie in %TEMP%, nur README befolgt): klappt – 1. Lauf FERTIG in 77 s mit Internet,
  360/360 Länderzahlen, gleiches Paket 40/40/20 (Scores ±0,1 durch frischere Kurse), 381 Tests ok. README ergänzt:
  „Erste Installation“ (clone, pip install numpy, 1. Lauf ~1–2 min), --schnell erst nach normalem Lauf, Tagebuch-Datei
  ändert sich gewollt, Tests: 17 übersprungen ohne Kurse (selbst in frischer Kopie nachgezählt: OK skipped=17).
  Bewusst gelassen: /analyse-Skill nennt den eigenen Ordnerpfad (nur für diesen PC gedacht).
- 21:49 ENDE 24h-Lauf – Endprüfung: 381 Tests ok; start.py normal mit Internet FERTIG in 29 s (9/9, 360/360 Länderzahlen,
  11 Datenfehler bereinigt); Paket unverändert IWDA.AS 40 / EXHE.DE 40 / 4GLD.DE 20; Zeitmaschine Ø 9,0 %, schlechteste
  −28,1 %, Kette 196,6 (8,8 % p. a., Sharpe 0,71). Bilder Dashboard, Länder-Radar, Zentrale (http://127.0.0.1:8766) angesehen.
  Offen: MSCI-World-Firmenzahl (1.400 / 1.250 / über 1.000) nicht amtlich geklärt. Live-Ansicht (live.py, Port 8766) läuft weiter.
