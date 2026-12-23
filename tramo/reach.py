"""Who is left far from everything when a road closes.

For each town of Chiapas, the time to its nearest town of 10,000 people or more
(a market, a hospital, a bank), before and after closing any point, any stretch or
several at once. Twice: only by paved roads and also by dirt roads, because
nobody knows if a dirt road can be used that day.

It is a calculation with INEGI's map and the 2020 census. It never says that a
town is cut off: only an authority can say that. The data comes from
scripts/build_reach.py.
"""
import base64
import heapq
import json
import zlib
from array import array
from collections import defaultdict
from functools import lru_cache

from tramo.config import ROOT

CENT = 100
FAR = 20          # more minutes than usual, to say that a town is left far
NAMED = 4         # towns that are named, the largest ones
DOTS = 400        # towns on the map, the largest ones
STREET_M = 300    # a notice on a town street, which cannot be closed here, is taken to the road this close


def unpack(text, columns, kind="i"):
    """The rows of a table that was kept by columns."""
    numbers = array(kind, zlib.decompress(base64.b64decode(text)))
    size = len(numbers) // columns
    return list(zip(*(numbers[i * size:(i + 1) * size] for i in range(columns))))


class Net:
    """The roads between towns: which one is the nearest large town, and what changes without some of them."""

    def __init__(self, data):
        self.links, self.next, self.on = unpack(data["links"], 6), [[] for _ in range(data["nodes"])], defaultdict(list)
        for i, (a, b, time, section, low, high) in enumerate(self.links):
            self.next[a].append((b, time, i))
            self.next[b].append((a, time, i))
            if section >= 0:
                self.on[section].append((low, high, i))
        rows = iter(unpack(data["doors"], 2))
        self.doors = [[next(rows) for _ in range(n)] for n, in unpack(data["count"], 1, "B")]
        self.time, self.town, self._by = {}, {}, {}
        starts = [(0, node, town, None) for town, nodes in enumerate(data["towns"]) for node in nodes]
        self._spread(starts, self.time, self.town, self._by)
        self._below, self._homes = defaultdict(list), defaultdict(set)
        for node, link in self._by.items():
            if link is not None:
                a, b = self.links[link][:2]
                self._below[a if node == b else b].append(node)
        for place, doors in enumerate(self.doors):
            for node, _ in doors:
                self._homes[node].add(place)

    def _spread(self, queue, time, town, by=None, only=None, closed=()):
        heapq.heapify(queue)
        while queue:
            now, node, name, link = heapq.heappop(queue)
            if node in time:
                continue
            time[node], town[node] = now, name
            if by is not None:
                by[node] = link
            for other, more, i in self.next[node]:
                if other not in time and i not in closed and (only is None or other in only):
                    heapq.heappush(queue, (now + more, other, name, i))

    def closed(self, pieces):
        """The links that some pieces of road [(section, from metre, to metre), ...] leave without use."""
        found = set()
        for section, start, end in pieces:
            on = self.on.get(section, ())
            hit = [i for low, high, i in on if low <= end and start <= high]
            if not hit and on:  # a town street in the middle of the section: the road next to it, if it is close
                gap, i = min((max(low - end, start - high), i) for low, high, i in on)
                hit = [i] if gap < STREET_M else []
            found.update(hit)
        return frozenset(found)

    def _best(self, place, time, town):
        """(minutes, large town) of a place, or None without a road."""
        found = min(((time[node] + more, town[node]) for node, more in self.doors[place] if node in time), default=None)
        return found and (found[0] / CENT, found[1])

    def usual(self, place):
        return self._best(place, self.time, self.town)

    def without(self, closed):
        """{place: (minutes, large town) or None} for the places whose time may change."""
        lost, stack = set(), [n for i in closed for n in self.links[i][:2] if self._by.get(n) == i]
        while stack:  # everything that hangs from a closed road
            node = stack.pop()
            if node not in lost:
                lost.add(node)
                stack += self._below[node]
        time, town = {}, {}
        self._spread([(self.time[o] + more, node, self.town[o], i) for node in lost for o, more, i in self.next[node]
                      if o not in lost and o in self.time and i not in closed], time, town, only=lost, closed=closed)
        found = {}
        for place in set().union(*(self._homes[n] for n in lost)):
            now = {node: (time, town) if node in lost else (self.time, self.town) for node, _ in self.doors[place]}
            best = min(((now[node][0][node] + more, now[node][1][node]) for node, more in self.doors[place]
                        if node in now[node][0]), default=None)
            found[place] = best and (best[0] / CENT, best[1])
        return found


class Reach:
    """Every town of Chiapas, and what a closure changes for it."""

    def __init__(self, path=ROOT / "data" / "reach.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        self.names, self.ids, self.towns = data["names"].split("\n"), data["ids"].split("\n"), data["towns"]
        self.people = [n for n, in unpack(data["people"], 1)]
        self.points = [[x / 1e4, y / 1e4] for x, y in unpack(data["points"], 2)]
        self.sections = data["sections"].split("\n")
        self._number = {name: i for i, name in enumerate(self.sections)}
        self._any, self._paved = Net(data["any"]), Net(data["paved"])
        # [(section, from metre, to metre, people left far if it closes there), ...]
        self.weak = [(self.sections[i], *rest) for i, *rest in unpack(data["weak"], 4)] if "weak" in data else []

    def _pieces(self, pieces):
        return [(self._number[section], start, end) for section, start, end, *_ in pieces]

    def after(self, pieces):
        """Who is left far if some pieces of road [(section, from metre, to metre, ...), ...] are closed, or None.

        `paved`: how many people and towns, without dirt roads. `any`: also with them. `alone`: the ones that no
        road of the map reaches. `towns`: the largest ones, with the minutes to their large town before and after.
        """
        return self._after(tuple(sorted(self._pieces(pieces))))

    @lru_cache(maxsize=500)
    def _after(self, pieces):
        by_any, by_paved = (net.without(net.closed(pieces)) for net in (self._any, self._paved))
        far, dirt, alone = [], [], []
        for place in by_any.keys() | by_paved.keys():
            before = self._any.usual(place)
            now = by_any.get(place, before)
            if before and not now:
                alone.append(place)
            if before and (not now or now[0] - before[0] >= FAR):
                dirt.append(place)
            paved = self._paved.usual(place)
            then = by_paved.get(place, paved)
            if paved and (not then or then[0] - paved[0] >= FAR):
                far.append((place, paved, then, now))
        if not (far or dirt):
            return None
        people = self.people

        def total(places):
            places = list(places)
            return {"people": sum(people[p] for p in places), "places": len(places)}

        far.sort(key=lambda f: -people[f[0]])
        alone.sort(key=lambda p: -people[p])
        dots = sorted({f[0] for f in far} | set(dirt), key=lambda p: -people[p])[:DOTS]
        return {"paved": total(f[0] for f in far), "any": total(dirt),
                "alone": {**total(alone), "names": [self.names[p] for p in alone[:NAMED]]},
                "towns": [{"name": self.names[p], "people": people[p], "town": self.towns[paved[1]], "before": round(paved[0]),
                           "after": then and round(then[0]), "after_town": then and self.towns[then[1]],
                           "dirt": round(now[0]) if now else None} for p, paved, then, now in far[:NAMED]],
                "points": [[*self.points[p], people[p]] for p in dots]}

    # To compare it with the whole network

    def spans(self, paved, section, start, end):
        net = self._paved if paved else self._any
        return [net.links[i][3:] for i in net.closed(self._pieces([(section, start, end)]))]

    def times(self, paved, pieces):
        net = self._paved if paved else self._any
        now = net.without(net.closed(self._pieces(pieces)))
        return [(best := now.get(p, net.usual(p))) and best[0] for p in range(len(self.names))]
