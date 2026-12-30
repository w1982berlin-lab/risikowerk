# Familien-Radar: Wo investieren die reichsten Familien, und welche Ziele haben sie?

Liste: `familien/liste.json` (123 Familien, 5 Regionen). Je Familie eine Datei `recherche/familien/<id>.json`.
**Schema, feste Werte und alle Regeln stehen in `docs/personen_radar.md` und gelten hier genauso.** Zusätzlich:

1. `name` = Name aus der Liste. `rolle` = wofür die Familie bekannt ist und wer heute öffentlich die Geschäfte führt.
   `firma` = wichtigste Firma oder Holding, `land` = Land aus der Liste.
2. Es zählt, was der Familie gehört: Familien-Holding, Family Office, Trust, Stiftung oder gemeldete Beteiligung einzelner Mitglieder.
   `ueber` nennt genau, wer die Anteile hält. Käufe der Firma nur, wenn die Familie die Firma kontrolliert; im Text klar sagen, dass die Firma zahlt.
3. `betrag` nur, wenn Familie, Holding, Family Office oder Stiftung selbst gezahlt hat oder der Wert ihrer Anteile gemeldet ist.
   Geld der Firma, Fondsgrößen, Zusagen und Pläne stehen nur im Text, `betrag` = null.
4. Herrscherhäuser (Al Nahyan, Al Saud, Al Thani): Staatsfonds (ADIA, Mubadala, PIF, QIA …) gehören dem Staat, nicht der Familie.
   Privates und Staatliches trennen, unklare Fälle im Text nennen. Keine Politik.
5. Keine Familien-Geschichten: keine Kinder, Ehen, Erbstreits, Gesundheit, Wohnorte. Namen nur von Mitgliedern mit öffentlicher Aufgabe in der Firma.
6. Bei Verwechslungsgefahr (zwei Johnson, zwei Albrecht, Smith, Taylor, Lee …) in der Quelle prüfen, dass es wirklich diese Familie ist.
7. Hat die Familie in der Liste ein Feld `person`, gibt es schon eine geprüfte Datei `recherche/personen/<person>.json`:
   deren Zeilen dürfen übernommen werden, wenn sie auch für die Familie stimmen; dazu die übrige Familie recherchieren.
8. Vermögen aus der Liste sind Schätzungen des Nutzers aus Bloomberg, Forbes u. a.; sie werden nur angezeigt, nicht geprüft.

## Welt-Grafik auf der ersten Seite (`welt.py`)
Steht immer ganz oben auf `ausgabe/start.html`: gemeinsame Interessen, Ziele der nächsten 5 Jahre und genaue Beispiele aus ALLEN Abteilungen.
**Jede neue Abteilung muss dort angeschlossen werden:** eine Lade-Funktion und eine Zeile in `welt.ABTEILUNGEN`.
