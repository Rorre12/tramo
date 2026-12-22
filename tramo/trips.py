"""The four trips, and which of them a place on the road belongs to."""
import json

from tramo.config import ROOT
from tramo.kilometre import Road, find_kms

DATA = ROOT / "data"


class UnknownPlace(ValueError):
    """Shown to the editor, so the messages are in Spanish."""


class Trips:
    def __init__(self):
        data = json.loads((DATA / "trips.json").read_text(encoding="utf-8"))
        self.all, self.credits = data["trips"], data["credits"]
        self.by_id = {trip["id"]: trip for trip in self.all}
        self.sections = {s["id"]: s for trip in self.all for s in trip["sections"]}
        self.roads = {s["road"]: Road.load(DATA / f"{s['road']}.json")
                      for s in self.sections.values() if s["road"]}

    def place(self, section_id, km_from=None, km_to=None):
        """Line and point of a notice. Without kilometres it covers the whole section."""
        section = self.sections.get(section_id)
        if not section:
            raise UnknownPlace("Ese tramo no existe.")
        if km_from is None:
            return {"line": section["line"], "point": None, "approximate": False}
        if not section["road"]:
            raise UnknownPlace("Ese tramo no tiene postes de kilómetro: déjalo sin km.")
        road = self.roads[section["road"]]
        km_to = km_from if km_to is None else km_to
        ends = [road.metres_at(km) for km in (km_from, km_to)]
        if None in ends or not all(section["from_m"] <= m <= section["to_m"] for m in ends):
            raise UnknownPlace("Ese kilómetro queda fuera de la parte del tramo que tiene postes.")
        spot = road.locate(km_from)
        if km_from == km_to:  # show the stretch between the two posts around it
            ends = [road.metres_at(km) for km in spot["between_posts"]]
        return {"line": road.stretch(*ends), "point": [spot["lon"], spot["lat"]],
                "approximate": spot["approximate"] or road.locate(km_to)["approximate"]}

    def crossing(self, section_id):
        """Ids of the trips that use a section."""
        return [t["id"] for t in self.all if section_id in (s["id"] for s in t["sections"])]

    def find(self, trip_id, text):
        """Every place of a trip where the kilometre in a text can be."""
        kms = find_kms(text) or find_kms("km " + text.strip())
        found = []
        for km in kms[:1]:
            for section in self.by_id[trip_id]["sections"]:
                try:
                    if section["road"]:
                        found.append({"km": km, "section": section["id"], "name": section["name"],
                                      **self.place(section["id"], km)})
                except UnknownPlace:
                    pass
        return kms[:1], found
