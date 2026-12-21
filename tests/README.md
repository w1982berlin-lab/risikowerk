# Tests für RisikoWerk

Alle Tests starten (im Ordner `risikowerk`): `python -m unittest discover -s tests -v`
Die Tests brauchen kein Internet, nutzen nur erfundene Kurse und laufen in wenigen Sekunden.
`expected failure` = bekannter Fehler im Programm, der noch repariert werden muss (steht als Kommentar im Test).
`skipped` = es gibt noch keinen Lauf in `ausgabe/` – erst `python start.py` ausführen.
