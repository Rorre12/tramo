"""From the editor's form to the map and to Telegram."""
import unittest
from datetime import datetime

from fastapi.testclient import TestClient

from tramo import replay, reports, sources
from tramo.bot import Bot
from tramo.config import CHIAPAS, Clock
from tramo.notices import HOUR, UNCONFIRMED_FOR, Rejected, board, check
from tramo.readers import Readers
from tramo.server import create_app
from tramo.sky import Sky, parse_times
from tramo.store import Store
from tramo.telegram import TelegramError
from tramo.trips import Trips
from tramo.weather import by_day, current_front, departures

TRIPS = Trips()
NOW = datetime(2026, 12, 8, 9, 0, tzinfo=CHIAPAS).timestamp()
FACEBOOK = "https://www.facebook.com/share/p/1E32uzHgjJ/"


def draft(**changes):
    return {"section": "mex-195", "km_from": 86.4, "km_to": None, "status": "closed", "source": "pc",
            "text": "Cierre total.", "url": FACEBOOK, "published_at": NOW - HOUR, "hours": 12, **changes}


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
    def test_sections_are_continuous(self):
        from tramo.kilometre import metres_between
        for trip in TRIPS.all:
            for a, b in zip(trip["sections"], trip["sections"][1:]):
                with self.subTest(trip["id"] + ": " + b["id"]):
                    self.assertLess(metres_between(a["line"][-1], b["line"][0]), 30)

    def test_the_real_case_is_on_the_trip_to_pichucalco_only(self):
        kms, places = TRIPS.find("pichucalco", "km 86+400")
        self.assertEqual((kms, [p["section"] for p in places]), ([86.4], ["mex-195"]))
        self.assertEqual(TRIPS.crossing("mex-195"), ["pichucalco"])
        self.assertEqual(TRIPS.find("san-cristobal", "86+400")[1], [])

    def test_beyond_the_town_is_not_part_of_the_trip(self):
        # Highway 195 goes on to Villahermosa, past Pichucalco.
        self.assertEqual(TRIPS.find("pichucalco", "km 60")[1], [])


    def test_towns_are_in_order_and_on_the_road(self):
        for trip in TRIPS.all:
            with self.subTest(trip["id"]):
                kms = [s["km"] for s in trip["stops"]]
                self.assertEqual(kms, sorted(kms))
                self.assertLessEqual(kms[-1], trip["km"] + 1)
                self.assertEqual(trip["stops"][0]["name"], "Tuxtla")
                self.assertAlmostEqual(trip["stops"][-1]["minutes"], trip["minutes"], delta=3)

    def test_the_relief_is_the_real_one(self):
        height = {t["id"]: t["profile"] for t in TRIPS.all}
        self.assertAlmostEqual(height["san-cristobal"][0][1], 530, delta=60)     # Tuxtla
        self.assertAlmostEqual(height["san-cristobal"][-1][1], 2120, delta=60)   # San Cristóbal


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
            "km outside the trip": {"km_from": 60},
            "km without posts": {"section": "tuxtla-chiapa"},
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
        return board(self.store, TRIPS, now)["trips"][trip]["state"]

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
        self.add(status="caution", km_from=200)
        self.assertEqual(self.state(), "closed")
        self.add(first["event"], status="open", published_at=NOW)
        self.assertEqual(self.state(), "caution")

    def test_a_shared_section_affects_both_trips(self):
        self.add(section="tuxtla-chiapa", km_from=None)
        self.assertEqual([self.state(trip=t) for t in ("san-cristobal", "pichucalco", "cintalapa")],
                         ["closed", "closed", "none"])

    def test_a_withdrawn_update_brings_back_the_previous_state(self):
        first = self.add()
        second = self.add(first["event"], status="open", published_at=NOW)
        self.store.withdraw(second["id"])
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
        for part in ("Cierre total", "km 86+400", "Protección Civil Chiapas", "8 dic, 8:00 a.m.", FACEBOOK):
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
        for part in ("Pichucalco: Cierre total", FACEBOOK, "Cintalapa: Sin avisos", "no quiere decir que esté abierta"):
            self.assertIn(part, text)
        self.assertNotIn("Villaflores", text)

    def test_a_report_takes_three_taps_and_is_not_official(self):
        bot = self.bot()
        self.press(bot, 9, "pichucalco")  # a follower, who must not be alerted
        self.write(bot, 1, "/reportar")
        for data in ("pichucalco", "pichucalco:closed", "pichucalco:closed:4"):
            self.press(bot, 1, data, "rep")
        shown = board(self.store, TRIPS, NOW)
        group, = shown["reports"]
        self.assertEqual((group["text"], group["near"], group["people"]), ("Está cerrado", "Bochil", 1))
        self.assertEqual(shown["trips"]["pichucalco"]["state"], "none")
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
        readers.check(forecast=False)
        readers.check(forecast=False)
        found, = store.open_drafts()
        self.assertEqual(found["suggestion"], {"km_from": 86.4})
        self.assertEqual(store.events(), [])
        store.close_draft(found["id"])
        readers.check(forecast=False)
        self.assertEqual(store.open_drafts(), [])

    def test_a_failing_source_says_so(self):
        store = Store(":memory:")
        self.addCleanup(store.close)
        readers = Readers(store, TRIPS, Clock(), lambda url: b"<html>mantenimiento</html>")
        with self.assertLogs("tramo.readers", "WARNING"):
            readers.check()
        self.assertTrue(all(s["error"] for s in readers.status.values()))


class Weather(unittest.TestCase):
    TRIP = TRIPS.by_id["pichucalco"]
    MIDNIGHT = datetime(2026, 12, 8, tzinfo=CHIAPAS).timestamp()

    def forecast(self, rain=lambda town, hour: 0, hours=48):
        return {town: [{"at": self.MIDNIGHT + h * HOUR, "rain_chance": rain(town, h), "rain_mm": 1.0,
                        "temp": 20, "sky": ""} for h in range(hours)] for town in self.TRIP["municipalities"]}

    def test_the_hour_that_counts_is_when_each_town_is_reached(self):
        # It rains in Pichucalco only at 12: leaving at 8:40 arrives there at 12:05.
        options = departures(self.TRIP, self.forecast(lambda t, h: 90 if (t, h) == ("Pichucalco", 12) else 0),
                             self.MIDNIGHT)
        wet = [(o["at"] - self.MIDNIGHT) / HOUR for o in options if o["rain_chance"] == 90]
        self.assertEqual(wet, [9])  # 9:00 + 3 h 25 min = 12:25; at 8:00 it is 11:25
        self.assertEqual(next(o for o in options if o["rain_chance"] == 90)["worst"], "Pichucalco")

    def test_the_suggestion_is_by_daylight(self):
        # Dry until 4 a.m., the least rain of the day from noon to 5 p.m.
        rain = self.forecast(lambda t, h: 0 if h % 24 < 4 else 30 if 12 <= h % 24 < 17 else 80)
        day = by_day(departures(self.TRIP, rain, self.MIDNIGHT))[0]
        self.assertEqual((day["date"], day["most"]), ("2026-12-08", 80))
        self.assertEqual((day["best"]["at"] - self.MIDNIGHT) / HOUR, 12)

    def test_no_best_hour_when_they_are_all_the_same(self):
        for chance in (0, 60):
            options = departures(self.TRIP, self.forecast(lambda t, h: chance), self.MIDNIGHT)
            self.assertIsNone(by_day(options)[0]["best"])
        self.assertIsNone(departures(self.TRIP, self.forecast(), self.MIDNIGHT)[0]["worst"])
        self.assertEqual(by_day([]), [])

    def test_no_forecast_no_departures(self):
        self.assertEqual(departures(self.TRIP, {}, NOW), [])
        self.assertEqual(departures(self.TRIP, self.forecast(hours=5), self.MIDNIGHT + 4 * HOUR), [])

    def test_the_front_notice_is_shown_while_it_is_recent(self):
        front = replay.front(NOW)
        self.assertEqual(front["number"], "196")
        self.assertEqual(replay.front(NOW + 12 * HOUR)["number"], "197")
        self.assertTrue(current_front(front, NOW))
        self.assertIsNone(current_front(front, NOW + 48 * HOUR))
        self.assertIsNone(current_front({**front, "mentions": []}, NOW))
        self.assertIsNone(current_front(None, NOW))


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
        self.web = TestClient(create_app(self.store, "secreta", replay=True, bot=bot, background=False))
        self.store.toggle(7, "pichucalco")

    def publish_first_draft(self, event=None):
        found = self.web.get("/api/editor").json()["drafts"][0]
        return self.web.post("/api/notices", json={
            "km_to": None, **found["suggestion"], "text": found["text"], "source": found["source"],
            "url": found["url"], "published_at": found["published_at"], "draft": found["id"], "event": event})

    def state(self):
        return self.web.get("/api/board").json()["trips"]["pichucalco"]["state"]

    def test_closed_then_one_lane(self):
        self.assertEqual(self.web.post("/api/login", json={"password": "secreta"}).status_code, 200)
        self.assertEqual(self.state(), "none")
        first = self.publish_first_draft()
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(self.state(), "closed")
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
        weather = self.web.get("/api/trips/pichucalco/weather").json()
        self.assertIn("lluvias puntuales intensas", weather["front"]["mentions"][0]["text"])
        self.assertEqual((weather["departures"], weather["days"]), ([], []))
        self.assertEqual(self.web.get("/api/trips/luna/weather").status_code, 404)

    def test_guessing_the_password_is_slowed_down(self):
        codes = [self.web.post("/api/login", json={"password": "x"}).status_code for _ in range(6)]
        self.assertEqual(codes, [401] * 5 + [429])

    def test_without_a_password_the_panel_is_locked(self):
        web = TestClient(create_app(Store(":memory:"), "", background=False))
        self.assertEqual(web.post("/api/login", json={"password": ""}).status_code, 401)


if __name__ == "__main__":
    unittest.main()
