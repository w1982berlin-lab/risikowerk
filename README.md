# RisikoWerk

Risiko-Analyse für Aktien & ETFs, Krypto, Immobilien, Anleihen und Gold – nach dem Prinzip der großen
Fondshäuser, aber auf dem eigenen PC. Am Ende stehen **genau 3 Empfehlungen** aus 3 verschiedenen
Anlage-Klassen, deren Anteile zusammen **100 %** ergeben.

> Analyse, keine Anlageberatung, keine Garantie.

## Starten

```
cd risikowerk
python start.py
```

Danach `ausgabe/bericht.html` mit Doppelklick öffnen (funktioniert auch ohne Internet).
`python start.py --neu` lädt die Kurse sofort neu (sonst werden sie einen Tag lang wiederverwendet).
`python start.py --schnell` rechnet nur neu – **ohne Download**, mit den gespeicherten Kursen aus `cache/`
(zeigt an, von welchem Tag die Kurse sind; der Bericht trägt dann ein blaues Band „Schnell-Modus“).

### Komplette Analyse mit Agenten: `/analyse`

In **Claude Code** (im Ordner `risikowerk`) einfach `/analyse` eintippen. Dann läuft alles von selbst:

```
1 📥 Kurse laden + Ranglisten je Abteilung      (python start.py)
2 🏢🏢🏢🏢 4 Fach-Abteilungen recherchieren gleichzeitig (Aktien & ETFs, Krypto, Immobilien, Anleihen & Gold)
3 🕵️🕵️ 2 Skeptiker prüfen jede Aussage und jede Quelle
4 🧮 Neu rechnen, Tests, Prüfung der Regeln, Bildschirmfoto des Berichts
5 💾 Recherche + Tagebuch speichern (Git)        6 🖼️ Bericht in Bildern an dich
```
Die Anleitung dafür steht in `.claude/skills/analyse/SKILL.md`. Ein API-Schlüssel ist nicht nötig – die Agenten sind
Claude-Code-Helfer, Python selbst fragt nie eine KI.

Benötigt: Python 3 mit `numpy`. Kein API-Schlüssel, kein Konto.

### Länder-Radar Europa: `python laender.py`

Baut `ausgabe/laender.html`: eine Karte mit 30 Ländern (EU + Großbritannien, Schweiz, Norwegen) zum Umschalten
(Lebensqualität, KI-Einschätzung, politische Stabilität, Inflation, Arbeitslosigkeit, Preise für Lebensmittel und Wohnen,
Mehrwert- und Spitzensteuer), einen Steckbrief je Land und zwei sortierbare Tabellen („Kosten & Steuern“, „Lage &
Lebensqualität“). Die amtlichen Zahlen kommen von Eurostat, ONS, IMF, Weltbank und UNDP (ohne Schlüssel, 7 Tage
gespeichert in `cache/laender/`); die KI-Einschätzung aus `recherche/laender/{Land}.json` zählt für die Karte erst nach
Skeptiker-Prüfung. `--neu` lädt sofort neu, `--offline` nutzt nur Gespeichertes. (Noch nicht Teil von `start.py`.)

## Was passiert in den Schritten?

| Schritt | Datei | Was es tut |
|---|---|---|
| 1 | `daten.py` | Lädt Tageskurse ab 2005 von Yahoo Finance (gerechnet wird mit den letzten 10 Jahren), den Euro-Zins (3-Monats-Euribor) von der EZB und Marktdaten von CoinGecko. Speichert alles in `cache/`. Mit Pausen und mehreren Versuchen; fehlerhafte Anlagen werden übersprungen und im Bericht genannt. |
| 2 | `risiko.py` | Rechnet alle Kurse in Euro um und berechnet je Anlage: Rendite, Schwankung, Sharpe, Sortino, größter Verlust, VaR/CVaR, Beta, Trend, 12-Monats-Entwicklung und die Korrelationen. |
| 3 | `szenarien.py` | Stresstests (Corona-Crash, Zinsschock 2022, Krypto-Winter, gedachte Crashs) und eine Monte-Carlo-Simulation mit 5 000 möglichen Verläufen über 5 Jahre. |
| 4 | `recherche/` | Recherche-Agenten legen hier ihre Markteinschätzung mit Quellen ab (eine Datei je Klasse). Fehlt eine Datei, zählt die Stimmung als neutral. |
| 5 | `bewertung.py` | Score 0–100 je Anlage: Rendite pro Risiko 40 %, Absicherung 25 %, Diversifikation 15 %, Trend 10 % (gedeckelt), Recherche 10 %. Rendite/Risiko und Absicherung mischen 10 Jahre und die letzten 5 Jahre. Abzüge: Anleihen in fremder Währung (Wechselkurs-Risiko für Euro-Anleger), eng gestreute Anlagen (`"breite": "eng"`, z. B. Nasdaq-100). Filter: weniger als 3 Jahre Daten = raus; früher mehr als 60 % Verlust = höchstens 10 % Anteil. |
| + | Fach-Abteilungen | **4 Abteilungen** (Aktien & ETFs, Krypto, Immobilien, Anleihen & Gold): `bewertung.py` schreibt je Abteilung die Top 3 nach Score nach `ausgabe/abteilungen.json`. Die Fach-Agenten dürfen in ihrer Recherche-Datei einen Tipp abgeben (`abteilungs_empfehlung`: Ticker, Begründung, Vertrauen 1–5, Gegenargumente). Der Tipp zählt nur nach Skeptiker-Prüfung und wirkt nur als **Zünglein an der Waage**: Liegen zwei Anlagen derselben Klasse höchstens 1,0 Punkte auseinander (`profil.json` → `abteilungen.gleichstand_punkte`), wird der Tipp genommen. Bereich „🏢 Abteilungen“ im Bericht. |
| 6 | `backtest.py` | **Prüf-Abteilung (Zeitmaschine):** springt an 32 Stichtage seit 2018 zurück, wählt dort mit denselben Regeln nur aus Kursen bis zu diesem Tag, hält 12 Monate und vergleicht mit MSCI World, Gleich-Mischung und 60/40. Ergebnis `ausgabe/pruefung.json`; wird nur neu gerechnet, wenn sich Kurse oder Regeln ändern. |
| 7 | `empfehlung.py` | Wählt 3 Anlagen aus verschiedenen Klassen (mindestens eine zum Wachsen, eine zum Stabilisieren, keine fast gleichen, nichts unter dem sicheren Zins, wenn die Klasse Besseres hat), verteilt 100 % und baut den Bericht: oben „Einfach erklärt“ mit Bildern, dann die „Prüf-Abteilung“, darunter „Profi-Details“. Alte Berichte landen in `ausgabe/archiv/`. |
| + | `tagebuch.py` | **Tagebuch & Bilanz:** Jeder Lauf von `start.py` schreibt die 3 Empfehlungen mit Datum und Euro-Kurs in `lernen/tagebuch.jsonl` (höchstens ein Eintrag pro Tag – ein zweiter Lauf am selben Tag ersetzt den ersten). Bei jedem Lauf wird nachgerechnet, was nach 1, 3, 6 und 12 Monaten daraus wurde, im Vergleich zum Weltmarkt (`ausgabe/bilanz.json`, Bereich „Bilanz“ im Bericht). |
| + | `lernen.py` | **Lern-Abteilung:** probiert 48 Varianten der Score-Gewichte, Abzüge und des Trend-Deckels in der Zeitmaschine aus (Training = ältere Stichtage, Bestätigung = neueste ~1/3). Übernommen wird nur, was in beiden Tests klar besser ist (Ziel = Ertrag pro Risiko minus Strafe für Absturz) und nicht mehr Verlust bringt; Sicherheits-Grenzen bleiben immer gleich. Läuft über `start.py` höchstens alle 7 Tage, sonst `python lernen.py` (`--trocken` = nur anzeigen). Entscheidungen: `lernen/historie.jsonl`, Sicherung alter Profile: `lernen/sicherung/`. |

## Anpassen

- `universum.json` – welche Anlagen geprüft werden (Ticker wie bei Yahoo Finance), mit Fondssitz (`domizil`) und
  `kaufbar_eu` (true = für Privatanleger in der EU kaufbar; US-Fonds ohne Basisinformationsblatt = false, nur Vergleich).
- `profil.json` – Gewichte des Scores, Höchstanteile je Klasse (Aktien 60 %, Anleihen 40 %, Immobilien 25 %, Gold 20 %, Krypto 10 %),
  Währungsregel, sicherer Zins (`sicherer_zins`, Standard Euribor 3 Monate, Ersatz ^IRX), Konzentrations-Abzug,
  Rückblick-Mischung (10/5 Jahre), Szenarien, Monte-Carlo, Prüf-Abteilung (`pruefung`: erster Stichtag, Abstand, Haltedauer, Vergleiche),
  Lern-Abteilung (`lernen`: Abstand in Tagen, Anzahl Varianten, Schwelle, Toleranz),
  Kaufbarkeits-Regel (`kaufbarkeit.nur_kaufbare_empfehlen`, Standard an) und Anleihen-Regel
  (`filter.anleihen_rendite_bis_faelligkeit_nutzen`: geprüfte heutige Rendite bis Fälligkeit statt Rückblick, nur im echten Lauf).

## Gut zu wissen

- Alle Zahlen sind in Euro. US-Dollar-Kurse werden mit dem täglichen Wechselkurs umgerechnet.
- Krypto wird an 7 Tagen gehandelt, Börsen an 5 – Vergleiche zwischen Anlagen nutzen daher Wochen- bzw. Monatswerte.
- Die Monte-Carlo-Simulation nutzt die letzten 5 Jahre. Waren diese besonders gut, ist sie eher zu optimistisch.
- Sicherer Zins = 3-Monats-Euribor (EZB, Monatsdurchschnitt), passend für einen Euro-Anleger.
- Steuern, Gebühren und Inflation sind nicht eingerechnet.
- Empfohlen wird nur, was man in der EU als Privatanleger kaufen kann. US-ETFs (z. B. SPY, AGG, GLD) haben meist kein
  Basisinformationsblatt (PRIIPs) und stehen darum nur grau zum Vergleich im Bericht.
