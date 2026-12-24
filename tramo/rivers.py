"""Large rivers that a way crosses and that would carry more water than usual.

It compares the forecast of GloFAS, a model with cells of 5 km, with ten years of the same model in the same place.
It only speaks when the water goes above what the river carries on 95 of every 100 days. It never says that it will
flood, how high the water will be or at what time, and when it says nothing that is not a sign that all is well:
the model does not see small rivers. The rivers and what is a lot for each one come from scripts/build_rivers.py.
"""
import json
from datetime import timedelta

from tramo.config import ROOT, local
from tramo.sources import SourceChanged

DAYS = 3  # today and the two next ones, like the departures of the page. For the model the day begins at 6 p.m.
API = "https://flood-api.open-meteo.com/v1/flood?latitude={}&longitude={}&daily=river_discharge&past_days=1&forecast_days=" + str(DAYS + 1)


class Rivers:
    def __init__(self, path=ROOT / "data" / "rivers.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        self.credit, self.all = data["credit"], data["rivers"]
        self.url = API.format(*(",".join(str(r["cell"][i]) for r in self.all) for i in (0, 1)))

    def parse(self, body):
        """[{"2026-12-24": m3/s, ...}, ...], in the order of the rivers."""
        answers = json.loads(body)
        answers = answers if isinstance(answers, list) else [answers]
        try:
            if len(answers) != len(self.all):
                raise KeyError(len(answers))
            found = [{day: flow for day, flow in zip(a["daily"]["time"], a["daily"]["river_discharge"], strict=True) if flow is not None}
                     for a in answers]
        except (KeyError, TypeError, ValueError) as error:
            raise SourceChanged(f"rivers: {error!r}") from None
        if not any(found):
            raise SourceChanged("no flow for any river")
        return found

    def rising(self, steps, lengths, flows, now):
        """[{"name", "km", "days"}, ...]: the rivers of a way with more water than usual, in the order they are crossed."""
        if not flows or len(flows) != len(self.all):  # what was kept is from another list of rivers
            return []
        days = [(local(now) + timedelta(days=i)).date().isoformat() for i in range(DAYS)]
        found, done = [], 0
        for step in steps:
            key, back = step.lstrip("-"), step[0] == "-"
            for river, flow in zip(self.all, flows):
                metre = river["sections"].get(key)
                high = [day for day in days if flow.get(day, 0) > river["much"]]
                if metre is not None and high and all(f["name"] != river["name"] for f in found):
                    found.append({"name": river["name"], "days": high,
                                  "km": round((done + (lengths[key] - metre if back else metre)) / 1000, 1)})
            done += lengths[key]
        return sorted(found, key=lambda f: f["km"])
