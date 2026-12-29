# Stichprobe „Zukunft in 23 Bereichen“ (bereich_zukunft.py)

Geprüft am 28.12.2026: 4 Länder × 5 Bereiche. Wert in `laender/zukunft.json` gegen den amtlichen Wert,
der **über einen anderen Weg** geholt wurde als im Programm:
- IMF: Programm nutzt die DataMapper-API; Vergleich mit der **IMF-SDMX-Datenbank** (WEO Oktober 2026, ungerundet,
  `api.imf.org/external/sdmx/3.0/data/dataflow/IMF.RES/WEO/...`).
- Eurostat: Programm nutzt die JSON-stat-API; Vergleich mit der **Eurostat-SDMX-CSV-Schnittstelle**
  (`ec.europa.eu/eurostat/api/dissemination/sdmx/2.1/data/...`), Werte so wie im Eurostat-Datenbrowser.

Regel: OK = gleich (bei IMF-Mittelwerten bis ±0,05 Prozentpunkte wegen Rundung, siehe unten).

| Land | Bereich | RisikoWerk | Amtlich | Link | Ergebnis |
|---|---|---|---|---|---|
| DE | 1 Wachstum Ø 2027–2030 | 0,95 % | 0,92 % (1,09 / 1,05 / 0,89 / 0,65) | [IMF NGDP_RPCH](https://www.imf.org/external/datamapper/NGDP_RPCH@WEO/DEU) | OK (Rundung, +0,03) |
| FR | 1 Wachstum Ø 2027–2030 | 1,03 % | 1,05 % (0,72 / 1,22 / 1,14 / 1,11) | [IMF NGDP_RPCH](https://www.imf.org/external/datamapper/NGDP_RPCH@WEO/FRA) | OK (Rundung, −0,02) |
| PL | 1 Wachstum Ø 2027–2030 | 2,50 % | 2,49 % (2,53 / 2,46 / 2,49 / 2,48) | [IMF NGDP_RPCH](https://www.imf.org/external/datamapper/NGDP_RPCH@WEO/POL) | OK (Rundung, +0,01) |
| IT | 1 Wachstum Ø 2027–2030 | 0,63 % | 0,66 % (0,62 / 0,74 / 0,65 / 0,64) | [IMF NGDP_RPCH](https://www.imf.org/external/datamapper/NGDP_RPCH@WEO/ITA) | OK (Rundung, −0,04) |
| DE | 4 Staatsschulden 2030 | 73,6 % BIP | 73,62 % | [IMF GGXWDG_NGDP](https://www.imf.org/external/datamapper/GGXWDG_NGDP@WEO/DEU) | OK |
| FR | 4 Staatsschulden 2030 | 123,2 % BIP | 123,24 % | [IMF GGXWDG_NGDP](https://www.imf.org/external/datamapper/GGXWDG_NGDP@WEO/FRA) | OK |
| PL | 4 Staatsschulden 2030 | 79,8 % BIP | 79,79 % | [IMF GGXWDG_NGDP](https://www.imf.org/external/datamapper/GGXWDG_NGDP@WEO/POL) | OK |
| IT | 4 Staatsschulden 2030 | 135,8 % BIP | 135,79 % | [IMF GGXWDG_NGDP](https://www.imf.org/external/datamapper/GGXWDG_NGDP@WEO/ITA) | OK |
| DE | 8 Bevölkerung 2050 vs. 2025 | −0,46 % | 85.207.514 → 84.813.866 = −0,46 % | [Eurostat proj_23np](https://ec.europa.eu/eurostat/databrowser/view/proj_23np/default/table?lang=en) | OK |
| FR | 8 Bevölkerung 2050 vs. 2025 | +2,89 % | 68.658.223 → 70.641.762 = +2,89 % | [Eurostat proj_23np](https://ec.europa.eu/eurostat/databrowser/view/proj_23np/default/table?lang=en) | OK |
| PL | 8 Bevölkerung 2050 vs. 2025 | −9,79 % | 38.381.332 → 34.623.544 = −9,79 % | [Eurostat proj_23np](https://ec.europa.eu/eurostat/databrowser/view/proj_23np/default/table?lang=en) | OK |
| IT | 8 Bevölkerung 2050 vs. 2025 | −2,43 % | 58.951.070 → 57.518.500 = −2,43 % | [Eurostat proj_23np](https://ec.europa.eu/eurostat/databrowser/view/proj_23np/default/table?lang=en) | OK |
| DE | 10 Geburtenrate 2024 | 1,36 | 1,36 | [Eurostat tps00199](https://ec.europa.eu/eurostat/databrowser/view/tps00199/default/table?lang=en) | OK |
| FR | 10 Geburtenrate 2024 | 1,61 (vorläufig) | 1,61 (p) | [Eurostat tps00199](https://ec.europa.eu/eurostat/databrowser/view/tps00199/default/table?lang=en) | OK |
| PL | 10 Geburtenrate 2024 | 1,14 (Status „ep“) | 1,14 (ep) | [Eurostat tps00199](https://ec.europa.eu/eurostat/databrowser/view/tps00199/default/table?lang=en) | OK |
| IT | 10 Geburtenrate 2024 | 1,18 | 1,18 | [Eurostat tps00199](https://ec.europa.eu/eurostat/databrowser/view/tps00199/default/table?lang=en) | OK |
| DE | 13 Erneuerbare 2025 | 24,36 % | 24,357 % | [Eurostat nrg_ind_ren](https://ec.europa.eu/eurostat/databrowser/view/nrg_ind_ren/default/table?lang=en) | OK |
| FR | 13 Erneuerbare 2025 | 23,93 % | 23,926 % | [Eurostat nrg_ind_ren](https://ec.europa.eu/eurostat/databrowser/view/nrg_ind_ren/default/table?lang=en) | OK |
| PL | 13 Erneuerbare 2025 | 18,68 % | 18,677 % | [Eurostat nrg_ind_ren](https://ec.europa.eu/eurostat/databrowser/view/nrg_ind_ren/default/table?lang=en) | OK |
| IT | 13 Erneuerbare 2025 | 21,06 % | 21,058 % | [Eurostat nrg_ind_ren](https://ec.europa.eu/eurostat/databrowser/view/nrg_ind_ren/default/table?lang=en) | OK |

**Ergebnis: 20 von 20 OK.** Einzige Auffälligkeit: Die IMF-DataMapper-API gibt jedes Jahr auf eine
Nachkommastelle gerundet aus. Der Mittelwert 2027–2030 (Bereiche 1 und 2) weicht darum um höchstens
0,05 Prozentpunkte von der ungerundeten IMF-Datenbank ab (hier zwischen −0,04 und +0,03). Bei Werten für ein
einzelnes Jahr (Bereiche 3–6) ist der Unterschied nur die Rundung auf 0,1. Für die Rangfolge der Länder ist das
unerheblich; die Regel steht auch in `laender/zukunft.json` → `formel.rundung`.

Hinweis: Polen 1,14 Kinder je Frau trägt bei Eurostat das Kennzeichen „e/p“ (geschätzt/vorläufig) – das ist die
amtliche Eurostat-Angabe, nicht eine Schätzung von RisikoWerk; das Kennzeichen steht in der JSON-Zelle (`status`).
