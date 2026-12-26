"""The places Tramo reaches, from Tuxtla or from any other of them, and the network of roads that gets there.

A trip is a list of road sections, and trips share them: what happens on one
section affects everyone who goes through it. The data comes from
scripts/build_state.py.

The trips from Tuxtla are worked out beforehand and are called like the place
where they end: "pichucalco". The others are found on the network when somebody
asks for them, and say both: "tapachula--comitan", "pichucalco--tuxtla".
"""
import heapq
import json
import math
import re
import unicodedata
import zlib
from collections import defaultdict
from difflib import get_close_matches
from functools import lru_cache

from tramo.config import ROOT
from tramo.coverage import Coverage
from tramo.kilometre import Road, find_kms, metres_between
from tramo.mountains import Mountains
from tramo.reach import Reach
from tramo.rivers import Rivers

RELIEF = 160          # steps of the relief of a trip
SMALL_RELIEF = 32     # steps of the one in the list of places
AROUND_M = 500        # road shown at each side of a notice about one point
REALLY_OTHER = .7     # another way is offered if it shares less than this with the usual one
GAP_MIN = 15          # between two towns of a way, unless they are municipal seats
WEAK = 15000, 5000, 1000  # people left far if a road closes there: three widths on the map of the state
NEAR_DEG = .04        # about 4 km: closer than this, a way "goes through" a town
TOUCH_M = 3000        # further than this from a road, nobody is pointing at it
TO = "--"             # between the two places of a trip that does not start in Tuxtla
ELSEWHERE_M = 3000    # two parts of a road that follow one another are closer than this at the kilometre they share
AT_TOWN = 1.5         # kilometres: a stretch that ends this near a town ends in it
SIDE_M, EDGE = 150, .002  # the two sides of a divided road run closer than this, in metres and in degrees
APART_M = 3000        # and the same kilometre can be this far on each side, because each one was measured on its own
TRIED, SLOWER = 4, 1.6  # to offer other ways: the longest sections avoided one by one, and how much longer they can take


class UnknownPlace(ValueError):
    """Shown to the editor, so the messages are in Spanish."""


def fold(text):
    """'  Ocozocoautla de Espinosa.' and 'ocozocoautla de espinosa' are the same."""
    text = unicodedata.normalize("NFD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def both(a, b):
    """'Pichucalco e Ixtacomitán'"""
    return f"{a} {'e' if re.match(r'h?i(?!e)', fold(b)) else 'y'} {b}"


class Places(dict):
    """The trips by their id. The ones from Tuxtla are always here, and they are the only ones in a list of all."""

    def __init__(self, places, between):
        super().__init__(places)
        self.between = between

    def __missing__(self, key):
        return self.between(key)

    def __contains__(self, key):
        try:
            return bool(self[key])
        except KeyError:
            return False


class Trips:
    def __init__(self, path=ROOT / "data" / "state.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        self.mountains, self.reach = Mountains(path.with_name("heights.json")), Reach(path.with_name("reach.json"))
        self.municipalities = json.loads(path.with_name("municipalities.json").read_text(encoding="utf-8"))
        self.coverage, self.rivers = Coverage(path.with_name("signal.json")), Rivers(path.with_name("rivers.json"))
        self.all, self.sections, self.credits = data["places"], data["sections"], data["credits"]
        self.by_id = Places({p["id"]: p for p in self.all}, self._between)
        self.lengths = {s["id"]: s["metres"] for s in self.sections.values()}
        self.edition = f"{zlib.crc32(json.dumps(self.lengths).encode()):x}"  # it changes if the roads are cut in another way
        self.roads = {s["id"]: Road(s["line"], s["metres"], s["posts"]) for s in self.sections.values()}
        # Municipalities so new that the weather service does not have them yet use a neighbour.
        self._forecast = {p["town"][:5]: p["forecast"] for p in self.all}
        self.highways, self.highway_names = defaultdict(list), {}
        for s in self.sections.values():
            if s["highway"] and s["posts"]:
                key = fold(s["highway"]).replace(" ", "-")
                self.highways[key].append(s["id"])
                self.highway_names.setdefault(key, s["highway"])
        self._next, self._any, self._users = defaultdict(list), defaultdict(list), defaultdict(set)
        for s in self.sections.values():
            a, b = s["ends"]
            for graph in (self._next, self._any):
                graph[a].append((b, s["cost"], s["id"]))
            # From other places, both sides of a motorway are the same road: a closure is told for the road.
            for graph in (self._any,) if s["one_way"] else (self._next, self._any):
                graph[b].append((a, s["cost"], "-" + s["id"]))
        for place in self.all:
            place["routes"] = [tuple(steps) for steps in place["routes"]]
            for step in place["routes"][0]:
                self._users[step.lstrip("-")].add(place["id"])
            place["node"] = self._ends(place["routes"][0][-1])[1]
        used = {step.lstrip("-") for p in self.all for way in p["routes"] for step in way}
        for sections in self.highways.values():  # if a kilometre is on both sides of a road, it is told with the one of the usual trips
            sections.sort(key=lambda s: s not in used)
        self._sides = defaultdict(list)  # each side of a divided road: (section, west, south, east, north)
        for s in self.sections.values():
            if s["one_way"] and not s["minor"]:
                lons, lats = zip(*s["line"])
                self._sides[s["road"], s["toll"]].append((s["id"], min(lons) - EDGE, min(lats) - EDGE, max(lons) + EDGE, max(lats) + EDGE))
        self.origin = self._ends(self.all[0]["routes"][0][0])[0]
        lon, lat = self.roads[(first := self.all[0]["routes"][0][0]).lstrip("-")].line[-1 if first[0] == "-" else 0]
        self.tuxtla = {"id": "tuxtla", "name": "Tuxtla", "region": "Metropolitana", "town": "071010001", "forecast": "07101",
                       "also": "Tuxtla Gutiérrez", "lon": lon, "lat": lat, "node": self.origin,
                       "people": max(t["people"] for s in self.sections.values() for t in s["towns"] if t["id"] == "071010001")}
        self.starts = {p["id"]: p for p in (self.tuxtla, *self.all)}
        self._numbers = {self._number(p): p for p in self.starts.values()}

    @lru_cache(maxsize=3000)
    def _between(self, key):
        """A trip that does not start in Tuxtla, from its id or its short one. As the others: its destination and its ways."""
        start, _, end = str(key).partition(TO)
        start, end = (self.starts.get(name) or self._numbers.get(name) for name in (start, end))
        if not start or not end or start is end:
            raise KeyError(key)
        if start is self.tuxtla:
            return self.by_id[end["id"]]
        place = {**end, "id": start["id"] + TO + end["id"], "from": start}
        if end is self.tuxtla:  # the ways back are the ones there
            return {**place, "routes": [tuple(s[1:] if s[0] == "-" else "-" + s for s in reversed(way)) for way in start["routes"]]}
        usual = self._way(start["node"], end["node"], frozenset())
        if not usual:
            raise KeyError(key)
        return {**place, "routes": [usual, *self._others(start["node"], end["node"], usual)]}

    def _others(self, start, end, usual):
        """The ways worth offering besides the usual one: they avoid one of its longest sections and are really different."""
        def minutes(steps):
            return sum(self.sections[s.lstrip("-")]["minutes"] for s in steps)

        found = []
        for step in sorted(usual, key=lambda s: -self.lengths[s.lstrip("-")])[:TRIED]:
            way = self._way(start, end, frozenset([step.lstrip("-")]))
            if way and minutes(way) <= SLOWER * minutes(usual) and all(self._shared(way, w) < REALLY_OTHER for w in (usual, *found)):
                found.append(way)
        return sorted(found, key=minutes)[:2]

    def start_of(self, place_id):
        """The place where a trip starts."""
        return self.by_id[place_id].get("from", self.tuxtla)

    def short(self, place_id):
        """The id of a trip in few letters, for the buttons of Telegram: '89--19'."""
        place = self.by_id[place_id]
        return TO.join(self._number(p) for p in (place["from"], place)) if "from" in place else place_id

    @staticmethod
    def _number(place):
        """The one of its municipality or, if it is not its seat, its own, from 200 on."""
        return str(place.get("number") or int(place["town"][2:5]))

    def called(self, place_id):
        """'Tuxtla a Pichucalco'"""
        return f"{self.start_of(place_id)['name']} a {self.by_id[place_id]['name']}"

    def journeys(self, ids):
        """'Tuxtla a Pichucalco, Bochil; Tapachula a Comitán'"""
        ends = {}
        for trip in ids:
            ends.setdefault(self.start_of(trip)["name"], []).append(self.by_id[trip]["name"])
        return "; ".join(f"{start} a {', '.join(names)}" for start, names in ends.items())

    def listed(self, mine):
        """Some trips, always in the same order: first the ones from Tuxtla."""
        return [t for t in self.by_id if t in mine] + sorted(t for t in mine if TO in t and t in self.by_id)

    def _ends(self, step):
        ends = self.sections[step.lstrip("-")]["ends"]
        return ends[::-1] if step[0] == "-" else ends

    # Ways

    @lru_cache(maxsize=800)
    def route(self, place_id, steps):
        """A way to a place as the page shows it: length, time, towns, relief and risk points."""
        return self._route(place_id, steps)

    def _route(self, place_id, steps):
        place, metres, minutes = self.by_id[place_id], 0, 0
        line, relief, towns, floods, slides, parts = [], [], {}, {}, [], []
        toll = dirt = 0
        for step in steps:
            s, back = self.sections[step.lstrip("-")], step[0] == "-"
            road, length = self.roads[s["id"]], s["metres"]

            def along(m):
                return metres + (length - m if back else m)

            def risk(point):
                """Where it is on the way, when you pass and whose forecast it has."""
                at, (lon, lat) = along(point["m"]), road.point_at(point["m"])
                return {"km": round(at / 1000, 1), "minutes": round(minutes + s["minutes"] * (at - metres) / length),
                        "lon": lon, "lat": lat, "forecast": self._forecast.get(point["in"], point["in"])}

            line += (s["line"][::-1] if back else s["line"])[bool(line):]
            heights = s["z"][::-1] if back else s["z"]
            relief += [(metres + length * i / (len(heights) - 1), z) for i, z in enumerate(heights)]
            for t in s["towns"]:
                if t["id"] not in towns or t["off"] < towns[t["id"]]["off"]:
                    at = along(t["m"])
                    lon, lat = road.point_at(t["m"])
                    towns[t["id"]] = {**t, "at": at, "minutes": minutes + s["minutes"] * (at - metres) / length,
                                      "lon": lon, "lat": lat}
            for f in s["floods"]:
                floods.setdefault((f["name"], f["water"]), {"name": f["name"], "water": f["water"], **risk(f)})
            slides += [risk(point) for point in s["slides"]]
            if not s["minor"]:
                parts.append({"id": s["id"], "name": s["name"], "km": round(metres / 1000, 1), "toll": s["toll"]})
            metres, minutes = metres + length, minutes + s["minutes"]
            toll, dirt = toll + length * s["toll"], dirt + s["dirt"]
        return {"steps": steps, "km": round(metres / 1000), "minutes": round(minutes),
                "toll_km": round(toll / 1000), "dirt_km": round(dirt / 1000), "line": line,
                "stops": self._stops(place, towns, line, metres, minutes), "relief": resample(relief, RELIEF),
                "floods": sorted(floods.values(), key=lambda f: f["km"]), "slides": sorted(slides, key=lambda s: s["km"]),
                "parts": parts, "signal": self.coverage.gaps(steps, self.lengths)}

    @lru_cache(maxsize=200)
    def hills(self, place_id, steps):
        """The mountains behind a way. Only for the page of a trip: they take as long as all the rest together."""
        way = self.route(place_id, steps)
        return self.mountains.beside(Road(way["line"], sum(self.sections[s.lstrip("-")]["metres"] for s in steps)))

    def _stops(self, place, towns, line, metres, minutes):
        """The towns that mark a way: the municipal seats and, in the gaps between them, the largest ones."""
        def stop(name, town, at, minute, lon, lat, people=0, seat=True):
            return {"name": name, "km": round(at / 1000, 1), "minutes": round(minute), "lon": lon, "lat": lat,
                    "forecast": self._forecast.get(town[:5], town[:5]), "people": people, "seat": seat}

        start = place.get("from", self.tuxtla)
        chosen = [stop(start["name"], start["town"], 0, 0, *line[0]),
                  stop(place["name"], place["town"], metres, minutes, *line[-1])]
        for t in sorted(towns.values(), key=lambda t: (not t["seat"], -t["people"])):
            if t["id"] not in (start["town"], place["town"]) and all(
                    abs(t["minutes"] - c["minutes"]) >= (4 if t["seat"] else GAP_MIN) for c in chosen):
                chosen.append(stop(t["name"], t["id"], t["at"], t["minutes"], t["lon"], t["lat"], t["people"], t["seat"]))
        return sorted(chosen, key=lambda s: s["km"])

    def usual(self, place_id):
        return self.route(place_id, self.by_id[place_id]["routes"][0])

    @lru_cache(maxsize=128)
    def _reached(self, closed, origin):
        """Cheapest way from a junction to the others without the closed sections: {node: (previous, step)}."""
        best, came, done, queue = {origin: 0}, {}, set(), [(0, origin)]
        graph = self._next if origin == self.origin else self._any
        while queue:
            cost, node = heapq.heappop(queue)
            if node in done:
                continue
            done.add(node)
            for other, more, step in graph[node]:
                if step.lstrip("-") not in closed and cost + more < best.get(other, 1e9):
                    best[other], came[other] = cost + more, (node, step)
                    heapq.heappush(queue, (cost + more, other))
        return came

    def detour(self, place_id, closed):
        """The best way to a place without some sections, or None if no road here gets there."""
        return self._way(self.start_of(place_id)["node"], self.by_id[place_id]["node"], frozenset(closed))

    def _way(self, origin, node, closed):
        came, steps = self._reached(closed, origin), []
        while node != origin:
            if node not in came:
                return None
            node, step = came[node]
            steps.append(step)
        return tuple(reversed(steps))

    def advised(self, place_id, closed=()):
        """The usual way or, if something on it is closed, the detour. The usual one too if there is no other."""
        usual = self.by_id[place_id]["routes"][0]
        if not set(closed).isdisjoint(s.lstrip("-") for s in usual):
            usual = self.detour(place_id, closed) or usual
        return self.route(place_id, usual)

    def options(self, place_id, closed=()):
        """The ways worth showing: the usual one, the best without closures and the really different ones."""
        usual, *others = self.by_id[place_id]["routes"]
        found = {usual: "usual"}
        if not set(closed).isdisjoint(s.lstrip("-") for s in usual):
            detour = self.detour(place_id, closed)
            if detour:
                found[detour] = "detour"
        for steps in others:
            if self._shared(steps, usual) < REALLY_OTHER:
                found.setdefault(steps, "other")
        return [{**self.route(place_id, steps), "mountains": self.hills(place_id, steps), "kind": kind, "name": name}
                for (steps, kind), name in zip(found.items(), self._named(place_id, tuple(found)))]

    @lru_cache(maxsize=5000)
    def _named(self, place_id, found):
        """The names of some ways. To compare them point by point is slow, and a closure needs it for many trips."""
        return names_of([self.route(place_id, steps) for steps in found], self.sections)

    def _shared(self, steps, others):
        lengths = {s.lstrip("-"): self.sections[s.lstrip("-")]["metres"] for s in steps}
        return sum(lengths.get(s.lstrip("-"), 0) for s in others) / sum(lengths.values())

    def crossing(self, sections, also=()):
        """Ids of the trips from Tuxtla whose usual way goes through some sections, and of the ones in `also`."""
        sections = set(sections)
        found = set().union(*(self._users.get(s, ()) for s in sections))
        return [p["id"] for p in self.all if p["id"] in found] + [
            t for t in self.listed(also) if TO in t and not sections.isdisjoint(s.lstrip("-") for s in self.by_id[t]["routes"][0])]

    def without(self, sections):
        """The trips that go through some sections and how many more minutes they take without them, or None
        if no other road here gets there. The ones that lose more go first."""
        def minutes(steps):
            return round(sum(self.sections[s.lstrip("-")]["minutes"] for s in steps))

        found = []
        for place in self.crossing(sections):
            other = self.detour(place, sections)
            found.append({"id": place, "name": self.by_id[place]["name"],
                          "more_minutes": other and minutes(other) - minutes(self.by_id[place]["routes"][0])})
        return sorted(found, key=lambda f: (f["more_minutes"] is not None, -(f["more_minutes"] or 0)))

    def trips_from(self, start="tuxtla"):
        """The ids of the trips that start in a place."""
        if start not in self.starts:
            raise KeyError(start)
        return [p["id"] for p in self.all] if start == "tuxtla" else [start + TO + end for end in self.starts if end != start]

    @lru_cache(maxsize=12)
    def index(self, start="tuxtla"):
        """What the list of places needs to know, and nothing else."""
        found = []
        for p in map(self.by_id.__getitem__, self.trips_from(start)):
            way = self._route(p["id"], p["routes"][0])
            found.append({**{k: p[k] for k in ("id", "name", "region", "also", "people", "lon", "lat", "kind") if k in p},
                          "km": way["km"], "minutes": way["minutes"], "toll": way["toll_km"] > 0,
                          "by": via(way, self.sections),
                          "relief": [z for _, z in resample([(km * 1000, z) for km, z in way["relief"]], SMALL_RELIEF)]})
        return found

    @lru_cache(maxsize=1)
    def network(self):
        """For the map of the state: every road of the usual trips as a thin line, where the Atlas says
        that they flood or that the hill falls, and where a closure leaves many people far."""
        floods, slides, weak = {}, [], []
        for key in self._users:
            section, road = self.sections[key], self.roads[key]
            for f in section["floods"]:
                point = road.point_at(f["m"])
                floods.setdefault((f["name"], f["water"], *(round(v, 2) for v in point)),
                                  {"name": f["name"], "water": f["water"], "point": point, "in": f["in"]})
            slides += [{"point": road.point_at(point["m"]), "in": point["in"]} for point in section["slides"]]
        for section, start, end, people in self.reach.weak:
            level = next(i for i, least in enumerate(WEAK) if people >= least)
            if section not in self._users:
                continue
            if weak and weak[-1][0] == section and weak[-1][2:] == [start, level]:  # the same width goes on
                weak[-1][2] = end
            else:
                weak.append([section, start, end, level])
        return {"sections": [{"id": s, "toll": self.sections[s]["toll"], "number": self.sections[s]["road"], "trips": len(users),
                              "line": thin(self.sections[s]["line"])} for s, users in self._users.items()],
                "floods": list(floods.values()), "slides": slides,
                "weak": [{"people": WEAK[level], "line": thin(self.roads[section].stretch(start, end))}
                         for section, start, end, level in sorted(weak, key=lambda w: -w[3])]}

    # Search

    @lru_cache(maxsize=1)
    def _names(self):
        return {name: p["id"] for p in reversed(self.all)
                for name in map(fold, (p["name"], *p["also"].split(","))) if name}

    @lru_cache(maxsize=1)
    def _words(self):
        """{"jaltenango": ["jaltenango"], "amatenango": ["amatenango del valle", ...]}: names and their long words."""
        words = {name: [name] for name in self._names()}
        for name in self._names():
            for word in name.split():
                if len(word) > 4:
                    words.setdefault(word, []).append(name)
        return words

    def trip_in(self, text):
        """The trip of 'de Tapachula a Comitán', or None if it does not name the two places."""
        for cut in re.finditer(r" a ", said := " " + re.sub(r"^de(sde)? ", "", fold(text)) + " "):
            ends = [self._start_named(part.strip()) for part in (said[:cut.start()], said[cut.end():])]
            if all(ends) and ends[0] != ends[1]:
                return self._between(TO.join(ends))["id"]
        return None

    def _start_named(self, name):
        return "tuxtla" if name in ("tuxtla", "tuxtla gutierrez") else self._names().get(name)

    def search(self, text, limit=6):
        """Places whose name is like the text, the closest first."""
        text, ranked = fold(text), {}
        if not text:
            return []
        for name, place in self._names().items():
            rank = (0 if name == text else 1 if name.startswith(text) else 2 if f" {text}" in name else
                    3 if len(text) > 2 and (text in name or f" {name} " in f" {text} ") else None)
            if rank is not None:
                ranked[place] = min(rank, ranked.get(place, 9))
        if not ranked:  # a typo
            for i, word in enumerate(get_close_matches(text, self._words(), limit, .7)):
                for name in self._words()[word]:
                    ranked.setdefault(self._names()[name], i)
        return sorted(ranked, key=lambda p: (ranked[p], fold(self.by_id[p]["name"])))[:limit]

    # Notices

    @lru_cache(maxsize=1)
    def roads_for_notices(self):
        """Roads and their parts, for the editor to choose where a notice is."""
        def part(section):
            span = self.roads[section].span
            return {"id": section, "name": self.sections[section]["name"], "kms": [round(km, 1) for km in span] if span else None}

        roads = [{"id": key, "name": name, "parts": sorted(map(part, self.highways[key]), key=lambda p: p["kms"])}
                 for key, name in self.highway_names.items()]
        listed = {s for sections in self.highways.values() for s in sections}
        roads += [{"id": s["id"], "name": s["name"], "parts": [part(s["id"])]} for s in self.sections.values()
                  if s["id"] not in listed and not s["minor"]]
        return sorted(roads, key=lambda r: [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", fold(r["name"]))])

    def cover(self, ref, km_from=None, km_to=None):
        """The pieces of road of a notice: [(section, from metre, to metre, approximate), ...].

        `ref` is a section or, if there are kilometres, a whole road.
        """
        sections = self.highways.get(ref) or ([ref] if ref in self.sections else [])
        if not sections:
            raise UnknownPlace("Esa carretera no existe.")
        if km_from is None:
            if ref in self.highways:
                raise UnknownPlace("Escribe el kilómetro o elige una parte de la carretera.")
            return [(ref, 0, self.sections[ref]["metres"], False)]
        low, high = sorted((km_from, km_from if km_to is None else km_to))
        found = []
        for section in sections:
            road = self.roads[section]
            if road.span and road.span[0] <= high and low <= road.span[1]:
                ends = [road.metres_at(km) for km in (max(low, road.span[0]), min(high, road.span[1]))]
                found.append((section, *sorted(m for m, _ in ends), any(rough for _, rough in ends)))
        if not found:
            raise UnknownPlace("Ese kilómetro no está en los tramos que conocemos de esa carretera.")
        spans = sorted(self.roads[section].span for section, *_ in found)
        if any(a[1] - b[0] > 1 for a, b in zip(spans, spans[1:])) and not self._divided([section for section, *_ in found]):  # two parts with their own numbers
            raise UnknownPlace("Ese kilómetro se repite en esa carretera: elige la parte.")
        return found if low < high else found[:1]

    def _divided(self, sections):
        """Whether the parts of a road where a kilometre is repeated are only its two sides, which run together."""
        for i, a in enumerate(sections):
            for b in sections[i + 1:]:
                (a0, a1), (b0, b1) = self.roads[a].span, self.roads[b].span
                low, high = max(a0, b0), min(a1, b1)
                if high <= low:
                    continue
                spots = [road.point_at(road.metres_at((low + high) / 2)[0]) for road in (self.roads[a], self.roads[b])]
                if high - low <= 1:  # one follows the other, unless it is a short piece with the numbers of somewhere else
                    if metres_between(*spots) > ELSEWHERE_M:
                        return False
                    continue
                if not (self.sections[a]["one_way"] and self.sections[b]["one_way"]) or metres_between(*spots) > APART_M:
                    return False
        return True

    def both_sides(self, pieces):
        """The sections of a notice and, on a divided road, the ones of its other side at the same place: a notice is of the road."""
        found = [section for section, *_ in pieces]
        for section, start, end, *_ in pieces:
            s = self.sections[section]
            if not s["one_way"] or s["minor"]:
                continue
            steps = max(1, round((end - start) / 1000))
            for i in range(steps):
                lon, lat = self.roads[section].point_at(start + (end - start) * (i + .5) / steps)
                for other, west, south, east, north in self._sides[s["road"], s["toll"]]:
                    if other not in found and west <= lon <= east and south <= lat <= north:
                        at, away = self.roads[other].nearest(lon, lat)
                        if away < SIDE_M and SIDE_M < at < self.lengths[other] - SIDE_M:
                            found.append(other)
        return found

    def place(self, ref, km_from=None, km_to=None):
        """Where a notice goes on the map. A single kilometre also shows some road around it."""
        pieces = self.cover(ref, km_from, km_to)
        lines, point = [], None
        for section, start, end, _ in pieces:
            road = self.roads[section]
            if km_from is not None and point is None:
                point = road.point_at(road.metres_at(min(max(km_from, road.span[0]), road.span[1]))[0])
            if start == end:
                start, end = max(0, start - AROUND_M), min(road.metres, end + AROUND_M)
            lines.append(road.stretch(start, end))
        if km_to not in (None, km_from):  # the middle of a stretch: at its start there is a town where nothing happens
            half = sum(end - start for _, start, end, _ in pieces) / 2
            for section, start, end, _ in pieces:
                if half <= end - start:
                    point = self.roads[section].point_at(start + half)
                    break
                half -= end - start
        return {"lines": lines, "point": point, "approximate": any(rough for *_, rough in pieces),
                "sections": self.both_sides(pieces)}

    def where(self, ref, km_from=None, km_to=None):
        """'Federal 195, km 86+400, entre Pichucalco e Ixtacomitán', or 'Federal 195, entre Pichucalco y Solosuchiapa' if it
        is all the stretch from one town to another: nobody knows a road by the kilometres of its towns."""
        if km_from is None:
            return self.sections[ref]["name"]
        section = self.cover(ref, km_from, km_to)[0][0]
        highway = self.sections[section]["highway"]
        road = (highway or self.sections[section]["name"]).split(",")[0]
        text, towns = f"{road}, {km_text(km_from)}", self._towns_on(fold(highway).replace(" ", "-") if highway else None)
        if km_to not in (None, km_from):
            ends = [min(towns, key=lambda t: abs(t[0] - km), default=(math.inf, "")) for km in (km_from, km_to)]
            if ends[0][1] != ends[1][1] and all(abs(t[0] - km) <= AT_TOWN for t, km in zip(ends, (km_from, km_to))):
                return f"{road}, entre {both(ends[0][1], ends[1][1])}"
            return f"{text} a {km_text(km_to)}"
        before = max((t for t in towns if t[0] <= km_from), default=None)
        after = min((t for t in towns if t[0] > km_from), default=None)
        return f"{text}, entre {both(before[1], after[1])}" if before and after else text

    @lru_cache(maxsize=200)
    def _towns_on(self, highway):
        """[(km, name), ...] of the municipal seats on a road."""
        return sorted({t["name"]: (self.roads[s].km_at(t["m"]), t["name"]) for s in self.highways.get(highway, ())
                       for t in self.sections[s]["towns"] if t["seat"]}.values())

    def nearest(self, lon, lat):
        """The road of the network that is closest to a point: (section, metre), or None if there is none near."""
        wide, best = TOUCH_M / 111000, (TOUCH_M, None)
        for section, (west, south, east, north) in self._boxes().items():
            if west - wide <= lon <= east + wide and south - wide <= lat <= north + wide:
                metre, away = self.roads[section].nearest(lon, lat)
                best = min(best, (away, (section, metre)), key=lambda b: b[0])
        return best[1]

    @lru_cache(maxsize=1)
    def _boxes(self):
        return {key: (*map(min, zip(*s["line"])), *map(max, zip(*s["line"]))) for key, s in self.sections.items()}

    def at(self, section, metre):
        """A point of a road and how people would call it: by its kilometre, if there are posts."""
        road, where = self.roads[section], self.sections[section]["name"]
        if road.span:
            where = self.where(section, min(max(round(road.km_at(metre), 1), road.span[0]), road.span[1]))
        return {"where": where, "point": road.point_at(metre)}

    @lru_cache(maxsize=1)
    def forecast_codes(self):
        """Municipalities whose weather matters to some way."""
        return {point["forecast"] for p in self.all for steps in p["routes"] for way in [self.route(p["id"], steps)]
                for kind in ("stops", "floods", "slides") for point in way[kind]}

    def find(self, place_id, text):
        """Every point of a trip where the kilometre in a text can be."""
        kms = (find_kms(text) or find_kms("km " + text.strip()))[:1]
        found = []
        for km in kms:
            for step in self.by_id[place_id]["routes"][0]:
                section = step.lstrip("-")
                if self.roads[section].metres_at(km):
                    found.append({"km": km, "section": section, "name": self.where(section, km), **self.place(section, km)})
        return kms, found


def km_text(km):
    metres = round(km * 1000)
    return f"km {metres // 1000}" + (f"+{metres % 1000:03}" if metres % 1000 else "")


def thin(line, tolerance=.0012):
    """A line with fewer points, never further than about 130 m from the real one (Douglas-Peucker)."""
    keep, stack = {0, len(line) - 1}, [(0, len(line) - 1)]
    while stack:
        first, last = stack.pop()
        (x, y), (x2, y2) = line[first], line[last]
        dx, dy = x2 - x, y2 - y
        length = dx * dx + dy * dy
        worst, far = None, tolerance
        for i in range(first + 1, last):
            px, py = line[i][0] - x, line[i][1] - y
            t = max(0, min(1, (px * dx + py * dy) / length)) if length else 0
            off = ((px - t * dx) ** 2 + (py - t * dy) ** 2) ** .5
            if off > far:
                worst, far = i, off
        if worst:
            keep.add(worst)
            stack += [(first, worst), (worst, last)]
    return [[round(c, 4) for c in line[i]] for i in sorted(keep)]


def resample(points, steps):
    """[(metres, height), ...] at any distance -> [[km, height], ...] at regular ones."""
    total, found, i = points[-1][0], [], 0
    for n in range(steps + 1):
        at = total * n / steps
        while i < len(points) - 2 and points[i + 1][0] < at:
            i += 1
        (a, low), (b, high) = points[i], points[i + 1]
        found.append([round(at / 1000, 2), round(low + (high - low) * (at - a) / (b - a)) if b > a else round(low)])
    return found


def landmarks(way):
    """The seats people would use to describe a way: the largest ones that are not next to its ends."""
    far = min(45, way["minutes"] / 4)
    return sorted((s for s in way["stops"][1:-1] if s["seat"] and far <= s["minutes"] <= way["minutes"] - far),
                  key=lambda s: -s["people"])


def main_road(way, sections):
    """'la federal 195': the numbered free road with more kilometres of a way."""
    lengths = defaultdict(int)
    for step in way["steps"]:
        s = sections[step.lstrip("-")]
        if s["road"] and not s["toll"]:
            lengths[s["name"].split(",")[0]] += s["metres"]
    return f"la {max(lengths, key=lengths.get).lower()}" if lengths else "el camino directo"


def via(way, sections):
    """'Bochil y Pueblo Nuevo': two large towns, in the order they are reached."""
    if way["toll_km"] > .5 * way["km"]:
        return "la autopista"
    towns = sorted(landmarks(way)[:2], key=lambda s: s["km"])
    if len(towns) == 2:
        return both(*(t["name"] for t in towns))
    return towns[0]["name"] if towns else main_road(way, sections)


def names_of(ways, sections):
    """A short name for each way that tells it from the others: 'Por Bochil', 'Por la autopista'."""
    def passes(way, town):
        return any(abs(lon - town["lon"]) + abs(lat - town["lat"]) < NEAR_DEG for lon, lat in way["line"])

    names = []
    for way in ways:
        others = [w for w in ways if w is not way]
        town = next((s["name"] for s in landmarks(way) if not any(passes(w, s) for w in others)), None)
        toll, tolls = way["toll_km"], [w["toll_km"] for w in others]
        kind = "la autopista" if toll > 5 and toll >= max(tolls, default=0) else "la libre" if max(tolls, default=0) > 5 >= toll else None
        names.append("Por " + (town or kind or main_road(way, sections)))
    return [name if names.count(name) == 1 else f"{name}, {way['km']} km" for name, way in zip(names, ways)]
