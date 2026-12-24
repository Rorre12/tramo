"""Where a notice is published: from the panel, from Telegram or, when what was read is enough, by itself.

What is published by itself says so, quotes every source with its link and reaches the editors with a button to
withdraw it. What is not sure enough waits for one of them as a draft.
"""
import logging
import threading
from collections import Counter

from tramo import claims, instagram, same
from tramo.notices import HOUR, SEVERITY, STATUSES, Rejected, board, check, quoting, spot
from tramo.press import OUTLETS
from tramo.trips import UnknownPlace

log = logging.getLogger("tramo.desk")
OFFICIAL = dict.fromkeys(("pc", instagram.OUTLET), "Protección Civil Chiapas")  # what the readers bring from the authorities themselves
LASTS = 12             # hours that a notice without a time limit is good for
HUNT = 4 * HOUR        # how long a closure that one more voice would confirm makes Tramo read more often
RENEW = 6 * HOUR       # with less than this left, new voices that say the same make it last longer
BECAUSE = {"slide": "un derrumbe", "sink": "un hundimiento", "flood": "una inundación", "crash": "un accidente",
           "spill": "un derrame o un incendio", "protest": "un bloqueo", "works": "obras"}
WHY = {"no exact place": "Ninguna dice el lugar exacto.",
       "one place": "Solo una fuente dice el lugar exacto.", "they do not agree": "Las fuentes no dicen lo mismo del paso.",
       "withdrawn": "Ahí retiraste un aviso hace poco.", "off": "La publicación automática está apagada."}


def told(status, voices):
    """What a notice made of several sources says, with our own words: 'Cierre total por un derrumbe, según ...'"""
    causes = Counter(cause for v in voices for cause in v["causes"])
    cause = max(causes, key=causes.get, default=None)
    because = f" por {BECAUSE[cause]}" if cause and status != "open" else ""
    start = {"open": "Volvió a haber paso", "caution": "Hay daños en el camino"}.get(status, STATUSES[status])
    said = [{**v, "who": []} for v in voices] if any(v["official"] for v in voices) else voices  # it does not quote itself
    return f"{start}{because}, según {quoting(said, True)}."


def doubt(why, voices, status=None):
    """Why Tramo asks instead of publishing."""
    if why != "few":
        return WHY[why]
    if all(v["official"] for v in voices):
        return "Solo lo dice Protección Civil, " + ("y una reapertura necesita que alguien más la confirme." if status == "open" else "y le falta el kilómetro exacto o la hora.")
    many = f"Lo dicen {len(voices)} fuentes" if len(voices) > 1 else "Solo lo dice una fuente"
    return f"{many}." if any(v["official"] or v["who"] for v in voices) else f"{many} y no {'citan' if len(voices) > 1 else 'cita'} a ninguna autoridad."


class Desk:
    def __init__(self, store, trips, clock, bot=None):
        self.store, self.trips, self.clock, self.bot = store, trips, clock, bot
        self._hunt_until = 0
        self._busy = threading.RLock()

    # By a person

    def publish(self, form):
        """Save a notice, or say in Spanish what it lacks. Whoever calls this also has to deliver it."""
        with self._busy:
            event = form.get("event")
            if event is not None and event not in (h[0]["event"] for h in self.store.events()):
                raise Rejected("El aviso que quieres actualizar ya no existe.")
            draft = self.store.draft(form["draft"]) if form.get("draft") is not None else None
            if draft and form["source"] == "press" and not form.get("voices"):
                form = {**form, "voices": draft["suggestion"].get("voices", [])}
            saved = self.store.add_notice(check(form, self.trips, self.clock.now()), event)
            if draft:
                self.store.close_draft(draft["id"])
                self.store.settle([key for key, row in self.store.settled().items() if row["draft"] == draft["id"]], notice=saved["id"])
            return saved

    def withdraw(self, notice_id):
        """The notice that was withdrawn, or None if it was not published."""
        with self._busy:
            found = self.store.notice(notice_id)
            if not found or found["withdrawn"]:
                return None
            self.store.withdraw(notice_id, self.clock.now())
            return found

    @property
    def alone(self):
        """Whether what is sure enough is published without asking."""
        return self.store.kept("alone")[1] is not False

    @alone.setter
    def alone(self, on):
        self.store.keep("alone", self.clock.now(), bool(on))

    def event_at(self, place):
        """The notice on screen of a place, or None."""
        return self._same_place(place, self._covered(board(self.store, self.trips, self.clock.now())["events"]))

    # By itself

    def hunting(self):
        """Whether somebody told a closure not long ago and one more voice would be enough to publish it."""
        return self.clock.now() < self._hunt_until

    def voices(self, now, settled):
        """What every source said in the last hours, without what a person withdrew."""
        found, gone = [], {n["id"]: n["withdrawn"] for n in self.store.changed_since(now - same.WINDOW) if n["withdrawn"]}
        for article in self.store.articles(now - same.WINDOW):
            outlet = OUTLETS.get(article["outlet"])
            if not outlet and article["outlet"] not in OFFICIAL:
                continue  # an outlet that is no longer read
            for number, claim in enumerate(article["claims"]):
                key = article["key"], number
                if settled.get(key, {}).get("notice") in gone:
                    continue
                found.append({**claim, "key": key, "article": article["key"], "article_marks": article["marks"], "at": article["at"],
                              "outlet": article["outlet"], "owner": outlet.owner if outlet else article["outlet"].split(":")[0], "official": not outlet, "live": article["outlet"] == instagram.OUTLET,
                              "name": outlet.name if outlet else OFFICIAL[article["outlet"]], "url": article["key"].split("#")[0]})
        return found

    def _covered(self, events):
        """[(event, its pieces of road), ...]"""
        found = []
        for event in events:
            try:
                found.append((event, [p[:3] for p in self.trips.cover(*spot(event))]))
            except UnknownPlace:
                continue
        return found

    def _known(self, mine, shown, settled):
        """The event on screen that some claims talk about: one where they already are, or the one of their place."""
        already = {settled[v["key"]]["notice"] for v in mine if settled.get(v["key"], {}).get("notice")}
        world, best = claims.map_of(self.trips), (0, None)
        for event, pieces in shown:
            if already & {event["id"], *(n["id"] for n in event["history"])}:
                return event
            placed = [v for v in mine if v["pieces"]]
            inside = sum(same.backs(v, pieces, world) for v in placed)
            if placed and inside * 2 > len(placed) and inside > best[0]:
                best = inside, event
        return best[1]

    def gather(self):
        """Look at everything that was read: publish what is sure enough and ask about the rest.

        Returns what it did: [("publish", notice), ("renew", notice), ("ask", draft), ...]
        """
        with self._busy:
            now, settled, done = self.clock.now(), self.store.settled(), []
            voices, self._hunt_until = self.voices(now, settled), 0
            if not voices:
                return done
            shown = self._covered(board(self.store, self.trips, now)["events"])

            def known(mine):
                event = self._known(mine, shown, settled)
                return event and {"status": event["status"], "at": event["published_at"]}

            found = same.decide(voices, now, same.model(), claims.map_of(self.trips), known)
            self._hunt_until = max((v["at"] + HUNT for e in found if e["do"] == "ask" and e["why"] in ("few", "one place") for v in e["voices"]), default=0)
            placed = {(v["article"], code) for e in found if e["place"] for v in e["members"] for code in v["codes"]}
            for event in sorted(found, key=lambda e: (e["do"] != "publish", -SEVERITY.get(e["status"], 0))):
                if event["do"] == "ask" and not event["place"] and any((v["article"], code) in placed for v in event["members"] for code in v["codes"]):
                    continue  # the same article already says it with its place
                try:
                    did = self._act(event, shown, settled, now)
                except (Rejected, UnknownPlace) as error:
                    log.warning("not published by itself: %s", error)
                    continue
                except Exception:  # one odd event must not stop the rest
                    log.exception("an event could not be decided")
                    continue
                if did:
                    done.append(did)
                    shown, settled = self._covered(board(self.store, self.trips, now)["events"]), self.store.settled()
        for what, item in done:  # outside: Telegram can take long
            self._tell(what, item)
        return done

    def _act(self, event, shown, settled, now):
        mine, place = event["members"], event["place"]
        keys, on_screen = [v["key"] for v in mine], self._known(mine, shown, settled)
        if event["do"] == "wait":
            left = on_screen and on_screen["expires_at"] - now
            again = (event["why"] == "known" and event["voices"] and on_screen and event["status"] == on_screen["status"] != "open" and left < RENEW
                     and event["count"] >= event["need"] and now - max(v["at"] for v in event["voices"]) < same.FRESH and self.alone)
            if on_screen:
                self.store.settle(keys, notice=on_screen["id"])
            if not again:
                return None
            place = {key: on_screen[key] for key in ("section", "km_from", "km_to")}
        elif place and (here := self._same_place(place, shown)):
            # Another damage of a stretch that is already closed changes nothing for whoever travels
            if not on_screen and SEVERITY[here["status"]] >= SEVERITY[event["status"]]:
                if not here["expired"]:
                    self.store.settle(keys, notice=here["id"])
                    return None
                on_screen = here
        waiting = next((settled[key]["draft"] for key in keys if settled.get(key, {}).get("draft")), None)
        why = event["why"]
        if event["do"] == "publish" and self._withdrawn_here(place, now):
            why = "withdrawn"
        elif event["do"] == "publish" and not self.alone:
            why = "off"
        form = {**(place or {"section": None, "km_from": None, "km_to": None}), "status": event["status"], "hours": LASTS, "text": told(event["status"], event["voices"]),
                "event": on_screen["event"] if on_screen else None, "voices": [{key: v[key] for key in ("name", "url", "at", "who")} for v in event["voices"]]}
        official = next((v for v in event["voices"] if v["official"]), None)
        first = official or max(event["voices"], key=lambda v: (bool(v["who"]), v["at"]))
        at = min(now, max(v["at"] for v in event["voices"]))
        if event["do"] != "ask" and why in ("enough", "known"):
            notice = self.store.add_notice(check({**form, "source": "pc" if official else "press", "url": first["url"],
                                                  "published_at": at, "auto": True}, self.trips, now), form["event"])
            self.store.settle(keys, notice=notice["id"])
            if waiting:
                self.store.close_draft(waiting)
            return "renew" if event["do"] == "wait" else "publish", notice
        title = f"{STATUSES[event['status']]}: {self.trips.where(*spot(form)) if place else self._around(event['voices'])}"
        body = f"{form['text']} {doubt(why, event['voices'], event['status'])}"
        if waiting:
            if (draft := self.store.draft(waiting)) and draft["open"]:  # it was already asked: only what it says changes
                self.store.change_draft(waiting, title, body, at, form)
            self.store.settle(keys, draft=waiting)
            return None
        draft = self.store.add_draft("press:%s#%d" % min(keys), "pc" if official else "press", first["url"], title, body, at, form)
        self.store.settle(keys, draft=draft["id"])
        return "ask", draft

    def _same_place(self, place, shown):
        world, pieces = claims.map_of(self.trips), [p[:3] for p in self.trips.cover(*spot(place))]
        voice = {"how": "km" if place["km_to"] is None and place["km_from"] is not None else "stretch", "pieces": pieces}
        return next((event for event, there in shown if same.backs(voice, there, world)), None)

    def _withdrawn_here(self, place, now):
        """What a person withdrew is not published again without that person."""
        gone = [n for n in self.store.changed_since(now - same.WINDOW) if n["withdrawn"]]
        return bool(self._same_place(place, self._covered(gone)))

    def _around(self, voices):
        """The towns or the road that they name, when nobody says the place."""
        world = claims.map_of(self.trips)
        road = next((v["road"] for v in voices if v["road"]), None)
        towns = list(dict.fromkeys(world.main.get(code, "") for v in voices for code in v["codes"]))[:3]
        names = [next((p["name"] for p in self.trips.all if p["town"][:5] == world.codes.get(t)), t.title()) for t in towns if t]
        return self.trips.highway_names[road] if road else ", ".join(names) or "sin lugar"

    def _tell(self, what, item):
        if not self.bot:
            return
        try:
            if what == "publish":
                self.bot.deliver(item)
            if what != "renew":
                self.bot.newsroom.tell(what, item)
        except Exception:  # the notice is already on the map: the bot tries again what did not arrive
            log.exception("%s was not told", what)
