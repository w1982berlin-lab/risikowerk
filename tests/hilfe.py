"""Gemeinsame Hilfen für die Tests (kein Test selbst – Name passt nicht zu test*.py).

- legt den Projektordner in sys.path, damit `import daten` usw. klappt
- baut synthetische Kursreihen (feste Zufalls-Seeds, kein Internet)
"""
import os
import sys

import numpy as np

PROJEKT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJEKT not in sys.path:
    sys.path.insert(0, PROJEKT)

AUSGABE = os.path.join(PROJEKT, "ausgabe")


def kalendertage(von="2015-01-01", bis="2025-01-01"):
    """Jeder Kalendertag (wie Krypto, 7 Tage/Woche), 'bis' exklusiv."""
    return np.arange(np.datetime64(von), np.datetime64(bis))


def werktage(von="2015-01-01", bis="2025-01-01"):
    """Montag bis Freitag (wie Börsen, ohne Feiertage)."""
    t = kalendertage(von, bis)
    return t[np.is_busday(t)]


def monatsanfaenge(von="2010-01", anzahl=120):
    """Ein Kurs je Monat (1. Tag) – Monatsrenditen sind dann exakt die gebauten."""
    return (np.datetime64(von, "M") + np.arange(anzahl)).astype("datetime64[D]")


def preise_aus_renditen(renditen, start=100.0):
    return start * np.concatenate([[1.0], np.cumprod(1.0 + np.asarray(renditen, dtype=float))])


def zufalls_renditen(n, seed, mu=0.0003, sigma=0.01):
    return np.random.default_rng(seed).normal(mu, sigma, n)
