"""Before, now and later: a text of today that tells yesterday's closure, one that announces tomorrow's, and the long
silences, that look like an open road.

The sentences are made up: they have the shape of the real ones, and not their words.
"""
import unittest

from tests import test_instagram
from tests.test_app import HOUR, NOW, TRIPS
from tests.test_instagram import CLOSED
from tramo import claims

KM = "en el km 86+400 de la carretera Pichucalco–Ixtacomitán"  # NOW is Tuesday 8 December 2026, 9 in the morning


def said(text, title="", at=NOW):
    return [claim["status"] for claim in claims.read(title, text, at, TRIPS)]


class Reading(unittest.TestCase):
    def all_say(self, status, *texts):
        for text in texts:
            with self.subTest(text):
                self.assertEqual(said(text.format(km=KM)), [status] if status else [])

    def test_what_is_so_now(self):
        self.all_say("closed", "Un derrumbe cerró la circulación {km}.", "La carretera permanece cerrada {km} desde el pasado viernes.", "Suman tres días sin paso {km} por un derrumbe.",
                     "El paso seguirá cerrado {km} hasta nuevo aviso.", "Los autos no pueden cruzar {km} por un derrumbe.", "Es imposible transitar {km} por el lodo.",
                     "Tras unas horas abierta, se volvió a cerrar la carretera {km}.", "Limpiaron un carril, pero se mantiene el cierre preventivo {km}.",
                     "Hace dos días un derrumbe cerró la carretera {km} y todavía no hay paso.", "Piedras cubrieron ambos carriles {km} esta madrugada.")
        self.all_say("one_lane", "Ya se puede pasar por un carril {km}.")
        self.all_say("open", "Abrieron la circulación {km}.", "Ya se puede circular con normalidad {km}.", "Terminó el bloqueo {km}.")

    def test_what_is_over(self):
        self.all_say(None, "La carretera estuvo cerrada seis horas {km} por un accidente.", "El bloqueo {km} duró cuatro horas.", "El derrumbe mantuvo sin paso la carretera {km} toda la noche.",
                     "El año pasado un derrumbe cerró la carretera {km}.", "En aquella ocasión quedó cerrada la carretera {km}.", "La semana pasada bloquearon la carretera {km}.",
                     "Un grupo mantenía un bloqueo {km} cuando llegó la policía.", "Pobladores bloquearon la carretera {km} durante cinco horas.")

    def test_what_is_still_to_come(self):
        self.all_say(None, "Mañana será cerrada la carretera {km} por obras.", "La carretera estará cerrada {km} el próximo jueves.", "Cerrarán la carretera {km} de 8 a 14 horas por obras.",
                     "La policía evitó un bloqueo {km}.", "¿Está cerrada la carretera {km}?", "El accidente fue en una curva cerrada {km}.")

    def test_a_chronicle_of_what_was(self):
        """28 December 2026: it told in the past a closure that nobody had said how it was, and it made the notice last more."""
        tale = "Tres pueblos estuvieron incomunicados dos días por un derrumbe en Ixtacomitán.El bloqueo de la vía ocurrió " + KM + ", donde una roca impidió el paso a los vehículos."
        self.assertEqual(said(tale, "Un derrumbe afectó a tres pueblos"), [])
        self.assertEqual(said(tale.replace("dos días", "dos días en esta zona de Pueblo Nuevo")), [])  # neither "está" nor something new
        self.assertEqual(said(tale + " La carretera sigue cerrada."), ["closed"])

    def test_the_day_of_which_it_speaks(self):
        def day(text, at=NOW):
            claim, = claims.read("", text.format(km=KM), at, TRIPS)
            return claim["as_of"], round((at - claims.how_it_was(claim, at)) / HOUR)
        self.assertEqual(day("Ayer un derrumbe cerró la carretera {km}."), ("2026-12-07", 9))  # the last that is known is of the end of yesterday
        self.assertEqual(day("El domingo un derrumbe cerró la carretera {km}."), ("2026-12-06", 33))
        self.assertEqual(day("Hace dos días un derrumbe cerró la carretera {km}."), ("2026-12-06", 33))
        self.assertEqual(day("La carretera sigue cerrada {km} desde ayer."), (None, 0))
        self.assertEqual(day("Un derrumbe cerró la carretera {km} esta mañana."), (None, 0))
        january = NOW + 26 * 24 * HOUR  # 3 January
        self.assertEqual(day("El 2 de enero un derrumbe cerró la carretera {km}.", january)[0], "2027-01-02")
        self.assertEqual(day("El 31 de diciembre un derrumbe cerró la carretera {km}.", january)[0], "2026-12-31")
        self.assertEqual(said(f"El 20 de noviembre un derrumbe cerró la carretera {KM}."), [])

    def test_a_town_with_the_name_of_a_day_is_not_a_date(self):
        for town in ("Tres de Marzo", "Flor de Mayo", "Veinte de Noviembre", "20 de Noviembre", "1 de Mayo"):
            with self.subTest(town):
                self.assertEqual(said(f"Un derrumbe cerró la carretera {KM}, cerca de la comunidad {town}."), ["closed"])
        self.assertEqual(said(f"A mediados de octubre un derrumbe cerró la carretera {KM}."), [])

    def test_a_blockade_is_not_a_protest_if_it_was_a_rock(self):
        claim, = claims.read("Un derrumbe corta la carretera", f"El bloqueo de la circulación es total {KM}.", NOW, TRIPS)
        self.assertEqual(claim["causes"], ["slide"])

    def test_what_else_a_text_warns_of(self):
        def notes(text):
            return [note["kind"] + note.get("day", "")[-3:] + ("*" if note.get("weather") else "") for note in claims.notes(text, NOW)]
        for text, found in (("Ya se limpió un carril.", ["lane"]), ("Terminó la labor para limpiar un carril.", ["lane"]), ("Hay desprendimiento constante de piedras.", ["rocks"]), ("Siguen cayendo rocas.", ["rocks"]),
                            ("El paso peatonal sigue cerrado.", ["foot"]), ("La apertura a vehículos ligeros dependerá del clima.", ["light*"]), ("Abrirán a autos compactos en cuanto sea seguro.", ["light"]),
                            ("Se espera reabrir la carretera el jueves.", ["opens-10"]), ("Se prevé la reapertura para el 12 de diciembre.", ["opens-12"]), ("Reabrirán el paso mañana.", ["opens-09"]),
                            ("Se espera reabrir la carretera pronto.", []), ("Se prevé lluvia para el jueves.", []), ("La carretera se abrió el lunes.", [])):
            with self.subTest(text):
                self.assertEqual(notes(text), found)


class Telling(test_instagram.Posts):
    """What a notice explains and what arrives to Telegram while a closure goes on."""

    def later(self, hours):
        self.clock.time += hours * HOUR
        self.bot.tell_silence()

    def again(self, text):
        return self.says(text, -(self.clock.time - NOW) / HOUR)[0]

    def test_it_explains_more_with_few_words(self):
        self.says(CLOSED)
        self.clock.time += HOUR
        self.media(f"Protección Civil dijo que sigue cerrada la carretera {KM} por un hundimiento y no se puede pasar ni a pie. Hay riesgo de nuevos derrumbes.")
        self.assertIn("Alerta Chiapas agrega que no se puede cruzar ni a pie y puede caer más material.", self.to(1)[-1])
        self.clock.time += 5 * HOUR
        event = self.again(f"Terminó el trabajo para habilitar un carril {KM}. Se mantiene el cierre preventivo por el desprendimiento constante de piedras. "
                           "La apertura a vehículos ligeros dependerá del clima.")
        self.assertEqual(event["status"], "closed")
        self.assertTrue(event["text"].endswith("según Protección Civil Chiapas. Ya limpiaron un carril, pero sigue cayendo material. Primero pasarían autos y camionetas, si el clima lo permite."), event["text"])
        self.assertTrue(self.to(1)[-1].startswith("Ya hay más información de este aviso."))
        self.assertNotIn("Cerrada desde", self.to(1)[-1])  # it is not so long ago
        self.clock.time += 2 * HOUR
        count = len(self.to(1))
        self.again(f"Continúa el cierre total {KM}. Siguen cayendo piedras.")
        self.assertEqual(len(self.to(1)), count)  # nothing new

    def test_a_closure_that_goes_on_is_told_after_some_hours(self):
        self.says(CLOSED)
        for hours, count in ((5, 1), (6, 1), (4, 2), (9, 2), (4, 3)):
            self.clock.time += hours * HOUR
            self.again(f"Continúa el cierre total {KM}, reporte de las {self.clock.time - NOW:.0f}.")
            self.assertEqual(len(self.to(1)), count, hours)
        last = self.to(1)[-1]
        self.assertTrue(last.startswith("Sigue cerrada.\n\nCierre total: "), last)
        self.assertIn("\nCerrada desde ayer, 9:00 a.m.\n", last)
        self.assertEqual(len(self.to(7)), 3)  # an editor that does not follow the trip: once a day
        self.assertTrue(self.to(7)[-1].startswith("Sigue igual. Cierre total"))

    def test_nobody_says_how_it_is_now(self):
        self.says(CLOSED)
        self.store.toggle(2, "palenque")
        self.later(11)
        self.assertEqual(len(self.to(1)), 1)
        self.later(1.1)
        self.assertEqual(len(self.to(1)), 2)
        self.assertTrue(self.to(1)[-1].startswith("Nadie ha confirmado que ya haya paso."))
        self.assertIn("Última noticia: Protección Civil Chiapas, hoy, 9:00 a.m.", self.to(1)[-1])
        self.assertIn("Puede seguir igual.", self.to(1)[-1])
        self.assertTrue(self.to(7)[-1].startswith("Nadie ha confirmado que ya haya paso."))  # the editors too, although they follow no trip
        self.assertNotIn("Tu viaje", self.to(7)[-1])
        self.later(1)
        self.assertEqual((len(self.to(1)), self.to(2)), (2, []))  # once, and to who had the notice
        self.store.toggle(3, "pichucalco")
        self.later(1)
        self.assertEqual(self.to(3), [])

    def test_an_end_leaves_no_silence(self):
        self.says(CLOSED)
        self.clock.time += HOUR
        self.again(f"✅ Reabierta la circulación {KM}.")
        self.later(20)
        self.assertEqual(len(self.to(1)), 2)

    def test_a_silence_that_does_not_arrive_is_tried_again(self):
        self.says(CLOSED)
        self.api.broken = (1,)
        self.later(12.1)
        self.api.broken = ()
        self.later(.1)
        self.assertEqual(len(self.to(1)), 2)

    def test_yesterday_is_not_now(self):
        """An article of today that tells the closure of yesterday, or that tells it as finished, does not make it last."""
        event, = self.says(CLOSED)
        self.clock.time += 10 * HOUR
        self.assertEqual(self.media(f"Tres pueblos estuvieron aislados dos días. La carretera estuvo cerrada {KM} por un hundimiento, informó Protección Civil.")[0], [])
        self.assertEqual(self.media(f"El lunes un hundimiento cerró la carretera {KM}, informó Protección Civil.", "orbe")[0], [])
        self.assertEqual(self.store.events()[0][0]["expires_at"], event["expires_at"])
        self.assertIn("renew", self.media(f"Sigue cerrada la carretera {KM} por un hundimiento, informó Protección Civil.", "diario")[0])


for name in dir(test_instagram.Posts):  # the tests of the class that lends its tools run in their own file
    if name.startswith("test_"):
        setattr(Telling, name, None)

if __name__ == "__main__":
    unittest.main()
