"""Agenten-Logbuch: jeder Agent schreibt hier seine Arbeitsschritte hinein.

Aufruf (aus dem Ordner risikowerk):
    python agenten/log.py "<agent>" "<rolle>" <status> "<text>" [url]

status: start | schritt | quelle | pruefung | warnung | fehler | fertig
Beispiel:
    python agenten/log.py "Skeptiker-2" "Faktenprüfer" quelle "Fed-Beschluss geprüft: ok" https://www.federalreserve.gov/...
Die Live-Seite agenten/zentrale.html liest die Datei agenten/logbuch.jsonl.
"""
import datetime
import json
import os
import sys

STATUS = {"start", "schritt", "quelle", "pruefung", "warnung", "fehler", "fertig"}
DATEI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logbuch.jsonl")


def schreibe(agent, rolle, status, text, url="", zeit=None):
    if status not in STATUS:
        raise SystemExit(f"Unbekannter Status '{status}'. Erlaubt: {', '.join(sorted(STATUS))}")
    eintrag = {
        "zeit": zeit or datetime.datetime.now().isoformat(timespec="seconds"),
        "agent": agent,
        "rolle": rolle,
        "status": status,
        "text": text,
        "url": url,
    }
    with open(DATEI, "a", encoding="utf-8") as f:
        f.write(json.dumps(eintrag, ensure_ascii=False) + "\n")
    return eintrag


if __name__ == "__main__":
    if len(sys.argv) < 5:
        print(__doc__)
        raise SystemExit(1)
    schreibe(*sys.argv[1:6])
