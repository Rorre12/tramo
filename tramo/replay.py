"""Replay of the real closure of 8 December 2026 on highway 195.

With `--replay` the two posts by Civil Protection wait in the editor's inbox at the hour they
came out. On the public page the day is told in three moments that stand still. The texts are summaries; the links go to the original posts. The cold
front notices are quoted from the PDFs that the weather service still serves.
"""
from datetime import datetime

from tramo.config import CHIAPAS


def at(hour, minute):
    return datetime(2026, 12, 8, hour, minute, tzinfo=CHIAPAS)


START = at(8, 25)
PLACE = "8-de-diciembre"  # its address inside the page
MOMENTS = {"antes": at(8, 0), "cierre": at(8, 30), "un-carril": at(20, 30)}
ROAD = "federal-195-villahermosa-escopetazo"
POSTS = [
    (at(8, 20), "https://www.facebook.com/share/p/1E32uzHgjJ/", "Cierre total en la federal 195",
     "Cierre total a la circulación en el km 86+400, tramo Pichucalco-Ixtacomitán, a la altura de Quinta Amparito.",
     {"section": ROAD, "km_from": 86.4, "status": "closed", "hours": 24}),
    (at(20, 18), "https://www.facebook.com/share/p/1AAXLqeUFT/", "Paso provisional en la federal 195",
     "Paso provisional en un solo carril en el km 87, con trabajos de la SICT.",
     {"section": ROAD, "km_from": 87, "status": "one_lane", "hours": 24}),
]


SMN = "https://smn.conagua.gob.mx/tools/GUI/PortalLaravel/public/generarPDFFrentesFrios/"
FRONTS = [
    {"number": "196", "issued_at": datetime(2026, 12, 7, 22, tzinfo=CHIAPAS).timestamp(), "url": SMN + "635",
     "mentions": [{"day": "2026-12-08", "text": "El frente núm. 11 se mantendrá como estacionario sobre el golfo de "
                   "México el sureste del país, y su interacción con un canal de baja presión sobre la península de "
                   "Yucatán, propiciarán lluvias puntuales intensas en zonas de Veracruz, Oaxaca, Chiapas y Tabasco."}]},
    {"number": "197", "issued_at": at(10, 0).timestamp(), "url": SMN + "636",
     "mentions": [{"day": "2026-12-08", "text": "El frente núm. 11 se mantendrá como estacionario sobre el sur del golfo "
                   "de México, en interacción con un canal de baja presión sobre el sureste mexicano y la península de "
                   "Yucatán, ocasionarán lluvias puntuales intensas en zonas de Veracruz (sur), Chiapas (noroeste) y "
                   "Tabasco (oeste)."}]},
]


def front(now):
    """The cold front notice in force at that hour."""
    return max((f for f in FRONTS if f["issued_at"] <= now), key=lambda f: f["issued_at"], default=None)


def load(store, clock):
    for when, url, title, text, suggestion in POSTS:
        if when.timestamp() <= clock.now():
            store.add_draft(url, "pc", url, title, text, when.timestamp(), suggestion)


def publish(desk, clock):
    """What was known at that hour, already published."""
    now, case = clock.now(), None
    for when, url, _, text, suggestion in POSTS:
        if when.timestamp() <= now:
            clock.jump_to(when)
            case = desk.publish({"km_to": None, **suggestion, "text": text, "source": "pc", "url": url, "published_at": when.timestamp(), "event": case})["event"]
    clock.jump_to(datetime.fromtimestamp(now, CHIAPAS))


def advance(store, clock):
    """Jump to a few minutes after the next post. False if there are none left."""
    for when, *_ in POSTS:
        if when.timestamp() > clock.now():
            clock.jump_to(datetime.fromtimestamp(when.timestamp() + 300, CHIAPAS))
            load(store, clock)
            return True
    return False
