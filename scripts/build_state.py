"""Build the trips from Tuxtla to every municipal seat of Chiapas and to other places where people go, and the roads
between any two of them.

Usage: python scripts/build_state.py RNC.gpkg

A trip is a list of sections, and trips share them: a notice on one section
reaches exactly the trips that use it. For each section of the usual way, the
best way that avoids it is worked out here too, so that the server does not need
the road network. For the trips that start somewhere else only their roads are
kept: tramo/trips.py finds the way when somebody asks for it.

Roads: INEGI, Red Nacional de Caminos 2026. People: INEGI, Census 2020.
Regions: CEIEG Chiapas, 2025.
Writes data/state.json; run add_state_context.py and build_reach.py afterwards.
"""
import heapq
import json
import re
import sqlite3
import sys
import time
import unicodedata
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import Request, urlopen

import numpy as np
import shapely
from pyproj import Transformer

sys.path.insert(0, str(Path(__file__).parent.parent))
from tramo.kilometre import Road  # noqa: E402

OUT = Path(__file__).parent.parent / "data" / "state.json"
PEOPLE = "https://gaia.inegi.org.mx/wscatgeo/v2/localidades/{}/{}"  # state, municipality
BBOX = (-94.35, 14.4, -90.2, 18.25)  # with a margin: some trips are faster through Tabasco
TUXTLA = (-93.1162, 16.7536)
ENVELOPE_BYTES = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}
NO_CARS = {"Andador", "Peatonal", "Vereda", "Pasaje"}
OPEN_ROAD = {"Carretera", "Camino", "Enlace"}
DEFAULT_SPEED = 20       # km/h, where the RNC has no speed
UNNUMBERED, UNPAVED = 1.2, 2.5  # people prefer numbered, paved roads to the map's fastest way
SIMPLIFY_M = 10
SHORT_RUN_M = 2500       # a change of road shorter than this does not start a section
POST_DISTANCE_M = 40
TOWN_DISTANCE_M, TOWN_PEOPLE = 1200, 1000
WORTH_AVOIDING_M = 6000  # a shorter section has local ways around it
NEW_ROAD = 1.02          # what the roads of nobody's trip yet cost more: without it, the way back of a motorway would be another road

to_m = Transformer.from_crs(6365, 6372, always_xy=True).transform
to_deg = Transformer.from_crs(6372, 4326, always_xy=True).transform

# https://www.ceieg.chiapas.gob.mx/storage/posts/productos/MAPASTEM/MUNICIPIOS.pdf
REGIONS = {
    "Metropolitana": (12, 27, 79, 86, 101), "Valles Zoque": (17, 46, 61),
    "Mezcalapa": (18, 21, 29, 33, 60, 63, 92, 124), "De los Llanos": (2, 28, 58, 83, 98, 106, 110, 123),
    "Altos": (7, 22, 23, 24, 26, 38, 49, 56, 64, 66, 78, 93, 94, 111, 112, 113, 119),
    "Frailesca": (8, 20, 107, 108, 117, 122),
    "De los Bosques": (13, 14, 39, 44, 47, 67, 72, 73, 81, 85, 90, 91, 118, 121),
    "Norte": (5, 25, 42, 43, 45, 48, 62, 68, 74, 84, 88), "Istmo Costa": (9, 51, 69, 97),
    "Soconusco": (1, 3, 15, 32, 35, 37, 40, 54, 55, 71, 87, 89, 102, 103, 105),
    "Sierra Mariscal": (6, 10, 11, 30, 34, 36, 53, 57, 70, 80, 120, 125), "Selva Lacandona": (4, 59),
    "Maya": (16, 50, 65, 114, 116), "Tulijá": (31, 76, 77, 82, 96, 100, 109),
    "Meseta Comiteca": (19, 41, 52, 75, 99, 104, 115),
}
# The name people use, where it is not the one in the RNC.
NAMES = {
    8: "Jaltenango", 17: "Cintalapa", 19: "Comitán", 33: "Francisco León", 55: "Metapa", 57: "Motozintla",
    61: "Ocozocoautla", 70: "El Porvenir", 72: "Pueblo Nuevo", 78: "San Cristóbal", 81: "Simojovel",
    87: "Ciudad Hidalgo", 89: "Tapachula", 116: "Zamora Pico de Oro", 124: "Raudales Malpaso",
}
ALSO = {  # other names to find them by
    8: "Ángel Albino Corzo", 17: "Cintalapa de Figueroa", 19: "Comitán de Domínguez", 23: "San Juan Chamula",
    27: "Chiapa", 33: "Rivera el Viejo Carmen", 34: "Comalapa", 49: "San Andrés Larráinzar",
    57: "Motozintla de Mendoza", 61: "Coita, Ocozocoautla de Espinosa", 72: "Pueblo Nuevo Solistahuacán, Solistahuacán",
    78: "San Cristóbal de las Casas, Sancris, SCLC, Jovel, Jobel", 87: "Suchiate", 112: "Cancuc",
    116: "Marqués de Comillas", 121: "San Pedro Duraznal", 123: "Emiliano Zapata", 124: "Mezcalapa, Malpaso",
}
SEATS = {33: "070330042"}         # the old seat was buried by the Chichonal volcano in 1982
FORECAST = {"07125": "07080"}     # the SMN has no forecast for Honduras de la Sierra: Siltepec, next to it
# Usual ways that are not the fastest on paper: through Bochil, or by the free road.
THROUGH = {68: "070130001"}
FREE = {17, 46}
# Where people also go and is not a municipal seat: (municipality, name, its key in the census or where the RNC has it,
# what it is, other names). They go after the seats, and always in this order: their number is 200 and their place here.
MORE = [
    (97, "Puerto Arista", "070970002", "beach", ""), (97, "Boca del Cielo", "070970212", "beach", ""),
    (97, "Paredón", "070970040", "beach", "Bahía de Paredón"),
    (89, "Puerto Madero", "070890148", "beach", "San Benito, Puerto Chiapas, Playa Linda"),
    (54, "Barra San José", (-92.6257, 14.922), "beach", "Barra de San José"), (69, "Chocohuital", (-93.3383, 15.602), "beach", ""),
    (100, "Cascadas de Agua Azul", (-92.1138, 17.2573), "nature", "Agua Azul"), (77, "Misol-Ha", (-92.0002, 17.3923), "nature", "Cascada Misol Ha"),
    (104, "El Chiflón", (-92.2735, 16.1895), "nature", "Cascadas El Chiflón"),
    (99, "Lagos de Montebello", (-91.7624, 16.1411), "nature", "Montebello, Lagunas de Montebello"), (99, "Tziscao", "070990313", "nature", ""),
    (99, "Lagos de Colón", (-91.8969, 15.828), "nature", ""), (115, "Las Nubes", (-91.3306, 16.1984), "nature", "Cascadas Las Nubes"),
    (116, "Las Guacamayas", (-90.8614, 16.257), "nature", "Reforma Agraria"),
    (61, "Sima de las Cotorras", (-93.4743, 16.8082), "nature", ""), (61, "El Aguacero", (-93.5265, 16.7587), "nature", "Cascada El Aguacero"),
    (27, "El Chorreadero", (-92.9707, 16.7554), "nature", ""), (101, "Cañón del Sumidero", (-93.0949, 16.8285), "nature", "Miradores del Sumidero"),
    (78, "Grutas de Rancho Nuevo", (-92.5843, 16.6708), "nature", "Rancho Nuevo"), (78, "El Arcotete", (-92.5843, 16.726), "nature", ""),
    (65, "Ruinas de Palenque", (-92.0472, 17.4844), "ruins", "Zona arqueológica de Palenque"), (59, "Toniná", (-92.0085, 16.8989), "ruins", ""),
    (59, "Bonampak", (-91.0637, 16.7078), "ruins", ""), (59, "Lacanjá Chansayab", "070590595", "nature", "Lacanjá"),
    (59, "Frontera Corozal", "070590431", "town", "Yaxchilán"), (59, "Nueva Palestina", "070590418", "town", ""),
    (107, "San Pedro Buenavista", "071070034", "town", ""), (107, "Revolución Mexicana", "071070200", "town", ""),
    (108, "Jesús María Garza", "071080120", "town", ""), (106, "Pujiltic", "071060109", "town", "San Francisco Pujiltic"),
    (96, "Petalcingo", "070960055", "town", ""), (31, "Bachajón", "070310009", "town", ""),
    (37, "Huehuetán Estación", "070370059", "town", ""), (41, "El Triunfo", "070410081", "town", ""),
    (111, "Navenchauc", "071110010", "town", ""), (61, "Ocuilapa de Juárez", "070610113", "town", "Ocuilapa"),
]


def slug(text):
    plain = unicodedata.normalize("NFD", text.lower()).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")


def body(blob):
    return blob[8 + ENVELOPE_BYTES[(blob[3] >> 1) & 7]:]


def rows(db, table, columns, extra=""):
    return db.execute(f"SELECT {columns} FROM {table} t JOIN rtree_{table}_geom i ON i.id = t.fid "
                      f"WHERE i.maxx > ? AND i.maxy > ? AND i.minx < ? AND i.miny < ? {extra}", BBOX).fetchall()


def points(blobs):
    found = shapely.from_wkb([body(b) for b in blobs])
    return np.column_stack(to_m(shapely.get_x(found), shapely.get_y(found)))


class Roads:
    """The segments of the RNC and a light graph of them, without dead ends."""

    def __init__(self, db):
        found = [r for r in rows(db, "red_vial", "t.geom, t.TIPO_VIAL, t.NOMBRE, t.CODIGO, t.COND_PAV, t.PEAJE, "
                                 "t.JURISDI, t.CIRCULA, t.VELOCIDAD, t.UNION_INI, t.UNION_FIN, t.ESTATUS, t.ID_RED")
                 if r[1] not in NO_CARS and r[7] != "Cerrada en ambos sentidos" and r[11] != "Deshabilitado"]
        lines = shapely.line_merge(shapely.from_wkb([body(r[0]) for r in found]))
        self.lines = shapely.transform(lines, lambda c: np.column_stack(to_m(c[:, 0], c[:, 1])))
        self.metres = shapely.length(self.lines)
        self.kind = [r[1] for r in found]
        self.name = [r[2] for r in found]
        self.unpaved = [r[4] == "Sin pavimento" for r in found]
        self.toll = [r[5] == "Si" for r in found]
        self.code = [(r[3] if r[3] not in ("N/D", "N/A") else "", r[6]) for r in found]
        self.one_way = [r[7] == "Un sentido" for r in found]
        self.ends = [(r[9], r[10]) for r in found]
        speed = np.array([int(r[8]) if (r[8] or "").isdigit() else DEFAULT_SPEED for r in found])
        self.minutes = self.metres / 1000 / speed * 60
        self.cost = self.minutes * [UNPAVED if u else UNNUMBERED if k in OPEN_ROAD and not c[0] else 1
                                    for u, k, c in zip(self.unpaved, self.kind, self.code)]
        self.id = [r[12] for r in found]
        self.index = {red: s for s, red in enumerate(self.id)}
        self.at = {}
        for (a, b), first, last in zip(self.ends, shapely.get_coordinates(shapely.get_point(self.lines, 0)),
                                       shapely.get_coordinates(shapely.get_point(self.lines, -1))):
            self.at[a], self.at[b] = first, last

    def joined(self, origin):
        """The junctions that some road joins with another one."""
        touching, seen, queue = defaultdict(list), {origin}, [origin]
        for a, b in self.ends:
            touching[a].append(b)
            touching[b].append(a)
        while queue:
            for other in touching[queue.pop()]:
                if other not in seen:
                    seen.add(other)
                    queue.append(other)
        return seen

    def nearest(self, xy, among=None):
        ids = list(among or self.at)
        return ids[int(np.argmin(np.hypot(*(np.array([self.at[i] for i in ids]) - xy).T)))]

    def simplify(self, keep):
        """Drop dead ends and join the segments between junctions. `keep` nodes stay."""
        touching = defaultdict(set)
        for s, (a, b) in enumerate(self.ends):
            touching[a].add(s)
            touching[b].add(s)
        ends = [n for n, t in touching.items() if len(t) == 1 and n not in keep]
        while ends:
            node = ends.pop()
            if len(touching[node]) != 1:
                continue
            s = touching[node].pop()
            other = self.ends[s][self.ends[s][0] == node]
            touching[other].discard(s)
            if len(touching[other]) == 1 and other not in keep:
                ends.append(other)

        def leaves(node, s):
            """Whether a car can leave a node by a segment."""
            return not self.one_way[s] or self.ends[s][0] == node

        def enters(node, s):
            return not self.one_way[s] or self.ends[s][1] == node

        def through(node):
            if node in keep or len(touching[node]) != 2:
                return False
            a, b = touching[node]
            return self.one_way[a] == self.one_way[b] and (not self.one_way[a] or leaves(node, a) != leaves(node, b))

        self.graph = defaultdict(list)  # node -> [(other node, cost, number of the way)]
        self.ways, self.used_by = [], defaultdict(set)  # way -> [(segment, forwards), ...], and back
        for node in [n for n, t in touching.items() if t and not through(n)]:
            for s in touching[node]:
                if not leaves(node, s) or self.ends[s][0] == self.ends[s][1]:
                    continue
                way, here, ok = [], node, True
                while True:
                    forwards = self.ends[s][0] == here
                    way.append((s, forwards))
                    here = self.ends[s][1 if forwards else 0]
                    if not through(here):
                        break
                    (s,) = touching[here] - {s}
                    if not leaves(here, s):
                        ok = False
                        break
                if ok and here != node:
                    for k, _ in way:
                        self.used_by[k].add(len(self.ways))
                    self.graph[node].append((here, float(sum(self.cost[k] for k, _ in way)), len(self.ways)))
                    self.ways.append(way)
        return self

    def travel(self, origin, avoid=(), until=()):
        """Cheapest way from one junction to the others, without using some segments.

        With `until`, it stops as soon as those junctions are reached.
        """
        closed = set().union(*(self.used_by[s] for s in avoid)) if avoid else set()
        best, came, done, queue, left = {origin: 0.0}, {}, set(), [(0.0, origin)], set(until)
        while queue:
            cost, node = heapq.heappop(queue)
            if node in done:
                continue
            done.add(node)
            if left:
                left.discard(node)
                if not left:
                    break
            for other, more, way in self.graph[node]:
                if way not in closed and cost + more < best.get(other, 1e18):
                    best[other] = cost + more
                    came[other] = (node, way)
                    heapq.heappush(queue, (cost + more, other))
        return best, came

    def open_to_all(self, known):
        """The graph without one-way roads, for the ways between any two places. A closure is told for a road and not
        for one of its two sides, so the way back uses the side that the network already has (`known` segments)."""
        there = {(self.ways[w][0], self.ways[w][-1]) for near in self.graph.values() for _, _, w in near}
        for node, near in list(self.graph.items()):
            for other, _, w in list(near):
                back = [(s, not forwards) for s, forwards in reversed(self.ways[w])]
                if (back[0], back[-1]) not in there:
                    self.graph[other].append((node, 0, len(self.ways)))
                    self.ways.append(back)
        self.graph = {node: [(other, sum(self.cost[s] * (1 if s in known else NEW_ROAD) for s, _ in self.ways[w]), w) for other, _, w in near]
                      for node, near in self.graph.items()}

    def tree(self, origin, nodes):
        """The ways from a place to the others, without the ones that are part of a longer one."""
        best, came = self.travel(origin, until=nodes)
        passed, ways = set(), []
        for node in sorted((n for n in nodes if n in best and n != origin), key=best.get, reverse=True):
            if node not in passed:
                ways.append(self.way(came, origin, node))
                while node != origin:
                    passed.add(node)
                    node = came[node][0]
        return ways

    def way(self, came, origin, node):
        steps = []
        while node != origin:
            node, way = came[node]
            steps.append(self.ways[way])
        return [step for way in reversed(steps) for step in way]


def split(roads, ways, keep):
    """Cut the ways into sections: at junctions of the ways, places and changes of road."""
    touching = defaultdict(set)
    for way in ways:
        for s, _ in way:
            for node in roads.ends[s]:
                touching[node].add(s)
    cuts = keep | {n for n, t in touching.items() if len(t) != 2}

    def road_of(s):
        return (*roads.code[s], roads.toll[s]) if roads.kind[s] in OPEN_ROAD else ("", "", False)

    for way in ways:  # a change of road, unless it is only for a moment
        runs = []
        for s, forwards in way:
            if runs and runs[-1][0] == road_of(s):
                runs[-1][1] += roads.metres[s]
            else:
                runs.append([road_of(s), roads.metres[s], roads.ends[s][0 if forwards else 1]])
        long = [r for r in runs if r[1] >= SHORT_RUN_M]
        cuts |= {b[2] for a, b in zip(long, long[1:]) if a[0] != b[0]}

    sections, known, out = [], {}, []
    for way in ways:
        pieces, piece = [], []
        for s, forwards in way:
            piece.append((s, forwards))
            if roads.ends[s][1 if forwards else 0] in cuts:
                pieces.append(piece)
                piece = []
        if piece:
            pieces.append(piece)
        found = []
        for piece in pieces:
            key = frozenset(s for s, _ in piece)
            if key not in known:
                known[key] = len(sections)
                sections.append(piece)
            i = known[key]
            found.append((i, sections[i][0] == piece[0]))
        out.append(found)
    return sections, out


def read_towns(db, cache):
    """Localities, their people in the census and room for the segments that reach them."""
    found = db.execute("SELECT geom, CVEGEO, NOMBRE, ID_LOC FROM localidad WHERE CVEGEO LIKE '07%'").fetchall()
    # From the states next door, only the towns: they place the trips that go through Tabasco.
    found += rows(db, "localidad", "t.geom, t.CVEGEO, t.NOMBRE, t.ID_LOC",
                  "AND t.TIPO = 'Urbana' AND t.CVEGEO NOT LIKE '07%'")

    def census(municipality):
        url = PEOPLE.format(municipality[:2], municipality[2:])
        with urlopen(Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; map-builder/1.0)"}), timeout=60) as response:
            return json.loads(response.read().decode("utf-8")).get("datos", [])

    if not cache.exists():
        with ThreadPoolExecutor(6) as pool:
            counted = {r["cvegeo"]: int(r["pob_total"]) if (r["pob_total"] or "").isdigit() else 0
                       for rows_ in pool.map(census, sorted({r[1][:5] for r in found})) for r in rows_}
        cache.write_text(json.dumps(counted), encoding="utf-8")
    people = json.loads(cache.read_text(encoding="utf-8"))
    return [{"id": cve, "called": re.sub(r" [(\[].*", "", name), "xy": xy, "loc": loc, "segments": [],
             "people": people.get(cve, 0), "seat": cve.endswith("0001")}
            for (_, cve, name, loc), xy in zip(found, points([r[0] for r in found]))]


def posts_on(line, tree, posts, kms):
    """[[metres along the line, km], ...] of the longest run of posts that agree with each other."""
    near = tree.query(line.buffer(POST_DISTANCE_M), predicate="contains")
    seen = sorted({(round(line.project(posts[i]), 1), kms[i]) for i in near})
    best = []
    for sign in (1, -1):  # the numbers may grow or fall along the section
        chains = []
        for m, km in seen:
            previous = max((c for c in chains if 0 < (step := sign * (km - c[-1][1])) and m > c[-1][0]
                            and abs((m - c[-1][0]) / 1000 - step) <= .3 + .12 * step), key=len, default=[])
            chains.append(previous + [[m, km]])
        best = max(best, *chains, key=len) if chains else best
    return best if len(best) >= 3 else []


def main():
    began = time.time()
    db = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
    roads = Roads(db)
    towns = read_towns(db, Path(sys.argv[1]).with_name("people-2020.json"))
    town = {t["id"]: t for t in towns}

    origin = roads.nearest(np.array(to_m(*TUXTLA)))
    town["071010001"]["called"] = "Tuxtla"
    region = {m: name for name, members in REGIONS.items() for m in members}
    places = []
    for m in sorted(region):
        if m == 101:
            continue
        seat = town[SEATS.get(m, f"07{m:03}0001")]
        seat["seat"] = True
        name = seat["called"] = NAMES.get(m) or seat["called"]
        places.append({"id": slug(name), "name": name, "town": seat["id"], "region": region[m], "number": m,
                       "node": roads.nearest(seat["xy"]), "xy": seat["xy"]})
    seats, whole_net = len(places), roads.joined(origin)
    for i, (m, name, where, kind, also) in enumerate(MORE):
        found = town[where] if isinstance(where, str) else None
        if found:
            found["called"] = name
        xy = found["xy"] if found else np.array(to_m(*where))
        places.append({"id": slug(name), "name": name, "town": found["id"] if found else f"07{m:03}9{i:03}", "region": region[m], "number": m,
                       "node": roads.nearest(xy, whole_net), "xy": xy, "kind": kind, "called": also, "count": found["people"] if found else 0})
        away = float(np.hypot(*(np.array(roads.at[places[-1]["node"]]) - xy)))
        print(f"  {name}: its road is {away:.0f} m away")
    assert len({p["id"] for p in places}) == len(places), "two places have the same name"
    bochil = {m: roads.nearest(town[t]["xy"]) for m, t in THROUGH.items()}
    roads.simplify({origin, *bochil.values(), *(p["node"] for p in places)})
    print(f"{len(roads.metres)} segments, {len(roads.ways)} ways between junctions, {time.time() - began:.0f} s")

    _, came = roads.travel(origin)
    _, free = roads.travel(origin, [s for s, toll in enumerate(roads.toll) if toll])
    for p in places:
        if p["number"] in THROUGH and "kind" not in p:
            stop = bochil[p["number"]]
            _, onwards = roads.travel(stop)
            p["ways"] = [roads.way(came, origin, stop) + roads.way(onwards, stop, p["node"])]
        else:
            p["ways"] = [roads.way(free if p["number"] in FREE and "kind" not in p else came, origin, p["node"])]

    # The best way that avoids each long section of the usual one. The seats go first and alone: the other places cut the
    # roads in more pieces, and the ways to a seat are not to depend on them.
    for group in (places[:seats], places[seats:]):
        sections, usual = split(roads, [p["ways"][0] for p in group], {origin} | {p["node"] for p in group})
        users = defaultdict(list)
        for p, used in zip(group, usual):
            for i, _ in used:
                users[i].append(p)
        avoided = [i for i, piece in enumerate(sections)
                   if sum(roads.metres[s] for s, _ in piece if roads.kind[s] in OPEN_ROAD) >= WORTH_AVOIDING_M]
        for i in avoided:
            best, came = roads.travel(origin, [s for s, _ in sections[i]], [p["node"] for p in users[i]])
            for p in users[i]:
                if p["node"] in best:
                    p.setdefault("detours", {})[i] = roads.way(came, origin, p["node"])
        for p in group:
            p["ways"] += few(roads, sections, p.get("detours", {}))
        print(f"{len(sections)} usual sections, {len(avoided)} avoided one by one, {time.time() - began:.0f} s")

    keep = {origin} | {p["node"] for p in places}
    every = [p["ways"][0] for p in places] + [w for p in places for w in p["ways"][1:]]
    known = {s for way in every for s, _ in way}
    roads.open_to_all(known)
    more = [way for node in sorted(keep) for way in roads.tree(node, keep)]
    print(f"{len(more)} ways between the other places, {sum(roads.metres[s] for s in {s for way in more for s, _ in way} - known) / 1000:.0f} km "
          f"of new roads, {time.time() - began:.0f} s")
    old = places[:seats]  # what is not a seat does not change how a road is called, nor its kilometres
    whole, _ = split(roads, [p["ways"][0] for p in old] + [w for p in old for w in p["ways"][1:]], {origin} | {p["node"] for p in old})
    sections, split_ways = split(roads, every + more, keep)
    told = {i for used in split_ways[:len(every)] for i, _ in used}
    for i, piece in enumerate(sections):  # a one-way road that only the others use goes the way that cars go
        if i not in told and any(roads.one_way[s] and not forwards for s, forwards in piece):
            sections[i] = [(s, not forwards) for s, forwards in reversed(piece)]
    todo = iter(split_ways)
    for p in places:
        p["routes"] = [next(todo)]
    for p in places:
        p["routes"] += [next(todo) for _ in p["ways"][1:]]
    print(f"{len(every)} ways, {len(sections)} sections, "
          f"{sum(roads.metres[s] for piece in sections for s, _ in piece) / 1000:.0f} km, {time.time() - began:.0f} s")

    ids = save(db, roads, places, sections, towns, parents(roads, whole, sections))
    Path(sys.argv[1]).with_name("sections.json").write_text(json.dumps(  # for build_reach.py
        {name: [roads.id[s] for s, _ in piece] for name, piece in zip(ids, sections)}), encoding="utf-8")
    print(f"{OUT.stat().st_size / 1e6:.1f} MB, {time.time() - began:.0f} s")


def parents(roads, whole, sections):
    """For each section, the one of which it is a part if only the trips from Tuxtla cut the roads: (its pieces, metres
    from its start, forwards). A crossing with another road does not change the name of a road, nor its kilometres."""
    where = {s: (i, k) for i, piece in enumerate(whole) for k, (s, _) in enumerate(piece)}
    found = []
    for piece in sections:
        spots = [where.get(s) for s, _ in piece]
        if None in spots or len({i for i, _ in spots}) > 1:
            found.append(None)
            continue
        parent, first = whole[spots[0][0]], min(k for _, k in spots)
        found.append((parent, float(sum(roads.metres[s] for s, _ in parent[:first])), parent[spots[0][1]][1] == piece[0][1]))
    return found


def few(roads, sections, detours):
    """The smallest set of ways that still avoids every section without wasting much time."""
    def minutes(way):
        return sum(roads.minutes[s] for s, _ in way)

    segments = {i: frozenset(s for s, _ in sections[i]) for i in detours}
    length = {i: sum(roads.metres[s] for s in segments[i]) for i in detours}
    ways = list({tuple(w): w for w in detours.values()}.values())
    good = {k: {i for i, best in detours.items() if segments[i].isdisjoint(s for s, _ in w)
                and minutes(w) <= 1.3 * minutes(best) + 10} for k, w in enumerate(ways)}
    chosen, left = [], set(detours)
    while left:
        k = max(good, key=lambda k: (sum(length[i] for i in good[k] & left), -minutes(ways[k])))
        chosen.append(ways[k])
        left -= good[k]
    return sorted(chosen, key=minutes)


def save(db, roads, places, sections, towns, parents):
    found = rows(db, "poste_de_referencia", "t.geom, t.KM")
    kms = [int(re.match(r"\d+", str(km))[0]) if re.match(r"\d+", str(km)) else None for _, km in found]
    posts = shapely.points(points([b for b, _ in found]))
    good = [i for i, km in enumerate(kms) if km is not None]
    posts, kms = posts[good], [kms[i] for i in good]
    post_tree = shapely.STRtree(posts)
    named = [t for t in towns if t["people"] >= TOWN_PEOPLE or t["seat"]]
    # A large town starts well before its centre.
    reach = np.array([TOWN_DISTANCE_M + (8 * t["people"] ** .5 if t["seat"] else 0) for t in named])
    spots, people = np.array([t["xy"] for t in towns]), np.array([t["people"] for t in towns])
    near_tree = shapely.STRtree(shapely.points(np.array([t["xy"] for t in named])))

    def end_name(xy):
        """The place people would use to name this spot: large and near."""
        away = np.hypot(*(spots - xy).T)
        return towns[int(np.argmax(np.sqrt(people + 1) / (400 + away) ** 2))]["called"]

    def drawn(piece):
        coords = []
        for s, forwards in piece:
            c = shapely.get_coordinates(roads.lines[s])
            coords.extend((c if forwards else c[::-1])[bool(coords):])
        return shapely.LineString(coords)

    counted = {}

    def posts_of(piece, line, parent):
        """Its posts and, if it is a part of a longer road, the kilometre of its ends, counted on all of it."""
        if not parent or len(parent[0]) == len(piece):
            return posts_on(line, post_tree, posts, kms)
        whole, start, forwards = parent
        if whole[0] not in counted:
            long = drawn(whole)
            counted[whole[0]] = Road([(0, 0), (0, 1)], long.length, posts_on(long, post_tree, posts, kms))  # only for its kilometres
        road = counted[whole[0]]
        if not road.span:
            return []
        end = start + line.length
        found = [[m, road.km_at(m)] for m in (start, end)] + [p for p in zip(road._posts, (road._sign * k for k in road._kms)) if start + 1 < p[0] < end - 1]
        return [[round(m, 1), round(km, 3)] for m, km in sorted((m - start if forwards else end - m, km) for m, km in found)]

    out, used, nodes = [], Counter(), {}
    for piece, parent in zip(sections, parents):  # a section is minor if nobody would name it in a notice
        line, named_as = drawn(piece), parent[0] if parent else piece
        coords, long = list(line.coords), float(sum(roads.metres[s] for s, _ in named_as))
        metres = Counter()
        for s, _ in named_as:
            metres[(*roads.code[s], roads.toll[s], roads.kind[s] in OPEN_ROAD)] += roads.metres[s]
        (code, owner, toll, highway), _ = metres.most_common(1)[0]
        names = Counter()
        for s, _ in named_as:
            names[roads.name[s]] += roads.metres[s]
        official = next((n for n, _ in names.most_common() if n not in ("N/A", "N/D") and " - " in n), None)
        a, b = end_name(coords[0]), end_name(coords[-1])
        between = f"de {a} a {b}" if a != b else f"en {a}"
        if not highway:
            name, prefix = f"Calles, {between}", "calles"
        elif toll:
            name, prefix = f"Autopista {between}", f"cuota-{code or 'x'}"
        elif code:
            name, prefix = (f"Federal {code}", f"mex-{code}") if owner == "Fed." else (f"Estatal {code}", f"{slug(owner)}-{code}")
            name += f", {between}"
        else:
            name, prefix = f"Carretera {between}", "camino"
        key = f"{prefix}-{slug(a)}-{slug(b)}"
        used[key] += 1
        # The kilometres of a road are only unique together with its official name.
        road = "Autopista" if toll else name.split(",")[0] + "," if code else "Carretera"
        highway = f"{road} {official}" if highway and official else None
        first, last = (roads.ends[s][0 if forwards == start else 1]
                       for (s, forwards), start in ((piece[0], True), (piece[-1], False)))
        near = near_tree.query(line.buffer(reach.max()), predicate="intersects")
        near = [named[i] for i in near if line.distance(shapely.Point(named[i]["xy"])) <= reach[i]]
        simple = shapely.simplify(line, SIMPLIFY_M)
        lon, lat = to_deg(*shapely.get_coordinates(simple).T)
        out.append({
            "id": key + (f"-{used[key]}" if used[key] > 1 else ""), "name": name, "official": official,
            "road": code or None, "toll": bool(toll), "metres": round(line.length),
            "minor": prefix == "calles" or long < 1500, "highway": highway,
            "ends": [nodes.setdefault(n, len(nodes)) for n in (first, last)],
            "one_way": any(roads.one_way[s] for s, _ in piece),
            "minutes": round(float(sum(roads.minutes[s] for s, _ in piece)), 1),
            "cost": round(float(sum(roads.cost[s] for s, _ in piece)), 1),
            "dirt": round(float(sum(roads.metres[s] for s, _ in piece if roads.unpaved[s]))),
            "posts": posts_of(piece, line, parent),
            "towns": sorted(({"id": t["id"], "name": t["called"], "people": t["people"], "seat": t["seat"],
                              "m": round(line.project(shapely.Point(t["xy"]))),
                              "off": round(line.distance(shapely.Point(t["xy"])))} for t in near), key=lambda t: t["m"]),
            "line": [[round(x, 5), round(y, 5)] for x, y in zip(lon, lat)],
        })
    listed = []
    for p in places:
        lon, lat = to_deg(*p["xy"])
        municipality = p["town"][:5]
        routes = [[f"{'' if forwards else '-'}{out[i]['id']}" for i, forwards in r] for r in p["routes"]]
        listed.append({"id": p["id"], "name": p["name"], "region": p["region"], "town": p["town"],
                       "forecast": FORECAST.get(municipality, municipality), "also": p["called"] if "kind" in p else ALSO.get(p["number"], ""),
                       "lon": round(float(lon), 5), "lat": round(float(lat), 5), "routes": routes,
                       **({"kind": p["kind"], "number": 200 + len(listed) - sum("kind" not in q for q in places), "people": p["count"]} if "kind" in p else {})})
    OUT.write_text(json.dumps({"source": "INEGI, Red Nacional de Caminos 2026", "places": listed,
                               "sections": {s["id"]: s for s in out}}, ensure_ascii=False, separators=(",", ":")),
                   encoding="utf-8")
    return [s["id"] for s in out]


if __name__ == "__main__":
    main()
