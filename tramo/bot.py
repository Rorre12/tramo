"""The Telegram bot: follow trips, ask how they are, report, leave."""
import logging
import threading

from tramo import reports, telegram
from tramo.config import Clock
from tramo.notices import STATE_TEXT, board, correction, message

log = logging.getLogger("tramo.bot")
HELLO = ("Hola, soy Tramo. Toca los viajes que haces desde Tuxtla y te aviso cuando una fuente "
         "oficial informe algo de esa carretera.\n\nSolo guardo el número de este chat, tus viajes y "
         "tus reportes. Con /baja lo borro todo.")
HELP = ("/estado: cómo están tus viajes\n/viajes: elegir de qué viajes te aviso\n"
        "/reportar: contar cómo viste el camino\n/baja: dejar de recibir avisos y borrar tus datos")
COMMANDS = [("estado", "Cómo están tus viajes"), ("viajes", "Elegir de qué viajes te aviso"),
            ("reportar", "Contar cómo viste el camino"), ("baja", "Salir y borrar mis datos")]


def rows(buttons, width=1):
    """[(text, data), ...] as a Telegram keyboard."""
    keys = [{"text": text, "callback_data": data} for text, data in buttons]
    return {"inline_keyboard": [keys[i:i + width] for i in range(0, len(keys), width)]}


class Bot:
    def __init__(self, store, trips, replay=False, api=telegram, clock=None):
        self.store, self.trips, self.replay, self.api = store, trips, replay, api
        self.clock = clock or Clock()
        self._stop = threading.Event()
        self.error = None

    # What it says

    def panel(self, chat):
        """The message with the trips: their state and the buttons to follow them."""
        mine = self.store.trips_of(chat)
        keyboard = rows([(("✓ " if t["id"] in mine else "") + t["name"], "trip:" + t["id"]) for t in self.trips.all])
        return (self.state(mine) if mine else "Todavía no sigues ningún viaje. Toca los tuyos:"), keyboard

    def state(self, mine):
        now = self.clock.now()
        shown = board(self.store, self.trips, now)
        lines = ["Tus viajes ahora" + (" (repetición del 8 de diciembre)" if self.replay else "") + ":"]
        for trip in self.trips.all:
            if trip["id"] in mine:
                lines += ["", f"{trip['name']}: {STATE_TEXT[shown['trips'][trip['id']]['state']]}"]
                lines += [f"  {e['where']}. Lo dice {e['source']}: {e['url']}"
                          for e in shown["events"] if trip["id"] in e["trips"]]
                lines += ["  No oficial. " + reports.spoken(g) for g in shown["reports"] if g["trip"] == trip["id"]]
        return "\n".join(lines + ["", "Sin avisos no quiere decir que esté abierta. Antes de salir, "
                                      "confirma con Protección Civil."])

    # What it hears

    def handle(self, update):
        if "callback_query" in update:
            return self._pressed(update["callback_query"])
        text = update.get("message", {}).get("text", "").strip()
        if not text:
            return
        chat = update["message"]["chat"]["id"]
        command = text.split()[0].split("@")[0].lower()
        if command == "/start":
            self.api.send(chat, HELLO, reply_markup=self.panel(chat)[1])
        elif command in ("/viajes", "/estado"):
            text, keyboard = self.panel(chat)
            self.api.send(chat, text, reply_markup=keyboard, link_preview_options={"is_disabled": True})
        elif command == "/reportar":
            self.api.send(chat, "¿En qué viaje vas? Tu reporte sale como «no oficial» y se borra en 6 horas.",
                          reply_markup=rows([(t["name"], "rep:" + t["id"]) for t in self.trips.all]))
        elif command == "/baja":
            self.store.forget(chat)
            self.api.send(chat, "Listo: borré tus viajes y tus reportes, y ya no te llegarán avisos. "
                                "Si quieres volver, usa /start.")
        else:
            self.api.send(chat, HELP)

    def _pressed(self, query):
        answer = ""
        try:
            if "message" in query:
                chat, screen = query["message"]["chat"]["id"], query["message"]["message_id"]
                kind, *rest = query.get("data", "").split(":")
                if kind == "trip" and len(rest) == 1 and rest[0] in self.trips.by_id:
                    answer = self._follow(chat, screen, rest[0])
                elif kind == "rep" and rest and rest[0] in self.trips.by_id:
                    answer = self._report(chat, screen, *rest)
        finally:  # without an answer the button keeps spinning on the phone
            self.api.call("answerCallbackQuery", callback_query_id=query["id"], text=answer)

    def _follow(self, chat, screen, trip):
        on = self.store.toggle(chat, trip)
        self._show(chat, screen, *self.panel(chat))
        if on:  # whoever arrives during a closure must hear about it now
            for event in board(self.store, self.trips, self.clock.now())["events"]:
                if trip in event["trips"] and not event["expired"]:
                    self._send_notice(self.store.notice(event["id"]), chat)
        return ("Te avisaré de " if on else "Ya no te avisaré de ") + self.trips.by_id[trip]["name"]

    def _report(self, chat, screen, trip, kind=None, stop=None, *_):
        """Three taps: trip, what is happening, nearest town."""
        stops = self.trips.by_id[trip]["stops"]
        if kind is None:
            self._show(chat, screen, f"Tuxtla a {self.trips.by_id[trip]['name']}. ¿Cómo está el camino?",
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
        for chat in self.store.subscribers(self.trips.crossing(notice["section"])):
            self._send_notice(notice, chat)

    def _send_notice(self, notice, chat):
        """Once per person."""
        if not self.store.claim_delivery(notice["id"], chat):
            return
        try:
            self.api.send(chat, message(notice, self.trips, self.replay), link_preview_options={"is_disabled": True})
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
