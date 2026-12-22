"""Join the roads in data/ into the four trips a student makes from Tuxtla.

Usage: python scripts/build_trips.py RNC.gpkg

A trip is a list of sections. Some are a stretch of a road with kilometre posts;
the others ("links") are the streets and roads that connect them, where a notice
can only be placed on the whole section. Writes data/trips.json.
"""
import heapq
import json
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

from shapely.geometry import LineString, Point
from shapely.ops import substring, transform

from extract_road import as_line, geometry, in_bbox, to_deg, to_m

DATA = Path(__file__).parent.parent / "data"
BBOX = (-93.95, 16.15, -92.55, 17.6)
DEFAULT_SPEED = 20  # km/h, where the RNC has no speed
SIMPLIFY_M = 6      # invisible at the zoom levels of the map

TUXTLA = (-93.1162, 16.7536)
TOWNS = {
    "san-cristobal": (-92.6380, 16.7388), "cintalapa": (-93.7210, 16.6986),
    "villaflores": (-93.2688, 16.2367), "pichucalco": (-93.1169, 17.5087),
}


def load_graph(path):
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    graph, nodes = defaultdict(list), {}
    for blob, speed, way, start, end in in_bbox(
            db, "red_vial", "t.geom, t.VELOCIDAD, t.CIRCULA, t.UNION_INI, t.UNION_FIN", BBOX):
        line = transform(to_m, as_line(geometry(blob)))
        hours = line.length / 1000 / (int(speed) if (speed or "").isdigit() else DEFAULT_SPEED)
        nodes[start], nodes[end] = line.coords[0], line.coords[-1]
        graph[start].append((end, hours, line))
        if way != "Un sentido":
            graph[end].append((start, hours, line.reverse()))
    return graph, nodes


def fastest(graph, nodes, origin, target):
    """Points of the fastest way between two (x, y) positions."""
    def nearest(point):
        return min(nodes, key=lambda n: (nodes[n][0] - point[0]) ** 2 + (nodes[n][1] - point[1]) ** 2)

    start, goal = nearest(origin), nearest(target)
    best, came, queue = {start: 0}, {}, [(0, start)]
    while queue:
        cost, node = heapq.heappop(queue)
        if node == goal:
            break
        if cost > best[node]:
            continue
        for other, hours, line in graph[node]:
            if cost + hours < best.get(other, float("inf")):
                best[other] = cost + hours
                came[other] = (node, line)
                heapq.heappush(queue, (cost + hours, other))
    else:
        raise SystemExit(f"no way from {origin} to {target}")
    lines = []
    while goal != start:
        goal, line = came[goal]
        lines.append(line)
    points = [nodes[start]]
    for line in reversed(lines):
        points.extend(line.coords[1:])
    return points


def split_common(a, b):
    """Two ways that leave together: (shared part, rest of a, rest of b)."""
    n = next(i for i, (p, q) in enumerate(zip(a, b)) if p != q)
    return a[:n], a[n - 1:], b[n - 1:]


def main():
    graph, nodes = load_graph(sys.argv[1])
    town = {name: to_m(*point) for name, point in TOWNS.items()}
    tuxtla = to_m(*TUXTLA)
    road_data = {slug: json.loads((DATA / f"{slug}.json").read_text(encoding="utf-8")) for slug in (
        "mex-190-cuota", "mex-195", "mex-190-cintalapa", "chis-133-villaflores", "chis-230-villaflores")}
    roads = {slug: LineString([to_m(*p) for p in d["line"]]) for slug, d in road_data.items()}

    def link(slug, name, points):
        return {"id": slug, "name": name, "road": None}, LineString(points)

    def stretch(slug, name, start, end):
        """The part of a road between the places nearest to two positions."""
        road = roads[slug]
        a, b = road.project(Point(start)), road.project(Point(end))
        scale = road_data[slug]["length_m"] / road.length
        return ({"id": slug, "name": name, "road": slug,
                 "from_m": round(min(a, b) * scale, 1), "to_m": round(max(a, b) * scale, 1)},
                substring(road, a, b))

    def way(a, b):
        return fastest(graph, nodes, a, b)

    toll, highway = roads["mex-190-cuota"], roads["mex-195"]
    escopetazo = highway.coords[-1]
    shared, to_toll, to_highway = split_common(way(tuxtla, toll.coords[0]), way(tuxtla, escopetazo))
    exit_east = link("tuxtla-chiapa", "Salida de Tuxtla hacia Chiapa de Corzo", shared)

    def last_stretch(slug, name, start, place, link_id, link_name):
        """A road until the junction nearest to the town, then the streets."""
        road = roads[slug]
        streets = way(road.interpolate(road.project(Point(town[place]))).coords[0], town[place])
        return [stretch(slug, name, start, streets[0]), link(link_id, link_name, streets)]

    south, west = roads["chis-133-villaflores"], roads["mex-190-cintalapa"]
    trips = {
        "san-cristobal": ("San Cristóbal de las Casas", ["Tuxtla Gutiérrez", "Chiapa de Corzo", "Zinacantán", "San Cristóbal de las Casas"], [
            exit_east, link("chiapa-autopista", "Chiapa de Corzo a la autopista", to_toll),
            *last_stretch("mex-190-cuota", "Autopista a San Cristóbal", toll.coords[0], "san-cristobal",
                          "entrada-san-cristobal", "Entrada a San Cristóbal")]),
        "cintalapa": ("Cintalapa", ["Tuxtla Gutiérrez", "Berriozábal", "Ocozocoautla de Espinosa", "Cintalapa"], [
            link("tuxtla-poniente", "Salida de Tuxtla hacia Berriozábal", way(tuxtla, west.coords[-1])),
            *last_stretch("mex-190-cintalapa", "Federal 190 a Cintalapa", west.coords[-1], "cintalapa",
                          "entrada-cintalapa", "Entrada a Cintalapa")]),
        "villaflores": ("Villaflores", ["Tuxtla Gutiérrez", "Suchiapa", "Villaflores"], [
            link("tuxtla-sur", "Salida de Tuxtla hacia Suchiapa", way(tuxtla, south.coords[0])),
            stretch("chis-133-villaflores", "Estatal 133 a Portillo Zaragoza", south.coords[0], south.coords[-1]),
            *last_stretch("chis-230-villaflores", "Estatal 230 a Villaflores", south.coords[-1], "villaflores",
                          "entrada-villaflores", "Entrada a Villaflores")]),
        "pichucalco": ("Pichucalco", ["Tuxtla Gutiérrez", "Bochil", "Ixtacomitán", "Pichucalco"], [
            exit_east, link("chiapa-escopetazo", "Chiapa de Corzo a Escopetazo", to_highway),
            *last_stretch("mex-195", "Federal 195 a Pichucalco", escopetazo, "pichucalco",
                          "entrada-pichucalco", "Entrada a Pichucalco")]),
    }

    out, worst = [], 0
    for slug, (name, municipalities, sections) in trips.items():
        previous, total = None, 0
        for info, line in sections:
            info["km"] = round(line.length / 1000, 1)
            info["line"] = [[round(x, 5), round(y, 5)] for x, y in
                            (to_deg(*p) for p in line.simplify(SIMPLIFY_M).coords)]
            gap = Point(previous).distance(Point(line.coords[0])) if previous else 0
            worst = max(worst, gap)
            previous, total = line.coords[-1], total + line.length
            print(f"  {info['id']:24}{info['km']:7} km  {len(info['line']):5} points  gap {gap:.0f} m")
        out.append({"id": slug, "name": name, "km": round(total / 1000), "municipalities": municipalities,
                    "sections": [info for info, _ in sections]})
        print(f"{name}: {total / 1000:.1f} km")
    (DATA / "trips.json").write_text(json.dumps(
        {"source": "INEGI, Red Nacional de Caminos 2026", "trips": out},
        ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"largest gap between sections: {worst:.0f} m")


if __name__ == "__main__":
    main()
