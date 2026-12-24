"""Watch the official sources: bulletins go to the page and to the editor, the weather to the trips."""
import logging
import threading
import time
from datetime import datetime

from tramo import civil, reports, sources
from tramo.config import CHIAPAS

log = logging.getLogger("tramo.readers")
MINUTE, HOUR, DAY = 60, 3600, 86400
SOURCES = {"forecast": ("Pronóstico por hora del SMN", 3 * HOUR),  # first, because the page is waiting for the rain
           "bulletins": ("Comunicados de Protección Civil", 15 * MINUTE),
           "fronts": ("Aviso de frentes fríos del SMN", 30 * MINUTE),
           "rivers": ("Ríos grandes, modelo GloFAS", 6 * HOUR),
           "stations": ("Estaciones de lluvia de Protección Civil", 15 * MINUTE)}  # the last one, because they are many
RETRY = 5 * MINUTE     # after a failure; twice as long after each one in a row
STILL_GOOD = DAY       # how old what was kept can be: the forecast covers more than four days
LOG_LASTS = 30 * DAY
LATEST = 5  # bulletins looked at each time
NERVES = HOUR          # with less than this without a reading, nobody has to worry
SILENT, LOOK_AGAIN = DAY, 6 * HOUR  # a station that has not spoken for a day is only asked now and then
GIVE_UP = 3            # stations in a row that do not answer: it is the server, and not them


class Readers:
    def __init__(self, store, trips, clock, fetch=sources.fetch):
        self.store, self.trips, self.clock, self.fetch = store, trips, clock, fetch
        self.edition, self.hours, self.front, self.flows = 0, {}, None, []
        self.bulletins, self.stations, self._listed = [], [], (None, [])
        self.status = {key: {"name": name, "read_at": None, "error": None} for key, (name, _) in SOURCES.items()}
        self._next, self._failures = dict.fromkeys(SOURCES, 0), dict.fromkeys(SOURCES, 0)
        self._stop, self._busy, self._since = threading.Event(), threading.Lock(), clock.now()
        self._recall()

    @property
    def hours(self):
        """The forecast of each municipality. `edition` changes with it."""
        return self._hours

    @hours.setter
    def hours(self, hours):
        self._hours, self.edition = hours, self.edition + 1

    def _recall(self):
        """Start with the last thing that was read, with its true time, and not from nothing."""
        for key, name in (("forecast", "hours"), ("fronts", "front"), ("rivers", "flows"),
                          ("bulletins", "bulletins"), ("stations", "stations")):
            read_at, value = self.store.kept(key)
            if read_at and 0 <= self.clock.now() - read_at < STILL_GOOD:
                setattr(self, name, value)
                self.status[key]["read_at"] = read_at
                self._next[key] = read_at + SOURCES[key][1]

    def _attempt(self, key):
        began, now, error = time.monotonic(), self.clock.now(), None
        try:
            getattr(self, "read_" + key)()
        except sources.SourceChanged as reason:
            error = "La página cambió: hay que revisarla a mano."
            log.warning("%s: %s", key, reason)
        except Exception as reason:
            error = "No respondió."
            log.warning("%s: %r", key, reason)
        every = SOURCES[key][1]
        self._failures[key] = self._failures[key] + 1 if error else 0
        self._next[key] = now + (min(every, RETRY * 2 ** (self._failures[key] - 1)) if error else every)
        self.status[key].update(error=error, **({} if error else {"read_at": now}))
        self.store.add_reading(key, now, time.monotonic() - began, error)

    def read_bulletins(self):
        listed = sources.parse_bulletin_list(self.fetch(sources.BULLETINS).decode("utf-8"))
        known, latest = {b["id"]: b for b in self.bulletins}, []
        for item in listed[:LATEST]:
            if item["id"] not in known:
                bulletin = sources.parse_bulletin(self.fetch(item["url"]).decode("utf-8"))
                known[item["id"]] = {**item, "date": bulletin["date"], "roads": bulletin["roads"]}
                self._draft(item, bulletin)
            latest.append(known[item["id"]])
        if latest != self.bulletins:
            self.bulletins, self.edition = latest, self.edition + 1
        self.store.keep("bulletins", self.clock.now(), self.bulletins)

    def _draft(self, item, bulletin):
        """What talks about roads also waits for the editor, once."""
        key = "pc:" + item["id"]
        if bulletin["road_sentences"] and not self.store.has_draft(key):
            # The page gives a date but no time: midday, and the editor corrects it.
            day = datetime.fromisoformat(bulletin["date"] + "T12:00:00").replace(tzinfo=CHIAPAS)
            self.store.add_draft(key, "pc", item["url"], bulletin["title"],
                                 "\n".join(bulletin["road_sentences"]), day.timestamp(),
                                 {"km_from": bulletin["kms"][0]} if len(bulletin["kms"]) == 1 else {})

    def read_stations(self):
        """The rain gauges, one after the other: it is a small server and nobody is in a hurry."""
        now, before = self.clock.now(), {s["id"]: s for s in self.stations}
        listed_at, listed = self._listed
        if listed_at is None or now - listed_at >= DAY:
            listed = [(number, code) for number, city in sources.parse_station_list(self.fetch(sources.STATIONS).decode("utf-8"))
                      if (code := civil.code_of(city, self.trips))]
            self._listed = now, listed
        found, tried, silent, failed = [], 0, 0, 0
        for number, code in listed:
            old = before.get(number)
            if old and now - old["at"] > SILENT and now - old["asked_at"] < LOOK_AGAIN:
                found.append(old)
                continue
            tried += 1
            try:
                rain, silent = sources.parse_station(self.fetch(sources.STATION + number)), 0
            except OSError:
                rain, silent, failed = old, silent + 1, failed + 1
                if silent >= GIVE_UP:
                    raise
            rain = rain or old or {"at": 0, "now_mm": 0, "hour_mm": 0, "day_mm": 0}
            found.append({**rain, "id": number, "code": code, "asked_at": now})
        if tried and failed == tried:
            raise OSError("no station answered")
        self.stations, self.edition = found, self.edition + 1
        self.store.keep("stations", now, found)

    def read_forecast(self):
        self.hours = sources.parse_hours(self.fetch(sources.HOURS), self.trips.forecast_codes())
        self.store.keep("forecast", self.clock.now(), self.hours)

    def read_fronts(self):
        self.front = sources.parse_front(self.fetch(sources.FRONTS).decode("utf-8"))
        self.store.keep("fronts", self.clock.now(), self.front)

    def read_rivers(self):
        self.flows = self.trips.rivers.parse(self.fetch(self.trips.rivers.url))
        self.edition += 1
        self.store.keep("rivers", self.clock.now(), self.flows)

    def check(self, *keys):
        """Read some sources now or, without names, the ones whose time has come."""
        with self._busy:
            for key in keys or [k for k in SOURCES if self.clock.now() >= self._next[k]]:
                self._attempt(key)

    def state(self):
        """When each source was last read. The page tells which one is late: without it, silence says even less."""
        now = self.clock.now()
        return {key: {**status, "late": bool(status["error"] and not status["read_at"]) or
                      now - (status["read_at"] or self._since) > max(NERVES, 2 * SOURCES[key][1])} for key, status in self.status.items()}

    def health(self):
        """The same, with how the readings of the last day went."""
        day = self.store.readings(self.clock.now() - DAY)
        return {key: {**state, **day.get(key, {"readings": 0, "failed": 0, "seconds": None})} for key, state in self.state().items()}

    def run(self):
        if self.trips.forecast_codes() - set(self.hours):  # the roads changed since the forecast was kept
            self._next["forecast"] = 0
        while not self._stop.is_set():
            try:
                self.check()
                self.store.drop_reports(self.clock.now() - reports.LIFE)
                self.store.drop_readings(self.clock.now() - LOG_LASTS)
            except Exception:  # whatever happens, the next minute it tries again
                log.exception("the readers stumbled")
            self._stop.wait(MINUTE)

    def stop(self):
        self._stop.set()
