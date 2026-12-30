# RisikoWerk – Design-Regeln („Modernes Dashboard“)

Entscheidung des Nutzers am 30.12.2026: Aus drei Mustern hat er **C** gewählt: hell, professionell, Menü links.
Vorher abgelehnt: Fachartikel, Karten mit 10 Figuren und Emojis, gezeichnete Insel-Welt. Nicht wieder einführen.

- **Ein Stil für alle Seiten:** `forschung.py` → `STIL`, steht als LETZTES im `<style>` jeder Seite. Aussehen nur dort ändern.
  Danach `python forschung.py` starten: Das kopiert den Stil in `erklaerung.html` und `agenten/zentrale.html`.
- Menü links (220 px), unter 1000 px Breite oben. Eine neue Seite muss im Menü aller 8 Seiten stehen.
- Farben: Hintergrund `#f5f6f8`, Karten weiß mit dünner Linie, Akzent `#0f766e` (Links, Balken, aktive Seite).
  Fest: Firmen `#b25000`, Menschen `#1f5fa8`, Familien `#a8327a`; der Name steht immer daneben. Neue Farben zuerst mit dem Farbprüfer testen.
- Erste Seite: „Was will die Welt?“ (`welt.py`): 4 Kennzahlen, Balken, Jahres-Tabelle, Beispiele mit Quelle. Danach der Rest.
- **„6 von 10“ statt Prozent und Punkte.** Kurze Sätze, keine Fachwörter (Scope, EBITDA, Marge …), wenn es andere gibt.

---
# Früher: Apple-Stil (Farben und Formen sind ersetzt, „Was gleich bleiben MUSS“ gilt weiter)

Entscheidung des Nutzers am 28.12.2026: Der frühere Gaming-Look (dunkel, Neon, Leuchten, schräge Ecken) wird
**komplett ersetzt** durch einen ruhigen, hellen Stil, angelehnt an die Apple-Webseite. Es gibt keinen Umschalter.
Nur der Stil wird übernommen – kein Apple-Logo, keine Apple-Bilder, keine Apple-Namen.

Gilt für alle Seiten: `ausgabe/bericht.html` (empfehlung.py), `ausgabe/laender.html` (laender.py),
`agenten/zentrale.html`, `erklaerung.html`.

## Grundgedanke
Viel Weißraum, große ruhige Überschriften, wenig Farbe, Inhalte in weichen Karten. Farbe nur, wo sie etwas
bedeutet (gut/schlecht, Anlage-Klasse, Link). Nichts leuchtet, nichts blinkt.

## Farben (CSS-Variablen, auf jeder Seite gleich benennen)
```
--bg:        #f5f5f7   Seitenhintergrund (hellgrau)
--flaeche:   #ffffff   Karten
--text:      #1d1d1f   Haupttext
--text2:     #6e6e73   Nebentext, Beschriftungen
--linie:     #d2d2d7   feine Trennlinien
--blau:      #0071e3   Links, Knöpfe, Hervorhebung (Hover #0077ed)
--gruen:     #1d8a3a   gut / Gewinn
--rot:       #d70015   schlecht / Verlust
--orange:    #b25000   Warnung
```
Anlage-Klassen (gedämpft, auf Weiß gut lesbar, für Diagramme): Aktien `#0071e3`, Anleihen `#5e5ce6`,
Gold `#c69026`, Immobilien `#1d8a3a`, Krypto `#d4520c`. Karten-Farbskalen (Länder-Radar): von `#d70015` über
`#d2d2d7` bis `#1d8a3a` (zweiseitig) bzw. `#d3dfee` → `#0071e3` (einseitig) – Mitte/Anfang bewusst dunkler als das
Grau der Länder ohne Daten, sonst sehen „neutral“ und „nicht erfasst“ gleich aus; „keine Daten“ `#e8e8ed` mit
Schraffur. Für TEXT in Grün/Blau (Kontrast AA): `--gruen-text: #17762f`, Links auf grauem Grund `--link-grau: #0066cc`. Abschnitte dürfen abwechselnd `--bg` und `#ffffff` als Hintergrund haben (wie Apple-Streifen).

## Schrift
```
font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "SF Pro Text", "Helvetica Neue",
             "Segoe UI", Arial, sans-serif;
```
Keine Monospace-Schrift für Fließtext/Überschriften (nur für Code). Keine GROSSBUCHSTABEN-Überschriften mit
Sperrung. Größen: Seitentitel 48–56 px (Handy 32–36), font-weight 700, letter-spacing −0.02em;
Abschnittstitel 32–40 px (Handy 26–28) weight 700; Kartentitel 19–21 px weight 600; Fließtext 17 px,
line-height 1.47; Kleintext 12–14 px in `--text2`. Große Kennzahlen 40–56 px weight 600, Zahlen mit
`font-variant-numeric: tabular-nums`.

## Formen
- Karten: `background:#fff; border-radius:18px; box-shadow:0 2px 12px rgba(0,0,0,.06)`; kein Rahmen-Leuchten,
  keine `clip-path`-Ecken, kein `text-shadow`, keine Neon-`box-shadow`.
- Knöpfe/Links als Pillen: `border-radius:980px`, blau gefüllt (weiße Schrift) oder nur blaue Schrift „Mehr ›“.
- Kopfleiste oben: `position:sticky; top:0; background:rgba(251,251,253,.8); backdrop-filter:saturate(180%)
  blur(20px); border-bottom:1px solid rgba(0,0,0,.08); height:48–52px`, links „RisikoWerk“, rechts die Links
  zu den anderen Seiten (Dashboard · Länder-Radar · Agenten-Zentrale · So funktioniert's).
- Inhaltsbreite max. 1100 px (Text-Absätze max. ~720 px), Abstände großzügig: zwischen Abschnitten 80–120 px
  (Handy 48–64 px), Karten-Innenabstand 24–32 px.
- Übergänge höchstens sanft (`transition: .2s`); keine Scanlines, kein Raster-Hintergrund, keine Pulsieren-
  Animationen (eine ruhige „läuft“-Anzeige in der Zentrale ist erlaubt).
- Diagramme (SVG): dünne Linien (1.5–2 px), Achsen `--linie`, Beschriftung `--text2` 12 px, keine Leucht-Filter.

## Was gleich bleiben MUSS
- Alle Inhalte, Zahlen, Texte, Erklär-Tooltips, Abschnitte, Links, IDs und Daten-Attribute (Tests und
  JavaScript hängen daran). Nur Aussehen ändern, keine Logik, keine Berechnung.
- Offline-fähig: keine Web-Schriften, keine CDNs, alles in der einen Datei.
- Handy (390 px breit): kein waagrechter Überlauf (`scrollWidth` ≤ Fensterbreite).
- Hinweis „Analyse, keine Anlageberatung, keine Garantie“ bleibt sichtbar.
- Kontrast mindestens WCAG AA (Text auf Weiß/`--bg`).
