"""Add altitude and flood points to the sections of data/state.json.

Usage: python scripts/add_state_context.py CACHE_DIR   (after build_state.py)

Altitude: Terrain Tiles on AWS, https://registry.opendata.aws/terrain-tiles/
(for Mexico they come from INEGI's Continental relief). Flood points: Atlas
Nacional de Riesgos, CENAPRED, 2018.
"""
import io
import json
import math
import sys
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


def download(url):
    with urlopen(Request(url, headers={"User-Agent": USER_AGENT}), timeout=60) as response:
        return response.read()


def pixels(lon, lat):
    size = 256 * 2 ** ZOOM
    return (lon + 180) / 360 * size, (1 - np.arcsinh(np.tan(np.radians(lat))) / math.pi) / 2 * size


def altitudes(lon, lat, cache):
    x, y = pixels(lon, lat)
    tiles = sorted(set(zip((x // 256).astype(int).tolist(), (y // 256).astype(int).tolist())))

    def tile(t):
        path = cache / f"{ZOOM}-{t[0]}-{t[1]}.png"
        if not path.exists():
            path.write_bytes(download(DEM.format(ZOOM, *t)))
        return np.asarray(Image.open(io.BytesIO(path.read_bytes())).convert("RGB"), dtype=float)

    with ThreadPoolExecutor(8) as pool:
        images = dict(zip(tiles, pool.map(tile, tiles)))
    print(f"{len(tiles)} relief tiles")
    rgb = np.array([images[int(a // 256), int(b // 256)][int(b % 256), int(a % 256)] for a, b in zip(x, y)])
    return rgb @ [256, 1, 1 / 256] - 32768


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
    data["credits"] = {"roads": "INEGI, Red Nacional de Caminos 2026", "people": "INEGI, Censo de Población y Vivienda 2020",
                       "relief": "Terrain Tiles (INEGI, Continental relief)", "floods": "Atlas Nacional de Riesgos, CENAPRED, 2018",
                       "regions": "CEIEG Chiapas, 2025"}
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{len(floods)} flood points, {sum(bool(s['floods']) for s in sections)} sections near one, "
          f"altitude from {z.min():.0f} to {z.max():.0f} m, {OUT.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
