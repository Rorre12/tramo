"""Weather along a trip. It is context: it never changes the state of a road."""
from bisect import bisect_right

from tramo.config import local

HOUR = 3600
AHEAD = 72                 # departures offered, in hours: enough to see a front coming
DAYLIGHT = range(5, 18)    # suggested departures; the others are only shown
FRONT_LASTS = 36 * HOUR    # the SMN issues this notice twice a day


def hour_at(hours, moment):
    """The forecast that covers a moment, or None if it is out of range."""
    i = bisect_right(hours, moment, key=lambda h: h["at"]) - 1
    return hours[i] if i >= 0 and moment < hours[i]["at"] + HOUR else None


def departures(way, forecast, now):
    """For each departure hour, the worst rain met on the way.

    Leaving at 6:00, Bochil is reached at about 7:20: that is the hour that counts
    there, not 6:00.
    """
    found = []
    first = now - now % HOUR
    for start in (first + i * HOUR for i in range(AHEAD)):
        leaving = max(start, now)
        met = []
        for stop in way["stops"]:
            hour = hour_at(forecast.get(stop["forecast"], []), leaving + stop["minutes"] * 60)
            if hour is None:
                break
            met.append((hour["rain_chance"], hour["rain_mm"], stop["name"]))
        else:
            chance, mm, name = max(met)
            found.append({"at": start, "arrive": leaving + way["minutes"] * 60,
                          "rain_chance": chance, "rain_mm": mm, "worst": name if chance else None})
    return found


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
        rain = [(o["rain_chance"], o["rain_mm"]) for o in day]
        found.append({"date": date, "most": max(rain)[0],
                      "best": day[rain.index(min(rain))] if min(rain)[0] < max(rain)[0] else None})
    return found


def current_front(front, now):
    """The cold front notice, only if it is recent and mentions Chiapas from today on."""
    if not front or not 0 <= now - front["issued_at"] < FRONT_LASTS:
        return None
    today = local(now).date().isoformat()
    mentions = [m for m in front["mentions"] if m["day"] >= today]
    return {**front, "mentions": mentions} if mentions else None


def hourly(hours, now, *fields):
    """{"rain_chance": [now, in an hour, ...], ...}, with None where there is no forecast."""
    first = now - now % HOUR
    at = {h["at"]: h for h in hours}
    found = [at.get(first + i * HOUR, {}) for i in range(AHEAD)]
    return {field: [h.get(field) for h in found] for field in fields}


def along(way, forecast, now):
    """What the page shows for one way to a place."""
    options = departures(way, forecast, now)
    return {"from": now - now % HOUR, "departures": options, "days": by_day(options), "stops": [
        hourly(forecast.get(s["forecast"], []), now, "rain_chance", "rain_mm", "temp", "sky", "wind", "wind_from")
        for s in way["stops"]]}


def everywhere(trips, forecast, now):
    """The rain of the whole state: the worst on the usual way to each place, by departure hour,
    and the one of each municipality, by hour. For the list of places and the map."""
    first = now - now % HOUR
    places = {}
    for place in trips.by_id:
        chance = {o["at"]: o["rain_chance"] for o in departures(trips.usual(place), forecast, now)}
        places[place] = [chance.get(first + i * HOUR) for i in range(AHEAD)]
    return {"from": first, "places": places, "municipalities": {
        code: hourly(hours, now, "rain_chance", "rain_mm") for code, hours in forecast.items()}}
