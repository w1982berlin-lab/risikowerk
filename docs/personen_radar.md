# Personen-Radar: Wo investieren bekannte Menschen, und welche Ziele haben sie?

Liste: `personen/liste.json` (48 Personen, 4 Gruppen). Je Person eine Datei `recherche/personen/<id>.json`.
Analyse, keine Anlageberatung, keine Garantie.

## Schema
```json
{"id": "warren_buffett", "name": "Warren Buffett", "stand": "2026-12-29",
 "rolle": "kurz: wer ist das, heutige Funktion", "land": "US", "firma": "Berkshire Hathaway",
 "investitionen": [
   {"name": "Apple", "ticker": "AAPL", "bereich": "technik", "land": "US", "art": "aktie", "ueber": "Berkshire Hathaway",
    "betrag": 60000000000, "waehrung": "USD", "anteil_prozent": null, "stichtag": "2026-09-30",
    "aktion": "gehalten", "text": "ein einfacher deutscher Satz", "quelle": {"url": "", "titel": "", "datum": "2026-11-14"}}],
 "ziele": [{"was": "einfacher deutscher Satz", "bereich": "technik", "jahr": 2030, "quelle": {"url": "", "titel": "", "datum": ""}}],
 "strategie": {"text": "1-2 Sätze: worauf achtet die Person?", "quelle": {"url": "", "titel": "", "datum": ""}},
 "skeptiker": {"geprueft": false, "datum": null, "befund": null, "gestrichen": []}}
```
(Die Werte oben zeigen nur die Form.)

Feste Werte
- `bereich`: technik, ki, finanzen, gesundheit, energie, klima, konsum, luxus, immobilien, medien, sport, industrie, raumfahrt, krypto, rohstoffe, verkehr, bildung, sonstiges
- `art`: aktie, firma (eigene oder private Firma), startup, immobilie, fonds, krypto, spende, sonstiges
- `aktion`: neu, aufgestockt, reduziert, verkauft, gehalten, unklar (Vergleich zur letzten Meldung; nur wenn belegt)
- `land`: ISO-2. `betrag`: ganze Zahl in Original-Währung oder null. `jahr`: Zahl oder null.

## Regeln
1. Jede Zeile hat eine Quelle, deren Seite wirklich geöffnet wurde. Jede Zahl steht in diesem Text. Nichts schätzen oder selbst ausrechnen.
2. Vorrang: SEC (13F, 13D/G, Form 4), Börsen- und Firmenmeldungen, eigene Briefe und Interviews, Stiftungsberichte. Danach große Presse.
   Keine automatischen Texte (MarketBeat, TipRanks, TIKR, Simply Wall St …), keine Klatsch- oder „Net worth“-Seiten.
3. Immer `ueber` angeben: Ein Fonds oder eine Firma kauft, nicht unbedingt die Person selbst. Ein 13F zeigt nur US-Aktien,
   ist bis zu 45 Tage alt und zeigt keine Leerverkäufe. Optionen (Put/Call) im Text klar nennen.
   Wetten auf fallende Kurse heißen im `name` „Wette gegen …“ oder „Verkaufs-Optionen auf …“; sie zählen nicht als Investition.
4. 5–10 wichtigste Investitionen, 2–5 Ziele. Lieber weniger, aber belegt; leer lassen ist erlaubt.
5. Ziele = was die Person selbst (oder ihre Firma/Stiftung) öffentlich gesagt hat. `jahr` nur, wenn genannt.
6. Nur öffentliche Investitionen und Ziele. KEIN Privatleben: keine Wohnadressen, Aufenthaltsorte, Reisen, Gesundheit, Familie.
   Immobilien nur als gemeldete Geldanlage, ohne genaue Adresse.
7. Rolle prüfen: Funktion heute (Rückzug, Tod, Fonds geschlossen) belegen und nennen.

## Berechnung und Speicher
- **Interessen-Punkte** je Thema = Mittel aus Anteil der Personen und Anteil der Firmen (0–100), erst ab 20 Personen
  (`personen_seite.interessen`). Nur Anzeige, ändert keine Empfehlung.
- **Rohdaten werden nicht behalten:** Downloads und Hilfsskripte löschen die Agenten nach der Auswertung.
  Behalten werden nur die kleinen Ergebnis-Dateien mit Quellen-Link.
