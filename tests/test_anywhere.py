"""Trips that do not start in Tuxtla, and both sides of a divided road."""
import unittest

from fastapi.testclient import TestClient

from tests.test_app import NOW, ROAD, TRIPS, FakeTelegram, StoppedClock, draft, forecast
from tramo.bot import Bot
from tramo.notices import board, check, spot
from tramo.readers import Readers
from tramo.server import create_app
from tramo.store import Store


class Pairs(unittest.TestCase):
    def test_a_trip_between_two_places(self):
        way = TRIPS.usual("tapachula--comitan")
        self.assertEqual((way["stops"][0]["name"], way["stops"][-1]["name"]), ("Tapachula", "Comitán"))
        self.assertIn("Motozintla", [s["name"] for s in way["stops"]])
        self.assertEqual(TRIPS.called("tapachula--comitan"), "Tapachula a Comitán")
        self.assertEqual(TRIPS.by_id["tuxtla--palenque"]["id"], "palenque")

    def test_the_ways_back_are_the_ones_there(self):
        for place in TRIPS.all[::9]:
            there, back = (TRIPS.options(trip) for trip in (place["id"], f"{place['id']}--tuxtla"))
            self.assertEqual([w["km"] for w in there], [w["km"] for w in back], place["name"])
            self.assertEqual(there[0]["line"], back[0]["line"][::-1])

    def test_every_place_can_be_a_start(self):
        for start in ("tapachula", "palenque", "jaltenango"):
            self.assertEqual(len(TRIPS.index(start)), len(TRIPS.all))
        self.assertEqual(len(TRIPS.starts), len(TRIPS.all) + 1)

    def test_names_that_are_not_a_trip(self):
        for name in ("tapachula--tapachula", "tuxtla--tuxtla", "luna--comitan", "tapachula--", "--", "a--b--c"):
            self.assertNotIn(name, TRIPS.by_id, name)

    def test_the_short_name_fits_in_a_button(self):
        for trip in ("tapachula--comitan", "pichucalco--tuxtla"):
            self.assertEqual(TRIPS.by_id[TRIPS.short(trip)]["id"], trip)
            self.assertLess(len(f"go:{TRIPS.short(trip)}:202612241530:h"), 64)

    def test_from_what_people_write(self):
        self.assertEqual(TRIPS.trip_in("de Tapachula a Comitán"), "tapachula--comitan")
        self.assertEqual(TRIPS.trip_in("Palenque a Tuxtla"), "palenque--tuxtla")
        self.assertIsNone(TRIPS.trip_in("voy a Palenque"))


class TwoSides(unittest.TestCase):
    COAST = "federal-200-tapanatepec-talisman"

    def test_a_kilometre_that_is_on_both_sides_is_one_place(self):
        section, *_ = TRIPS.cover(self.COAST, 272)[0]
        self.assertTrue(TRIPS.sections[section]["one_way"])
        self.assertGreater(len(TRIPS.place(self.COAST, 272)["sections"]), 1)

    def test_a_closure_is_for_who_goes_and_for_who_comes(self):
        store = Store(":memory:")
        self.addCleanup(store.close)
        store.add_notice(check(draft(section=self.COAST, km_from=272), TRIPS, NOW))
        trips = board(store, TRIPS, NOW, {"tonala--tapachula", "tapachula--tonala"})["trips"]
        self.assertEqual([trips.get(t, {}).get("state") for t in ("tonala--tapachula", "tapachula--tonala")], ["closed", "closed"])


class OnThePage(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)
        self.clock = StoppedClock()
        readers = Readers(self.store, TRIPS, self.clock, lambda url: b"")
        readers.hours = forecast()
        app = create_app(self.store, "", readers=readers, background=False, trips=TRIPS)
        self.web = TestClient(app)

    def test_the_list_from_another_place(self):
        found = self.web.get("/api/places?from=tapachula").json()
        self.assertEqual((found["from"], len(found["places"]), len(found["starts"])), ("tapachula", len(TRIPS.all), len(TRIPS.all) + 1))
        self.assertIn("tapachula--tuxtla", [p["id"] for p in found["places"]])
        self.assertEqual(self.web.get("/api/places").json()["from"], "tuxtla")
        self.assertEqual(self.web.get("/api/places?from=luna").status_code, 404)

    def test_a_trip_says_where_it_starts(self):
        trip = self.web.get("/api/trips/tapachula--comitan").json()
        self.assertEqual((trip["id"], trip["from"]["name"], trip["name"]), ("tapachula--comitan", "Tapachula", "Comitán"))
        self.assertEqual(self.web.get("/api/trips/palenque").json()["from"]["name"], "Tuxtla")
        self.assertIn("De Tapachula a Comitán", self.web.get("/a/tapachula--comitan").text)
        self.assertIn("tapachula--comitan", self.web.get("/api/rain?from=tapachula").json()["places"])


class OnTelegram(unittest.TestCase):
    def setUp(self):
        self.store, self.api, self.clock = Store(":memory:"), FakeTelegram(), StoppedClock()
        self.addCleanup(self.store.close)
        self.bot = Bot(self.store, TRIPS, api=self.api, clock=self.clock)

    def write(self, text, chat=5):
        self.bot.handle({"message": {"chat": {"id": chat, "type": "private"}, "text": text}})

    def press(self, data, chat=5):
        self.bot.handle({"callback_query": {"id": "1", "data": data, "message": {"chat": {"id": chat}, "message_id": 3}}})

    def test_the_closure_reaches_who_follows_a_trip_from_another_place(self):
        self.write("de Pichucalco a Tapilula")
        self.assertIn("Pichucalco a Tapilula", self.api.sent[-1][1])
        self.press(f"trip:{TRIPS.short('pichucalco--tapilula')}")
        self.assertEqual(self.store.trips_of(5), {"pichucalco--tapilula"})
        notice = self.store.add_notice(check(draft(), TRIPS, NOW))
        self.assertIn("pichucalco--tapilula", TRIPS.crossing(TRIPS.both_sides(TRIPS.cover(*spot(notice))), {"pichucalco--tapilula"}))
        self.bot.deliver(notice)
        self.assertIn("Tu viaje: Pichucalco a Tapilula", self.api.sent[-1][1])

    def test_a_departure_from_another_place(self):
        self.write("/salida de Tapachula a Comitán")
        self.assertIn("Comitán", self.api.sent[-1][1])


class NewRoads(unittest.TestCase):
    def test_what_was_read_with_other_roads_is_read_again(self):
        store = Store(":memory:")
        self.addCleanup(store.close)
        article = {"key": "https://alertachiapas.com/1", "outlet": "alerta", "title": "x", "at": NOW, "claims": [{"pieces": [["gone", 0, 1]]}], "marks": []}
        store.keep("roads", NOW, "others")
        store.add_article(article)
        Readers(store, TRIPS, StoppedClock(), lambda url: b"")
        self.assertFalse(store.has_article(article["key"]))
        store.add_article(article)
        Readers(store, TRIPS, StoppedClock(), lambda url: b"")
        self.assertTrue(store.has_article(article["key"]))


if __name__ == "__main__":
    unittest.main()
