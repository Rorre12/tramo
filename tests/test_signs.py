"""What travellers and the traffic say of a closure, without changing what the authority said."""
import sys
import unittest
from urllib.error import HTTPError

from tests.test_app import NOW, TRIPS, FakeTelegram, StoppedClock, draft
from tramo import signs, traffic
from tramo.bot import Bot
from tramo.config import ROOT
from tramo.desk import Desk
from tramo.notices import HOUR, board, check
from tramo.readers import Readers
from tramo.same import verdict
from tramo.store import Store

MINUTE = 60


class Case(unittest.TestCase):
    def setUp(self):
        self.store, self.api, self.clock = Store(":memory:"), FakeTelegram(), StoppedClock()
        self.addCleanup(self.store.close)
        self.bot = Bot(self.store, TRIPS, api=self.api, clock=self.clock)
        self.notice = self.store.add_notice(check(draft(), TRIPS, NOW))
        self.clock.time = NOW + 10 * MINUTE

    def answer(self, kind, chat):
        self.bot.handle({"callback_query": {"id": "1", "data": f"sg:{self.notice['event']}:{kind}", "message": {"chat": {"id": chat}, "message_id": 3}}})

    def sign(self):
        event, = board(self.store, TRIPS, self.clock.time)["events"]
        return event["sign"]


class Travellers(Case):
    def test_the_notice_asks_who_goes_by(self):
        keys = []
        self.api.send = lambda chat, text, **options: keys.append(options.get("reply_markup"))
        self.store.toggle(1, "pichucalco")
        self.bot.deliver(self.notice)
        self.assertEqual([k["text"] for row in keys[-1]["inline_keyboard"] for k in row], ["Ya hay paso", "Un carril", "Sigue cerrado"])

    def test_one_says_it_and_two_make_it_seem(self):
        self.assertIsNone(self.sign())
        self.answer("open", 1)
        self.assertEqual((self.sign()["text"], self.sign()["sure"]), ("Un viajero dice que ya hay paso", False))
        self.answer("open", 1)  # the same person counts once
        self.assertFalse(self.sign()["sure"])
        self.answer("open", 2)
        self.assertEqual((self.sign()["text"], self.sign()["sure"]), ("Parece que ya hay paso", True))
        self.assertIn("No es oficial", self.sign()["by"])

    def test_the_official_state_does_not_change(self):
        for chat in range(1, 9):
            self.answer("open", chat)
        shown = board(self.store, TRIPS, self.clock.time)
        self.assertEqual((shown["events"][0]["state"], shown["trips"]["pichucalco"]["state"]), ("closed", "closed"))

    def test_with_as_many_of_each_the_worst_one_counts(self):
        for kind, chat in (("open", 1), ("open", 2), ("closed", 3), ("closed", 4)):
            self.answer(kind, chat)
        self.assertEqual(self.sign()["kind"], "closed")

    def test_answers_grow_old_and_a_new_notice_erases_them(self):
        self.answer("open", 1)
        self.answer("open", 2)
        self.clock.time += signs.LIFE + 1
        self.assertIsNone(self.sign())
        self.answer("open", 1)
        self.clock.time += MINUTE
        self.store.add_notice(check(draft(published_at=self.clock.time), TRIPS, self.clock.time), self.notice["event"])
        self.assertIsNone(self.sign())

    def test_a_case_that_ended_or_never_was(self):
        self.answer("rare", 1)
        self.bot.handle({"callback_query": {"id": "1", "data": "sg:999:open", "message": {"chat": {"id": 1}, "message_id": 3}}})
        self.assertIsNone(self.sign())

    def test_who_leaves_takes_the_answers_along(self):
        self.answer("open", 1)
        self.store.forget(1)
        self.assertIsNone(self.sign())


def flow(speed, confidence=1, closed=False, point=(-93, 17)):
    return {"flowSegmentData": {"currentSpeed": speed, "freeFlowSpeed": 60, "confidence": confidence, "roadClosure": closed, "coordinates": {
        "coordinate": [{"longitude": point[0] - .01, "latitude": point[1]}, {"longitude": point[0] + .01, "latitude": point[1]}]}}}


class Traffic(Case):
    def read(self, answer):
        self.clock.time += 10 * MINUTE
        point = Desk(self.store, TRIPS, self.clock).shut()[self.notice["event"]]
        traffic.look(self.store, {self.notice["event"]: point}, self.clock.time, lambda lon, lat: {"flowSegmentData": {**answer["flowSegmentData"], "coordinates": flow(1, point=point)["flowSegmentData"]["coordinates"]}})
        return self.sign()

    def test_it_has_to_be_seen_stopped_and_then_moving_twice(self):
        for _ in range(4):  # an empty road looks as fast as a free one
            self.assertIsNone(self.read(flow(58)))
        self.assertIsNone(self.read(flow(5)))
        self.assertIsNone(self.read(flow(50)))
        sign = self.read(flow(50))
        self.assertEqual((sign["text"], sign["sure"]), ("Parece que ya hay paso", True))
        self.assertIn("TomTom", sign["by"])
        self.assertIsNone(self.read(flow(0, closed=True)))

    def test_somebody_who_says_that_it_is_closed_is_heard_first(self):
        for speed in (5, 50, 50):
            self.read(flow(speed))
        self.answer("closed", 1)
        self.assertEqual((self.sign()["kind"], self.sign()["sure"]), ("closed", False))

    def test_what_tomtom_does_not_know(self):
        self.assertIsNone(traffic.parse(flow(5, confidence=.3), (-93, 17)))
        self.assertIsNone(traffic.parse(flow(5), (-93, 17.01)))  # another road
        with self.assertRaises(traffic.SourceChanged):
            traffic.parse({"error": "x"}, (-93, 17))

    def test_it_never_asks_for_more_than_what_is_free(self):
        asked = []
        for i in range(traffic.MOST + 50):
            traffic.look(self.store, {1: (-93, 17)}, NOW + i, lambda *point: asked.append(point) or flow(50))
        self.assertEqual(len(asked), traffic.MOST)

    def test_without_a_key_it_is_not_read(self):
        readers = Readers(self.store, TRIPS, self.clock, lambda url: b"")
        self.assertNotIn("traffic", readers.state())
        readers = Readers(self.store, TRIPS, self.clock, lambda url: b"", flow=lambda *point: flow(50))
        readers.shut = Desk(self.store, TRIPS, self.clock).shut
        readers.check("traffic")
        self.assertIsNone(readers.state()["traffic"]["error"])


class Connecting(unittest.TestCase):
    """The key that somebody copies is tried on the real roads before it is kept."""

    def setUp(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        self.addCleanup(sys.path.remove, str(ROOT / "scripts"))
        import connect_traffic
        self.script, self.some = connect_traffic, connect_traffic.points(TRIPS)

    def test_it_asks_for_points_of_many_roads(self):
        self.assertEqual(len(self.some), self.script.POINTS)
        self.assertGreater(len({road for road, *_ in self.some}), 5)

    def test_what_tomtom_does_not_know_is_told(self):
        def ask(key, lon, lat):
            if lat > 16.5:
                raise HTTPError("https://x", 400, "Point too far from nearest existing segment.", None, None)
            return flow(50, point=(lon, lat))
        found = {kind for *_, kind in self.script.test("a" * 32, self.some, ask)}
        self.assertEqual(found, {None, "moves"})

    def test_a_wrong_key_is_not_kept(self):
        def ask(*_):
            raise HTTPError("https://x", 403, "Forbidden", None, None)
        for key in ("https://developer.tomtom.com", "b" * 32):
            with self.assertRaises(self.script.Refused):
                self.script.test(key, self.some, ask)


class OneVoiceLess(unittest.TestCase):
    PLACE = {"section": "federal-195-villahermosa-escopetazo", "km_from": 86.4, "km_to": None}

    def voices(self, many):
        return [{"key": (f"a{i}", 0), "article": f"a{i}", "article_marks": [i], "marks": [i], "at": NOW - i, "outlet": f"o{i}", "owner": f"o{i}", "official": False, "live": False, "working": False, "name": f"Medio {i}",
                 "url": f"https://x/{i}", "status": "open", "who": ["pc"], "causes": [], "sites": [], "codes": [], "pieces": [], "how": "none", "road": None, "kms": [], "day": None} for i in range(many)]

    def test_a_sign_is_worth_one_voice_to_end_a_case_and_never_all(self):
        from tramo import claims
        known = {"status": "closed", "at": NOW - 5 * HOUR, "before": set(), "official": False, "place": self.PLACE}
        world = claims.map_of(TRIPS)
        need = lambda **more: verdict(self.voices(2), NOW, world, {**known, **more})
        self.assertEqual((need()["need"], need()["do"]), (3, "ask"))
        self.assertEqual((need(sign="open")["need"], need(sign="open")["do"]), (2, "publish"))
        self.assertEqual(need(sign="one_lane")["need"], 3)
        self.assertNotEqual(verdict(self.voices(1), NOW, world, {**known, "sign": "open"})["do"], "publish")


if __name__ == "__main__":
    unittest.main()
