"""The rules of a notice: who can be quoted, when it expires, what a trip shows."""
from urllib.parse import urlsplit

from tramo import reports
from tramo.config import spoken_time
from tramo.trips import UnknownPlace

HOUR = 3600
# How long an expired notice stays on screen as "nobody has confirmed it is over".
UNCONFIRMED_FOR = 72 * HOUR

SOCIAL = ("facebook.com", "x.com", "twitter.com")
SOURCES = {
    "pc": ("Protección Civil Chiapas", ("proteccioncivil.chiapas.gob.mx", *SOCIAL)),
    "gn": ("Guardia Nacional Carreteras", ("gob.mx", *SOCIAL)),
    "capufe": ("CAPUFE", ("gob.mx", *SOCIAL)),
    "sict": ("SICT", ("gob.mx", *SOCIAL)),
    "smn": ("Servicio Meteorológico Nacional", ("smn.conagua.gob.mx", *SOCIAL)),
}
# From worst to best. "open" ends an event.
STATUSES = {"closed": "Cierre total", "one_lane": "Paso en un carril",
            "caution": "Precaución", "open": "Reabierta"}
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
    if draft["status"] != "open" and expires_at <= now:
        raise Rejected("Con esa duración el aviso ya estaría caducado.")
    try:
        trips.place(draft["section"], draft["km_from"], draft["km_to"])
    except UnknownPlace as error:
        raise Rejected(str(error)) from None
    return {**{k: draft[k] for k in ("section", "km_from", "km_to", "status", "source", "published_at")},
            "text": draft["text"].strip(), "url": draft["url"].strip(),
            "expires_at": expires_at, "confirmed_at": now}


def km_text(km):
    metres = round(km * 1000)
    return f"km {metres // 1000}" + (f"+{metres % 1000:03}" if metres % 1000 else "")


def where(notice, trips):
    text = trips.sections[notice["section"]]["name"]
    if notice["km_from"] is not None:
        text += ", " + km_text(notice["km_from"])
        if notice["km_to"] not in (None, notice["km_from"]):
            text += " a " + km_text(notice["km_to"])
    return text


def public(notice, trips, now):
    """A notice as the web page and the API show it."""
    keep = ("id", "event", "section", "km_from", "km_to", "status", "text", "url",
            "published_at", "expires_at", "confirmed_at")
    return {**{k: notice[k] for k in keep}, "source": SOURCES[notice["source"]][0],
            "source_id": notice["source"], "status_text": STATUSES[notice["status"]],
            "where": where(notice, trips), "expired": notice["expires_at"] <= now}


def board(store, trips, now):
    """Events on screen and the state of every trip.

    A trip without notices is "none", never "open": silence is not a confirmation.
    """
    events, states = [], {t["id"]: {"state": "none", "events": []} for t in trips.all}
    for history in store.events():
        latest = history[0]
        if now >= latest["expires_at"] + UNCONFIRMED_FOR:
            continue
        shown = public(latest, trips, now)
        over = latest["status"] == "open"
        if over and shown["expired"]:
            continue
        state = "open" if over else "unconfirmed" if shown["expired"] else latest["status"]
        crossing = trips.crossing(latest["section"])
        events.append({**shown, "state": state, "trips": crossing,
                       **trips.place(latest["section"], latest["km_from"], latest["km_to"]),
                       "history": [public(n, trips, now) for n in history[1:]]})
        for trip in crossing:
            states[trip]["events"].append(latest["event"])
            if SEVERITY.get(state, 0) > SEVERITY.get(states[trip]["state"], 0):
                states[trip]["state"] = state
    return {"events": events, "trips": states, "reports": reports.on_screen(store, trips, now)}


REPLAY_LABEL = "REPETICIÓN del 8 de diciembre de 2026. No es un aviso de hoy."


def correction(notice, trips, replay=False):
    lines = [REPLAY_LABEL, ""] if replay else []
    return "\n".join(lines + [
        f"Corrección: retiramos el aviso «{STATUSES[notice['status']]}: {where(notice, trips)}» "
        "porque tenía un error.", "", "Esto no significa que la carretera esté abierta. "
        "Antes de salir, confirma con Protección Civil."])


def message(notice, trips, replay=False):
    """The Telegram text: status and place first, then who says so and when."""
    lines = [REPLAY_LABEL, ""] if replay else []
    names = ", ".join(trips.by_id[t]["name"] for t in trips.crossing(notice["section"]))
    lines += [f"{STATUSES[notice['status']]}: {where(notice, trips)}", f"Viaje: Tuxtla a {names}", "",
              notice["text"], "",
              f"Lo dice: {SOURCES[notice['source']][0]}, {spoken_time(notice['published_at'])}",
              notice["url"]]
    if notice["status"] != "open":
        lines.append(f"Vale hasta: {spoken_time(notice['expires_at'])}")
    lines += ["", "Antes de salir, confirma con Protección Civil."]
    return "\n".join(lines)
