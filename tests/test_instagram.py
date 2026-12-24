"""The posts of Civil Protection on Instagram: from Meta's answer to a notice, and the key that opens them.

The posts are made up: they have the shape of the real ones, and not their words.
"""
import importlib.util
import io
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError

from tests.test_app import FACEBOOK, HOUR, NOW, ROAD, TRIPS, FakeTelegram, StoppedClock, draft
from tramo import instagram, notices
from tramo.bot import Bot
from tramo.config import ROOT as FOLDER
from tramo.desk import Desk
from tramo.newsroom import Newsroom
from tramo.notices import board
from tramo.readers import Readers
from tramo.sources import SourceChanged
from tramo.store import Store

spec = importlib.util.spec_from_file_location("connect_instagram", FOLDER / "scripts" / "connect_instagram.py")
connect = importlib.util.module_from_spec(spec)
spec.loader.exec_module(connect)

CLOSED = """🌧️⚠️ Daños por la lluvia

🚧 Carretera Pichucalco–Escopetazo: Cierre total en el km 86+400, tramo Pichucalco–Ixtacomitán, por un hundimiento que afecta los dos carriles.

🚗 No intentes cruzar caminos inundados. #ProtecciónCivil"""
STRETCH = "⛔ Tramo Pichucalco–Teapa: cierre vehicular por inundación en la entrada de la cabecera."
ONE_LANE = "✅ #Actualización Ya hay paso en un solo carril en el km 86+400 de la carretera Pichucalco–Ixtacomitán."
OPEN = "✅ Reabierta la circulación en el km 86+400 de la carretera Pichucalco–Ixtacomitán."
NOTHING = "Feliz Navidad a todas las familias de Chiapas. 🎄"
KEY = "EA" + "x" * 80


def answer(*posts):
    """What Meta says: [(text, hours ago), ...]"""
    return {"id": "1", "business_discovery": {"id": "2", "media": {"data": [
        {"id": str(i), "timestamp": datetime.fromtimestamp(NOW - ago * HOUR, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+0000"),
         "permalink": f"https://www.instagram.com/p/{abs(hash(text)):x}/", **({"caption": text} if text else {})}
        for i, (text, ago) in enumerate(posts)]}}}


class Posts(unittest.TestCase):
    """One post of the authority is enough if it says the kilometre, and only then."""

    def setUp(self):
        self.store, self.clock, self.api, self.posts = Store(":memory:"), StoppedClock(), FakeTelegram(), []
        self.addCleanup(self.store.close)
        self.bot = Bot(self.store, TRIPS, api=self.api, clock=self.clock)
        self.desk = Desk(self.store, TRIPS, self.clock, self.bot)
        self.bot.newsroom = Newsroom(self.bot, self.desk)
        self.store.add_editor(7, "Ana", NOW)
        self.store.toggle(1, "pichucalco")
        self.readers = Readers(self.store, TRIPS, self.clock, lambda url: b"", lambda: answer(*self.posts))
        self.readers.news = self.desk.gather

    def says(self, text, ago=0):
        self.posts.insert(0, (text, ago))
        self.readers.check("instagram")
        self.assertIsNone(self.readers.status["instagram"]["error"])
        return board(self.store, TRIPS, self.clock.now())["events"]

    def to(self, chat):
        return [text for who, text in self.api.sent if who == chat]

    def test_the_kilometre_of_the_authority_is_enough(self):
        event, = self.says(CLOSED)
        self.assertEqual((event["section"], event["km_from"], event["km_to"], event["status"], event["auto"]), (ROAD, 86.4, None, "closed", True))
        self.assertEqual((event["source"], event["text"]), ("Protección Civil Chiapas", "Cierre total por un hundimiento, según Protección Civil Chiapas."))
        self.assertTrue(event["url"].startswith("https://www.instagram.com/p/"))
        self.assertEqual(event["published_at"], NOW)
        self.assertIn("Tramo lo publicó solo, con lo que publicó la autoridad.", self.to(1)[0])
        self.assertIn("Lo dice la autoridad, con el lugar exacto", self.to(7)[0])
        self.assertEqual(len(self.says(NOTHING)), 1)
        self.assertEqual((len(self.to(1)), len(self.to(7))), (1, 1))  # the same post is told once

    def test_a_stretch_is_asked(self):
        self.assertEqual(self.says(STRETCH), [])
        self.assertIn("Solo lo dice Protección Civil, y le falta el kilómetro exacto o la hora.", self.store.open_drafts()[0]["text"])
        self.assertIn("Por revisar", self.to(7)[0])
        self.assertEqual(self.to(1), [])

    def test_many_kilometres_are_a_stretch(self):
        self.assertEqual(self.says("Cierre total del km 60 al km 86 de la carretera Pichucalco–Ixtacomitán por derrumbes."), [])

    def test_the_event_goes_on_but_its_end_is_asked(self):
        self.says(CLOSED)
        self.clock.time += 3 * HOUR
        event, = self.says(ONE_LANE, -3)
        self.assertEqual((event["status"], len(event["history"])), ("one_lane", 1))
        self.clock.time += 3 * HOUR
        event, = self.says(OPEN, -6)
        self.assertEqual(event["status"], "one_lane")
        self.assertIn("una reapertura necesita que alguien más la confirme", self.store.open_drafts()[0]["text"])

    def test_what_did_not_happen_is_not_a_notice(self):
        for text in (NOTHING, "Las lluvias podrían provocar derrumbes en el km 86+400 del tramo Pichucalco–Ixtacomitán.",
                     "Simulacro de cierre en el km 86+400 del tramo Pichucalco–Ixtacomitán."):
            self.assertEqual(self.says(text), [], text)
        self.assertEqual(self.store.open_drafts(), [])

    def test_the_state_and_the_place_can_be_in_different_lines(self):
        km = "en el km 86+400 de la carretera Pichucalco–Ixtacomitán"
        for text, status in ((f"🚧 AVISO VIAL/CIERRE TOTAL\nAccidente {km}.", "closed"),
                             ("🛡️ CARRETERA PICHUCALCO–IXTACOMITÁN\n⚠️ Continúa cerrado el paso a la altura del km 86+400.", "closed"),
                             (f"Choque {km}. Hay cinco heridos. Llegaron dos ambulancias. Los atienden ahí mismo. La vialidad permanece cerrada.", "closed"),
                             (f"Se reporta un corte de circulación temporal {km}.", "closed"),
                             (f"📍 Un choque {km}.\n🚨 Se mantiene un solo carril habilitado.", "one_lane")):
            self.setUp()
            self.assertEqual([(e["status"], e["km_from"]) for e in self.says(text)], [(status, 86.4)], text)

    def test_what_is_already_solved_does_not_close_a_road(self):
        km = "en el km 86+400 de la carretera Pichucalco–Ixtacomitán"
        for text in (f"Personal municipal retiró la tierra que obstruía medio carril {km}.", f"Liberaron ambos carriles {km}, tras quitar las rocas que cerraban el paso.",
                     f"¡VÍA LIBERADA! Terminaron las maniobras {km}.", f"Volcó una camioneta {km}. El vehículo no obstruye la circulación."):
            self.setUp()
            self.assertEqual(self.says(text), [], text)

    def test_an_old_post_is_not_news(self):
        self.assertEqual(self.says(CLOSED, 13), [])

    def test_with_the_switch_off_or_after_a_person_withdrew_it_asks(self):
        self.desk.alone = False
        self.assertEqual(self.says(CLOSED), [])
        self.assertEqual(len(self.store.open_drafts()), 1)

    def test_the_day_of_a_bulletin_does_not_hide_the_hour_of_a_post(self):
        post = instagram.understand({"text": CLOSED, "at": NOW - 2 * HOUR, "url": "https://www.instagram.com/p/a/"}, TRIPS)
        self.store.add_article({**post, "key": "https://proteccioncivil.chiapas.gob.mx/boletines/1", "outlet": "pc", "at": NOW})
        self.assertEqual(self.desk.gather()[0][0], "ask")  # its page alone, that does not give the hour, is still asked
        self.assertEqual(len(self.says(CLOSED, 2)), 1)

    def test_an_editor_can_paste_a_post_of_instagram(self):
        for url in ("https://www.instagram.com/p/DgsNJ5pkQTH/", FACEBOOK):
            notices.check(draft(url=url), TRIPS, NOW)
        with self.assertRaises(notices.Rejected):
            notices.check(draft(url="https://notinstagram.com/p/a/"), TRIPS, NOW)


class Meta(unittest.TestCase):
    def test_an_answer_that_is_not_the_expected_is_told(self):
        self.assertEqual(instagram.parse(answer((None, 0))), [])  # a photo without words
        for wrong in ({}, {"business_discovery": {}}, {"business_discovery": {"media": {"data": [{"caption": "x"}]}}}):
            with self.assertRaises(SourceChanged):
                instagram.parse(wrong)

    def test_the_key_travels_in_a_header_and_is_never_written_down(self):
        asked = []

        def refuse(request, timeout):
            asked.append(request)
            raise HTTPError(request.full_url, 400, "", {}, io.BytesIO(json.dumps({"error": {"code": self.code, "message": f"Malformed access token {KEY}"}}).encode()))

        with mock.patch.object(instagram, "urlopen", refuse):
            for self.code, kind in ((190, instagram.KeyRefused), (4, OSError)):
                with self.assertRaises(kind) as raised:
                    instagram.ask(instagram.query("1"), KEY)
                self.assertNotIn(KEY, str(raised.exception))
        self.assertNotIn(KEY, asked[0].full_url)
        self.assertEqual(asked[0].get_header("Authorization"), f"Bearer {KEY}")

    def test_without_a_key_it_is_not_a_source_and_with_a_bad_one_it_says_what_to_do(self):
        store = Store(":memory:")
        self.addCleanup(store.close)
        self.assertNotIn("instagram", Readers(store, TRIPS, StoppedClock(), lambda url: b"").state())

        def refused():
            raise instagram.KeyRefused("expired")

        readers = Readers(store, TRIPS, StoppedClock(), lambda url: b"", refused)
        with self.assertLogs("tramo.readers", "WARNING"):
            readers.check("instagram")
        self.assertIn("conectar la cuenta otra vez", readers.state()["instagram"]["error"])


class Connecting(unittest.TestCase):
    """The key that a person copies."""

    def ask(self, path, key):
        if path.startswith("debug_token"):
            own = path.endswith("page")
            return {"data": {"expires_at": 0 if own else NOW + self.lasts, "data_access_expires_at": NOW + 90 * 24 * HOUR,
                             "granular_scopes": [{"scope": "pages_show_list", "target_ids": ["55"]}]}}
        if path.startswith("me/accounts"):
            return {"data": []}  # what Meta answered in the real test, although it gave the page
        if path.startswith("55?"):
            return {"access_token": KEY + "page", "instagram_business_account": {"id": "77"}}
        self.assertEqual((path, key), (instagram.query("77"), KEY + "page"))
        return answer((CLOSED, 0))

    def test_the_key_of_the_page_is_kept_because_it_does_not_end(self):
        self.lasts = 60 * 24 * HOUR
        with mock.patch.object(connect, "setting", lambda name: ""):
            mine, key, posts, ends, _ = connect.choose(KEY, NOW, self.ask)
        self.assertEqual((mine, key, len(posts), ends), ("77", KEY + "page", 1, 0))

    def test_a_key_that_ends_today_is_not_enough(self):
        self.lasts = HOUR
        with self.assertRaisesRegex(connect.Refused, "Extender"):
            connect.choose(KEY, NOW, self.ask)
        with self.assertRaisesRegex(connect.Refused, "no es una llave"):
            connect.choose("hola", NOW, self.ask)

    def test_the_other_settings_stay(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / ".env"
            path.write_text("# a note\nTRAMO_URL=x\nINSTAGRAM_ID=1\n", encoding="utf-8")
            connect.keep({"INSTAGRAM_ID": "2", "INSTAGRAM_TOKEN": "k"}, path)
            self.assertEqual(path.read_text(encoding="utf-8"), "# a note\nTRAMO_URL=x\nINSTAGRAM_ID=2\nINSTAGRAM_TOKEN=k\n")


if __name__ == "__main__":
    unittest.main()
