"""What Civil Protection publishes: from its page to the trip and to Telegram."""
import json
import os
import re
import unittest
from datetime import datetime
from unittest import mock

from fastapi.testclient import TestClient

from tests.test_app import FACEBOOK, HOUR, NOW, ROAD, TRIPS, FakeTelegram, StoppedClock, forecast
from tramo import civil, config, sources
from tramo.bot import Bot
from tramo.posts import read_post
from tramo.readers import Readers
from tramo.server import create_app
from tramo.store import Store

# Bulletin 2026/040, of 8 December 2026: one sentence of advice and the one that names the damaged roads
ADVICE = "Exhortó a vigilar los ríos en Pichucalco, además de que seguirá reblandeciéndose la tierra con probables deslizamientos en la carretera."
DAMAGE = ("En cuanto a caminos se reportan deslizamientos en: carretera federal Zapotillo–Ixtacomitán; tramo "
          "Pichucalco–Ixtacomitán, Ixtapangajoya–Ranchería Primera Sección y Jana Segunda Sección.")
LINK = "https://proteccioncivil.chiapas.gob.mx/boletines/2026/040"
PAGE = (f'<h4>Comunicado # 040 | 2026-12-08</h4><p>Lluvias</p><div class="text-body-secondary"><p>{ADVICE}</p><p>{DAMAGE}</p></div>')
LIST = f'<a href="{LINK}" class="prensa-title" title="Lluvias">'
GAUGES = "".join(f'<div class="estacion-wrapper" data-id="{n}" data-name="x" data-rawname="X" data-city="{city}" data-status="loading">'
                 for n, city in ((1, "Ixhuatán"), (2, "Pichucalco"), (3, "el mojón"), (4, "Tuxtla Gutiérrez")))


def gauge(at, now=0.0, hour=0.0, day=0.0):
    return json.dumps({"sensors": [{"sensor_type": 365, "data": [{"temp_in": 77}]}, {"sensor_type": 43, "data": [
        {"ts": at, "rainfall_last_15_min_mm": now, "rainfall_last_60_min_mm": hour, "rainfall_last_24_hr_mm": day}]}]})


class Source:
    """The site of Civil Protection, with what each address answers."""

    def __init__(self, **gauges):
        self.asked, self.gauges = [], gauges

    def __call__(self, url):
        self.asked.append(url)
        if url.startswith(sources.STATION):
            answer = self.gauges[url.rsplit("/", 1)[1]]
            if isinstance(answer, Exception):
                raise answer
            return answer.encode()
        return {sources.BULLETINS: LIST, LINK: PAGE, sources.STATIONS: GAUGES}[url].encode()


class Civil(unittest.TestCase):
    def setUp(self):
        self.store, self.clock = Store(":memory:"), StoppedClock()
        self.addCleanup(self.store.close)
        self.way = TRIPS.usual("pichucalco")

    def readers(self, source):
        return Readers(self.store, TRIPS, self.clock, source)


class Bulletins(Civil):
    def test_only_what_happened_and_not_the_advice(self):
        self.assertEqual(sources.parse_bulletin(PAGE)["roads"], [DAMAGE])

    def test_a_town_is_not_a_street_nor_a_word(self):
        code = {name: TRIPS.by_id[name]["forecast"] for name in ("juarez", "reforma", "pichucalco")}
        self.assertEqual(civil.towns_in("Derrumbe en Juárez y en Pichucalco", TRIPS), [code["juarez"], code["pichucalco"]])
        self.assertEqual(civil.towns_in("Bache en la avenida Juárez, la reforma del puente y la escuela Benito Juárez de Tuxtla Gutiérrez", TRIPS), [])
        self.assertEqual(civil.towns_in("Cierre en Reforma", TRIPS), [code["reforma"]])

    def test_it_is_quoted_on_the_trips_that_pass_there_while_it_is_news(self):
        readers = self.readers(Source())
        readers.check("bulletins")
        told, = civil.said(readers.bulletins, TRIPS, [self.way], NOW)
        self.assertEqual((told["towns"], told["quotes"], told["url"]), (["Ixtacomitán", "Pichucalco"], [DAMAGE], LINK))
        self.assertEqual(civil.said(readers.bulletins, TRIPS, TRIPS.options("tapachula"), NOW), [])
        self.assertEqual(len(civil.said(readers.bulletins, TRIPS, [self.way], NOW + 3 * 24 * HOUR)), 1)
        self.assertEqual(civil.said(readers.bulletins, TRIPS, [self.way], NOW + 4 * 24 * HOUR), [])

    def test_each_bulletin_is_read_once_also_after_a_restart(self):
        source = Source()
        self.readers(source).check("bulletins")
        again = self.readers(source)
        again.check("bulletins")
        self.assertEqual(source.asked.count(LINK), 1)
        self.assertEqual([b["id"] for b in again.bulletins], ["2026/040"])
        self.assertEqual(len(self.store.open_drafts()), 1)  # and it also waits for the editor

    def test_it_never_changes_the_state_of_the_road(self):
        readers = self.readers(Source())
        readers.check("bulletins")
        app = create_app(self.store, "", readers=readers, background=False, trips=TRIPS)
        with mock.patch.object(config.Clock, "now", lambda _: NOW):
            web = TestClient(app)
            board, way = web.get("/api/board").json(), web.get("/api/trips/pichucalco").json()["ways"][0]
        self.assertEqual((board["events"], way["state"]), ([], "none"))
        self.assertEqual(board["bulletins"], [{"title": "Lluvias", "date": "2026-12-08", "url": LINK}])
        self.assertEqual(way["said"][0]["towns"], ["Ixtacomitán", "Pichucalco"])


class Stations(Civil):
    def test_the_rain_of_now_in_the_order_of_the_way(self):
        readers = self.readers(Source(**{"1": gauge(NOW - 300, 4, 12.4, 60), "2": gauge(NOW - 300), "4": gauge(NOW - 5 * HOUR, 9, 9, 9)}))
        readers.check("stations")
        found = civil.rain_on(self.way, readers.stations, TRIPS, NOW)
        self.assertEqual([(s["name"], s["hour_mm"], s["day_mm"]) for s in found], [("Ixhuatán", 12.4, 60), ("Pichucalco", 0, 0)])
        self.assertEqual(civil.rain_on(self.way, readers.stations, TRIPS, NOW + HOUR), [])  # an old zero is not a dry road

    def test_one_that_is_off_is_asked_now_and_then(self):
        source = Source(**{"1": gauge(NOW - 300), "2": gauge(NOW - 90 * 24 * HOUR), "4": '{"sensors": []}'})
        readers = self.readers(source)
        for _ in range(3):
            readers.check("stations")
            self.clock.time += HOUR
        asked = [url.rsplit("/", 1)[1] for url in source.asked if url.startswith(sources.STATION)]
        self.assertEqual({n: asked.count(n) for n in "124"}, {"1": 3, "2": 1, "4": 1})
        self.assertEqual(source.asked.count(sources.STATIONS), 1)

    def test_one_that_fails_does_not_stop_the_others_but_the_server_does(self):
        off = OSError("no network")
        readers = self.readers(Source(**{"1": off, "2": gauge(NOW - 300, 1, 1, 1), "4": gauge(NOW)}))
        readers.check("stations")
        self.assertEqual([s["name"] for s in civil.rain_on(self.way, readers.stations, TRIPS, NOW)], ["Tuxtla", "Pichucalco"])
        self.assertIsNone(readers.state()["stations"]["error"])
        broken = self.readers(Source(**{"1": off, "2": off, "4": off}))
        with self.assertLogs("tramo.readers", "WARNING"):
            broken.check("stations")
        self.assertTrue(broken.state()["stations"]["error"])

    def test_a_page_without_stations_has_changed(self):
        with self.assertRaises(sources.SourceChanged):
            sources.parse_station_list("<html>mantenimiento</html>")
        with self.assertRaises(sources.SourceChanged):
            sources.parse_station("<html>")


class ToldByTelegram(Civil):
    def setUp(self):
        super().setUp()
        self.found = self.readers(Source(**{"1": gauge(NOW - 300, 4, 12.4, 60), "2": gauge(NOW - 300), "4": gauge(NOW)}))
        self.found.check("bulletins", "stations")
        self.bot = Bot(self.store, TRIPS, api=FakeTelegram(broken={7}, blocked={8}), clock=self.clock)
        self.bot.outlook = lambda: {"hours": forecast(), "front": None, "sources": None,
                                    "bulletins": self.found.bulletins, "stations": self.found.stations}

    def test_once_to_whoever_takes_that_way(self):
        self.store.toggle(1, "pichucalco"), self.store.toggle(1, "ixtacomitan"), self.store.toggle(2, "tapachula")
        self.store.add_departure(3, "pichucalco", NOW + HOUR, NOW + 6 * HOUR, NOW)
        for _ in range(3):
            self.bot.tell_bulletins()
        told = dict(self.bot.api.sent)
        self.assertEqual((sorted(told), len(self.bot.api.sent)), ([1, 3], 2))
        for part in ("(8 dic)", "Ixtacomitán y Pichucalco", "Pichucalco e Ixtacomitán" if "e Ix" in told[1] else "en tu camino a", DAMAGE, LINK,
                     "ni dice cómo está el camino en este momento"):
            self.assertIn(part, told[1])

    def test_a_failure_is_tried_again_and_who_blocked_the_bot_is_forgotten(self):
        self.store.toggle(7, "pichucalco"), self.store.toggle(8, "pichucalco")
        with self.assertLogs("tramo.bot", "WARNING"):
            self.bot.tell_bulletins()
        self.assertEqual(self.store.trips_of(8), set())
        self.bot.api.broken = ()
        self.bot.tell_bulletins()
        self.assertEqual([chat for chat, _ in self.bot.api.sent], [7])

    def test_the_message_before_leaving_says_the_rain_of_now(self):
        soon, later = (self.bot.note({"trip": "pichucalco", "leave_at": at, "until": at + 5 * HOUR, "write_at": NOW}, NOW)[0]
                       for at in (NOW + HOUR, NOW + 20 * HOUR))
        self.assertIn("la estación de Protección Civil en Ixhuatán mide lluvia: 12.4 mm en la última hora.", soon)
        self.assertNotIn("Ahora mismo", later)
        for text in (soon, later, self.bot.state({"pichucalco"})):
            self.assertIn(f"en su comunicado del 8 dic, por daños en caminos: {LINK}", text)


class PastedPosts(unittest.TestCase):
    """The editor pastes what an authority wrote and the form fills itself."""

    def test_the_closure_of_8_december(self):
        found = read_post("Cierre total a la circulación en el km 86+400, tramo Pichucalco-Ixtacomitán, a la altura de "
                          f"Quinta Amparito. {FACEBOOK}", TRIPS, NOW)
        self.assertEqual({k: found[k] for k in ("section", "km_from", "status", "url")},
                         {"section": ROAD, "km_from": 86.4, "status": "closed", "url": FACEBOOK})
        self.assertNotIn("https", found["text"])

    def test_the_end_of_a_closure_is_not_a_closure(self):
        for text, status in (("Se reabre la circulación tras el cierre total en la carretera federal 195, km 87", "open"),
                             ("Paso provisional en un solo carril en la federal 195, km 87", "one_lane"),
                             ("Extreme precauciones por neblina en la federal 195 km 150", "caution")):
            found = read_post(text, TRIPS, NOW)
            self.assertEqual((found["status"], found["section"]), (status, ROAD))

    def test_a_stretch(self):
        found = read_post("Cierre en la carretera 195 del km 86+400 al 87+200", TRIPS, NOW)
        self.assertEqual((found["km_from"], found["km_to"]), (86.4, 87.2))

    def test_what_is_not_there_is_not_invented(self):
        self.assertEqual(set(read_post("Feliz Navidad a todas las familias", TRIPS, NOW)), {"text"})
        self.assertNotIn("section", read_post("Derrumbe en la federal 195, km 900", TRIPS, NOW))
        self.assertNotIn("km_from", read_post("Derrumbe en la federal 195", TRIPS, NOW))

    def test_only_the_editor_can_use_it(self):
        web = TestClient(create_app(Store(":memory:"), "secret", background=False, trips=TRIPS))
        self.assertEqual(web.post("/api/editor/read", json={"text": "x"}).status_code, 401)


class OnTheInternet(unittest.TestCase):
    def web(self, base):
        return TestClient(create_app(Store(":memory:"), "secret", background=False, trips=TRIPS), base_url=base)

    def test_with_https_the_session_and_the_page_ask_for_it(self):
        safe, home = (self.web(base).post("/api/login", json={"password": "secret"}) for base in ("https://tramo.test", "http://127.0.0.1"))
        self.assertIn("Secure", safe.headers["set-cookie"])
        self.assertNotIn("Secure", home.headers["set-cookie"])
        self.assertEqual((safe.headers.get("strict-transport-security"), home.headers.get("strict-transport-security")), ("max-age=31536000", None))

    def test_its_address(self):
        with mock.patch.dict(os.environ, {"RAILWAY_PUBLIC_DOMAIN": "tramo.example"}), mock.patch.object(config, "ROOT", config.ROOT / "none"):
            self.assertEqual(config.address(), "https://tramo.example")
            with mock.patch.dict(os.environ, {"TRAMO_URL": "https://otra.example/"}):
                self.assertEqual(config.address(), "https://otra.example")


if __name__ == "__main__":
    unittest.main()
