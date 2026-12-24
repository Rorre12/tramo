"""What goes with a trip: where signal is not guaranteed, the large rivers and the link that people pass on."""
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from tests.test_app import HOUR, NOW, TRIPS, StoppedClock
from tramo.coverage import Coverage
from tramo.readers import Readers
from tramo.rivers import Rivers
from tramo.server import create_app
from tramo.sources import SourceChanged
from tramo.store import Store

WEB = Path(__file__).parent.parent / "web"


def written(name, data, made):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / name
        path.write_text(json.dumps(data), encoding="utf-8")
        return made(path)


class Signal(unittest.TestCase):
    LENGTHS = {"a": 10000, "b": 20000}

    def gaps(self, steps, **sections):
        return written("signal.json", {"credit": "", "sections": {k: {"telcel": v} for k, v in sections.items()}}, Coverage).gaps(steps, self.LENGTHS)["telcel"]

    def test_a_gap_goes_on_in_the_next_section(self):
        self.assertEqual(self.gaps(("a", "b"), a=[[8000, 10000]], b=[[0, 3000], [9000, 12000]]), [[8, 13], [19, 22]])

    def test_a_section_driven_the_other_way(self):
        self.assertEqual(self.gaps(("-a", "b"), a=[[1000, 3000]], b=[]), [[7, 9]])

    def test_small_things_are_not_told(self):
        self.assertEqual(self.gaps(("a",), a=[[1000, 1250], [4000, 5000], [5250, 6000]], b=[]), [[4, 6]])

    def test_every_way_has_its_gaps_inside(self):
        for place in TRIPS.by_id:
            way = TRIPS.usual(place)
            self.assertEqual(set(way["signal"]), {"telcel", "altan", "att"})
            for gaps in way["signal"].values():
                ends = [km for gap in gaps for km in gap]
                self.assertEqual(ends, sorted(ends))
                self.assertTrue(all(0 <= km <= way["km"] + 1 for km in ends), place)


class LargeRivers(unittest.TestCase):
    DATA = {"credit": "", "rivers": [
        {"name": "Uno", "cell": [16.5, -93], "much": 100, "sections": {"a": 4000}},
        {"name": "Dos", "cell": [16.6, -93], "much": 50, "sections": {"b": 1000}},
        {"name": "Dos", "cell": [16.7, -93], "much": 50, "sections": {"b": 9000}}]}
    TODAY, TOMORROW, FAR = "2026-12-08", "2026-12-09", "2026-12-11"

    def setUp(self):
        self.rivers = written("rivers.json", self.DATA, Rivers)

    def rising(self, *flows, steps=("a", "b")):
        return self.rivers.rising(steps, {"a": 10000, "b": 20000}, flows, NOW)

    def test_only_above_what_is_a_lot_for_that_river(self):
        self.assertEqual(self.rising({self.TODAY: 100, self.TOMORROW: 99}, {self.TODAY: 50}, {}), [])
        self.assertEqual(self.rising({self.TODAY: 90, self.TOMORROW: 101}, {}, {}), [{"name": "Uno", "km": 4, "days": [self.TOMORROW]}])

    def test_days_that_nobody_can_choose_are_not_told(self):
        self.assertEqual(self.rising({self.FAR: 900}, {}, {}), [])

    def test_a_river_is_told_once_and_where_it_is_crossed(self):
        self.assertEqual([(f["name"], f["km"]) for f in self.rising({}, {self.TODAY: 60}, {self.TODAY: 60})], [("Dos", 11)])
        self.assertEqual([(f["name"], f["km"]) for f in self.rising({}, {self.TODAY: 60}, {}, steps=("-b",))], [("Dos", 19)])

    def test_flows_of_another_list_are_not_used(self):
        self.assertEqual(self.rising({self.TODAY: 900}), [])
        self.assertEqual(self.rising(), [])

    def test_an_answer_that_changed_is_an_error_and_not_a_calm_river(self):
        one = {"daily": {"time": [self.TODAY, self.TOMORROW], "river_discharge": [3.5, None]}}
        self.assertEqual(self.rivers.parse(json.dumps([one] * 3)), [{self.TODAY: 3.5}] * 3)
        empty = {"daily": {"time": [self.TODAY], "river_discharge": [None]}}
        for answer in ([one], {"error": True}, [empty] * 3, [{"daily": {}}] * 3):
            with self.subTest(answer), self.assertRaises(SourceChanged):
                self.rivers.parse(json.dumps(answer))

    def test_the_real_ones(self):
        self.assertGreaterEqual(len(TRIPS.rivers.all), 8)
        self.assertNotIn("Grijalva", [r["name"] for r in TRIPS.rivers.all])  # the dams decide its water
        for river in TRIPS.rivers.all:
            self.assertLess(river["normal"], river["much"])
            self.assertTrue(set(river["sections"]) <= set(TRIPS.sections))
            for section, metre in river["sections"].items():
                self.assertTrue(0 <= metre <= TRIPS.lengths[section] + 1)

    def test_from_the_model_to_the_page(self):
        store, clock = Store(":memory:"), StoppedClock()
        self.addCleanup(store.close)
        selegua = next(i for i, r in enumerate(TRIPS.rivers.all) if r["name"] == "Selegua")
        answer = [{"daily": {"time": [self.TODAY], "river_discharge": [9999 if i == selegua else 1]}} for i in range(len(TRIPS.rivers.all))]
        readers = Readers(store, TRIPS, clock, lambda url: json.dumps(answer).encode())
        readers.check("rivers")
        self.assertIsNone(readers.state()["rivers"]["error"])
        self.assertEqual(Readers(store, TRIPS, StoppedClock(NOW + HOUR), None).flows, readers.flows)  # and after a restart
        crossed = next(p for p in TRIPS.by_id if set(TRIPS.rivers.all[selegua]["sections"]) & {s.lstrip("-") for s in TRIPS.usual(p)["steps"]})
        found = TRIPS.rivers.rising(TRIPS.usual(crossed)["steps"], TRIPS.lengths, readers.flows, NOW)
        self.assertEqual([(f["name"], f["days"]) for f in found], [("Selegua", [self.TODAY])])


class PassedOn(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)
        self.web = TestClient(create_app(self.store, "", background=False, trips=TRIPS))

    def test_the_card_of_a_link_invites_and_says_nothing_of_the_road(self):
        with patch.dict(os.environ, {"TRAMO_URL": "https://tramo.example/"}):
            page = self.web.get("/a/pichucalco").text
            self.assertEqual(self.web.get("/api/board").json()["address"], "https://tramo.example")
        self.assertIn('<meta property="og:title" content="De Tuxtla a Pichucalco: míralo antes de salir">', page)
        self.assertIn('content="https://tramo.example/preview.jpg"', page)
        self.assertIn('url=../#pichucalco"', page)
        self.assertNotRegex(page.lower(), "abiert|cerrad|sin avisos")
        self.assertEqual((self.web.head("/a/pichucalco").status_code, self.web.get("/a/luna").status_code), (200, 404))

    def test_the_address_of_who_asks_cannot_write_in_the_page(self):
        self.assertNotIn('"><script', self.web.get("/a/pichucalco", headers={"Host": 'x"><script>'}).text)

    def test_the_page_can_be_kept(self):
        kept = re.search(r"const FILES = \[(.*?)\]", (WEB / "sw.js").read_text(encoding="utf-8"), re.S).group(1)
        files = set(re.findall(r"'([^']+)'", kept)) - {"./"}
        for name in files:
            self.assertEqual(self.web.get("/" + name).status_code, 200, name)
        for name in files - {"map.js"}:  # and nothing that they need is missing, except the live map
            if name.endswith(".js"):
                needed = re.findall(r"(?:from|import\()\s*'\./([^']+)'", (WEB / name).read_text(encoding="utf-8"))
                self.assertLessEqual(set(needed) - {"map.js"}, files, name)
        self.assertEqual(self.web.get("/manifest.webmanifest").headers["Content-Type"].split(";")[0], "application/manifest+json")

    def test_a_trip_says_its_signal_and_its_rivers(self):
        way = self.web.get("/api/trips/pichucalco").json()["ways"][0]
        self.assertEqual((way["rivers"], set(way["signal"])), ([], {"telcel", "altan", "att"}))


if __name__ == "__main__":
    unittest.main()
