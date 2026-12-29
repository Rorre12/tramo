"""Watch the official sources: bulletins go to the page and to the editor, the weather to the trips.

What is slow never makes the rest wait: the posts of Civil Protection, the media and the weather go in three lanes, and
what somebody says of a road is thought about as soon as it is read.
"""
import logging
import threading
import time
from datetime import datetime

from tramo import civil, claims, instagram, reports, signs, sources, traffic
from tramo.config import CHIAPAS
from tramo.press import NEWS, OUTLETS, Press, marks
from tramo.same import place_of

log = logging.getLogger("tramo.readers")
MINUTE, HOUR, DAY = 60, 3600, 86400
SOURCES = {"instagram": ("Instagram de Protección Civil", 2 * MINUTE),  # first, because one post can be enough to publish
           "forecast": ("Pronóstico por hora del SMN", 3 * HOUR),  # and then this, because the page is waiting for the rain
           "bulletins": ("Comunicados de Protección Civil", 15 * MINUTE),
           "fronts": ("Aviso de frentes fríos del SMN", 30 * MINUTE),
           "rivers": ("Ríos grandes, modelo GloFAS", 6 * HOUR),
           "press": ("Noticias de carreteras", 2 * MINUTE),
           "traffic": ("Tránsito en los cierres, TomTom", 10 * MINUTE),
           "stations": ("Estaciones de lluvia de Protección Civil", 15 * MINUTE)}  # the last ones, because they are many
LANES = {"posts": ("instagram",), "media": ("press", "bulletins"), "weather": ("traffic", "forecast", "fronts", "rivers", "stations")}
VOICES = LANES["posts"] + LANES["media"]  # who says how a road is
# When something happened not long ago: a closure that goes on, or that waits for one more voice
HURRY = {"press": MINUTE, "bulletins": 5 * MINUTE}
# Seconds between two readings of the posts, calm and in a hurry, while less than this much of what Meta allows is spent
PACE = (50, 45, 30), (70, 90, 60), (85, 3 * MINUTE, 2 * MINUTE), (1000, 10 * MINUTE, 10 * MINUTE)
TICK = 5               # seconds between two looks at the clock
TIDY = 5 * MINUTE      # between two times that what is old is thrown away
CATCH_UP = 10 * MINUTE  # after longer than this without reading the media, first everything is read and then it is thought about
RETRY = 5 * MINUTE     # after a failure; twice as long after each one in a row
STILL_GOOD = DAY       # how old what was kept can be: the forecast covers more than four days
LOG_LASTS = 30 * DAY
ARTICLES_LAST = 10 * DAY
LATEST = 5  # bulletins looked at each time
NERVES = HOUR          # with less than this without a reading, nobody has to worry
SILENT, LOOK_AGAIN = DAY, 6 * HOUR  # a station that has not spoken for a day is only asked now and then
GIVE_UP = 3            # stations in a row that do not answer: it is the server, and not them


class Readers:
    def __init__(self, store, trips, clock, fetch=sources.fetch, posts=None, flow=None):
        self.store, self.trips, self.clock, self.fetch, self._count = store, trips, clock, fetch, threading.Lock()
        self.posts = posts or (instagram.connected() if fetch is sources.fetch else None)  # how to ask for the posts of Civil Protection
        self.flow = flow or (traffic.connected() if fetch is sources.fetch else None)  # how to ask for the traffic of a point
        self.sources = {key: source for key, source in SOURCES.items() if {"instagram": self.posts, "traffic": self.flow}.get(key, True)}
        self.shut = dict  # the closures on screen: {event: (lon, lat)}
        # One outlet that hangs makes all of them wait, so here the patience is short. An invented page needs no rest.
        self.press = (Press(trips, lambda url: sources.fetch_new(url)[0], time.sleep, sources.fetch_new) if fetch is sources.fetch else
                      Press(trips, fetch, lambda seconds: None))
        self.news = lambda: None  # what to do after reading what somebody says about a road
        self.ask = lambda draft: None  # and with a bulletin that tells how a road is
        self.hurry = lambda: False  # whether something happened not long ago
        self.edition, self.hours, self.front, self.flows = 0, {}, None, []
        self.bulletins, self.stations, self._listed = [], [], (None, [])
        self.status = {key: {"name": name, "read_at": None, "error": None} for key, (name, _) in self.sources.items()}
        self._next, self._failures, self._tried = (dict.fromkeys(self.sources, 0) for _ in range(3))
        self._stop, self._since = threading.Event(), clock.now()
        self._busy = {lane: threading.Lock() for lane in LANES}
        self._recall()

    @property
    def hours(self):
        """The forecast of each municipality. `edition` changes with it."""
        return self._hours

    @hours.setter
    def hours(self, hours):
        self._hours = hours
        self._new_edition()

    def _new_edition(self):
        with self._count:  # the lanes go at the same time
            self.edition += 1

    def _recall(self):
        """Start with the last thing that was read, with its true time, and not from nothing."""
        read_with = [self.trips.edition, claims.VERSION]
        if self.store.kept("roads")[1] != read_with:  # it speaks of sections that may not exist any more, or now it is understood better: it is read again
            self.store.drop_articles(float("inf"))
            self.store.keep("roads", self.clock.now(), read_with)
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
        except instagram.KeyRefused as reason:
            error = "Meta ya no acepta la llave: hay que conectar la cuenta otra vez."
            log.warning("%s: %s", key, reason)
        except Exception as reason:
            error = "No respondió."
            log.warning("%s: %r", key, reason)
        every, self._tried[key] = self.pace() if key == "instagram" else SOURCES[key][1], now
        self._failures[key] = self._failures[key] + 1 if error else 0
        self._next[key] = now + (min(every, RETRY * 2 ** (self._failures[key] - 1)) if error else every)
        self.status[key].update(error=error, **({} if error else {"read_at": now}))
        self.store.add_reading(key, now, time.monotonic() - began, error)

    def pace(self):
        """How long to wait for the next reading of the posts: as little as Meta allows."""
        used = getattr(self.posts, "used", 0)
        return next(hurry if self.hurry() else calm for limit, calm, hurry in PACE if used < limit)

    def read_instagram(self):
        """The new posts of Civil Protection, the oldest first. Only what they say about a road is kept."""
        now = self.clock.now()
        for post in sorted(instagram.parse(self.posts()), key=lambda post: post["at"]):
            if now - post["at"] < NEWS and not self.store.has_article(post["url"]):
                self.store.add_article(instagram.understand({**post, "at": min(post["at"], now)}, self.trips))

    def read_bulletins(self):
        listed = sources.parse_bulletin_list(self.fetch(sources.BULLETINS).decode("utf-8"))
        known, latest = {b["id"]: b for b in self.bulletins}, []
        for item in listed[:LATEST]:
            if item["id"] not in known:
                bulletin = sources.parse_bulletin(self.fetch(item["url"]).decode("utf-8"))
                known[item["id"]] = {**item, "date": bulletin["date"], "roads": bulletin["roads"]}
                self._understand(item, bulletin)
            latest.append(known[item["id"]])
        if latest != self.bulletins:
            self.bulletins = latest
            self._new_edition()
        self.store.keep("bulletins", self.clock.now(), self.bulletins)

    def _understand(self, item, bulletin):
        """What talks about roads is one more voice, the official one, and also waits for the editor, once."""
        key = "pc:" + item["id"]
        if not bulletin["road_sentences"] or self.store.has_draft(key):
            return
        # The page gives a date but no time: midday, and the editor corrects it.
        day = datetime.fromisoformat(bulletin["date"] + "T12:00:00").replace(tzinfo=CHIAPAS).timestamp()
        said = claims.read(bulletin["title"], bulletin["text"], day, self.trips)
        suggestion = {"km_from": bulletin["kms"][0]} if len(bulletin["kms"]) == 1 else {}
        if len(said) == 1:
            place, _ = place_of([{**said[0], "official": True}], claims.map_of(self.trips))
            suggestion = {**suggestion, **(place or {}), "status": said[0]["status"]}
        draft = self.store.add_draft(key, "pc", item["url"], bulletin["title"], "\n".join(bulletin["road_sentences"]), day, suggestion)
        if said:
            self.store.add_article({"key": item["url"], "outlet": "pc", "title": bulletin["title"], "at": min(day, self.clock.now()), "marks": marks(bulletin["text"], 3),
                                    "claims": [{**{k: v for k, v in c.items() if k != "text"}, "marks": marks(c["text"])} for c in said]})
            self.store.settle([(item["url"], number) for number in range(len(said))], draft=draft["id"])
            if self.clock.now() - day < civil.RECENT * DAY:
                self.ask(draft)

    def read_press(self):
        """The new articles of every outlet. Only what they say about a road is kept."""
        now = self.clock.now()
        at_once = now - (self.status["press"]["read_at"] or 0) < CATCH_UP

        def each(articles):
            for article in articles:
                self.store.add_article(article)
            if at_once and any(article["claims"] for article in articles):
                self._think()

        self.press.read_all(now, self.store.has_article, each)
        good = sum(1 for answer in self.press.answers.values() if not answer["error"])
        self.status["press"]["detail"] = f"Respondieron {good} de {len(OUTLETS)} medios."
        if good < len(OUTLETS) / 2:
            raise OSError(f"only {good} outlets answered")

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
        self.stations = found
        self._new_edition()
        self.store.keep("stations", now, found)

    def read_forecast(self):
        self.hours = sources.parse_hours(self.fetch(sources.HOURS), self.trips.forecast_codes())
        self.store.keep("forecast", self.clock.now(), self.hours)

    def read_fronts(self):
        self.front = sources.parse_front(self.fetch(sources.FRONTS).decode("utf-8"))
        self.store.keep("fronts", self.clock.now(), self.front)

    def read_rivers(self):
        self.flows = self.trips.rivers.parse(self.fetch(self.trips.rivers.url))
        self._new_edition()
        self.store.keep("rivers", self.clock.now(), self.flows)

    def read_traffic(self):
        traffic.look(self.store, self.shut(), self.clock.now(), self.flow)

    def _due(self, key, now, hurry):
        """Whether it is time to read a source. In a hurry it comes sooner, unless the source is failing."""
        return now >= self._next[key] or bool(hurry and key in HURRY and not self._failures[key] and now - self._tried[key] >= HURRY[key])

    def check(self, *keys):
        """Read some sources now or, without names, the ones whose time has come."""
        now, hurry = self.clock.now(), self.hurry()
        for key in keys or [k for k in self.sources if self._due(k, now, hurry)]:
            self._read(key)

    def _read(self, key):
        with self._busy[next(lane for lane, keys in LANES.items() if key in keys)]:
            self._attempt(key)
        if key in VOICES:
            self._think()

    def _think(self):
        try:
            self.news()
        except Exception:  # a text that nobody could imagine must not stop the readers
            log.exception("the news could not be put together")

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
        lanes = {}
        while not self._stop.is_set():
            for name in LANES:
                if name not in lanes or not lanes[name].is_alive():
                    lanes[name] = threading.Thread(target=self._watch, args=(name,), name=name, daemon=True)
                    lanes[name].start()
            try:
                self.store.drop_reports(self.clock.now() - reports.LIFE)
                self.store.drop_signs(self.clock.now() - signs.LIFE)
                self.store.drop_readings(self.clock.now() - LOG_LASTS)
                self.store.drop_articles(self.clock.now() - ARTICLES_LAST)
            except Exception:  # whatever happens, it tries again
                log.exception("what is old could not be thrown away")
            self._stop.wait(TIDY)

    def _watch(self, lane):
        """One lane, for ever."""
        while not self._stop.is_set():
            try:
                now, hurry = self.clock.now(), self.hurry()
                for key in LANES[lane]:
                    if key in self.sources and self._due(key, now, hurry):
                        self._read(key)
            except Exception:  # whatever happens, it tries again
                log.exception("the readers stumbled")
            self._stop.wait(TICK)

    def stop(self):
        self._stop.set()
