"""Startet die lokale Live-Ansicht (nur auf diesem PC erreichbar).

    python live.py

Öffnet die Agenten-Zentrale im Browser. Beenden mit Strg+C.
"""
import functools
import http.server
import os
import posixpath
import threading
import urllib.parse
import webbrowser

PORT = 8765
ORDNER = os.path.dirname(os.path.abspath(__file__))


# Nur das, was die Seiten wirklich brauchen – nicht .git, cache/, profil.json usw.
ERLAUBTE_ORDNER = ("/agenten/", "/ausgabe/")
ERLAUBTE_DATEIEN = {"/erklaerung.html", "/PLAN_24H.md"}
ENDUNGEN = (".html", ".jsonl", ".json", ".md", ".png", ".svg", ".css", ".js")
HOSTS = {"127.0.0.1", "localhost"}


def erlaubt(pfad):
    """Darf diese Adresse ausgeliefert werden? (Pfad aus der Anfrage, mit ?… und %xx)"""
    teil = urllib.parse.unquote(urllib.parse.urlsplit(pfad).path)
    if "\\" in teil or ":" in teil or "\0" in teil:
        return False
    norm = posixpath.normpath(teil)
    if norm in ERLAUBTE_DATEIEN:
        return True
    return norm.startswith(ERLAUBTE_ORDNER) and norm.endswith(ENDUNGEN) and "/." not in norm


def host_ok(host):
    """Schutz gegen DNS-Rebinding: nur Anfragen an 127.0.0.1/localhost."""
    name = (host or "").strip().lower()
    name = name.rsplit(":", 1)[0] if name.count(":") == 1 or not name.startswith("[") else name
    return name in HOSTS


class Handler(http.server.SimpleHTTPRequestHandler):
    def send_head(self):
        if not host_ok(self.headers.get("Host")) or not erlaubt(self.path):
            self.send_error(404, "Nicht freigegeben")
            return None
        return super().send_head()

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *args):
        pass  # Terminal ruhig halten


def main():
    handler = functools.partial(Handler, directory=ORDNER)
    server = None
    for port in range(PORT, PORT + 50):  # ersten freien Port nehmen
        try:
            server = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
            break
        except OSError:
            continue
    if server is None:
        raise SystemExit("Kein freier Port gefunden.")
    url = f"http://127.0.0.1:{port}/agenten/zentrale.html"
    print(f"RisikoWerk Live läuft: {url}", flush=True)
    print(f"Dashboard:            http://127.0.0.1:{port}/ausgabe/bericht.html", flush=True)
    print("Beenden mit Strg+C")
    threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nBeendet.")


if __name__ == "__main__":
    main()
