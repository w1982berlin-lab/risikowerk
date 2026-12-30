# -*- coding: utf-8 -*-
"""Familien-Radar: Wo investieren die reichsten Familien der Welt, und welche Ziele haben sie?
    python familien_seite.py   -> ausgabe/familien.html (offline, aus familien/liste.json + recherche/familien/*.json)
Gleiche Regeln und Funktionen wie der Personen-Radar; Besonderheiten: docs/familien_radar.md."""
import os

import daten
import firmen_plan as fp
import forschung
import personen_seite as ps

LISTE = os.path.join(ps.ORDNER, "familien", "liste.json")
RECHERCHE = os.path.join(ps.ORDNER, "recherche", "familien")
DATEI = os.path.join(daten.AUSGABE, "familien.html")
WORTE = {"radar": "Familien-Radar", "datei": "familien.html", "titel": "Wo die reichsten Familien investieren.", "ein": "Familie",
         "viele": "Familien", "menschen": "Familien", "denkt": "So denkt die Familie", "selbst": "nicht die Familie selbst",
         "jede": "Jede Familie genau", "farbe": forschung.FAMILIEN}
HINWEIS = ('<p class="klein">Vermögen: Schätzungen aus der Liste (Ende 2026, Bloomberg, Forbes, Manager Magazin, Hurun), nicht nachgeprüft. '
           'Eine offizielle Weltrangliste gibt es nicht. Ohne Zahl = keine Angabe in der Liste.</p>')


def lade():
    return ps.lade(LISTE, RECHERCHE)


def grafik_vermoegen(familien, n=15):
    """Balken der größten Schätzungen; bei „90–100“ zählt für die Länge der kleinere Wert."""
    mit = sorted((f for f in familien if f.get("vermoegen_mrd_usd")), key=lambda f: -f["vermoegen_mrd_usd"][0])[:n]
    if not mit:
        return ""
    zeilen = [(f["name"], f["vermoegen_mrd_usd"][0], f'{f["name"]}: {ps.vermoegen_text(f)} – {f["bekannt_fuer"]}') for f in mit]
    return (f'<div class="card pg ip-karte"><h3>Die {len(mit)} größten Vermögen <small>Mrd. $, geschätzt, nicht nachgeprüft</small></h3>'
            + fp._hbalken(zeilen, lambda w: f"{w:g}".replace(".", ",")) + "</div>")


def baue_seite(gruppen, familien, heute=None, firmen=()):
    return ps.baue_seite(gruppen, familien, heute, firmen, WORTE, grafik_vermoegen(familien), HINWEIS)


def main(argv=None):
    gruppen, familien = lade()
    ps.speichere(baue_seite(gruppen, familien, firmen=ps.lade_firmen()), DATEI)
    ps.melde(familien, WORTE)


if __name__ == "__main__":
    main()
