"""The rules of a notice: who can be quoted, when it expires, what a trip shows."""
import logging
from collections import Counter
from urllib.parse import urlsplit

from tramo import cause, reports, risk, signs
from tramo.config import spoken_moment, spoken_time
from tramo.press import OUTLETS
from tramo.reach import NAMED
from tramo.trips import UnknownPlace

log = logging.getLogger("tramo.notices")
HOUR, DAY = 3600, 24 * 3600
# How long an expired notice stays on screen as "nobody has confirmed it is over".
UNCONFIRMED_FOR = 72 * HOUR
GONE_AFTER = 6 * HOUR  # and what passes by itself, such as smoke or a crash with a way to pass

HUSH = 12 * HOUR  # after this without hearing of a closure, whoever follows it is told that it goes on
LONG = 6 * HOUR  # after this it is worth saying since when it is so

SOCIAL = ("facebook.com", "instagram.com", "x.com", "twitter.com")
SOURCES = {
    "pc": ("Protección Civil Chiapas", ("proteccioncivil.chiapas.gob.mx", *SOCIAL)),
    "gn": ("Guardia Nacional Carreteras", ("gob.mx", *SOCIAL)),
    "capufe": ("CAPUFE", ("gob.mx", *SOCIAL)),
    "sict": ("SICT", ("gob.mx", *SOCIAL)),
    "smn": ("Servicio Meteorológico Nacional", ("smn.conagua.gob.mx", *SOCIAL)),
    # Without a post of the authority: who published it is in the `voices` of the notice.
    "press": ("Medios que citan a la autoridad", tuple(dict.fromkeys(urlsplit(o.url).hostname.removeprefix("www.") for o in OUTLETS.values()))),
}
CITED = {"pc": "Protección Civil", "gn": "la Guardia Nacional", "capufe": "CAPUFE", "sict": "la SICT", "ssp": "la policía estatal"}
# From worst to best. "open" ends an event.
STATUSES = {"closed": "Cierre total", "one_lane": "Paso en un carril",
            "caution": "Precaución", "open": "Reabierta"}
# How cars go by, when the source does not say that it is in one lane
FLOWS = {"stop_go": "Paso intermitente", "turns": "Paso alternado", "partial": "Paso parcial"}
STATE_TEXT = {**STATUSES, "unconfirmed": "Hubo un aviso y nadie ha confirmado que terminó", "none": "Sin avisos"}
SEVERITY = {"closed": 4, "one_lane": 3, "unconfirmed": 2, "caution": 1, "open": 0.5}


class Rejected(ValueError):
    """Why a notice cannot be published, in Spanish for the editor."""


def check(draft, trips, now):
    """Validate what the editor wrote. Without an official link nothing is published."""
    if draft["source"] not in SOURCES:
        raise Rejected("Elige la fuente oficial.")
    name, hosts = SOURCES[draft["source"]]
    try:
        link = urlsplit(draft["url"].strip())
        host = (link.hostname or "").lower()
    except ValueError:
        link, host = None, ""
    if not link or link.scheme != "https" or not host:
        raise Rejected("Falta el enlace a la publicación oficial (https).")
    if not any(host == h or host.endswith("." + h) for h in hosts):
        raise Rejected(f"El enlace no es de un sitio donde publica {name}.")
    if draft["status"] not in STATUSES:
        raise Rejected("Elige el estado del tramo.")
    if not draft["text"].strip():
        raise Rejected("Escribe en una frase qué dice el aviso.")
    if draft["published_at"] > now + 5 * 60:
        raise Rejected("La hora de la publicación está en el futuro.")
    expires_at = draft["published_at"] + draft["hours"] * HOUR
    if draft["status"] != "open" and expires_at <= now and not draft.get("adds"):
        raise Rejected("Con esa duración el aviso ya estaría caducado.")
    try:
        trips.cover(draft["section"], draft["km_from"], draft["km_to"])
    except UnknownPlace as error:
        raise Rejected(str(error)) from None
    return {**{k: draft[k] for k in ("section", "km_from", "km_to", "status", "source", "published_at")},
            "text": draft["text"].strip(), "url": draft["url"].strip(), "voices": draft.get("voices") or [], "auto": bool(draft.get("auto")),
            "expires_at": expires_at, "confirmed_at": now, **{key: draft[key] for key in ("working", "vague", "causes", "sites", "codes", "near", "placed", "notes", "adds", "since", "kinds", "flow") if draft.get(key)}}


def title(status, flow=""):
    """'Paso intermitente'"""
    return FLOWS.get(flow, STATUSES[status]) if status == "one_lane" else STATUSES[status]


def called(notice):
    return title(notice["status"], notice.get("flow"))


def spot(notice):
    return notice["section"], notice["km_from"], notice["km_to"]


def quoting(voices, who):
    """'El Orbe y N+, que citan a Protección Civil'. With more than three, how many they are."""
    names = list(dict.fromkeys(v["name"] for v in voices))
    cited = Counter(authority for v in voices for authority in v["who"] if authority in CITED).most_common(1)
    many = len(names) > 1
    who = (names[0] if not many else f"{', '.join(names[:-1])} y {names[-1]}") if who else f"{len(names)} medios" if many else names[0]
    return who + (f", que cita{'n' if many else ''} a {CITED[cited[0][0]]}" if cited else "")


def says(notice):
    """Who says it: an authority or the media that quote it, without more words than fit in a line."""
    return quoting(notice["voices"], False) if notice["source"] == "press" and notice["voices"] else SOURCES[notice["source"]][0]


def public(notice, trips, now):
    """A notice as the web page and the API show it."""
    keep = ("id", "event", "section", "km_from", "km_to", "status", "text", "url",
            "published_at", "expires_at", "confirmed_at")
    return {**{k: notice[k] for k in keep}, "heard_at": max([notice["published_at"], *(v.get("at", 0) for v in notice["voices"])]), "near": notice["near"], "source": says(notice), "auto": notice["auto"], "working": notice["working"], "vague": notice["vague"],
            "voices": [{"name": v["name"], "url": v["url"]} for v in notice["voices"]],
            "source_id": notice["source"], "status_text": called(notice), "flow": notice["flow"], "passing": cause.passes(notice["status"], notice["causes"]),
            "where": trips.where(*spot(notice)), "expired": notice["expires_at"] <= now}


def worst_of(sections, events):
    """State of a way and the events on it. Without notices it is "none", never "open"."""
    sections = {s.lstrip("-") for s in sections}
    found = [e for e in events if not sections.isdisjoint(e["sections"])]
    return {"state": max((e["state"] for e in found), key=SEVERITY.get, default="none"),
            "events": [e["event"] for e in found]}


def on_screen(store, trips, now):
    """The events that are shown: [(its notices, the newest first, and its pieces of road), ...]"""
    found = []
    for history in store.events():
        latest = history[0]
        if now >= latest["expires_at"] + (0 if latest["status"] == "open" else GONE_AFTER if cause.passes(latest["status"], latest["causes"]) else UNCONFIRMED_FOR):
            continue
        try:
            found.append((history, trips.cover(*spot(latest))))
        except UnknownPlace:  # the road data was rebuilt while this notice was alive
            log.error("notice %s is on a road that no longer exists: %s", latest["id"], latest["section"])
    return found


def began_at(history):
    """When the state that an event has now was told for the first time. `history` goes from the newest to the oldest."""
    began = history[0]["published_at"]
    for notice in history[1:]:
        if notice["status"] != history[0]["status"]:
            break
        began = min(began, notice["published_at"])
    return began


def steps(history):
    """The notices of an event without the ones that only repeat the one before: the way of a case, step by step."""
    return [n for i, n in enumerate(history) if i == len(history) - 1 or not i or (n["status"], n["text"]) != (history[i + 1]["status"], history[i + 1]["text"])]


def board(store, trips, now, also=()):
    """Events on screen and the state of every trip from Tuxtla that has one, and of the trips in `also`.

    A trip that is not listed has no notices. That is not "open": silence is not a
    confirmation.
    """
    events = []
    for history, pieces in on_screen(store, trips, now):
        latest, far = history[0], None
        shown, over = {**public(latest, trips, now), "began_at": began_at(history)}, latest["status"] == "open"
        if latest["status"] == "closed" and not latest["vague"]:  # to close a whole stretch would leave far who is not
            far = trips.reach.after(pieces)
            if far:  # here the largest ones; all of them go together at the end
                far = {**far, "towns": sorted(far["towns"], key=lambda t: not t["paved"])[:NAMED]}
        events.append({**shown, "state": "open" if over else "unconfirmed" if shown["expired"] else latest["status"],
                       "trips": trips.crossing(trips.both_sides(pieces), also), **trips.place(*spot(latest)),
                       "reach": far, "sign": None if over else signs.of(store, latest, now), "risk": risk.of(store, latest, now),
                       "history": [public(n, trips, now) for n in steps(history)[1:]]})
    states = {}
    for trip in {t for e in events for t in e["trips"]}:
        states[trip] = worst_of(trips.by_id[trip]["routes"][0], events)
        states[trip]["detour"] = detour(trips, trip, events)
    # Two closures at the same time can leave far who neither of them leaves alone.
    shut = [piece for e in events if e["state"] == "closed" and not e["vague"] for piece in trips.cover(*spot(e))]
    return {"events": events, "trips": states, "reach": trips.reach.after(shut) if shut else None,
            "reports": reports.on_screen(store, trips, now)}


def closed(events):
    """Sections to avoid. A closure that expired still counts: nobody has said it is over."""
    return frozenset(s for e in events if e["status"] == "closed" for s in e["sections"])


def detour(trips, trip, events):
    """The best other way if the usual one is closed. INEGI knows the road; how it is today, nobody knows."""
    ways = trips.options(trip, closed(events))
    found = next((w for w in ways if w["kind"] == "detour"), None)
    if found:
        return {**{k: found[k] for k in ("name", "km", "minutes", "toll_km", "dirt_km")},
                "more_minutes": found["minutes"] - ways[0]["minutes"], **worst_of(found["steps"], events)}
    return None


REPLAY_LABEL = "REPETICIÓN del 8 de diciembre de 2026. No es un aviso de hoy."


def correction(notice, trips, replay=False):
    lines = [REPLAY_LABEL, ""] if replay else []
    return "\n".join(lines + [
        f"Corrección: retiramos el aviso «{called(notice)}: {trips.where(*spot(notice))}» "
        "porque tenía un error.", "", "Esto no significa que la carretera esté abierta. "
        "Antes de salir, confirma con Protección Civil."])


def no_other(notice, name):
    """That no other way is known: if only the stretch is, it is not known either whether the usual one is cut."""
    return (f"Falta saber el punto exacto. No encontramos otro camino a {name} que evite todo ese tramo." if notice["vague"] else
            f"No conocemos otro camino a {name} que evite ese punto.")


def since(moment, now):
    """'desde el viernes 25, 9:43 p.m.', or None if it has just begun."""
    return f"desde {spoken_moment(moment, now)}" if now - moment > LONG else None


def message(notice, trips, mine, replay=False, events=(), more=False, again=False, began=None, danger=None):
    """The Telegram text: status and place first, then who says so and when.

    `mine` are the trips this person follows, among those the notice affects. `more`: they already have this notice, and
    now there is more to tell. `again`: nothing changed, and they have heard nothing for hours. `began`: since when it is so.
    """
    lines = [REPLAY_LABEL, ""] if replay else []
    lines += ["Ya hay más información de este aviso.", ""] if more else ["Sigue cerrada." if notice["status"] == "closed" else "Sigue igual.", ""] if again else []
    lines += [f"{called(notice)}: {trips.where(*spot(notice))}",
              *([f"{'Tu viaje' if len(mine) == 1 else 'Tus viajes'}: {trips.journeys(mine)}"] if mine else []), "",
              notice["text"], *([risk.line(danger)] if danger else []), *([f"{'Cerrada' if notice['status'] == 'closed' else 'Está así'} {began}"] if began and notice["status"] != "open" else []), "",
              f"Lo dice: {says(notice)}, {spoken_time(notice['published_at'])}",
              *(dict.fromkeys(v["url"] for v in notice["voices"]) or [notice["url"]])]
    if notice["auto"]:
        lines.append(f"Tramo lo publicó solo, {'porque varias fuentes dicen lo mismo' if notice['source'] == 'press' else 'con lo que publicó la autoridad'}.")
    if notice["status"] != "open":
        lines.append(f"{'Sin hora de reapertura' if notice['status'] == 'closed' else 'Nadie ha dicho cuándo termina'}. Si algo cambia, te escribo.")
    if notice["status"] == "closed":
        for trip in mine:
            other = detour(trips, trip, events)
            lines += ["", f"Otro camino a {trips.by_id[trip]['name']}, según INEGI: {spoken_way(other)}. "
                          "No sabemos cómo está hoy." if other else
                      no_other(notice, trips.by_id[trip]["name"])]
    lines += ["", "Antes de salir, confirma con Protección Civil."]
    return "\n".join(lines)


def silence(notice, trips, mine, now, replay=False, began=None):
    """What is written when the time of a notice ends and nobody has said anything else: it is not known how it is now."""
    lines = [REPLAY_LABEL, ""] if replay else []
    lines += ["Nadie ha confirmado que ya haya paso." if notice["status"] == "closed" else "Nadie ha dicho cómo sigue el camino.", "", f"{called(notice)}: {trips.where(*spot(notice))}",
              *([f"{'Tu viaje' if len(mine) == 1 else 'Tus viajes'}: {trips.journeys(mine)}"] if mine else []), "",
              notice["text"], *([f"{'Cerrada' if notice['status'] == 'closed' else 'Está así'} {began}"] if began else []), "",
              f"Última noticia: {says(notice)}, {spoken_moment(notice['published_at'], now)}",
              notice["url"], "", ("Puede que ya haya terminado, pero nadie lo ha dicho." if cause.passes(notice["status"], notice["causes"]) else "Puede seguir igual.") + " Pregunta a Protección Civil antes de salir. Si alguien dice algo nuevo, te escribo."]
    return "\n".join(lines)


def spoken_way(way):
    """'por la autopista, 216 km, 3 h 3 min, 84 km de cuota'"""
    hours, minutes = divmod(way["minutes"], 60)
    parts = [way["name"][0].lower() + way["name"][1:], f"{way['km']} km",
             " ".join(t for t in (f"{hours} h" if hours else "", f"{minutes} min" if minutes else "") if t)]
    parts += [f"{way['toll_km']} km de cuota"] if way["toll_km"] else []
    parts += [f"{way['dirt_km']} km de terracería"] if way["dirt_km"] else []
    return ", ".join(parts)
