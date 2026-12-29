# Drei Säulen: Investition · Lebensqualität · Zukunft (je 23 Bereiche)

Nutzer-Wunsch 28.12.2026: Die **erste Seite** zeigt nur **Ergebnisse** (nicht das Agenten-Team), aufgeteilt in drei
Säulen. Jede Säule wird über **23 Bereiche** analysiert. „Zukunft“ = Zukunft der Länder UND der Geldanlage.
Aussehen nach `docs/design.md` (Apple-Stil). Analyse, keine Anlageberatung, keine Garantie.

## Grundregeln (Millimeterarbeit)
- Nur echte, kostenlose, amtliche oder anerkannte Quellen (Eurostat, OECD, IMF, Weltbank, WHO, UNDP, ONS,
  Transparency International, Copernicus/ECMWF …). Jede Zahl mit Quelle, Datensatz-Code und Jahr.
- Fehlt eine Zahl für ein Land: **grau „keine Daten“**, nie schätzen, nie von anderen Ländern ableiten.
- Länder: dieselben 30 wie im Länder-Radar (`laender.py`). Nicht-EU-Länder (CH, NO, GB, IS …) wo möglich aus
  Eurostat (EFTA), sonst OECD/ONS/Weltbank – Quelle je Zelle angeben.
- Punkte je Bereich: Rang-Perzentil unter den Ländern mit Daten → 0–100 (Richtung beachten: bei „weniger ist
  besser“ umdrehen). Säulen-Punkte = Mittel der Bereiche mit Daten; nur zeigen, wenn ≥ 18 von 23 Bereichen Daten
  haben, sonst „zu wenig Daten (n/23)“. Formel sichtbar auf der Seite.
- Download mit Speicher (`cache/`), `--offline` rechnet nur aus dem Speicher; keine API-Schlüssel.
- Keine Personendaten in Anfragen.

## Säule 2 – Lebensqualität (je Land, 23 Bereiche)
| # | Bereich | Richtung | Vorschlag Quelle (Eurostat-Code wenn möglich) |
|---|---|---|---|
| 1 | Netto-Lohn (was übrig bleibt, Kaufkraft-Standard) | mehr = besser | `earn_nt_net` (Single ohne Kinder, 100 % Durchschnittslohn, PPS) |
| 2 | Steuern + Abgaben auf den Lohn | weniger | `earn_nt_taxwedge` (Steuerkeil) |
| 3 | Mehrwertsteuer (Normalsatz) | weniger | wie Länder-Radar (recherche/laender) |
| 4 | Kaufkraft (Einkommen je Kopf in PPS) | mehr | `tec00113` bzw. verfügbares Einkommen je Kopf PPS |
| 5 | Wohnkosten (Anteil Überlastung durch Wohnkosten) | weniger | `ilc_lvho07a` |
| 6 | Lebensmittel-Preise (Preisniveau) | weniger | `prc_ppp_ind` (wie Länder-Radar) |
| 7 | Strompreis Haushalte | weniger | `nrg_pc_204` |
| 8 | Rente (Ersatzquote) | mehr | `ilc_pnp3` (aggregate replacement ratio) |
| 9 | Arbeitslosigkeit | weniger | `une_rt_m` / `une_rt_a` (wie Länder-Radar) |
| 10 | Arbeitsstunden pro Woche (Freizeit) | weniger | `lfsa_ewhan2` |
| 11 | Lebenszufriedenheit (Glück) | mehr | `ilc_pw01` (wie Länder-Radar) |
| 12 | Lebenserwartung | mehr | `demo_mlexpec` (wie Länder-Radar) |
| 13 | Gesundheitssystem (unerfüllter Arztbedarf) | weniger | `tespm110` / `hlth_silc_08` |
| 14 | Luftqualität (Feinstaub PM2,5 in Städten) | weniger | `sdg_11_50` |
| 15 | Sicherheit (Kriminalität/Gewalt in der Gegend bzw. Tötungsdelikte je 100.000) | weniger | `ilc_mddw03` oder `crim_off_cat` |
| 16 | Korruption / Rechtsstaat | weniger Korruption = besser | Transparency International CPI oder Weltbank WGI |
| 17 | Armutsrisiko | weniger | `ilc_peps01n` |
| 18 | Ungleichheit (Gini) | weniger | `ilc_di12` |
| 19 | Bildung (frühe Schulabgänger bzw. Bildungsniveau) | weniger Abbrecher | `edat_lfse_14` |
| 20 | Wohnqualität (Überbelegung) | weniger | `ilc_lvho05a` |
| 21 | Internet (Haushalte mit schnellem Breitband) | mehr | `isoc_ci_it_h` o. ä. |
| 22 | Kinderbetreuung (unter 3 Jahre in Betreuung) | mehr | `ilc_caindformal` |
| 23 | Klima (Sonnenstunden oder mittlere Temperatur) | Angabe neutral zeigen, Punkte: mehr Sonne = besser | frei verfügbare Klimadaten (z. B. Weltbank Climate Knowledge Portal, Copernicus) |

## Säule 3 – Zukunft (23 Bereiche)
**Länder (je Land, 19 Bereiche)**
| # | Bereich | Richtung | Quelle |
|---|---|---|---|
| 1 | Wirtschaftswachstum Prognose Ø 2027–2030 | mehr | IMF WEO DataMapper `NGDP_RPCH` |
| 2 | Inflation Prognose Ø 2027–2030 | Nähe zu 2 % = besser | IMF `PCPIPCH` |
| 3 | Arbeitslosigkeit Prognose 2030 | weniger | IMF `LUR` |
| 4 | Staatsschulden Prognose 2030 (% BIP) | weniger | IMF `GGXWDG_NGDP` |
| 5 | Haushaltssaldo Prognose 2030 | mehr | IMF `GGXCNL_NGDP` |
| 6 | Leistungsbilanz Prognose 2030 | mehr | IMF `BCA_NGDPD` |
| 7 | Wohlstand je Kopf: Wachstum bis 2030 | mehr | IMF `PPPPC` (Veränderung) |
| 8 | Bevölkerung 2050 vs. heute | mehr (schrumpfen = Risiko) | Eurostat `proj_23np` |
| 9 | Alterung: Ältere je 100 Erwerbsfähige 2050 | weniger | Eurostat `proj_23ndbi` |
| 10 | Geburtenrate | mehr | `demo_find` / `tps00199` |
| 11 | Netto-Zuwanderung je 1.000 Einwohner | neutral zeigen, Punkte: mehr = besser (Arbeitskräfte) | `tps00019` |
| 12 | Forschung & Entwicklung (% BIP) | mehr | `rd_e_gerdtot` |
| 13 | Erneuerbare Energie (Anteil) | mehr | `nrg_ind_ren` |
| 14 | Energie-Abhängigkeit vom Import | weniger | `nrg_ind_id` |
| 15 | Digitale Fähigkeiten (mind. Grundkenntnisse) | mehr | `isoc_sk_dskl_i21` / `tepsr_sp410` |
| 16 | Junge Erwachsene mit Hochschulabschluss | mehr | `edat_lfse_03` |
| 17 | Politische Stabilität (KI-Einschätzung) | mehr | `recherche/laender/*.json` (skeptiker-geprüft) |
| 18 | Wirtschaftsausblick (KI-Einschätzung) | mehr | `recherche/laender/*.json` |
| 19 | Sozialer Frieden (KI-Einschätzung) | mehr | `recherche/laender/*.json` |

**Geldanlage (für das empfohlene Paket, 4 Bereiche)** – aus `ausgabe/szenarien.json` / `empfehlung.json`:
20 Simulation 5 Jahre, mittlerer Fall · 21 Simulation 5 Jahre, schlechter Fall (5 %) · 22 Wahrscheinlichkeit für
Verlust nach 5 Jahren · 23 schlimmstes Krisen-Szenario (Stresstest).

## Säule 1 – Investition (empfohlenes Paket, 23 Bereiche)
Je Bereich: Wert für das Paket **und** zum Vergleich MSCI World und 60/40 → Ampel besser / ähnlich / schlechter.
Quellen: `ausgabe/empfehlung.json` (paket.kennzahlen), `ausgabe/pruefung.json`, `ausgabe/szenarien.json`,
`ausgabe/kennzahlen.json`, `universum.json`.
| Gruppe | Bereiche |
|---|---|
| Ertrag | 1 Ertrag pro Jahr (10 J.) · 2 Ertrag pro Jahr (5 J.) · 3 Zeitmaschine Ø 12 Monate · 4 Anteil Zeiträume mit Plus · 5 besser als MSCI World (x/32) · 6 besser als 60/40 (x/32) · 7 Mehrertrag über Euro-Zins |
| Risiko | 8 Schwankung · 9 größter Absturz · 10 Erholung (Tage bis neues Hoch) · 11 schlechteste 12 Monate · 12 VaR 95 % (1 Monat) · 13 CVaR 95 % · 14 Sharpe · 15 Sortino |
| Krisen | 16 Finanzkrise 2008 · 17 Corona 2020 · 18 Zinsschock 2022 (Stresstests) |
| Aufbau | 19 Streuung (Korrelation der Bausteine) · 20 Währungsrisiko (Anteil Euro) · 21 Kosten (laufende Kosten TER laut Anbieter) · 22 für EU-Privatanleger kaufbar · 23 Ertrag nach Inflation |
Was es noch nicht gibt (z. B. TER, Erholungszeit), wird aus öffentlichen Quellen bzw. aus den vorhandenen Kursen
berechnet – nicht geschätzt.

## Seiten-Aufbau (neue Startseite `ausgabe/start.html`)
Oben: ein Satz Ergebnis + Hinweis „Analyse, keine Anlageberatung“. Darunter drei große Karten
(Investition · Lebensqualität · Zukunft) mit Gesamt-Ergebnis, dann je Säule die 23 Bereiche als Kacheln/Tabelle
(Länder: Rangliste + Karte/Balken, Klick → alle 23 Werte mit Quelle). Das Agenten-Team kommt NICHT auf die
Startseite, nur ein kleiner Link „Agenten-Zentrale“. `RisikoWerk.bat` öffnet zuerst die Startseite.
