"""Whether the traffic moves again where a road was closed.

TomTom measures it with the cars and phones that go by, and its free plan is enough because only the closures on screen
are asked for. A road where nobody goes by looks as fast as an empty one, so a good speed alone says nothing: what
counts is a point that was seen stopped and that, twice in a row, moves.

`python -m tramo.traffic` asks for some points of Chiapas and prints what it understands. Without a key, it is not read.
"""
import json
from urllib.parse import quote
from urllib.request import Request, urlopen

from tramo.config import local, setting
from tramo.kilometre import Road
from tramo.sources import USER_AGENT, SourceChanged

URL = "https://api.tomtom.com/traffic/services/4/flowSegmentData/absolute/12/json?unit=kmph&point={lat:.5f},{lon:.5f}&key={key}"
MOST = 600        # questions in a day: the free plan has 20,000 a month
SURE = .7         # how much TomTom has to trust its own number
STOPPED, MOVES = .35, .6  # of the speed that the road has when it is empty
TWICE = 2
NEAR_M = 150      # farther than this, TomTom answers about another road
LASTS = 40 * 60   # a reading older than this says nothing of now


def connected():
    """How to ask for a point, or None if nobody has given a key."""
    key = setting("TOMTOM_KEY")
    return (lambda lon, lat: ask(key, lon, lat)) if key else None


def ask(key, lon, lat):
    with urlopen(Request(URL.format(lon=lon, lat=lat, key=quote(key, safe="")), headers={"User-Agent": USER_AGENT}), timeout=15) as response:
        return json.loads(response.read())


def parse(answer, point):
    """"stopped", "slow", "moves", or None if TomTom does not know or speaks of another road."""
    try:
        flow = answer["flowSegmentData"]
        speed, empty, sure = float(flow["currentSpeed"]), float(flow["freeFlowSpeed"]), float(flow["confidence"])
        line = [(p["longitude"], p["latitude"]) for p in flow["coordinates"]["coordinate"]]
    except (KeyError, TypeError, ValueError) as error:
        raise SourceChanged(f"unexpected answer of TomTom: {error!r}") from error
    if len(line) < 2 or Road(line, 1).nearest(*point)[1] > NEAR_M:
        return None
    if flow.get("roadClosure"):
        return "stopped"
    if sure < SURE or empty <= 0:
        return None
    return "stopped" if speed < STOPPED * empty else "moves" if speed >= MOVES * empty else "slow"


def follow(before, found, now):
    """What is known of a point after one more reading: {"stopped": when it was last seen so, "moves": times in a row, "at"}"""
    before = before or {"stopped": None, "moves": 0, "at": 0}
    if found is None:
        return before
    if found == "stopped":
        return {"stopped": now, "moves": 0, "at": now}
    return {**before, "moves": before["moves"] + 1 if found == "moves" and before["stopped"] else 0, "at": now}


def look(store, shut, now, asks):
    """Ask for the point of each closure on screen: `shut` is {event: (lon, lat)}."""
    _, kept = store.kept("traffic")
    today, kept = local(now).date().isoformat(), kept or {}
    asked, events = kept.get("asked", 0) if kept.get("day") == today else 0, {}
    failed = None
    for event, point in shut.items():
        before = kept.get("events", {}).get(str(event))
        if asked < MOST and not failed:
            asked += 1
            try:
                before = follow(before, parse(asks(*point), point), now)
            except Exception as error:  # what was known of the others is kept
                failed = error
        if before:
            events[str(event)] = before
    if shut or kept.get("events"):
        store.keep("traffic", now, {"day": today, "asked": asked, "events": events})
    if failed:
        raise failed


def moves(store, event, since, now):
    """When it was seen that the cars go by a closure again, or None."""
    _, kept = store.kept("traffic")
    found = (kept or {}).get("events", {}).get(str(event))
    return found["at"] if found and found["moves"] >= TWICE and found["at"] >= since and now - found["at"] < LASTS else None


def main():
    from tramo.trips import Trips
    asks, trips = connected(), Trips()
    if not asks:
        raise SystemExit("Nobody has given a key: run scripts/connect_traffic.py")
    for key, km in (("federal-195-villahermosa-escopetazo", 86.4), ("federal-190-tuxtla-gutierrez-ciudad-cuauhtemoc", 60), ("federal-200-tapanatepec-talisman", 200)):
        point = trips.place(key, km)["point"]
        answer = asks(*point)
        print(trips.where(key, km), parse(answer, point), {k: v for k, v in answer["flowSegmentData"].items() if k != "coordinates"})


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    main()
