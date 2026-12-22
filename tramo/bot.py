"""The Telegram bot: choose trips, receive their notices, leave."""
import logging
import threading

from tramo import telegram
from tramo.notices import correction, message

log = logging.getLogger("tramo.bot")
HELLO = ("Hola, soy Tramo. Toca los viajes que haces desde Tuxtla y te aviso cuando una fuente "
         "oficial informe algo de esa carretera.\n\nSolo guardo el número de este chat y tus viajes. "
         "Con /baja lo borro todo.")
HELP = "Usa /viajes para elegir tus viajes o /baja para dejar de recibir avisos y borrar tus datos."


class Bot:
    def __init__(self, store, trips, replay=False, api=telegram):
        self.store, self.trips, self.replay, self.api = store, trips, replay, api
        self._stop = threading.Event()
        self.error = None

    def keyboard(self, chat):
        mine = self.store.trips_of(chat)
        return {"inline_keyboard": [[{
            "text": ("✓ " if t["id"] in mine else "") + t["name"], "callback_data": "trip:" + t["id"]}]
            for t in self.trips.all]}

    def handle(self, update):
        if "callback_query" in update:
            return self._pressed(update["callback_query"])
        text = update.get("message", {}).get("text", "").strip()
        if not text:
            return
        chat = update["message"]["chat"]["id"]
        command = text.split()[0].split("@")[0].lower()
        if command in ("/start", "/viajes"):
            self.api.send(chat, HELLO if command == "/start" else "Estos son tus viajes:",
                          reply_markup=self.keyboard(chat))
        elif command == "/baja":
            self.store.forget(chat)
            self.api.send(chat, "Listo: borré tus viajes y ya no te llegarán avisos. "
                                "Si quieres volver, usa /start.")
        else:
            self.api.send(chat, HELP)

    def _pressed(self, query):
        kind, _, trip = query.get("data", "").partition(":")
        if kind != "trip" or trip not in self.trips.by_id or "message" not in query:
            return self.api.call("answerCallbackQuery", callback_query_id=query["id"])
        chat, name = query["message"]["chat"]["id"], self.trips.by_id[trip]["name"]
        on = self.store.toggle(chat, trip)
        self.api.call("answerCallbackQuery", callback_query_id=query["id"],
                      text=f"Te avisaré de {name}" if on else f"Ya no te avisaré de {name}")
        self.api.call("editMessageReplyMarkup", chat_id=chat,
                      message_id=query["message"]["message_id"], reply_markup=self.keyboard(chat))

    def deliver(self, notice):
        """Send a notice to whoever follows its trips, once per person."""
        text = message(notice, self.trips, self.replay)
        for chat in self.store.subscribers(self.trips.crossing(notice["section"])):
            if not self.store.claim_delivery(notice["id"], chat):
                continue
            try:
                self.api.send(chat, text, link_preview_options={"is_disabled": True})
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
