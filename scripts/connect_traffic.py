"""Keep the free key with which Tramo asks TomTom whether the cars move again where a road was closed.

Whoever has the key copies it and runs this (CONECTAR-TRANSITO.bat). It is never shown: it goes from the clipboard to
.env and to Railway, and the clipboard is emptied. First it asks for some points of the roads of Chiapas, because
TomTom only knows the roads where its cars and phones go by, and says how many of them it knows.
"""
import re
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError

ROOT = Path(__file__).parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

from connect_instagram import Refused, clipboard, keep, send  # noqa: E402

from tramo import traffic  # noqa: E402
from tramo.trips import Trips  # noqa: E402

KEY = re.compile(r"[A-Za-z0-9]{24,64}")
POINTS = 24
KINDS = {"stopped": "detenido", "slow": "lento", "moves": "se mueve", None: "sin datos"}


def points(trips):
    """The middle of the longest parts of the roads with kilometres: [(road, km, point)]"""
    parts = {(road["name"], *(round(km) for km in part["kms"])): (part["id"], sum(part["kms"]) / 2)
             for road in trips.roads_for_notices() for part in road["parts"] if part["kms"]}
    longest = sorted(parts, key=lambda part: part[1] - part[2])[:POINTS]
    return [(name, round(parts[name, a, b][1]), trips.place(*parts[name, a, b])["point"]) for name, a, b in longest]


def test(key, some, ask=traffic.ask):
    """[(road, km, what it says)]. A key that TomTom does not accept stops at the first point."""
    if not KEY.fullmatch(key):
        raise Refused("Lo que está copiado no es una llave de TomTom. Cópiala otra vez, completa, y vuelve a abrir este archivo.")
    def one(place):
        road, km, point = place
        try:
            return road, km, traffic.parse(ask(key, *point), point)
        except HTTPError as error:
            if error.code in (401, 403):
                raise Refused("TomTom no aceptó la llave. Si la acabas de crear, espera unos minutos y vuelve a intentar.") from None
            return road, km, None  # there is no road of its own near that point
    first = one(some[0])
    with ThreadPoolExecutor(4) as pool:
        return [first, *pool.map(one, some[1:])]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    key = clipboard()
    try:
        found = test(key, points(Trips()))
    except Refused as reason:
        raise SystemExit(f"\n{reason}\n")
    except OSError as error:
        raise SystemExit(f"\nNo pude hablar con TomTom: {error}\n")
    print("\nLa llave funciona. Esto dice TomTom ahora mismo:\n")
    for road, km, kind in found:
        print(f"  {KINDS[kind]:<10} {road}, km {km}")
    known = len(found) - Counter(kind for *_, kind in found)[None]
    print(f"\nTiene datos en {known} de {len(found)} puntos.")
    if not known:
        raise SystemExit("Sin datos en Chiapas no sirve: no la guardé.\n")
    values = {"TOMTOM_KEY": key}
    keep(values)
    print("Quedó guardada en esta computadora" + (" y en Railway." if send(values) else ", pero NO en Railway: avísale a Claude."))
    clipboard("")
    print("Ya la borré del portapapeles.\n")


if __name__ == "__main__":
    main()
