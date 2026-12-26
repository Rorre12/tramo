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
from tramo import claims, instagram, notices
from tramo.bot import Bot
from tramo.config import ROOT as FOLDER
from tramo.desk import Desk
from tramo.newsroom import Newsroom
from tramo.notices import board
from tramo.press import OUTLETS, marks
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
    """One post of the authority is enough to open a case, to change it and to end it."""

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

    def media(self, text, outlet="alerta"):
        """An outlet publishes something now."""
        at = self.clock.now()
        found = [{**{k: v for k, v in c.items() if k != "text"}, "marks": marks(c["text"])} for c in claims.read("", text, at, TRIPS)]
        self.store.add_article({"key": f"{OUTLETS[outlet].url}{at}", "outlet": outlet, "title": text[:50], "at": at, "claims": found, "marks": marks(text, 3)})
        done = [what for what, _ in self.desk.gather()]
        return done, board(self.store, TRIPS, at)["events"]

    def test_a_stretch_is_published_as_a_stretch_until_somebody_gives_the_place(self):
        event, = self.says(STRETCH)
        self.assertEqual((event["status"], event["vague"]), ("closed", True))
        self.assertIn("Todavía no se sabe el punto exacto.", event["text"])
        self.assertIsNotNone(event["km_to"])
        self.assertTrue(self.desk.hunting())
        self.clock.time += HOUR
        done, (event,) = self.media("Cierre total por inundación en el kilómetro 70 de la carretera Pichucalco-Teapa, informó Protección Civil.")
        self.assertEqual((done, event["vague"], event["km_from"], event["km_to"]), (["complete"], False, 70, None))
        self.assertIn("El lugar exacto lo da Alerta Chiapas.", event["text"])
        self.assertEqual(event["source"], "Protección Civil Chiapas")

    def test_many_kilometres_are_a_stretch(self):
        event, = self.says("Cierre total del km 60 al km 86 de la carretera Pichucalco–Ixtacomitán por derrumbes.")
        self.assertEqual((event["km_from"], event["km_to"], event["vague"]), (60, 86, True))

    def test_without_any_place_it_waits_and_the_media_complete_it(self):
        self.assertEqual(self.says("Cierre total por un hundimiento en un tramo carretero de Ixtacomitán."), [])
        self.assertEqual(len(self.store.open_drafts()), 1)
        _, (event,) = self.media("Un hundimiento tiene cerrada la carretera en el km 86+400, entre Pichucalco e Ixtacomitán, dijo Protección Civil.")
        self.assertEqual((event["km_from"], event["source"], self.store.open_drafts()), (86.4, "Protección Civil Chiapas", []))

    def test_a_whole_case_from_the_tree_to_the_end(self):
        km = "en el km 86+400 de la carretera Pichucalco–Ixtacomitán"
        told = []
        for text, status, causes, working in (
                (f"🚨 Cierre total por la caída de un árbol {km}.", "closed", "un árbol caído", False),
                (f"Personal de Protección Civil realiza trabajos de retiro del árbol caído {km}. El paso continúa cerrado.", "closed", "un árbol caído", True),
                (f"⚠️ Se reporta un derrumbe {km}, el paso sigue cerrado.", "closed", "un derrumbe", False),
                (f"Ya hay paso en un solo carril {km}. Continúan los trabajos de limpieza.", "one_lane", "un derrumbe", True),
                (f"✅ Vía liberada {km}.", "open", None, False)):
            self.clock.time += HOUR
            event, = self.says(text, -(self.clock.time - NOW) / HOUR)
            told.append(len(self.to(1)))
            self.assertEqual((event["status"], event["working"], event["km_from"]), (status, working, 86.4), text)
            self.assertIn(causes or "Volvió a haber paso", event["text"])
        self.assertEqual(len(event["history"]), 4)
        self.assertEqual(told, [1, 1, 2, 3, 4])  # that they already work there is seen in the page, and interrupts nobody
        self.assertEqual((self.store.open_drafts(), len(self.to(7))), ([], 4))

    def test_its_end_is_of_the_case_that_it_names(self):
        self.says(CLOSED)
        self.says("Cierre total por un derrumbe en el km 150 de la carretera federal 195.")
        self.clock.time += HOUR
        events = self.says("✅ Reabierta la circulación en el km 150 de la carretera federal 195.", -1)
        self.assertEqual({e["km_from"]: e["status"] for e in events}, {86.4: "closed", 150: "open"})
        self.assertEqual(len(self.says("Se liberó el paso en el camino rural a la comunidad El Porvenir, en Pichucalco.", -1)), 2)
        self.assertEqual([e["status"] for e in self.says("Se liberó el paso en el camino rural a la comunidad El Porvenir, en Pichucalco.", -1) if e["km_from"] == 86.4], ["closed"])

    def test_the_media_are_late(self):
        self.says(CLOSED)
        self.clock.time += HOUR
        self.says(OPEN, -1)
        self.clock.time += HOUR
        for outlet in ("alerta", "orbe", "diario"):  # they tell the closure when it is already over
            done, (event,) = self.media("Un hundimiento tiene cerrado el km 86+400 entre Pichucalco e Ixtacomitán, dijo Protección Civil.", outlet)
            self.assertEqual((done, event["status"]), ([], "open"), outlet)

    def test_a_road_that_the_map_does_not_have_is_not_the_one_that_passes_near(self):
        for text in ("Cierre total por un derrumbe en el tramo carretero Xochimilco–Plan de Ayala, en Ostuacán.",
                     "Un deslave dejó un solo carril en el tramo municipal a la comunidad Unión Nueva, en Rayón."):
            self.assertEqual(self.says(text), [], text)

    def test_to_contradict_the_authority_takes_one_more(self):
        km = "en el km 86+400 entre Pichucalco e Ixtacomitán"
        self.says(ONE_LANE)
        self.clock.time += 3 * HOUR
        states = [self.media(text, outlet)[1][0]["status"] for outlet, text in (
            ("alerta", f"Protección Civil informó del cierre total {km} por un derrumbe."), ("orbe", f"Un derrumbe mantiene cerrado el paso {km}, dio a conocer Protección Civil del estado."),
            ("diario", f"Automovilistas esperan {km}: la carretera está cerrada tras caer piedras, según Protección Civil."))]
        self.assertEqual(states, ["one_lane", "one_lane", "closed"])

    def test_the_authority_decides_although_it_is_read_later(self):
        for outlet, text in (("alerta", "Protección Civil informó del cierre total en el km 86+400 entre Pichucalco e Ixtacomitán por un hundimiento."),
                             ("orbe", "Un hundimiento mantiene sin paso el km 86+400 entre Pichucalco e Ixtacomitán, dio a conocer Protección Civil del estado.")):
            _, events = self.media(text, outlet)
        self.assertEqual([e["status"] for e in events], ["closed"])
        event, = self.says(OPEN, .1)
        self.assertEqual((event["status"], event["source"]), ("open", "Protección Civil Chiapas"))

    def test_the_media_confirm_a_case(self):
        self.says(CLOSED)
        self.clock.time += HOUR
        done, (event,) = self.media("Un hundimiento tiene cerrado el km 86+400 entre Pichucalco e Ixtacomitán, dijo Protección Civil.")
        self.assertEqual((done, [v["name"] for v in event["voices"]]), (["backed"], ["Protección Civil Chiapas", "Alerta Chiapas"]))
        self.assertEqual(len(self.to(1)), 1)  # who travels already knows it
        self.assertIn("Alerta Chiapas dice lo mismo. Cierre total", self.to(7)[-1])
        done, _ = self.media("Sigue cerrada por un hundimiento la carretera en el km 86+400 entre Pichucalco e Ixtacomitán, informó Protección Civil.", "orbe")
        self.assertEqual((done, len(self.to(7))), ([], 2))  # one more says nothing new

    def test_the_first_real_case(self):
        """25 December 2026: only a landmark that no map has, and an outlet that tells the rest twelve minutes later."""
        event, = self.says("🚧 Cierre total en la carretera Pichucalco–Solosuchiapa, a la altura de Rancho de Don Germán, por un derrumbe. Eviten la zona.")
        self.assertEqual((event["status"], event["vague"], event["near"], event["where"]), ("closed", True, "Rancho de Don Germán", "Federal 195, entre Pichucalco y Solosuchiapa"))
        self.assertEqual(event["text"], "Cierre total por un derrumbe, cerca de Rancho de Don Germán, según Protección Civil Chiapas. Todavía no se sabe el punto exacto.")
        self.assertIsNone(event["reach"])  # to close 24 km would leave far who is not
        self.assertEqual(self.desk.shut(), {})  # and the traffic of its middle says nothing
        first = self.to(1)[-1]
        self.assertIn("Sin hora de reapertura", first)
        self.assertNotIn("Vale hasta", first)
        self.clock.time += HOUR / 5
        done, (event,) = self.media("Un cerro se vino abajo y dejó bloqueada la carretera Pichucalco–Solosuchiapa, a la altura del rancho conocido como Don Germán. "
                                    "Todavía se escuchan ruidos, lo que hace temer nuevos desprendimientos, dijo Protección Civil. Ya hay maquinaria pesada en el lugar, pero los trabajos "
                                    "para retirar las rocas fueron programados para las primeras horas de mañana. Queda prohibido cruzar con vehículos e incluso a pie.", "diario")
        self.assertEqual((done, event["working"], event["vague"], len(event["history"])), (["complete"], False, True, 1))
        self.assertIn("Diario de Chiapas agrega que no se puede cruzar ni a pie, puede caer más material y la limpieza empezaría el 9 de diciembre temprano.", event["text"])
        self.assertEqual([v["name"] for v in event["voices"]], ["Protección Civil Chiapas", "Diario de Chiapas"])
        self.assertEqual((event["published_at"], event["heard_at"]), (NOW, NOW + HOUR / 5))
        self.assertEqual((len(self.to(1)), len(self.to(7))), (2, 2))
        self.assertTrue(self.to(1)[-1].startswith("Ya hay más información de este aviso."))
        self.assertTrue(self.to(7)[-1].startswith("Ya tengo más información. Cierre total: Federal 195"))
        self.assertEqual(self.desk.gather(), [])
        read = self.store.articles(0)  # with new road data everything is read again, and this is still the same case
        self.store.drop_articles(float("inf"))
        for article in read:
            self.store.add_article(article)
        self.assertEqual((self.desk.gather(), len(self.store.events()), len(self.to(1))), ([], 1, 2))
        self.store.toggle(2, "pichucalco")
        self.bot._tell_now(2, "pichucalco")
        self.assertNotIn("Ya hay más información", self.to(2)[-1])  # for who arrives now it is the first one
        self.clock.time += 10 * HOUR  # what Civil Protection says after it still decides
        event, = self.says("✅ Reabierta la circulación en la carretera Pichucalco–Solosuchiapa.", -(self.clock.time - NOW) / HOUR)
        self.assertEqual((event["status"], event["text"]), ("open", "Volvió a haber paso, según Protección Civil Chiapas."))

    def test_the_article_of_a_name_is_kept(self):
        self.assertEqual("La Ventana", claims.spelled("ventana", "Caída de rocas a la altura de La Ventana."))
        self.assertEqual("Rancho San José", claims.spelled("rancho san jose", "Un derrumbe cerca del rancho San José."))
        self.assertEqual("Ventana", claims.spelled("ventana", "DERRUMBE A LA ALTURA DE LA VENTANA"))

    def test_what_else_a_text_warns_of(self):
        def kinds(text, hour=20):
            return [n["kind"] + n.get("day", "")[-3:] for n in claims.notes(text, NOW - 9 * HOUR + hour * HOUR)]
        for text, found in (("Queda prohibido el paso de vehículos y a pie.", ["foot"]), ("No se puede pasar en auto, solo a pie.", []), ("La gente cruza a pie.", []),
                            ("Hay riesgo de nuevos deslizamientos.", ["falling"]), ("Se descarta riesgo de nuevos derrumbes.", []), ("Trabajan para evitar nuevos derrumbes.", []),
                            ("La limpieza iniciará a primera hora.", ["later-09"]), ("Las labores se reanudarán a primera hora de hoy.", ["later-08"]),
                            ("Desde las primeras horas iniciaron los trabajos de limpieza.", []), ("El festival iniciará a primera hora.", [])):
            with self.subTest(text):
                self.assertEqual(kinds(text), found)
        self.assertEqual(kinds("La limpieza iniciará a primera hora.", 5), ["later-08"])
        self.assertEqual(claims.spelled("rancho san jose", "Cerca del Rancho San José hay un derrumbe"), "Rancho San José")

    def test_nobody_says_anything_more(self):
        self.says(CLOSED)
        states = []
        for hours in (11, 2, 70, 2):  # it lasts 12 hours, and three days without anybody who confirms it
            self.clock.time += hours * HOUR
            self.desk.gather()
            states.append([e["state"] for e in board(self.store, TRIPS, self.clock.now())["events"]])
        self.assertEqual(states, [["closed"], ["unconfirmed"], ["unconfirmed"], []])
        self.setUp()
        self.says(CLOSED)
        self.clock.time += 10 * HOUR
        event, = self.says("Continúa el cierre total en el km 86+400, tramo Pichucalco–Ixtacomitán.", -10)
        self.assertEqual(event["expires_at"], self.clock.time + 12 * HOUR)

    def test_what_was_over_before_reading_it_is_not_told(self):
        self.posts.insert(0, (CLOSED, 5))
        self.assertEqual(self.says(OPEN, 2), [])
        self.assertEqual(self.to(1), [])

    def test_the_event_goes_on_and_ends(self):
        self.says(CLOSED)
        self.clock.time += 3 * HOUR
        event, = self.says(ONE_LANE, -3)
        self.assertEqual((event["status"], len(event["history"])), ("one_lane", 1))
        self.clock.time += 3 * HOUR
        event, = self.says(OPEN, -6)
        self.assertEqual((event["status"], event["text"]), ("open", "Volvió a haber paso, según Protección Civil Chiapas."))
        self.assertEqual(self.store.open_drafts(), [])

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
        self.says(CLOSED)
        self.desk.alone = False
        self.clock.time += HOUR
        self.assertEqual(self.says(OPEN, -1)[0]["status"], "closed")  # also what changes a case
        self.assertIn("Reabierta", self.to(7)[-1])
        self.setUp()
        self.desk.alone = False
        self.assertEqual(self.says(CLOSED), [])
        self.assertEqual(len(self.store.open_drafts()), 1)

    def test_the_day_of_a_bulletin_does_not_hide_the_hour_of_a_post(self):
        post = instagram.understand({"text": CLOSED, "at": NOW - 2 * HOUR, "url": "https://www.instagram.com/p/a/"}, TRIPS)
        self.store.add_article({**post, "key": "https://proteccioncivil.chiapas.gob.mx/boletines/1", "outlet": "pc", "at": NOW})
        self.assertEqual(self.desk.gather()[0][0], "note")  # its page alone, that does not give the hour, is not enough
        self.assertEqual(len(self.says(CLOSED, 2)), 1)

    def test_an_editor_can_paste_a_post_of_instagram(self):
        for url in ("https://www.instagram.com/p/DgsNJ5pkQTH/", FACEBOOK):
            notices.check(draft(url=url), TRIPS, NOW)
        with self.assertRaises(notices.Rejected):
            notices.check(draft(url="https://notinstagram.com/p/a/"), TRIPS, NOW)


class Meta(unittest.TestCase):
    def test_it_asks_as_often_as_meta_allows(self):
        store, posts = Store(":memory:"), instagram.Posts("1", KEY)
        self.addCleanup(store.close)
        readers = Readers(store, TRIPS, StoppedClock(), lambda url: b"", posts)
        for said, calm, hurry in ((None, 45, 30), ('{"call_count": 12, "total_cputime": 0, "total_time": 60}', 90, 60), ('{"call_count": 80}', 180, 120), ('{"total_time": 97}', 600, 600)):
            posts._count({"X-App-Usage": said} if said else {})
            waits = []
            for readers.hurry in (lambda: False, lambda: True):
                waits.append(readers.pace())
            self.assertEqual(waits, [calm, hurry])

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
