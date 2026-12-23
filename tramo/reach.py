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
NAMED = 4         # towns that are named in a text, the largest ones
SHOWN = 400       # towns on the map, the largest ones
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
        road of the map reaches. `towns`: each one, the largest first, with the minutes to its large town before
        and after. If it has a paved road, `dirt` are the minutes with dirt roads; if not, all of them have.
        """
        return self._after(tuple(sorted(self._pieces(pieces))))

    @lru_cache(maxsize=64)
    def _after(self, pieces):
        by_any, by_paved = (net.without(net.closed(pieces)) for net in (self._any, self._paved))
        paved, dirt, alone, towns = [], [], [], []

        def far(before, now):
            return before and (not now or now[0] - before[0] >= FAR)

        for place in sorted(by_any.keys() | by_paved.keys(), key=lambda p: -self.people[p]):
            before, usual = self._any.usual(place), self._paved.usual(place)
            now, then = by_any.get(place, before), by_paved.get(place, usual)
            for found, is_one in ((paved, far(usual, then)), (dirt, far(before, now)), (alone, before and not now)):
                if is_one:
                    found.append(place)
            if far(usual, then) or far(before, now):
                a, b = (usual, then) if usual else (before, now)
                towns.append({"name": self.names[place], "people": self.people[place], "point": self.points[place],
                              "paved": bool(usual), "town": self.towns[a[1]], "before": round(a[0]),
                              "after": b and round(b[0]), "after_town": b and self.towns[b[1]],
                              "dirt": round(now[0]) if usual and now else None})
        if not towns:
            return None

        def total(places):
            return {"people": sum(self.people[p] for p in places), "places": len(places)}

        return {"paved": total(paved), "any": total(dirt), "towns": towns[:SHOWN],
                "alone": {**total(alone), "names": [self.names[p] for p in alone[:NAMED]]}}

    # To compare it with the whole network

    def spans(self, paved, section, start, end):
        net = self._paved if paved else self._any
        return [net.links[i][3:] for i in net.closed(self._pieces([(section, start, end)]))]

    def times(self, paved, pieces):
        net = self._paved if paved else self._any
        now = net.without(net.closed(self._pieces(pieces)))
        return [(best := now.get(p, net.usual(p))) and best[0] for p in range(len(self.names))]
