"""The notices in formats that other programs read: CAP 1.2, Atom and GeoJSON.

Tramo always signs as the sender and says that it is not an authority. Who said it goes next to it, with the
link to what they published. Every message expires, and the replay of a past day is marked as an exercise.
https://docs.oasis-open.org/emergency/cap/v1.2/CAP-v1.2-os.html
"""
import hashlib
import re
from math import cos, hypot, radians
from xml.etree.ElementTree import Element, SubElement, indent, tostring

from tramo.config import local, spoken_time
from tramo.notices import REPLAY_LABEL, SOURCES, STATE_TEXT, STATUSES, UNCONFIRMED_FOR, spot

SENDER = "github.com/Rorre12/tramo"  # unique in the world, and the same wherever it is hosted
SIGNED = "Tramo (proyecto independiente, no es una autoridad)"
ABOUT = ("Repite lo que publican las fuentes oficiales, con su enlace. Tramo no es una autoridad. "
         "Que un camino no aparezca aquí no quiere decir que esté abierto.")
CONFIRM = "Antes de salir, confirma con Protección Civil."
WRONG = "Tramo retiró este aviso porque tenía un error. Eso no quiere decir que la carretera esté abierta."
KEPT = 30 * 86400  # how far back the feed goes
MOST = 100
# What each state asks for. How grave it is stays "Unknown": the source does not rate it, and neither do we.
EVENTS = {"closed": ("Cierre total de carretera", "Avoid", "Immediate"),
          "one_lane": ("Paso en un solo carril", "Monitor", "Immediate"),
          "caution": ("Precaución en carretera", "Monitor", "Immediate"),
          "open": ("Carretera reabierta", "AllClear", "Past")}


def moment(seconds):
    """'2026-12-08T08:20:00-06:00'"""
    return local(seconds).isoformat(timespec="seconds")


def clean(text):
    """Without the invisible characters that XML does not allow and that a copied text can bring."""
    return re.sub("[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]", "", text)


def fill(parent, *pairs):
    """Add (name, text) children, without the empty ones."""
    for name, text in pairs:
        if text not in (None, ""):
            SubElement(parent, name).text = clean(str(text))
    return parent


def written(root):
    indent(root)
    return b'<?xml version="1.0" encoding="UTF-8"?>\n' + tostring(root, encoding="unicode").encode() + b"\n"


def etag(body):
    return f'W/"{hashlib.sha256(body).hexdigest()[:24]}"'


def headline(notice, trips):
    text = f"{STATUSES[notice['status']]}: {trips.where(*spot(notice))}"
    return f"Aviso retirado. {text}" if notice["withdrawn"] else text


def told(notice):
    return WRONG if notice["withdrawn"] else (
        f"{notice['text']}\n\nLo dice {SOURCES[notice['source']][0]}, {spoken_time(notice['published_at'])}".rstrip(".") + ".")


def changed_at(notice):
    """When it was withdrawn or, if it was not, when it was published here."""
    return max(notice["withdrawn"], notice["confirmed_at"])


def around(place):
    """The smallest circle, from the middle of the stretch, that holds it: 'latitude,longitude kilometres'."""
    points = [p for line in place["lines"] for p in line]
    west, east = min(p[0] for p in points), max(p[0] for p in points)
    south, north = min(p[1] for p in points), max(p[1] for p in points)
    lon, lat = place["point"] or ((west + east) / 2, (south + north) / 2)
    far = max(hypot((p[0] - lon) * 111.32 * cos(radians(lat)), (p[1] - lat) * 110.57) for p in points)
    return f"{lat:.5f},{lon:.5f} {max(far, .3) + .05:.1f}"


def cap(notice, earlier, trips, replay=False):
    """One notice as a CAP 1.2 message. `earlier` are the ones of the same event that it replaces."""
    gone = bool(notice["withdrawn"])
    name = f"tramo-{notice['id']}"
    about = [notice] if gone else earlier
    root = fill(Element("alert", xmlns="urn:oasis:names:tc:emergency:cap:1.2"),
                ("identifier", f"{name}-retirado" if gone else name), ("sender", SENDER), ("sent", moment(changed_at(notice))),
                ("status", "Exercise" if replay else "Actual"),
                ("msgType", "Cancel" if gone else "Update" if earlier else "Alert"),
                ("source", SOURCES[notice["source"]][0]), ("scope", "Public"),
                ("note", " ".join(t for t in (replay and REPLAY_LABEL, gone and WRONG) if t)),
                ("references", " ".join(f"{SENDER},tramo-{n['id']},{moment(n['confirmed_at'])}" for n in about)),
                ("incidents", f"tramo-suceso-{notice['event']}"))
    event, response, urgency = EVENTS[notice["status"]]
    info = fill(SubElement(root, "info"),
                ("language", "es-MX"), ("category", "Transport"), ("event", event),
                ("responseType", "Monitor" if gone else response), ("urgency", "Unknown" if gone else urgency),
                ("severity", "Unknown"), ("certainty", "Unknown" if gone else "Observed"),
                ("effective", moment(notice["published_at"])), ("expires", moment(notice["expires_at"])),
                ("senderName", SIGNED), ("headline", headline(notice, trips)), ("description", told(notice)),
                ("instruction", CONFIRM), ("web", notice["url"]))
    for key, value in (("roadStatus", "withdrawn" if gone else notice["status"]), ("kmFrom", notice["km_from"]), ("kmTo", notice["km_to"])):
        if value is not None:
            fill(SubElement(info, "parameter"), ("valueName", key), ("value", value))
    fill(SubElement(info, "area"), ("areaDesc", trips.where(*spot(notice))), ("circle", around(trips.place(*spot(notice)))))
    return written(root)


def atom(notices, trips, base, since, replay=False):
    """The last notices, the newest change first, each with its CAP message. `since` is for when there are none."""
    tag = "tag:github.com,2026:Rorre12/tramo"
    notices = sorted(notices, key=changed_at, reverse=True)[:MOST]
    root = fill(Element("feed", {"xmlns": "http://www.w3.org/2005/Atom", "xml:lang": "es-MX"}),
                ("id", f"{tag}/avisos"), ("title", "Tramo: avisos oficiales de las carreteras de Chiapas"),
                ("subtitle", f"{REPLAY_LABEL} {ABOUT}" if replay else ABOUT),
                ("updated", moment(changed_at(notices[0]) if notices else since)))
    fill(SubElement(root, "author"), ("name", SIGNED))
    SubElement(root, "link", rel="self", type="application/atom+xml", href=f"{base}/api/notices.atom")
    SubElement(root, "link", rel="alternate", type="text/html", href=f"{base}/")
    for notice in notices:
        entry = fill(SubElement(root, "entry"),
                     ("id", f"{tag}/aviso/{notice['id']}"), ("title", headline(notice, trips)),
                     ("published", moment(notice["confirmed_at"])), ("updated", moment(changed_at(notice))),
                     ("summary", told(notice)))
        SubElement(entry, "category", term="withdrawn" if notice["withdrawn"] else notice["status"], label=STATUSES[notice["status"]])
        SubElement(entry, "link", rel="alternate", type="text/html", href=notice["url"])
        SubElement(entry, "link", rel="related", type="application/cap+xml", href=f"{base}/api/notices/{notice['id']}.cap")
    return written(root)


def geojson(shown, trips, base, replay=False):
    """What is on screen now, to put on another map: a line if the notice has a stretch, or its point. It has no
    hour of its own, so that whoever asks again knows if something changed."""
    features = []
    for event in shown["events"]:
        lines = event["lines"]
        stretch = event["km_from"] is None or event["km_to"] not in (None, event["km_from"])
        geometry = ({"type": "Point", "coordinates": event["point"]} if not stretch else
                    {"type": "LineString", "coordinates": lines[0]} if len(lines) == 1 else
                    {"type": "MultiLineString", "coordinates": lines})
        features.append({"type": "Feature", "id": event["id"], "geometry": geometry, "properties": {
            "state": event["state"], "state_text": STATE_TEXT[event["state"]], "where": event["where"], "text": event["text"],
            "source": event["source"], "url": event["url"], "cap": f"{base}/api/notices/{event['id']}.cap",
            **{key: moment(event[key]) for key in ("published_at", "expires_at")},
            "expired": event["expired"], "trips": [trips.by_id[t]["name"] for t in event["trips"]]}})
    return {"type": "FeatureCollection", "sender": SIGNED, "about": ABOUT,
            "replay": REPLAY_LABEL if replay else None, "unconfirmed_hours": UNCONFIRMED_FOR // 3600, "features": features}
