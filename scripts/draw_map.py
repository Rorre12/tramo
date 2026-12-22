"""Draws web/relief.webp: the relief of Chiapas that the live map shows under everything else.

It is one small picture instead of dozens of tiles, so the map opens at once and with our own colours.
Altitudes: Terrain Tiles (in Mexico, INEGI). Water: OpenStreetMap, through OpenFreeMap.

    python scripts/draw_map.py C:/dev/descargas/relieve
"""
import argparse
import gzip
import io
import json
import math
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage

from add_state_context import DEM, download

HERE = Path(__file__).resolve().parent.parent
ZOOM, TILE = 9, 256
WEST, NORTH, TILES = 121, 229, 7      # the tiles around Chiapas
SIZE, WORLD = TILES * TILE, TILE * 2 ** ZOOM
METRES = 40075016 * math.cos(math.radians(16.4)) / WORLD   # in a pixel
FINE = 3                              # water and limits are drawn larger and then reduced
WATER = "https://tiles.openfreemap.org/planet"

LAND = [(0, "#dcebd2"), (150, "#cfe4ca"), (600, "#b9d8bc"), (1100, "#9cc8ab"), (1700, "#7db398"), (2300, "#639d86"),
        (3200, "#4d8574"), (4000, "#3f7466")]
SEA = [(0, "#a9d3cf"), (300, "#8fc3c4"), (2000, "#7ab3b8")]
LAKE, PAPER, SHADOW, LIGHT = "#8cc4c6", "#e6eeea", "#1d5a56", "#fffdf0"


def cached(cache, name, url):
    path = cache / name
    if not path.exists():
        path.write_bytes(download(url))
    return path.read_bytes()


def every_tile(read):
    spots = [(i, j) for i in range(TILES) for j in range(TILES)]
    with ThreadPoolExecutor(8) as pool:
        return zip(spots, pool.map(lambda s: read(WEST + s[0], NORTH + s[1]), spots))


def altitudes(cache):
    z = np.zeros((SIZE, SIZE))
    for (i, j), data in every_tile(lambda x, y: cached(cache, f"{ZOOM}-{x}-{y}.png", DEM.format(ZOOM, x, y))):
        rgb = np.asarray(Image.open(io.BytesIO(data)).convert("RGB"), dtype=float)
        z[j * TILE:(j + 1) * TILE, i * TILE:(i + 1) * TILE] = rgb @ [256, 1, 1 / 256] - 32768
    return z


# The little that is needed of a vector tile: https://github.com/mapbox/vector-tile-spec

def fields(data):
    """(number, value) of every field of a protobuf message."""
    at = 0

    def varint():
        nonlocal at
        value = shift = 0
        while True:
            byte = data[at]
            at += 1
            value |= (byte & 127) << shift
            shift += 7
            if byte < 128:
                return value
    while at < len(data):
        key = varint()
        if key & 7 == 0:
            yield key >> 3, varint()
        else:
            size = {1: 8, 5: 4}.get(key & 7) or varint()
            yield key >> 3, data[at:at + size]
            at += size


def packed(data):
    value = shift = 0
    for byte in data:
        value |= (byte & 127) << shift
        shift += 7
        if byte < 128:
            yield value
            value = shift = 0


def paths(commands):
    """The rings or lines of a geometry, in the units of the tile."""
    commands, x, y, line = list(packed(commands)), 0, 0, []
    at = 0
    while at < len(commands):
        kind, count = commands[at] & 7, commands[at] >> 3
        at += 1
        if kind == 7:
            continue
        for _ in range(count):
            dx, dy = ((v >> 1) ^ -(v & 1) for v in commands[at:at + 2])
            x, y, at = x + dx, y + dy, at + 2
            if kind == 1:
                if line:
                    yield line
                line = []
            line.append((x, y))
    if line:
        yield line


def shapes(tile, layer, classes=None):
    """[(type, [paths]), ...] of a layer. type: 2 is a line and 3 is an area."""
    for number, data in fields(gzip.decompress(tile) if tile[:2] == b"\x1f\x8b" else tile):
        if number != 3:
            continue
        rows = list(fields(data))
        if next(v for n, v in rows if n == 1) != layer.encode():
            continue
        keys = [v.decode() for n, v in rows if n == 3]
        values = [next((v.decode() for n, v in fields(v) if n == 1), None) for n, v in rows if n == 4]
        extent = next((v for n, v in rows if n == 5), 4096)
        for feature in (dict(fields(v)) for n, v in rows if n == 2):
            tags = list(packed(feature.get(2, b"")))
            named = {keys[k]: values[v] for k, v in zip(tags[::2], tags[1::2])}
            if not classes or named.get("class") in classes:
                yield feature.get(3), [[(x / extent, y / extent) for x, y in p] for p in paths(feature[4])]


def water(cache):
    """Lakes and rivers, from 0 to 1 in every pixel."""
    big = SIZE * FINE
    lakes, rivers = Image.new("L", (big, big)), Image.new("L", (big, big))
    source = json.loads(cached(cache, "openfreemap.json", WATER))["tiles"][0]
    pens = ImageDraw.Draw(lakes), ImageDraw.Draw(rivers)
    for (i, j), tile in every_tile(lambda x, y: cached(cache, f"water-{ZOOM}-{x}-{y}.pbf", source.format(z=ZOOM, x=x, y=y))):
        def place(path):
            return [((i + x) * TILE * FINE, (j + y) * TILE * FINE) for x, y in path]
        for _, rings in shapes(tile, "water"):
            for ring in rings:
                turn = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:] + ring[:1]))
                pens[0].polygon(place(ring), fill=255 if turn > 0 else 0)   # the holes turn the other way
        for _, lines in shapes(tile, "waterway", ("river",)):
            for line in lines:
                pens[1].line(place(line), fill=255, width=4, joint="curve")
    return [np.asarray(image.resize((SIZE, SIZE), Image.LANCZOS), dtype=float) / 255 for image in (lakes, rivers)]


def state():
    """1 inside Chiapas and 0 outside."""
    image = Image.new("L", (SIZE * FINE, SIZE * FINE))
    pen = ImageDraw.Draw(image)
    for area in json.loads((HERE / "data" / "municipalities.json").read_text("utf-8"))["areas"]:
        for ring in area["rings"]:
            pen.polygon([(((lon + 180) / 360 * WORLD - WEST * TILE) * FINE,
                          ((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * WORLD - NORTH * TILE) * FINE)
                         for lon, lat in ring], fill=255)
    image = image.filter(ImageFilter.MaxFilter(7))   # the simplified limits leave slits between them
    return np.asarray(image.resize((SIZE, SIZE), Image.LANCZOS), dtype=float) / 255


def colour(text):
    return np.array([int(text[i:i + 2], 16) for i in (1, 3, 5)], dtype=float) / 255


def ramp(values, stops):
    tones = np.array([colour(c) ** 2.2 for _, c in stops])
    return np.stack([np.interp(values, [s for s, _ in stops], tones[:, i]) for i in range(3)], -1) ** (1 / 2.2)


def lit(z, azimuth, height, times):
    down, right = np.gradient(z * times / METRES)
    a, h = math.radians(azimuth), math.radians(height)
    return ((-right * math.sin(a) + down * math.cos(a)) * math.cos(h) + math.sin(h)) / np.sqrt(right ** 2 + down ** 2 + 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path, help="folder where the downloads are kept")
    cache = parser.parse_args().cache
    z = altitudes(cache)
    lakes, rivers = water(cache)
    inside = state()

    def soften(values, sigma):
        return ndimage.gaussian_filter(values, sigma)

    fine = soften(z, 1.1)
    light = .55 * lit(fine, 315, 45, 2.2) + .25 * lit(fine, 270, 40, 2.2) + .2 * lit(soften(z, 7), 330, 40, 4)
    light = np.clip((light - np.median(light)) / .22, -1.6, 1.6) / 1.6
    dark, bright = .5 * np.clip(-light, 0, 1)[..., None], .42 * np.clip(light, 0, 1)[..., None]
    picture = ramp(soften(z, 2), LAND)
    picture = (picture * (1 - dark) + colour(SHADOW) * dark) * (1 - bright) + colour(LIGHT) * bright

    deep = np.clip(soften((z < 0).astype(float), 3) * 1.4 - .2, 0, 1)[..., None]
    wet = colour(LAKE) * (1 - deep) + ramp(np.clip(-z, 0, 2000), SEA) * deep
    much = np.clip(np.maximum(lakes, rivers * .8), 0, 1)[..., None]
    picture = picture * (1 - much) + wet * much

    # The neighbours fade into the paper, and so does the border of the picture
    around = .8 - .13 * soften(inside, 9)[..., None]
    outside = picture * (1 - around) + colour(PAPER) * around
    outside *= 1 - .13 * soften(inside, 5)[..., None]
    picture = picture * inside[..., None] + outside * (1 - inside[..., None])
    x = np.linspace(0, 1, SIZE)
    edge = np.clip(np.minimum(x, 1 - x) / .09, 0, 1)
    edge = edge * edge * (3 - 2 * edge)
    edge = np.minimum(edge[:, None], edge[None, :])[..., None]
    picture = picture * edge + colour(PAPER) * (1 - edge)

    path = HERE / "web" / "relief.webp"
    Image.fromarray((np.clip(picture, 0, 1) * 255 + .5).astype("uint8")).save(path, quality=84, method=6)
    corners = [[(WEST + i) / 2 ** ZOOM * 360 - 180, math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (NORTH + j) / 2 ** ZOOM))))]
               for i, j in ((0, 0), (TILES, 0), (TILES, TILES), (0, TILES))]
    print(f"{path.name}: {path.stat().st_size // 1024} KB. Corners: {[[round(v, 5) for v in c] for c in corners]}")


if __name__ == "__main__":
    main()
