# Plausibilitäts-Prüfung: unsere Rechnung gegen fremde Werte

Stand: 22.12.2026. Unsere Werte: Cache `cache/kurse/*.json` (Yahoo, adjclose, in EUR über `daten.lade_kurse_eur`),
gerechnet mit den Bausteinen aus `risiko.py` (`tagesrenditen`, `perioden_pro_jahr`, `max_drawdown`, Zeitfenster
wie `kennzahlen_zeitraum`). Kalenderjahr = letzter Kurs am/vor 31.12. Vorjahr bis letzter Kurs am/vor 31.12.
Fremde Werte am 22.12.2026 abgerufen. Grenzen laut Auftrag: Rendite > 1 Prozentpunkt (Pp), Vola/Drawdown > 2 Pp
müssen erklärt werden.

**Ergebnis in einem Satz:** Renditen, Drawdowns und Euribor stimmen. Ein Fehler ist bestätigt: Bei Dollar-Anlagen
wird mit einem Wechselkurs von etwa 4 Uhr morgens desselben Tages umgerechnet, also etwa 18 Stunden vor dem
US-Börsenschluss. Dadurch ist die **Tages-Schwankung aller Dollar-Anlagen zu hoch** (siehe Abschnitt 3).

## 1. ETFs gegen justETF (Werte in EUR, inkl. Ausschüttungen)

Quellen (alle am 22.12.2026 abgerufen):
IWDA.AS <https://www.justetf.com/de/etf-profile.html?isin=IE00B4L5Y983> ·
SXR8.DE <https://www.justetf.com/de/etf-profile.html?isin=IE00B5BMR087> ·
EXHE.DE <https://www.justetf.com/de/etf-profile.html?isin=DE0002635265> ·
IQQ6.DE <https://www.justetf.com/de/etf-profile.html?isin=IE00B1FZS350> ·
4GLD.DE <https://www.justetf.com/de/etf-profile.html?isin=DE000A0S9GB0>

| Anlage | Größe | unser Wert | justETF | Abw. (Pp) | erklärt? |
|---|---|---:|---:|---:|---|
| IWDA.AS | 2022 | −13,54 % | −12,96 % | −0,58 | ja |
| IWDA.AS | 2023 | 19,89 % | 19,55 % | +0,34 | ja |
| IWDA.AS | 2024 | 27,23 % | 26,24 % | +0,99 | ja, knapp unter 1 Pp: Börsenkurs Amsterdam (17:30 Uhr) statt Fondswert (NAV); 2022–25 zusammen nur 0,4 Pp Unterschied |
| IWDA.AS | 2025 | 7,08 % | 7,12 % | −0,04 | ja |
| IWDA.AS | 3 J gesamt | 59,49 % | 59,49 % | 0,00 | ja |
| IWDA.AS | 5 J gesamt | 68,28 % | 69,40 % | −1,12 | ja: über 5 Jahre gerechnet, das sind ca. 0,2 Pp pro Jahr (Stichtag/NAV) |
| IWDA.AS | Vola 1 J / 3 J / 5 J | 13,19 / 13,93 / 14,37 % | 13,07 / 13,69 / 14,95 % | +0,1 / +0,2 / −0,6 | ja |
| IWDA.AS | max. Drawdown 3 J | −21,59 % | −20,45 % | −1,14 | ja (< 2) |
| IWDA.AS | max. Drawdown seit Auflage* | −33,63 % | −33,91 % | +0,28 | ja |
| SXR8.DE | 2022 / 2023 | −14,31 / 22,47 % | −13,30 / 21,54 % | −1,01 / +0,93 | ja: Jahresgrenze (Xetra-Schluss 30.12. vs. NAV 31.12.); 2022+23 zusammen 0,4 Pp |
| SXR8.DE | 2024 / 2025 | 32,32 / 4,73 % | 32,62 / 3,96 % | −0,30 / +0,77 | ja |
| SXR8.DE | 1 J / 3 J / 5 J gesamt | 17,83 / 63,81 / 74,83 % | 18,61 / 63,58 / 76,47 % | −0,8 / +0,2 / −1,6 | ja (5 J ≈ 0,3 Pp pro Jahr) |
| SXR8.DE | Vola 1 J / 3 J / 5 J | 13,94 / 15,14 / 15,48 % | 15,43 / 16,39 / 17,86 % | −1,5 / −1,3 / **−2,4** | ja: justETF rechnet vermutlich mit dem NAV (US-Schluss, in EUR mit dem Kurs von 16 Uhr London umgerechnet). Diese Zeitverschiebung erhöht die Tages-Schwankung (derselbe Effekt wie in Abschnitt 3). Mit Monatsrenditen gerechnet: SXR8.DE 14,49 % = SPY in EUR 14,26 % |
| SXR8.DE | max. Drawdown 3 J / seit Auflage* | −23,32 / −33,78 % | −22,60 / −33,71 % | −0,7 / −0,1 | ja |
| EXHE.DE | 2022 / 2023 / 2024 / 2025 | −13,11 / 5,29 / 2,81 / 2,34 % | −13,32 / 5,42 / 2,82 / 2,40 % | +0,2 / −0,1 / 0,0 / −0,1 | ja: Ausschüttungen sind in adjclose enthalten |
| EXHE.DE | 1 J / 3 J / 5 J gesamt | 0,55 / 5,46 / −3,83 % | 0,75 / 5,76 / −3,78 % | −0,2 / −0,3 / −0,1 | ja |
| EXHE.DE | Vola 1 J / 3 J / 5 J | 2,74 / 2,69 / 3,94 % | 2,27 / 2,24 / 3,58 % | +0,5 / +0,5 / +0,4 | ja |
| EXHE.DE | max. Drawdown 5 J / gesamt | −14,17 / −16,57 % | −14,22 / −16,42 % | +0,1 / −0,2 | ja |
| IQQ6.DE | 2022 / 2023 | −19,49 / 5,91 % | −19,63 / 5,16 % | +0,1 / +0,8 | ja |
| IQQ6.DE | 2024 / 2025 | 5,64 / −2,90 % | 7,38 / −4,27 % | **−1,74 / +1,37** | ja: Jahresgrenze (Xetra handelt am 31.12. nicht). 2024+25 zusammen: 2,58 % vs. 2,79 % |
| IQQ6.DE | 1 J / 3 J / 5 J gesamt | 16,96 / 19,81 / 3,78 % | 16,26 / 19,76 / 3,54 % | +0,7 / 0,0 / +0,2 | ja |
| IQQ6.DE | Vola 1 J / 3 J / 5 J | 11,53 / 12,84 / 14,46 % | 10,94 / 15,48 / 16,26 % | +0,6 / **−2,6** / −1,8 | ja: wie bei SXR8 (NAV in USD, Zeitverschiebung bei der Umrechnung) |
| IQQ6.DE | max. Drawdown 3 J / 5 J | −19,95 / −29,83 % | −17,95 / −29,16 % | −2,0 / −0,7 | ja (genau an der Grenze, Börsen- vs. NAV-Kurse) |
| IQQ6.DE | max. Drawdown seit Auflage | −41,83 % | −69,28 % | — | ja: Yahoo-Kurse erst ab 12/2008, der Finanzkrisen-Absturz fehlt. Für die Bewertung egal (nur 10 Jahre) |
| 4GLD.DE | 2022 / 2023 / 2024 / 2025 | 7,12 / 9,32 / 34,57 / 49,32 % | 7,11 / 9,31 / 34,66 / 49,12 % | 0,0 / 0,0 / −0,1 / +0,2 | ja |
| 4GLD.DE | 1 J gesamt | −10,71 % | −8,66 % | **−2,05** | ja: Stichtag-Effekt. Gold schwankt stark (27 % Vola); je nach Start/Ende (17. oder 22.12.) liegt unser Wert zwischen −6,7 % und −10,7 % |
| 4GLD.DE | 3 J / 5 J gesamt | 80,26 / 112,44 % | 82,25 / 113,92 % | −2,0 / −1,5 | ja: über 3 bzw. 5 Jahre, gleicher Stichtag-Effekt (≈ 0,4 Pp pro Jahr) |
| 4GLD.DE | Vola 1 J / 3 J / 5 J | 26,94 / 20,13 / 17,61 % | 26,99 / 19,90 / 17,43 % | 0,0 / +0,2 / +0,2 | ja |
| 4GLD.DE | max. Drawdown 1–5 J / seit Auflage | −30,28 / −36,79 % | −30,34 / −36,79 % | +0,1 / 0,0 | ja |

\* „Seit Auflage“: bei uns ab dem ersten Yahoo-Kurs. In `kennzahlen.json` steht der 10-Jahres-Wert; der ist hier gleich, weil der Corona-Absturz innerhalb der 10 Jahre liegt.

**Warum nicht jeder Wert genau passt:** justETF rechnet mit dem Fondswert (NAV, Stand Fondsende 31.12.), wir mit
Börsenkursen (Xetra/Amsterdam, Schluss 17:30 Uhr; am 31.12. meist kein Handel). Was am 31.12. passiert, zählt bei
justETF noch zum alten Jahr, bei uns schon zum neuen. Über mehrere Jahre gleicht sich das aus.

## 2. Bitcoin (BTC-USD, bei uns in EUR umgerechnet) gegen Bitstamp BTC/EUR

Quelle: Bitstamp-Tageskerzen BTC/EUR (Schluss UTC), <https://www.bitstamp.net/api/v2/ohlc/btceur/?step=86400&limit=1&start=…>, abgerufen 22.12.2026.

| Jahr | unser Wert | Bitstamp | Abw. (Pp) | erklärt? |
|---|---:|---:|---:|---|
| 2021 | 73,41 % | 71,54 % | +1,87 | ja: bei 70 % Rendite macht ein Tag alter Wechselkurs schnell 1–2 Pp aus; mit passendem Kurs 70,99 % |
| 2022 | −62,04 % | −62,03 % | 0,0 | ja |
| 2023 | 146,02 % | 148,95 % | −2,93 | ja: relativ nur 1,2 % Unterschied; Wechselkurs-Zeitpunkt (mit passendem Kurs 147,42 %) und Preisunterschied Bitstamp/Yahoo-Durchschnitt |
| 2024 | 135,12 % | 134,70 % | +0,42 | ja |
| 2025 | −17,03 % | −17,39 % | +0,36 | ja |
| 2026 bis 21.12. | −43,46 % | −43,53 % | +0,07 | ja |

## 3. Euro-Umrechnung von Dollar-Anlagen: Fehler bestätigt

Quellen: EZB-Referenzkurse USD/EUR, <https://data-api.ecb.europa.eu/service/data/EXR/D.USD.EUR.SP00.A?format=csvdata>
(Tageswerte 2021–22.12.2026); Yahoo-Rohdaten EURUSD=X (`query1.finance.yahoo.com/v8/finance/chart/EURUSD=X`);
SSGA GLD <https://www.ssga.com/us/en/intermediary/etfs/spdr-gold-shares-gld> (YTD bis 30.11.2026), alle am 22.12.2026 abgerufen.

**Höhe der Umrechnung stimmt:**

| Größe | unser Wert | fremder Wert | Abw. | erklärt? |
|---|---:|---:|---:|---|
| GLD 2024 in EUR | 34,71 % | Gold in EUR (Xetra-Gold, justETF) 34,66 % | +0,05 | ja |
| GLD YTD bis 30.11.2026 in USD | −16,19 % | SSGA Marktwert −16,19 % | 0,00 | ja |
| GLD YTD bis 30.11.2026 in EUR | −9,95 % | SSGA −16,19 % × EZB-Kurs (1,1750 → 1,0894) = −9,60 % | −0,35 | ja (Zeitpunkt des Wechselkurses, s. u.) |

**Aber der Zeitpunkt ist falsch:** Yahoo nennt beim Tageswert von EURUSD=X als „Schluss“ den Kurs von etwa
4 Uhr morgens (MEZ) desselben Tages, nicht den Kurs am Abend. Beispiel aus den Rohdaten: 31.12.2024
Eröffnung 1,0406 = Schluss 1,0406 (tatsächlicher Abendkurs etwa 1,035). `daten.lade_kurse_eur` nimmt für einen
US-Schlusskurs (22 Uhr) also einen Wechselkurs, der etwa 18 Stunden älter ist. Drei unabhängige Prüfungen:

1. Tagesänderungen Yahoo-Kurs gegen EZB-Kurs (14:15 Uhr), 2021–2026: Korrelation mit dem EZB-Kurs desselben Tages 0,56,
   mit dem Vortag 0,41, mit dem Folgetag 0,00. Daraus folgt: Yahoo-Kurs liegt zeitlich **vor** 14:15 Uhr, etwa 4 Uhr.
2. GLD in EUR gegen Xetra-Gold (echte Euro-Kurse), Tagesrenditen: Mit dem bisherigen Kurs ist die Korrelation 0,55–0,73 und
   die Schwankung 2,6–3,6 Pp zu hoch. Mit dem Kurs vom nächsten Morgen (also etwa 6 Stunden nach US-Schluss): Korrelation 0,75–0,86,
   Schwankung fast gleich wie Xetra-Gold. Das gilt in jedem 4-Jahres-Abschnitt von 2010 bis 2026.
3. Wochen- und Monatsrenditen sind kaum betroffen (SXR8.DE und SPY in EUR haben mit Monatsrenditen die gleiche Schwankung).

Auswirkung auf `kennzahlen.json` (10 Jahre, Tagesrenditen; „bisher“ = jetzt, „richtig“ = Kurs vom nächsten Morgen):

| Ticker | Vola bisher → richtig | Sharpe bisher → richtig | VaR 95 % 1 Tag bisher → richtig |
|---|---|---|---|
| GLD | 18,24 → 15,61 % (Xetra-Gold: 15,16 %) | 0,58 → 0,68 | 1,74 → 1,48 % |
| IAU | 18,18 → 15,55 % | 0,59 → 0,69 | 1,76 → 1,50 % |
| VGK | 19,82 → 16,97 % | 0,40 → 0,47 | 1,81 → 1,53 % |
| URTH | 18,68 → 17,29 % | 0,59 → 0,64 | 1,76 → 1,55 % |
| EEM | 22,34 → 20,46 % | 0,28 → 0,31 | 2,12 → 1,94 % |
| SPY | 19,40 → 18,58 % | 0,67 → 0,70 | 1,86 → 1,66 % |
| REET / VNQ | 19,82 → 18,47 / 21,59 → 20,70 % | 0,17 → 0,19 / 0,21 → 0,22 | 1,73 → 1,57 / 1,91 → 1,80 % |
| TLT / IEF / AGG | 16,36 → 15,50 / 9,69 → 8,66 / 8,87 → 7,94 % | kaum Änderung | 1,65 → 1,55 / 0,99 → 0,85 / 0,92 → 0,76 % |
| BTC / ETH / SOL | ca. −1 Pp | kaum Änderung | kaum Änderung |

Folge: Dollar-Anlagen sehen schwankender aus, als sie sind. Ihr Sharpe/Sortino ist zu niedrig und sie verlieren im
Score gegen gleichwertige Euro-Anlagen (z. B. GLD/IAU gegen 4GLD). Rendite, Drawdown, Monats-CVaR und Korrelationen
sind kaum betroffen.

**Code wurde nicht geändert**, weil die Korrektur eine Grundsatzfrage berührt: Der passende Kurs (nächster Morgen,
etwa 6 Stunden nach US-Schluss; am Wochenende der Montag) liegt nach dem Kurstag. Die Zeitmaschine-Regel heißt aber
„nie ein Wert aus der Zukunft“, und `tests/test_daten.py` prüft ausdrücklich: „Krypto am Wochenende nutzt den Freitagskurs“.
Möglichkeiten:
(a) In `lade_kurse_eur` für Tag D den ersten Yahoo-Wert **nach** D nehmen (beim letzten Tag den letzten bekannten Wert).
Das ist der genaueste Kurs, kommt aber einige Stunden zu spät.
(b) EZB-Referenzkurs von 14:15 Uhr nehmen. Er kommt nie zu spät, liegt aber 8 Stunden vor US-Schluss. Das ist nur eine
teilweise Besserung und braucht eine neue Datenquelle (die EZB-Schnittstelle war beim Test zweimal kurz nicht erreichbar).
(c) Schwankung, VaR und Beta der Dollar-Anlagen nur aus Wochenrenditen rechnen.

## 4. Sicherer Zins (3-Monats-Euribor)

Quellen: EZB FM.M.U2.EUR.RT.MM.EURIBOR3MD_.HSTA <https://data-api.ecb.europa.eu/service/data/FM/M.U2.EUR.RT.MM.EURIBOR3MD_.HSTA?format=csvdata>;
euribor-rates.eu <https://www.euribor-rates.eu/en/current-euribor-rates/2/euribor-rate-3-months/>, beide am 22.12.2026 abgerufen.

| Größe | unser Wert | fremder Wert | Abw. | erklärt? |
|---|---:|---:|---:|---|
| Monatsmittel Juni–Nov. 2026 (Cache) | 2,339 / 2,425 / 2,513 / 2,635 / 2,635 / 2,787 % | EZB: genau gleich | 0 | ja |
| `risikofrei_aktuell` (letzter bekannter Wert) | 2,787 % (Nov.-Mittel) | Tageswert 21.12.2026: 2,915 % | −0,13 Pp | ja, so gewollt: Das Monatsmittel steht erst am Monatsende fest, Dezember fehlt noch |

## 5. Was sonst noch auffiel (offene Punkte, kein Rechenfehler)

- Bei allen Xetra-/Amsterdam-Reihen (IWDA.AS, SXR8.DE, EXHE.DE, IQQ6.DE, 4GLD.DE) fehlen im Cache der 18. und 21.12.2026.
  Das ist eine Lücke bei Yahoo; die Werte springen vom 17. auf den 22.12. Auf Jahreszahlen wirkt das kaum.
- SXR8.DE: am 01.11.2010 steht ein Tagessprung von +24,6 %, offenbar ein Datenfehler bei Yahoo. Der Tag liegt außerhalb
  des 10-Jahres-Fensters, zählt aber in der Zeitmaschine (Daten ab 2005) mit.
- IWDA.AS: die ersten Tage ab 25.09.2009 haben unveränderte Kurse (16,99), offenbar Füllwerte. Das liegt außerhalb des 10-Jahres-Fensters.
- Schwankung p. a. wird mit den tatsächlichen Kurstagen pro Jahr hochgerechnet (Börsen ≈ 254, Krypto 365). Das ist
  folgerichtig; mit 252 Tagen wäre Bitcoin z. B. 56 % statt 68 % (10 J). Fremde Krypto-Seiten nennen je nach Methode beide Zahlen.

## Nachtrag 22.12.2026, 17:55 – Wechselkurs-Zeitpunkt behoben

Entscheidung: Variante (a) „Abendkurs“ (`daten.devisen_abend`). Für Tag D gilt der EURUSD-Wert, den Yahoo auf den
nächsten Devisen-Tag stempelt (ca. 4 Uhr früh = wenige Stunden nach US-Schluss; Freitag -> Montag früh).
Das ist eine Uhrzeit-Angleichung, kein Informationsvorsprung: der Wert beschreibt den Kurs kurz nach dem Tagesende von D.

| Prüfung (10 J., Tagesrenditen) | vorher | nachher | Vergleich |
|---|---|---|---|
| Schwankung GLD in € | 18,30 % | 15,61 % | Xetra-Gold 15,16 % |
| Gleichlauf GLD in € / Xetra-Gold (gemeinsame Tage) | 0,660 | 0,811 | – |
| Schwankung SPY in € | 19,4 % | 18,56 % | SXR8.DE 16,35 % (Xetra schließt 17:30, NY 22:00 – Rest-Unterschied erwartet) |
| Schwankung URTH in € | 18,7 % | 17,27 % | IWDA.AS 15,25 % (gleiche Uhrzeit-Ursache) |

Paket unverändert (IWDA.AS 40 / EXHE.DE 40 / 4GLD.DE 20). Zeitmaschine: Kette Sharpe 0,65 -> 0,67, Ø 7,9 % -> 8,2 %.

## Nachtrag 22.12.2026, 18:55 – Zeitmaschine kennt keinen späteren Wechselkurs mehr

Die zweite Code-Prüfung fand: Mit dem Abendkurs kannte die Auswahl am Stichtag einen Wechselkurs, der erst am nächsten
Devisen-Tag feststeht (Freitag -> Montag früh). Jetzt nimmt `backtest.kurse_am` für solche Kurse den damals bekannten Wert.
Geänderte Auswahlen: 01.04.2022 (MSCI World −11,2 % -> Nasdaq −13,2 %), 01.10.2024 (Nasdaq +16,2 % -> MSCI World +12,5 %).
Zeitmaschine Ø 8,2 % -> 8,1 % (beides Mal zu Ungunsten von RisikoWerk – vorher war der Test etwas zu freundlich).


## Nachtrag 22.12.2026, 19:50 – Daten-Prüfung: Ausreißer, Füllwerte, Niveau-Sprünge

Alle 31 Anlagen + EURUSD=X systematisch geprüft (Tagesrenditen über der Klassen-Grenze, Rücksprung am Folgetag,
gleiche Kurse in Folge, Lücken, doppelte Tage), jeder Verdacht gegen eine Parallelreihe. Gegenproben am 22.12.2026:
EZB-Referenzkurse USD/EUR (`data-api.ecb.europa.eu/service/data/EXR/D.USD.EUR.SP00.A`), Yahoo-Rohdaten mit Schlusskurs,
Umsatz und Dividenden (SXR8.DE, SXRV.DE, VNA.DE, VNA.F, US-Hinterlegungsschein VONOY) – nur gelesen, Cache unverändert.

| Fund | Beleg | Behandlung (`daten.pruefe_reihe`) |
|---|---|---|
| EURUSD=X 08.01., 08.02., 08.07., 08.09., 08.10., 08.12.2008: Fantasiewerte (z. B. 08.12.: 1,4918) | EZB am selben Tag 1,4705 / 1,4513 / 1,5687 / 1,4214 / 1,3731 / 1,2854; Folgetag jeweils zurück | Tag entfernt (Ausreißer). Vorher hatten dadurch **alle** Dollar-Anlagen in Euro Scheinstürze, z. B. TLT/IEF/AGG −16 % am 05.12.2008 und +15 % am 08.12. |
| EURUSD=X 29.06.2015: 1,0975 (−2,0 %), Folgetag 1,1223 | EZB 1,1133. Echter Kurs um 4 Uhr früh nach dem Griechenland-Wochenende, aber als Abendkurs für Freitag 26.06. ungeeignet | entfernt (Grenzfall, Regel greift; per `ausnahmen` abschaltbar) |
| IWDA.AS 25.09.–13.10.2009: 13 gleiche Kurse 16,99 | Füllwerte am Anfang | bis auf den letzten weg |
| SXR8.DE 01.11.2010: **−24,6 %** (nicht +24,6 %), bleibt | SPY +0,0 %; davor Umsatz 0 und Strecken bis 20 gleiche Kurse; SXRV.DE am selben Tag −27,8 % (QQQ +0,1 %): beide ≈ 1/EURUSD → vorher Dollar-Kurse | Anfang abgeschnitten (bestätigt in `profil.json`) |
| SXRV.DE 01.11.2010: −27,8 %, bleibt | wie SXR8.DE | Anfang abgeschnitten |
| VNA.DE 02.05.2022: +17,1 % (adjclose), bleibt | Ex-Dividenden-Tag (1,66 €) – Kurs müsste fallen. VONOY am selben Tag −1,6 % (USD, mit Dividende); Verhältnis VNA.DE/VONOY springt von ~1,76 auf ~2,08 und bleibt; auch VNA.F betroffen | Kurse davor × 1,188 (Tag = −1,4 % wie VONOY in EUR). Größter Verlust 10 J.: −65,8 % → −71,2 %, VONOY in EUR: −71,5 % |
| Nur gemeldet: VNA.DE 19.03.2026 −12,1 % | Umsatz 22,8 Mio. statt ~3–4 Mio. → echtes Ereignis | bleibt |
| Nur gemeldet: SOL-USD 16.07.2020 −32 %, 09.09.2020 +47 %, 22.02.2021 +30 % | ETH/BTC ruhig – frühe, dünn gehandelte SOL-Phase; nicht widerlegbar | bleibt |
| Nur gemeldet: TLT 11.08.2011 −5,0 % (IEF −1,5 %) | lange Laufzeit ≈ 2–3 × IEF → plausibel | bleibt |
| Nur gemeldet: Füllwerte mitten in Reihen | alle Xetra-Reihen 01.–06.12.2023 (4 gleiche Kurse, Umsatz 0), URTH 2012 (bis 11 gleiche USD-Kurse), EUNA.DE 12/2017–01/2018, IBGL.AS/EUN4.DE 2009 | bleibt (Wirkung klein) |
| Nur gemeldet: Lücken | Xetra und Amsterdam 18. + 21.12.2026 (Yahoo liefert für ETFs keinen Kurs, VNA.DE hat einen), EURUSD 01.–25.08.2008 (16 Tage fehlen, Dollar-Anlagen nutzen so lange den Kurs vom 08.08.) | bleibt |

Echte Crashs bleiben (Test mit den echten Daten: `tests/test_datenpruefung.py`): BTC/ETH 12.03.2020, SPY/QQQ/URTH 16.03.2020,
SOL 19.05.2021 und 09.11.2022 (FTX), alle 2008-Tage der Aktien-ETFs. Entfernt wird nur im Wechselkurs.

Wirkung: 10-Jahres-Kennzahlen des normalen Laufs ändern sich nur bei VNA.DE; das heutige Paket bleibt IWDA.AS 40 / EXHE.DE 40 /
4GLD.DE 20. Zeitmaschine: Ø 8,1 % → 9,0 %, besser als MSCI World 10 → 11 von 32, als 60/40 17 → 19 von 32,
Kette 189,2 → 196,6 (Sharpe 0,67 → 0,71). Grund: SXR8.DE/SXRV.DE sahen mit dem Scheinsturz 2010 zu riskant aus und werden
2019 jetzt öfter statt IWDA.AS gewählt; Dollar-Anlagen 2008–2017 weniger schwankend (z. B. IEF 16,0 % → 12,9 %).
