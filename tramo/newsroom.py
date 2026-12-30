"""Publish from Telegram: an editor forwards or pastes a post, sees how it would look and presses a button.

A chat becomes an editor with a link that the panel makes, good for one use and some minutes. Here also arrive the
notices that Tramo publishes by itself, with a button to withdraw them, and the ones that it does not dare to.
"""
import re
import secrets

from tramo import risk, telegram
from tramo.config import at_night, spoken_time
from tramo.notices import DAY, HOUR, HUSH, SOURCES, STATUSES, Rejected, called, spot
from tramo.posts import LINK, read_post, read_posts
from tramo.trips import UnknownPlace

INVITE_LASTS = 15 * 60
WRITING_LASTS = 60 * 60   # a post that is left half way is forgotten
LONG = 60                 # characters: nobody writes a destination this long
AGO = (0, 1, 2, 4, 8)     # hours since it was published, as buttons
COMMANDS = [("pendientes", "Avisos por revisar")]
WELCOME = ("Listo, este chat ya puede publicar avisos.\n\nReenvíame o pega aquí una publicación de Protección Civil y te enseño cómo "
           "saldría. Si compartes solo el enlace, luego pégame el texto.\n\nTambién te escribiré cuando publique algo solo o cuando tenga una duda. "
           "/pendientes enseña lo que falta por revisar.")
GONE = "Ese borrador ya no está. Mándame la publicación otra vez."


def keys(*lines):
    return {"inline_keyboard": [[{"text": text, "callback_data": data} for text, data in line] for line in lines if line]}


class Newsroom:
    def __init__(self, bot, desk):
        self.bot, self.desk, self.store, self.trips = bot, desk, desk.store, desk.trips
        self._invites, self._writing = {}, {}

    def now(self):
        return self.desk.clock.now()

    # Who can publish

    def invite(self):
        """(the word that makes a chat an editor, until when)"""
        now = self.now()
        self._invites = {word: until for word, until in self._invites.items() if until > now}
        word = secrets.token_urlsafe(18)
        self._invites[word] = now + INVITE_LASTS
        return word, now + INVITE_LASTS

    def join(self, chat, word):
        if chat["type"] != "private" or self._invites.pop(word, 0) <= self.now():
            return self.bot._say(chat["id"], "Ese enlace ya no sirve. Pide otro en el panel del editor.")
        self.store.add_editor(chat["id"], chat.get("first_name", "Editor")[:60], self.now())
        self.bot._say(chat["id"], WELCOME)

    def is_editor(self, chat):
        return any(editor["chat"] == chat for editor in self.store.editors())

    # A post that becomes a notice

    def hears(self, message):
        """Whether a message of an editor is about a notice, and not a destination or a command."""
        chat, text = message["chat"]["id"], (message.get("text") or message.get("caption") or "").strip()
        if not self.is_editor(chat):
            return False
        if text.split("@")[0].split(" ")[0].lower() == "/pendientes":
            self.pending(chat)
            return True
        if text.startswith("/"):
            return False
        hidden = [e["url"] for e in (*message.get("entities", ()), *message.get("caption_entities", ())) if e.get("url", "").startswith("https://")]
        link = LINK.search(text)
        url, words = link[0].rstrip(".,;)") if link else next(iter(hidden), None), LINK.sub(" ", text).strip()
        form, forwarded = self._form(chat), message.get("forward_origin")
        if form and url and not words:
            form["url"] = url
        elif form and words and not form["section"] and not form["text"]:  # the link came first
            self._begin(chat, text, form["url"] if not url else url, forwarded)
        elif form and words and not form["section"] and len(words) < LONG * 2 and not forwarded:
            place = self._place(words)
            if not place:
                self.bot._say(chat, "No encontré ese lugar. Escríbeme la carretera y el kilómetro, por ejemplo: 195 km 86+400. O dos pueblos: Pichucalco a Ixtacomitán.")
                return True
            form.update(place, event=None)
            self._same_event(form)
        elif forwarded or url or len(words) > LONG:
            self._begin(chat, text, url, forwarded)
        else:
            return False
        self._show(chat)
        return True

    def _form(self, chat):
        form = self._writing.get(chat)
        return form if form and self.now() - form["touched"] < WRITING_LASTS else None

    def _begin(self, chat, text, url, forwarded):
        now = self.now()
        published = min((forwarded or {}).get("date", now), now)
        words = LINK.sub(" ", text).strip()
        found = read_posts(text, self.trips, published) if words else [{}]
        self._writing[chat] = self._new(found[0], url, published)
        self._writing[chat]["others"] = [self._new(f, url, published) for f in found[1:]]

    def _new(self, found, url=None, published=None, **more):
        form = {"id": secrets.token_hex(3), "section": None, "km_from": None, "km_to": None, "status": None, "text": "", "source": "pc", "url": url or "",
                "published_at": published, "hours": 12, "event": None, "draft": None, "voices": [], "others": [], "touched": self.now(),
                **{k: v for k, v in found.items() if v is not None}, **more}
        self._same_event(form)
        return form

    def _place(self, words):
        """'195 km 86+400' or 'pichucalco a ixtacomitan', as an answer to where it is."""
        proper = re.sub(r"\b(?!(?:km|a|y|de|del|la|al|el|entre)\b)[a-záéíóúñ]\w+", lambda w: w[0].capitalize(), words)
        for start in ("Cierre en la carretera federal ", "Cierre en la carretera ", "Cierre en la carretera de ", "Cierre "):
            found = read_post(start + proper, self.trips, self.now())
            if "section" in found:
                return {key: found.get(key) for key in ("section", "km_from", "km_to")}
        return None

    def _same_event(self, form):
        """If there is already a notice in that place, this one is its next chapter."""
        if not form["section"]:
            return
        try:
            here = self.desk.event_at(form)
        except UnknownPlace:
            form.update(section=None, km_from=None, km_to=None)
            return
        form["event"] = form["event"] or (here["event"] if here else None)

    def _missing(self, form):
        return [text for lacks, text in ((not form["text"], "el texto de la publicación"), (not form["url"], "el enlace a la publicación"),
                                         (not form["section"], "el lugar"), (not form["status"], "el estado")) if lacks]

    def preview(self, form):
        """How the notice would look and what can be changed of it."""
        now, lacks, mine = self.now(), self._missing(form), form["id"]
        if not form["text"]:
            return "Ya tengo el enlace. Ahora pégame el texto de la publicación.", keys([("Cancelar", f"ed:x:{mine}")])
        where = self.trips.where(*spot(form)) if form["section"] else form.get("road", "Falta el lugar")
        lines = ["Así saldría:", "", f"{STATUSES.get(form['status'], 'Falta el estado')}: {where}", "", form["text"], "",
                 f"Lo dice: {SOURCES[form['source']][0]}, {spoken_time(form['published_at'])}", form["url"] or "Falta el enlace"]
        if form["section"]:
            hit = self.trips.crossing(self.trips.both_sides(self.trips.cover(*spot(form))))
            names = [self.bot.name(t) for t in hit]
            lines.append(f"Afecta {len(hit)} viajes: {', '.join(names[:4])}{' y más' if len(hit) > 4 else ''}." if hit else "No afecta el camino habitual a ningún destino.")
        if form["event"]:
            lines.append("Actualiza el aviso que ya hay en ese lugar.")
        if form["others"]:
            lines.append(f"La publicación habla de {len(form['others'])} lugar{'es' if len(form['others']) > 1 else ''} más: te lo enseño después.")
        if lacks:
            ask = {"el lugar": "Escríbeme la carretera y el kilómetro, por ejemplo: 195 km 86+400. O dos pueblos: Pichucalco a Ixtacomitán.",
                   "el enlace a la publicación": "Mándame el enlace a la publicación.", "el estado": "Elige el estado."}
            lines += ["", f"Falta {' y '.join(lacks)}. " + ask.get(lacks[0], "")]
        change = [("Cambiar estado" if form["status"] else "Elegir estado", f"ed:st:{mine}"), ("Cambiar hora", f"ed:ago:{mine}")]
        who = [("Quién lo dice", f"ed:who:{mine}")] if form["source"] != "press" else []
        return "\n".join(lines), keys([] if lacks else [("Publicar y avisar", f"ed:ok:{mine}")], change, [*who, ("Cancelar", f"ed:x:{mine}")])

    def _show(self, chat, screen=None):
        form = self._writing[chat]
        form["touched"] = self.now()
        self.bot._show(chat, screen, *self.preview(form)) if screen else self.bot._say(chat, *self.preview(form))

    # The buttons

    def pressed(self, chat, screen, kind, rest):
        """What to answer to a button of an editor. The old ones of who no longer is do nothing."""
        if not self.is_editor(chat) or not rest:
            return ""
        if kind == "ed":
            return self._change(chat, screen, *rest)
        number = int(rest[-1]) if rest[-1].isdecimal() else 0
        if kind == "dr":
            return self._answer(chat, screen, rest[0], number)
        if kind == "wd":
            return self._withdraw(chat, screen, rest[0], number)
        return ""

    def _change(self, chat, screen, what, mine="", value=None, *_):
        form = self._form(chat)
        if not form or form["id"] != mine:
            self.bot._show(chat, screen, GONE)
            return ""
        back = [("Regresar", f"ed:see:{mine}")]
        if what == "x":
            self._writing.pop(chat)
            self.bot._show(chat, screen, "Cancelado. No se publicó nada.")
        elif what == "ok":
            return self._publish(chat, screen, form)
        elif what == "st" and value is None:
            self.bot._show(chat, screen, "¿Cómo está el paso?", keys(*([(name, f"ed:st:{mine}:{status}")] for status, name in STATUSES.items()), back))
        elif what == "ago" and value is None:
            self.bot._show(chat, screen, "¿Hace cuánto lo publicaron?", keys(*([("Ahora mismo" if not h else f"Hace {h} hora{'s' if h > 1 else ''}", f"ed:ago:{mine}:{h}")] for h in AGO), back))
        elif what == "who" and value is None:
            self.bot._show(chat, screen, "¿Quién lo publicó?", keys(*([(name, f"ed:who:{mine}:{who}")] for who, (name, _) in SOURCES.items() if who != "press"), back))
        else:
            if what == "st" and value in STATUSES:
                form["status"] = value
            elif what == "ago" and value.isdecimal():
                form["published_at"] = self.now() - min(int(value), 48) * HOUR
            elif what == "who" and value in SOURCES:
                form["source"] = value
            self._show(chat, screen)
        return ""

    def _publish(self, chat, screen, form):
        if self._missing(form):
            self._show(chat, screen)
            return ""
        try:
            saved = self.desk.publish(form)
        except Rejected as error:
            return str(error)
        self._writing.pop(chat, None)
        self.bot._show(chat, screen, self._summary("Publicado", saved), keys([("Retirar por error", f"wd:ask:{saved['id']}")]))
        self.bot.deliver(saved)
        if form["others"]:
            following, *others = form["others"]
            self._writing[chat] = {**following, "others": others}
            self._show(chat)
        return "Publicado"

    def _summary(self, what, notice):
        danger = risk.line(risk.of(self.store, notice, self.now()))
        return f"{what}. {called(notice)}: {self.trips.where(*spot(notice))}\n\n{notice['text']}" + (f"\n{danger}" if danger else "")

    def _withdraw(self, chat, screen, what, number):
        notice = self.store.notice(number)
        if not notice or notice["withdrawn"]:
            self.bot._show(chat, screen, "Ese aviso ya no está publicado.")
        elif what == "ask":
            self.bot._show(chat, screen, self._summary("¿Lo retiro", notice).replace("retiro.", "retiro?") + "\n\nA quien lo recibió le mandaré una corrección.",
                           keys([("Sí, retirarlo", f"wd:yes:{number}"), ("No", f"wd:no:{number}")]))
        elif what == "no":
            self.bot._show(chat, screen, self._summary("Sigue publicado", notice), keys([("Retirar por error", f"wd:ask:{number}")]))
        elif what == "yes" and self.desk.withdraw(number):
            self.bot._show(chat, screen, self._summary("Retirado", notice))
            self.bot.deliver_correction(notice)
            return "Retirado"
        return ""

    # What waits for an answer

    def question(self, draft):
        """A draft, its links and what can be done with it."""
        form = self._from_draft(draft)
        links = list(dict.fromkeys(v["url"] for v in form["voices"])) or [draft["url"]]
        text = f"Por revisar. {draft['title']}\n\n{draft['text'][:900]}\n\n" + "\n".join(links)
        whole = not self._missing(form)
        return text, keys([("Publicar", f"dr:ok:{draft['id']}")] if whole else [], [("Cambiar" if whole else "Completar", f"dr:see:{draft['id']}"), ("Ignorar", f"dr:no:{draft['id']}")])

    def _from_draft(self, draft):
        found = {key: value for key, value in draft["suggestion"].items() if key in ("section", "km_from", "km_to", "status", "hours", "event", "voices", "text", "kinds", "flow")}
        return self._new({"text": draft["text"][:400], **found}, draft["url"], draft["published_at"], source=draft["source"], draft=draft["id"])

    def _answer(self, chat, screen, what, number):
        draft = self.store.draft(number)
        if not draft or not draft["open"]:
            self.bot._show(chat, screen, "Eso ya se revisó.")
            return ""
        if what == "no":
            self.store.close_draft(number)
            self.bot._show(chat, screen, f"Ignorado. {draft['title']}")
        elif what == "see":
            self._writing[chat] = self._from_draft(draft)
            self._show(chat, screen)
        elif what == "ok":
            return self._publish(chat, screen, self._from_draft(draft))
        return ""

    def pending(self, chat):
        waiting = self.store.open_drafts()
        self.bot._say(chat, f"Por revisar: {len(waiting)}." if waiting else "No hay nada por revisar.")
        for draft in waiting[:5]:
            self.bot._say(chat, *self.question(draft))

    def tell(self, what, item):
        """What Tramo did by itself, or what it asks, to every editor."""
        now, heard = self.now(), self.store.kept("editors heard")[1] or {}
        if what == "publish":
            links = "\n".join(dict.fromkeys(v["url"] for v in item["voices"]) or [item["url"]])
            text, keyboard = (f"{self._summary('Lo publiqué solo', item)}\n\n{f"Lo comprobé con {len(item['voices'])} fuentes distintas" if len(item['voices']) > 1 else 'Lo dice la autoridad y falta el punto exacto: lo sigo buscando' if item['vague'] else 'Lo dice la autoridad, con el lugar exacto'}:\n{links}",
                              keys([("Retirar por error", f"wd:ask:{item['id']}")]))
        elif what in ("complete", "backed"):
            links = "\n".join(dict.fromkeys(v["url"] for v in item["voices"]))
            title = "Ya tengo más información" if what == "complete" else f"{item['voices'][-1]['name']} dice lo mismo"
            text, keyboard = (f"{self._summary(title, item)}\n\n{'Sigo buscando el punto exacto. ' if item['vague'] else ''}Lo que leí:\n{links}",
                              keys([("Retirar por error", f"wd:ask:{item['id']}")]))
        elif what == "renew":
            if now - heard.get(str(item["event"]), 0) < HUSH:
                return
            text, keyboard = f"{self._summary('Sigue igual', item)}\n\nLo que leí:\n{item['url']}", keys([("Retirar por error", f"wd:ask:{item['id']}")])
        else:
            text, keyboard = self.question(item)
        if what in ("publish", "complete", "renew"):
            self.store.keep("editors heard", now, {event: at for event, at in {**heard, str(item["event"]): now}.items() if now - at < 4 * DAY})
        quiet = what == "backed" or what != "publish" and at_night(now)
        for editor in self.store.editors():
            if what == "renew" and editor["chat"] in self.bot.hear(item):
                continue  # who follows the trip hears it as a traveller
            try:
                self.bot._say(editor["chat"], text, keyboard, quiet=quiet)
            except telegram.TelegramError as error:
                if error.code == 403:
                    self.store.forget(editor["chat"])
