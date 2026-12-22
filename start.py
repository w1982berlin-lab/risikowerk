"""RisikoWerk starten: führt alle Schritte nacheinander aus.

    python start.py          normale Ausführung (Kurse höchstens 1 Tag alt)
    python start.py --neu    Kurse auf jeden Fall neu herunterladen

Die Lern-Abteilung (lernen.py) läuft hier nur, wenn ihre letzte Runde mindestens 7 Tage her ist
(einstellbar in profil.json, Abschnitt "lernen"); sonst kostet sie keine Zeit. Am Ende schreibt
der Lauf seine Empfehlung ins Tagebuch (lernen/tagebuch.jsonl, höchstens ein Eintrag pro Tag).
"""

import os
import sys
import time
import traceback

import daten  # stellt auch die Umlaute in der Konsole richtig ein
import backtest
import bewertung
import empfehlung
import lernen
import risiko
import szenarien


def main():
    t0 = time.time()
    print("=" * 64)
    print("  RISIKOWERK – Risiko-Analyse für Aktien, Krypto, Immobilien,")
    print("  Anleihen und Gold.  Analyse, keine Anlageberatung.")
    print("=" * 64)
    schritte = [
        ("Kurse laden", lambda: daten.main(erzwingen="--neu" in sys.argv)),
        ("Kennzahlen", risiko.main),
        ("Szenarien", szenarien.main),
        ("Recherche prüfen", lambda: print("[4/7] Recherche: Dateien in recherche/ werden in Schritt 5 gelesen")),
        ("Lern-Abteilung", lernen.falls_faellig),     # vor der Bewertung: neue Regeln gelten sofort
        ("Bewertung", bewertung.main),
        ("Prüf-Abteilung", backtest.main),
        ("Empfehlungen", lambda: empfehlung.main(tagebuch_schreiben=True)),
    ]
    # Ohne diese Schritte geht es trotzdem weiter (der Bericht zeigt dann einen Hinweis)
    freiwillig = {"Prüf-Abteilung", "Lern-Abteilung"}
    for name, f in schritte:
        try:
            f()
        except SystemExit as e:
            print(f"\nABBRUCH bei '{name}': {e}")
            return 1
        except Exception:
            print(f"\nFEHLER bei '{name}'. Technische Details:")
            traceback.print_exc()
            if name not in freiwillig:
                return 1
            if name == "Prüf-Abteilung" and os.path.exists(backtest.DATEI):
                os.remove(backtest.DATEI)          # kein veraltetes Ergebnis im Bericht zeigen
            print(f"   -> '{name}' wird übersprungen, der Rest läuft weiter.")
        print()
    pfad = os.path.join(daten.AUSGABE, "bericht.html")
    print("=" * 64)
    print(f"  FERTIG in {time.time() - t0:.0f} Sekunden.")
    print(f"  Bericht öffnen (Doppelklick): {pfad}")
    print("=" * 64)
    return 0


if __name__ == "__main__":
    sys.exit(main())
