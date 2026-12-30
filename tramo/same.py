"""Which publications tell the same event, which case on screen they go on with, and what is enough to publish.

Civil Protection decides. One post of it opens a case, changes it or ends it, and `follows` finds which one it talks
about, also when it does not repeat the place. What it does not say, `complete` looks for in the media. If it is
silent, several media that agree are enough: that is what the rest of this file is about.

Each pair of claims is compared as in record linkage (Fellegi and Sunter, 1969): every signal, such as the distance
between the two places or the cause, adds or takes evidence, and the total becomes a probability. The claims that
are the same event end up together, except those that some rule keeps apart. Then the voices are counted: copies of
one text and outlets of one owner are a single voice (Dong, Berti-Équille and Srivastava, 2009).

The weights live in data/matcher.json. scripts/evolve_matcher.py found them.
"""
import heapq
import json
import math
from functools import lru_cache
from itertools import combinations

from tramo.claims import SNAP_M, STRETCH_M, apart, length, words_of
from tramo.config import ROOT

HOUR = 3600
ECHO = 6 * HOUR        # the media go on telling a closure for hours after it changed: what was already told is not news yet
WINDOW = 36 * HOUR     # publications further apart than this are not put together
FRESH = 12 * HOUR      # without a newer voice than this, nothing is published by itself
RECENT = 6 * HOUR      # an outlet that spoke this long before the newest one says how it was: it does not deny it
# Share of the groups of four words of the short text that are in the other one. Measured with the 11 articles about
# 8 December: written apart they share up to .27, and one that was copied, .51. Two paragraphs about the same place
# share up to .40 without a copy, because the names of the place are the same.
COPY_ARTICLE, COPY_CLAIM = .35, .65
COPY_WORDS = 12        # groups of words that two texts need for a copy to be told
EXACT = ("km", "site")
DANGER = {"slide", "sink", "flood", "tree"}  # what stays on the road until somebody takes it away
SHORT_M = 5000         # "from km 80 to 84" is still an exact place; "from km 10 to 50" is not
VAGUE_M = 70000        # how long a stretch can be when Civil Protection says that it is closed and not where
BESIDE_M, CLASH_M = 3000, 1500  # between two exact places of one case, and if they name different causes
RELATED = [{"slide", "sink"}, {"slide", "tree"}, {"slide", "flood"}, {"sink", "flood"}, {"crash", "spill"}, {"crash", "fire"}, {"fire", "spill"}, {"slide", "works"}, {"sink", "works"}]
# Bits of evidence before the evolution: what somebody who knows the roads would say.
START = {
    "prior": -4.0,            # two claims of the same days, without knowing anything else
    "spot_same": 9.0,         # two exact points that are the same one...
    "spot_metres": 2000.0,    # ...and how far they can be for the evidence to fall by half
    "spot_far": -9.0,         # two exact points far from each other
    "stretch": 5.5,           # one in the stretch of the other, for a stretch of 10 km: a longer one says less
    "stretch_far": -8.0,      # places that do not touch
    "area_same": 1.5,         # only the municipality is known, and it is the same
    "area_far": -5.0,
    "site_shared": .7,        # for each bit of rarity of the names that both say: "Amparito" is worth more than "Guadalupe"
    "site_other": -5.0,       # each one names another place
    "cause_same": 2.0,
    "cause_related": .5,
    "cause_other": -3.5,
    "status_same": 1.0,
    "status_other": -1.0,
    "hours": -.08,            # for each hour between the two
    "day_other": -4.0,        # each one says another day
    "same": .97,              # from this probability on, it is the same event
    "maybe": .5,              # from this one on, a person decides
}


@lru_cache(maxsize=1)
def model():
    path = ROOT / "data" / "matcher.json"
    return {**START, **(json.loads(path.read_text(encoding="utf-8"))["weights"] if path.exists() else {})}


def signals(a, b, world):
    """What can be measured between two claims: {signal: amount}. The model says how much each one weighs."""
    found = {"prior": 1}
    exact = [c["how"] in EXACT for c in (a, b)]
    if a["pieces"] and b["pieces"]:
        away = apart(a["pieces"], b["pieces"], world.trips)
        if all(exact):
            found["spot"] = away
        elif away > 500:
            found["stretch_far"] = 1
        else:
            wide = max(length(c["pieces"]) for c in (a, b))
            found["stretch"] = max(0, 1 - math.log2(max(wide, 2500) / 10000) / 4)
    elif a["codes"] and b["codes"]:
        found["area_same" if set(a["codes"]) & set(b["codes"]) else "area_far"] = 1
    sites = words_of(a["sites"]), words_of(b["sites"])
    if all(sites):
        shared = sites[0] & sites[1]
        if shared:
            found["site_shared"] = min(sum(world.weight(w) for w in shared), 14)
        elif "spot" not in found:
            found["site_other"] = 1
    if a["causes"] and b["causes"]:
        causes = set(a["causes"]), set(b["causes"])
        found["cause_same" if causes[0] & causes[1] else
              "cause_related" if any({x, y} in RELATED for x in causes[0] for y in causes[1]) else "cause_other"] = 1
    found["status_same" if a["status"] == b["status"] else "status_other"] = 1
    found["hours"] = abs(a["at"] - b["at"]) / HOUR
    if a["day"] and b["day"] and a["day"] != b["day"]:
        found["day_other"] = 1
    return found


def evidence(found, weights):
    """The bits for and against that two claims are the same event."""
    total = 0
    for name, amount in found.items():
        if name == "spot":
            near = 1 / (1 + (amount / weights["spot_metres"]) ** 2)
            total += weights["spot_far"] + (weights["spot_same"] - weights["spot_far"]) * near
        else:
            total += weights[name] * amount
    return total


def chance(bits):
    return 1 / (1 + 2 ** -max(min(bits, 60), -60))


def bits_of(probability):
    return math.log2(probability / (1 - probability))


def apart_by_rule(a, b):
    """An article that tells two places tells two events, and what is weeks apart is not the same."""
    return a["article"] == b["article"] or abs(a["at"] - b["at"]) > WINDOW


class Pairs:
    """The evidence between every two claims. `kept` remembers it from one time to the next: a claim never changes."""

    def __init__(self, voices, world, kept=None):
        self.voices, self.signals, kept = voices, {}, {} if kept is None else kept
        for i, j in combinations(range(len(voices)), 2):
            a, b = voices[i], voices[j]
            if not apart_by_rule(a, b):
                names = (a["key"], b["key"]) if "key" in a and "key" in b else (i, j)
                if names not in kept:
                    kept[names] = signals(a, b, world)
                self.signals[i, j] = kept[names]

    def bits(self, weights):
        return {pair: evidence(found, weights) for pair, found in self.signals.items()}


def group(pairs, weights):
    """The claims of each event, and the pairs of events that could be one: ([[number, ...], ...], [(i, j), ...])

    The closest groups are joined first, by the average of all their pairs: one coincidence is not enough to chain
    two events. Two groups with claims of one article are never joined.
    """
    bits, same, maybe = pairs.bits(weights), bits_of(weights["same"]), bits_of(weights["maybe"])
    groups = {i: [i] for i in range(len(pairs.voices))}
    links = {i: {} for i in groups}  # {group: {other: (sum of its pairs, how many)}}
    for (i, j), value in bits.items():
        links[i][j] = links[j][i] = value, 1
    # The average of two groups together is never more than the best of them: who starts below never gets there
    queue = [(-value, i, j) for (i, j), value in bits.items() if value >= same]
    heapq.heapify(queue)
    while queue:
        value, a, b = heapq.heappop(queue)
        total, many = links.get(a, {}).get(b, (0, 0))
        if not many or -value != total / many:
            continue  # one of the two has changed since then
        groups[a] += groups.pop(b)
        mine, others = links[a], links.pop(b)
        for c in {*mine, *others} - {a, b}:
            if c in mine and c in others:
                total, many = mine[c][0] + others[c][0], mine[c][1] + others[c][1]
                mine[c] = links[c][a] = total, many
                if total / many >= same:
                    heapq.heappush(queue, (-total / many, *sorted((a, c))))
            else:  # they have claims of one article: never together
                mine.pop(c, None)
                links[c].pop(a, None)
            links[c].pop(b, None)
        mine.pop(b, None)
    doubts = [(a, b) for a, near in links.items() for b, (total, many) in near.items() if a < b and total / many >= maybe]
    return groups, doubts


def is_copy(a, b):
    """Whether two texts are one: the same article, or the same paragraph with another title."""
    for key, share in (("marks", COPY_CLAIM), ("article_marks", COPY_ARTICLE)):
        one, other = a[key], b[key]
        short = min(len(one), len(other))
        if short >= COPY_WORDS and len(set(one) & set(other)) >= share * short:
            return True
    return False


def independent(voices):
    """The voices without its echoes: [[voice, its copies...], ...]. An official source is always on its own."""
    found = []
    for voice in sorted(voices, key=lambda v: v["at"]):
        mine = next((g for g in found if any(voice["owner"] == v["owner"] or not voice["official"] and not v["official"]
                                             and is_copy(voice, v) for v in g)), None)
        if mine:
            mine.append(voice)
        else:
            found.append([voice])
    return found


def latest(voices):
    """What each outlet says now: its newest claim."""
    found = {}
    for voice in sorted(voices, key=lambda v: v["at"]):
        found[voice["outlet"]] = voice
    return list(found.values())


def _place(world, refs, low=None, high=None):
    """The first of some roads or sections where those kilometres are one place, as a notice says it."""
    for ref in filter(None, refs):
        if low is None or world.on_road(ref, low, high if high is not None else low):
            return {"section": ref, "km_from": low, "km_to": high if low != high else None}
    return None


def _stretch(voice, world, ways=("stretch",), longest=STRETCH_M):
    """The stretch that a claim says, as a notice says it, or None if it is too long or goes by several roads."""
    pieces = [p for p in voice["pieces"] if p[2] > p[1]]
    if voice["how"] not in ways or not pieces or length(pieces) > longest:
        return None
    large = [p for p in pieces if not world.trips.sections[p[0]]["minor"]]
    roads = {world.road_of.get(s) for s, *_ in large}
    if len(roads) == 1 and None not in roads:
        kms = [world.trips.roads[s].km_at(m) for s, *ends in large for m in ends]
        return _place(world, (*roads, large[0][0] if len(large) == 1 else None), round(min(kms), 1), round(max(kms), 1))
    return _place(world, [large[0][0]]) if len(large) == 1 else None


def _point(voice, world):
    """The only point that a claim says, as a notice says it."""
    section, metre, _ = voice["pieces"][0]
    road = world.road_of.get(section)
    if voice["how"] == "km":
        if place := _place(world, (road, section), voice["kms"][0], voice["kms"][-1]) or _place(world, (road, section), voice["kms"][0]):
            return place  # and if not, it is a little after the last post that is known
    if not road:
        return _place(world, (section,))
    km = world.trips.roads[section].km_at(metre)
    if voice["how"] == "site" and voice["kms"] and abs(km - voice["kms"][0]) > 3:  # it says another kilometre: it counts from another place
        low, high = world.trips.roads[section].span
        if world.trips.sections[section]["metres"] < STRETCH_M and (whole := _place(world, (road, section), math.ceil(low * 10) / 10, math.floor(high * 10) / 10)):
            return whole
    low, high = world.trips.roads[section].span
    return _place(world, (road, section), min(max(round(km, 1), math.ceil(low * 10) / 10), math.floor(high * 10) / 10))


def backs(voice, stretch, world):
    """Whether a claim says something inside a stretch, and not only next to it. The stretch can also be a point."""
    if voice["how"] in EXACT:
        return apart(voice["pieces"], stretch, world.trips) <= 1500
    if not length(stretch):
        return voice["how"] == "stretch" and apart(voice["pieces"], stretch, world.trips) <= 500
    if voice["how"] != "stretch":
        return False
    shared = sum(max(0, min(a[2], b[2]) - max(a[1], b[1])) for a in voice["pieces"] for b in stretch if a[0] == b[0])
    return shared >= .5 * min(length(voice["pieces"]), length(stretch))


def place_of(voices, world):
    """Where the event is, for a notice, and whether two voices say it: ({section, km_from, km_to} or None, sure).

    A kilometre that only one outlet gives can be a typo, or be of another damage near it. If the others say a
    stretch, the notice says the stretch. An official source is enough on its own.
    """
    exact = sorted((v for v in voices if v["how"] in EXACT and v["pieces"]), key=lambda v: (v["how"] != "km", length(v["pieces"])))
    for voice in exact:
        agree = [v for v in exact if apart(v["pieces"], voice["pieces"], world.trips) <= (1500 if v["how"] == voice["how"] else SNAP_M)]
        if (len(agree) >= 2 or voice["official"]) and (place := _point(voice, world)):
            return place, True
    stretches = []
    for number, voice in enumerate(voices):
        if place := _stretch(voice, world):
            support = sum(backs(v, voice["pieces"], world) for v in voices)
            stretches.append((-support, length(voice["pieces"]), number, place, support >= 2 or voice["official"]))
    if stretches and min(stretches)[4]:
        return min(stretches)[3], True
    guess = next((place for v in exact if (place := _point(v, world))), None)
    return guess or (min(stretches)[3] if stretches else None), False


def alike(a, b):
    """Whether two lists of causes can be of one event. None if one of them says nothing."""
    if not a or not b:
        return None
    return bool(set(a) & set(b)) or any({x, y} in RELATED for x in a for y in b)


def another(causes, before):
    """Whether something else happened at the place of a case: the hill came down where the tree had fallen."""
    return bool(causes and before) and not set(causes) & set(before) and (not alike(causes, before) or "tree" in {*causes, *before})


def alike_stretch(a, b):
    """Whether two places of the network are the same stretch, but for its ends."""
    shared = sum(max(0, min(y, v) - max(x, u)) for s, x, y in a for t, u, v in b if s == t)
    return shared > .9 * max(sum(y - x for _, x, y in a), sum(v - u for _, u, v in b))


def follows(voice, cases, world):
    """The case on screen that a post of the authority goes on with, and whether it is sure: (case, sure).

    Each case is {pieces, causes, sites, codes, vague, status, at}. A post with an exact place goes on with the case
    that is there, also if the cause is another one: the hill came down where the tree had fallen. One that only
    names the road or the town needs that no other case fits as well, and to end a case, that nothing speaks against.
    """
    found = []
    for case in cases:
        if voice["how"] not in EXACT and case["url"] == voice["url"] and not alike_stretch(voice["pieces"], case["pieces"]):
            continue  # one post that tells two places tells two cases, and the same place is its own case, read again
        same_cause, sites = alike(voice["causes"], case["causes"]), (words_of(voice["sites"]), words_of(case["sites"]))
        shared, broad = bool(sites[0] & sites[1]), voice["how"] not in EXACT
        if not broad:
            away = apart(voice["pieces"], case["pieces"], world.trips)
            near = 1500 if case["vague"] else CLASH_M if same_cause is False else BESIDE_M
            points = 5 - away / BESIDE_M if away <= near else 0
        elif same_cause is False or all(sites) and not shared or case["status"] == "open" != voice["status"]:
            points = 0
        elif voice["how"] == "own":  # the way to a ranch is not the highway that passes near
            points = shared
        elif voice["pieces"]:
            points = 2 * (backs({**voice, "how": "stretch"}, case["pieces"], world))
        else:  # only the town: many roads leave from it
            points = bool(set(voice["codes"]) & set(case["codes"]) and (set(voice["causes"]) & set(case["causes"]) or shared))
        if points:
            sure = not broad or shared or not sites[0] or voice["status"] != "open"
            found.append((points + .5 * bool(same_cause) + .5 * shared, case["at"], sure, case))
    if not found:
        return None, False
    found.sort(key=lambda f: f[:2], reverse=True)
    points, _, sure, case = found[0]
    return case, sure and (len(found) == 1 or points > found[1][0] or voice["how"] in EXACT)


def complete(voice, others, weights, world):
    """Where to put what the authority says: (place, whether it is only a stretch, the voice that gave the exact place).

    If it gives no exact place, it is looked for in the media that tell the same event. One is enough here, because
    the authority already says that it is closed and around where. Without any, it is the stretch that it names.
    """
    if voice["how"] in EXACT and voice["pieces"] and (place := _point(voice, world)):
        return place, max(length(voice["pieces"]), 1000 * (place["km_to"] or 0) - 1000 * (place["km_from"] or 0) if place["km_to"] else 0) > SHORT_M, None
    enough, found = bits_of(weights["same"]), []
    for other in others:
        if other["how"] not in EXACT or not other["pieces"] or other["status"] not in (voice["status"], "caution") or abs(other["at"] - voice["at"]) > FRESH:
            continue
        if voice["pieces"] and not backs(other, voice["pieces"], world) or not voice["pieces"] and not set(other["codes"]) & set(voice["codes"]):
            continue
        bits = evidence(signals(voice, other, world), weights)
        if bits >= enough:
            found.append((other, bits))
    if found:
        def trust(item):
            other, bits = item
            return sum(apart(other["pieces"], more["pieces"], world.trips) <= 1500 for more, _ in found), bool(other["who"]), other["how"] == "km", bits
        for other, _ in sorted(found, key=trust, reverse=True):
            if place := _point(other, world):
                return place, False, other
    place = _stretch(voice, world, ("stretch", "road", "doubt"), VAGUE_M)
    return place, bool(place), None


def verdict(voices, now, world, known=None, place=None):
    """What to do with what the media tell: {"do": "publish", "ask" or "wait", "status", "place", "voices", "why"}.

    An event is published by itself with two voices if one of them is an authority or quotes it by its name, and with
    three if nobody does, and two of them have to agree on the place. To say that a road is open again takes one more,
    because to be wrong there puts someone on a road that is closed, and so does to say something else than what Civil
    Protection said not long ago: they are often late. `known` is the case that is already on screen:
    {"status", "at", "before": the states it already had, "place", "official": whether Civil Protection said it,
    "sign": how the travellers and the traffic say that it is now}. Only newer voices can change it, and a state that
    it already left behind is an echo: the media tell a closure hours after it ended.
    """
    said = [g for g in independent(latest([v for v in voices if now - v["at"] <= WINDOW]))]
    if known:
        said = [g for g in ([v for v in g if v["at"] > known["at"]] for g in said) if g]
    heads = [max(g, key=lambda v: v["at"]) for g in said]
    if not heads:
        return {"status": known and known["status"], "place": None, "voices": [], "all": [], "need": 0, "count": 0, "do": "wait", "why": "known"}
    newest = max(v["at"] for v in heads)
    now_say = [v for v in heads if newest - v["at"] <= RECENT]
    says = {status: [v for v in now_say if v["status"] == status] for status in ("closed", "one_lane", "open")}
    status = max(says, key=lambda s: (len(says[s]), max((v["at"] for v in says[s]), default=0)))
    # Who only tells the damage does not deny a closure, but is not a voice for it
    status = status if says[status] else "caution"
    mine = [v for v in heads if v["status"] == status and newest - v["at"] <= FRESH]
    named, official = any(v["official"] or v["who"] for v in mine), any(v["official"] for v in mine)
    against = bool(known and known.get("official") and now - known["at"] < FRESH and status != known["status"])
    need = (2 if named else 3) + (status == "open" and not official or against)
    need = max(2, need - bool(known and known.get("sign") == status))  # travellers or the traffic already say so
    place, sure = (place, True) if place else place_of(heads, world)
    if known and known.get("place"):
        place, sure = known["place"], True
    result = {"status": status, "place": place, "voices": mine, "all": heads, "need": need, "count": len(mine)}
    if known and status in (known["status"], "caution"):
        return {**result, "do": "wait", "why": "known"}
    if known and status in known.get("before", ()) and newest - known["at"] < ECHO:
        return {**result, "do": "wait", "why": "echo"}
    if status == "open" and not known:
        return {**result, "do": "wait", "why": "nothing was closed"}
    if now - newest > FRESH:
        return {**result, "do": "wait", "why": "old"}
    if len(mine) < need:
        return {**result, "do": "ask" if (named or place) and status != "caution" else "wait", "why": "few"}
    if status == "caution" and not sure:
        return {**result, "do": "wait", "why": "one place" if place else "no exact place"}  # not worth a question
    if any(says[s] for s in says if s != status):
        return {**result, "do": "ask", "why": "they do not agree"}
    if not place:
        return {**result, "do": "ask", "why": "no exact place"}
    if not sure:
        return {**result, "do": "ask", "why": "one place"}
    if status == "caution" and not any(set(v["causes"]) & DANGER for v in mine):
        return {**result, "do": "wait", "why": "no danger is named"}
    return {**result, "do": "publish", "why": "enough"}


def decide(voices, now, weights, world, known=lambda voices: None, kept=None):
    """The events that some claims tell and what to do with each one: [{members, do, status, place...}, ...]

    `known` says what is already published for some claims. What stays without enough voices has one more chance:
    if several say that the same stretch is closed, it is closed, even if they talk of two damages in it.
    """
    pairs = Pairs(voices, world, kept)
    groups, doubts = group(pairs, weights)
    found = {}
    for key, members in groups.items():
        mine = [voices[i] for i in members]
        found[key] = {**verdict(mine, now, world, known(mine)), "members": mine}
    linked = {key: {key} for key, event in found.items() if event["why"] == "few"}
    for a, b in doubts:
        if a in linked and b in linked and found[a]["status"] == found[b]["status"] and all(
                pairs.signals.get((min(i, j), max(i, j)), {}).keys().isdisjoint({"cause_other", "stretch_far", "area_far"}) for i in groups[a] for j in groups[b]):
            linked[a] |= linked[b]
            for key in linked[a]:
                linked[key] = linked[a]
    for keys in {tuple(sorted(keys)) for keys in linked.values() if len(keys) > 1}:
        mine = [v for key in keys for v in found[key]["members"] if v["pieces"]]
        wide = [(length(v["pieces"]), i, place) for i, v in enumerate(mine) if (place := _stretch(v, world)) and
                all(apart(v["pieces"], other["pieces"], world.trips) < 500 for other in mine)]
        if wide:
            event = verdict(mine, now, world, known(mine), min(wide)[2])
            if event["do"] == "publish":
                for key in keys:
                    del found[key]
                found[keys[0]] = {**event, "members": mine}
    return list(found.values())
