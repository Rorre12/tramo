"""Write data/signal.json: where no company guarantees 4G along the roads.

Usage: python scripts/build_signal.py CACHE_DIR   (after build_state.py)

Coverage: CRT, Mapa de Conectividad, second quarter of 2026. The companies declare it, nobody measured it on
the road. "Guaranteed" is where they answer for the quality of the service: outside there can still be signal.

The files weigh up to 750 MB for the whole country. They are PMTiles, made to be read in pieces: this only
downloads the squares that some road touches.
"""
import gzip
import json
import math
import struct
import sys
import threading
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import Request, urlopen

import numpy as np

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
from tramo.kilometre import Road  # noqa: E402

BASE = "https://mapascobertura.crt.gob.mx/mapas_cobertura/pmtiles_generados/"
FILES = {"telcel": "Radiomovil_Dipsa_4G_Garantizada_2do_Trimestre.pmtiles",
         "altan": "Altan_Redes_4G_Garantizada_2do_Trimestre.pmtiles",
         "att": "AT%26T_4G_Garantizada_2do_Trimestre.pmtiles"}
ZOOM = 12     # a square of about 9 km, drawn in steps of 2 m
STEP_M = 250  # one question every 250 m of road
USER_AGENT = "Mozilla/5.0 (compatible; map-builder/1.0)"


def varints(data):
    value = shift = 0
    for byte in data:
        value |= (byte & 127) << shift
        if byte & 128:
            shift += 7
        else:
            yield value
            value = shift = 0


class Tiles:
    """One PMTiles file (version 3), read in pieces and kept on disk."""

    def __init__(self, name, cache):
        self.name, self.cache, self.read = name, cache / name.replace("%26", ""), 0
        self.cache.mkdir(parents=True, exist_ok=True)
        self._door, self._locks = threading.Lock(), {}
        head = self._piece(0, 127)
        if head[:8] != b"PMTiles\x03":
            raise SystemExit(f"{name} is not a PMTiles file")
        (root, root_size, _, _, self.leaves, _, self.data, _) = struct.unpack("<8Q", head[8:72])
        self.packed, self.zooms = head[97], (head[100], head[101])
        self.root, self._dirs = self._directory(root, root_size), {}

    def _piece(self, start, size):
        with self._door:
            lock = self._locks.setdefault((start, size), threading.Lock())
        with lock:  # many squares share the same directory: it is downloaded once
            kept = self.cache / f"{start}-{size}"
            if not kept.exists():
                request = Request(BASE + self.name, headers={"User-Agent": USER_AGENT, "Range": f"bytes={start}-{start + size - 1}"})
                with urlopen(request, timeout=40) as response:
                    if response.status != 206:
                        raise SystemExit("The server no longer gives pieces of the file")
                    body = response.read(size + 1)
                if len(body) != size:
                    raise SystemExit(f"{self.name} is cut: {start}-{size}")
                self.read += size
                half = kept.with_suffix(".half")
                half.write_bytes(body)
                half.replace(kept)
            return kept.read_bytes()

    def _directory(self, start, size):
        raw = self._piece(start, size)
        numbers = varints(gzip.decompress(raw) if self.packed == 2 else raw)
        n = next(numbers)
        ids, last = [], 0
        for _ in range(n):
            last += next(numbers)
            ids.append(last)
        runs, sizes = [next(numbers) for _ in range(n)], [next(numbers) for _ in range(n)]
        offsets = []
        for i in range(n):
            value = next(numbers)
            offsets.append(value - 1 if value else offsets[-1] + sizes[i - 1])
        return list(zip(ids, runs, sizes, offsets))

    def get(self, z, x, y):
        wanted, entries = tile_id(z, x, y), self.root
        for _ in range(4):
            found = None
            for entry in entries:
                if entry[0] > wanted:
                    break
                found = entry
            if not found:
                return None
            first, run, size, offset = found
            if run == 0:
                if (offset, size) not in self._dirs:
                    self._dirs[offset, size] = self._directory(self.leaves + offset, size)
                entries = self._dirs[offset, size]
            elif wanted < first + run:
                raw = self._piece(self.data + offset, size)
                return gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw
            else:
                return None
        return None


def tile_id(z, x, y):
    """The place of a square on the Hilbert curve, counting all the smaller zooms."""
    found, n = (4 ** z - 1) // 3, 1 << z
    s = n // 2
    while s:
        rx, ry = int(x & s > 0), int(y & s > 0)
        found += s * s * ((3 * rx) ^ ry)
        if not ry:
            if rx:
                x, y = n - 1 - x, n - 1 - y
            x, y = y, x
        s //= 2
    return found


def fields(data):
    """(number, value) of each field of a protocol buffer."""
    at, end = 0, len(data)

    def number():
        nonlocal at
        value = shift = 0
        while True:
            byte = data[at]
            at += 1
            value |= (byte & 127) << shift
            if not byte & 128:
                return value
            shift += 7

    while at < end:
        key = number()
        if key & 7 == 0:
            yield key >> 3, number()
        elif key & 7 == 2:
            size = number()
            yield key >> 3, data[at:at + size]
            at += size
        else:
            at += 8 if key & 7 == 1 else 4


def polygons(tile):
    """[[ring, ...], ...] of a vector tile, from 0 to 1."""
    for number, layer in fields(tile):
        if number != 3:
            continue
        parts = list(fields(layer))
        extent = next((v for k, v in parts if k == 5), 4096)
        for shape in (v for k, v in parts if k == 2):
            shape = dict(fields(shape))
            if shape.get(3) != 3:
                continue
            rings, ring, x, y, numbers = [], [], 0, 0, varints(shape[4])
            for command in numbers:
                if command & 7 == 7:
                    rings.append(np.array(ring) / extent)
                    ring = []
                    continue
                for _ in range(command >> 3):
                    dx, dy = next(numbers), next(numbers)
                    x, y = x + (dx >> 1 ^ -(dx & 1)), y + (dy >> 1 ^ -(dy & 1))
                    ring.append((x, y))
            yield rings


def inside(rings, x, y):
    """Which points are inside a polygon with holes (even and odd crossings)."""
    odd = np.zeros(len(x), bool)
    for ring in rings:
        x1, y1 = ring.T
        x2, y2 = np.roll(x1, -1), np.roll(y1, -1)
        for a, b, c, d in zip(x1, y1, x2, y2):
            if b != d:
                odd ^= ((b > y) != (d > y)) & (x < (c - a) * (y - b) / (d - b) + a)
    return odd


def main():
    cache = Path(sys.argv[1])
    sections = json.loads((ROOT / "data" / "state.json").read_text(encoding="utf-8"))["sections"]
    squares, counts = defaultdict(list), {}
    for key, s in sections.items():
        road, n = Road(s["line"], s["metres"], s["posts"]), max(1, round(s["metres"] / STEP_M))
        counts[key] = n
        for i in range(n):
            lon, lat = road.point_at(s["metres"] * (i + .5) / n)
            x, y = (lon + 180) / 360 * 2 ** ZOOM, (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * 2 ** ZOOM
            squares[int(x), int(y)].append((key, i, x % 1, y % 1))
    print(sum(counts.values()), "points in", len(squares), "squares")

    gaps = defaultdict(dict)
    for company, name in FILES.items():
        tiles, covered = Tiles(name, cache), {key: np.zeros(n, bool) for key, n in counts.items()}
        if not tiles.zooms[0] <= ZOOM <= tiles.zooms[1]:
            raise SystemExit(f"{name} has no zoom {ZOOM}")

        def ask(square):
            points = squares[square]
            tile, x, y = tiles.get(ZOOM, *square), *np.array([p[2:] for p in points]).T
            hit = np.zeros(len(points), bool)
            for rings in polygons(tile) if tile else ():
                hit |= inside(rings, x, y)
            return [(key, i) for (key, i, *_), yes in zip(points, hit) if yes]

        with ThreadPoolExecutor(6) as pool:
            for found in pool.map(ask, squares):
                for key, i in found:
                    covered[key][i] = True
        for key, yes in covered.items():
            edges = np.flatnonzero(np.diff(np.concatenate([[False], ~yes, [False]]).astype(int)))
            metres = sections[key]["metres"]
            gaps[key][company] = [[round(metres * a / len(yes)), round(metres * b / len(yes))] for a, b in edges.reshape(-1, 2).tolist()]
        total = sum(sections[k]["metres"] * v.mean() for k, v in covered.items()) / sum(sections[k]["metres"] for k in covered)
        print(f"{company}: 4G guaranteed on {total:.0%} of the roads, {tiles.read / 1e6:.1f} MB read")
    lines = ",\n".join(f"{json.dumps(k)}: {json.dumps(v, separators=(',', ':'))}" for k, v in gaps.items())
    out = ROOT / "data" / "signal.json"
    out.write_text('{"credit": "CRT, Mapa de Conectividad, 2.º trimestre de 2026",\n"sections": {\n' + lines + "\n}}\n", encoding="utf-8")
    print(out, out.stat().st_size)


if __name__ == "__main__":
    main()
