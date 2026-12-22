"""Add towns, travel times, altitude and flood points to data/trips.json.

Usage: python scripts/add_context.py RNC.gpkg   (after build_trips.py)

Altitude: Terrain Tiles on AWS, https://registry.opendata.aws/terrain-tiles/
(for Mexico they come from INEGI's Continental relief). Flood points: Atlas
Nacional de Riesgos, CENAPRED, 2018.
"""
import io
import json
import math
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import Request, urlopen

from PIL import Image
from shapely import STRtree
from shapely.geometry import LineString, Point
from shapely.ops import transform

from build_trips import load_graph
from extract_road import geometry, in_bbox, to_deg, to_m

TRIPS = Path(__file__).parent.parent / "data" / "trips.json"
USER_AGENT = "Tramo/0.2 (+https://github.com/Rorre12/tramo)"
DEM = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{}/{}/{}.png"
ZOOM = 11                # about 70 m per pixel here
PROFILE_POINTS = 160
SMOOTH_KM = 0.8          # the grid sees the slope beside the road, not only the road
FLOODS = ("https://rmgir.proyectomesoamerica.org/server/rest/services/ANR/"
          "Fenomenos_Hidrometeorologicos/MapServer/49/query?where=ESTADO%3D%27Chiapas%27"
          "&outFields=CUERPO_AGU,LOCALIDAD&returnGeometry=true&outSR=4326&f=json")
FLOOD_DISTANCE_M = 2000
TOWN_DISTANCE_M = 5000

# Town in the RNC -> (name on screen, municipality in the SMN forecast)
STOPS = {
    "san-cristobal": {"Chiapa de Corzo": 0, "Navenchauc": ("Navenchauc", "Zinacantán"),
                      "San Cristóbal de las Casas": ("San Cristóbal", "San Cristóbal de las Casas")},
    "cintalapa": {"Berriozábal": 0, "Ocozocoautla de Espinosa": ("Ocozocoautla", "Ocozocoautla de Espinosa"),
                  "Jiquipilas": 0, "Cintalapa de Figueroa": ("Cintalapa", "Cintalapa")},
    "villaflores": {"Suchiapa": 0, "Jesús María Garza": ("Jesús María Garza", "Villaflores"), "Villaflores": 0},
    "pichucalco": {"Chiapa de Corzo": 0, "Ixtapa": 0, "Soyaló": 0, "Bochil": 0, "Jitotol": 0,
                   "Pueblo Nuevo Solistahuacán": ("Pueblo Nuevo", "Pueblo Nuevo Solistahuacán"),
                   "Rincón Chamula": ("Rincón Chamula", "Rincón Chamula San Pedro"), "Rayón": 0,
                   "Tapilula": 0, "Ixhuatán": 0, "Solosuchiapa": 0, "Ixtacomitán": 0, "Pichucalco": 0},
}


def download(url):
    with urlopen(Request(url, headers={"User-Agent": USER_AGENT}), timeout=60) as response:
        return response.read()


def pixel(lon, lat):
    size = 256 * 2 ** ZOOM
    y = math.asinh(math.tan(math.radians(lat)))
    return (lon + 180) / 360 * size, (1 - y / math.pi) / 2 * size


class Relief:
    def __init__(self, points):
        tiles = {(int(x // 256), int(y // 256)) for x, y in (pixel(*p) for p in points)}
        with ThreadPoolExecutor(8) as pool:
            images = pool.map(lambda t: Image.open(io.BytesIO(download(DEM.format(ZOOM, *t)))).convert("RGB"), tiles)
            self.tiles = dict(zip(tiles, images))

    def altitude(self, lon, lat):
        x, y = pixel(lon, lat)
        r, g, b = self.tiles[int(x // 256), int(y // 256)].getpixel((int(x % 256), int(y % 256)))
        return r * 256 + g + b / 256 - 32768


def minutes_of(line, edges, tree):
    """Time to cover a line at the speeds of the RNC segments that lie on it."""
    on_it = tree.query(line.buffer(15), predicate="contains")
    metres = sum(edges[i][0].length for i in on_it)
    hours = sum(edges[i][1] for i in on_it)
    if metres < 0.5 * line.length:
        raise SystemExit(f"only {metres:.0f} of {line.length:.0f} m have a speed")
    return line.length * hours / metres * 60


def main():
    data = json.loads(TRIPS.read_text(encoding="utf-8"))
    graph, _ = load_graph(sys.argv[1])
    edges = [(line, hours) for ways in graph.values() for _, hours, line in ways]
    tree = STRtree([line for line, _ in edges])
    db = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
    towns = {}
    for blob, name in in_bbox(db, "localidad", "t.geom, t.NOMBRE", (-94, 16.1, -92.5, 17.7)):
        towns.setdefault(name, []).append(transform(to_m, geometry(blob)).centroid)
    floods = [(f["attributes"], Point(to_m(f["geometry"]["x"], f["geometry"]["y"])))
              for f in json.loads(download(FLOODS))["features"]]

    lines = {t["id"]: LineString([to_m(*p) for s in t["sections"] for p in s["line"]]) for t in data["trips"]}
    samples = {slug: [line.interpolate(i / 1500, normalized=True).coords[0] for i in range(1501)]
               for slug, line in lines.items()}
    relief = Relief([to_deg(*p) for points in samples.values() for p in points])

    for trip in data["trips"]:
        line, slug = lines[trip["id"]], trip["id"]
        for section in trip["sections"]:
            section["minutes"] = round(minutes_of(
                LineString([to_m(*p) for p in section["line"]]), edges, tree), 1)
        trip["minutes"] = round(sum(s["minutes"] for s in trip["sections"]))

        def minute(km):
            passed = 0
            for section in trip["sections"]:
                if km <= section["km"]:
                    return passed + section["minutes"] * km / section["km"]
                km, passed = km - section["km"], passed + section["minutes"]
            return passed

        def on_trip(point):
            km = line.project(point) / 1000
            lon, lat = to_deg(*line.interpolate(km * 1000).coords[0])
            return {"km": round(km, 1), "lon": round(lon, 5), "lat": round(lat, 5)}

        stops = [{"name": "Tuxtla", "municipality": "Tuxtla Gutiérrez", "minutes": 0, **on_trip(Point(line.coords[0]))}]
        for town, shown in STOPS[slug].items():
            distance, point = min(((line.distance(p), p) for name, found in towns.items()
                                   if name.startswith(town) for p in found), key=lambda f: f[0])
            if distance > TOWN_DISTANCE_M:
                raise SystemExit(f"{town} is {distance:.0f} m away from the road")
            place = on_trip(point)
            name, municipality = shown or (town, town)
            stops.append({"name": name, "municipality": municipality, "minutes": round(minute(place["km"])), **place})
        trip["stops"] = sorted(stops, key=lambda s: s["km"])
        trip["municipalities"] = list(dict.fromkeys(s["municipality"] for s in trip["stops"]))

        heights = [relief.altitude(*to_deg(*p)) for p in samples[slug]]
        half = max(1, round(SMOOTH_KM / (line.length / 1000) * 1500 / 2))
        smooth = [sum(w) / len(w) for w in (heights[max(0, i - half):i + half + 1] for i in range(1501))]
        trip["profile"] = [[round(line.length / 1000 * i / PROFILE_POINTS, 1), round(smooth[round(i * 1500 / PROFILE_POINTS)])]
                           for i in range(PROFILE_POINTS + 1)]
        trip["floods"] = sorted(({"name": a["LOCALIDAD"], "water": a["CUERPO_AGU"], **on_trip(p)}
                                 for a, p in floods if line.distance(p) <= FLOOD_DISTANCE_M), key=lambda f: f["km"])
        tops = [m for _, m in trip["profile"]]
        print(f"{trip['name']}: {trip['minutes']} min, {tops[0]} m to {tops[-1]} m, highest {max(tops)} m")
        print("  ", ", ".join(f"{s['name']} {s['km']}" for s in trip["stops"]))
        print("   floods:", ", ".join(f"{f['name']} ({f['water']}) km {f['km']}" for f in trip["floods"]))
    data["credits"] = {"roads": "INEGI, Red Nacional de Caminos 2026", "relief": "Terrain Tiles (INEGI, Continental relief)",
                       "floods": "Atlas Nacional de Riesgos, CENAPRED, 2018"}
    TRIPS.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


if __name__ == "__main__":
    main()
