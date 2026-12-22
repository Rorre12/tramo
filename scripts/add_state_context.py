"""Add altitude, flood points and municipalities to data/state.json.

Usage: python scripts/add_state_context.py CACHE_DIR   (after build_state.py)

Also writes data/heights.json, a coarse grid with the highest point of every
square kilometre, to know which mountains stand beside a road, and
data/municipalities.json, their simplified limits.

Altitude: Terrain Tiles on AWS, https://registry.opendata.aws/terrain-tiles/
(for Mexico they come from INEGI's Continental relief). Flood points: Atlas
Nacional de Riesgos, CENAPRED, 2018. Municipalities: INEGI, Marco
Geoestadístico, December 2025.
"""
import base64
import io
import json
import math
import sys
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import Request, urlopen

import numpy as np
import shapely
from PIL import Image

from build_state import OUT, to_m

USER_AGENT = "Tramo/0.4 (+https://github.com/Rorre12/tramo)"
DEM = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{}/{}/{}.png"
ZOOM = 11        # about 70 m per pixel here
STEP_M = 250     # one altitude every 250 m of road
FLOODS = ("https://rmgir.proyectomesoamerica.org/server/rest/services/ANR/"
          "Fenomenos_Hidrometeorologicos/MapServer/49/query?where=ESTADO%3D%27Chiapas%27"
          "&outFields=CUERPO_AGU,LOCALIDAD&returnGeometry=true&outSR=4326&f=json")
FLOOD_DISTANCE_M = 2000
LIMITS = "https://gaia.inegi.org.mx/wscatgeo/v2/geo/mgem/07"
LIMITS_OFF = .008   # degrees, about 850 m: enough for a map of the state
GRID_ZOOM = 9       # about 290 m per pixel here
GRID = .01          # degrees, about 1 km
GRID_AROUND = .35   # degrees around the roads
GRID_UNIT = 16      # metres of altitude per step, so that each one fits in a byte


def download(url):
    with urlopen(Request(url, headers={"User-Agent": USER_AGENT}), timeout=60) as response:
        return response.read()


def pixels(lon, lat, zoom=ZOOM):
    size = 256 * 2 ** zoom
    return (lon + 180) / 360 * size, (1 - np.arcsinh(np.tan(np.radians(lat))) / math.pi) / 2 * size


def altitudes(lon, lat, cache, zoom=ZOOM):
    x, y = pixels(lon, lat, zoom)
    tiles = sorted(set(zip((x // 256).astype(int).tolist(), (y // 256).astype(int).tolist())))

    def tile(t):
        path = cache / f"{zoom}-{t[0]}-{t[1]}.png"
        if not path.exists():
            path.write_bytes(download(DEM.format(zoom, *t)))
        return np.asarray(Image.open(io.BytesIO(path.read_bytes())).convert("RGB"), dtype=float)

    with ThreadPoolExecutor(8) as pool:
        images = dict(zip(tiles, pool.map(tile, tiles)))
    print(f"{len(tiles)} relief tiles")
    rgb = np.array([images[int(a // 256), int(b // 256)][int(b % 256), int(a % 256)] for a, b in zip(x, y)])
    return rgb @ [256, 1, 1 / 256] - 32768


def heights(sections, cache):
    """The highest point of every square kilometre around the roads."""
    points = np.array([p for s in sections for p in s["line"]])
    west, south = np.floor((points.min(0) - GRID_AROUND) / GRID) * GRID
    wide, tall = np.ceil((points.max(0) + GRID_AROUND - [west, south]) / GRID).astype(int)
    inside = (np.arange(4) + .5) / 4 * GRID
    lon = west + (np.arange(wide)[:, None] * GRID + inside).ravel()
    lat = south + (np.arange(tall)[:, None] * GRID + inside).ravel()
    z = altitudes(np.tile(lon, len(lat)), np.repeat(lat, len(lon)), cache, GRID_ZOOM)
    top = z.reshape(tall, 4, wide, 4).max((1, 3))
    cells = np.clip(np.round(top / GRID_UNIT), 0, 255).astype(np.uint8)
    OUT.with_name("heights.json").write_text(json.dumps({
        "west": round(float(west), 2), "south": round(float(south), 2), "step": GRID, "wide": int(wide), "tall": int(tall),
        "metres": GRID_UNIT, "cells": base64.b64encode(zlib.compress(cells.tobytes(), 9)).decode()}), encoding="utf-8")
    return cells


def municipalities(cache):
    """Limits shared by two municipalities stay shared: no gaps between them on the map."""
    path = cache / "municipalities.json"
    if not path.exists():
        path.write_bytes(download(LIMITS))
    found = json.loads(path.read_text(encoding="utf-8"))["features"]
    shapes = shapely.coverage_simplify([shapely.make_valid(shapely.geometry.shape(f["geometry"])) for f in found], LIMITS_OFF)
    areas = []
    for f, area in zip(found, shapes):
        parts = [p for p in shapely.get_parts(area) if p.geom_type == "Polygon"]
        big = [p for p in parts if p.area > area.area / 50]
        areas.append({"id": f["properties"]["cvegeo"], "name": f["properties"]["nomgeo"],
                      "rings": [np.round(shapely.get_coordinates(p.exterior), 3).tolist() for p in big]})
    OUT.with_name("municipalities.json").write_text(json.dumps(
        {"areas": areas}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return {f["properties"]["cvegeo"]: int(f["properties"]["pob_total"]) for f in found}


def main():
    cache = Path(sys.argv[1])
    cache.mkdir(exist_ok=True)
    data = json.loads(OUT.read_text(encoding="utf-8"))
    sections = list(data["sections"].values())
    lines = [shapely.LineString(np.column_stack(to_m(*np.array(s["line"]).T))) for s in sections]

    where, count = [], []
    for s, line in zip(sections, lines):  # both ends are always sampled
        n = max(2, round(s["metres"] / STEP_M) + 1)
        where.append(shapely.get_coordinates(shapely.line_interpolate_point(
            shapely.LineString(s["line"]), np.linspace(0, 1, n), normalized=True)))
        count.append(n)
    z = altitudes(*np.concatenate(where).T, cache)
    for s, part in zip(sections, np.split(z, np.cumsum(count)[:-1])):
        s["z"] = np.round(part).astype(int).tolist()

    floods = [(f["attributes"], shapely.Point(to_m(f["geometry"]["x"], f["geometry"]["y"])))
              for f in json.loads(download(FLOODS))["features"]]
    for s, line in zip(sections, lines):
        s["floods"] = sorted(({"name": a["LOCALIDAD"], "water": a["CUERPO_AGU"], "m": round(line.project(p))}
                              for a, p in floods if line.distance(p) <= FLOOD_DISTANCE_M), key=lambda f: f["m"])
    people = municipalities(cache)
    for p in data["places"]:
        p["people"] = people[p["forecast"]]
    grid = heights(sections, cache)
    data["credits"] = {"roads": "INEGI, Red Nacional de Caminos 2026", "people": "INEGI, Censo de Población y Vivienda 2020",
                       "relief": "Terrain Tiles (INEGI, Continental relief)", "floods": "Atlas Nacional de Riesgos, CENAPRED, 2018",
                       "regions": "CEIEG Chiapas, 2025", "municipalities": "INEGI, Marco Geoestadístico, diciembre de 2025"}
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{len(floods)} flood points, {sum(bool(s['floods']) for s in sections)} sections near one, "
          f"altitude from {z.min():.0f} to {z.max():.0f} m, {OUT.stat().st_size / 1e6:.1f} MB; "
          f"{len(people)} municipalities, {grid.shape[1]} x {grid.shape[0]} km of heights")


if __name__ == "__main__":
    main()
