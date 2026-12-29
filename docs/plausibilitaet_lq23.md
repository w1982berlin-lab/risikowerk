# Plausibilitäts-Stichprobe: Lebensqualität in 23 Bereichen (`laender/lq23.json`)

Geprüft am 28.12.2026: 4 Länder (DE, CH, RO, PT) × 6 Bereiche = 24 Zellen.
„Unser Wert“ ist der Wert aus `laender/lq23.json`, geschrieben von `bereich_lq.py`. „Amtlicher Wert“ wurde **getrennt** davon geholt:
- Eurostat-Bereiche: über die zweite Eurostat-Schnittstelle (SDMX 2.1, CSV) mit eigener Abfrage, nicht über den JSON-stat-Weg aus `bereich_lq.py`. Der Link führt zur Tabelle im Eurostat-Databrowser.
- Weltbank: Abfrage nur für ein Land (`mrnev=1`) statt der Abfrage für alle 30 Länder.
- Mehrwertsteuer: offizielle Seiten der EU-Kommission („Your Europe“, Stand 13.07.2026) und der Schweizer Steuerverwaltung ESTV.

Rundung: In `lq23.json` steht der Wert mit einer Nachkommastelle mehr als angezeigt. Ein Unterschied nur durch Rundung zählt als OK.

| Bereich | Land | Unser Wert (Zeitraum) | Amtlicher Wert | Quelle / Link | Ergebnis |
|---|---|---|---|---|---|
| 1 Netto-Lohn (KKS/Jahr, Single, 100 % Durchschnittslohn) | DE | 33.630,4 (2025) | 33.630,45 (2025) | [Eurostat earn_nt_net](https://ec.europa.eu/eurostat/databrowser/view/earn_nt_net/default/table) | OK |
| | CH | 47.247,1 (2023) | 47.247,08 (2023) | ebenda | OK (neuester CH-Wert ist 2023) |
| | RO | 22.098,0 (2025) | 22.097,95 (2025) | ebenda | OK |
| | PT | 24.665,5 (2025) | 24.665,51 (2025) | ebenda | OK |
| 3 Mehrwertsteuer Normalsatz (%) | DE | 19,0 (2026) | 19 % | [EU „Your Europe“ VAT rates](https://europa.eu/youreurope/business/taxation/vat/vat-rules-rates/index_en.htm) | OK |
| | CH | 8,1 (2026) | 8,1 % | [ESTV MWST-Sätze](https://www.estv.admin.ch/en/vat-rates-switzerland) | OK |
| | RO | 21,0 (2026) | 21 % | [EU „Your Europe“](https://europa.eu/youreurope/business/taxation/vat/vat-rules-rates/index_en.htm) | OK |
| | PT | 23,0 (2026) | 23 % (Festland) | ebenda | OK |
| 9 Arbeitslosigkeit (%, monatlich, saisonbereinigt) | DE | 4,1 (Okt 2026) | 4,1 (2026-10) | [Eurostat une_rt_m](https://ec.europa.eu/eurostat/databrowser/view/une_rt_m/default/table) | OK |
| | CH | 5,6 (Sep 2026) | 5,6 (2026-09) | ebenda | OK (CH-Wert kommt einen Monat später) |
| | RO | 6,3 (Okt 2026) | 6,3 (2026-10) | ebenda | OK |
| | PT | 5,7 (Okt 2026) | 5,7 (2026-10) | ebenda | OK |
| 12 Lebenserwartung bei Geburt (Jahre) | DE | 81,2 (2024) | 81,2 (2024) | [Eurostat demo_mlexpec](https://ec.europa.eu/eurostat/databrowser/view/demo_mlexpec/default/table) | OK |
| | CH | 84,2 (2024) | 84,2 (2024) | ebenda | OK |
| | RO | 76,5 (2024, „e“ geschätzt) | 76,5 (2024, e) | ebenda | OK (Eurostat-Kennzeichen „e“ wird mitgegeben) |
| | PT | 82,8 (2024) | 82,8 (2024) | ebenda | OK |
| 18 Ungleichheit, Gini (0–100) | DE | 30,1 (2025) | 30,1 (2025) | [Eurostat ilc_di12](https://ec.europa.eu/eurostat/databrowser/view/ilc_di12/default/table) | OK |
| | CH | 31,0 (2024) | 31,0 (2024) | ebenda | OK (neuester CH-Wert ist 2024) |
| | RO | 27,3 (2025) | 27,3 (2025) | ebenda | OK |
| | PT | 30,9 (2025) | 30,9 (2025) | ebenda | OK |
| 14 Feinstaub PM2,5 (µg/m³) | DE | 8,81 (2023) | 8,812 (2023) | [Weltbank EN.ATM.PM25.MC.M3](https://data.worldbank.org/indicator/EN.ATM.PM25.MC.M3) | OK |
| | CH | 8,32 (2023) | 8,320 (2023) | ebenda | OK |
| | RO | 16,01 (2023) | 16,008 (2023) | ebenda | OK |
| | PT | 8,77 (2023) | 8,766 (2023) | ebenda | OK |

**Ergebnis: 24 von 24 Zellen OK, keine Abweichung.**

Zusätzlich auf dieselbe Art geprüft: Bereich 22 Kinderbetreuung unter 3 Jahren (`tepsr_sp210`): DE 26,2 · CH 36,8 (2024) · RO 11,1 · PT 57,9. Alle gleich.

## Grenzen der Stichprobe
- Die Statistics-Explained-Seiten von Eurostat (lesbare Tabellen) waren vom 23.12.2026 bis 04.01.2027 abgeschaltet. Darum wurde mit derselben amtlichen Datenbank über eine zweite Schnittstelle verglichen und nicht mit einer Tabelle auf einer Webseite.
- Damit wird geprüft, ob Abruf, Filter und Länder-Zuordnung richtig sind. Nicht geprüft wird, ob die amtliche Zahl selbst stimmt. Nationale Ämter rechnen teils anders, zum Beispiel ist die registrierte Arbeitslosigkeit der Schweiz (SECO) etwa 3 %, die ILO-Quote bei Eurostat dagegen 5,6 %. Wir nehmen immer die Definition, die für alle 30 Länder gleich ist.
- Die Mehrwertsteuer kommt aus der Agenten-Recherche (`recherche/laender/*.json`, vom Skeptiker geprüft). Für diese 4 Länder stimmt sie mit den amtlichen Seiten überein.
