"""Weather along a trip. It is context: it never changes the state of a road."""
import re
from bisect import bisect_right
from itertools import groupby

from tramo.config import local

HOUR = 3600
AHEAD = 72                 # departures offered, in hours: enough to see a front coming
DAYLIGHT = range(5, 18)    # suggested departures; the others are only shown
FRONT_LASTS = 36 * HOUR    # the SMN issues this notice twice a day
MODERATE, HEAVY = 2.5, 10  # millimetres in an hour, for the World Meteorological Organization
# The rain of the notices of the SMN is by day, and its strong words begin at 25 mm.
RAINS = re.compile(r"(?:lluvias?|chubascos?)(?: puntuales)?(?: (?:muy fuertes|fuertes|intensas|torrenciales|extraordinarias|aisladas))?", re.I)
STRONG = ("fuertes", "intensas", "torrenciales", "extraordinarias")


def hour_at(hours, moment):
    """The forecast that covers a moment, or None if it is out of range."""
    i = bisect_right(hours, moment, key=lambda h: h["at"]) - 1
    return hours[i] if i >= 0 and moment < hours[i]["at"] + HOUR else None


def strength(mm):
    """0 to 3: none, light, moderate, heavy."""
    return 0 if not mm else 1 if mm < MODERATE else 2 if mm < HEAVY else 3


def most_rain(way, forecast, leaving):
    """(millimetres, probability, town) of the worst hour for whoever leaves at that moment, or None if the
    forecast does not cover the whole way."""
    met = []
    for stop in way["stops"]:
        hour = hour_at(forecast.get(stop["forecast"], []), leaving + stop["minutes"] * 60)
        if hour is None:
            return None
        met.append((hour["rain_mm"], hour["rain_chance"], stop["name"]))
    return max(met, key=lambda m: m[:2])


def departures(way, forecast, now):
    """For each departure hour, the worst rain met on the way.

    Leaving at 6:00, Bochil is reached at about 7:20: that is the hour that counts
    there, not 6:00. The worst is the one with most millimetres: the SMN often gives
    some rain with a probability of 0, and that is not "no rain".
    """
    found = []
    first = now - now % HOUR
    for start in (first + i * HOUR for i in range(AHEAD)):
        leaving = max(start, now)
        worst = most_rain(way, forecast, leaving)
        if worst:
            mm, chance, name = worst
            found.append({"at": start, "arrive": leaving + way["minutes"] * 60,
                          "rain_chance": chance, "rain_mm": mm, "worst": name if mm or chance else None})
    return found


def wet_points(way, forecast, leaving):
    """The landslide zones and the flood points where the SMN expects moderate or heavy rain at the hour
    you pass, together when they are near the same town.

    Two facts of two sources side by side, not a probability that the hill falls. An empty list does not
    say that it is safe: it says that this rain is not in the forecast.
    """
    def near(point):
        return min(way["stops"], key=lambda s: abs(s["km"] - point["km"]))["name"]

    found = []
    for kind in ("slides", "floods"):
        for name, points in groupby(way[kind], near):
            met = []
            for point in points:
                at = leaving + point["minutes"] * 60
                hour = hour_at(forecast.get(point["forecast"], []), at)
                if hour and hour["rain_mm"] >= MODERATE:
                    met.append((hour["rain_mm"], at))
            if met:
                found.append({"kind": kind, "near": name, "points": len(met), "at": met[0][1], "rain_mm": max(met)[0]})
    return sorted(found, key=lambda f: f["at"])


def by_day(options):
    """The daylight departure with the least rain of each day, the earliest if they tie.

    If the forecast is the same all day there is no better hour, and none is given.
    """
    days = {}
    for option in options:
        if local(option["at"]).hour in DAYLIGHT:
            days.setdefault(local(option["at"]).date().isoformat(), []).append(option)
    found = []
    for date, day in days.items():
        rain = [(o["rain_mm"], o["rain_chance"]) for o in day]
        found.append({"date": date, "most": max(rain)[0], "best": day[rain.index(min(rain))] if min(rain) < max(rain) else None})
    return found


def warned(text, state="Chiapas"):
    """'lluvias puntuales torrenciales en Chiapas (norte)': the strong rain that the SMN expects there, in its
    own words. None if it only speaks of showers."""
    for spot in re.finditer(state + r"(?: \([^)]*\))?", text):
        rains = RAINS.findall(text[:spot.start()])
        if rains and rains[-1].endswith(STRONG):
            return f"{rains[-1].lower()} en {spot[0]}"
    return None


def current_front(front, now):
    """The cold front notice, only if it is recent and mentions Chiapas from today on.

    The forecast by hour gives the rain of a whole municipality and can fall short: the strong words of the
    notice go beside it, never instead of it.
    """
    if not front or not 0 <= now - front["issued_at"] < FRONT_LASTS:
        return None
    today = local(now).date().isoformat()
    mentions = [{**m, "warning": warned(m["text"])} for m in front["mentions"] if m["day"] >= today]
    return {**front, "mentions": mentions} if mentions else None


def hourly(hours, now, *fields):
    """{"rain_chance": [now, in an hour, ...], ...}, with None where there is no forecast."""
    first = now - now % HOUR
    at = {h["at"]: h for h in hours}
    found = [at.get(first + i * HOUR, {}) for i in range(AHEAD)]
    return {field: [h.get(field) for h in found] for field in fields}


def along(way, forecast, now):
    """What the page shows for one way to a place: the weather of its towns, and the rain of the
    municipalities where its risk points are."""
    options, risky = departures(way, forecast, now), {p["forecast"] for kind in ("slides", "floods") for p in way[kind]}
    return {"from": now - now % HOUR, "departures": options, "days": by_day(options), "stops": [
        hourly(forecast.get(s["forecast"], []), now, "rain_chance", "rain_mm", "temp", "sky", "wind", "wind_from", "humidity")
        for s in way["stops"]],
        "risky": {code: hourly(forecast.get(code, []), now, "rain_mm")["rain_mm"] for code in sorted(risky)}}


def everywhere(trips, forecast, now, closed=frozenset(), start="tuxtla"):
    """The rain of the whole state: the worst on the way to each place, by departure hour, and the
    one of each municipality, by hour. For the list of places and the map. The way is the usual
    one or, if it is closed, the other one we know."""
    fields = "rain_chance", "rain_mm"
    return {"from": now - now % HOUR,
            "places": {p: hourly(departures(trips.advised(p, closed), forecast, now), now, *fields) for p in trips.trips_from(start)},
            "municipalities": {code: hourly(hours, now, *fields) for code, hours in forecast.items()}}
