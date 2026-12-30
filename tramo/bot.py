"""The Telegram bot: say where you are going, follow the trip, be told before leaving, report, leave."""
import logging
import threading
from datetime import timedelta

from tramo import civil, leaving, reports, risk, signs, telegram
from tramo.config import Clock, address, at_night, local, spoken_date, spoken_day, spoken_hour
from tramo.notices import HUSH, REPLAY_LABEL, STATE_TEXT, began_at, board, correction, message, on_screen, silence, since, spoken_way, spot
from tramo.trips import both, fold

log = logging.getLogger("tramo.bot")
HELLO = ("Hola, soy Tramo. Escríbeme a dónde vas (por ejemplo: Palenque, o de Tapachula a Comitán) y te digo qué "
         "avisos hay de esa carretera y quién lo dice. Si sigues el viaje, te aviso cuando haya uno nuevo. "
         "También puedo escribirte antes de salir.\n\n"
         "Solo guardo el número de este chat, tus viajes, tus salidas, tus reportes y respuestas, y qué avisos te mandé. Con /baja lo borro todo.")
HELP = ("Escríbeme a dónde vas, por ejemplo: Palenque. Si no sales de Tuxtla, escribe los dos lugares: de Tapachula a Comitán.\n\n/estado: cómo están tus viajes\n"
        "/salida: que te escriba antes de salir\n/viajes: buscar tu destino por región\n"
        "/reportar: contar cómo viste el camino\n/baja: dejar de recibir avisos y borrar tus datos")
COMMANDS = [("estado", "Cómo están tus viajes"), ("salida", "Que te escriba antes de salir"),
            ("viajes", "Buscar tu destino por región"), ("reportar", "Contar cómo viste el camino"),
            ("baja", "Salir y borrar mis datos")]
SILENCE = ("Sin avisos no quiere decir que esté abierta. Antes de salir, confirma con Protección Civil.")
EVERY = 20     # seconds between two looks at what has to go out
TRIES = 30     # of a notice that does not arrive: ten minutes
LATE = 600


def short(moment):
    return spoken_hour(moment).replace(":00", "")


def rows(buttons, width=1):
    """[(text, data), ...] as a Telegram keyboard."""
    keys = [{"text": text, "callback_data": data} for text, data in buttons]
    return {"inline_keyboard": [keys[i:i + width] for i in range(0, len(keys), width)]}


def bulletin_text(bulletin, names):
    towns = bulletin["towns"]
    towns = both(*towns) if len(towns) == 2 else leaving.and_list(towns)
    return "\n\n".join([
        f"Protección Civil publicó un comunicado ({spoken_date(bulletin['date'])}) sobre daños en caminos que nombra {towns}, "
        f"en tu camino a {leaving.and_list(names)}.",
        *(f"«{quote}»" for quote in bulletin["quotes"][:1]), f"Completo: {bulletin['url']}",
        "No trae la hora ni dice cómo está el camino en este momento. Antes de salir, confirma con Protección Civil."])


class Bot:
    def __init__(self, store, trips, replay=False, api=telegram, clock=None):
        self.store, self.trips, self.replay, self.api = store, trips, replay, api
        self.clock = clock or Clock()
        self.regions = sorted({p["region"] for p in trips.all})
        self._stop, self._tries = threading.Event(), {}
        self.username = self.error = None
        self.newsroom = None  # who can publish from here; the server gives it
        self.outlook = lambda: {"hours": {}, "front": None, "sources": None}  # the server gives the real one

    def name(self, trip):
        """The destination, and also the start if it is not Tuxtla."""
        place = self.trips.by_id[trip]
        return self.trips.called(trip) if "from" in place else place["name"]

    # What it says

    def state(self, mine):
        """Every notice on some trips, once each, and then the trips without any."""
        shown = board(self.store, self.trips, self.clock.now(), mine)
        lines = []
        for event in shown["events"]:
            hit = [t for t in event["trips"] if t in mine]
            if hit:
                lines += [f"{event['status_text'] if event['state'] == event['status'] else STATE_TEXT[event['state']]}: {event['where']}",
                          *([risk.line(event["risk"])] if event["risk"] else []),
                          self.trips.journeys(hit),
                          f"Lo dice {event['source']}: {event['url']}"]
                for trip in hit if event["status"] == "closed" else ():
                    other = shown["trips"][trip]["detour"]
                    lines.append(f"Otro camino a {self.name(trip)}, según INEGI: {spoken_way(other)}" if other else
                                 f"No conocemos otro camino a {self.name(trip)} que evite ese punto.")
                lines.append("")
        silent = [self.name(t) for t in self.trips.listed(mine) if t not in shown["trips"]]
        if silent:
            lines += ["Sin avisos: " + ", ".join(silent), ""]
        lines += ["No oficial. " + reports.spoken(g) for g in shown["reports"] if g["trip"] in mine]
        for bulletin, _ in self.quoted(mine).values():
            lines += [leaving.quoted(bulletin), ""]
        lines += leaving.warning(self.outlook()["front"], self.clock.now())
        head = "Repetición del 8 de diciembre.\n\n" if self.replay else ""
        return head + "\n".join(lines).strip() + "\n\n" + SILENCE

    def quoted(self, mine):
        """{bulletin: (what it says, the trips it is about)} of the recent ones that name a town of some trips."""
        found, now, bulletins = {}, self.clock.now(), self.outlook().get("bulletins", [])
        if not any(b["roads"] for b in civil.recent(bulletins, now)):
            return found
        for trip in self.trips.listed(mine):
            for bulletin in civil.said(bulletins, self.trips, self.trips.options(trip), now):
                found.setdefault(bulletin["id"], (bulletin, []))[1].append(trip)
        return found

    def card(self, chat, trip):
        """One trip: how it is, and what can be done with it."""
        way, follows, key = self.trips.options(trip)[0], trip in self.store.trips_of(chat), self.trips.short(trip)
        text = f"{self.trips.called(trip)}: {spoken_way(way)}.\n\n{self.state({trip})}"
        return text, rows([("Dejar de avisarme" if follows else "Avisarme de este viaje", "trip:" + key),
                           ("Escribirme antes de salir", "go:" + key),
                           ("Contar cómo está el camino", "rep:" + key)])

    def choices(self, kind, trips):
        """A button for each trip."""
        return [(self.name(t), f"{kind}:{self.trips.short(t)}") for t in self.trips.listed(trips)]

    def areas(self):
        return rows([(region, f"area:{i}") for i, region in enumerate(self.regions)], 2)

    def panel(self, chat):
        """My trips and my departures, or where to find one."""
        now = self.clock.now()
        mine, soon = self.store.trips_of(chat), self.store.departures_of(chat, now)
        if not mine and not soon:
            return "Todavía no sigues ningún viaje. Escríbeme a dónde vas o elige la región:", self.areas()
        text = self.state(mine | {d["trip"] for d in soon})
        for d in soon:
            text += (f"\n\nSales a {self.name(d['trip'])} {leaving.when(d['leave_at'], now)} " +
                     ("Ya te escribí; si sale un aviso antes de que llegues, te lo mando." if d["written"] else
                      f"Te escribo {leaving.when(d['write_at'], now)}"))
        buttons = self.choices("see", mine)
        gone = [(f"Ya no voy a {self.trips.by_id[d['trip']]['name']}", f"no:{self.trips.short(d['trip'])}:{leaving.stamp(d['leave_at'])}") for d in soon]
        return text, rows(gone + buttons + [("Buscar otro destino", "areas")], 2)

    def departure(self, chat, trip, at="", choice=""):
        """'Write to me before I leave', step by step: the day, the hour and when. The page brings the first two."""
        now, name, key = self.clock.now(), self.trips.by_id[trip]["name"], self.trips.short(trip)
        midnight, leave_at = leaving.read_stamp(at + "0000"), leaving.read_stamp(at)
        hours = [h for h in (midnight + h * leaving.HOUR for h in leaving.HOURS) if h > now] if midnight else []
        if hours:
            return (f"¿A qué hora sales a {name} {spoken_day(midnight, now)}?",
                    rows([(short(h), f"go:{key}:{leaving.stamp(h)}") for h in hours], 4))
        if leave_at is None or not now - 60 < leave_at < now + leaving.AHEAD:
            days = [local(now) + timedelta(days=i) for i in range(3)]
            days = days[1:] if local(now).hour >= leaving.HOURS[-1] else days
            told = "" if leave_at is None else "Esa hora ya pasó. " if leave_at < now else "Falta mucho para ese día y todavía no hay pronóstico. "
            return (f"{told}¿Qué día sales a {name}?", rows([(spoken_day(d.timestamp(), now).removeprefix("el ").capitalize(),
                                                              f"go:{key}:{d:%Y%m%d}") for d in days], 3))
        options, until = leaving.moments(leave_at, now), leaving.arrival(self.trips, trip, leave_at)
        other = ("Cambiar la hora", "go:" + key)
        if options and choice not in options:
            labels = {"n": "La noche antes", "h": "Una hora antes"}
            return (f"Sales a {name} {leaving.when(leave_at, now)} ¿Cuándo te escribo?",
                    rows([(f"{labels[which]}, {short(m)}", f"go:{key}:{at}:{which}") for which, m in options.items()] + [other]))
        soon = {d["trip"]: d for d in self.store.departures_of(chat, now)}
        before = soon.pop(trip, None)
        if options and sum(not d["written"] for d in soon.values()) >= leaving.MOST:
            return f"Ya tienes {leaving.MOST} salidas esperando. Quita alguna en /estado.", None
        self.store.add_departure(chat, trip, leave_at, until, options.get(choice, now), written=not options)
        changed = (f"Cambié la salida que tenías {leaving.when(before['leave_at'], now)}\n\n"
                   if before and before["leave_at"] != leave_at else "")
        if not options:  # there is no time to wait: this is what is known now
            text, keys = self.note({"trip": trip, "leave_at": leave_at, "until": until, "write_at": now}, now)
            self._told(chat, trip)
            return changed + text, keys
        self._tell_now(chat, trip)
        return (f"Listo. Te escribo {leaving.when(options[choice], now)} Te diré qué avisos y qué lluvia hay en tu camino a {name}.\n\n"
                f"Sales {leaving.when(leave_at, now)} Si sale un aviso antes de que llegues, te lo mando en ese momento.\n\n"
                + changed + leaving.NOT_A_GOOD_SIGN,
                rows([("Cómo está ahora", "see:" + key), other, ("Ya no voy", f"no:{key}:{at}")]))

    def note(self, departure, now):
        """The message itself."""
        trip, name, key = departure["trip"], self.trips.by_id[departure["trip"]]["name"], self.trips.short(departure["trip"])
        if departure["until"] <= now:
            return (f"No pude escribirte antes de tu salida a {name}, {leaving.when(departure['leave_at'], now)} "
                    "Tramo estuvo apagado. Perdón.", None)
        lines = [REPLAY_LABEL, ""] if self.replay else []
        if now - departure["write_at"] > LATE:
            lines += ["Te escribo tarde: Tramo estuvo apagado a la hora que me pediste.", ""]
        lines += leaving.brief(self.trips, trip, departure["leave_at"], now,
                               board(self.store, self.trips, now, {trip})["events"], self.outlook())
        lines += ["", f"Míralo en el mapa: {address()}/#{trip}"] if address() else []
        lines += ["", "Si sale un aviso antes de que llegues, te lo mando. Antes de salir, confirma con Protección Civil."]
        return "\n".join(lines), rows([("Contar cómo está el camino", "rep:" + key),
                                       ("Ya no voy", f"no:{key}:{leaving.stamp(departure['leave_at'])}")])

    # What it hears

    def handle(self, update):
        if "callback_query" in update:
            return self._pressed(update["callback_query"])
        message = update.get("message", {})
        if message and self.newsroom and self.newsroom.hears(message):
            return
        text = message.get("text", "").strip()
        if not text:
            return
        chat = message["chat"]["id"]
        command, _, rest = text.partition(" ")
        command = command.split("@")[0].lower()
        trip, _, at = rest.partition("_")
        if command == "/start" and rest.startswith("editor_") and self.newsroom:
            self.newsroom.join(message["chat"], rest.removeprefix("editor_"))
        elif command == "/start" and trip in self.trips.by_id:  # they come from a button of the page, with a trip or a departure
            trip = self.trips.by_id[trip]["id"]
            self._say(chat, *(self.departure(chat, trip, at) if at else self.card(chat, trip)))
        elif command == "/start":
            self._say(chat, HELLO, self.areas())
        elif command == "/estado":
            self._say(chat, *self.panel(chat))
        elif command == "/salida" and len(found := self._found(rest)) == 1:
            self._say(chat, *self.departure(chat, found[0]))
        elif command == "/salida":
            mine = self.store.trips_of(chat)
            self._say(chat, "¿A dónde sales? Escríbeme el destino" + (" o elige uno de tus viajes:" if mine else ", por ejemplo: Palenque."),
                      rows(self.choices("go", mine), 2))
        elif command == "/viajes":
            self._say(chat, "Escríbeme a dónde vas o elige la región:", self.areas())
        elif command == "/reportar":
            mine = self.store.trips_of(chat)
            self._say(chat, "¿En qué viaje vas? Si no sigues ninguno, escríbeme el destino. Tu reporte sale como "
                            "«no oficial» y se borra en 6 horas.",
                      rows(self.choices("rep", mine), 2))
        elif command == "/baja":
            self.store.forget(chat)
            self._say(chat, "Listo: borré tus viajes, tus salidas y tus reportes, y ya no te llegarán avisos. "
                            "Si quieres volver, usa /start.")
        elif command.startswith("/"):
            self._say(chat, HELP)
        else:
            self._look_for(chat, text)

    def _found(self, text):
        """The trips that a text can be about: 'de Tapachula a Comitán' is one, and a place alone is from Tuxtla."""
        both_ends = self.trips.trip_in(text[:80])
        if both_ends:
            return [both_ends]
        found = self.trips.search(text[:80])
        return found[:1] if found and fold(self.name(found[0])) == fold(text[:80]) else found  # "Palenque" is not its ruins

    def _look_for(self, chat, text):
        found = self._found(text)
        if len(found) == 1:
            self._say(chat, *self.card(chat, found[0]))
        elif found:
            self._say(chat, "¿A cuál?", rows([(self.name(t), "see:" + t) for t in found], 2))
        else:
            self._say(chat, "No encontré ese destino. Conozco las cabeceras municipales de Chiapas y otros lugares, como Puerto Arista. "
                            "Elige la región:", self.areas())

    def _pressed(self, query):
        answer = ""
        try:
            if "message" in query:
                chat, screen = query["message"]["chat"]["id"], query["message"]["message_id"]
                kind, *rest = query.get("data", "").split(":")
                known = bool(rest) and rest[0] in self.trips.by_id
                if known:
                    rest[0] = self.trips.by_id[rest[0]]["id"]
                if kind in ("ed", "dr", "wd") and self.newsroom:
                    answer = self.newsroom.pressed(chat, screen, kind, rest)
                elif kind == "trip" and known:
                    answer = self._follow(chat, screen, rest[0])
                elif kind == "see" and known:
                    self._show(chat, screen, *self.card(chat, rest[0]))
                elif kind == "go" and known and len(rest) <= 3:
                    self._show(chat, screen, *self.departure(chat, *rest))
                elif kind == "no" and known and len(rest) == 2:
                    gone = self.store.drop_departure(chat, rest[0], leaving.read_stamp(rest[1]))
                    answer = "Ya no te escribiré de esa salida" if gone else "Esa salida ya no estaba"
                    self._show(chat, screen, *self.panel(chat))
                elif kind == "rep" and known:
                    answer = self._report(chat, screen, *rest)
                elif kind == "sg" and len(rest) == 2 and rest[0].isdecimal():
                    answer = self._sign(chat, int(rest[0]), rest[1])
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
        if on:
            self._tell_now(chat, trip)
        return ("Te avisaré de " if on else "Ya no te avisaré de ") + self.name(trip)

    def _tell_now(self, chat, trip):
        """Whoever arrives during a closure must hear about it now, and not with the next notice."""
        events = board(self.store, self.trips, self.clock.now(), {trip})["events"]
        for event in events:
            if trip in event["trips"] and not event["expired"]:
                self._send_notice(self.store.notice(event["id"]), chat, event["trips"], events)

    def _told(self, chat, trip):
        """The notices that the message before leaving already told count as received: they are not repeated, and
        if one of them was a mistake the correction also arrives."""
        for event in board(self.store, self.trips, self.clock.now(), {trip})["events"]:
            if trip in event["trips"] and self.store.claim_delivery(event["id"], chat):
                self.store.delivery_result(event["id"], chat, "sent")

    def _report(self, chat, screen, trip, kind=None, stop=None, *_):
        """Three taps: trip, what is happening, nearest town."""
        stops, short_id = self.trips.usual(trip)["stops"], self.trips.short(trip)
        if kind is None:
            self._show(chat, screen, f"{self.trips.called(trip)}. ¿Cómo está el camino?",
                       rows([(text, f"rep:{short_id}:{key}") for key, text in reports.KINDS.items()]))
        elif kind in reports.KINDS and stop is None:
            self._show(chat, screen, f"{reports.KINDS[kind]}. ¿Cerca de dónde?",
                       rows([(s["name"], f"rep:{short_id}:{kind}:{i}") for i, s in enumerate(stops)], 2))
        elif kind in reports.KINDS and stop.isdecimal() and int(stop) < len(stops):
            now = self.clock.now()
            if reports.too_soon(self.store, chat, now):
                return "Ya mandaste un reporte hace poco. Espera 10 minutos."
            self.store.add_report(chat, trip, int(stop), kind, now)
            self._show(chat, screen, f"Gracias. Ya se ve en el mapa como «no oficial»: "
                                     f"{reports.KINDS[kind].lower()}, cerca de {stops[int(stop)]['name']}.")
        return ""

    def _sign(self, chat, event, kind):
        """How somebody found the road, with one tap under the notice."""
        now = self.clock.now()
        latest = next((history[0] for history, _ in on_screen(self.store, self.trips, now) if history[0]["event"] == event), None)
        if not latest or kind not in signs.ASKED.get(latest["status"], ()):
            return "Ese aviso ya terminó. Gracias."
        self.store.add_sign(event, chat, kind, now)
        return "Gracias. En la página se ve como «no oficial»."

    def _say(self, chat, text, keyboard=None, quiet=False):
        *first, last = telegram.parts(text)
        for part in first:
            self.api.send(chat, part, link_preview_options={"is_disabled": True})
        self.api.send(chat, last, link_preview_options={"is_disabled": True}, **({"reply_markup": keyboard} if keyboard else {}),
                      **({"disable_notification": True} if quiet else {}))

    def _show(self, chat, screen, text, keyboard=None):
        if len(telegram.parts(text)) > 1:  # it does not fit in the message that was there
            return self._say(chat, text, keyboard)
        try:
            self.api.call("editMessageText", chat_id=chat, message_id=screen, text=text,
                          reply_markup=keyboard or {"inline_keyboard": []},
                          link_preview_options={"is_disabled": True})
        except telegram.TelegramError as error:
            if error.code != 400:  # 400: two quick taps, nothing changed on the message
                raise

    # Notices

    def deliver(self, notice, again=False):
        """Send a notice to whoever follows its trips or is about to travel, or is already on the way. `again`: it says the
        same as before, and it only goes to who has heard nothing of it for hours. A long silence looks like an open road."""
        now, crossing = self.clock.now(), self._crossing(notice)
        events = board(self.store, self.trips, now)["events"]
        for chat in self._followers(crossing, now):
            heard = max((n["confirmed_at"] for n in self.store.before(notice) if chat in self.store.reached(n["id"])), default=0) if again else 0
            if now - heard >= HUSH:
                self._send_notice(notice, chat, crossing, events, again=again)

    def _followers(self, crossing, now):
        return list(dict.fromkeys(self.store.subscribers(crossing) + self.store.travellers(crossing, now)))

    def hear(self, notice):
        """Who follows the way of a notice."""
        return self._followers(self._crossing(notice), self.clock.now())

    def tell_silence(self):
        """The time of a notice ended and nobody said how the road is now. Once, to who had received it and to the editors."""
        now = self.clock.now()
        for history, _ in on_screen(self.store, self.trips, now):
            notice = history[0]
            if notice["status"] == "open" or not 0 <= now - notice["expires_at"] < HUSH:
                continue
            crossing, began = self._crossing(notice), since(began_at(history), now)
            key, told = f"silence:{notice['id']}", {chat for n in history for chat in self.store.reached(n["id"])}
            for chat in dict.fromkeys([c for c in self._followers(crossing, now) if c in told] + [editor["chat"] for editor in self.store.editors()]):
                if self._tries.get((key, chat), 0) >= TRIES or not self.store.claim_told(key, chat):
                    continue
                self._try_to_say(key, chat, silence(notice, self.trips, self._mine(chat, crossing), now, self.replay, began), at_night(now))

    def _mine(self, chat, crossing):
        followed = self.store.trips_of(chat) | {d["trip"] for d in self.store.departures_of(chat, self.clock.now())}
        return [t for t in crossing if t in followed]

    def _try_to_say(self, key, chat, text, quiet=False):
        """What was claimed with `claim_told`. If the network fails, it is tried again in a moment."""
        try:
            self._say(chat, text, quiet=quiet)
        except telegram.TelegramError as error:
            if error.code == 403:
                self.store.forget(chat)
                return
            self._tries[key, chat] = self._tries.get((key, chat), 0) + 1
            self.store.untold(key, chat)
            log.warning("%s not delivered: %s", key.split(":")[0], error)

    def _crossing(self, notice):
        """The trips that a notice affects: the ones from Tuxtla and any other that somebody follows."""
        return self.trips.crossing(self.trips.both_sides(self.trips.cover(*spot(notice))), self.store.followers(self.clock.now()))

    def tell_bulletins(self):
        """A bulletin that names a town of a trip, with its own words, to whoever follows it. Once per person."""
        followers = self.store.followers(self.clock.now())
        for key, (bulletin, about) in self.quoted(followers).items():
            for chat in dict.fromkeys(chat for trip in about for chat in followers[trip]):
                if self._tries.get((key, chat), 0) >= TRIES or not self.store.claim_told(key, chat):
                    continue
                names = [self.name(t) for t in about if chat in followers[t]]
                self._try_to_say(key, chat, bulletin_text(bulletin, names))

    def deliver_again(self):
        """What a failure of the network stopped, while it is still the news."""
        now, events = self.clock.now(), None
        for key in self.store.undelivered(now):
            self._tries[key] = self._tries.get(key, 0) + 1
            if self._tries[key] <= TRIES and self.store.reclaim_delivery(*key):
                events = events or board(self.store, self.trips, now)["events"]
                notice = self.store.notice(key[0])
                crossing = self._crossing(notice)
                self._send_notice(notice, key[1], crossing, events, claimed=True)

    def _send_notice(self, notice, chat, crossing, events, claimed=False, again=False):
        """Once per person."""
        if not claimed and not self.store.claim_delivery(notice["id"], chat):
            return
        now, before = self.clock.now(), self.store.before(notice)
        try:
            asked = signs.buttons(notice)  # who goes by knows it before anybody publishes it
            last = next((n for n in reversed(before) if chat in self.store.reached(n["id"])), None)
            same = bool(last and last["status"] == notice["status"])
            again = same and (again or last["text"] == notice["text"])
            more = same and not again
            self._say(chat, message(notice, self.trips, self._mine(chat, crossing), self.replay, events, more, again, since(began_at([notice, *reversed(before)]), now), risk.of(self.store, notice, now)) + ("\n\n¿Pasaste por ahí? Cuéntanos cómo está:" if asked else ""),
                      rows(asked, 3) if asked else None, quiet=more and notice["adds"] or again and at_night(now))
            self.store.delivery_result(notice["id"], chat, "sent")
        except telegram.TelegramError as error:
            if error.code == 403:  # they blocked the bot: that is also leaving
                self.store.forget(chat)
            else:
                self.store.delivery_result(notice["id"], chat, "failed")
                log.warning("not delivered: %s", error)

    def write_before_leaving(self):
        """The messages whose hour has come. Always, also when there is nothing to tell."""
        now = self.clock.now()
        for departure in self.store.to_write(now):
            if not self.store.mark_written(departure):
                continue
            try:
                note = self.note(departure, now)
            except Exception:  # whoever waits for it must not take a silence for good news
                log.exception("the message of %s could not be prepared", departure["trip"])
                note = (f"No pude preparar el mensaje de tu salida, {leaving.when(departure['leave_at'], now)} "
                        "No lo tomes como buena señal: revisa la página o pregunta a Protección Civil.", None)
            try:
                self._say(departure["chat"], *note)
                self._told(departure["chat"], departure["trip"])
            except telegram.TelegramError as error:
                if error.code == 403:
                    self.store.forget(departure["chat"])
                elif departure["until"] > now:
                    self.store.mark_written(departure, False)  # and in a moment it is tried again
                    log.warning("message before leaving not delivered: %s", error)
        self.store.drop_arrived(now)

    def watch(self):
        """What goes out at its hour, and what did not arrive the first time."""
        while not self._stop.wait(EVERY):
            for job in (self.write_before_leaving, self.deliver_again, self.tell_bulletins, self.tell_silence):
                try:
                    job()
                except Exception:  # one odd departure must not stop the rest
                    log.exception("%s stumbled", job.__name__)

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
