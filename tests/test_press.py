"""From what the media say to a notice that is published by itself, and to the editors in Telegram.

The sentences are made up: they have the shape of the real ones, and not their words.
"""
import unittest
from datetime import datetime

from fastapi.testclient import TestClient

from tests.test_app import FACEBOOK, HOUR, NOW, ROAD, TRIPS, FakeTelegram, StoppedClock, draft
from tramo import claims, press, same
from tramo.bot import Bot
from tramo.config import CHIAPAS
from tramo.desk import Desk
from tramo.newsroom import INVITE_LASTS, Newsroom
from tramo.notices import board
from tramo.press import OUTLETS, Press, marks
from tramo.server import create_app
from tramo.sources import SourceChanged
from tramo.store import Store

CLOSED = "Protección Civil informó del cierre total de la carretera federal 195 en el kilómetro 86+400, tramo Pichucalco-Ixtacomitán, por un hundimiento."
AGAIN = "Un hundimiento de la carpeta asfáltica mantiene sin paso el km 86+400 entre Pichucalco e Ixtacomitán, dio a conocer Protección Civil del estado."
THIRD = "Automovilistas esperan en el kilómetro 86+400 de la vía Pichucalco-Ixtacomitán: el camino está cerrado porque se hundió, según Protección Civil."
ONE_LANE = ("Protección Civil dio a conocer que ya hay paso en un solo carril en el km 86+400 de la carretera Pichucalco-Ixtacomitán.",
            "Con un carril funciona desde esta noche el kilómetro 86+400, tramo Pichucalco-Ixtacomitán, confirmó Protección Civil estatal.")


def read(text, title="", at=NOW):
    return claims.read(title, text, at, TRIPS)


class Reading(unittest.TestCase):
    def test_a_closure(self):
        found, = read(CLOSED)
        self.assertEqual((found["status"], found["how"], found["road"], found["kms"], found["who"]), ("closed", "km", ROAD, [86.4], ["pc"]))
        self.assertIn("sink", found["causes"])

    def test_two_places_are_two_claims(self):
        found = read("Se cerró la carretera Pichucalco-Ixtacomitán en el km 86+400 por un hundimiento. "
                     "También permanece cerrado el tramo Ocosingo-Oxchuc por un derrumbe.")
        self.assertEqual([(c["status"], c["causes"]) for c in found], [("closed", ["sink"]), ("closed", ["slide"])])
        self.assertNotEqual(found[0]["codes"], found[1]["codes"])

    def test_what_is_not_happening_is_not_a_closure(self):
        for text in ("Maestros anunciaron un posible bloqueo en la carretera Pichucalco-Ixtacomitán.",
                     "Las lluvias podrían provocar derrumbes en el tramo Pichucalco-Ixtacomitán.",
                     "Hace dos años un derrumbe cerró la carretera Pichucalco-Ixtacomitán.",
                     "El gobierno invertirá en evitar cierres de la carretera Pichucalco-Ixtacomitán.",
                     "Feliz Navidad a todas las familias."):
            self.assertFalse([c for c in read(text) if c["status"] == "closed"], text)

    def test_a_kilometre_out_of_its_stretch_is_a_doubt(self):
        found, = read("Cierre total en el km 200 del tramo Pichucalco-Ixtacomitán.")
        self.assertEqual(found["how"], "doubt")

    def test_two_roads_between_two_towns(self):
        found, = read("Hay cierre total entre Tuxtla Gutiérrez y San Cristóbal de las Casas por un accidente.")
        self.assertEqual(found["how"], "either")
        found, = read("Hay cierre total en la autopista de Tuxtla Gutiérrez a San Cristóbal de las Casas por un accidente.")
        self.assertEqual(found["how"], "stretch")

    def test_the_daily_log(self):
        page = ("<h1>Autopistas hoy 8 de diciembre de 2026</h1><p>07:15 horas. Cierre total en la carretera Pichucalco-Ixtacomitán, km 86+400, por hundimiento.</p>"
                "<p>06:40 horas. Tránsito lento en la México-Puebla.</p>")
        found = press.parse_log(page, "https://www.nmas.com.mx/autopistas-hoy-8-de-diciembre-de-2026/", NOW)
        self.assertEqual([datetime.fromtimestamp(at, CHIAPAS).strftime("%d %H:%M") for at, _ in found], ["08 07:15", "08 06:40"])
        with self.assertRaises(SourceChanged):
            press.parse_log("<p>Otra cosa</p>", "https://www.nmas.com.mx/x/", NOW)

    def test_robots_txt_decides(self):
        asked = []

        def fetch(url):
            asked.append(url)
            return b"User-agent: *\nDisallow: /feed/" if url.endswith("robots.txt") else b""

        with self.assertRaises(PermissionError):
            Press(TRIPS, fetch, lambda seconds: None).read("diario", NOW)
        self.assertEqual(asked, ["https://diariodechiapas.com/robots.txt"])

    def test_one_outlet_that_fails_does_not_stop_the_rest(self):
        item = f"<item><title>Cierre en la 195</title><link>https://x.mx/1</link><pubDate>Tue, 08 Dec 2026 14:00:00 +0000</pubDate><description>{CLOSED}</description></item>"

        def fetch(url):
            if "alertachiapas" not in url:
                raise OSError("down")
            return b"" if url.endswith("robots.txt") else item.encode()

        reader = Press(TRIPS, fetch, lambda seconds: None)
        found, = reader.read_all(NOW)
        self.assertEqual((found["outlet"], found["claims"][0]["kms"]), ("alerta", [86.4]))
        self.assertNotIn("text", found["claims"][0])  # the words of the outlet are not kept
        self.assertEqual({key for key, answer in reader.answers.items() if not answer["error"]}, {"alerta"})
        self.assertEqual(reader.read_all(NOW, lambda key: True), [])


class Gathering(unittest.TestCase):
    """What several sources say is published without asking, and only that."""

    def setUp(self):
        self.store, self.clock, self.api = Store(":memory:"), StoppedClock(), FakeTelegram()
        self.addCleanup(self.store.close)
        self.bot = Bot(self.store, TRIPS, api=self.api, clock=self.clock)
        self.desk = Desk(self.store, TRIPS, self.clock, self.bot)
        self.bot.newsroom = Newsroom(self.bot, self.desk)
        self.store.add_editor(7, "Ana", NOW)
        self.store.toggle(1, "pichucalco")

    def says(self, outlet, text, ago=0, link=None):
        """An outlet publishes something now, and Tramo looks at everything."""
        at, key = self.clock.now() - ago * HOUR, link or f"{OUTLETS[outlet].url}{len(self.store.articles(0))}"
        found = [{**{k: v for k, v in c.items() if k != "text"}, "marks": marks(c["text"])} for c in read(text, at=at)]
        self.store.add_article({"key": key, "outlet": outlet, "title": text[:50], "at": at, "claims": found, "marks": marks(text, 3)})
        return [(what, item.get("status")) for what, item in self.desk.gather()]

    def events(self):
        return board(self.store, TRIPS, self.clock.now())["events"]

    def to(self, chat):
        return [text for who, text in self.api.sent if who == chat]

    def test_the_second_source_publishes_it(self):
        self.assertEqual(self.says("alerta", CLOSED, 1), [("ask", None)])
        self.assertEqual(self.events(), [])
        self.assertEqual(self.says("orbe", AGAIN), [("publish", "closed")])
        event, = self.events()
        self.assertEqual((event["section"], event["km_from"], event["status"], event["auto"]), (ROAD, 86.4, "closed", True))
        self.assertEqual({v["name"] for v in event["voices"]}, {"Alerta Chiapas", "El Orbe"})
        self.assertEqual(event["source"], "2 medios, que citan a Protección Civil")
        self.assertEqual(event["text"], "Cierre total por un hundimiento, según Alerta Chiapas y El Orbe, que citan a Protección Civil.")
        self.assertEqual(self.store.open_drafts(), [])  # the question has its answer
        self.assertIn("Tramo lo publicó solo", self.to(1)[0])
        self.assertIn("Por revisar", self.to(7)[0])
        self.assertIn("Lo publiqué solo", self.to(7)[1])
        self.assertEqual(self.says("diario", THIRD), [])  # the third one says nothing new
        self.assertEqual(len(self.to(1)), 1)

    def test_a_copy_and_an_outlet_of_the_same_owner_are_one_voice(self):
        self.says("heraldo", CLOSED, 2)
        self.assertEqual(self.says("sur", AGAIN, 1), [])
        self.assertEqual(self.says("alerta", CLOSED), [])
        self.assertEqual(self.events(), [])

    def test_without_an_authority_it_takes_three(self):
        without = [text.replace("Protección Civil", "un vecino") for text in (CLOSED, AGAIN, THIRD)]
        self.assertEqual([self.says(outlet, text) for outlet, text in zip(("alerta", "orbe", "diario"), without)], [[], [], [("publish", "closed")]])

    def test_another_kilometre_is_another_event(self):
        self.says("alerta", CLOSED)
        self.says("orbe", AGAIN.replace("86+400", "150+200").replace("entre Pichucalco e Ixtacomitán", "de la federal 195"))
        self.assertEqual(self.events(), [])

    def test_only_one_says_the_place(self):
        self.says("alerta", CLOSED)
        self.says("orbe", "Protección Civil confirmó un cierre total por un hundimiento en la carretera federal de Pichucalco.")
        self.assertEqual(self.events(), [])
        self.assertTrue(self.store.open_drafts())

    def test_old_news_are_not_published(self):
        self.says("alerta", CLOSED, 20)
        self.assertEqual(self.says("orbe", AGAIN, 15), [])

    def test_the_event_goes_on_and_ends(self):
        self.says("alerta", CLOSED)
        self.says("orbe", AGAIN)
        self.clock.time += 5 * HOUR
        self.says("alerta", ONE_LANE[0])
        self.assertEqual(self.events()[0]["status"], "closed")  # one voice is not enough to change it
        self.says("diario", ONE_LANE[1])
        event, = self.events()
        self.assertEqual((event["status"], len(event["history"])), ("one_lane", 1))
        for outlet, text in zip(("alerta", "orbe", "diario"), (
                "Protección Civil informó que fue reabierta la circulación en el km 86+400 de la carretera Pichucalco-Ixtacomitán.",
                "Quedó liberado el paso en el kilómetro 86+400 entre Pichucalco e Ixtacomitán, dijo Protección Civil del estado.",
                "Reabren la carretera Pichucalco-Ixtacomitán en el km 86+400 luego de los trabajos, según Protección Civil.")):
            self.clock.time += HOUR
            self.assertNotEqual(self.events()[0]["status"], "open")
            self.says(outlet, text)
        self.assertEqual(self.events()[0]["status"], "open")

    def test_a_closure_that_goes_on_lasts_longer_without_another_message(self):
        self.says("alerta", CLOSED)
        self.says("orbe", AGAIN)
        until = self.events()[0]["expires_at"]
        self.clock.time += 10 * HOUR
        self.says("alerta", CLOSED.replace("informó del", "dijo que sigue el"))
        self.assertEqual(self.says("diario", THIRD), [("renew", "closed")])
        event, = self.events()
        self.assertGreater(event["expires_at"], until)
        self.assertEqual(len(self.to(1)), 1)

    def test_hours_later_without_news_nothing_breaks(self):
        self.says("alerta", CLOSED)
        self.says("orbe", AGAIN)
        with self.assertNoLogs("tramo.desk", "ERROR"):
            for hours in (8, 6, 12):  # the notice is about to end, ends, and its voices grow old
                self.clock.time += hours * HOUR
                self.assertEqual(self.says("siete", "Feliz Navidad a todas las familias."), [])
        self.assertEqual(self.events()[0]["state"], "unconfirmed")

    def test_one_article_makes_one_question(self):
        self.says("alerta", CLOSED + " Sigue cerrada la carretera de Pichucalco. En otro punto, permanece cerrado un tramo de Ixtacomitán.")
        self.assertEqual(len(self.store.open_drafts()), 1)

    def test_what_a_person_published_is_not_repeated(self):
        self.desk.publish(draft(km_from=87))
        self.assertEqual(self.says("alerta", CLOSED) + self.says("orbe", AGAIN), [])
        self.assertEqual(len(self.events()), 1)

    def test_what_a_person_withdrew_is_asked(self):
        self.says("alerta", CLOSED)
        self.says("orbe", AGAIN)
        self.desk.withdraw(self.events()[0]["id"])
        self.clock.time += HOUR
        self.assertEqual(self.says("diario", THIRD), [("ask", None)])
        self.says("cuarto", CLOSED.replace("informó del", "reportó el").replace("por un hundimiento", "tras hundirse"))
        self.assertEqual(self.events(), [])

    def test_with_the_switch_off_it_asks(self):
        self.desk.alone = False
        self.says("alerta", CLOSED)
        self.says("orbe", AGAIN)
        self.assertEqual(self.events(), [])
        waiting, = self.store.open_drafts()
        self.assertIn("apagada", waiting["text"])
        self.assertEqual(len(waiting["suggestion"]["voices"]), 2)

    def test_a_question_at_night_makes_no_sound(self):
        heard = []
        self.api.send = lambda chat, text, **options: heard.append(options.get("disable_notification", False))
        self.says("alerta", CLOSED)
        self.clock.time += 16 * HOUR  # one in the morning
        self.says("siete", CLOSED.replace("86+400", "150+200").replace("tramo Pichucalco-Ixtacomitán, ", ""))
        self.assertEqual(heard, [False, True])

    def test_the_old_articles_are_forgotten(self):
        self.says("alerta", CLOSED)
        self.store.drop_articles(NOW + 1)
        self.assertEqual((self.store.articles(0), self.store.settled()), ([], {}))


class FromTelegram(unittest.TestCase):
    def setUp(self):
        self.store, self.clock, self.api = Store(":memory:"), StoppedClock(), FakeTelegram()
        self.addCleanup(self.store.close)
        self.bot = Bot(self.store, TRIPS, api=self.api, clock=self.clock)
        self.desk = Desk(self.store, TRIPS, self.clock, self.bot)
        self.room = self.bot.newsroom = Newsroom(self.bot, self.desk)
        self.screens = []
        self.api.send = lambda chat, text, **options: (self.api.sent.append((chat, text)), self.screens.append(options.get("reply_markup")))
        self.store.toggle(1, "pichucalco")
        word, _ = self.room.invite()
        self.write(f"/start editor_{word}")

    def write(self, text, chat=7, **more):
        self.bot.handle({"message": {"chat": {"id": chat, "type": "private", "first_name": "Ana"}, "text": text, **more}})

    def press(self, label, chat=7):
        """Press a button of the last screen by its words."""
        edits = [params for method, params in self.api.calls if method == "editMessageText"]
        screen = self.last if self.last else (edits[-1]["reply_markup"] if edits else None)
        data = next(key["callback_data"] for row in screen["inline_keyboard"] for key in row if key["text"] == label)
        self.assertLessEqual(len(data), 64)  # what Telegram allows
        before = len(self.screens)
        self.bot.handle({"callback_query": {"id": "1", "data": data, "message": {"chat": {"id": chat}, "message_id": 5}}})
        if len(self.screens) == before:
            self.screens.append(self.api.last("editMessageText")["reply_markup"])

    @property
    def last(self):
        return self.screens[-1] if self.screens else None

    def events(self):
        return board(self.store, TRIPS, self.clock.now())["events"]

    def test_the_link_makes_one_editor_once(self):
        self.assertEqual([e["chat"] for e in self.store.editors()], [7])
        word, _ = self.room.invite()
        self.clock.time += INVITE_LASTS + 1
        self.write(f"/start editor_{word}", chat=8)
        self.write("/start editor_inventado", chat=8)
        self.write("/start editor_", chat=8)
        self.assertEqual([e["chat"] for e in self.store.editors()], [7])
        word, _ = self.room.invite()
        self.bot.handle({"message": {"chat": {"id": -9, "type": "group"}, "text": f"/start editor_{word}"}})
        self.assertEqual([e["chat"] for e in self.store.editors()], [7])

    def test_from_a_post_to_the_map(self):
        self.write(f"Cierre total en el km 86+400, tramo Pichucalco-Ixtacomitán. {FACEBOOK}")
        self.assertIn("Cierre total: Federal 195, km 86+400", self.api.sent[-1][1])
        self.assertEqual(self.events(), [])  # nothing without the button
        self.press("Publicar y avisar")
        event, = self.events()
        self.assertEqual((event["section"], event["km_from"], event["status"], event["url"]), (ROAD, 86.4, "closed", FACEBOOK))
        self.assertTrue(any(chat == 1 for chat, _ in self.api.sent))

    def test_the_link_and_the_text_apart(self):
        for first, second in ((FACEBOOK, CLOSED), (CLOSED, FACEBOOK)):
            self.write(first)
            self.write(second)
            self.assertIn("Así saldría", self.api.sent[-1][1])
            self.assertNotIn("Falta", self.api.sent[-1][1])

    def test_a_forwarded_photo_with_its_text(self):
        self.bot.handle({"message": {"chat": {"id": 7, "type": "private"}, "caption": CLOSED, "forward_origin": {"type": "channel", "date": NOW - 2 * HOUR}}})
        self.assertIn("8 dic, 7:00 a.m.", self.api.sent[-1][1])
        self.assertIn("Falta el enlace", self.api.sent[-1][1])

    def test_what_is_missing_is_asked(self):
        self.write(f"Hay un derrumbe y no se puede pasar, el camino está cerrado. Tomen precauciones. {FACEBOOK}")
        self.assertIn("Falta el lugar", self.api.sent[-1][1])
        self.write("en la luna")
        self.assertIn("No encontré ese lugar", self.api.sent[-1][1])
        self.write("pichucalco a ixtacomitán")
        self.assertIn("km 81+600 a km 91+800", self.api.sent[-1][1])
        self.press("Cambiar estado" if "Falta el estado" not in self.api.sent[-1][1] else "Elegir estado")
        self.press("Paso en un carril")
        self.press("Cambiar hora")
        self.press("Hace 2 horas")
        self.press("Publicar y avisar")
        event, = self.events()
        self.assertEqual((event["status"], event["published_at"]), ("one_lane", NOW - 2 * HOUR))

    def test_two_places_are_two_notices(self):
        self.write(f"Cierre total en el km 86+400, tramo Pichucalco-Ixtacomitán, por hundimiento. También permanece cerrado el tramo Ocosingo-Oxchuc por un derrumbe. {FACEBOOK}")
        self.assertIn("1 lugar más", self.api.sent[-1][1])
        self.press("Publicar y avisar")
        self.press("Publicar y avisar")
        self.assertEqual(len(self.events()), 2)

    def test_the_next_chapter_of_an_event(self):
        self.write(f"{CLOSED} {FACEBOOK}")
        self.press("Publicar y avisar")
        self.clock.time += HOUR
        self.write(f"Paso provisional en un solo carril en el km 87 de la carretera federal 195 {FACEBOOK}")
        self.assertIn("Actualiza el aviso", self.api.sent[-1][1])
        self.press("Publicar y avisar")
        event, = self.events()
        self.assertEqual((event["status"], len(event["history"])), ("one_lane", 1))

    def test_a_mistake_is_withdrawn_with_two_presses(self):
        self.write(f"{CLOSED} {FACEBOOK}")
        self.press("Publicar y avisar")
        self.press("Retirar por error")
        self.assertEqual(len(self.events()), 1)
        self.press("Sí, retirarlo")
        self.assertEqual(self.events(), [])
        self.assertIn("Corrección", [text for chat, text in self.api.sent if chat == 1][-1])

    def test_a_draft_is_answered_with_one_press(self):
        self.store.add_article({"key": "https://alertachiapas.com/1", "outlet": "alerta", "title": "x", "at": NOW, "marks": marks(CLOSED, 3),
                                "claims": [{**{k: v for k, v in c.items() if k != "text"}, "marks": marks(c["text"])} for c in read(CLOSED)]})
        self.desk.gather()
        self.assertIn("Solo lo dice una fuente", self.api.sent[-1][1])
        self.press("Publicar")
        event, = self.events()
        self.assertEqual((event["source"], event["auto"]), ("Alerta Chiapas, que cita a Protección Civil", False))
        self.assertEqual(self.store.open_drafts(), [])
        self.assertEqual(self.desk.gather(), [])

    def test_the_rest_of_the_bot_still_answers_an_editor(self):
        self.write("Palenque")
        self.assertIn("Tuxtla a Palenque", self.api.sent[-1][1])
        self.write("/estado")
        self.write("/pendientes")
        self.assertIn("No hay nada por revisar", self.api.sent[-1][1])

    def test_nobody_else_can(self):
        before = len(self.api.sent)
        self.write(f"{CLOSED} {FACEBOOK}", chat=1)
        self.assertFalse(any("Así saldría" in text for _, text in self.api.sent[before:]))
        for data in ("ed:ok:abc", "dr:ok:1", "wd:yes:1", "ed", "dr:ok", "wd:yes:x", "ed:st:abc:closed"):
            for chat in (1, 7):
                self.bot.handle({"callback_query": {"id": "1", "data": data, "message": {"chat": {"id": chat}, "message_id": 5}}})
        self.assertEqual(self.events(), [])

    def test_leaving_also_ends_it(self):
        self.write("/baja")
        self.assertEqual(self.store.editors(), [])


class Panel(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)
        self.bot = Bot(self.store, TRIPS, api=FakeTelegram())
        self.web = TestClient(create_app(self.store, "secret", background=False, trips=TRIPS, bot=self.bot))

    def test_the_link_the_editors_and_the_switch(self):
        for path in ("/api/editor/invite", "/api/editors/7/remove", "/api/editor/alone"):
            self.assertEqual(self.web.post(path, json={"on": False}).status_code, 401)
        self.web.post("/api/login", json={"password": "secret"})
        self.assertEqual(self.web.post("/api/editor/invite", json={}).status_code, 409)  # without a bot there is no link
        self.bot.username = "tramo_bot"
        url = self.web.post("/api/editor/invite", json={}).json()["url"]
        self.assertRegex(url, r"^https://t\.me/tramo_bot\?start=editor_[\w-]{20,50}$")
        self.store.add_editor(7, "Ana", NOW)
        self.assertEqual(self.web.post("/api/editor/alone", json={"on": False}).json(), {"alone": False})
        found = self.web.get("/api/editor").json()
        self.assertEqual((found["alone"], [e["name"] for e in found["editors"]]), (False, ["Ana"]))
        self.web.post("/api/editors/7/remove", json={})
        self.assertEqual(self.store.editors(), [])


class Model(unittest.TestCase):
    def test_in_invented_days_it_almost_never_publishes_what_is_not_true(self):
        """The same exam as the evolution, shorter and with other scenes. See scripts/evolve_matcher.py"""
        import scripts.evolve_matcher as studio
        studio.prepare(2027, 200)
        found = studio.measure(same.model())
        self.assertLessEqual(found["wrong"], 2, found)
        self.assertGreater(found["good"], 160, found)

    def test_the_weights_are_the_ones_that_were_measured(self):
        weights = same.model()
        self.assertEqual(set(weights), set(same.START))
        self.assertLess(weights["spot_far"], 0)
        self.assertGreater(weights["same"], .8)

    def test_the_owners_are_known(self):
        self.assertEqual(len({o.owner for o in OUTLETS.values() if "oem.com.mx" in o.url}), 1)


if __name__ == "__main__":
    unittest.main()
