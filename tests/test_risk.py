"""What exactly happened, how dangerous it is and for how long a notice says something of now.

The posts are made up: they have the shape of the real ones, and not their words.
"""
import unittest

from tests import test_instagram
from tests.test_app import HOUR, NOW, TRIPS
from tests.test_instagram import CLOSED
from tramo import cause, claims
from tramo.notices import board

WHERE = "en el kilómetro 4 de la autopista Arriaga–Ocozocoautla"
KM = "en el km 86+400 de la carretera Pichucalco–Ixtacomitán"
GRASS = f"""🚨 AVISO | INCENDIO DE PASTIZAL

Hay un incendio de pastizal {WHERE}. El personal realiza labores de combate y control del incendio.

⚠️ Por la densidad del humo, el tránsito se mantiene de manera intermitente."""


def read(text):
    claim, = claims.read("", text, NOW, TRIPS)
    return claim


class Causes(unittest.TestCase):
    def test_the_cause_as_exactly_as_it_is_told(self):
        for text, said in ((f"Cierre total {KM} por un incendio forestal.", "un incendio forestal"), (f"Cierre total {KM} por el incendio de un tractocamión.", "el incendio de un vehículo"),
                           (f"Cierre total {KM} por un incendio.", "un incendio"), (f"Cierre total {KM} por un derrame de diésel.", "un derrame"), (f"Cierre total {KM} por un accidente.", "un accidente"),
                           (f"Cierre total {KM} por la volcadura de un camión.", "una volcadura"), (f"Cierre total {KM} por el choque de dos autos.", "un choque"), (f"Cierre total {KM} por caída de rocas.", "la caída de rocas"),
                           (f"Cierre total {KM} por un derrumbe con caída de rocas.", "un derrumbe"), (f"Cierre total {KM} por un socavón.", "un socavón"), (f"Cierre total {KM} por un encharcamiento.", "un encharcamiento"),
                           (f"Cierre total {KM} por inundación y encharcamientos.", "una inundación")):
            with self.subTest(text):
                claim = read(text)
                self.assertEqual(cause.because(claim["causes"][0], claim["kinds"]), said)

    def test_a_grass_fire_is_not_a_spill_nor_a_crash(self):
        claim = read(GRASS + " Acudió una pipa de agua para atender el siniestro.")
        self.assertEqual((claim["status"], claim["causes"], claim["kinds"], claim["flow"], claim["working"]), ("one_lane", ["fire"], ["grass", "smoke"], "stop_go", True))

    def test_how_the_cars_go_by(self):
        for text, flow in (("Hay paso en un solo carril", "lane"), ("El tránsito es intermitente en un carril", "lane"), ("Hay paso alternado", "turns"), ("Hay cierre parcial de la carretera", "partial")):
            with self.subTest(text):
                self.assertEqual(read(f"{text} {KM} por un derrumbe.")["flow"], flow)

    def test_a_fire_is_out_only_when_it_is(self):
        def out(text):
            return [n["kind"] for n in claims.notes(text, NOW)] == ["out"]
        for text in ("El incendio fue sofocado.", "Personal liquidó el incendio.", "Lograron controlar y apagar el fuego.", "El incendio quedó totalmente extinguido."):
            self.assertTrue(out(text), text)
        for text in ("Realizan labores de combate y liquidación del incendio.", "Habrá paso hasta que el incendio sea sofocado.", "El incendio aún no ha sido apagado.", "Continúan los trabajos para sofocar el incendio."):
            self.assertFalse(out(text), text)

    def test_how_long_it_is_good_for(self):
        self.assertEqual([cause.lasts(*what) for what in (("one_lane", ["fire"]), ("one_lane", ["fire"], [{"kind": "out"}]), ("closed", ["fire"]), ("one_lane", ["slide"]), ("one_lane", ["crash", "spill"]), ("one_lane", []))],
                         [4, 2, 12, 12, 12, 12])


class Danger(test_instagram.Posts):
    def risk(self):
        event, = board(self.store, TRIPS, self.clock.now())["events"]
        return event["risk"]

    def later(self, text, hours=1):
        self.clock.time += hours * HOUR
        return self.says(text, -(self.clock.time - NOW) / HOUR)[0]

    def test_smoke_of_a_grass_fire(self):
        """29 December 2026: it said one lane and "a spill or a fire", and it looked as bad as a landslide."""
        self.store.toggle(1, "arriaga")
        event, = self.says(GRASS)
        self.assertEqual((event["status_text"], event["text"]), ("Paso intermitente", "Paso intermitente por el humo de un incendio de pastizal, según Protección Civil Chiapas. Ya trabajan en el lugar."))
        self.assertEqual((event["risk"]["level"], event["risk"]["why"], event["passing"]), ("low", ["incendio de pastizal", "humo en la vía", "hay paso intermitente"], True))
        self.assertIn("\nRiesgo bajo: incendio de pastizal, humo en la vía, hay paso intermitente.\n", self.to(1)[-1])
        event = self.later(f"Personal liquidó en su totalidad el incendio de pastizal {WHERE}.")
        self.assertTrue(event["text"].endswith("Ya apagaron el incendio."), event["text"])
        self.assertEqual((event["status"], event["risk"]["why"]), ("one_lane", ["incendio de pastizal", "ya lo apagaron", "hay paso intermitente"]))  # out is not open: nobody said it
        self.clock.time += 2.1 * HOUR
        self.bot.tell_silence()
        self.assertIn("Puede que ya haya terminado, pero nadie lo ha dicho.", self.to(1)[-1])
        self.assertEqual(board(self.store, TRIPS, self.clock.now())["events"][0]["state"], "unconfirmed")
        self.clock.time += 6 * HOUR
        self.assertEqual(board(self.store, TRIPS, self.clock.now())["events"], [])

    def test_a_closure_never_passes_by_itself(self):
        event, = self.says(f"Cierre total {WHERE} por un incendio de pastizal.")
        self.assertEqual((event["passing"], event["risk"]["level"], round((event["expires_at"] - event["published_at"]) / HOUR)), (False, "medium", 12))
        self.clock.time += 40 * HOUR
        self.assertEqual(len(board(self.store, TRIPS, self.clock.now())["events"]), 1)

    def test_one_outlet_alone_does_not_raise_it(self):
        self.says(f"Paso en un carril {KM} por un derrumbe.")
        self.assertEqual(self.risk()["level"], "medium")
        news = f"Sigue el paso en un solo carril {KM} por un derrumbe. Siguen cayendo rocas."
        self.clock.time += HOUR
        self.media(news)
        self.assertEqual((self.risk()["level"], "sigue cayendo material" in self.risk()["why"]), ("medium", False))
        self.clock.time += HOUR
        self.media(f"Un carril abierto por el derrumbe {KM}: todavía cayendo material, dicen vecinos, aun caen piedras y siguen cayendo rocas.", "orbe")
        self.assertEqual((self.risk()["level"], self.risk()["why"]), ("high", ["derrumbe", "sigue cayendo material", "hay paso en un carril"]))
        self.assertEqual(self.risk()["by"][0], "Protección Civil Chiapas")
        self.assertEqual(len(self.risk()["by"]), 3)

    def test_one_that_quotes_the_authority_does(self):
        self.says(f"Paso en un carril {KM} por un derrumbe.")
        self.clock.time += HOUR
        self.media(f"Protección Civil informó que sigue el paso en un solo carril {KM} por un derrumbe. Siguen cayendo rocas.")
        self.assertEqual(self.risk()["level"], "high")

    def test_it_does_not_forget_while_everything_is_read_again(self):
        self.says(f"Cierre total {KM} por un derrumbe.")
        self.clock.time += HOUR
        self.media(f"Protección Civil informó que sigue el cierre total {KM} por un derrumbe. No se puede cruzar ni a pie y hay riesgo de nuevos derrumbes.")
        before = self.risk()
        self.assertEqual(before["why"], ["derrumbe", "puede caer más material", "no se cruza ni a pie", "no hay paso"])
        self.store.drop_articles(float("inf"))
        self.assertEqual(self.risk(), before)

    def test_the_media_say_what_the_authority_does_not(self):
        self.says(f"Cierre total {KM} por un accidente.")
        self.clock.time += HOUR
        done, (event,) = self.media(f"Cierre total {KM} por la volcadura de un camión, informó Protección Civil.")
        self.assertEqual((done, event["text"]), (["complete"], "Cierre total por una volcadura, según Protección Civil Chiapas."))

    def test_the_same_post_understood_better_is_corrected_in_silence(self):
        self.store.toggle(1, "arriaga")
        self.says(GRASS)
        with self.store._db as db:  # as it was saved before 29 December
            db.execute("""UPDATE notices SET text = 'Paso en un carril por un derrame o un incendio, según Protección Civil Chiapas.', extra = '{"auto": true, "causes": ["spill"]}', expires_at = expires_at + 28800""")
        self.store.drop_articles(float("inf"))
        self.clock.time += 6 * HOUR
        told = len(self.api.sent)
        self.readers.check("instagram")
        event, = board(self.store, TRIPS, self.clock.now())["events"]
        self.assertEqual((event["status_text"], event["state"], event["published_at"]), ("Paso intermitente", "unconfirmed", NOW))
        self.assertEqual(len(self.api.sent), told)
        self.readers.check("instagram")
        self.assertEqual(len(self.store.events()[0]), 2)

    def test_a_closed_road_without_more_is_medium_and_an_open_one_has_none(self):
        self.says(f"Cierre total {KM}.")
        self.assertEqual((self.risk()["level"], self.risk()["why"]), ("medium", ["no hay paso"]))
        self.later(f"✅ Reabierta la circulación {KM}.")
        self.assertIsNone(self.risk())

    def test_it_does_not_calm_anybody_without_a_reason(self):
        event, = self.says(f"Paso en un solo carril {KM}.")
        self.assertIsNone(event["risk"])
        for text in (f"Paso en un solo carril {WHERE} por caída de rocas.", "Paso en un solo carril en el km 150 de la autopista Las Choapas–Ocozocoautla por un socavón."):
            self.assertEqual(self.later(text)["risk"]["level"], "medium", text)

    def test_a_road_that_sank_is_high(self):
        self.says(CLOSED)
        self.assertEqual(self.risk()["level"], "high")


for name in dir(test_instagram.Posts):  # the tests of the class that lends its tools run in their own file
    if name.startswith("test_"):
        setattr(Danger, name, None)

if __name__ == "__main__":
    unittest.main()
