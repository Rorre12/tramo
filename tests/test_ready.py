"""What everybody asks for is written once, and is never old when something changes."""
import time
import unittest
from concurrent.futures import ThreadPoolExecutor

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from tests.test_app import HOUR, TRIPS, FakeTelegram, draft
from tramo.bot import Bot
from tramo.config import Clock
from tramo.notices import check
from tramo.readers import Readers
from tramo.ready import Ready
from tramo.server import create_app
from tramo.store import Store


class OnlyOnce(unittest.TestCase):
    def setUp(self):
        self.version, self.times, ready, app = 1, 0, Ready(), FastAPI()

        def write():
            self.times += 1
            time.sleep(.02)
            return {"written": self.times, "text": "ñ" * 2000}

        @app.get("/")
        def answer(request: Request):
            return ready.answer(request, "one", self.version, write)

        self.web = TestClient(app)

    def test_many_at_the_same_time(self):
        with ThreadPoolExecutor(12) as together:
            found = list(together.map(lambda _: self.web.get("/").json()["written"], range(40)))
        self.assertEqual((set(found), self.times), ({1}, 1))
        self.version = 2
        self.assertEqual(self.web.get("/").json()["written"], 2)

    def test_who_already_has_it_does_not_download_it_again(self):
        first = self.web.get("/")
        again = self.web.get("/", headers={"If-None-Match": first.headers["etag"]})
        self.assertEqual((again.status_code, again.content), (304, b""))
        self.version = 2
        self.assertEqual(self.web.get("/", headers={"If-None-Match": first.headers["etag"]}).status_code, 200)

    def test_who_cannot_open_it_compressed_also_reads_it(self):
        packed, plain = self.web.get("/"), self.web.get("/", headers={"Accept-Encoding": "identity"})
        self.assertEqual((packed.headers["content-encoding"], "content-encoding" in plain.headers), ("gzip", False))
        self.assertEqual(packed.json(), plain.json())
        self.assertLess(int(packed.headers["content-length"]), int(plain.headers["content-length"]) / 10)


class Page(unittest.TestCase):
    def setUp(self):
        store = self.store = Store(":memory:")
        self.addCleanup(store.close)
        self.readers = Readers(store, TRIPS, Clock())
        self.web = TestClient(create_app(store, "x", bot=Bot(store, TRIPS, api=FakeTelegram()), readers=self.readers,
                                         background=False, trips=TRIPS))

    def test_a_notice_and_a_new_forecast_are_seen_at_once(self):
        trip = lambda: self.web.get("/api/trips/pichucalco").json()
        dry = trip()
        self.assertEqual((dry["ways"][0]["state"], dry["ways"][0]["weather"]["departures"]), ("none", []))
        now = time.time()
        notice = self.store.add_notice(check(draft(published_at=now - HOUR), TRIPS, now))
        self.assertEqual(trip()["ways"][0]["state"], "closed")
        self.store.withdraw(notice["id"], now)
        self.assertEqual(trip()["ways"][0]["state"], "none")
        start = now - now % HOUR
        self.readers.hours = {code: [{"at": start + h * HOUR, "rain_chance": 80, "rain_mm": 4, "temp": 20, "sky": "", "wind": 5,
                                      "wind_from": 90, "humidity": 80} for h in range(48)] for code in TRIPS.forecast_codes()}
        self.assertEqual(trip()["ways"][0]["weather"]["departures"][0]["rain_mm"], 4)
        self.assertEqual(self.web.get("/api/rain").json()["places"]["pichucalco"]["rain_mm"][0], 4)

    def test_the_files_of_the_page(self):
        for path, kept in {"/app.js": "no-cache", "/style.css": "no-cache", "/vendor/planck/planck.mjs": "max-age=86400"}.items():
            with self.subTest(path):
                found = self.web.get(path)
                self.assertEqual((found.status_code, found.headers["cache-control"], found.headers["content-encoding"]), (200, kept, "gzip"))
                self.assertIn(found.headers["content-type"], ("text/javascript; charset=utf-8", "text/css; charset=utf-8"))
                self.assertEqual(self.web.get(path, headers={"If-None-Match": found.headers["etag"]}).status_code, 304)
                self.assertEqual(self.web.head(path).status_code, 200)
        self.assertEqual(self.web.get("/relief.webp").headers["content-type"], "image/webp")
        for path in ("/nothing.js", "/../tramo/server.py", "/%2e%2e/.env", "/vendor/../../.env"):
            self.assertEqual(self.web.get(path).status_code, 404)


if __name__ == "__main__":
    unittest.main()
