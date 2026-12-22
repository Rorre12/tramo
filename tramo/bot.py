"""The Telegram bot: say where you are going, follow the trip, report, leave."""
import logging
import threading

from tramo import reports, telegram
from tramo.config import Clock
from tramo.notices import STATE_TEXT, board, correction, message, spoken_way, spot

log = logging.getLogger("tramo.bot")
HELLO = ("Hola, soy Tramo. Escríbeme a dónde vas desde Tuxtla (por ejemplo: Palenque) y te digo qué "
         "avisos oficiales hay de esa carretera. Si sigues el viaje, te aviso cuando haya uno nuevo.\n\n"
         "Solo guardo el número de este chat, tus viajes y tus reportes. Con /baja lo borro todo.")
HELP = ("Escríbeme a dónde vas, por ejemplo: Palenque.\n\n/estado: cómo están tus viajes\n"
        "/viajes: buscar tu destino por región\n/reportar: contar cómo viste el camino\n"
        "/baja: dejar de recibir avisos y borrar tus datos")
COMMANDS = [("estado", "Cómo están tus viajes"), ("viajes", "Buscar tu destino por región"),
            ("reportar", "Contar cómo viste el camino"), ("baja", "Salir y borrar mis datos")]
SILENCE = ("Sin avisos no quiere decir que esté abierta. Antes de salir, confirma con Protección Civil.")


def rows(buttons, width=1):
    """[(text, data), ...] as a Telegram keyboard."""
    keys = [{"text": text, "callback_data": data} for text, data in buttons]
    return {"inline_keyboard": [keys[i:i + width] for i in range(0, len(keys), width)]}


class Bot:
    def __init__(self, store, trips, replay=False, api=telegram, clock=None):
        self.store, self.trips, self.replay, self.api = store, trips, replay, api
        self.clock = clock or Clock()
        self.regions = sorted({p["region"] for p in trips.all})
        self._stop = threading.Event()
        self.username = self.error = None

    def name(self, trip):
        return self.trips.by_id[trip]["name"]

    # What it says

    def state(self, mine):
        """Every notice on some trips, once each, and then the trips without any."""
        shown = board(self.store, self.trips, self.clock.now())
        lines = []
        for event in shown["events"]:
            hit = [t for t in event["trips"] if t in mine]
            if hit:
                lines += [f"{STATE_TEXT[event['state']]}: {event['where']}",
                          "Tuxtla a " + ", ".join(map(self.name, hit)),
                          f"Lo dice {event['source']}: {event['url']}"]
                for trip in hit if event["status"] == "closed" else ():
                    other = shown["trips"][trip]["detour"]
                    lines.append(f"Otro camino a {self.name(trip)}, según INEGI: {spoken_way(other)}" if other else
                                 f"No conocemos otro camino a {self.name(trip)} que evite ese punto.")
                lines.append("")
        silent = [self.name(t) for t in self.trips.by_id if t in mine and t not in shown["trips"]]
        if silent:
            lines += ["Sin avisos: " + ", ".join(silent), ""]
        lines += ["No oficial. " + reports.spoken(g) for g in shown["reports"] if g["trip"] in mine]
        head = "Repetición del 8 de diciembre.\n\n" if self.replay else ""
        return head + "\n".join(lines).strip() + "\n\n" + SILENCE

    def card(self, chat, trip):
        """One trip: how it is, and what can be done with it."""
        way, follows = self.trips.options(trip)[0], trip in self.store.trips_of(chat)
        text = f"Tuxtla a {self.name(trip)}: {spoken_way(way)}.\n\n{self.state({trip})}"
        return text, rows([("Dejar de avisarme" if follows else "Avisarme de este viaje", "trip:" + trip),
                           ("Contar cómo está el camino", "rep:" + trip)])

    def areas(self):
        return rows([(region, f"area:{i}") for i, region in enumerate(self.regions)], 2)

    def panel(self, chat):
        """My trips, or where to find one."""
        mine = self.store.trips_of(chat)
        if not mine:
            return "Todavía no sigues ningún viaje. Escríbeme a dónde vas o elige la región:", self.areas()
        buttons = [(self.name(t), "see:" + t) for t in self.trips.by_id if t in mine]
        return self.state(mine), rows(buttons + [("Buscar otro destino", "areas")], 2)

    # What it hears

    def handle(self, update):
        if "callback_query" in update:
            return self._pressed(update["callback_query"])
        text = update.get("message", {}).get("text", "").strip()
        if not text:
            return
        chat = update["message"]["chat"]["id"]
        command, _, rest = text.partition(" ")
        command = command.split("@")[0].lower()
        if command == "/start" and rest in self.trips.by_id:  # they come from the button of a trip on the page
            self._say(chat, *self.card(chat, rest))
        elif command == "/start":
            self._say(chat, HELLO, self.areas())
        elif command == "/estado":
            self._say(chat, *self.panel(chat))
        elif command == "/viajes":
            self._say(chat, "Escríbeme a dónde vas o elige la región:", self.areas())
        elif command == "/reportar":
            mine = self.store.trips_of(chat)
            self._say(chat, "¿En qué viaje vas? Si no sigues ninguno, escríbeme el destino. Tu reporte sale como "
                            "«no oficial» y se borra en 6 horas.",
                      rows([(self.name(t), "rep:" + t) for t in self.trips.by_id if t in mine], 2))
        elif command == "/baja":
            self.store.forget(chat)
            self._say(chat, "Listo: borré tus viajes y tus reportes, y ya no te llegarán avisos. "
                            "Si quieres volver, usa /start.")
        elif command.startswith("/"):
            self._say(chat, HELP)
        else:
            self._look_for(chat, text)

    def _look_for(self, chat, text):
        found = self.trips.search(text[:80])
        if len(found) == 1:
            self._say(chat, *self.card(chat, found[0]))
        elif found:
            self._say(chat, "¿A cuál?", rows([(self.name(t), "see:" + t) for t in found], 2))
        else:
            self._say(chat, "No encontré ese destino. Por ahora conozco las cabeceras municipales de Chiapas. "
                            "Elige la región:", self.areas())

    def _pressed(self, query):
        answer = ""
        try:
            if "message" in query:
                chat, screen = query["message"]["chat"]["id"], query["message"]["message_id"]
                kind, *rest = query.get("data", "").split(":")
                known = bool(rest) and rest[0] in self.trips.by_id
                if kind == "trip" and known:
                    answer = self._follow(chat, screen, rest[0])
                elif kind == "see" and known:
                    self._show(chat, screen, *self.card(chat, rest[0]))
                elif kind == "rep" and known:
                    answer = self._report(chat, screen, *rest)
                elif kind == "area" and rest and rest[0].isdecimal() and int(rest[0]) < len(self.regions):
                    region = self.regions[int(rest[0])]
                    buttons = [(p["name"], "see:" + p["id"]) for p in self.trips.all if p["region"] == region]
                    self._show(chat, screen, f"{region}. ¿A dónde vas?", rows(buttons + [("Otras regiones", "areas")], 2))
                elif kind == "areas":
                    self._show(chat, screen, "Escríbeme a dónde vas o elige la región:", self.areas())
        finally:  # without an answer the button keeps spinning on the phone
            self.api.call("answerCallbackQuery", callback_query_id=query["id"], text=answer)

    def _follow(self, chat, screen, trip):
        on = self.store.toggle(chat, trip)
        self._show(chat, screen, *self.card(chat, trip))
        if on:  # whoever arrives during a closure must hear about it now
            events = board(self.store, self.trips, self.clock.now())["events"]
            for event in events:
                if trip in event["trips"] and not event["expired"]:
                    self._send_notice(self.store.notice(event["id"]), chat, event["trips"], events)
        return ("Te avisaré de " if on else "Ya no te avisaré de ") + self.name(trip)

    def _report(self, chat, screen, trip, kind=None, stop=None, *_):
        """Three taps: trip, what is happening, nearest town."""
        stops = self.trips.usual(trip)["stops"]
        if kind is None:
            self._show(chat, screen, f"Tuxtla a {self.name(trip)}. ¿Cómo está el camino?",
                       rows([(text, f"rep:{trip}:{key}") for key, text in reports.KINDS.items()]))
        elif kind in reports.KINDS and stop is None:
            self._show(chat, screen, f"{reports.KINDS[kind]}. ¿Cerca de dónde?",
                       rows([(s["name"], f"rep:{trip}:{kind}:{i}") for i, s in enumerate(stops)], 2))
        elif kind in reports.KINDS and stop.isdecimal() and int(stop) < len(stops):
            now = self.clock.now()
            if reports.too_soon(self.store, chat, now):
                return "Ya mandaste un reporte hace poco. Espera 10 minutos."
            self.store.add_report(chat, trip, int(stop), kind, now)
            self._show(chat, screen, f"Gracias. Ya se ve en el mapa como «no oficial»: "
                                     f"{reports.KINDS[kind].lower()}, cerca de {stops[int(stop)]['name']}.")
        return ""

    def _say(self, chat, text, keyboard=None):
        self.api.send(chat, text, link_preview_options={"is_disabled": True},
                      **({"reply_markup": keyboard} if keyboard else {}))

    def _show(self, chat, screen, text, keyboard=None):
        try:
            self.api.call("editMessageText", chat_id=chat, message_id=screen, text=text,
                          reply_markup=keyboard or {"inline_keyboard": []},
                          link_preview_options={"is_disabled": True})
        except telegram.TelegramError as error:
            if error.code != 400:  # 400: two quick taps, nothing changed on the message
                raise

    # Notices

    def deliver(self, notice):
        """Send a notice to whoever follows its trips."""
        crossing = self.trips.crossing(s for s, *_ in self.trips.cover(*spot(notice)))
        events = board(self.store, self.trips, self.clock.now())["events"]
        for chat in self.store.subscribers(crossing):
            self._send_notice(notice, chat, crossing, events)

    def _send_notice(self, notice, chat, crossing, events):
        """Once per person."""
        if not self.store.claim_delivery(notice["id"], chat):
            return
        followed = self.store.trips_of(chat)
        try:
            self._say(chat, message(notice, self.trips, [t for t in crossing if t in followed], self.replay, events))
            self.store.delivery_result(notice["id"], chat, "sent")
        except telegram.TelegramError as error:
            if error.code == 403:  # they blocked the bot: that is also leaving
                self.store.forget(chat)
            else:
                self.store.delivery_result(notice["id"], chat, "failed")
                log.warning("not delivered: %s", error)

    def deliver_correction(self, notice):
        """Tell whoever received a notice that it was withdrawn."""
        text = correction(notice, self.trips, self.replay)
        for chat in self.store.reached(notice["id"]):
            try:
                self.api.send(chat, text)
            except telegram.TelegramError as error:
                log.warning("correction not delivered: %s", error)

    def run(self):
        """Ask Telegram for news until stopped. Any failure is retried, never hidden."""
        try:
            self.api.call("setMyCommands", commands=[{"command": c, "description": d} for c, d in COMMANDS])
            self.username = self.api.call("getMe")["username"]
        except telegram.TelegramError as error:
            log.warning("%s", error)
        offset = None
        while not self._stop.is_set():
            try:
                updates = self.api.call("getUpdates", timeout=20, **({"offset": offset} if offset else {}))
                self.error = None
            except telegram.TelegramError as error:
                self.error = str(error)
                log.warning("%s", error)
                self._stop.wait(10)
                continue
            for update in updates:
                offset = update["update_id"] + 1
                try:
                    self.handle(update)
                except Exception:  # one odd message must not stop the bot
                    log.exception("update not handled")

    def stop(self):
        self._stop.set()
