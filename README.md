# 🎮 RisikoWerk

**Dein eigenes Risiko-Labor auf dem PC.** Python rechnet Aktien, Krypto, Immobilien, Anleihen und Gold durch,
KI-Agenten lesen dazu die Nachrichten im Internet – am Ende stehen **genau 3 Empfehlungen**, die zusammen **100 %** ergeben.

> ⚠️ Analyse, keine Anlageberatung, keine Garantie.

![Das Dashboard: 3 Empfehlungen als Ring, darunter Schwankung, schlimmster Crash und 5-Jahres-Aussicht](docs/bilder/dashboard.png)

---

## ▶️ Starten

```
🖱️  Doppelklick auf  RisikoWerk.bat
        │
        ├─ 1) ⭐ Ergebnisse öffnen sich im Browser          (python live.py → ausgabe/start.html)
        ├─ 2) 🧮 Analyse wird gerechnet                      (python start.py)
        └─ 3) ⭐ neue Ergebnisse öffnen sich                 (ausgabe/start.html)
```

**Die erste Seite heißt „Ergebnisse“** (`ausgabe/start.html`): drei Säulen mit **je 23 Bereichen** –
💶 **Investition** (das Paket gegen MSCI World und 60/40, mit Ampel) · 😊 **Lebensqualität** (30 Länder) ·
🔭 **Zukunft** (Länder-Prognosen + Paket in 5 Jahren). Jede Zahl mit Quelle; fehlt eine, steht grau „keine Daten“.
Die Agenten-Zentrale (Live-Ansicht der Agenten) ist nur noch ein kleiner Link oben rechts.

| Was du willst | Befehl (im Ordner `risikowerk`) |
|---|---|
| Alles rechnen (Kurse höchstens 1 Tag alt) | `python start.py` |
| ⚡ Nur neu rechnen, **ohne Internet** (gespeicherte Kurse – geht erst nach einem normalen Lauf) | `python start.py --schnell` |
| 🔄 Kurse auf jeden Fall frisch laden | `python start.py --neu` |
| 🛰️ Nur die Agenten-Zentrale (Live-Ansicht) | `python live.py` (Beenden: Strg+C) |
| 🗺️ Nur das Länder-Radar neu bauen | `python laender.py` (`--neu`, `--offline`) |
| ⭐ Nur die Ergebnis-Seite neu bauen (aus den gespeicherten Säulen) | `python ergebnis.py` |
| 💶😊🔭 Eine Säule neu rechnen | `python bereich_investition.py` · `python bereich_lq.py` · `python bereich_zukunft.py` (je `--offline`) |
| 🏢 Nur den Firmen-Radar neu bauen | `python firmen_seite.py` |
| 🕵️ **Komplett neue Recherche** mit Agenten | in **Claude Code** `/analyse` eintippen |

Danach `ausgabe/start.html` (Ergebnisse) oder `ausgabe/bericht.html` (Dashboard) doppelklicken – funktioniert auch ohne Internet.
Benötigt: Python 3 mit `numpy`. **Kein API-Schlüssel, kein Konto.**

**Erste Installation** (einmalig, auf einem neuen PC):
```
git clone https://github.com/w1982berlin-lab/risikowerk.git
cd risikowerk
pip install numpy
python start.py        # 1. Lauf lädt alle Kurse: braucht Internet, ca. 1–2 Minuten
```
Jeder Lauf schreibt den Tages-Eintrag in `lernen/tagebuch.jsonl` neu (das Gedächtnis der Prüf-Abteilung) –
dass `git status` diese Datei danach als geändert zeigt, ist gewollt.

### 🕵️ `/analyse` – was passiert da?

```
1 📥 Kurse laden + Ranglisten je Abteilung         (python start.py)
2 🏢🏢🏢🏢 4 Fach-Abteilungen recherchieren gleichzeitig
3 🕵️🕵️ 2 Skeptiker prüfen jede Aussage und jede Quelle
4 🧮 Neu rechnen, Tests, Regeln prüfen, Bildschirmfoto
5 💾 Recherche + Tagebuch speichern (Git)
6 🖼️ Bericht in Bildern an dich
```
Die Agenten sind Claude-Code-Helfer. Python selbst fragt nie eine KI. Anleitung: `.claude/skills/analyse/SKILL.md`.

---

## 🖥️ Die Seiten

### ⭐ Ergebnisse – `ausgabe/start.html` (erste Seite)
Oben ein Satz Ergebnis und drei große Karten, darunter je Säule die 23 Bereiche: Investition als Kacheln
(Paket · MSCI World · 60/40, Ampel besser/ähnlich/schlechter), Lebensqualität und Zukunft als Rangliste
plus Land-Auswahl (Deutschland vorgewählt) mit allen Werten, Jahr, Punkten und Quelle. Rechenweg sichtbar.

### 🏢 Firmen-Radar – `ausgabe/firmen.html`
165 große Firmen weltweit, je Firma 23 Bereiche mit Quelle. Dazu die **Pläne der Firmen** in Grafiken:
🎯 Ziel-Fahrplan · 💶 Geld-Plan · 📅 Termine · 🏭 Neue Standorte. Skeptiker-Agenten haben
die Pläne geprüft; was nicht belegt war, wurde gestrichen. Das **Firmen-Signal** auf der Ergebnis-Seite ist nur eine Anzeige
und ändert keine Empfehlung. Regeln und Quellen: `docs/firmen_radar.md`.

### 👤 Personen-Radar und 👨‍👩‍👧 Familien-Radar – `ausgabe/personen.html`, `ausgabe/familien.html`
48 bekannte Menschen und 123 reiche Familien: wo sie investieren und welche Ziele sie öffentlich nennen, jede Zeile mit Quelle.
Neu bauen: `python personen_seite.py`, `python familien_seite.py`. Regeln: `docs/familien_radar.md`.

### 🕰️ Leben 1950–2033 – `ausgabe/leben.html`
Wie war das Leben, wie ist es heute, was kommt bis 2033? Welt, Europa, Deutschland. Die Kurzfassung steht auf der ersten Seite.
Neu bauen: `python leben.py` (`--neu` holt frische Zahlen, behalten wird nur `leben/daten.json`).

### ⏳ Länger leben 2000–2050 – `ausgabe/laenger.html`
Wie lange leben wir, was hat sich seit 2000 geändert, wie alt werden Menschen, die heute leben? Mit Alters-Rechner und allen Forschungen samt Quelle.
Neu bauen: `python laenger.py` (`--neu` holt frische Zahlen). Forschungen: `laenger/forschung.json`, amtliche Tabellen: `laenger/kohorten.json`.

### 🌍 „Was will die Welt?“ – oben auf der ersten Seite
`welt.py` zählt alle Abteilungen zusammen: gemeinsame Interessen und Ziele der nächsten 5 Jahre. Neue Abteilung = eine Zeile in `ABTEILUNGEN`.
Das Aussehen aller Seiten steht in `forschung.py` (Regeln: `docs/design.md`).

### 📊 Dashboard – `ausgabe/bericht.html`
Oben „Einfach erklärt“ (siehe Bild ganz oben), darunter die Abteilungen, die Zeitmaschine, Bilanz, „Gelernt“ und Profi-Details.

**🏢 Abteilungen** – jede Fach-Abteilung zeigt ihr Podest (Top 3) und ihren Tipp:

![Abteilungen: Podest mit den besten 3 je Markt](docs/bilder/abteilungen.png)

**⏳ Prüf-Abteilung (Zeitmaschine)** – hätte RisikoWerk früher funktioniert? Grün = besser, Rot = schlechter:

![Zeitmaschine: 32 Test-Zeiträume, Vergleich mit Weltmarkt, Gleich-Mischung und 60/40](docs/bilder/zeitmaschine.png)

### 🗺️ Länder-Radar Europa – `ausgabe/laender.html`
30 Länder (EU + Großbritannien, Schweiz, Norwegen). Knopf oben = Thema der Karte, Klick auf ein Land = Steckbrief.

| 😊 Lebensqualität | 🤖 KI-Einschätzung |
|---|---|
| ![Karte Lebensqualität](docs/bilder/laender.png) | ![Karte KI-Einschätzung](docs/bilder/laender_ki.png) |

### 🛰️ Agenten-Zentrale – `agenten/zentrale.html` (über `python live.py`)
Live zusehen, welcher Agent gerade was tut: Fortschritt, Agenten-Team, Protokoll mit Quellen.

![Agenten-Zentrale: Plan-Fortschritt, Agenten-Karten und Live-Protokoll](docs/bilder/zentrale.png)

### ❓ So funktioniert's – `erklaerung.html`
Die ganze Maschine in Bildern: der Weg der Daten und was die Messgeräte bedeuten.

![Erklär-Seite: Fließband vom Internet bis zu den 3 Empfehlungen](docs/bilder/erklaerung.png)

---

## 🏭 Der Ablauf als Bild

**Das Fließband** (`python start.py`, alles auf deinem PC):

```mermaid
flowchart TD
    A["📥 Kurse laden<br/>daten.py"] --> B["📏 Kennzahlen<br/>risiko.py"]
    B --> C["💥 Szenarien / Crash-Tests<br/>szenarien.py"]
    C --> D["📰 Recherche lesen<br/>recherche/*.json"]
    D --> E["🎓 Lern-Abteilung<br/>lernen.py · höchstens alle 7 Tage"]
    E --> F["🧮 Bewertung 0–100<br/>bewertung.py"]
    F --> G["⏳ Prüf-Abteilung (Zeitmaschine)<br/>backtest.py"]
    G --> H["🏆 3 Empfehlungen + Dashboard<br/>empfehlung.py → bericht.html"]
    H --> I["🗺️ Länder-Radar<br/>laender.py → laender.html"]
```

**Die Agenten-Schleife** (`/analyse` in Claude Code, liest im Internet):

```mermaid
flowchart LR
    N["🌐 Nachrichten<br/>& Quellen"] --> AK["📈 Aktien & ETFs"]
    N --> KR["🪙 Krypto"]
    N --> IM["🏠 Immobilien"]
    N --> AG["🛡️ Anleihen & Gold"]
    AK --> S["🕵️ Skeptiker<br/>prüfen jede Quelle"]
    KR --> S
    IM --> S
    AG --> S
    S -->|"✅ geprüft"| J["📄 recherche/*.json"]
    S -->|"❌ erfunden / ohne Quelle"| X["🗑️ fliegt raus"]
    J --> D2["➡️ Fließband Schritt 📰"]
```

Wichtig: Die Recherche zählt nur **10 %** zum Score. Ein Tipp einer Abteilung entscheidet nur bei Gleichstand
(höchstens 1,0 Punkte Abstand) – sonst gewinnen die Zahlen.

---

## 🏢 Die Abteilungen

| | Abteilung | Was sie macht |
|---|---|---|
| 📈 | **Aktien & ETFs** | Top 3 Aktien-Fonds, Nachrichten dazu, ein Tipp |
| 🪙 | **Krypto** | Bitcoin & Co. – höchstens 10 % Anteil, weil früher über 60 % Verlust |
| 🏠 | **Immobilien** | Immobilien-Fonds und -Aktien (REITs) |
| 🛡️ | **Anleihen & Gold** | Die Stoßdämpfer: machen das Paket ruhiger |
| 🕵️ | **Skeptiker** | Prüfen jede Aussage und Quelle – Erfundenes fliegt raus |
| ⏳ | **Prüf-Abteilung** | Zeitmaschine: testet die Regeln an 32 Stichtagen seit 2018 |
| 🎓 | **Lern-Abteilung** | Probiert 48 Regel-Varianten, übernimmt nur klar bessere |
| 📒 | **Tagebuch & Bilanz** | Merkt sich jede Empfehlung und rechnet nach 1, 3, 6, 12 Monaten nach |
| 🗺️ | **Länder-Radar** | 30 Länder: Lage, Lebensqualität, Preise, Steuern, KI-Einschätzung |

---

## ⚖️ Ehrlich: die Grenzen

- **Analyse, keine Anlageberatung, keine Garantie.** Vergangenheit sagt nichts sicher über die Zukunft.
- Steuern, Gebühren und Inflation sind **nicht** eingerechnet.
- **Was die Zeitmaschine sagt** (Stand 22.12.2026, `ausgabe/pruefung.json`, 32 Test-Zeiträume à 12 Monate, 2018–2025):

| | 🎮 RisikoWerk | 🌍 MSCI World allein | ⚖️ 60/40 |
|---|---|---|---|
| Ø Gewinn in 12 Monaten | **+9,0 %** | +13,4 % | +8,0 % |
| Schlechteste 12 Monate | −28,1 % | −13,5 % | −15,5 % |
| Größter Absturz (Kette 2018–2026) | **−30 %** | −34 % | −21 % |
| Aus 10.000 € wurden (2018–2026) | 19.657 € | 24.686 € | 17.439 € |
| RisikoWerk war besser in | – | 11 von 32 | 19 von 32 |

```
Ertrag   🌍 ████████████▌  12,0 % pro Jahr
         🎮 ████████▊      8,8 % pro Jahr      ➜ weniger Gewinn als der Weltmarkt
Absturz  🌍 ██████████████████  −34 %
         🎮 ███████████████     −30 %          ➜ nur etwas kleiner
```

Heißt: **weniger Ertrag als der MSCI World**, die Abstürze waren **nur teilweise kleiner** (der größte etwas,
das schlechteste Einzeljahr sogar schlimmer). Dazu: In der Zeitmaschine gibt es keine Nachrichten, und die
Anlagen-Liste wurde heute ausgesucht – das macht den Test eher zu freundlich. Die Zahlen ändern sich mit jedem Lauf;
die aktuellen stehen im Dashboard unter „Prüf-Abteilung“.

---

## 🔌 Datenquellen – alle kostenlos, kein API-Schlüssel

| Quelle | Wofür |
|---|---|
| Yahoo Finance | Tageskurse ab 2005, Wechselkurse, US-Zinsen |
| CoinGecko | Krypto-Marktdaten |
| EZB (Europäische Zentralbank) | Sicherer Euro-Zins (3-Monats-Euribor) |
| Eurostat, Weltbank, UNDP, IMF, ONS | Länder-Radar: Inflation, Arbeitslosigkeit, Preise, Lebensqualität |
| Natural Earth | Europa-Karte (gemeinfrei) |
| Nachrichten-Seiten (über die Agenten) | Recherche – jede Aussage mit Titel, Link und Datum |

Gespeichert wird in `cache/` (Kurse 1 Tag, Länder-Zahlen 7 Tage).

---

## 📁 Ordner auf einen Blick

```
risikowerk/
├─ RisikoWerk.bat        🖱️ Doppelklick-Start
├─ start.py              ▶️ ganzes Fließband
├─ live.py               🛰️ Agenten-Zentrale im Browser
├─ laender.py            🗺️ Länder-Radar
├─ daten.py · risiko.py · szenarien.py · bewertung.py · backtest.py · empfehlung.py · lernen.py · tagebuch.py
├─ profil.json           ⚙️ Regeln & Gewichte (Lern-Abteilung darf manche ändern)
├─ universum.json        📋 welche 31 Anlagen geprüft werden
├─ recherche/            📰 Agenten-Recherche (Märkte + recherche/laender/)
├─ lernen/               📒 Tagebuch, Lern-Historie, Sicherungen
├─ agenten/              🛰️ Zentrale + Logbuch
├─ ausgabe/              📊 fertige Seiten (wird bei jedem Lauf neu gebaut, nicht in Git)
├─ cache/                💾 gespeicherte Kurse (nicht in Git)
├─ tests/                ✅ automatische Tests
├─ docs/bilder/          🖼️ Bilder für dieses README
└─ ARCHITEKTUR.md        🔧 Bauplan mit allen technischen Details
```

## ✅ Tests

```
python -m unittest discover -s tests
```
Brauchen kein Internet und laufen in ca. 10–20 Sekunden. In einer frischen Kopie ohne gespeicherte Kurse werden
17 Tests übersprungen (sie prüfen die echten Kurse), bis einmal `python start.py` lief. Mehr dazu in `tests/README.md`.

Technische Details (Formeln, Gewichte, Filter, Schemas): **[ARCHITEKTUR.md](ARCHITEKTUR.md)**.
