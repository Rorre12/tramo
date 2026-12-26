"""From the editor's form to the map and to Telegram."""
import base64
import re
import threading
import unittest
import zlib
from array import array
from datetime import datetime

from fastapi.testclient import TestClient

from tramo import leaving, replay, reports, sources
from tramo.bot import Bot
from tramo.config import CHIAPAS, Clock
from tramo.kilometre import Road, metres_between
from tramo.notices import HOUR, UNCONFIRMED_FOR, Rejected, board, check
from tramo.claims import map_of
from tramo.reach import Net
from tramo.readers import Readers
from tramo.server import create_app
from tramo.sky import Sky, parse_times
from tramo.store import Store
from tramo.telegram import TelegramError
from tramo.trips import Trips, UnknownPlace, both
from tramo.weather import along, by_day, current_front, departures, everywhere, warned, wet_points

TRIPS = Trips()
ROAD = replay.ROAD  # federal highway 195
TOLL_ROAD = "autopista-tuxtla-gutierrez-san-cristobal-de-las-casas"
NOW = datetime(2026, 12, 8, 9, 0, tzinfo=CHIAPAS).timestamp()
FACEBOOK = "https://www.facebook.com/share/p/1E32uzHgjJ/"


def draft(**changes):
    return {"section": ROAD, "km_from": 86.4, "km_to": None, "status": "closed", "source": "pc",
            "text": "Cierre total.", "url": FACEBOOK, "published_at": NOW - HOUR, "hours": 12, **changes}


MIDNIGHT = datetime(2026, 12, 8, tzinfo=CHIAPAS).timestamp()


def forecast(rain=lambda town, hour: 0, hours=48):
    """Hours since midnight. A rain of 90 is a probability of 90 and 9 millimetres."""
    return {town: [{"at": MIDNIGHT + h * HOUR, "rain_chance": rain(town, h), "rain_mm": rain(town, h) / 10, "temp": 20,
                    "sky": "", "wind": 5, "wind_from": 90, "humidity": 80} for h in range(hours)] for town in TRIPS.forecast_codes()}


class StoppedClock:
    def __init__(self, now=NOW):
        self.time = now

    def now(self):
        return self.time


class FakeTelegram:
    def __init__(self, blocked=(), broken=()):
        self.sent, self.calls, self.blocked, self.broken = [], [], blocked, broken

    def send(self, chat, text, **options):
        if chat in self.blocked or chat in self.broken:
            error = TelegramError("no")
            error.code = 403 if chat in self.blocked else 500
            raise error
        self.sent.append((chat, text))

    def call(self, method, **params):
        self.calls.append((method, params))

    def last(self, method):
        return next(params for name, params in reversed(self.calls) if name == method)


class TripData(unittest.TestCase):
    def test_every_municipality_has_a_whole_way(self):
        self.assertEqual(len(TRIPS.all), 159)
        start = TRIPS.usual("pichucalco")["line"][0]
        for place in TRIPS.all:
            for steps in place["routes"]:
                with self.subTest(place["id"]):
                    way = TRIPS.route(place["id"], steps)
                    self.assertEqual(way["line"][0], start)
                    self.assertLess(metres_between(way["line"][-1], (place["lon"], place["lat"])), 2500)
                    ends = [TRIPS._ends(step) for step in steps]
                    self.assertTrue(all(a[1] == b[0] for a, b in zip(ends, ends[1:])))

    def test_towns_are_in_order(self):
        for place in TRIPS.all:
            with self.subTest(place["id"]):
                way = TRIPS.usual(place["id"])
                kms, minutes = [s["km"] for s in way["stops"]], [s["minutes"] for s in way["stops"]]
                self.assertEqual((kms, minutes), (sorted(kms), sorted(minutes)))
                self.assertEqual((way["stops"][0]["name"], way["stops"][-1]["name"]), ("Tuxtla", place["name"]))
                self.assertAlmostEqual(kms[-1], way["km"], delta=.6)
                self.assertEqual(minutes[-1], way["minutes"])

    def test_the_relief_is_the_real_one(self):
        relief = TRIPS.usual("san-cristobal")["relief"]
        self.assertAlmostEqual(relief[0][1], 530, delta=60)     # Tuxtla
        self.assertAlmostEqual(relief[-1][1], 2120, delta=60)   # San Cristóbal

    def test_the_mountains_beside_the_road(self):
        # The way to San Cristóbal leaves the Tzontehuitz range, over 2,500 m, on its left.
        near, middle, far = TRIPS.options("san-cristobal")[0]["mountains"]["bands"]
        self.assertEqual((len(near), len(middle), len(far)), (64, 64, 64))
        self.assertGreater(max(near + middle), 2300)
        self.assertEqual(TRIPS.mountains.top(-60, 10), 0)  # outside of the grid

    def test_every_municipality_is_on_the_map(self):
        areas = {a["id"] for a in TRIPS.municipalities["areas"]}
        self.assertEqual(len(areas), 124)
        self.assertLessEqual({c for c in TRIPS.forecast_codes() if c[:2] == "07"}, areas)

    def test_the_real_case_is_on_the_trip_to_pichucalco(self):
        kms, places = TRIPS.find("pichucalco", "km 86+400")
        self.assertEqual((kms, len(places)), ([86.4], 1))
        self.assertEqual(places[0]["name"], "Federal 195, km 86+400, entre Pichucalco e Ixtacomitán")
        self.assertEqual(TRIPS.crossing(places[0]["sections"]), ["pichucalco"])
        self.assertEqual(TRIPS.find("san-cristobal", "86+400")[1], [])

    def test_beyond_the_town_is_not_part_of_the_trip(self):
        # Highway 195 goes on to Villahermosa, past Pichucalco.
        self.assertEqual(TRIPS.find("pichucalco", "km 60")[1], [])

    def test_a_long_stretch_covers_every_section_in_it(self):
        pieces = TRIPS.cover(ROAD, 100, 150)
        self.assertGreater(len(pieces), 3)
        self.assertLessEqual({"pichucalco", "solosuchiapa", "tapilula"}, set(TRIPS.crossing(s for s, *_ in pieces)))
        self.assertEqual(TRIPS.where(ROAD, 100, 150), "Federal 195, km 100 a km 150")

    def test_the_places_that_are_not_a_seat(self):
        beach = TRIPS.by_id["puerto-arista"]
        self.assertEqual((beach["kind"], beach["forecast"], TRIPS.search("puerto arista")), ("beach", "07097", ["puerto-arista"]))
        self.assertLess(TRIPS.usual("puerto-arista")["km"], 200)
        more = [p for p in TRIPS.all if "kind" in p]
        self.assertEqual([p["number"] for p in more], list(range(200, 200 + len(more))))  # the old buttons of Telegram use them
        self.assertEqual(TRIPS.all[-len(more):], more)
        short = [TRIPS._number(p) for p in TRIPS.starts.values()]
        self.assertEqual(len(set(short)), len(short))
        trip = "tapachula--puerto-arista"
        self.assertEqual((TRIPS.short(trip), TRIPS.by_id[TRIPS.short(trip)]["id"]), ("89--200", trip))
        self.assertEqual(TRIPS.search("agua azul")[0], "cascadas-de-agua-azul")
        world = map_of(TRIPS)  # a road still ends in its towns, and a bulletin still names municipalities
        self.assertEqual((world.main["07097"], world.main["07065"]), ("tonala", "palenque"))

    def test_a_kilometre_that_exists_twice_is_not_guessed(self):
        road = "federal-190-tapanatepec-tuxtla-gutierrez"
        with self.assertRaises(UnknownPlace):
            TRIPS.cover(road, 5)
        self.assertEqual(len(TRIPS.cover(road, 80)), 1)


class OtherWays(unittest.TestCase):
    def closed(self, trip, km):
        return [s for s, *_ in TRIPS.cover(ROAD, km)]

    def test_the_detour_of_8_december(self):
        usual, detour = TRIPS.options("pichucalco", self.closed("pichucalco", 86.4))
        self.assertEqual((detour["kind"], usual["name"], detour["name"]), ("detour", "Por Bochil", "Por la autopista"))
        self.assertTrue(set(self.closed("pichucalco", 86.4)).isdisjoint(s.lstrip("-") for s in detour["steps"]))
        self.assertAlmostEqual(detour["km"], 216, delta=3)

    def test_with_two_closures_it_avoids_both(self):
        first = self.closed("pichucalco", 86.4)
        second = [s.lstrip("-") for s in TRIPS.detour("pichucalco", first)[-3:]]
        third = TRIPS.detour("pichucalco", first + second)
        self.assertTrue(third is None or set(first + second).isdisjoint(s.lstrip("-") for s in third))

    def test_no_way_is_said_not_invented(self):
        last = [s.lstrip("-") for s in TRIPS.by_id["union-juarez"]["routes"][0]]
        self.assertIsNone(TRIPS.detour("union-juarez", last))

    def test_how_much_longer_every_trip_takes(self):
        found = TRIPS.without([TRIPS.by_id["union-juarez"]["routes"][0][0].lstrip("-")])
        self.assertGreater(len(found), 5)
        more = [f["more_minutes"] for f in found if f["more_minutes"] is not None]
        self.assertEqual(more, sorted(more, reverse=True))
        last = TRIPS.without([TRIPS.by_id["union-juarez"]["routes"][0][-1].lstrip("-")])
        self.assertEqual(last, [{"id": "union-juarez", "name": "Unión Juárez", "more_minutes": None}])


def packed(kind, rows):
    return base64.b64encode(zlib.compress(array(kind, [v for column in zip(*rows) for v in column]).tobytes())).decode()


class WhoIsLeftFar(unittest.TestCase):
    """A town (0) and a village (2), with a quick road through 1 and a slow one through 3."""

    NET = Net({"nodes": 4, "links": packed("i", [(0, 1, 1000, 7, 0, 5000), (1, 2, 1000, 7, 5000, 9000),
                                                 (0, 3, 3000, 8, 0, 9000), (3, 2, 1000, -1, 0, 0)]),
               "doors": packed("i", [(2, 100)]), "count": packed("B", [(1,)]), "towns": [[0]]})

    def after(self, *pieces):
        return self.NET.without(self.NET.closed(pieces))

    def test_the_other_road_or_none(self):
        self.assertEqual(self.NET.usual(0), (21, 0))
        self.assertEqual(self.after((7, 6000, 6000)), {0: (41, 0)})
        self.assertEqual(self.after((7, 0, 9000), (8, 100, 200)), {0: None})
        self.assertEqual(self.after((8, 100, 200)), {})  # nobody was using it

    def test_a_street_beside_the_road_counts_as_the_road(self):
        self.assertEqual(self.after((7, 9200, 9200)), {0: (41, 0)})
        self.assertEqual(self.after((7, 9400, 9400)), {})

    def test_the_closure_of_8_december(self):
        far = TRIPS.reach.after(TRIPS.cover(ROAD, 86.4))
        self.assertEqual((far["paved"], far["any"]), ({"people": 12138, "places": 13}, {"people": 0, "places": 0}))
        first = dict(far["towns"][0])
        lon, lat = first.pop("point")
        self.assertTrue(-93.2 < lon < -93 and 17.4 < lat < 17.5)
        self.assertEqual(first, {"name": "Ixtacomitán", "people": 5309, "town": "Pichucalco", "before": 11, "paved": True,
                                 "after": 34, "after_town": "Teapa", "dirt": 22})
        self.assertEqual(len(far["towns"]), 13)
        self.assertIsNone(TRIPS.reach.after(TRIPS.cover(ROAD, 94)))  # there are more roads around Ixtacomitán

    def test_two_closures_leave_far_at_least_the_ones_of_each(self):
        one, two = TRIPS.cover(ROAD, 86.4), TRIPS.cover(ROAD, 150)
        apart = [TRIPS.reach.after(pieces)["paved"]["people"] for pieces in (one, two)]
        self.assertGreater(TRIPS.reach.after(one + two)["paved"]["people"], max(apart))
        self.assertEqual(TRIPS.reach.after(one + two), TRIPS.reach.after(two + one))

    def test_a_town_with_one_road(self):  # Unión Juárez, on the Tacaná volcano
        last = next(s for s in reversed(TRIPS.by_id["union-juarez"]["routes"][0]) if TRIPS.lengths[s.lstrip("-")] > 2000)
        far = TRIPS.reach.after(TRIPS.cover(last.lstrip("-")))
        town = next(t for t in far["towns"] if t["name"] == "Unión Juárez")
        self.assertEqual((town["after"], town["dirt"]), (None, None))
        self.assertIn("Unión Juárez", far["alone"]["names"])
        self.assertGreaterEqual(far["any"]["people"], far["alone"]["people"])

    def test_the_roads_of_the_calculation_are_the_ones_of_the_trips(self):
        self.assertEqual(TRIPS.reach.sections, list(TRIPS.sections))
        for section, start, end, people in TRIPS.reach.weak:
            self.assertTrue(0 <= start < end <= TRIPS.sections[section]["metres"] + 1 and people >= 1000)


class Search(unittest.TestCase):
    def test_as_people_write_it(self):
        for text, place in {"pichucalco": "pichucalco", "San Cris": "san-cristobal", "SCLC": "san-cristobal",
                            "coita": "ocozocoautla", "comitan de dominguez": "comitan", "palenqe": "palenque",
                            "voy a Tonalá": "tonala", "angel albino corzo": "jaltenango",
                            "ocozocuautla": "ocozocoautla", "benemerto": "benemerito-de-las-americas"}.items():
            with self.subTest(text):
                self.assertEqual(TRIPS.search(text)[0], place)

    def test_several_or_none(self):
        self.assertGreater(len(TRIPS.search("san")), 3)
        for text in ("", "  ", "?!", "zzzzzz"):
            self.assertEqual(TRIPS.search(text), [])

    def test_y_becomes_e(self):
        self.assertEqual([both("Bochil", t) for t in ("Ixtapa", "Hidalgo", "Yajalón", "Hierba")],
                         ["Bochil e Ixtapa", "Bochil e Hidalgo", "Bochil y Yajalón", "Bochil y Hierba"])


class Rules(unittest.TestCase):
    def test_accepts_an_official_post(self):
        notice = check(draft(), TRIPS, NOW)
        self.assertEqual(notice["expires_at"], NOW + 11 * HOUR)

    def test_what_cannot_be_published(self):
        for why, changes in {
            "no link": {"url": ""},
            "not https": {"url": "http://www.facebook.com/x"},
            "script": {"url": "javascript:alert(1)"},
            "another site": {"url": "https://noticias.example/km86"},
            "lookalike site": {"url": "https://facebook.com.example.net/p"},
            "broken link": {"url": "https://[bad"},
            "unknown source": {"source": "un vecino"},
            "no text": {"text": "  "},
            "from the future": {"published_at": NOW + HOUR},
            "already expired": {"published_at": NOW - 13 * HOUR},
            "km outside the road": {"km_from": 900},
            "km without posts": {"section": "mex-195-soyalo-soyalo"},
            "a whole road without km": {"km_from": None},
            "unknown section": {"section": "luna"},
            "unknown status": {"status": "quizá"},
        }.items():
            with self.subTest(why), self.assertRaises(Rejected):
                check(draft(**changes), TRIPS, NOW)


class Board(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)

    def state(self, now=NOW, trip="pichucalco"):
        return board(self.store, TRIPS, now)["trips"].get(trip, {"state": "none"})["state"]

    def add(self, event=None, now=NOW, **changes):
        return self.store.add_notice(check(draft(**changes), TRIPS, now), event)

    def test_silence_is_never_open(self):
        self.assertEqual(self.state(), "none")

    def test_an_expired_closure_is_unconfirmed_not_open(self):
        self.add()
        self.assertEqual(self.state(), "closed")
        self.assertEqual(self.state(NOW + 12 * HOUR), "unconfirmed")
        self.assertEqual(self.state(NOW + 12 * HOUR + UNCONFIRMED_FOR), "none")

    def test_an_update_replaces_the_state_and_keeps_the_history(self):
        first = self.add()
        self.add(first["event"], NOW + 12 * HOUR, status="one_lane", km_from=87, published_at=NOW + 11 * HOUR)
        event, = board(self.store, TRIPS, NOW + 12 * HOUR)["events"]
        self.assertEqual((event["state"], [n["status"] for n in event["history"]]), ("one_lane", ["closed"]))

    def test_the_worst_event_wins_and_reopening_one_does_not_hide_another(self):
        first = self.add()
        self.add(status="caution", km_from=100)
        self.assertEqual(self.state(), "closed")
        self.add(first["event"], status="open", published_at=NOW)
        self.assertEqual(self.state(), "caution")

    def test_a_shared_section_affects_both_trips(self):
        self.add(section=TOLL_ROAD, km_from=20)
        self.assertEqual([self.state(trip=t) for t in ("san-cristobal", "palenque", "cintalapa")],
                         ["closed", "closed", "none"])

    def test_a_closure_comes_with_the_other_way(self):
        self.add()
        shown = board(self.store, TRIPS, NOW)
        self.assertEqual(shown["trips"]["pichucalco"]["detour"]["name"], "Por la autopista")
        self.add(status="caution", section="autopista-las-choapas-ocozocoautla", km_from=150)
        self.assertEqual(board(self.store, TRIPS, NOW)["trips"]["pichucalco"]["detour"]["state"], "caution")

    def test_an_expired_closure_is_still_avoided(self):
        self.add()
        self.assertIsNotNone(board(self.store, TRIPS, NOW + 13 * HOUR)["trips"]["pichucalco"]["detour"])

    def test_a_withdrawn_update_brings_back_the_previous_state(self):
        first = self.add()
        second = self.add(first["event"], status="open", published_at=NOW)
        self.store.withdraw(second["id"], NOW)
        self.assertEqual(self.state(), "closed")


class Telegram(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)

    def bot(self, **options):
        return Bot(self.store, TRIPS, api=FakeTelegram(**options), clock=StoppedClock())

    def press(self, bot, chat, trip, kind="trip"):
        bot.handle({"callback_query": {"id": "1", "data": f"{kind}:{trip}",
                                       "message": {"message_id": 5, "chat": {"id": chat}}}})

    def write(self, bot, chat, text):
        bot.handle({"message": {"chat": {"id": chat}, "text": text}})

    def test_only_the_followers_of_the_trip_get_it_and_only_once(self):
        bot = self.bot()
        self.press(bot, 1, "pichucalco")
        self.press(bot, 2, "cintalapa")
        notice = self.store.add_notice(check(draft(), TRIPS, NOW))
        bot.deliver(notice)
        bot.deliver(notice)
        (chat, text), = bot.api.sent
        self.assertEqual(chat, 1)
        for part in ("Cierre total", "km 86+400", "Tuxtla a Pichucalco", "Protección Civil Chiapas",
                     "8 dic, 8:00 a.m.", FACEBOOK, "según INEGI: por la autopista", "No sabemos cómo está hoy"):
            self.assertIn(part, text)

    def test_leaving_deletes_everything(self):
        bot = self.bot()
        self.press(bot, 1, "pichucalco")
        self.write(bot, 1, "/baja")
        self.assertEqual(self.store.trips_of(1), set())
        bot.api.sent.clear()
        bot.deliver(self.store.add_notice(check(draft(), TRIPS, NOW)))
        self.assertEqual(bot.api.sent, [])

    def test_pressing_twice_unsubscribes(self):
        bot = self.bot()
        self.press(bot, 1, "pichucalco")
        self.press(bot, 1, "pichucalco")
        self.assertEqual(self.store.trips_of(1), set())

    def test_one_failure_does_not_stop_the_others(self):
        bot = self.bot(blocked=(1,), broken=(2,))
        for chat in (1, 2, 3):
            self.press(bot, chat, "pichucalco")
        notice = self.store.add_notice(check(draft(), TRIPS, NOW))
        bot.deliver(notice)
        self.assertEqual([chat for chat, _ in bot.api.sent], [3])
        self.assertEqual(self.store.trips_of(1), set())  # blocked the bot
        self.assertEqual(self.store.delivery_counts()[notice["id"]], {"failed": 1, "sent": 1})

    def test_a_withdrawn_notice_is_corrected_where_it_arrived(self):
        bot = self.bot()
        self.press(bot, 1, "pichucalco")
        notice = self.store.add_notice(check(draft(), TRIPS, NOW))
        bot.deliver(notice)
        self.press(bot, 2, "cintalapa")
        bot.deliver_correction(notice)
        self.assertEqual([chat for chat, _ in bot.api.sent], [1, 1])
        self.assertIn("no significa que la carretera esté abierta", bot.api.sent[-1][1])

    def test_following_a_trip_during_a_closure_tells_it_at_once(self):
        bot = self.bot()
        notice = self.store.add_notice(check(draft(), TRIPS, NOW))
        self.press(bot, 1, "pichucalco")
        self.press(bot, 2, "cintalapa")
        self.assertEqual([chat for chat, _ in bot.api.sent], [1])
        bot.deliver(notice)
        self.assertEqual(len(bot.api.sent), 1)

    def test_state_of_my_trips(self):
        bot = self.bot()
        self.write(bot, 1, "/estado")
        self.assertIn("Todavía no sigues", bot.api.sent[-1][1])
        self.press(bot, 1, "pichucalco")
        self.press(bot, 1, "cintalapa")
        self.store.add_notice(check(draft(), TRIPS, NOW))
        self.write(bot, 1, "/estado")
        text = bot.api.sent[-1][1]
        for part in ("Cierre total: Federal 195", "Tuxtla a Pichucalco", FACEBOOK, "Otro camino a Pichucalco",
                     "Sin avisos: Cintalapa", "no quiere decir que esté abierta"):
            self.assertIn(part, text)
        self.assertNotIn("Villaflores", text)

    def test_writing_a_place_shows_its_trip(self):
        bot = self.bot()
        for text, expected in {"Palenque": "Tuxtla a Palenque", "sancris": "Tuxtla a San Cristóbal", "san": "¿A cuál?",
                               "Mordor": "No encontré ese destino", "/start palenque": "Tuxtla a Palenque",
                               "/start luna": "Hola, soy Tramo", "/ayuda": "Escríbeme a dónde vas"}.items():
            with self.subTest(text):
                self.write(bot, 1, text)
                self.assertIn(expected, bot.api.sent[-1][1])

    def test_regions_lead_to_every_place(self):
        bot, found = self.bot(), set()
        for i in range(len(bot.regions)):
            self.press(bot, 1, i, "area")
            keys = bot.api.last("editMessageText")["reply_markup"]["inline_keyboard"]
            found |= {b["callback_data"][4:] for row in keys for b in row if b["callback_data"].startswith("see:")}
        self.assertEqual(found, set(TRIPS.by_id))
        for data in ("rep:" + max(TRIPS.by_id, key=len) + ":one_lane:99",):
            self.assertLessEqual(len(data), 64)  # Telegram's limit

    def test_a_report_takes_three_taps_and_is_not_official(self):
        bot = self.bot()
        self.press(bot, 9, "pichucalco")  # a follower, who must not be alerted
        self.write(bot, 1, "/reportar")
        for data in ("pichucalco", "pichucalco:closed", "pichucalco:closed:4"):
            self.press(bot, 1, data, "rep")
        shown = board(self.store, TRIPS, NOW)
        group, = shown["reports"]
        self.assertEqual((group["text"], group["near"], group["people"]), ("Está cerrado", "Bochil", 1))
        self.assertEqual(shown["trips"], {})
        self.assertEqual([chat for chat, _ in bot.api.sent if chat == 9], [])
        self.assertNotIn("chat", group)

    def test_reports_are_limited_grouped_and_expire(self):
        bot = self.bot()
        for chat in (1, 1, 2):
            self.press(bot, chat, "pichucalco:closed:4", "rep")
        self.assertEqual([g["people"] for g in reports.on_screen(self.store, TRIPS, NOW)], [2])
        self.assertIn("Espera 10 minutos", [p["text"] for m, p in bot.api.calls if m == "answerCallbackQuery"][1])
        bot.clock.time += reports.WAIT
        self.press(bot, 1, "pichucalco:clear:4", "rep")
        shown = reports.on_screen(self.store, TRIPS, bot.clock.now())
        self.assertEqual([(g["kind"], g["people"]) for g in shown], [("clear", 1), ("closed", 1)])  # they changed their mind
        self.assertEqual(reports.on_screen(self.store, TRIPS, NOW + 2 * reports.LIFE), [])

    def test_leaving_deletes_my_reports(self):
        bot = self.bot()
        self.press(bot, 1, "pichucalco:closed:4", "rep")
        self.write(bot, 1, "/baja")
        self.assertEqual(reports.on_screen(self.store, TRIPS, NOW), [])

    def test_invented_buttons_do_nothing_but_are_answered(self):
        bot = self.bot()
        for data in ("luna", "pichucalco:luna", "pichucalco:closed:99", "pichucalco:closed:-1", "pichucalco:closed:x"):
            with self.subTest(data):
                bot.api.calls.clear()
                self.press(bot, 1, data, "rep")
                self.assertEqual(reports.on_screen(self.store, TRIPS, NOW), [])
                self.assertEqual(bot.api.calls[-1][0], "answerCallbackQuery")

    def test_odd_messages_are_ignored(self):
        bot = self.bot()
        for update in ({}, {"message": {"chat": {"id": 1}}}, {"message": {"chat": {"id": 1}, "text": "  "}},
                       {"callback_query": {"id": "1"}}, {"callback_query": {"id": "1", "data": "trip:luna"}}):
            with self.subTest(update):
                bot.handle(update)


class BeforeLeaving(unittest.TestCase):
    """The message at the hour that each person chose. It is 8 December, 9:00 a.m."""
    SIX = MIDNIGHT + 30 * HOUR  # tomorrow
    AT = "202612090600"
    SMN = "https://smn.conagua.gob.mx/aviso"

    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)
        self.bot = Bot(self.store, TRIPS, api=FakeTelegram(), clock=StoppedClock())
        self.known = {"hours": {}, "front": None, "sources": None}
        self.bot.outlook = lambda: self.known

    def press(self, data, chat=1):
        self.bot.handle({"callback_query": {"id": "1", "data": data, "message": {"message_id": 5, "chat": {"id": chat}}}})
        return self.bot.api.last("editMessageText")["text"]

    def write(self, text, chat=1):
        self.bot.handle({"message": {"chat": {"id": chat}, "text": text}})
        return self.bot.api.sent[-1][1]

    def buttons(self):
        return [b["callback_data"] for row in self.bot.api.last("editMessageText")["reply_markup"]["inline_keyboard"] for b in row]

    def at(self, moment):
        """What goes out when the clock says so."""
        self.bot.clock.time, before = moment, len(self.bot.api.sent)
        self.bot.write_before_leaving()
        return self.bot.api.sent[before:]

    def test_from_the_link_of_the_page_to_the_message(self):
        self.assertIn("Sales a Pichucalco mañana, a las 6:00 a.m. ¿Cuándo te escribo?", self.write(f"/start pichucalco_{self.AT}"))
        told = self.press(f"go:pichucalco:{self.AT}:n")
        self.assertIn("Te escribo hoy, a las 8:00 p.m.", told)
        self.assertIn("no lo tomes como buena señal", told)
        self.assertEqual(self.at(NOW + HOUR), [])
        (chat, text), = self.at(MIDNIGHT + 20 * HOUR)
        self.assertEqual(chat, 1)
        for part in ("Sales a Pichucalco mañana, a las 6:00 a.m., y llegas como a las 9:17 a.m.: por Bochil",
                     "Eso no quiere decir que esté abierto", "No pude leer el pronóstico", "confirma con Protección Civil"):
            self.assertIn(part, text)
        self.assertEqual(self.at(MIDNIGHT + 21 * HOUR), [])  # only once

    def test_from_the_bot_day_hour_and_when(self):
        self.assertIn("¿Qué día sales a Pichucalco?", self.press("go:pichucalco"))
        self.assertEqual(self.buttons(), ["go:pichucalco:20261208", "go:pichucalco:20261209", "go:pichucalco:20261210"])
        self.assertIn("¿A qué hora sales a Pichucalco hoy?", self.press("go:pichucalco:20261208"))
        self.assertEqual(self.buttons()[0], "go:pichucalco:202612081000")  # it is nine
        self.press("go:pichucalco:202612081000")
        self.press("go:pichucalco:202612081100")
        self.assertEqual(self.buttons(), ["go:pichucalco:202612081100:h", "go:pichucalco"])  # the evening before has passed
        self.assertIn("Te escribo hoy, a las 10:00 a.m.", self.press("go:pichucalco:202612081100:h"))

    def test_what_the_message_tells(self):
        self.store.add_notice(check(draft(hours=48), TRIPS, NOW))
        self.store.add_departure(1, "pichucalco", self.SIX, self.SIX + 4 * HOUR, NOW)
        self.known = {"hours": forecast(lambda town, hour: 60 if hour == 33 else 0), "sources": None,  # rain only at nine in the morning
                      "front": {"url": self.SMN, "mentions": [{"day": "2026-12-09", "warning": "lluvias intensas en Chiapas (norte)"}]}}
        (_, text), = self.at(NOW)
        for part in ("Sales a Pichucalco mañana, a las 6:00 a.m.\n\nCierre total: Federal 195, km 86+400", FACEBOOK,
                     "Otro camino que evita ese punto, según INEGI: por la autopista", "Llegas como a las 9:03 a.m. No sabemos cómo está hoy",
                     f"El SMN avisa para mañana: lluvias intensas en Chiapas (norte). {self.SMN}", "lluvia moderada en", "6.0 mm"):
            self.assertIn(part, text)
        self.assertNotIn("menos lluvia", text)  # with a warning of the SMN no hour is recommended

    def test_the_hills_and_the_hour_with_less_rain(self):
        self.known["hours"] = forecast(lambda town, hour: 60 if hour > 31 else 0)
        text = "\n".join(leaving.brief(TRIPS, "pichucalco", self.SIX, NOW, [], self.known))
        self.assertRegex(text, r"Esa lluvia te toca en zonas de derrumbe .*cerca de .*\(\d+:\d\d a\.m\.\)")
        self.assertNotIn("menos lluvia", text)  # leaving earlier is by night, and that is not suggested
        self.known["hours"] = forecast(lambda town, hour: 60 if 30 <= hour < 36 else 0)
        text = "\n".join(leaving.brief(TRIPS, "pichucalco", self.SIX, NOW, [], self.known))
        self.assertIn("la salida con menos lluvia pronosticada es a las 12:00 p.m.", text)

    def test_a_source_that_cannot_be_read_is_told(self):
        self.known["sources"] = {"bulletins": {"late": True, "read_at": None}, "forecast": {"late": False, "read_at": NOW - HOUR}}
        self.known["hours"] = forecast()
        text = "\n".join(leaving.brief(TRIPS, "pichucalco", self.SIX, NOW, [], self.known))
        self.assertIn("No he podido leer a Protección Civil: puede haber un cierre que no conozco.", text)
        self.assertIn("no marca lluvia en tu camino.\nPronóstico del SMN leído hoy, a las 8:00 a.m.", text)

    def test_a_message_that_cannot_be_prepared_says_so(self):
        self.press(f"go:pichucalco:{self.AT}:h")
        self.known["hours"] = {"pichucalco": "odd"}
        self.bot.outlook = lambda: {}["sources"]
        with self.assertLogs("tramo.bot", "ERROR"):
            (_, text), = self.at(self.SIX - HOUR)
        self.assertIn("No pude preparar el mensaje", text)

    def test_every_trip_has_its_message_and_what_is_long_goes_in_parts(self):
        self.known["hours"] = forecast(lambda town, hour: 60)
        store = self.store
        for trip in TRIPS.by_id:
            store.toggle(1, trip)
            store.add_departure(1, trip, self.SIX, self.SIX + 9 * HOUR, NOW)
        told = [text for _, text in self.at(NOW)]
        self.assertEqual(len(told), len(TRIPS.by_id))
        for text in told:
            self.assertRegex(text, r"^Sales a .+ mañana, a las 6:00 a\.m\., y llegas como a las? \d+:\d\d [ap]\.m\.: ")
            self.assertIn("lluvia moderada en", text)
        before = len(self.bot.api.sent)
        shared = max(TRIPS._users, key=lambda s: len(TRIPS._users[s]))  # the stretch that most trips take
        self.bot.deliver(store.add_notice(check(draft(section=shared, km_from=None), TRIPS, NOW)))
        pieces = [text for _, text in self.bot.api.sent[before:]]
        self.assertGreater(len(pieces), 1)
        self.assertLessEqual(max(map(len, pieces)), 4096)  # Telegram's limit
        for trip in TRIPS._users[shared]:
            self.assertRegex(" ".join(pieces), rf"[Oo]tro camino a {TRIPS.by_id[trip]['name']}\b")

    def test_who_leaves_now_is_told_now(self):
        text = self.write("/start pichucalco_202612080930")
        self.assertIn("Sales a Pichucalco hoy, a las 9:30 a.m., y llegas", text)
        self.assertEqual(self.at(NOW + HOUR), [])
        self.bot.deliver(self.store.add_notice(check(draft(), TRIPS, NOW)))
        self.assertIn("Cierre total", self.bot.api.sent[-1][1])

    def test_a_new_notice_reaches_who_is_on_the_way_and_nobody_after(self):
        self.press(f"go:pichucalco:{self.AT}:h")
        self.press(f"go:cintalapa:{self.AT}:h", chat=2)
        self.at(self.SIX - HOUR)
        self.bot.clock.time, before = self.SIX + HOUR, len(self.bot.api.sent)
        self.bot.deliver(self.store.add_notice(check(draft(hours=48), TRIPS, NOW)))
        (chat, text), = self.bot.api.sent[before:]
        self.assertEqual((chat, "Tu viaje: Tuxtla a Pichucalco" in text), (1, True))
        self.at(self.SIX + 6 * HOUR)
        self.assertEqual(self.store.departures_of(1, 0), [])  # they arrived: nothing is kept
        self.bot.deliver(self.store.add_notice(check(draft(hours=48, status="open"), TRIPS, NOW)))
        self.assertEqual(len(self.bot.api.sent), before + 1)

    def test_who_asks_during_a_closure_hears_about_it_now_and_also_its_correction(self):
        notice = self.store.add_notice(check(draft(hours=48), TRIPS, NOW))
        for chat, at in ((1, f"{self.AT}:h"), (2, "202612080930")):  # one leaves tomorrow and the other one now
            self.press(f"go:pichucalco:{at}", chat=chat)
        (chat, text), = self.bot.api.sent
        self.assertEqual((chat, "Cierre total: Federal 195" in text, "Tu viaje: Tuxtla a Pichucalco" in text), (1, True, True))
        self.assertIn("Cierre total: Federal 195", self.bot.api.last("editMessageText")["text"])
        self.bot.deliver(notice)
        self.assertEqual(len(self.bot.api.sent), 1)  # nobody gets it twice
        self.bot.deliver_correction(notice)
        self.assertEqual(sorted(chat for chat, _ in self.bot.api.sent[1:]), [1, 2])

    def test_a_server_that_was_off_says_so(self):
        for chat, until in ((1, self.SIX + 4 * HOUR), (2, self.SIX + HOUR)):
            self.store.add_departure(chat, "pichucalco", self.SIX, until, self.SIX - HOUR)
        late, missed = self.at(self.SIX + 2 * HOUR)
        self.assertIn("Te escribo tarde", late[1])
        self.assertIn("No pude escribirte antes de tu salida a Pichucalco", missed[1])

    def test_a_failure_is_tried_again_and_who_blocked_the_bot_is_forgotten(self):
        for chat in (1, 2):
            self.press(f"go:pichucalco:{self.AT}:h", chat=chat)
        self.bot.api.broken, self.bot.api.blocked = (1,), (2,)
        with self.assertLogs("tramo.bot", "WARNING"):
            self.assertEqual(self.at(self.SIX - HOUR), [])
        self.bot.api.broken = self.bot.api.blocked = ()
        self.assertEqual([chat for chat, _ in self.at(self.SIX - HOUR + 30)], [1])

    def test_a_notice_that_did_not_arrive_is_sent_again_while_it_is_the_news(self):
        self.store.toggle(1, "pichucalco")
        self.bot.api.broken = (1,)
        with self.assertLogs("tramo.bot", "WARNING"):
            self.bot.deliver(self.store.add_notice(check(draft(), TRIPS, NOW)))
            self.bot.deliver_again()
        self.bot.api.broken = ()
        self.bot.deliver_again()
        self.bot.deliver_again()
        self.assertEqual(len(self.bot.api.sent), 1)
        self.bot.api.broken = (1,)
        first = self.store.events()[0][0]
        with self.assertLogs("tramo.bot", "WARNING"):
            self.bot.deliver(self.store.add_notice(check(draft(status="one_lane", published_at=NOW - 60), TRIPS, NOW), first["event"]))
        self.bot.api.broken = ()
        self.store.add_notice(check(draft(status="open", published_at=NOW), TRIPS, NOW), first["event"])
        self.bot.deliver_again()  # it is no longer the news
        self.assertEqual(len(self.bot.api.sent), 1)

    def test_changing_the_hour_replaces_it_and_there_is_a_limit(self):
        for at in (self.AT, "202612090800"):
            told = self.press(f"go:pichucalco:{at}:h")
        self.assertIn("Cambié la salida que tenías mañana, a las 6:00 a.m.", told)
        self.assertNotIn("Cambié", self.press("go:pichucalco:202612090800:n"))  # the same departure, told earlier
        self.assertEqual([d["leave_at"] for d in self.store.departures_of(1, NOW)], [self.SIX + 2 * HOUR])
        self.assertIn("Cambié la salida que tenías mañana, a las 8:00 a.m.", self.press("go:pichucalco:202612080930"))
        self.press("go:pichucalco:202612090800:n")
        for trip in ("palenque", "cintalapa", "tonala", "comitan"):
            self.press(f"go:{trip}:{self.AT}:h")
        self.assertIn("Ya tienes 5 salidas", self.press(f"go:tapachula:{self.AT}:h"))
        self.assertIn("Listo", self.press("go:pichucalco:202612090700:h"))  # but one of them can change
        self.assertEqual(len(self.store.departures_of(1, NOW)), 5)

    def test_not_going_any_more_and_leaving_the_bot(self):
        self.press(f"go:pichucalco:{self.AT}:h")
        self.assertIn("Sales a Pichucalco mañana, a las 6:00 a.m. Te escribo mañana, a las 5:00 a.m.", self.write("/estado"))
        self.assertIn("Todavía no sigues", self.press(f"no:pichucalco:{self.AT}"))
        self.press(f"go:pichucalco:{self.AT}:h")
        self.write("/baja")
        self.assertEqual(self.at(self.SIX), [])

    def test_the_warning_of_the_weather_service_is_in_every_answer(self):
        self.known["front"] = {"url": self.SMN, "mentions": [{"day": "2026-12-09", "warning": "lluvias intensas en Chiapas"},
                                                             {"day": "2026-12-10", "warning": None}]}
        text = self.write("Pichucalco")
        self.assertEqual(text.count("El SMN avisa"), 1)
        self.assertIn("El SMN avisa para mañana: lluvias intensas en Chiapas.", text)

    def test_invented_or_old_hours_do_nothing(self):
        for at in ("", "x", "2026", "20261301", "202613450600", "202612080800", "202701090600", "２０２６１２０９０６００"):
            for data in (f"go:pichucalco:{at}", f"go:pichucalco:{at}:h", f"go:pichucalco:{at}:luna", f"no:pichucalco:{at}"):
                with self.subTest(data):
                    self.press(data)
                    self.assertEqual(self.store.departures_of(1, 0), [])

    def test_the_longest_name_fits_in_a_button_and_in_a_link(self):
        trip = max(TRIPS.by_id, key=len)
        self.assertLessEqual(len(f"go:{trip}:{self.AT}:n".encode()), 64)
        self.assertTrue(all(re.fullmatch(r"[A-Za-z0-9_-]{1,64}", f"{t}_{self.AT}") and "_" not in t for t in TRIPS.by_id))


class Reading(unittest.TestCase):
    PAGES = {
        sources.BULLETINS: '<a href="https://example.test/boletines/2026/040" class="prensa-title" title="Lluvias">',
        "https://example.test/boletines/2026/040":
            '<h4>Comunicado # 040 | 2026-12-08</h4><p>Lluvias</p><div class="text-body-secondary">'
            "Hay deslizamientos en el tramo Pichucalco–Ixtacomitán, km 86+400.</div>",
    }

    def test_a_bulletin_waits_for_the_editor_and_is_not_repeated(self):
        store = Store(":memory:")
        self.addCleanup(store.close)
        readers = Readers(store, TRIPS, Clock(), lambda url: self.PAGES[url].encode())
        readers.check("bulletins")
        readers.check("bulletins")
        found, = store.open_drafts()
        self.assertEqual({k: found["suggestion"][k] for k in ("section", "km_from", "km_to")}, {"section": ROAD, "km_from": 86.4, "km_to": None})
        self.assertEqual(store.events(), [])
        store.close_draft(found["id"])
        readers.check("bulletins")
        self.assertEqual(store.open_drafts(), [])

    def test_a_failing_source_says_so(self):
        store = Store(":memory:")
        self.addCleanup(store.close)
        readers = Readers(store, TRIPS, Clock(), lambda url: b"<html>mantenimiento</html>")
        with self.assertLogs("tramo.readers", "WARNING"):
            readers.check()
        self.assertTrue(all(s["error"] and s["late"] for s in readers.state().values()))

    def silent(self, tried, clock):
        def fetch(url):
            tried.append((url, clock.time - NOW))
            raise OSError("no network")
        return fetch

    def test_a_restart_begins_with_what_was_read_and_its_true_time(self):
        store, clock, tried = Store(":memory:"), StoppedClock(), []
        self.addCleanup(store.close)
        hours = {code: [{"at": NOW, "rain_mm": 1.5, "sky": "Nublado"}] for code in TRIPS.forecast_codes()}
        store.keep("forecast", NOW - HOUR, hours)
        readers = Readers(store, TRIPS, clock, self.silent(tried, clock))
        self.assertEqual(readers.hours, hours)
        self.assertEqual(readers.state()["forecast"], {"name": "Pronóstico por hora del SMN", "read_at": NOW - HOUR,
                                                       "error": None, "late": False})
        with self.assertLogs("tramo.readers", "WARNING"):
            readers.check()
            self.assertNotIn(sources.HOURS, [url for url, _ in tried])
            clock.time += 2 * HOUR  # three hours after it was read
            readers.check()
        self.assertIn(sources.HOURS, [url for url, _ in tried])
        self.assertEqual((readers.hours, readers.state()["forecast"]["read_at"]), (hours, NOW - HOUR))  # it fails, and nothing is lost
        self.assertEqual(Readers(store, TRIPS, StoppedClock(NOW + 24 * HOUR), None).hours, {})  # too old to begin with it

    def test_a_silent_source_is_asked_less_and_less(self):
        store, clock, tried = Store(":memory:"), StoppedClock(), []
        self.addCleanup(store.close)
        readers = Readers(store, TRIPS, clock, self.silent(tried, clock))
        with self.assertLogs("tramo.readers", "WARNING"):
            for minute in range(100):
                clock.time = NOW + minute * 60
                readers.check()
        self.assertEqual([at / 60 for url, at in tried if url == sources.BULLETINS], [0, 5, 15, 30, 45, 60, 75, 90])
        told = readers.health()["bulletins"]
        self.assertEqual((told["late"], told["readings"], told["failed"], told["seconds"]), (True, 8, 8, None))


class PointsOfTheMap(unittest.TestCase):
    def test_the_nearest_point_of_a_line(self):
        road = Road([[-93, 17], [-93, 17.1], [-92.9, 17.1]], 21750)
        metre, away = road.nearest(-93.001, 17.05)
        self.assertAlmostEqual(metre, road.metres * .05 / (.1 + .1 * .9558), delta=20)
        self.assertAlmostEqual(away, 106, delta=2)
        self.assertEqual(road.nearest(-93, 16.9)[0], 0)

    def test_the_road_under_the_finger(self):
        point = TRIPS.place(ROAD, 86.4)["point"]
        section, metre = TRIPS.nearest(*point)
        self.assertEqual(TRIPS.at(section, metre)["where"], TRIPS.where(ROAD, 86.4))
        self.assertIsNone(TRIPS.nearest(-91, 16.9))  # the jungle


class Weather(unittest.TestCase):
    TRIP = TRIPS.usual("pichucalco")
    HERE = "07068"  # Pichucalco
    MIDNIGHT, forecast = MIDNIGHT, staticmethod(forecast)

    def test_the_hour_that_counts_is_when_each_town_is_reached(self):
        options = departures(self.TRIP, self.forecast(lambda t, h: 90 if (t, h) == (self.HERE, 12) else 0),
                             self.MIDNIGHT)
        wet = [(o["at"] - self.MIDNIGHT) / HOUR for o in options if o["rain_chance"] == 90]
        self.assertEqual(wet, [9])  # 9:00 + 3 h 17 min = 12:17; at 8:00 it is 11:17
        self.assertEqual(next(o for o in options if o["rain_chance"] == 90)["worst"], "Pichucalco")

    def test_the_suggestion_is_by_daylight(self):
        # Dry until 4 a.m., the least rain of the day from noon to 5 p.m.
        rain = self.forecast(lambda t, h: 0 if h % 24 < 4 else 30 if 12 <= h % 24 < 17 else 80)
        day = by_day(departures(self.TRIP, rain, self.MIDNIGHT))[0]
        self.assertEqual((day["date"], day["most"]), ("2026-12-08", 8))
        self.assertEqual((day["best"]["at"] - self.MIDNIGHT) / HOUR, 12)

    def test_millimetres_count_even_with_a_probability_of_zero(self):
        # The SMN published 2.8 mm in an hour with 0 % on 22 December 2026
        forecast = self.forecast()
        forecast[self.HERE][12]["rain_mm"] = 2.8
        wet = [o for o in departures(self.TRIP, forecast, self.MIDNIGHT) if o["worst"]]
        self.assertEqual([(o["worst"], o["rain_mm"], o["rain_chance"]) for o in wet], [("Pichucalco", 2.8, 0)])

    def test_no_best_hour_when_they_are_all_the_same(self):
        for chance in (0, 60):
            options = departures(self.TRIP, self.forecast(lambda t, h: chance), self.MIDNIGHT)
            self.assertIsNone(by_day(options)[0]["best"])
        self.assertIsNone(departures(self.TRIP, self.forecast(), self.MIDNIGHT)[0]["worst"])
        self.assertEqual(by_day([]), [])

    def test_no_forecast_no_departures(self):
        self.assertEqual(departures(self.TRIP, {}, NOW), [])
        self.assertEqual(departures(self.TRIP, self.forecast(hours=5), self.MIDNIGHT + 4 * HOUR), [])

    def test_the_page_gets_one_value_per_hour_even_without_forecast(self):
        shown = along(self.TRIP, self.forecast(lambda t, h: h, hours=30), self.MIDNIGHT + 600)
        self.assertEqual(len(shown["stops"]), len(self.TRIP["stops"]))
        self.assertEqual(shown["stops"][0]["rain_chance"][:3] + shown["stops"][0]["rain_chance"][30:32], [0, 1, 2, None, None])

    def test_rain_over_the_hills_that_fall_at_the_hour_you_pass(self):
        way = TRIPS.usual("palenque")
        self.assertGreater(len(way["slides"]), 20)
        code = way["slides"][-1]["forecast"]
        hour = int((way["slides"][-1]["minutes"] * 60 + 8 * HOUR) // HOUR)  # leaving at 8
        wet = self.forecast(lambda t, h: 120 if (t, h) == (code, hour) else 20)
        found = wet_points(way, wet, self.MIDNIGHT + 8 * HOUR)
        self.assertIn(("slides", 12), {(f["kind"], f["rain_mm"]) for f in found})
        self.assertLessEqual(sum(f["points"] for f in found if f["kind"] == "slides"), len(way["slides"]))
        self.assertEqual(wet_points(way, wet, self.MIDNIGHT + 20 * HOUR), [])  # 2 mm are not enough
        self.assertEqual(wet_points(way, {}, self.MIDNIGHT), [])
        shown = along(way, wet, self.MIDNIGHT)["risky"]
        self.assertEqual(shown[code][hour], 12)
        self.assertTrue({p["forecast"] for kind in ("slides", "floods") for p in way[kind]} == set(shown) <= TRIPS.forecast_codes())

    def test_the_rain_of_the_whole_state(self):
        rain = everywhere(TRIPS, self.forecast(lambda t, h: 90 if (t, h) == (self.HERE, 12) else 0), self.MIDNIGHT)
        self.assertEqual(rain["places"]["pichucalco"]["rain_chance"][8:11], [0, 90, 0])
        self.assertEqual(rain["places"]["san-cristobal"]["rain_chance"][:3], [0, 0, 0])
        self.assertEqual(rain["municipalities"][self.HERE]["rain_chance"][11:14], [0, 90, 0])
        self.assertEqual(len(rain["places"]), 159)

    def test_the_front_notice_is_shown_while_it_is_recent(self):
        front = replay.front(NOW)
        self.assertEqual(front["number"], "196")
        self.assertEqual(replay.front(NOW + 12 * HOUR)["number"], "197")
        self.assertTrue(current_front(front, NOW))
        self.assertIsNone(current_front(front, NOW + 48 * HOUR))
        self.assertIsNone(current_front({**front, "mentions": []}, NOW))
        self.assertIsNone(current_front(None, NOW))


    def test_the_strong_rain_of_the_notice_is_told_with_its_own_words(self):
        for text, told in (
            ("El frente frío núm. 14 ocasionará lluvias puntuales torrenciales en zonas de Chiapas (norte) y Tabasco (sur).",
             "lluvias puntuales torrenciales en Chiapas (norte)"),
            ("Se prevén lluvias muy fuertes en zonas de Chiapas y Quintana Roo.", "lluvias muy fuertes en Chiapas"),
            ("Lluvias fuertes en Veracruz y Oaxaca, y chubascos en Chiapas.", None),
            ("Lluvias aisladas en Chiapas (costa).", None),
            ("Viento en Chiapas, y lluvias intensas en Chiapas (sierra).", "lluvias intensas en Chiapas (sierra)"),
            ("Lluvias en Tabasco.", None)):
            with self.subTest(text):
                self.assertEqual(warned(text), told)


class SkyPictures(unittest.TestCase):
    ANSWER = ("<Domain>2026-12-08T10:00:00Z/2026-12-08T13:20:00Z/PT10M,"
              "2026-12-08T14:00:00Z/2026-12-08T14:20:00Z/PT10M</Domain>")

    def test_times(self):
        self.assertEqual(len(parse_times(self.ANSWER)), 24)
        self.assertEqual(parse_times("<Domain></Domain>"), [])
        self.assertEqual(parse_times("<html>"), [])

    def test_the_latest_picture_is_kept_and_asked_once(self):
        asked = []
        sky = Sky(lambda url: asked.append(url) or self.ANSWER.encode())
        frames = sky.frames(NOW - 35 * 60)
        self.assertEqual((frames[0], frames[-1], len(frames)), ("2026-12-08T10:50:00Z", "2026-12-08T14:20:00Z", 7))
        self.assertEqual(sky.frames(NOW - 30 * 60), frames)
        self.assertEqual(len(asked), 1)

    def test_without_answer_there_are_no_pictures(self):
        def fail(url):
            raise OSError("no network")
        with self.assertLogs("tramo.sky", "WARNING"):
            self.assertEqual(Sky(fail).frames(NOW), [])


class WholeJourney(unittest.TestCase):
    """The 8 December closure, from the inbox to the phone, through the web server."""

    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)
        self.telegram = FakeTelegram()
        bot = Bot(self.store, TRIPS, replay=True, api=self.telegram)
        self.web = TestClient(create_app(self.store, "secreta", replay=True, bot=bot, background=False, trips=TRIPS))
        self.store.toggle(7, "pichucalco")

    def publish_first_draft(self, event=None):
        found = self.web.get("/api/editor").json()["drafts"][0]
        return self.web.post("/api/notices", json={
            "km_to": None, **found["suggestion"], "text": found["text"], "source": found["source"],
            "url": found["url"], "published_at": found["published_at"], "draft": found["id"], "event": event})

    def state(self):
        return self.web.get("/api/board").json()["trips"].get("pichucalco", {"state": "none"})["state"]

    def test_who_is_left_far(self):
        self.web.post("/api/login", json={"password": "secreta"})
        self.assertIsNone(self.web.get("/api/board").json()["reach"])
        self.publish_first_draft()
        shown = self.web.get("/api/board").json()
        self.assertEqual(shown["events"][0]["reach"]["paved"]["places"], 13)
        self.assertEqual((len(shown["events"][0]["reach"]["towns"]), len(shown["reach"]["towns"])), (4, 13))
        asked = self.web.get("/api/closure", params={"road": ROAD, "km_from": 86.4}).json()
        self.assertEqual(asked["reach"], shown["reach"])
        self.assertEqual([t["id"] for t in asked["trips"]], ["pichucalco"])
        lon, lat = asked["point"]
        self.assertEqual(self.web.get("/api/closure", params={"lon": lon, "lat": lat}).json()["reach"], shown["reach"])
        for where in ({}, {"road": "luna"}, {"road": ROAD}, {"lon": -91, "lat": 16.9}):
            self.assertEqual(self.web.get("/api/closure", params=where).status_code, 404)

    def test_closed_then_one_lane(self):
        self.assertEqual(self.web.post("/api/login", json={"password": "secreta"}).status_code, 200)
        self.assertEqual(self.state(), "none")
        first = self.publish_first_draft()
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(self.state(), "closed")
        ways = self.web.get("/api/trips/pichucalco").json()["ways"]
        self.assertEqual([(w["kind"], w["state"]) for w in ways], [("usual", "closed"), ("detour", "none")])
        self.assertTrue(self.web.post("/api/replay/advance").json()["advanced"])
        self.assertEqual(self.publish_first_draft(first.json()["event"]).status_code, 200)
        self.assertEqual(self.state(), "one_lane")
        self.assertEqual(len(self.telegram.sent), 2)
        self.assertTrue(all(text.startswith("REPETICIÓN") for _, text in self.telegram.sent))
        self.assertFalse(self.web.post("/api/replay/advance").json()["advanced"])

    def test_nobody_publishes_without_the_password(self):
        for method, path in (("get", "/api/editor"), ("post", "/api/notices/1/withdraw"),
                             ("post", "/api/drafts/1/dismiss"), ("post", "/api/replay/advance"),
                             ("post", "/api/sources/check")):
            with self.subTest(path):
                self.assertEqual(getattr(self.web, method)(path).status_code, 401)
        self.assertEqual(self.web.post("/api/notices", json=draft()).status_code, 401)
        self.assertEqual(self.web.post("/api/reports/hide", json={"ids": [1]}).status_code, 401)

    def test_the_editor_hides_a_report(self):
        self.web.post("/api/login", json={"password": "secreta"})
        self.store.add_report(5, "pichucalco", 4, "closed", replay.START.timestamp())
        group, = self.web.get("/api/board").json()["reports"]
        self.web.post("/api/reports/hide", json={"ids": group["ids"]})
        self.assertEqual(self.web.get("/api/board").json()["reports"], [])

    def test_the_weather_service_had_announced_the_rain(self):
        front = self.web.get("/api/board").json()["front"]
        self.assertIn("lluvias puntuales intensas", front["mentions"][0]["text"])
        weather = self.web.get("/api/trips/pichucalco").json()["ways"][0]["weather"]
        self.assertEqual((weather["departures"], weather["days"]), ([], []))
        self.assertEqual(self.web.get("/api/trips/luna").status_code, 404)

    def test_the_page_can_ask_for_everything_it_needs(self):
        self.assertEqual(len(self.web.get("/api/places").json()["places"]), 159)
        network = self.web.get("/api/network").json()
        self.assertGreater(len(network["sections"]), 300)
        self.assertTrue(all(f["name"] and len(f["point"]) == 2 for f in network["floods"]))
        self.assertGreater(len(network["slides"]), 200)
        self.assertEqual({w["people"] for w in network["weak"]}, {1000, 5000, 15000})
        self.assertTrue(all(len(w["line"]) > 1 for w in network["weak"]))
        self.assertEqual(set(self.web.get("/api/rain").json()["places"]), set(TRIPS.by_id))
        self.web.post("/api/login", json={"password": "secreta"})
        self.assertEqual(len(self.web.get("/api/municipalities").json()["areas"]), 124)
        roads = self.web.get("/api/editor").json()["roads"]
        self.assertIn(ROAD, [r["id"] for r in roads])

    def test_every_answer_has_its_headers(self):
        for path in ("/", "/editor", "/api/health"):  # whoever watches a page, or draws its card in a chat, may ask only for this
            self.assertEqual(self.web.head(path).status_code, 200)
        for path in ("/", "/app.js", "/nada", "/api/board", "/api/trips/luna", "/api/closure"):
            with self.subTest(path):
                headers = self.web.get(path).headers
                self.assertEqual((headers["X-Content-Type-Options"], headers["X-Frame-Options"]), ("nosniff", "DENY"))
                self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        self.assertEqual(self.web.get("/api/board").headers["Cache-Control"], "no-store")
        self.assertEqual(self.web.get("/api/places").headers["Cache-Control"], "max-age=300")

    def test_the_server_says_if_a_part_of_it_stopped(self):
        class Idle(Readers):
            def run(self):
                self._stop.wait()

        store = Store(":memory:")
        readers = Idle(store, TRIPS, Clock(), posts=lambda: {}, flow=lambda lon, lat: {})  # as if everything were connected
        with TestClient(create_app(store, "", readers=readers, use_telegram=False, trips=TRIPS)) as web:
            well = web.get("/api/health")
            self.assertEqual((well.status_code, well.json()["parts"]), (200, {"database": True, "readers": True}))
            self.assertEqual(set(well.json()["sources"]), {"instagram", "forecast", "bulletins", "stations", "fronts", "rivers", "press", "traffic"})
            readers.stop()
            for thread in threading.enumerate():
                if thread.name == "readers":
                    thread.join(2)
            store.close()
            broken = web.get("/api/health")
            self.assertEqual((broken.status_code, broken.json()["parts"]), (503, {"database": False, "readers": False}))

    def test_guessing_the_password_is_slowed_down(self):
        codes = [self.web.post("/api/login", json={"password": "x"}).status_code for _ in range(6)]
        self.assertEqual(codes, [401] * 5 + [429])

    def test_without_a_password_the_panel_is_locked(self):
        web = TestClient(create_app(Store(":memory:"), "", background=False, trips=TRIPS))
        self.assertEqual(web.post("/api/login", json={"password": ""}).status_code, 401)


if __name__ == "__main__":
    unittest.main()
