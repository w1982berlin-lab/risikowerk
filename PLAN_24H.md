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
- [~] backtest.py: Stichtage quartalsweise ab 2018, nur Daten bis Stichtag, 12 Monate halten
- [ ] Vergleich: MSCI World · gleichgewichtete Mischung · 60/40
- [ ] Test "kein Blick in die Zukunft" (automatisch)
- [ ] Dashboard-Bereich "Prüf-Abteilung" mit Grafik

### Phase 4 – Tagebuch + Lern-Abteilung
- [ ] lernen/tagebuch.jsonl: jede Analyse speichert ihre Empfehlungen · Bilanz früherer Empfehlungen
- [ ] lernen.py: Gewichte testen (Training alt / Bestätigung neu), nur bei echter Verbesserung übernehmen
- [ ] Dashboard: "Bilanz" + "Was hat das System gelernt?"

### Phase 5 – Fach-Abteilungen + /analyse
- [ ] Ranglisten je Klasse (ausgabe/abteilungen.json) + Abteilungs-Karten im Dashboard
- [ ] Feld `abteilungs_empfehlung` in recherche/*.json (Schema + Prüfung)
- [ ] Claude-Code-Befehl `/analyse` (.claude/skills/analyse/SKILL.md): kompletter Ablauf mit
      4 Fach-Agenten parallel → Skeptiker → Rechnen → Prüfen → Lernen → Dashboard

### Phase 6 – Prozess verkürzen
- [ ] `RisikoWerk.bat`: Doppelklick = Analyse rechnen + Dashboard + Agenten-Zentrale öffnen
- [ ] Schneller: Downloads parallel, Cache klug, `start.py --schnell` (nur neu rechnen)
- [ ] Agenten-Zentrale zeigt Fortschrittsbalken der Pipeline (Schritt x von 7)

### Phase 7 – Erster kompletter /analyse-Lauf
- [ ] Frische Recherche durch 4 Fach-Agenten + Skeptiker, Ergebnis prüfen, Tagebuch-Eintrag

### Phase 8 – Qualitätsschleifen (bis Ende der 24 h wiederholen)
- [ ] Unabhängige Code-Prüfung (Agent ohne Vorwissen) → Funde beheben → Tests → Commit
- [ ] Dashboard-Durchsicht (Desktop + Handy-Breite) → Darstellungsfehler beheben
- [ ] Rechen-Plausibilität gegen unabhängige Werte prüfen
- [ ] README mit Bildern für den Nutzer

## Protokoll (Chef trägt nach jedem Meilenstein ein)
- 21:45 Plan erstellt. Stand: Pipeline, Gaming-Dashboard, geprüfte Recherche (85 Quellen),
  Agenten-Zentrale, Erklär-Seite fertig. Verbesserer läuft.
- 22:05 Phase 1 geprüft: neue Empfehlung IWDA.AS 40 % / EXHE.DE 40 % / 4GLD.DE 20 %, Einfach-Modus ok (Screenshot). Erster Push (main).
- 22:15 Phase 2: 105 Tests von Test-Abteilung, 4 echte Fehler gefunden -> vom Chef behoben, 106 Tests grün, Push.
  Offen für Phase 8: Szenarien-Regressionstest ist nur ein Quelltext-Check -> echten Test mit Mock schreiben.
- 22:15 Phase 3 gestartet (Prüf-Abteilung + Euro-Zins als sicherer Zins).
