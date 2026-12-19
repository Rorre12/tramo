"""Extract one road and its kilometre posts from INEGI's Red Nacional de Caminos.

Usage: python scripts/extract_road.py RNC.gpkg 195 --bbox -93.4 16.7 -92.7 17.7 \
           --name "Villahermosa - Escopetazo" --alias "Pichucalco - Escopetazo" \
           -o data/mex-195.json

The kilometre posts in the RNC carry a number but no road, so each one is
matched to the road by proximity. The output is a single line plus the distance
of every post along it, which is all the app needs to place a "km 86+400".
"""
import argparse
import heapq
import itertools
import json
import sqlite3
from collections import defaultdict

from pyproj import Transformer
from shapely import wkb
from shapely.geometry import LineString, Point
from shapely.ops import linemerge, transform

MAX_POST_DISTANCE_M = 40
OTHER_ROAD_PENALTY = 5  # leave the road only where its own segments have a gap
ENVELOPE_BYTES = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}

to_m = Transformer.from_crs(6365, 6372, always_xy=True).transform
to_deg = Transformer.from_crs(6372, 4326, always_xy=True).transform


def geometry(blob):
    return wkb.loads(blob[8 + ENVELOPE_BYTES[(blob[3] >> 1) & 7]:])


def in_bbox(db, table, columns, bbox):
    return db.execute(
        f"SELECT {columns} FROM {table} t JOIN rtree_{table}_geom i ON i.id = t.fid "
        "WHERE i.maxx > ? AND i.maxy > ? AND i.minx < ? AND i.miny < ?", bbox)


def travel(graph, start):
    """Cheapest way from one junction to all the others."""
    best, came, queue = {start: 0}, {}, [(0, start)]
    while queue:
        cost, node = heapq.heappop(queue)
        if cost > best[node]:
            continue
        for other, weight, line in graph[node]:
            if cost + weight < best.get(other, float("inf")):
                best[other] = cost + weight
                came[other] = (node, line)
                heapq.heappush(queue, (cost + weight, other))
    return best, came


def end_to_end(graph, junctions):
    """Segments between the two junctions of the road farthest apart by road."""
    def farthest(start):
        best, came = travel(graph, start)
        return max((j for j in junctions if j in best), key=best.get), came

    start, _ = farthest(junctions[0])
    node, came = farthest(start)
    lines = []
    while node != start:
        node, line = came[node]
        lines.append(line)
    return lines[::-1]


def longest_increasing(posts):
    """Keep the largest set of posts whose numbers grow along the road."""
    best = []
    for i, (_, km) in enumerate(posts):
        previous = max((best[j] for j in range(i) if posts[j][1] < km), key=len, default=[])
        best.append(previous + [posts[i]])
    return max(best, key=len)


def as_line(geom):
    merged = linemerge(geom) if geom.geom_type == "MultiLineString" else geom
    if merged.geom_type != "LineString":
        raise ValueError("segment with several parts")
    return merged


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("gpkg")
    cli.add_argument("code")
    cli.add_argument("--bbox", nargs=4, type=float, required=True)
    cli.add_argument("--name", required=True)
    cli.add_argument("--same-name", action="store_true",
                     help="use only segments called exactly --name: the toll and the "
                          "free road to San Cristóbal are both highway 190")
    cli.add_argument("--alias", action="append", default=[])
    cli.add_argument("-o", "--output", required=True)
    args = cli.parse_args()

    db = sqlite3.connect(f"file:{args.gpkg}?mode=ro", uri=True)
    graph, own, junctions = defaultdict(list), [], []
    for blob, code, name, start, end in in_bbox(
            db, "red_vial", "t.geom, t.CODIGO, t.NOMBRE, t.UNION_INI, t.UNION_FIN", args.bbox):
        ours = code == args.code and (name == args.name or not args.same_name)
        line = transform(to_m, as_line(geometry(blob)))
        weight = line.length * (1 if ours else OTHER_ROAD_PENALTY)
        graph[start].append((end, weight, line))
        graph[end].append((start, weight, line.reverse()))
        if ours:
            own.append(line)
            junctions += [start, end]

    near = []
    for blob, km in in_bbox(db, "poste_de_referencia", "t.geom, t.KM", args.bbox):
        point = transform(to_m, geometry(blob))
        if min(line.distance(point) for line in own) <= MAX_POST_DISTANCE_M:
            near.append((int(km), point))

    path = end_to_end(graph, junctions)
    coords = list(path[0].coords)
    for line in path[1:]:
        coords.extend(line.coords[1:])

    # Kilometres must grow along the road: try both directions, keep the better.
    def read(coords):
        road = LineString(coords)
        found = sorted((round(road.project(p), 1), km) for km, p in near
                       if road.distance(p) <= MAX_POST_DISTANCE_M)
        return longest_increasing(found), found, road, coords

    kept, on_road, road, coords = max(read(coords), read(coords[::-1]), key=lambda r: len(r[0]))
    posts = [{"km": km, "at_m": at} for at, km in kept]
    dropped = sorted(km for at, km in on_road if (at, km) not in kept)

    with open(args.output, "w", encoding="utf-8") as out:
        json.dump({
            "code": args.code, "name": args.name, "aliases": args.alias,
            "source": "INEGI, Red Nacional de Caminos 2026",
            "length_m": round(road.length, 1),
            "posts": posts,
            "line": [[round(x, 6), round(y, 6)] for x, y in (to_deg(*c) for c in coords)],
        }, out, ensure_ascii=False, separators=(",", ":"))
    print(f"{road.length / 1000:.1f} km, {len(posts)} posts kept, dropped: {dropped}")


if __name__ == "__main__":
    main()
