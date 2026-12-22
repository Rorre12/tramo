"""What travellers say. Never official: it does not change the state of a trip
and nobody is alerted because of it.

A report is only choices (trip, what, nearest town), without free text: nothing
to insult with and no personal data to publish by accident.
"""
from tramo.config import spoken_time

LIFE = 6 * 3600
WAIT = 10 * 60   # between two reports of the same person
KINDS = {"closed": "Está cerrado", "one_lane": "Paso en un carril",
         "caution": "Hay que ir con cuidado", "clear": "Pasé sin problema"}


def too_soon(store, chat, now):
    last = store.last_report(chat)
    return last is not None and now - last < WAIT


def on_screen(store, trips, now):
    """Reports still alive, grouped: '2 people, closed, near Bochil'."""
    groups = {}
    for report in store.reports_since(now - LIFE):
        stop = trips.usual(report["trip"])["stops"][report["stop"]]
        group = groups.setdefault((report["trip"], report["stop"], report["kind"]), {
            "trip": report["trip"], "kind": report["kind"], "text": KINDS[report["kind"]],
            "near": stop["name"], "km": stop["km"], "point": [stop["lon"], stop["lat"]],
            "people": 0, "at": report["at"], "ids": []})
        group["people"] += 1
        group["at"] = max(group["at"], report["at"])
        group["ids"].append(report["id"])
    return sorted(groups.values(), key=lambda g: g["at"], reverse=True)


def spoken(group):
    who = "Un viajero dice" if group["people"] == 1 else f"{group['people']} viajeros dicen"
    return f"{who}: {group['text'].lower()}, cerca de {group['near']} ({spoken_time(group['at'])})"
