"""Build the trips from Tuxtla to every municipal seat of Chiapas.

Usage: python scripts/build_state.py RNC.gpkg

A trip is a list of sections, and trips share them: a notice on one section
reaches exactly the trips that use it. Two more things are worked out here, so
that the server does not need the road network:

- for each section of the usual way, the best way that avoids it;
- for each section, who has no other road if it is cut (the "bridges" of the
  network, in the sense of graph theory).

Roads: INEGI, Red Nacional de Caminos 2026. People: INEGI, Census 2020.
Regions: CEIEG Chiapas, 2025.
Writes data/state.json; run add_state_context.py afterwards.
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
        self.index = {r[12]: s for s, r in enumerate(found)}
        self.at = {}
        for (a, b), first, last in zip(self.ends, shapely.get_coordinates(shapely.get_point(self.lines, 0)),
                                       shapely.get_coordinates(shapely.get_point(self.lines, -1))):
            self.at[a], self.at[b] = first, last

    def nearest(self, xy):
        ids = list(self.at)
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

    def way(self, came, origin, node):
        steps = []
        while node != origin:
            node, way = came[node]
            steps.append(self.ways[way])
        return [step for way in reversed(steps) for step in way]


def bridges(roads, root, usable):
    """Segments whose loss leaves a part of the network without any road to `root`.

    Tarjan's algorithm, without recursion. Returns the order in which each node was
    first seen and, for each bridge, the first and last order of what lies beyond it.
    """
    links = defaultdict(list)
    for s, (a, b) in enumerate(roads.ends):
        if usable[s] and a != b:
            links[a].append((b, s))
            links[b].append((a, s))
    seen, low, found, stack = {root: 0}, {root: 0}, {}, [(root, None, iter(links[root]))]
    while stack:
        node, by, rest = stack[-1]
        for other, s in rest:
            if s == by:
                continue
            if other in seen:
                low[node] = min(low[node], seen[other])
            else:
                seen[other] = low[other] = len(seen)
                stack.append((other, s, iter(links[other])))
                break
        else:
            stack.pop()
            if stack:
                above = stack[-1][0]
                low[above] = min(low[above], low[node])
                if low[node] > seen[above]:
                    found[by] = (seen[node], len(seen) - 1)
    return seen, found


class Beyond:
    """Who would be left without a road, for any cut segment."""

    def __init__(self, roads, root, usable, towns):
        seen, self.bridges = bridges(roads, root, usable)
        self.towns, first, last = [], [], []
        for t in towns:
            orders = [seen[n] for s in t["segments"] if usable[s] for n in roads.ends[s] if n in seen]
            if t["people"] and orders:
                self.towns.append(t)
                first.append(min(orders))
                last.append(max(orders))
        self.first, self.last = np.array(first), np.array(last)
        self.people = np.array([t["people"] for t in self.towns])

    def of(self, s):
        if s not in self.bridges:
            return None
        start, end = self.bridges[s]
        inside = np.flatnonzero((self.first >= start) & (self.last <= end))
        if not len(inside):
            return None
        top = sorted(inside, key=lambda i: -self.people[i])[:3]
        return int(self.people[inside].sum()), len(inside), tuple(self.towns[i]["called"] for i in top)


def cuts_of(piece, roads, beyond):
    """[[from metre, to metre, people, places, [names]], ...] along a section."""
    out, m = [], 0
    for s, _ in piece:
        lost, end = beyond.of(s), m + roads.metres[s]
        if lost and out and out[-1][2:4] == [lost[0], lost[1]] and m - out[-1][1] < 1:
            out[-1][1] = round(end)
        elif lost:
            out.append([round(m), round(end), lost[0], lost[1], list(lost[2])])
        m = end
    return out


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
    by_loc = {t["loc"]: t for t in towns}
    places = []
    for m in sorted(region):
        if m == 101:
            continue
        seat = town[SEATS.get(m, f"07{m:03}0001")]
        seat["seat"] = True
        name = seat["called"] = NAMES.get(m) or seat["called"]
        places.append({"id": slug(name), "name": name, "town": seat["id"], "region": region[m], "number": m,
                       "node": roads.nearest(seat["xy"]), "xy": seat["xy"]})
    bochil = {m: roads.nearest(town[t]["xy"]) for m, t in THROUGH.items()}
    roads.simplify({origin, *bochil.values(), *(p["node"] for p in places)})
    print(f"{len(roads.metres)} segments, {len(roads.ways)} ways between junctions, {time.time() - began:.0f} s")

    _, came = roads.travel(origin)
    _, free = roads.travel(origin, [s for s, toll in enumerate(roads.toll) if toll])
    for p in places:
        if p["number"] in THROUGH:
            stop = bochil[p["number"]]
            _, onwards = roads.travel(stop)
            p["ways"] = [roads.way(came, origin, stop) + roads.way(onwards, stop, p["node"])]
        else:
            p["ways"] = [roads.way(free if p["number"] in FREE else came, origin, p["node"])]

    # The best way that avoids each long section of the usual one.
    keep = {origin} | {p["node"] for p in places}
    sections, usual = split(roads, [p["ways"][0] for p in places], keep)
    users = defaultdict(list)
    for p, used in zip(places, usual):
        for i, _ in used:
            users[i].append(p)
    avoided = [i for i, piece in enumerate(sections)
               if sum(roads.metres[s] for s, _ in piece if roads.kind[s] in OPEN_ROAD) >= WORTH_AVOIDING_M]
    for i in avoided:
        best, came = roads.travel(origin, [s for s, _ in sections[i]], [p["node"] for p in users[i]])
        for p in users[i]:
            if p["node"] in best:
                p.setdefault("detours", {})[i] = roads.way(came, origin, p["node"])
    for p in places:
        p["ways"] += few(roads, sections, p.get("detours", {}))
    print(f"{len(sections)} usual sections, {len(avoided)} avoided one by one, {time.time() - began:.0f} s")

    every = [p["ways"][0] for p in places] + [w for p in places for w in p["ways"][1:]]
    sections, split_ways = split(roads, every, keep)
    todo = iter(split_ways)
    for p in places:
        p["routes"] = [next(todo)]
    for p in places:
        p["routes"] += [next(todo) for _ in p["ways"][1:]]
    print(f"{len(every)} ways, {len(sections)} sections, "
          f"{sum(roads.metres[s] for piece in sections for s, _ in piece) / 1000:.0f} km, {time.time() - began:.0f} s")

    for loc, red in db.execute("SELECT ID_LOC, ID_RED FROM tred_localidad"):
        if loc in by_loc and red in roads.index:
            by_loc[loc]["segments"].append(roads.index[red])
    whole = Beyond(roads, origin, [True] * len(roads.ends), towns)
    paved = Beyond(roads, origin, [not u for u in roads.unpaved], towns)
    print(f"{len(whole.bridges)} segments without another road, {len(paved.bridges)} without another paved one, "
          f"{time.time() - began:.0f} s")
    save(db, roads, places, sections, towns, whole, paved)
    print(f"{OUT.stat().st_size / 1e6:.1f} MB, {time.time() - began:.0f} s")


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


def save(db, roads, places, sections, towns, whole, paved):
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

    out, used, nodes = [], Counter(), {}
    for piece in sections:  # a section is minor if nobody would name it in a notice
        coords = []
        for s, forwards in piece:
            c = shapely.get_coordinates(roads.lines[s])
            coords.extend((c if forwards else c[::-1])[bool(coords):])
        line = shapely.LineString(coords)
        metres = Counter()
        for s, _ in piece:
            metres[(*roads.code[s], roads.toll[s], roads.kind[s] in OPEN_ROAD)] += roads.metres[s]
        (code, owner, toll, highway), _ = metres.most_common(1)[0]
        names = Counter()
        for s, _ in piece:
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
            "minor": prefix == "calles" or line.length < 1500, "highway": highway,
            "ends": [nodes.setdefault(n, len(nodes)) for n in (first, last)],
            "one_way": any(roads.one_way[s] for s, _ in piece),
            "minutes": round(float(sum(roads.minutes[s] for s, _ in piece)), 1),
            "cost": round(float(sum(roads.cost[s] for s, _ in piece)), 1),
            "dirt": round(float(sum(roads.metres[s] for s, _ in piece if roads.unpaved[s]))),
            "posts": posts_on(line, post_tree, posts, kms),
            "towns": sorted(({"id": t["id"], "name": t["called"], "people": t["people"], "seat": t["seat"],
                              "m": round(line.project(shapely.Point(t["xy"]))),
                              "off": round(line.distance(shapely.Point(t["xy"])))} for t in near), key=lambda t: t["m"]),
            "alone": cuts_of(piece, roads, whole), "alone_paved": cuts_of(piece, roads, paved),
            "line": [[round(x, 5), round(y, 5)] for x, y in zip(lon, lat)],
        })
    listed = []
    for p in places:
        lon, lat = to_deg(*p["xy"])
        municipality = p["town"][:5]
        routes = [[f"{'' if forwards else '-'}{out[i]['id']}" for i, forwards in r] for r in p["routes"]]
        listed.append({"id": p["id"], "name": p["name"], "region": p["region"], "town": p["town"],
                       "forecast": FORECAST.get(municipality, municipality), "also": ALSO.get(p["number"], ""),
                       "lon": round(float(lon), 5), "lat": round(float(lat), 5), "routes": routes})
    OUT.write_text(json.dumps({"source": "INEGI, Red Nacional de Caminos 2026", "places": listed,
                               "sections": {s["id"]: s for s in out}}, ensure_ascii=False, separators=(",", ":")),
                   encoding="utf-8")


if __name__ == "__main__":
    main()
