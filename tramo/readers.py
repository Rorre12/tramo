"""Watch the official sources: bulletins go to the editor, the weather to the trips."""
import logging
import threading
from datetime import datetime

from tramo import reports, sources
from tramo.config import CHIAPAS

log = logging.getLogger("tramo.readers")
EVERY = 30 * 60
FORECAST_EVERY = 3 * 3600
LATEST = 5  # bulletins looked at each time


class Readers:
    def __init__(self, store, trips, clock, fetch=sources.fetch):
        self.store, self.trips, self.clock, self.fetch = store, trips, clock, fetch
        self.hours, self.front = {}, None
        self.status = {"bulletins": {"name": "Comunicados de Protección Civil", "read_at": None, "error": None},
                       "fronts": {"name": "Aviso de frentes fríos del SMN", "read_at": None, "error": None},
                       "forecast": {"name": "Pronóstico por hora del SMN", "read_at": None, "error": None}}
        self._stop, self._busy = threading.Event(), threading.Lock()

    def _attempt(self, name, read):
        try:
            read()
            self.status[name].update(read_at=self.clock.now(), error=None)
        except sources.SourceChanged as error:
            self.status[name]["error"] = "La página cambió: hay que revisarla a mano."
            log.warning("%s: %s", name, error)
        except Exception as error:
            self.status[name]["error"] = "No respondió."
            log.warning("%s: %r", name, error)

    def read_bulletins(self):
        listed = sources.parse_bulletin_list(self.fetch(sources.BULLETINS).decode("utf-8"))
        for item in listed[:LATEST]:
            key = "pc:" + item["id"]
            if self.store.has_draft(key):
                continue
            bulletin = sources.parse_bulletin(self.fetch(item["url"]).decode("utf-8"))
            if bulletin["road_sentences"]:
                # The page gives a date but no time: midday, and the editor corrects it.
                day = datetime.fromisoformat(bulletin["date"] + "T12:00:00").replace(tzinfo=CHIAPAS)
                self.store.add_draft(key, "pc", item["url"], bulletin["title"],
                                     "\n".join(bulletin["road_sentences"]), day.timestamp(),
                                     {"km_from": bulletin["kms"][0]} if len(bulletin["kms"]) == 1 else {})

    def read_forecast(self):
        names = sorted({m for trip in self.trips.all for m in trip["municipalities"]})
        self.hours = sources.parse_hours(self.fetch(sources.HOURS), names)

    def read_front(self):
        self.front = sources.parse_front(self.fetch(sources.FRONTS).decode("utf-8"))

    def check(self, forecast=True):
        with self._busy:
            self._attempt("bulletins", self.read_bulletins)
            self._attempt("fronts", self.read_front)
            read_at = self.status["forecast"]["read_at"]
            if forecast and (read_at is None or self.clock.now() - read_at > FORECAST_EVERY):
                self._attempt("forecast", self.read_forecast)

    def run(self):
        while not self._stop.is_set():
            self.check()
            self.store.drop_reports(self.clock.now() - reports.LIFE)
            self._stop.wait(EVERY)

    def stop(self):
        self._stop.set()
