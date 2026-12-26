"""What Civil Protection says about a way: the towns that its bulletins name and the rain that its stations measure.

Both are shown with their source and their hour. Neither changes the state of a road: that needs a notice
with its stretch, confirmed by the editor.
"""
import re
import unicodedata
from datetime import date
from functools import lru_cache

from tramo.config import local
from tramo.sources import ROAD_WORDS
from tramo.trips import fold

RECENT = 3              # days during which a bulletin is still news
FRESH = 45 * 60         # a station speaks every 15 minutes; after this its rain is not of now
ORIGIN = "07101"        # Tuxtla Gutiérrez: almost every bulletin names it, because it is where they are written
LONGEST = 420           # characters of a quote
# "avenida Juárez" and "Benito Juárez" are not the municipality of Juárez
NOT_A_TOWN = re.compile(r"\b(?:benito|emiliano|avenida|av\.|calle|colonia|barrio|bulevar|escuela|presas?|la|una)\s+$", re.I)


def flat(text):
    """Without accents and with its capitals: 'reforma' is a word and 'Reforma' is a town."""
    return "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c))


def seats(trips):
    """The towns that give their name to a municipality, without the beaches, the waterfalls and the rest."""
    return [place for place in trips.all if "kind" not in place]


@lru_cache(maxsize=1)
def _towns(trips):
    """({name: code of its municipality}, the pattern that finds them)"""
    names = {}
    for place in seats(trips):
        for name in (place["name"], *place["also"].split(",")):
            if name.strip():
                names.setdefault(flat(name.strip()), place["forecast"])
    longest = sorted(names, key=len, reverse=True)
    return names, re.compile(r"(?<!\w)(" + "|".join(map(re.escape, longest)) + r")(?!\w)")


@lru_cache(maxsize=500)
def towns_in(sentence, trips):
    """Codes of the municipalities that a sentence names, in order."""
    names, pattern = _towns(trips)
    text = flat(sentence)
    found = [names[m[1]] for m in pattern.finditer(text) if not NOT_A_TOWN.search(text[:m.start()])]
    return [code for code in dict.fromkeys(found) if code != ORIGIN]


@lru_cache(maxsize=1)
def _named(trips):
    return {place["forecast"]: place["name"] for place in seats(trips)} | {ORIGIN: "Tuxtla"}


def clip(text):
    return text if len(text) <= LONGEST else text[:LONGEST].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"


def recent(bulletins, now):
    today = local(now).date()
    return [b for b in bulletins if 0 <= (today - date.fromisoformat(b["date"])).days <= RECENT]


def said(bulletins, trips, ways, now):
    """The recent bulletins that report damage on the roads of some town of these ways, with their own words."""
    codes, found = {stop["forecast"] for way in ways for stop in way["stops"]}, []
    for bulletin in recent(bulletins, now):
        quotes = [(sentence, hit) for sentence in bulletin["roads"]
                  if (hit := [c for c in towns_in(sentence, trips) if c in codes])]
        if quotes:
            towns = dict.fromkeys(_named(trips)[code] for _, hit in quotes for code in hit)
            quotes.sort(key=lambda q: -len(ROAD_WORDS.findall(q[0])))  # the one that says most about roads
            found.append({key: bulletin[key] for key in ("id", "title", "date", "url")} |
                         {"towns": list(towns), "quotes": [clip(sentence) for sentence, _ in quotes[:2]]})
    return found


def code_of(city, trips):
    """The municipality of a station, by the name of its town."""
    name = fold(city)
    if name == "tuxtla gutierrez":
        return ORIGIN
    place = trips._names().get(name) or trips._names().get(name.split(" de ")[0])
    return trips.by_id[place]["forecast"] if place else None


def rain_on(way, stations, trips, now):
    """The rain that the stations of a way measure now, one for each municipality, in the order of the trip.

    A station that has been silent for a while is left out: its zero is not a dry road.
    """
    found, seen = [], set()
    for stop in way["stops"]:
        here = [s for s in stations if s["code"] == stop["forecast"] and 0 <= now - s["at"] < FRESH]
        if here and stop["forecast"] not in seen:
            seen.add(stop["forecast"])
            most = max(here, key=lambda s: (s["hour_mm"], s["now_mm"], s["day_mm"]))
            found.append({"name": _named(trips)[most["code"]], "km": stop["km"], **{k: most[k] for k in ("at", "now_mm", "hour_mm", "day_mm")}})
    return found
