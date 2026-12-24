"""Write data/rivers.json: some large rivers that the roads cross, and how much water is a lot for each one.

Usage: python scripts/build_rivers.py [--roads]   (after build_state.py; it takes about ten minutes)
With --roads the flows stay as they were and only the roads that cross each river are found again.

Flow: GloFAS, Copernicus Emergency Management Service, through https://open-meteo.com/en/docs/flood-api
(CC BY 4.0, free for non-commercial use). It is a model with cells of 5 km, not a gauge in the river.

The crossings were chosen by hand from OpenStreetMap, and each one was given the cell where the model has that
river, which is not always the one under the bridge. Left out on purpose:
- The Grijalva, because the dams decide its water and the model does not know what they will do.
- Small rivers. In December 2026 the one of Pichucalco flooded 130 homes and here the model saw a normal day.
"""
import json
import sys
import time
from pathlib import Path
from urllib.request import Request, urlopen

import numpy as np

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
from tramo.kilometre import Road  # noqa: E402

OUT = ROOT / "data" / "rivers.json"
RIVERS = [  # name, where the road crosses it, cell of the model
    ("Santo Domingo", (-92.996, 16.6318), (16.525, -93.025)),
    ("La Venta", (-93.6213, 16.5873), (16.675, -93.625)),
    ("La Venta", (-93.6829, 16.5062), (16.575, -93.675)),
    ("Selegua", (-91.9673, 15.8492), (15.825, -91.975)),
    ("Huixtla", (-92.4502, 15.1501), (15.175, -92.475)),
    ("Coatán", (-92.2738, 14.9093), (14.975, -92.225)),
    ("Cahoacán", (-92.2395, 14.8938), (14.875, -92.225)),
    ("Cuilco", (-92.1543, 15.645), (15.625, -92.175)),
    ("Cuilco", (-92.1127, 15.4359), (15.425, -92.125)),
    ("Tulijá", (-92.1058, 17.2151), (17.225, -92.125)),
    ("Suchiapa", (-93.0846, 16.6107), (16.625, -93.075)),
    ("Ixcán", (-91.0707, 16.0752), (16.075, -91.075)),
    ("Puxcatán", (-92.6211, 17.7339), (17.725, -92.625)),
]
API = "https://flood-api.open-meteo.com/v1/flood?latitude={}&longitude={}&daily=river_discharge&start_date=2012-01-01&end_date=2021-12-31"
A_LOT = 95         # more water than on 95 of every 100 days
SMALLEST = 10      # m3/s on a normal day: below, a cell of 5 km does not know the river
TOUCH_M = 20       # further than this, the road only passes near the bridge
PAUSE = 40         # seconds: ten years of one river are many of the calls that the service gives each minute


def write(found):
    lines = ",\n".join(json.dumps(river, ensure_ascii=False) for river in found)
    OUT.write_text('{"credit": "GloFAS, Copernicus, con datos de Open-Meteo",\n"rivers": [\n' + lines + "\n]}\n", encoding="utf-8")


def crossing(roads, lon, lat):
    """{section: metre} of the roads that go over a river at a point."""
    near = {key: road.nearest(lon, lat) for key, road in roads.items()}
    return {key: round(metre) for key, (metre, away) in near.items() if away < TOUCH_M}


def main(only_roads=False):
    sections = json.loads((ROOT / "data" / "state.json").read_text(encoding="utf-8"))["sections"]
    roads = {key: Road(s["line"], s["metres"], s["posts"]) for key, s in sections.items()}
    if only_roads:
        rivers = [{**river, "sections": crossing(roads, *river["point"])} for river in json.loads(OUT.read_text(encoding="utf-8"))["rivers"]]
        print(f"{len(rivers)} rivers over {sum(len(river['sections']) for river in rivers)} sections")
        return write([river for river in rivers if river["sections"]])
    found = []
    for i, (name, (lon, lat), cell) in enumerate(RIVERS):
        if i:
            time.sleep(PAUSE)
        with urlopen(Request(API.format(*cell), headers={"User-Agent": "tramo-builder/1.0"}), timeout=60) as response:
            answer = json.load(response)
        flows = np.array([f for f in answer["daily"]["river_discharge"] if f is not None])
        normal, much = np.median(flows), np.percentile(flows, A_LOT)
        crossed = crossing(roads, lon, lat)
        keep = normal >= SMALLEST and crossed
        print(f"{name} {cell} -> {answer['latitude']:.3f},{answer['longitude']:.3f}: {len(flows)} days, normal {normal:.1f}, "
              f"a lot {much:.1f} m3/s, {len(crossed)} sections{'' if keep else ', LEFT OUT'}", flush=True)
        if keep:
            found.append({"name": name, "point": [lon, lat], "cell": cell, "normal": round(float(normal), 1), "much": round(float(much), 1), "sections": crossed})
    write(found)


if __name__ == "__main__":
    main("--roads" in sys.argv[1:])
