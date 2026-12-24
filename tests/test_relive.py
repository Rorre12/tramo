"""The replay of 8 December that the public can open: it tells the day, it always says that it is past and nobody can change it."""
import unittest

from fastapi.testclient import TestClient

from tests.test_app import TRIPS
from tramo import replay
from tramo.server import create_app
from tramo.store import Store

PAST = f"/{replay.PLACE}"


class Relive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.store = Store(":memory:")
        cls.web = TestClient(create_app(cls.store, "secreta", background=False, use_telegram=False, trips=TRIPS, relive=True))

    def board(self, moment):
        return self.web.get(f"{PAST}/{moment}/api/board").json()

    def test_what_was_known_at_each_moment(self):
        told = {moment: [(e["status"], e["km_from"], len(e["history"])) for e in self.board(moment)["events"]] for moment in replay.MOMENTS}
        self.assertEqual({"antes": [], "cierre": [("closed", 86.4, 0)], "un-carril": [("one_lane", 87, 1)]}, told)
        self.assertEqual(["196", "196", "197"], [self.board(moment)["front"]["number"] for moment in replay.MOMENTS])

    def test_the_way_to_pichucalco_offers_another_one(self):
        ways = {moment: self.web.get(f"{PAST}/{moment}/api/trips/pichucalco").json()["ways"] for moment in replay.MOMENTS}
        self.assertEqual(["none", "closed", "one_lane"], [ways[moment][0]["state"] for moment in replay.MOMENTS])
        self.assertIn("detour", [way["kind"] for way in ways["cierre"]])

    def test_the_hour_does_not_go_on(self):
        self.assertEqual(replay.MOMENTS["cierre"].timestamp(), self.board("cierre")["now"])
        self.assertEqual(self.board("cierre")["now"], self.board("cierre")["now"])

    def test_it_says_that_it_is_past(self):
        for moment in replay.MOMENTS:
            self.assertEqual((moment, list(replay.MOMENTS)), (self.board(moment)["replay"]["at"], list(self.board(moment)["replay"]["moments"])))
            self.assertEqual("noindex", self.web.get(f"{PAST}/{moment}/").headers["x-robots-tag"])

    def test_only_the_trips_can_be_seen(self):
        for path in ("editor", "api/editor", "api/notices", "api/notices.atom", "api/notices.geojson", "api/notices/1.cap", "api/health", "api/sky", "docs", "openapi.json", "a/pichucalco", "..%2f.env"):
            self.assertEqual(404, self.web.get(f"{PAST}/cierre/{path}").status_code, path)
        for path in ("api/login", "api/replay/advance", "api/notices", "api/board"):
            self.assertEqual(404, self.web.post(f"{PAST}/cierre/{path}", json={"password": ""}).status_code, path)
        for path in ("", "app.js", "style.css", "relief.webp", "vendor/planck/planck.mjs", "api/places", "api/rain", "api/network", "api/trips/tapachula--comitan"):
            self.assertEqual(200, self.web.get(f"{PAST}/cierre/{path}").status_code, path)

    def test_today_does_not_know_about_it(self):
        self.assertEqual([], self.web.get("/api/board").json()["events"])
        self.assertEqual([], self.store.events())
        self.assertFalse(self.web.get("/api/board").json()["replay"])

    def test_its_address(self):
        self.assertEqual(f"{replay.PLACE}/cierre/", self.web.get("/api/board").json()["relive"])
        for path in (PAST, f"{PAST}/cierre"):
            self.assertEqual(f"{PAST}/cierre/", self.web.get(path, follow_redirects=False).headers["location"])
        self.assertEqual(404, self.web.get(f"{PAST}/otro").status_code)

    def test_it_can_be_taken_away(self):
        web = TestClient(create_app(Store(":memory:"), "secreta", background=False, use_telegram=False, trips=TRIPS))
        self.assertIsNone(web.get("/api/board").json()["relive"])
        for path in (PAST, f"{PAST}/cierre", f"{PAST}/cierre/", f"{PAST}/cierre/api/board"):
            self.assertEqual(404, web.get(path).status_code, path)


if __name__ == "__main__":
    unittest.main()
