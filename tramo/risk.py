"""How dangerous it is to go where a notice is, from what every source says of it: low, medium or high, and why.

It is a sum that a person can do by hand, so that anybody can say where it is wrong. The cause gives the first points,
a closed road adds two, and each danger that is told adds its own. It is strict in both directions: a danger only counts
if Civil Protection says it, or an outlet that quotes an authority, or two outlets that are not of the same owner.
A low risk is not a safe road.
"""
from tramo import cause, claims
from tramo.press import OUTLETS

WINDOW = 36 * 3600
MEDIUM, HIGH = 3, 5
NAMES = {"low": "Riesgo bajo", "medium": "Riesgo medio", "high": "Riesgo alto"}
# What can still hurt whoever arrives. What is only in the way gets one point
FAMILY = {"slide": 3, "sink": 3, "flood": 3, "spill": 3, "fire": 2, "crash": 1, "tree": 1, "protest": 1, "works": 1}
KIND = {"grass": 1, "puddle": 1}  # a hole and falling rocks are as bad as their family
SHUT = 2
DANGERS = {"smoke": (1, "humo en la vía"), "rocks": (2, "sigue cayendo material"), "falling": (1, "puede caer más material"), "foot": (1, "no se cruza ni a pie")}
PASS = {"closed": "no hay paso", "one_lane": "hay paso en un carril"}
FLOW = {"stop_go": "hay paso intermitente", "turns": "hay paso alternado", "partial": "hay paso parcial"}
PC = "Protección Civil Chiapas"


def heard(store, notice, now):
    """What each source said of the case: [(name, owner, whether it is enough alone, the dangers it tells), ...]"""
    found = []
    for outlet, claim in store.evidence(notice["event"], now - WINDOW):
        medium = OUTLETS.get(outlet)
        if not medium and not outlet.startswith("pc"):
            continue  # an outlet that is no longer read
        dangers = {note["kind"] for note in claim.get("notes") or ()} | ({"smoke"} & set(claim.get("kinds") or ()))
        found.append((medium.name if medium else PC, medium.owner if medium else "pc", not medium or bool(claim["who"]), dangers))
    # What the notice already kept, also when what was read is being read again
    owners, quotes = {medium.name: medium.owner for medium in OUTLETS.values()}, {v["name"] for v in notice["voices"] if v.get("who")}
    return found + [(name, owners.get(name, "pc" if name == PC else name), name == PC or name in quotes, {note["kind"]})
                    for note in notice["notes"] if (name := note.get("by")) and now - note.get("at", now) < WINDOW]


def sure(danger, said):
    """Whether a danger is told by who is enough."""
    who = [(owner, enough) for _, owner, enough, dangers in said if danger in dangers]
    return any(enough for _, enough in who) or len({owner for owner, _ in who}) > 1


def of(store, notice, now):
    """{"level", "text", "why": [...], "by": [names]}, or None if the case is over or nothing is known to judge it by."""
    if notice["status"] == "open":
        return None
    causes = notice["causes"] or [c for c, words in claims.CAUSES.items() if words.search(claims.lower(notice["text"]))][:1]
    kinds, said = notice["kinds"], heard(store, notice, now)
    own = {"smoke"} & set(kinds)
    known = {danger for danger in (*DANGERS, "out") if danger in own or sure(danger, said)}
    if "out" in known:
        known -= {"smoke"}
    if "rocks" in known:
        known -= {"falling"}  # it is the same danger, and it already happens
    if not causes and notice["status"] != "closed" and not known & set(DANGERS):
        return None  # a cause that nobody told is not a low risk
    points = {family: 0 if family == "fire" and "out" in known else KIND.get(cause.exact(family, kinds), FAMILY[family]) for family in causes}
    main = max(points, key=points.get, default=None)
    total = points.get(main, 1) + SHUT * (notice["status"] == "closed") + sum(DANGERS[danger][0] for danger in known if danger in DANGERS)
    level = "high" if total >= HIGH else "medium" if total >= MEDIUM else "low"
    way = FLOW.get(notice["flow"]) if notice["status"] == "one_lane" else None
    why = [cause.label(main, kinds)] if main else []
    why += ["ya lo apagaron"] * (main == "fire" and "out" in known) + [text for danger, (_, text) in DANGERS.items() if danger in known]
    why += [way or PASS[notice["status"]]] if notice["status"] in PASS else []
    names = [v["name"] for v in notice["voices"]] or ([PC] if notice["source"] == "pc" else [])
    return {"level": level, "text": NAMES[level], "why": why, "by": list(dict.fromkeys([*names, *(name for name, *_ in said)]))}


def line(found):
    """'Riesgo bajo: incendio de pastizal, humo en la vía, hay paso intermitente.'"""
    return f"{found['text']}{': ' if found['why'] else ''}{', '.join(found['why'])}." if found else ""
