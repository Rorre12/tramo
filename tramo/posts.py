"""Read an official post that the editor pastes or forwards: where, what happened and its link.

Tramo reads by itself what Civil Protection posts on Instagram. What others announce on Facebook or X, a town or the
highway police, has no feed that a program can read: a person brings the post and this fills in the form. Nothing is
published until that person confirms it.
"""
import re

from tramo import claims
from tramo.kilometre import find_kms
from tramo.same import place_of
from tramo.trips import UnknownPlace, fold

LINK = re.compile(r"https://[^\s<>\"']+")
NUMBER = re.compile(r"\b(?:federal|estatal|carretera|mex(?:ico)?|fed|ruta|tramo)\b\D{0,12}?(\d{2,3})\b")
RANGE = re.compile(r"\bkm\.?\s*\d{1,4}(?:\s*\+\s*\d{3})?\s*(?:al?|-|y)\s*(?:km\.?\s*)?(\d{1,4}(?:\s*\+\s*\d{3})?)(?!\d)", re.I)
# In this order: who says that a closure ended also names the closure. The text comes without accents.
SAYS = (("open", r"reabr|reabiert|reapertur|se restablec|circulacion (?:normal|libre)|ya hay paso|levanta(?:n|ron)? el bloqueo"),
        ("one_lane", r"un (?:solo )?carril|paso provisional|paso alternado|circulacion alternad|reduccion de carril|media calzada"),
        ("closed", r"cierre total|cierre de la (?:circulacion|carretera)|cerrad[ao]|sin paso|no hay paso|paso interrumpido|interrumpid|cierre"),
        ("caution", r"precaucion|derrumb|desliza|deslave|encharca|inunda|obra|bache|neblina|socavon"))


def _road(text, kms, trips):
    """The road of the post: by its number and, if it does not give it, by two towns that are on it."""
    plain, numbers = fold(text), set(NUMBER.findall(fold(text)))
    best, points = None, 0
    for key, name in trips.highway_names.items():
        number = re.search(r"\d{2,3}", name.split(",")[0])
        named = sum(f" {fold(town)} " in f" {re.sub(r'[^a-z0-9]+', ' ', plain)} " for _, town in trips._towns_on(key))
        score = (3 if number and number[0] in numbers else 0) + min(named, 2)
        if score < 2:
            continue
        if kms:
            try:
                trips.cover(key, kms[0])
                score += 2
            except UnknownPlace:
                continue  # that road has no such kilometre
        if score > points:
            best, points = key, score
    return best


def read_posts(text, trips, now):
    """What a post says of each place, for the form of the editor: many tell several closures."""
    link, words = LINK.search(text), " ".join(LINK.sub(" ", text).split())
    url, found, world = {"url": link[0].rstrip(".,;)")} if link else {}, [], claims.map_of(trips)
    said = claims.read("", LINK.sub(" ", text), now, trips)
    for claim in said:
        place, _ = place_of([{**claim, "official": True}], world)
        road = {} if place else {"road": trips.highway_names[claim["road"]]} if claim["road"] else {}
        who = next((w for w in claim["who"] if w != "ssp"), None)
        if place or road:
            found.append({**url, "text": (words if len(said) == 1 else " ".join(claim["text"].split()))[:400], "status": claim["status"], **road,
                          **{k: v for k, v in (place or {}).items() if v is not None}, **({"source": who} if who else {})})
    return sorted(found, key=lambda f: "section" not in f) or [read_simple(text, trips)]


def read_post(text, trips, now):
    """The first place of a post. `more` says how many others it tells."""
    first, *others = read_posts(text, trips, now)
    return first | ({"more": len(others)} if others else {})


def read_simple(text, trips):
    """What can be known of a text that is not written as a piece of news. What is not in it is left out."""
    link, words = LINK.search(text), " ".join(LINK.sub(" ", text).split())
    kms = find_kms(words)[:2]
    until = RANGE.search(words)
    if until and len(kms) == 1:
        kms += find_kms("km " + until[1])
    road = _road(words, kms, trips)
    found = {"text": words[:400]} if words else {}
    if link:
        found["url"] = link[0].rstrip(".,;)")
    if road and kms:  # without a kilometre the editor chooses which part of the road
        found |= {"section": road, "km_from": min(kms)} | ({"km_to": max(kms)} if len(set(kms)) > 1 else {})
    elif road:
        found["road"] = trips.highway_names[road]
    status = next((state for state, says in SAYS if re.search(says, fold(words))), None)
    return found | ({"status": status} if status else {})
