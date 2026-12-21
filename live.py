"""Startet die lokale Live-Ansicht (nur auf diesem PC erreichbar).

    python live.py

Öffnet die Agenten-Zentrale im Browser. Beenden mit Strg+C.
"""
import functools
import http.server
import os
import threading
import webbrowser

PORT = 8765
ORDNER = os.path.dirname(os.path.abspath(__file__))


class Handler(http.server.SimpleHTTPRequestHandler):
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
