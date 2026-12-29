# Plausibilitäts-Prüfung Firmen-Radar F2 (28.12.2026)

8 Firmen × 4 Zahlen aus `firmen/zahlen.json` (Lauf vom 28.12.2026) gegen die eigenen Veröffentlichungen der Firmen
geprüft: Geschäftsbericht, 10-K/20-F/8-K/6-K bei der SEC, Ergebnis-Mitteilung oder Dividenden-Meldung.
Keine Aggregator-Seiten. Mischung: 2 × USA, 2 × Deutschland, 2 × übriges Europa, 2 × Asien.

Geprüfte Zahlen:
1. Umsatz im letzten Geschäftsjahr (Bereich 2)
2. Jahresgewinn (Bereich 3)
3. Finanzschulden (Bereich 4). Verglichen wird am Bilanzstichtag des Geschäftsberichts. `zahlen.json` zeigt den neuesten Quartals-Stichtag, darum stammt der Vergleichswert aus derselben Yahoo-Reihe zum Stichtag des Berichts.
4. Dividende je Aktie in den letzten 12 Monaten (Bereich 7, Feld `dividenden_summe`)

Zeichen: ✅ gleich (Abweichung ≤ 0,5 %) · ≈ Unterschied kommt von einer anderen Abgrenzung (Definition), kein Datenfehler · ❌ Fehler

| Firma | GJ-Ende | Zahl | RisikoWerk (Quelle) | Firma (offiziell) | Ergebnis |
|---|---|---|---|---|---|
| Apple (US) | 26.09.2026 | Umsatz | 478.834 Mio. USD (Yahoo, gleich SEC) | 478.834 Mio. „Total net sales“ | ✅ |
| | | Gewinn | 132.175 Mio. USD | 132.175 Mio. „Net income“ | ✅ |
| | | Finanzschulden | 80.111 Mio. USD | 80.111 Mio. (CP 1.997 + Term debt 9.906 + 68.208) | ✅ |
| | | Dividende 12 M. | 1,07 USD (4 Zahlungen) | 0,26 + 0,27 + 0,27 + 0,27 = 1,07 | ✅ |
| JPMorgan Chase (US) | 31.12.2025 | Umsatz | 182.447 Mio. USD (SEC) | 182.447 Mio. „Total net revenue“, reported (managed: 185.581) | ✅ |
| | | Gewinn | 57.048 Mio. USD (SEC NetIncomeLoss) | 57.048 Mio. „Net income“ (für Stammaktionäre: 55.949) | ✅ |
| | | Finanzschulden | 499.982 Mio. USD | 499.982 Mio. (Short-term borrowings 64.776 + Long-term debt 435.206) | ✅ |
| | | Dividende 12 M. | 6,15 USD (4) | 1,50 + 1,50 + 1,50 + 1,65 = 6,15 | ✅ |
| SAP (DE) | 31.12.2025 | Umsatz | 36.800 Mio. EUR | 36.800 Mio. „Total revenue“ | ✅ |
| | | Gewinn | 7.161 Mio. EUR | 7.161 Mio. (Eigentümern des Mutterunternehmens zurechenbar) | ✅ |
| | | Finanzschulden | 7.476 Mio. EUR | 6.150 Mio. „Financial debt“ (Nennwert, ohne Leasing), Leasing zusätzlich 1.684 | ≈ |
| | | Dividende 12 M. | 2,50 EUR (1) | 2,50 EUR für GJ 2025 | ✅ |
| Siemens (DE) | 30.09.2026 | Umsatz | 83.372 Mio. EUR | 83.372 Mio. „Revenue“ | ✅ |
| | | Gewinn | 8.488 Mio. EUR | 8.488 Mio. (Aktionären der Siemens AG zurechenbar; gesamt 9.474) | ✅ |
| | | Finanzschulden | 47.222 Mio. EUR | 47.222 Mio. „Total debt“ (mit Leasing) | ✅ |
| | | Dividende 12 M. | 5,35 EUR (1) | 5,35 EUR „Dividends paid per share in fiscal 2026“ | ✅ |
| ASML (NL) | 31.12.2025 | Umsatz | 32.667,3 Mio. EUR | 32.667,3 Mio. „Total net sales“ | ✅ |
| | | Gewinn | 9.609,4 Mio. EUR | 9.609,4 Mio. „Net income“ | ✅ |
| | | Finanzschulden | 4.390,9 Mio. EUR | 4.390,9 Mio. (1.681,9 kurzfristig + 2.709,0 langfristig) | ✅ |
| | | Dividende 12 M. | 8,06 EUR (4) | 1,60 + 2,70 + 1,88 + 1,88 = 8,06 | ✅ |
| Nestlé (CH) | 31.12.2025 | Umsatz | 89.885 Mio. CHF | 89.490 Mio. „Sales“ | ≈ (+0,44 %) |
| | | Gewinn | 9.033 Mio. CHF | 9.033 Mio. „Net profit“ (Aktionären zurechenbar) | ✅ |
| | | Finanzschulden | 57.852 Mio. CHF | 57.852 Mio. „Financial debt“ (11.606 + 46.246, mit Leasing) | ✅ |
| | | Dividende 12 M. | 3,10 CHF (1) | 3,10 CHF (ex 20.04.2026) | ✅ |
| Toyota (JP) | 31.03.2026 | Umsatz | 50.684.952 Mio. JPY | 50.684.952 Mio. „Total sales revenues“ | ✅ |
| | | Gewinn | 3.848.098 Mio. JPY | 3.848.098 Mio. (Toyota Motor Corp. zurechenbar) | ✅ |
| | | Finanzschulden | 43.205.469 Mio. JPY | 43.205.469 Mio. (mit Leasing; ohne Leasing 42.494.456) | ✅ |
| | | Dividende 12 M. | 100 JPY (2) | 50 + 50 = 100 | ✅ |
| TSMC (TW) | 31.12.2025 | Umsatz | 3.809.054,3 Mio. TWD | 3.809.054,3 Mio. „Net revenue“ | ✅ |
| | | Gewinn | 1.697.604 Mio. TWD | 1.697.604 Mio. (Aktionären der Muttergesellschaft zurechenbar) | ✅ |
| | | Finanzschulden | 1.064.582,7 Mio. TWD | 1.032.988 Mio. (Anleihen + Bankkredite, **ohne** Leasing) | ≈ (+3,1 %) |
| | | Dividende 12 M. | 26,0 TWD (4, nach Ex-Tag) | 6 + 6 + 7 + 7 = 26,0 (Ex-Tage 2026) | ✅ |

## Ergebnis
- **29 von 32 Zahlen gleich** (alle Umsätze außer Nestlé, alle 8 Gewinne, alle 8 Dividenden, 6 von 8 Schulden-Zahlen).
- **3 Abweichungen, alle durch eine andere Abgrenzung erklärt. Kein Datenfehler gefunden:**
  - Nestlé, Umsatz +0,44 %: Yahoo nimmt vermutlich die gesamten Erlöse (Sales + „Other revenue“), Nestlé meldet als Kennzahl nur „Sales“.
  - SAP, Schulden: Yahoo zeigt Buchwerte mit einem Teil der Leasing-Verbindlichkeiten. SAP meldet als „Financial debt“ den Nennwert ohne Leasing. Darum heißt der Wert in `zahlen.json` „TotalDebt (Yahoo)“ und nicht „Finanzschulden laut Firma“.
  - TSMC, Schulden +3,1 %: Yahoo rechnet die Leasing-Verbindlichkeiten mit, TSMC in dieser Zahl nicht.
- **Gegenprobe Yahoo ↔ SEC** (automatisch bei 114 US-Werten, Feld `gegenprobe`): Bei zwei Firmen ist Yahoos „OperatingRevenue“ ein Brutto-Umsatz.
  - Philip Morris: Yahoo 93,9 Mrd. USD (mit Tabaksteuern), SEC/10-K 40,6 Mrd. Netto-Umsatz.
  - Visa: Yahoo 58,5 Mrd. USD, 10-K 45,9 Mrd. „Net revenue“.

  Folge: Bei US-Firmen gilt jetzt die amtliche SEC-Zahl, Yahoo ist nur noch Gegenprobe. Weichen die beiden um mehr als 10 % ab, steht das im Feld `hinweis`. JPMorgan zeigt den Nutzen: SEC 182.447 Mio. ist genau die offizielle Zahl, Yahoo hatte 181.847 Mio.

## Grenzen
- Nicht-US-Firmen haben nur Yahoo als Quelle. Die Stichprobe passt sehr gut, aber bei Banken und Versicherungen ist „Umsatz“ anders abgegrenzt. Das steht als Hinweis am Wert.
- „Schulden“ heißt in `zahlen.json` TotalDebt nach Yahoo, mit oder ohne Leasing je nach Firma. Firmen untereinander nur grob vergleichen.
- Nestlé blockt automatische Abrufe (HTTP 403). Die Nestlé-Zahlen stammen aus der offiziellen Mitteilung bzw. PDF über eine Kopie im Internet Archive (Stand 24.11.2026).
- Bei SAP und Siemens war ein genauer Zahltag der Dividende in der Quelle nicht zu finden. Geprüft ist nur der Betrag.

Quellen (Auswahl, alle offiziell):
- Apple 8-K Ex. 99.1 vom 02.11.2026 – https://www.sec.gov/Archives/edgar/data/320193/000032019326000024/a8-kex991q4202609262026.htm
- JPMorgan Financial Supplement 4Q25 – https://www.sec.gov/Archives/edgar/data/19617/000162828026001902/a4q25erfex992supplement.htm
  und Dividenden-Meldungen unter https://www.jpmorganchase.com/ir/news/
- SAP 20-F 2025 – https://www.sec.gov/Archives/edgar/data/1000184/000110465926020058/sap-20251231x20f.htm
  und Halbjahresbericht 2026 – https://www.sec.gov/Archives/edgar/data/1000184/000110465926087251/tm2621275d1_ex99-2.htm
- Siemens Q4-Earnings-Release FY2026 – https://assets.new.siemens.com/siemens/assets/api/uuid:16651110-e5c9-4b73-91bd-e6fa7217c75f/2026-q4-earnings-release-en.pdf
  und Annual Financial Report FY2026 – https://assets.new.siemens.com/siemens/assets/api/uuid:314c9563-af4a-46dd-9a40-542ee9913955/Annual-Financial-Report-FY2026.pdf
- ASML 20-F 2025 – https://www.sec.gov/Archives/edgar/data/937966/000162828026011378/asml-20251231.htm
- Nestlé Full-year results 2025 – https://www.nestle.com/media/pressreleases/allpressreleases/full-year-results-2025
  und Financial Statements 2025 – https://www.nestle.com/sites/default/files/2026-02/financial-statements-2025-en.pdf (über Archiv-Kopie)
- Toyota 20-F GJ 2026 – https://www.sec.gov/Archives/edgar/data/1094517/000119312526264811/d101983d20f.htm
- TSMC 20-F 2025 – https://www.sec.gov/Archives/edgar/data/1046179/000162828026025362/tsm-20251231.htm
  und Vorstands-6-Ks zu den Dividenden

Analyse, keine Anlageberatung.
