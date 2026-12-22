# Plausibilitäts-Prüfung Länder-Radar: unsere Zahlen gegen amtliche Quellen

Stand: 22.12.2026. Stichprobe: 8 Länder (DE, FR, IT, PL, SE, GB, CH, RO), 9 Kennzahlen + 3 Steuersätze +
Lebensqualitäts-Index. Unsere Werte: `laender/statistik.json` (erstellt 22.12.2026 18:59, so auch in
`ausgabe/laender.html`) und `recherche/laender/{ISO2}.json` (`steuern`). Fremde Werte am 22.12.2026 abgerufen.

**Ergebnis in einem Satz:** Alle 72 geprüften Zahlen und alle 24 Steuersätze stimmen mit der amtlichen Quelle
überein, im gleichen Zeitraum und auf die angezeigte Stelle genau. Es gibt **keinen bestätigten Fehler**, darum wurde
kein Code und keine Recherche-Datei geändert. Es bleiben drei Hinweise zur Definition (Schweiz/GB-Schulden über IMF,
Schweden-Arbeitslosigkeit saisonbereinigt statt Trend, GB-Arbeitslosigkeit nach ONS-Abgrenzung), siehe Abschnitt 4.

So wurde geprüft:
1. **Zweite Veröffentlichung derselben Behörde:** Eurostat-Pressemitteilungen (HVPI November 2026, Arbeitslosigkeit
   Oktober 2026) und Statistics-Explained-Artikel (Preisniveaus 2025, BIP pro Kopf 2025), BFS (Schweiz), Destatis.
2. **Eigene, vom Programm unabhängige Abfrage** der Eurostat-Datenbank (eigenes Skript, eigene JSON-stat-Auswertung,
   gleiche Filter wie in ARCHITEKTUR.md) sowie ONS, IMF DataMapper, Weltbank und UNDP-CSV direkt. Damit ist auch die
   Auswertung in `laender.py` (Index-Rechnung im JSON-stat, ONS-Monatsfenster, IMF ohne Prognosejahre, HDI-Spalte) geprüft.
3. Steuersätze gegen PwC Worldwide Tax Summaries (Quick Charts, jeweils „last reviewed“ 2026).

Abkürzungen der Quellen (vollständige Adressen in Abschnitt 5): **R1** Eurostat-Pressemitteilung HVPI Nov 2026 ·
**R2** Eurostat-Pressemitteilung Arbeitslosigkeit Okt 2026 · **SE1** Statistics Explained „Comparative price levels“ ·
**SE2** Statistics Explained „GDP per capita … price level indices“ · **A1** Eurostat-Datenbank.

## 1. Amtliche Kennzahlen
### 1.1 Inflation (HVPI, Veränderung zum Vorjahresmonat, %)

| Land | Kennzahl | unser Wert (Zeitraum) | offizieller Wert (Zeitraum) | Quelle | Abweichung | erklärt? |
|---|---|---:|---:|---|---:|---|
| DE | inflation | 2,7 (2026-11) | 2,7 (2026-11) | Eurostat-Pressemitteilung HVPI Nov 2026 | 0 | identisch |
| FR | inflation | 3,1 (2026-11) | 3,1 (2026-11) | Eurostat-Pressemitteilung HVPI Nov 2026 | 0 | identisch |
| IT | inflation | 5,6 (2026-11) | 5,6 (2026-11) | Eurostat-Pressemitteilung HVPI Nov 2026 | 0 | identisch |
| PL | inflation | 3,7 (2026-11) | 3,7 (2026-11) | Eurostat-Pressemitteilung HVPI Nov 2026 | 0 | identisch |
| SE | inflation | 1,6 (2026-11) | 1,6 (2026-11) | Eurostat-Pressemitteilung HVPI Nov 2026 | 0 | identisch |
| GB | inflation | 3,6 (2026-11) | 3,6 (2026-11) | ONS D7G7 | 0 | identisch |
| CH | inflation | 1,5 (2026-11) | 1,5 (2026-11) | Eurostat-Pressemitteilung HVPI Nov 2026 | 0 | identisch; BFS-LIK (nationaler VPI) Nov 2026: +1,4 % – andere Definition (LIK statt HVPI), erklärt |
| RO | inflation | 6,7 (2026-11) | 6,7 (2026-11) | Eurostat-Pressemitteilung HVPI Nov 2026 | 0 | identisch |

### 1.2 Arbeitslosenquote (%, saisonbereinigt)

| Land | Kennzahl | unser Wert (Zeitraum) | offizieller Wert (Zeitraum) | Quelle | Abweichung | erklärt? |
|---|---|---:|---:|---|---:|---|
| DE | arbeitslosigkeit | 4,1 (2026-10) | 4,1 (2026-10) | Eurostat-Pressemitteilung Arbeitslosigkeit Okt 2026 | 0 | identisch |
| FR | arbeitslosigkeit | 8,3 (2026-10) | 8,3 (2026-10) | Eurostat-Pressemitteilung Arbeitslosigkeit Okt 2026 | 0 | identisch |
| IT | arbeitslosigkeit | 6,5 (2026-10) | 6,5 (2026-10) | Eurostat-Pressemitteilung Arbeitslosigkeit Okt 2026 | 0 | identisch |
| PL | arbeitslosigkeit | 3,6 (2026-10) | 3,6 (2026-10) | Eurostat-Pressemitteilung Arbeitslosigkeit Okt 2026 | 0 | identisch |
| SE | arbeitslosigkeit | 8,6 (2026-11) | 8,6 (2026-11) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch; R2 zeigt für SE den Trendwert 8,6 % (Okt); saisonbereinigt Okt 8,2 %, Nov 8,6 % – erklärt (SA statt Trend, neuerer Monat) |
| GB | arbeitslosigkeit | 4,7 (2026-10) | 4,7 (2026-08/10) | ONS MGSX | 0 | identisch; ONS: ab 16 Jahren, 3-Monats-Schnitt Aug–Okt (Eurostat: 15–74, Monat) – leicht andere Definition |
| CH | arbeitslosigkeit | 5,6 (2026-09) | 5,6 (2026-09) | Eurostat-Pressemitteilung Arbeitslosigkeit Okt 2026 (CH nur bis Sept.) | 0 | identisch; ILO-Definition (Erhebung), Oktober fehlt bei Eurostat; die SECO-Quote (registrierte Arbeitslose) ist eine andere Definition (nicht abgerufen) |
| RO | arbeitslosigkeit | 6,3 (2026-10) | 6,3 (2026-10) | Eurostat-Pressemitteilung Arbeitslosigkeit Okt 2026 | 0 | identisch |

### 1.3 BIP pro Kopf in KKS (EU27 = 100)

| Land | Kennzahl | unser Wert (Zeitraum) | offizieller Wert (Zeitraum) | Quelle | Abweichung | erklärt? |
|---|---|---:|---:|---|---:|---|
| DE | bip_kopf_kks | 117 (2025) | 117 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch |
| FR | bip_kopf_kks | 96 (2025) | 96 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch; SE2: FR/IT „weniger als 10 % unter EU-Schnitt“ – passt |
| IT | bip_kopf_kks | 96 (2025) | 96 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch; SE2: wie FR – passt |
| PL | bip_kopf_kks | 80 (2025) | 80 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch; SE2: PL „10–20 % unter EU-Schnitt“ – passt (Grenzwert 80) |
| SE | bip_kopf_kks | 111 (2025) | 111 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch |
| GB | bip_kopf_kks | 100 (2025) | 100 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch; Statistics Explained (SE2): „UK GDP per capita in 2025 equal to the EU average“ |
| CH | bip_kopf_kks | 157 (2025) | 157 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch; SE2: CH „zwischen 50 % und 60 % über EU-Schnitt“ – passt |
| RO | bip_kopf_kks | 79 (2025) | 79 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch; SE2: RO „20–30 % unter EU-Schnitt“ – passt |

### 1.4 Staatsschulden (% des BIP)

| Land | Kennzahl | unser Wert (Zeitraum) | offizieller Wert (Zeitraum) | Quelle | Abweichung | erklärt? |
|---|---|---:|---:|---|---:|---|
| DE | schulden | 62,8 (2025) | 62,8 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch |
| FR | schulden | 115,7 (2025) | 115,7 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch |
| IT | schulden | 136,7 (2025) | 136,7 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch |
| PL | schulden | 59,6 (2025) | 59,6 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch |
| SE | schulden | 35,1 (2025) | 35,1 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch |
| GB | schulden | 102,1 (2025) | 102,1 (2025) | IMF DataMapper GGXWDG_NGDP | 0 | identisch; IMF-Bruttoschuld allg. Staat; ONS-Maastricht-Wert weicht je nach Stichtag einige Pp ab (siehe Zweifel) |
| CH | schulden | 40,1 (2025) | 40,1 (2025) | IMF DataMapper GGXWDG_NGDP | 0 | identisch; IMF-Bruttoschuld (GFS) – NICHT Maastricht-Definition; die EFV führt daneben eine eigene Maastricht-Quote (nicht abgerufen, siehe Zweifel) |
| RO | schulden | 58,9 (2025) | 58,9 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch |

### 1.5 Preisniveau gesamt (Konsum der Haushalte, EU27 = 100)

| Land | Kennzahl | unser Wert (Zeitraum) | offizieller Wert (Zeitraum) | Quelle | Abweichung | erklärt? |
|---|---|---:|---:|---|---:|---|
| DE | pl_gesamt | 106,9 (2025) | 106,9 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch |
| FR | pl_gesamt | 111,8 (2025) | 111,8 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch |
| IT | pl_gesamt | 98,0 (2025) | 98,0 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch |
| PL | pl_gesamt | 74,5 (2025) | 74,5 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch |
| SE | pl_gesamt | 122,4 (2025) | 122,4 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch |
| GB | pl_gesamt | 125,4 (2025) | 125,4 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch |
| CH | pl_gesamt | 174,8 (2025) | 174,8 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch; SE1: „highest price level … Switzerland (175 %)“ – passt (gerundet) |
| RO | pl_gesamt | 65,8 (2025) | 65,8 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch |

### 1.6 Preisniveau Lebensmittel (EU27 = 100)

| Land | Kennzahl | unser Wert (Zeitraum) | offizieller Wert (Zeitraum) | Quelle | Abweichung | erklärt? |
|---|---|---:|---:|---|---:|---|
| DE | pl_lebensmittel | 102,0 (2025) | 102,0 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch |
| FR | pl_lebensmittel | 106,3 (2025) | 106,3 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch |
| IT | pl_lebensmittel | 100,8 (2025) | 100,8 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch |
| PL | pl_lebensmittel | 89,4 (2025) | 89,4 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch |
| SE | pl_lebensmittel | 109,3 (2025) | 109,3 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch |
| GB | pl_lebensmittel | 98,5 (2025) | 98,5 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch |
| CH | pl_lebensmittel | 154,9 (2025) | 154,9 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch |
| RO | pl_lebensmittel | 80,1 (2025) | 80,1 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch; SE1: Lebensmittel „lowest in Romania (20 % below)“ = 80 – passt |

### 1.7 Preisniveau Wohnen, Wasser, Strom, Gas (EU27 = 100)

| Land | Kennzahl | unser Wert (Zeitraum) | offizieller Wert (Zeitraum) | Quelle | Abweichung | erklärt? |
|---|---|---:|---:|---|---:|---|
| DE | pl_wohnen | 112,7 (2025) | 112,7 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch |
| FR | pl_wohnen | 121,0 (2025) | 121,0 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch |
| IT | pl_wohnen | 92,4 (2025) | 92,4 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch |
| PL | pl_wohnen | 52,1 (2025) | 52,1 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch |
| SE | pl_wohnen | 124,7 (2025) | 124,7 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch |
| GB | pl_wohnen | 184,5 (2025) | 184,5 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch; Wohnen inkl. Mieten (A0104); sehr hoher Wert, aber exakt so in Eurostat |
| CH | pl_wohnen | 212,0 (2025) | 212,0 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch |
| RO | pl_wohnen | 53,2 (2025) | 53,2 (2025) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch |

### 1.8 Lebenserwartung bei Geburt (Jahre)

| Land | Kennzahl | unser Wert (Zeitraum) | offizieller Wert (Zeitraum) | Quelle | Abweichung | erklärt? |
|---|---|---:|---:|---|---:|---|
| DE | lebenserwartung | 81,2 (2024) | 81,2 (2024) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch; Destatis Sterbetafel 2023/25: M 78,8 / F 83,4 J. (3-Jahres-Tafel, nach Geschlecht) – passt zu 81,2 (Einzeljahr 2024, beide Geschlechter) |
| FR | lebenserwartung | 83,0 (2024) | 83,0 (2024) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch |
| IT | lebenserwartung | 83,7 (2024) | 83,7 (2024) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch |
| PL | lebenserwartung | 78,5 (2024) | 78,5 (2024) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch |
| SE | lebenserwartung | 83,8 (2024) | 83,8 (2024) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch |
| GB | lebenserwartung | 81,39 (2024) | 81,39 (2024) | Weltbank SP.DYN.LE00.IN | 0 | identisch; Weltbank (Eurostat-GB endet 2018) – Quelle wie angezeigt, gerundet 81,4 |
| CH | lebenserwartung | 84,2 (2024) | 84,2 (2024) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch |
| RO | lebenserwartung | 76,5 (2024) | 76,5 (2024) | Eurostat-Datenbank (eigene, unabhängige Abfrage) | 0 | identisch |

### 1.9 HDI (UNDP, Jahr laut UNDP-Datei)

| Land | Kennzahl | unser Wert (Zeitraum) | offizieller Wert (Zeitraum) | Quelle | Abweichung | erklärt? |
|---|---|---:|---:|---|---:|---|
| DE | hdi | 0,963 (2025) | 0,963 (2025) | UNDP HDR26-CSV | 0 | identisch |
| FR | hdi | 0,924 (2025) | 0,924 (2025) | UNDP HDR26-CSV | 0 | identisch |
| IT | hdi | 0,921 (2025) | 0,921 (2025) | UNDP HDR26-CSV | 0 | identisch |
| PL | hdi | 0,918 (2025) | 0,918 (2025) | UNDP HDR26-CSV | 0 | identisch |
| SE | hdi | 0,962 (2025) | 0,962 (2025) | UNDP HDR26-CSV | 0 | identisch |
| GB | hdi | 0,948 (2025) | 0,948 (2025) | UNDP HDR26-CSV | 0 | identisch |
| CH | hdi | 0,971 (2025) | 0,971 (2025) | UNDP HDR26-CSV | 0 | identisch |
| RO | hdi | 0,847 (2025) | 0,847 (2025) | UNDP HDR26-CSV | 0 | identisch |

## 2. Steuersätze (Stand 2026) gegen PwC Worldwide Tax Summaries

Zweite Quelle: PwC Quick Charts (VAT, CIT, PIT), „last reviewed“ zwischen 24.04.2026 und 25.09.2026.
Die EU-Kommission („VAT rates“) verweist für die Sätze nur auf die Datenbank TEDB (ohne Tabelle auf der Seite).

| Land | MwSt unser / PwC | ESt-Spitze unser / PwC | KSt unser / PwC | erklärt? |
|---|---|---|---|---|
| DE | 19 / 19 | 45 / 45 (+ Soli; Vorschlag 47 % ab 2027) | 30,0 / 15,825 + Gewerbesteuer 8,75–20,3 | ja: 30 % = üblicher Gesamtsatz (KSt+Soli+Gewerbesteuer im Mittel ≈ 29,9 %) |
| FR | 20 / 20 | 45 / 45 (+ Zuschläge) | 25 / 25 | identisch |
| IT | 22 / 22 | 43 / 43 | 24 / 24 | identisch (ohne regionale IRAP) |
| PL | 23 / 23 | 32 / 32 (+ 4 % Solidaritätsabgabe über 1 Mio. PLN) | 19 / 19 | identisch |
| SE | 25 / 25 | 52 / 20 Staat + Gemeindesteuer | 20,6 / 20,6 | ja: 52 % = 20 % Staat + Ø ≈ 32 % Gemeinde (so auch in SE.json erklärt) |
| GB | 20 / 20 | 45 / 45 (Schottland abweichend) | 25 / 25 | identisch |
| CH | 8,1 / 8,1 | 11,5 / 11,5 Bund (gesamt 21,9–43,2 je Kanton) | 20,54 / 11,66–20,54 | ja: feste Fußnote auf der Seite (Spitzensteuer = nur Bund, Firmensteuer = oberes Ende) |
| RO | 21 / 21 | 10 / 10 | 16 / 16 | identisch (MwSt seit 1.8.2025 21 %) |

Kein Steuerwert falsch -> keine Änderung an `recherche/laender/*.json`.

## 3. Lebensqualitäts-Index von Hand nachgerechnet

Formel (`laender.py`, `LQ_TEILE`): Punkte = (Wert − Anker unten) / (Anker oben − Anker unten) × 100, auf 0–100
begrenzt; Anker Zufriedenheit 5,5–8,5, Lebenserwartung 72–86, HDI 0,80–1,00; Teile älter als 5 Jahre zählen nicht;
Index = Mittel der gültigen Teile (mind. 2).

| Land | Zufriedenheit | Lebenserwartung | HDI | Mittel von Hand | Seite | erklärt? |
|---|---|---|---|---|---|---|
| DE | (7,0−5,5)/3 = 50,0 | (81,2−72)/14 = 65,7 | (0,963−0,80)/0,2 = 81,5 | 197,2/3 = **65,7** | 65,7 | identisch |
| RO | (7,8−5,5)/3 = 76,7 | (76,5−72)/14 = 32,1 | (0,847−0,80)/0,2 = 23,5 | 132,3/3 = **44,1** | 44,1 | identisch |
| GB (Zusatz) | 2018 -> älter als 5 Jahre, zählt nicht | (81,39−72)/14 = 67,1 | (0,948−0,80)/0,2 = 74,0 | 141,1/2 = **70,5** | 70,5 | identisch, Regel „max. 5 Jahre“ greift |

## 4. Hinweise und offene Zweifel (keine Fehler)

1. **Schulden Schweiz und GB stammen vom IMF (allgemeiner Staat, Bruttoschuld nach GFS), nicht nach Maastricht.**
   Für EU-Länder zeigt die Seite die Maastricht-Schuld (Eurostat). Der IMF-Wert ist korrekt übernommen
   (CH 40,1 %, GB 102,1 % für 2025), ist aber nicht ganz vergleichbar: Für die Schweiz weist die Eidg. Finanzverwaltung
   neben der GFS-Schuld auch eine Maastricht-Schuld aus, die nach unserem Wissen deutlich niedriger liegt (die Zahl ist
   nur im JavaScript-Dashboard der EFV abrufbar und wurde **nicht** geprüft). Für GB nannte die ONS (älteste erreichbare Maastricht-Meldung) 101,3 %
   für Ende 2023, der IMF 98,3 % für 2023 – Unterschied durch Stichtag und Abgrenzung. Empfehlung: in der Tabelle
   beim hochgestellten „I“ den Zusatz „IMF-Definition, nicht Maastricht“ anzeigen. Kein Fehler, darum nicht geändert.
2. **Schweden-Arbeitslosigkeit:** Eurostat nutzt in der Pressemitteilung für DE, NL, FI und SE die Trendreihe statt der
   schwankenden saisonbereinigten Reihe. Wir zeigen (wie für alle Länder) saisonbereinigt: Nov 8,6 % (Oktober war 8,2 %,
   Trend Oktober 8,6 %). Der heutige Wert passt zufällig, kann aber von Monat zu Monat um einige Zehntel springen.
3. **GB-Arbeitslosigkeit** (ONS, ab 16 Jahren, 3-Monats-Schnitt Aug–Okt, angezeigt als „2026-10“) und **CH-Arbeitslosigkeit**
   (ILO-Erhebung, nur bis Sept.) sind nach Abgrenzung bzw. Zeitraum leicht anders als die EU-Monatswerte – auf der Seite
   bereits über Quelle/Zeitraum erkennbar.
4. **Schweiz-Inflation:** angezeigt wird der harmonisierte HVPI (1,5 %); der nationale LIK des BFS lag im November 2026
   bei 1,4 %. Gleiche Definition wie bei den EU-Ländern gewählt – richtig so.
5. **Lebenserwartung DE:** Destatis-Sterbetafel 2023/25 (78,8 Männer, 83,4 Frauen) passt zum Eurostat-Einzeljahr 2024
   (81,2 beide Geschlechter); andere Methode (3-Jahres-Tafel), kein Widerspruch.
6. Gegenprobe der Preisniveaus und des BIP pro Kopf: nur teilweise mit Zahlen aus einer zweiten Eurostat-Veröffentlichung
   (CH 175, RO-Lebensmittel 80, GB-BIP = EU-Schnitt, Spannen für CH/FR/IT/PL/RO); alle übrigen Werte gegen die
   Eurostat-Datenbank selbst (eigene Abfrage). Eine völlig fremde Zweitquelle gibt es für diese Eurostat-Indizes nicht.

## 5. Quellen (alle am 22.12.2026 abgerufen)

- R1 Eurostat, „Annual inflation down to 3.7% in the euro area“ (17.12.2026): <https://ec.europa.eu/eurostat/web/products-euro-indicators/w/2-17122026-ap>
- R2 Eurostat, „Euro area unemployment at 6.6%“ (02.12.2026): <https://ec.europa.eu/eurostat/web/products-euro-indicators/w/3-02122026-ap>
- SE1 Eurostat Statistics Explained, Comparative price levels (Daten vom 17.12.2026): <https://ec.europa.eu/eurostat/statistics-explained/index.php?title=Comparative_price_levels_of_consumer_goods_and_services>
- SE2 Eurostat Statistics Explained, GDP per capita, consumption per capita and price level indices: <https://ec.europa.eu/eurostat/statistics-explained/index.php?title=GDP_per_capita,_consumption_per_capita_and_price_level_indices>
- A1 Eurostat-Datenbank (Datenbrowser / API): <https://ec.europa.eu/eurostat/databrowser/view/prc_hicp_minr/default/table>,
  <https://ec.europa.eu/eurostat/databrowser/view/une_rt_m/default/table>, <https://ec.europa.eu/eurostat/databrowser/view/tec00114/default/table>,
  <https://ec.europa.eu/eurostat/databrowser/view/teina225/default/table>, <https://ec.europa.eu/eurostat/databrowser/view/prc_ppp_ind_1/default/table>,
  <https://ec.europa.eu/eurostat/databrowser/view/demo_mlexpec/default/table>
- ONS CPI D7G7 (Veröffentlichung 16.12.2026): <https://www.ons.gov.uk/economy/inflationandpriceindices/timeseries/d7g7/mm23>
- ONS Arbeitslosenquote MGSX (15.12.2026): <https://www.ons.gov.uk/employmentandlabourmarket/peoplenotinwork/unemployment/timeseries/mgsx/lms>
- ONS Maastricht-Schulden (letzte erreichbare Ausgabe): <https://www.ons.gov.uk/economy/governmentpublicsectorandtaxes/publicspending/bulletins/ukgovernmentdebtanddeficitforeurostatmaast/latest>
- IMF DataMapper GGXWDG_NGDP: <https://www.imf.org/external/datamapper/GGXWDG_NGDP@WEO/CHE/GBR>
- Weltbank SP.DYN.LE00.IN (GB 2024: 81,39): <https://data.worldbank.org/indicator/SP.DYN.LE00.IN?locations=GB>
- UNDP HDR 2026, Composite indices complete time series: <https://hdr.undp.org/sites/default/files/2026_HDR/HDR26_Composite_indices_complete_time_series.csv>
- BFS Landesindex der Konsumentenpreise: <https://www.bfs.admin.ch/bfs/de/home/statistiken/preise/landesindex-konsumentenpreise.html>
- Destatis Sterbefälle und Lebenserwartung: <https://www.destatis.de/DE/Themen/Gesellschaft-Umwelt/Bevoelkerung/Sterbefaelle-Lebenserwartung/_inhalt.html>
- PwC Worldwide Tax Summaries: <https://taxsummaries.pwc.com/quick-charts/value-added-tax-vat-rates>,
  <https://taxsummaries.pwc.com/quick-charts/corporate-income-tax-cit-rates>, <https://taxsummaries.pwc.com/quick-charts/personal-income-tax-pit-rates>
- EU-Kommission VAT rates (Verweis auf TEDB): <https://taxation-customs.ec.europa.eu/taxation/vat/vat-directive/vat-rates_en>
