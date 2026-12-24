"""Build data/reach.json: what a closure takes away from each town.

Usage: python scripts/build_reach.py RNC.gpkg   (after build_state.py)

To know who is left far from everything, the 6,500 km of the trips are not enough:
the way around is often a local road. But the whole network has 300,000 segments,
too many for a small server, so it is reduced to what a closure can change: the
roads where a notice can be, and the quickest way from one to another through all
the rest. Another way that saves less than a minute is not kept, so times can be
wrong by that much: at the end, the script closes roads at random and compares
every town with the whole network.

It is done twice, with every road and only with the paved ones. Both directions of
a road count as one: a total closure closes both.

Roads: INEGI, Red Nacional de Caminos 2026. People: INEGI, Census 2020.
"""
import base64
import heapq
import json
import random
import sqlite3
import sys
import time
import zlib
from array import array
from collections import defaultdict
from pathlib import Path

import numpy as np
import shapely
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra

from build_state import OPEN_ROAD, Roads, read_towns, to_deg

DATA = Path(__file__).parent.parent / "data"
LARGE = 10000        # people: a town with a market, a hospital, a bank
OPPOSITE_M = 80      # the other side of a divided road is closer than this
CENT = 100           # times are kept in hundredths of a minute
SAME, SAME_MIN = 1.02, 1  # another way that takes this much longer is not worth keeping: 2%, or a minute to leave a town
TRIALS = 24
LEAST = 1000         # people left far, to say that a road is delicate
sys.path.insert(0, str(DATA.parent))


def closable(roads, state, pieces):
    """{segment: (section, from metre, to metre)} for the roads where a notice can be, both sides."""
    found = {}
    for i, name in enumerate(state["sections"]):
        m, line = 0, []
        for red in pieces[name]:
            s = roads.index[red]
            if roads.kind[s] in OPEN_ROAD:
                found[s] = (i, m, m + roads.metres[s])
                line.append(s)
            m += roads.metres[s]
    ours = [s for s in found if roads.one_way[s]]
    tree = shapely.STRtree(roads.lines[ours])
    heading = np.array([np.subtract(roads.at[b], roads.at[a]) for a, b in roads.ends])
    opposite = 0
    for s in range(len(roads.ends)):
        if s in found or not roads.one_way[s] or roads.kind[s] not in OPEN_ROAD:
            continue
        middle = shapely.line_interpolate_point(roads.lines[s], .5, normalized=True)
        near = [ours[i] for i in tree.query(middle, predicate="dwithin", distance=OPPOSITE_M)
                if roads.toll[ours[i]] == roads.toll[s] and heading[ours[i]] @ heading[s] < 0]
        if near:
            other = min(near, key=lambda k: shapely.distance(roads.lines[k], middle))
            found[s] = found[other]
            opposite += 1
    print(f"{len(found)} segments can be closed, {opposite} of them on the other side of a divided road")
    return found


class Reduced:
    """The network of some usable segments, without what a closure cannot change."""

    def __init__(self, roads, usable, closes, homes, large):
        self.homes = homes                              # [[(node, minutes), ...], ...] of each place
        self.closes = {s: c for s, c in closes.items() if usable[s]}
        free = defaultdict(dict)                        # node -> {node: minutes}, without the closable roads
        self.joined = defaultdict(list)                 # node -> [closable segment, ...]
        for s, (a, b) in enumerate(roads.ends):
            if not usable[s] or a == b:
                continue
            if s in self.closes:
                self.joined[a].append(s)
                self.joined[b].append(s)
            elif roads.minutes[s] < free[a].get(b, 1e9):
                free[a][b] = free[b][a] = float(roads.minutes[s])
        fixed = set(self.joined) | set(large)
        hosts = defaultdict(dict)                       # node -> {place: minutes}
        for place, ends in enumerate(homes):
            for node, minutes in ends:
                hosts[node][place] = min(minutes, hosts[node].get(place, 1e9))

        def move(node, to, minutes):
            for place, t in hosts.get(node, {}).items():
                hosts[to][place] = min(t + minutes, hosts[to].get(place, 1e9))

        ends = [n for n in free if len(free[n]) == 1 and n not in fixed]
        while ends:                                     # dead ends: their places move to where they begin
            node = ends.pop()
            if len(free[node]) != 1:
                continue
            (other, minutes), = free.pop(node).items()
            del free[other][node]
            move(node, other, minutes)
            hosts.pop(node, None)
            if len(free[other]) == 1 and other not in fixed:
                ends.append(other)
        for node in [n for n in free if len(free[n]) == 2 and n not in fixed]:
            if len(free[node]) != 2:
                continue
            (a, x), (b, y) = free.pop(node).items()     # a road without crossings: its places move to both ends
            del free[a][node], free[b][node]
            move(node, a, x)
            move(node, b, y)
            hosts.pop(node, None)
            if x + y < free[a].get(b, 1e9):
                free[a][b] = free[b][a] = x + y

        on_road = {n for ends in homes for n, _ in ends} & set(self.joined)
        self.keep = {n for n in fixed if free.get(n) or hosts.get(n) or n in large or n in on_road
                     or len(self.joined[n]) != 2 or len({self.closes[s][0] for s in self.joined[n]}) > 1}
        self.links, self.doors = [], [{} for _ in homes]
        for node in self.keep:
            for place, t in hosts.get(node, {}).items():
                self.doors[place][node] = t
            self.links += [(node, other, m, None) for other, m in free.get(node, {}).items() if other in fixed and node < other]
        self._cells(free, fixed, hosts)
        self._chains(roads)

    def _cells(self, free, fixed, hosts):
        """Each group of local roads between closable ones becomes the quickest ways across it."""
        seen = set()
        for start in free:
            if start in seen or start in fixed:
                continue
            cell, stack = {start}, [start]
            while stack:
                for other in free[stack.pop()]:
                    if other not in fixed and other not in cell:
                        cell.add(other)
                        stack.append(other)
            seen |= cell
            doors = sorted({o for n in cell for o in free[n] if o in fixed})
            if not doors:
                continue
            places = sorted({p for n in cell for p in hosts.get(n, ())})
            row = {p: i for i, p in enumerate(places)}
            across, home = np.full((len(doors), len(doors)), np.inf), np.full((len(places), len(doors)), np.inf)
            number = {n: i for i, n in enumerate(doors)}
            for k, door in enumerate(doors):
                best, done, queue = {door: 0.0}, set(), [(0.0, door)]
                while queue:
                    t, node = heapq.heappop(queue)
                    if node in done:
                        continue
                    done.add(node)
                    if node != door and node in fixed:
                        across[k, number[node]] = t
                        continue
                    if node != door:
                        for p, more in hosts.get(node, {}).items():
                            home[row[p], k] = min(home[row[p], k], t + more)
                    for other, more in free[node].items():
                        if (other in cell or other in fixed) and t + more < best.get(other, 1e18) and (node != door or other in cell):
                            best[other] = t + more
                            heapq.heappush(queue, (t + more, other))
            across = np.fmin(across, across.T)
            whole = across.copy()
            np.fill_diagonal(whole, 0)
            for v in range(len(doors)):                 # the quickest between doors, also through other doors
                whole = np.fmin(whole, whole[:, v, None] + whole[None, v])
            kept = np.where(np.eye(len(doors), dtype=bool), 0, np.inf)
            for i, j in np.argwhere(np.triu(across < np.inf, 1))[np.argsort(across[np.triu(across < np.inf, 1)], kind="stable")]:
                t = across[i, j]
                if kept[i, j] > t * SAME:               # from the shortest: what the previous ones already solve is not kept
                    self.links.append((doors[i], doors[j], float(t), None))
                    kept = np.fmin(kept, np.fmin(kept[:, i, None] + t + kept[None, j], kept[:, j, None] + t + kept[None, i]))
            for p, times in zip(places, home):
                solved = np.full(len(doors), np.inf)
                for k in np.argsort(times, kind="stable"):
                    if times[k] == np.inf:
                        break
                    if solved[k] > times[k] + SAME_MIN:
                        self.doors[p][doors[k]] = min(float(times[k]), self.doors[p].get(doors[k], 1e9))
                        solved = np.fmin(solved, times[k] + whole[k])

    def _chains(self, roads):
        """The closable roads, joined between the points where something else begins."""
        used = set()
        for node in self.keep:
            for s in self.joined.get(node, ()):
                if s in used:
                    continue
                here, minutes, section, low, high = node, 0.0, self.closes[s][0], 1e12, -1.0
                while True:
                    used.add(s)
                    a, b = roads.ends[s]
                    here = b if here == a else a
                    minutes += float(roads.minutes[s])
                    low, high = min(low, self.closes[s][1]), max(high, self.closes[s][2])
                    if here in self.keep:
                        break
                    s, = [k for k in self.joined[here] if k != s]
                if here != node:
                    self.links.append((node, here, minutes, (section, low, high)))

    def pack(self, towns):
        """Only what can be reached from a large town, with small numbers instead of nodes."""
        around = defaultdict(set)
        for a, b, *_ in self.links:
            around[a].add(b)
            around[b].add(a)
        number, stack = {}, [n for nodes in towns for n in nodes]
        while stack:
            node = stack.pop()
            if node not in number:
                number[node] = len(number)
                stack += around[node]
        links = [(number[a], number[b], round(m * CENT), *(map(round, c) if c else (-1, 0, 0)))
                 for a, b, m, c in self.links if a in number]
        doors = [sorted((number[n], round(t * CENT)) for n, t in d.items() if n in number) for d in self.doors]
        return {"nodes": len(number), "links": packed("i", links), "towns": [sorted({number[n] for n in nodes}) for nodes in towns],
                "doors": packed("i", [x for d in doors for x in d]), "count": packed("B", [(len(d),) for d in doors])}


def packed(kind, rows):
    numbers = array(kind, [v for column in zip(*rows) for v in column])  # by columns: it takes less
    return base64.b64encode(zlib.compress(numbers.tobytes(), 9)).decode()


def compare(roads, state, closes, nets, places, large):
    """Close roads at random and look for any difference with the whole network."""
    from tramo.reach import Reach
    reach, dice = Reach(DATA / "reach.json"), random.Random(8)
    ids, number = list(state["sections"]), {n: i for i, n in enumerate(roads.at)}
    a, b = (np.array([number[e[i]] for e in roads.ends]) for i in (0, 1))
    trials = []
    for k in range(TRIALS):  # a point, a stretch, or two at the same time
        picks = [dice.choice([i for i, s in enumerate(ids) if not state["sections"][s]["minor"]]) for _ in range(1 + (k % 3 == 2))]
        trials.append([(ids[i], *sorted(dice.uniform(0, state["sections"][ids[i]]["metres"]) for _ in range(1 + (k % 3 == 1)))) for i in picks])
    worst, moved = 0, 0
    for paved, usable, homes in nets:
        for trial in trials:
            pieces = [(t[0], t[1], t[-1], False) for t in trial]
            shut = {s for s, (i, low, high) in closes.items() for name, start, end, _ in pieces
                    if ids[i] == name and low <= end and start <= high}
            # The engine closes whole links, and the two sides of a divided road are cut at different points: until both
            # close the same metres, each one also closes what the other did.
            while True:
                spans = {span for name, start, end, _ in pieces for span in reach.spans(paved, name, start, end)}
                more = {s for s, (i, low, high) in closes.items() if any(i == j and low >= x - 1 and high <= y + 1 for j, x, y in spans)}
                if more <= shut:
                    break
                shut |= more
                pieces = sorted({(ids[i], (low + high) / 2, (low + high) / 2, False) for i, low, high in (closes[s] for s in shut)})
            use = np.array([u and s not in shut for s, u in enumerate(usable)])
            n = len(number)
            rows, cols = np.concatenate([a[use], b[use]]), np.concatenate([b[use], a[use]])
            times = np.concatenate([roads.minutes[use]] * 2)
            order = np.lexsort((-times, cols, rows))
            graph = coo_matrix((np.maximum(times[order], 1e-9), (rows[order], cols[order])), (n, n))
            graph = smallest(graph)
            real = dijkstra(graph, directed=True, indices=sorted({number[x] for nodes in large[paved] for x in nodes}), min_only=True)
            mine = reach.times(paved, pieces)
            for place, ends in enumerate(homes):
                truth = min((real[number[x]] + t for x, t in ends), default=np.inf)
                if np.isinf(truth) != (mine[place] is None):
                    raise SystemExit(f"{places[place]['called']} is {truth} and not {mine[place]} with {trial}")
                if mine[place] is not None:
                    worst = max(worst, abs(truth - mine[place]))
            moved += sum(x != y for x, y in zip(mine, reach.times(paved, [])))
    print(f"{TRIALS} closures compared twice with the whole network, {moved} towns moved, worst difference {worst:.2f} min")
    if worst > 2:
        raise SystemExit("The reduced network is not good enough.")


def weak_points():
    """[(section, from metre, to metre, people), ...]: how many are left far if each piece of road is closed."""
    from tramo.reach import Reach
    reach, found = Reach(DATA / "reach.json"), []
    for i, name in enumerate(reach.sections):
        cuts = sorted({m for paved in (False, True) for _, low, high in reach.spans(paved, name, 0, 1e9) for m in (low, high)})
        for low, high in zip(cuts, cuts[1:]):
            far = reach.after([(name, (low + high) / 2, (low + high) / 2)]) if high - low > 1 else None
            people = far["paved"]["people"] if far else 0
            if people >= LEAST:
                if found and found[-1][0] == i and found[-1][2:] == (low, people):
                    low = found.pop()[1]
                found.append((i, low, high, people))
    return found


def smallest(graph):
    """Of several segments between two nodes, the quickest one."""
    key = graph.row.astype(np.int64) * graph.shape[1] + graph.col
    order = np.lexsort((graph.data, key))
    first = order[np.r_[True, np.diff(key[order]) > 0]]
    return coo_matrix((graph.data[first], (graph.row[first], graph.col[first])), graph.shape).tocsr()


def main():
    began, source = time.time(), Path(sys.argv[1])
    state = json.loads((DATA / "state.json").read_text(encoding="utf-8"))
    db = sqlite3.connect(f"file:{source.as_posix()}?mode=ro", uri=True)
    roads = Roads(db)
    towns = read_towns(db, source.with_name("people-2020.json"))
    by_loc = {t["loc"]: t for t in towns}
    for loc, red in db.execute("SELECT ID_LOC, ID_RED FROM tred_localidad"):
        if loc in by_loc and red in roads.index:
            by_loc[loc]["segments"].append(roads.index[red])
    known = {p["town"]: p["name"] for p in state["places"]} | {"071010001": "Tuxtla"}
    places = [t for t in towns if t["people"] and t["segments"] and t["id"][:2] == "07"]
    cities = [t for t in towns if t["people"] >= LARGE and t["segments"]]
    closes = closable(roads, state, json.loads(source.with_name("sections.json").read_text(encoding="utf-8")))
    print(f"{len(places)} places, {len(cities)} towns with {LARGE} people, {time.time() - began:.0f} s")

    packs, nets, large = {}, [], {}
    for name, usable in (("any", [True] * len(roads.ends)), ("paved", [not u for u in roads.unpaved])):
        paved = name == "paved"
        homes = [[(n, float(roads.minutes[s]) / 2) for s in t["segments"] if usable[s] for n in roads.ends[s]] for t in places]
        # A large town is reached at any street of its centre, paved or not.
        large[paved] = [sorted({n for s in t["segments"] for n in roads.ends[s]}) for t in cities]
        net = Reduced(roads, usable, closes, homes, {n for nodes in large[paved] for n in nodes})
        packs[name] = net.pack(large[paved])
        nets.append((paved, usable, homes))
        print(f"{name}: {packs[name]['nodes']} nodes, {len(net.links)} links, "
              f"{sum(map(len, net.doors))} doors, {time.time() - began:.0f} s")
    lon, lat = to_deg(*np.array([t["xy"] for t in places]).T)
    result = {
        "source": "INEGI, Red Nacional de Caminos 2026 y Censo 2020", "sections": "\n".join(state["sections"]),
        "towns": [known.get(t["id"], t["called"]) for t in cities],
        "names": "\n".join(known.get(t["id"], t["called"]) for t in places), "ids": "\n".join(t["id"][2:] for t in places),
        "people": packed("i", [(t["people"],) for t in places]),
        "points": packed("i", [(round(x * 1e4), round(y * 1e4)) for x, y in zip(lon, lat)]), **packs}
    save(result)
    print(f"{time.time() - began:.0f} s")
    compare(roads, state, closes, nets, places, large)
    weak = weak_points()
    save({**result, "weak": packed("i", weak)})
    print(f"{sum(high - low for _, low, high, _ in weak) / 1000:.0f} km of road leave {LEAST} people far if they close; "
          f"{(DATA / 'reach.json').stat().st_size / 1e6:.2f} MB, {time.time() - began:.0f} s")


def save(result):
    (DATA / "reach.json").write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
