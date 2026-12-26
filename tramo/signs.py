"""Signs that a road is free again, before any authority says it. Never official: the notice stays as it is.

Two things tell it: the travellers, who answer with one tap under the notice that Telegram gave them, and the traffic,
if it was stopped at that point and now moves. When they are enough the page says "it seems", Tramo goes on reading the
news more often, and to end the case one voice less is needed from the media.
"""
from collections import Counter

from tramo import traffic

LIFE = 3 * 3600   # after this, how the road was says nothing of how it is
ENOUGH = 2        # travellers that have to say the same for "it seems"
ASKED = {"closed": {"open": "Ya hay paso", "one_lane": "Un carril", "closed": "Sigue cerrado"},
         "one_lane": {"open": "Ya está libre", "one_lane": "Sigue un carril", "closed": "Está cerrado"}}
SAID = {"open": "ya hay paso", "one_lane": "hay paso en un carril", "closed": "está cerrado"}


def buttons(notice):
    """[(text, data), ...] to put under a notice, or nothing if there is nothing to ask."""
    return [(text, f"sg:{notice['event']}:{kind}") for kind, text in ASKED.get(notice["status"], {}).items()]


def of(store, notice, now):
    """What is told of a case after its last notice: {"kind", "text", "by", "at", "sure"}, or None."""
    if notice["status"] not in ASKED:
        return None
    # A new notice is a new word of who knows: what was answered before it does not count any more, unless it only adds something
    since = notice.get("since") or notice["confirmed_at"]
    said = store.signs(notice["event"], max(now - LIFE, since))
    count, moves = Counter(s["kind"] for s in said), notice["status"] == "closed" and traffic.moves(store, notice["event"], since, now)
    # Two that disagree say nothing good: with as many of each, the worst one
    kind = max(("closed", "one_lane", "open"), key=lambda k: (count[k], k == "closed", k == "one_lane")) if count else "open"
    if not count and not moves:
        return None
    people, same = count[kind], kind == notice["status"]
    moves = moves if kind != "closed" else None
    sure = people >= ENOUGH or bool(moves and not count["closed"])
    what = {"closed": "sigue cerrado", "one_lane": "sigue en un carril"}[kind] if same else SAID[kind]
    who = [f"lo dice{'n' if people > 1 else ''} {'un viajero' if people == 1 else f'{people} viajeros'}"] * bool(people) + ["el tránsito volvió a moverse, según TomTom"] * bool(moves)
    by = " y ".join(who)
    return {"kind": kind, "sure": sure, "text": f"{'Parece que' if sure else 'Un viajero dice que'} {what}",
            "by": f"{by[0].upper()}{by[1:]}. No es oficial.", "at": max([s["at"] for s in said if s["kind"] == kind] + [moves or 0])}
