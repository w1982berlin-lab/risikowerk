"""RisikoWerk starten: führt alle Schritte nacheinander aus.

    python start.py           normale Ausführung (Kurse höchstens 1 Tag alt)
    python start.py --neu     Kurse auf jeden Fall neu herunterladen
    python start.py --schnell nur neu rechnen: KEIN Download, gespeicherte Kurse aus cache/

Die Lern-Abteilung (lernen.py) läuft hier nur, wenn ihre letzte Runde mindestens 7 Tage her ist
(einstellbar in profil.json, Abschnitt "lernen"); sonst kostet sie keine Zeit. Am Ende schreibt
der Lauf seine Empfehlung ins Tagebuch (lernen/tagebuch.jsonl, höchstens ein Eintrag pro Tag).

Während des Laufs steht in ausgabe/fortschritt.json, welcher Schritt gerade läuft – die
Agenten-Zentrale (agenten/zentrale.html über live.py) zeigt das als Fortschrittsbalken.
"""

import datetime as dt
import os
import sys
import time
import traceback

import daten  # stellt auch die Umlaute in der Konsole richtig ein
import backtest
import bewertung
import empfehlung
import laender
import lernen
import risiko
import szenarien


def kurse_aus_speicher():
    """--schnell: kein Download, kein Verbindungstest. Der Offline-Schalter von daten.py wird an-
    gestellt (jeder versehentliche Abruf bricht sofort ab), gerechnet wird mit den Kursen in cache/.
    Vermerkt in cache/status.json ("schnell"), damit der Bericht das Alter der Kurse nennt."""
    daten.setze_offline(True)
    uni = daten.lade_universum()
    anlagen = [a["ticker"] for a in uni["anlagen"]]
    geladen_am, letzter_kurs, fehlen = [], [], []
    for t in list(daten.HILFSREIHEN) + anlagen:
        eintrag = daten.lies_json(daten.cache_pfad(t)) or {}
        if eintrag.get("daten"):
            geladen_am.append(str(eintrag.get("abgerufen") or "")[:10])
            letzter_kurs.append(str(eintrag["daten"][-1][0])[:10])
        else:
            fehlen.append(t)
    vorhanden = [t for t in anlagen if t not in fehlen]
    print("Schnell-Modus: KEIN Download – es wird nur mit gespeicherten Kursen neu gerechnet")
    if len(vorhanden) < 3:
        raise SystemExit("Zu wenige gespeicherte Kurse – bitte einmal ohne --schnell starten (mit Internet).")
    tage = sorted(d for d in geladen_am if d)
    von, bis = (tage[0], tage[-1]) if tage else ("", "")
    wann = "unbekannt" if not von else (f"am {von}" if von == bis else f"zwischen {von} und {bis}")
    print(f"   Kurse aus dem Speicher (cache/): {len(vorhanden)}/{len(anlagen)} Anlagen, geladen {wann}, "
          f"neuester Kurs vom {max(letzter_kurs)}")
    if fehlen:
        print(f"   !   ohne gespeicherte Kurse (werden übersprungen): {', '.join(fehlen)}")
    status = daten.lies_json(daten.STATUS_DATEI, {}) or {}
    status["schnell"] = {"zeit": dt.datetime.now().isoformat(timespec="minutes"), "kurse_von": von, "kurse_bis": bis,
                         "neuester_kurs": max(letzter_kurs), "ohne_kurse": fehlen}
    daten.schreib_json(daten.STATUS_DATEI, status)
    return vorhanden


def laender_radar(schnell):
    """Länder-Radar Europa bauen (ausgabe/laender.html). Im Schnell-Modus ohne Download."""
    war_offline = daten.ist_offline()
    try:
        laender.main(["--offline"] if schnell or war_offline else [])
    finally:
        daten.setze_offline(war_offline)   # laender.main setzt den Netz-Schalter selbst


FORTSCHRITT_DATEI = None   # None = ausgabe/fortschritt.json (Tests setzen einen Temp-Pfad)


def _jetzt():
    return dt.datetime.now().isoformat(timespec="seconds")


class Fortschritt:
    """Schreibt den Stand des Laufs nach ausgabe/fortschritt.json (atomar über daten.schreib_json).
    Status je Schritt: wartet / laeuft / fertig / uebersprungen / fehler.
    Ein Fehler beim Schreiben stoppt den Lauf NIE – es gibt nur einmal einen Hinweis."""

    def __init__(self, namen, schnell):
        self.pfad = FORTSCHRITT_DATEI or os.path.join(daten.AUSGABE, "fortschritt.json")
        self.t0 = time.time()
        self.gemeldet = False
        self.stand = {"start": _jetzt(), "ende": None, "aktualisiert": _jetzt(),
                      "modus": "schnell" if schnell else "normal", "fertig": False, "ergebnis": None,
                      "gesamt_s": None, "aktuell": None,
                      "schritte": [{"nr": i + 1, "name": n, "status": "wartet", "start": None, "ende": None,
                                    "dauer_s": None, "hinweis": ""} for i, n in enumerate(namen)]}
        self._t = {}
        self._schreiben()

    def beginne(self, i):
        self._t[i] = time.time()
        self.stand["schritte"][i].update(status="laeuft", start=_jetzt())
        self.stand["aktuell"] = self.stand["schritte"][i]["name"]
        self._schreiben()

    def beende(self, i, status, hinweis=""):
        self.stand["schritte"][i].update(status=status, ende=_jetzt(), hinweis=str(hinweis or "")[:300],
                                         dauer_s=round(time.time() - self._t.get(i, time.time()), 1))
        self.stand["aktuell"] = None
        self._schreiben()

    def abschluss(self, ergebnis):
        self.stand.update(fertig=True, ergebnis=ergebnis, ende=_jetzt(), aktuell=None,
                          gesamt_s=round(time.time() - self.t0, 1))
        self._schreiben()

    def _schreiben(self):
        self.stand["aktualisiert"] = _jetzt()
        for versuch in range(3):     # Windows: liest live.py die Datei gerade, klappt os.replace kurz nicht
            try:
                daten.schreib_json(self.pfad, self.stand)
                return
            except Exception as e:
                fehler = e
                time.sleep(0.05)
        if not self.gemeldet:
            self.gemeldet = True
            print(f"   Hinweis: Fortschritt für die Agenten-Zentrale konnte nicht gespeichert werden "
                  f"({type(fehler).__name__}) – der Lauf geht normal weiter.")


def main():
    t0 = time.time()
    schnell = "--schnell" in sys.argv
    print("=" * 64)
    print("  RISIKOWERK – Risiko-Analyse für Aktien, Krypto, Immobilien,")
    print("  Anleihen und Gold.  Analyse, keine Anlageberatung.")
    print("=" * 64)
    if schnell and "--neu" in sys.argv:
        print("Hinweis: --schnell und --neu zusammen geht nicht – es gilt --schnell (kein Download).")
    laden = (("Kurse aus Speicher", kurse_aus_speicher) if schnell
             else ("Kurse laden", lambda: daten.main(erzwingen="--neu" in sys.argv)))
    schritte = [
        laden,
        ("Kennzahlen", risiko.main),
        ("Szenarien", szenarien.main),
        ("Recherche prüfen", lambda: print("Recherche: Dateien in recherche/ werden im Schritt Bewertung gelesen")),
        ("Lern-Abteilung", lernen.falls_faellig),     # vor der Bewertung: neue Regeln gelten sofort
        ("Bewertung", bewertung.main),
        ("Prüf-Abteilung", backtest.main),
        ("Empfehlungen", lambda: empfehlung.main(tagebuch_schreiben=True)),
        ("Länder-Radar", lambda: laender_radar(schnell)),
    ]
    # Ohne diese Schritte geht es trotzdem weiter (der Bericht zeigt dann einen Hinweis)
    freiwillig = {"Prüf-Abteilung", "Lern-Abteilung", "Länder-Radar"}
    fs = Fortschritt([name for name, _ in schritte], schnell)
    i = 0
    try:
        for i, (name, f) in enumerate(schritte):
            fs.beginne(i)
            print(f"[{i + 1}/{len(schritte)}] ", end="", flush=True)   # gleiche Nummer wie in der Zentrale
            try:
                f()
            except SystemExit as e:
                print(f"\nABBRUCH bei '{name}': {e}")
                if name not in freiwillig:
                    fs.beende(i, "fehler", e)
                    fs.abschluss("abbruch")
                    return 1
                print(f"   -> '{name}' wird übersprungen, der Rest läuft weiter.")
                fs.beende(i, "uebersprungen", e)
            except Exception as e:
                print(f"\nFEHLER bei '{name}'. Technische Details:")
                traceback.print_exc()
                if name not in freiwillig:
                    fs.beende(i, "fehler", f"{type(e).__name__}: {e}")
                    fs.abschluss("abbruch")
                    return 1
                if name == "Prüf-Abteilung" and os.path.exists(backtest.DATEI):
                    os.remove(backtest.DATEI)          # kein veraltetes Ergebnis im Bericht zeigen
                print(f"   -> '{name}' wird übersprungen, der Rest läuft weiter.")
                fs.beende(i, "uebersprungen", f"{type(e).__name__}: {e}")
            else:
                fs.beende(i, "fertig")
            print()
    except KeyboardInterrupt:                          # Strg+C: Zentrale soll nicht ewig "läuft" zeigen
        fs.beende(i, "fehler", "von Hand abgebrochen (Strg+C)")
        fs.abschluss("abbruch")
        raise
    fs.abschluss("ok")
    pfad = os.path.join(daten.AUSGABE, "bericht.html")
    print("=" * 64)
    print(f"  FERTIG in {time.time() - t0:.0f} Sekunden." + ("  (Schnell-Modus: gespeicherte Kurse)" if schnell else ""))
    print(f"  Bericht öffnen (Doppelklick): {pfad}")
    print("=" * 64)
    return 0


if __name__ == "__main__":
    sys.exit(main())
