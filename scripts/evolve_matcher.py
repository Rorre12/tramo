"""Find the weights of tramo/same.py by evolution, and write them to data/matcher.json.

There are few real closures told by many outlets, so the evolution learns from invented ones: a point of the real
network, a cause, and several texts about it written as the media write, that go through the same reader as the real
news. Half of the scenes are traps: two damages on one road, a text that others copy, outlets that do not agree.

Each generation keeps the best sets of weights and mixes and changes them. One that is very different always stays,
so that all of them do not end in the same corner. A false publication costs more than anything else.

    python scripts/evolve_matcher.py            # evolve and write
    python scripts/evolve_matcher.py --check    # only measure what is written, with scenes never seen
"""
import argparse
import json
import random
import sys
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from tramo import claims, same  # noqa: E402
from tramo.config import ROOT  # noqa: E402
from tramo.claims import apart  # noqa: E402
from tramo.kilometre import metres_between  # noqa: E402
from tramo.trips import Trips, both, km_text  # noqa: E402

NOW = 1796738400  # 8 December 2026, 6 a.m.
SCENES, PEOPLE, GENERATIONS = 220, 32, 22
STEP = {name: abs(value) * .3 for name, value in same.START.items()} | {"same": .02, "maybe": .1}
# No weight goes further than this from the first ones: what the invented scenes do not have, such as a week of
# different events in the whole state, must not turn a signal off.
LIMITS = {name: tuple(sorted((value * .6, value * 2))) for name, value in same.START.items()} | {"same": (.9, .995), "maybe": (.4, .7)}

CAUSE = {"slide": ("un derrumbe", "un deslizamiento de tierra", "un deslave"), "sink": ("un hundimiento", "un socavón", "el colapso de la carpeta asfáltica"),
         "flood": ("una inundación", "el desbordamiento de un arroyo"), "crash": ("un choque", "un accidente", "la volcadura de un tráiler"),
         "protest": ("un bloqueo de pobladores", "una protesta")}
ALIKE = {"slide": "sink", "sink": "slide", "flood": "slide", "crash": "crash", "protest": "protest"}
STATE = {"closed": ("cierre total a la circulación", "cerrada la circulación", "sin paso vehicular", "interrumpido el paso en ambos sentidos"),
         "one_lane": ("paso en un solo carril", "cierre parcial de la circulación", "reducción de carriles")}
WHO = ("Protección Civil informó que", "De acuerdo con la Guardia Nacional,", "Protección Civil municipal confirmó que", "", "", "Automovilistas reportaron que")
WHERE = {
    "km": ("en el kilómetro {km} de la carretera {road}", "en el km {km}, tramo {a}-{b}", "a la altura del kilómetro {km} de la vía {road}, en el tramo {a}–{b}",
           "en la carretera {road}, km {km}, a la altura de {site}"),
    "site": ("en el tramo {a}–{b}, a la altura de la comunidad {site}", "en la carretera {a}-{b}, cerca de la ranchería {site}"),
    "stretch": ("en la carretera {a}–{b}", "en la carretera que conecta a los municipios de {a} y {b}", "en el tramo carretero {b}-{a}"),
    "town": ("en la carretera, en el municipio de {a}", "en un tramo carretero de {b}"),
}
SAY = ("{who} hay {state} {where} debido a {cause}.", "{who} {cause} dejó {state} {where}.", "{who} se mantiene {state} {where}, a consecuencia de {cause}.",
       "{who} por {cause} se registra {state} {where}.")
TITLE = ("{cause} deja {state} {where}", "Reportan {state} {where}", "Lluvias afectan carreteras de Chiapas", "{state} por {cause} en {a}")
MORE = ("Las autoridades piden extremar precauciones y tomar rutas alternas.", "Personal de emergencia trabaja en la zona con maquinaria pesada.",
        "El Servicio Meteorológico Nacional prevé lluvias intensas para las próximas horas, que podrían provocar deslaves.",
        "Hasta el momento no se reportan personas lesionadas.", "Se recomienda manejar con luces encendidas y evitar viajar de noche.")
OUTLETS = [f"outlet {i}" for i in range(12)]


class Studio:
    """Invents closures on the real roads and the articles that tell them."""

    def __init__(self, trips, seed):
        self.trips, self.world, self.dice = trips, claims.map_of(trips), random.Random(seed)
        self.roads = [key for key, on in self.world.roads.items() if len(on) >= 3]
        self.long = [sum(trips.sections[s]["metres"] for s in trips.highways[key]) for key in self.roads]

    def event(self, road=None, near=None):
        """A point of a road between two of its towns, with a hamlet of the census beside it if there is one."""
        dice, world = self.dice, self.world
        for _ in range(400):
            key = road or dice.choices(self.roads, self.long)[0]
            section = dice.choice(self.trips.highways[key])
            low, high = self.trips.roads[section].span
            km = round(dice.uniform(low, high), 1)
            if km < 0:
                continue
            if near is not None and not 1.5 <= abs(km - near) <= 25:
                continue
            on = sorted((k, n) for n, k in world.roads[key].items() if n in world.codes)
            before, after = [t for t in on if t[0] <= km], [t for t in on if t[0] > km]
            if before and after and after[0][0] - before[-1][0] < 60 and world.on_road(key, km, km) and before[-1][1] != after[0][1]:
                ways = world.between(before[-1][1], after[0][1])  # what the towns say has to be true
                if ways and any(apart(way, world.on_road(key, km, km), self.trips) < 2000 for way in ways):
                    break
        else:  # there is no such point on that road: another one
            return self.event()
        a, b = before[-1][1], after[0][1]
        point = self.trips.place(key, km)["point"]
        names = [n for code in {world.codes[a], world.codes[b]} for n, same_name in world.towns.get(code, {}).items() for i in same_name
                 if n not in world.known and len(n) > 5 and metres_between(self.trips.reach.points[i], point) < 1800]
        cause = dice.choices(list(CAUSE), (5, 4, 2, 4, 2))[0]
        ends = self.trips.highway_names[key].split(", ")[-1].replace("Autopista ", "").replace("Carretera ", "")
        return {"road": key, "km": km, "a": self.name(a), "b": self.name(b), "point": point, "cause": cause,
                "site": dice.choice(names).title() if names else f"Rancho {dice.choice(['El Amparito', 'Las Delicias', 'San Judas', 'El Mirador', 'La Herradura'])}",
                "title": ends if "(" not in ends else f"{self.name(a)} - {self.name(b)}", "status": dice.choices(("closed", "one_lane"), (4, 1))[0]}

    def name(self, town):
        code = self.world.codes[town]
        return next((p["name"] for p in self.trips.all if p["town"][:5] == code), "Tuxtla Gutiérrez")

    def text(self, event):
        dice = self.dice
        style = dice.choices(list(WHERE), (5, 3, 4, 1))[0]
        km = event["km"] if dice.random() < .8 else round(event["km"])
        km = abs(km - dice.choice((9, 10, 18, 20, 30))) if dice.random() < .04 else km  # a typo
        cause = event["cause"] if dice.random() < .85 else ALIKE[event["cause"]]
        words = {"km": km_text(km).removeprefix("km ") if "+" in km_text(km) else str(km_text(km)).removeprefix("km "), "road": event["title"], "a": event["a"], "b": event["b"],
                 "site": event["site"], "cause": dice.choice(CAUSE[cause]), "state": dice.choice(STATE[event["status"]]), "who": dice.choice(WHO)}
        words["where"] = dice.choice(WHERE[style]).format(**words)
        title = dice.choice(TITLE).format(**words)
        say = dice.choice(SAY).format(**words).strip()
        body = [say[0].upper() + say[1:], *dice.sample(MORE, dice.randint(1, 3))]
        return title[0].upper() + title[1:], " ".join(body)

    def voice(self, number, event, outlet, text, at, source=None):
        """An invented text has few words, so whether it is a copy is said here and not measured."""
        title, body = text
        own = random.Random(source or outlet).sample(range(10 ** 9), 40)
        found = claims.read(title, body, at, self.trips)
        return [{**c, "marks": own, "article_marks": own, "article": (outlet, at), "outlet": outlet, "owner": outlet,
                 "official": False, "at": at, "event": number, "true": event, "origin": source or outlet} for c in found]

    def scene(self):
        """[voices], and for each event how many outlets tell it with their own words."""
        dice, kind = self.dice, self.dice.choices(("one", "two", "copies", "far", "busy"), (4, 4, 2, 2, 2))[0]
        events = [self.event()]
        if kind == "two":
            events.append(self.event(events[0]["road"], events[0]["km"]))
        elif kind in ("far", "busy"):  # a day of rain in the whole state
            events += [self.event() for _ in range(1 if kind == "far" else 3)]
        outlets, voices, own = dice.sample(OUTLETS, len(OUTLETS)), [], []
        for number, event in enumerate(events):
            told = dice.randint(1, {1: 5, 2: 4}.get(len(events), 3)) if kind != "copies" else dice.randint(1, 2)
            own.append(told)
            for i in range(told):
                text, at = self.text(event), NOW + dice.uniform(0, 9) * 3600
                voices += self.voice(number, event, outlets.pop(), text, at)
                for _ in range(dice.randint(1, 3) if kind == "copies" else 0):  # with another title and one more sentence
                    voices += self.voice(number, event, outlets.pop(), (dice.choice(("Atención, automovilistas", "Alerta vial")), text[1] + " " + dice.choice(MORE)), at + 1800, voices[-1]["origin"] if voices else None)
        return voices, own


def judge(voices, own, weights, world):
    """What the algorithm does with a scene, against what is true."""
    good = wrong = asked = 0
    told = {}
    events = same.decide(voices, NOW + 10 * 3600, weights, world)
    for found in events:
        if found["do"] == "ask":
            asked += 1
        if found["do"] != "publish":
            continue
        # It is right if enough outlets, without the echoes, told something that is true inside that place
        place = found["place"]
        pieces = [p[:3] for p in world.trips.cover(place["section"], place["km_from"], place["km_to"])]

        def inside(true):
            return min(metres_between(road.point_at(min(max(road.nearest(*true["point"])[0], a), b)), true["point"])
                       for s, a, b in pieces for road in [world.trips.roads[s]]) < 3000

        true = {v["event"]: inside(v["true"]) and v["true"]["status"] == found["status"] for v in found["voices"]}
        if len({v["origin"] for v in found["all"] if true.get(v["event"])}) >= found["need"]:
            good += 1
            told.update({event: True for event in true if true[event]})
        else:
            wrong += 1
    for i, v in enumerate(voices):
        v["number"] = i
    of = [{v["number"] for v in voices if v["event"] == n} for n in range(len(own))]
    missed = sum(own[n] >= 3 and len(of[n]) >= 3 and n not in told for n in range(len(own)))
    together = {frozenset(p) for g in events for p in combinations(sorted(v["number"] for v in g["members"]), 2)}
    truth = {frozenset(p) for g in of for p in combinations(sorted(g), 2)}
    return {"good": good, "wrong": wrong, "missed": missed, "asked": asked, "joined_well": len(together & truth), "joined": len(together), "to_join": len(truth)}


_scenes = _world = None


def prepare(seed, count):
    global _scenes, _world
    trips = Trips()
    studio, _world = Studio(trips, seed), claims.map_of(trips)
    _scenes = [studio.scene() for _ in range(count)]


def measure(weights):
    total = {}
    for voices, own in _scenes:
        for key, value in judge(voices, own, weights, _world).items():
            total[key] = total.get(key, 0) + value
    return total


def score(weights):
    found = measure(weights)
    precision, recall = found["joined_well"] / max(1, found["joined"]), found["joined_well"] / max(1, found["to_join"])
    drift = sum(((weights[k] - same.START[k]) / (STEP[k] * 6)) ** 2 for k in weights) / len(weights)
    return (found["good"] - 40 * found["wrong"] - .5 * found["missed"] - .1 * found["asked"]) / len(_scenes) + precision + recall - .05 * drift, found


def inside(name, value):
    return min(max(value, LIMITS[name][0]), LIMITS[name][1])


def child(a, b, dice, size=1.0):
    return {k: inside(k, dice.choice((a, b))[k] + (dice.gauss(0, STEP[k] * size) if dice.random() < .35 else 0)) for k in a}


def evolve(pool, dice):
    people = [dict(same.START)] + [child(same.START, same.START, dice, 2) for _ in range(PEOPLE - 1)]
    for generation in range(GENERATIONS):
        ranked = sorted(zip(pool.map(score, people, chunksize=2), people), key=lambda x: -x[0][0])
        (best, found), first = ranked[0]
        print(f"generation {generation + 1:2}: {best:.3f}", found, flush=True)
        kept = [p for _, p in ranked[:5]]
        odd = max((p for _, p in ranked[5:16]), key=lambda p: sum(abs(p[k] - first[k]) / STEP[k] for k in p))  # the different one stays
        people = [*kept, odd] + [child(*dice.sample([p for _, p in ranked[:9]] + [odd], 2), dice, 1 - generation / GENERATIONS * .7) for _ in range(PEOPLE - 6)]
    return kept[0]


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--check", action="store_true")
    cli.add_argument("--seed", type=int, default=2027)
    args = cli.parse_args()
    path = ROOT / "data" / "matcher.json"
    with ProcessPoolExecutor(4, initializer=prepare, initargs=(1, SCENES)) as pool, \
            ProcessPoolExecutor(1, initializer=prepare, initargs=(args.seed, 300)) as exam:
        if not args.check:
            best = evolve(pool, random.Random(8))
            print("with the first weights:", exam.submit(measure, same.START).result())
            found = exam.submit(measure, best).result()
            path.write_text(json.dumps({"weights": {k: round(v, 3) for k, v in best.items()}, "exam": found}, indent=1) + "\n", encoding="utf-8")
        print("with scenes never seen:", exam.submit(measure, json.loads(path.read_text(encoding="utf-8"))["weights"]).result())


if __name__ == "__main__":
    main()
