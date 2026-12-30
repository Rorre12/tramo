"""Where a notice is published: from the panel, from Telegram or, when what was read is enough, by itself.

Every notice on screen is a case, and each post of Civil Protection opens one, changes it or ends it: a tree fell, they
are taking it away, the hill came down, one lane is open, it is free. The media complete what it does not say, confirm
it and, when it is silent, are enough if several agree. A case that nobody talks about any more expires and says so.

What is published by itself says it, quotes every source with its link and reaches the editors with a button to
withdraw it. What is not sure enough waits in the panel, and Tramo goes on looking for who confirms it.
"""
import logging
import threading
from collections import Counter

from tramo import cause, civil, claims, instagram, same, signs
from tramo.config import local
from tramo.notices import HOUR, SEVERITY, Rejected, called, check, on_screen, quoting, spot, title
from tramo.press import OUTLETS
from tramo.trips import UnknownPlace

log = logging.getLogger("tramo.desk")
OFFICIAL = dict.fromkeys(("pc", instagram.OUTLET), "Protección Civil Chiapas")  # what the readers bring from the authorities themselves
HUNT = 4 * HOUR        # how long a closure that one more voice would confirm makes Tramo read more often
RENEW = 6 * HOUR       # with less than this left, new voices that say the same make it last longer
AGAIN = HOUR           # Civil Protection says the same again after this: the notice is as new as its last word
LOOK = 600             # seconds after which everything is thought again, although nobody said anything new
MOST = 4               # voices that a notice names: the line has to fit in a phone
WHY = {"no exact place": "Ninguna dice el lugar exacto.",
       "one place": "Solo una fuente dice el lugar exacto.", "they do not agree": "Las fuentes no dicen lo mismo del paso.",
       "withdrawn": "Ahí retiraste un aviso hace poco.", "off": "La publicación automática está apagada."}


# What a notice adds, in the order in which it is told, and what each one leaves without sense
ORDER = {"lane": ("foot", "later"), "foot": (), "rocks": ("falling",), "falling": (), "later": (), "light": (), "opens": (), "out": ()}


def and_list(words):
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} y {words[-1]}"


def phrase(note):
    """What a note says, to go inside a sentence."""
    day = "day" in note and "{2} de {1}".format(*(int(n) if i != 1 else claims.MONTHS[int(n) - 1] for i, n in enumerate(note["day"].split("-"))))
    return {"foot": "no se puede cruzar ni a pie", "falling": "puede caer más material", "rocks": "sigue cayendo material", "lane": "ya limpiaron un carril",
            "light": f"primero pasarían autos y camionetas{', si el clima lo permite' if note.get('weather') else ''}",
            "later": f"la limpieza empezaría el {day} temprano", "opens": f"esperan abrir el {day}", "out": "ya apagaron el incendio"}[note["kind"]]


def added(notes, main=()):
    """What else is known. What the source of the notice says goes alone, and the rest with its name:
    'Ya limpiaron un carril, pero sigue cayendo material. Diario de Chiapas agrega que no se puede cruzar ni a pie.'"""
    by, lines = {}, []
    for note in sorted(notes, key=lambda n: list(ORDER).index(n["kind"])):
        by.setdefault("" if note["by"] in main else note["by"], []).append(note)
    for who, mine in sorted(by.items(), key=lambda item: item[0] != ""):
        said = {n["kind"]: phrase(n) for n in mine}
        if who:
            lines.append(f"{who} agrega que {and_list(list(said.values()))}")
            continue
        if "lane" in said:
            lines.append(f"{said.pop('lane')}, pero {said.pop('rocks', None) or said.pop('falling', None) or 'todavía no abren'}")
        now = [said.pop(kind) for kind in ("foot", "rocks", "falling") if kind in said]
        lines += ([and_list(now)] if now else []) + list(said.values())
    return [f"{line[0].upper()}{line[1:]}." for line in lines]


def exactly(voices):
    """The cause as closely as it is known: what the authority says and, of what it does not, what most of the media say."""
    counted = Counter(kind for v in voices for kind in v.get("kinds") or ())
    official = [kind for v in voices if v["official"] for kind in v.get("kinds") or ()]
    found = []
    for kind in dict.fromkeys(official + [kind for kind, _ in counted.most_common()]):
        if kind == "smoke" or not cause.exact(cause.KINDS[kind][0], found):
            found.append(kind)
    return found


def told(status, voices, causes=(), working=False, vague=False, place_by=None, near="", notes=(), kinds=(), flow=""):
    """What a notice made of several sources says, with our own words: 'Cierre total por un derrumbe, según ...'"""
    counted = Counter(cause for v in voices for cause in v["causes"] if not causes or cause in causes)
    # Of a crash with a tanker, the tanker is what matters
    main = max(counted, key=lambda c: (counted[c], c == "spill" and "tanker" in (kinds or exactly(voices))), default=None) or next(iter(causes), None)
    because = f" por {cause.because(main, kinds or exactly(voices))}" if main and status != "open" else ""
    start = {"open": "Volvió a haber paso", "caution": "Hay daños en el camino"}.get(status, title(status, flow))
    said = [{**v, "who": []} for v in voices] if any(v["official"] for v in voices) else voices  # it does not quote itself
    by = f", cerca de {near}" if near and vague and status != "open" else ""
    return " ".join([f"{start}{because}{by}, según {quoting(said, True)}."] + ["Ya trabajan en el lugar."] * bool(working and status != "open" and not any(n["kind"] == "lane" for n in notes))
                    + ([f"El lugar exacto lo da {place_by}."] if place_by else ["Todavía no se sabe el punto exacto."] if vague and status != "open" else [])
                    + (added(notes, {v["name"] for v in voices if v["official"] or len(voices) == 1} | {OFFICIAL["pc"] for v in voices if "pc" in v["who"]}) if status != "open" else []))


def doubt(why, voices, status=None):
    """Why Tramo asks instead of publishing."""
    if why != "few":
        return WHY[why]
    if all(v["official"] for v in voices):
        return "Protección Civil no dice en qué punto. Tramo lo sigue buscando en los medios." if status != "open" else "No queda claro cuál de los cierres terminó."
    many = f"Lo dicen {len(voices)} fuentes" if len(voices) > 1 else "Solo lo dice una fuente"
    return (f"{many}." if any(v["official"] or v["who"] for v in voices) else f"{many} y no {'citan' if len(voices) > 1 else 'cita'} a ninguna autoridad.") + " Tramo sigue buscando quién lo confirme."


class Desk:
    def __init__(self, store, trips, clock, bot=None):
        self.store, self.trips, self.clock, self.bot = store, trips, clock, bot
        self._hunt_until, self._look_at, self._mark = 0, 0, None
        self._pairs = {}  # the evidence between two claims, so that it is measured once
        self._busy = threading.RLock()

    # By a person

    def publish(self, form):
        """Save a notice, or say in Spanish what it lacks. Whoever calls this also has to deliver it."""
        with self._busy:
            event = form.get("event")
            before = next((h[0] for h in self.store.events() if h[0]["event"] == event), None) if event is not None else None
            if event is not None and not before:
                raise Rejected("El aviso que quieres actualizar ya no existe.")
            if before:  # what is known of the case goes on
                form = {**{key: before[key] for key in ("causes", "sites", "codes")}, **form}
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

    def ask(self, draft):
        """A bulletin tells how a road is. Its page gives the day and not the hour, so a person decides, unless a case
        already says the same."""
        said = draft["suggestion"]
        case = said.get("section") and self.event_at({"km_from": None, "km_to": None, **said})
        if case and said.get("status") in (None, case["status"]):
            self.store.close_draft(draft["id"])
        else:
            self._tell("ask", draft)

    def event_at(self, place):
        """The notice on screen of a place, or None."""
        return self._same_place(place, self.cases())

    # By itself

    def hunting(self):
        """Whether something happened not long ago: a case that goes on, or a closure that waits for one more voice."""
        return self.clock.now() < self._hunt_until

    def voices(self, now, settled):
        """What every source said in the last hours, without what a person withdrew. A medium that tells today how the road
        was yesterday is heard as yesterday: it does not say that it is still so."""
        found, gone = [], {n["id"]: n["withdrawn"] for n in self.store.changed_since(now - same.WINDOW) if n["withdrawn"]}
        for article in self.store.articles(now - same.WINDOW):
            outlet = OUTLETS.get(article["outlet"])
            if not outlet and article["outlet"] not in OFFICIAL:
                continue  # an outlet that is no longer read
            for number, claim in enumerate(article["claims"]):
                key = article["key"], number
                if settled.get(key, {}).get("notice") in gone:
                    continue
                found.append({**claim, "key": key, "article": article["key"], "article_marks": article["marks"], "at": claims.how_it_was(claim, article["at"]) if outlet else article["at"],
                              "outlet": article["outlet"], "owner": outlet.owner if outlet else article["outlet"].split(":")[0], "official": not outlet, "live": article["outlet"] == instagram.OUTLET, "working": claim.get("working", False),
                              "name": outlet.name if outlet else OFFICIAL[article["outlet"]], "url": article["key"].split("#")[0]})
        return found

    def shut(self):
        """{event: (lon, lat)} of the closures on screen, also the ones that nobody has confirmed: where to look at the traffic.
        Not if only the stretch is known: the cars that go by its middle say nothing of the place that is shut."""
        found = {}
        for history, pieces in on_screen(self.store, self.trips, self.clock.now()):
            if history[0]["status"] == "closed" and not history[0]["vague"]:
                section, start, end, _ = max(pieces, key=lambda p: p[2] - p[1])
                found[history[0]["event"]] = self.trips.place(*spot(history[0]))["point"] or self.trips.roads[section].point_at((start + end) / 2)
        return found

    def cases(self):
        """Every notice on screen, with what is needed to know who talks about it."""
        world, found = claims.map_of(self.trips), []
        for history, pieces in on_screen(self.store, self.trips, self.clock.now()):
            last, pieces = history[0], [p[:3] for p in pieces]
            causes = last["causes"] or [cause for cause, words in claims.CAUSES.items() if words.search(claims.lower(last["text"]))]
            found.append({**last, "pieces": pieces, "causes": causes, "codes": list({*last["codes"], *world.along(pieces)}), "at": last["published_at"],
                          "before": {n["status"] for n in history[1:]} - {last["status"]}, "ids": {n["id"] for n in history}})
        return found

    def gather(self):
        """Look at what was read: publish what is sure enough, bring every case up to date and look for the rest.

        Returns what it did: [("publish", notice), ("complete", notice), ("backed", notice), ("renew", notice), ("ask", draft),
        ("note", draft), ...]. A case that opens or changes, and what completes it, is told to the travellers and to the
        editors. That it goes on the same, only to who has heard nothing for hours. That somebody else confirms it, or a
        question, only to the editors, and the others to nobody.
        """
        with self._busy:
            now, mark = self.clock.now(), self.store.mark()
            if mark == self._mark and now < self._look_at:
                return []
            for draft in self.store.open_drafts():  # nobody confirmed it, and it is not news any more
                if draft["key"].startswith("press:") and now - draft["published_at"] > same.WINDOW:
                    self.store.close_draft(draft["id"])
            settled = self.store.settled()
            voices, self._hunt_until = self.voices(now, settled), 0
            done = self._hear([v for v in voices if v["live"]], [v for v in voices if not v["live"]], settled, now) if voices else []
            done += self._weigh([v for v in voices if not v["live"]], [v for v in voices if v["live"] and v["status"] == "open"], now) if voices else []
            alive = [case for case in self.cases() if case["status"] != "open"]
            self._hunt_until = max([self._hunt_until, *(case["at"] + HUNT for case in alive)])
            if any(sign["sure"] and sign["kind"] != case["status"] for case in alive if (sign := signs.of(self.store, case, now))):
                self._hunt_until = max(self._hunt_until, now + 2 * LOOK)  # it seems that something changed: somebody will tell it soon
            self._mark, self._look_at = self.store.mark(), now + LOOK
        for what, item in done:  # outside: Telegram can take long
            self._tell(what, item)
        return done

    # What Civil Protection says

    def _hear(self, official, media, settled, now):
        """Each post of Civil Protection that is still to be used, in the order in which they came out."""
        done, world = [], claims.map_of(self.trips)
        for voice in sorted(official, key=lambda v: v["at"]):
            if voice["key"] in settled or now - voice["at"] > same.FRESH:
                continue
            try:
                did = self._follow(voice, media, [o for o in official if o["status"] == "open" and o["at"] > voice["at"]], world, now)
            except (Rejected, UnknownPlace) as error:
                log.warning("not published by itself: %s", error)
                continue
            except Exception:  # one odd post must not stop the rest
                log.exception("a post could not be decided")
                continue
            if did:
                done.append(did)
        for case in self.cases():  # a stretch that was published without its exact place: somebody may give it later
            if case["vague"] and case["auto"] and self.alone and not case["expires_at"] <= now:
                place, vague, by = same.complete({**case, "how": "stretch", "status": case["status"], "day": None}, media, same.model(), world)
                if by and not vague:
                    done.append(("complete", self._complete(case, now, **place, vague=False, placed=by["name"], voices=self._with(case, [by]))))
                else:
                    self._hunt_until = max(self._hunt_until, case["at"] + HUNT)
        return done

    def _follow(self, voice, media, ended, world, now):
        """What one post of Civil Protection does with the cases on screen."""
        status, key = voice["status"], [voice["key"]]
        case, sure = same.follows(voice, self.cases(), world)
        if case and voice["at"] <= case["at"] and case["source"] == "pc":  # it was already told with something newer
            self.store.settle(key, notice=case["id"])
            if case["auto"] and self.alone and case["url"] == voice["url"] and voice["at"] == case["at"] and status == case["status"]:
                self._correct(case, voice, now)
            return None
        if case and not sure and status == "open":  # two closures on that road, and it does not say which one ended
            return self._wait(voice, "ask", None, case["event"], now)
        if case and sure:
            if status == "caution":  # they talk of the damage or of the works: the road is as it was
                status = case["status"]
            exact = same.complete(voice, (), same.model(), world)[0] if voice["how"] in same.EXACT else None
            new_cause = status != "open" and same.another(voice["causes"], case["causes"])
            better = {"place": exact, "vague": False} if exact and case["vague"] else {}
            if status == case["status"] and not new_cause and not better and voice["working"] == case["working"] and voice.get("flow", "") in ("", case["flow"]) and not self._news(case, [voice], now) and (voice["at"] - case["at"] < AGAIN or status == "open"):
                self.store.settle(key, notice=case["id"])
                return None
            if not self.alone:
                return self._wait(voice, "ask", better.get("place") or {key: case[key] for key in ("section", "km_from", "km_to")}, case["event"], now, "off")
            notice = self._change(case, voice, now, status=status, at=voice["at"], **better)
            self.store.settle(key, notice=notice["id"])
            if status != case["status"] or new_cause:
                return "publish", notice
            return "complete" if better or self._news(case, [voice], now) else "renew", notice  # that they work there is seen in the page
        if case:
            self.store.settle(key, notice=case["id"])
            return None
        if status == "open":  # nothing was closed here, and what the media still tell about it is late
            self.store.settle(key)
            return None
        if status == "caution" and not set(voice["causes"]) & same.DANGER:
            self.store.settle(key)
            return None
        if voice["pieces"] and any(o["pieces"] and claims.apart(o["pieces"], voice["pieces"], self.trips) <= same.BESIDE_M for o in ended):
            self.store.settle(key)  # Tramo was not listening, and it is already over
            return None
        place, vague, by = same.complete(voice, media, same.model(), world)
        if not place or status == "caution" and vague:  # it says it is closed, and not where: the media may know
            if status != "caution":
                self._hunt_until = max(self._hunt_until, voice["at"] + HUNT)
                if voice["how"] != "own":  # a person is asked if it names the road, and only told in the panel if not
                    return self._wait(voice, "ask" if voice["pieces"] else "note", place, None, now)
            return None
        gone = self._withdrawn_here(place)
        if gone and gone["withdrawn"] >= voice["at"] or not self.alone:
            return self._wait(voice, "ask", place, None, now, "off" if not self.alone else "withdrawn")
        notice = self._save(voice, now, place=place, vague=vague, place_by=by, status=status, at=voice["at"])
        self.store.settle(key + ([by["key"]] if by else []), notice=notice["id"])
        if waiting := self.store.draft(self._name(voice)):
            self.store.close_draft(waiting["id"])
        return "publish", notice

    def _save(self, voice, now, place, status, at, vague=False, place_by=None, event=None, voices=(), causes=None, sites=None, codes=None, working=None, near=None, notes=(), kinds=(), flow=""):
        """A notice with what Civil Protection says."""
        working = voice["working"] if working is None else working
        said = [{key: v[key] for key in ("name", "url", "at", "who")} for v in ([voice] if voice.get("official") else []) + ([place_by] if place_by else [])]
        everyone = list({v["name"]: v for v in (*voices, *said)}.values())[:MOST]
        near = near or voice.get("near", "")
        notes = self._notes(notes, [voice], working, now) if status != "open" else []
        flow, about = voice.get("flow") or flow, causes or voice["causes"]
        kinds = exactly([{**voice, "official": True}, {"official": False, "kinds": kinds}])
        text = told(status, [{**voice, "official": True, "name": OFFICIAL["pc"], "who": []}], causes or (), working, vague, place_by and place_by["name"], near, notes, kinds, flow)
        return self.store.add_notice(check({**place, "status": status, "hours": cause.lasts(status, about, notes), "text": text, "source": "pc", "kinds": kinds, "flow": flow, "url": voice["url"], "published_at": min(at, now), "auto": True,
                                            "voices": everyone if len(everyone) > 1 else [], "vague": vague, "working": working and status != "open", "near": near, "notes": notes, "placed": place_by and place_by["name"],
                                            "causes": about, "sites": sites or voice["sites"], "codes": codes or voice["codes"]}, self.trips, now), event)

    def _change(self, case, voice, now, status=None, at=None, place=None, vague=None, place_by=None):
        """The next notice of a case: what the post says, and what was already known of the rest."""
        at = max(at, case["at"])  # a post can be read after an article that came out later, and it still decides
        backing = [v for v in case["voices"] if v["name"] != OFFICIAL["pc"]] if status in (None, case["status"]) else []  # they said how it was before
        return self._save(voice, now, place or {key: case[key] for key in ("section", "km_from", "km_to")}, status or case["status"], at,
                          case["vague"] if vague is None else vague, place_by, case["event"], [{"name": OFFICIAL["pc"], "url": voice["url"], "at": at, "who": []}] + backing,
                          list(voice["causes"]) if not case["causes"] or same.another(voice["causes"], case["causes"]) else case["causes"],
                          list(dict.fromkeys((*case["sites"], *voice["sites"]))), list(dict.fromkeys((*case["codes"], *voice["codes"]))),
                          near=case["near"], notes=case["notes"] if status in (None, case["status"]) else (),
                          kinds=() if same.another(voice["causes"], case["causes"]) else case["kinds"], flow=case["flow"] if status in (None, case["status"]) else "")

    def _news(self, case, voices, now):
        """What some voices say for whoever goes there that the case does not have yet."""
        have, found = {n["kind"] for n in case["notes"]} | ({"later"} if case["working"] else set()), []
        have |= {kind for one in have for kind in ORDER[one]}
        for voice in sorted(voices, key=lambda v: (not v["official"], -v["at"])):
            for note in voice.get("notes") or ():
                if note["kind"] not in have and note.get("day", "9") >= local(now).date().isoformat():
                    have |= {note["kind"], *ORDER[note["kind"]]}
                    found.append({**note, "by": OFFICIAL["pc"] if voice["official"] else voice["name"], "at": voice["at"]})
        return found

    def _notes(self, had, voices, working, now):
        """What is known now: what was, with who says it last, and the news. What time or something newer denies is left out."""
        news, today = self._news({"notes": had, "working": working}, voices, now), local(now).date().isoformat()
        again = {n["kind"]: v["at"] for v in voices if v["official"] for n in v.get("notes") or ()}
        kept = [{**n, "by": OFFICIAL["pc"], "at": again[n["kind"]]} if n["kind"] in again else n for n in had] + news
        gone = {kind for n in kept for kind in ORDER[n["kind"]]} | ({"later"} if working else set())
        return [n for n in kept if n["kind"] not in gone and n.get("day", "9") >= today and (n["by"] == OFFICIAL["pc"] or now - n.get("at", 0) < 24 * HOUR)]

    def _with(self, case, voices):
        """Who says it, with some more."""
        own = case["voices"] or ([{"name": OFFICIAL["pc"], "url": case["url"], "at": case["at"], "who": []}] if case["source"] == "pc" else [])
        names = {v["name"] for v in own}
        return (own + [{key: v[key] for key in ("name", "url", "at", "who")} for v in voices if v["name"] not in names])[:MOST] if own else []

    def _complete(self, case, now, **new):
        """The next notice of a case that goes on as it was, with something more that is known of it. It is as old as the
        one before: what Civil Protection says after it still decides."""
        case = {**case, **new}
        said = [{**v, "official": False, "causes": case["causes"]} for v in case["voices"]] if case["source"] == "press" else \
            [{"name": OFFICIAL["pc"], "official": True, "who": [], "causes": case["causes"]}]
        text = told(case["status"], said, case["causes"], case["working"], case["vague"], case["placed"], case["near"], case["notes"], case["kinds"], case["flow"])
        return self.store.add_notice(check({**case, "text": text, "hours": cause.lasts(case["status"], case["causes"], case["notes"]), "published_at": case["at"], "adds": True,
                                            "since": case["since"] or case["confirmed_at"]}, self.trips, now), case["event"])

    def _correct(self, case, voice, now):
        """The same post, understood better than the first time. The page says it, and nobody is told twice."""
        kinds, flow = exactly([{**voice, "official": True}, {"official": False, "kinds": case["kinds"]}]), voice.get("flow") or case["flow"]
        if voice["causes"] and (voice["causes"], kinds, flow) != (case["causes"], case["kinds"], case["flow"]):
            self._complete(case, now, causes=voice["causes"], kinds=kinds, flow=flow, working=voice["working"] or case["working"])

    def _name(self, voice):
        return "press:%s#%d" % voice["key"]

    def _wait(self, voice, what, place, event, now, why="few"):
        """What Civil Protection says and Tramo cannot place alone, once. Only a closure interrupts a person."""
        name = self._name(voice)
        if self.store.has_draft(name):
            return None
        form = {**(place or {"section": None, "km_from": None, "km_to": None}), "status": voice["status"], "hours": cause.lasts(voice["status"], voice["causes"]), "event": event, "flow": voice.get("flow", ""), "kinds": voice.get("kinds", []),
                "text": told(voice["status"], [voice], working=voice["working"], flow=voice.get("flow", "")), "voices": []}
        where = self.trips.where(*spot(form)) if place else self._around([voice])
        name_of = f"{called(form)}: {where}"
        if any(d["source"] == "pc" and d["title"] == name_of and voice["at"] - d["published_at"] < HUNT for d in self.store.open_drafts()):
            return None  # it is the same news again
        draft = self.store.add_draft(name, "pc", voice["url"], name_of, f"{form['text']} {doubt(why, [voice], voice['status'])}", min(voice["at"], now), form)
        return "note" if why == "few" and voice["status"] == "one_lane" else what, draft

    # What the media say

    def _weigh(self, voices, opened, now):
        """What the media tell: it confirms the cases on screen, changes them if enough agree, or makes a new one."""
        if not voices:
            return []
        settled, done, cases, world = self.store.settled(), [], self.cases(), claims.map_of(self.trips)
        alive = {v["key"] for v in voices}
        self._pairs = {pair: found for pair, found in self._pairs.items() if pair[0] in alive and pair[1] in alive}

        def known(mine):
            if case := self._known(mine, cases, settled):
                sign = signs.of(self.store, case, now)
                return {"status": case["status"], "at": case["at"], "before": case["before"], "official": case["source"] == "pc", "sign": sign and sign["sure"] and sign["kind"], "place": {key: case[key] for key in ("section", "km_from", "km_to")}}
            # Civil Protection already said that it is open: a closure that the media tell now is of before
            free = next((o for o in opened if o["pieces"] and any(v["pieces"] and claims.apart(o["pieces"], v["pieces"], self.trips) <= same.BESIDE_M for v in mine)), None)
            return free and {"status": "open", "at": free["at"], "before": {"closed", "one_lane", "caution"}}

        found = same.decide(voices, now, same.model(), world, known, self._pairs)
        self._hunt_until = max([self._hunt_until, *(v["at"] + HUNT for e in found if e["do"] == "ask" and e["why"] in ("few", "one place") for v in e["voices"])])
        placed = {(v["article"], code) for e in found if e["place"] for v in e["members"] for code in v["codes"]}
        for event in sorted(found, key=lambda e: (e["do"] != "publish", -SEVERITY.get(e["status"], 0))):
            if event["do"] == "ask" and not event["place"] and any((v["article"], code) in placed for v in event["members"] for code in v["codes"]):
                continue  # the same article already says it with its place
            try:
                did = self._act(event, cases, settled, now)
            except (Rejected, UnknownPlace) as error:
                log.warning("not published by itself: %s", error)
                continue
            except Exception:  # one odd event must not stop the rest
                log.exception("an event could not be decided")
                continue
            if did:
                done.append(did)
                cases, settled = self.cases(), self.store.settled()
        return done

    def _known(self, mine, cases, settled):
        """The case that some claims talk about: one where they already are, or the one of their place."""
        already = {settled[v["key"]]["notice"] for v in mine if settled.get(v["key"], {}).get("notice")}
        world, best = claims.map_of(self.trips), (0, None)
        for case in cases:
            if already & case["ids"]:
                return case
            placed = [v for v in mine if v["pieces"]]
            inside = sum(same.backs(v, case["pieces"], world) for v in placed)
            if placed and inside * 2 > len(placed) and inside > best[0]:
                best = inside, case
        return best[1]

    def _confirm(self, case, event, now):
        """The media that say the same as a notice are named in it, and what they add completes it."""
        same_state = [v for v in event["all"] if v["status"] == case["status"] or any(n["kind"] == "out" for n in v.get("notes") or ())]
        voices, news = self._with(case, same_state), self._news(case, same_state, now)
        kinds = exactly([{"official": True, "kinds": case["kinds"]}, *({**v, "official": False} for v in same_state if set(v["causes"]) & set(case["causes"]))])
        closer = any(cause.because(c, kinds) != cause.because(c, case["kinds"]) for c in case["causes"][:1])  # the media know what fell or what burned
        working = case["working"] or any(v["working"] for v in same_state)
        if self.alone and case["auto"] and case["expires_at"] > now and (news or closer or working and not case["working"]):
            notes = self._notes(case["notes"], same_state, working, now)
            return "complete" if news or closer else "renew", self._complete(case, now, voices=voices, notes=notes, working=working, kinds=kinds)
        if len(voices) > max(1, len(case["voices"])):
            self.store.back(case["id"], voices)
            if len(case["voices"]) < 2:  # from the second one on, it is one more
                return "backed", self.store.notice(case["id"])
        return None

    def _act(self, event, cases, settled, now):
        mine, place = event["members"], event["place"]
        keys, case = [v["key"] for v in mine], self._known(mine, cases, settled)
        if event["do"] == "wait":
            left = case and case["expires_at"] - now
            again = (event["why"] == "known" and event["voices"] and case and event["status"] == case["status"] != "open" and left < RENEW
                     and event["count"] >= event["need"] - 1 and now - max(v["at"] for v in event["voices"]) < same.FRESH and self.alone)
            did = None
            if case:
                self.store.settle(keys, notice=case["id"])
                if event["why"] == "known":
                    did = self._confirm(case, event, now)
            if not again or did and did[0] != "backed":
                return did
            place = {key: case[key] for key in ("section", "km_from", "km_to")}
        elif place and (here := self._same_place(place, cases)):
            # Another damage of a stretch that is already closed changes nothing for whoever travels
            if not case and SEVERITY[here["status"]] >= SEVERITY[event["status"]]:
                if here["expires_at"] > now:
                    self.store.settle(keys, notice=here["id"])
                    return None
                case = here
        waiting = next((settled[key]["draft"] for key in keys if settled.get(key, {}).get("draft")), None)
        why = event["why"]
        if event["do"] == "publish" and self._withdrawn_here(place):
            why = "withdrawn"
        elif event["do"] == "publish" and not self.alone:
            why = "off"
        known = {key: list(dict.fromkeys((*(case[key] if case else ()), *(x for v in event["all"] for x in v[key])))) for key in ("causes", "sites", "codes")}
        if case and case["causes"] and not same.another(known["causes"][len(case["causes"]):], case["causes"]):
            known["causes"] = case["causes"]  # the same event with other words
        vague = bool(case and case["vague"] and place and place["km_to"] == case["km_to"])
        same_state, working = case if case and case["status"] == event["status"] else {"notes": [], "working": False}, any(v["working"] for v in event["voices"])
        notes = self._notes(same_state["notes"], event["voices"], working, now) if event["status"] != "open" else []
        flow = next((v["flow"] for v in event["voices"] if v.get("flow")), case["flow"] if case and case["status"] == event["status"] else "")
        kinds = exactly(event["voices"] + ([{"official": False, "kinds": case["kinds"]}] if case else []))
        near = case["near"] if case else next((v["near"] for v in event["voices"] if v.get("near")), "")
        form = {**(place or {"section": None, "km_from": None, "km_to": None}), "status": event["status"], "hours": cause.lasts(event["status"], known["causes"], notes), "kinds": kinds, "flow": flow,
                "text": told(event["status"], event["voices"], known["causes"], working, vague, near=near, notes=notes, kinds=kinds, flow=flow),
                "event": case["event"] if case else None, "voices": [{key: v[key] for key in ("name", "url", "at", "who")} for v in event["voices"]]}
        official = next((v for v in event["voices"] if v["official"]), None)
        first = official or max(event["voices"], key=lambda v: (bool(v["who"]), v["at"]))
        at = min(now, max(v["at"] for v in event["voices"]))
        if event["do"] != "ask" and why in ("enough", "known"):
            notice = self.store.add_notice(check({**form, **known, "vague": vague, "near": near, "notes": notes, "working": working and event["status"] != "open", "source": "pc" if official else "press",
                                                  "url": first["url"], "published_at": at, "auto": True}, self.trips, now), form["event"])
            self.store.settle(keys, notice=notice["id"])
            if waiting:
                self.store.close_draft(waiting)
            return "renew" if event["do"] == "wait" else "publish", notice
        name = f"{called(form)}: {self.trips.where(*spot(form)) if place else self._around(event['voices'])}"
        body = f"{form['text']} {doubt(why, event['voices'], event['status'])}"
        # Only what depends on a person interrupts one: that somebody withdrew it, or the switch
        form["told"] = why in ("withdrawn", "off")
        if waiting:
            self.store.settle(keys, draft=waiting)
            draft = self.store.draft(waiting)
            if not draft["open"]:
                return None
            asked, form["told"] = draft["suggestion"].get("told"), form["told"] or draft["suggestion"].get("told", False)
            self.store.change_draft(waiting, name, body, at, form)  # it already waits: only what it says changes
            return ("ask", self.store.draft(waiting)) if form["told"] and not asked else None
        draft = self.store.add_draft("press:%s#%d" % min(keys), "pc" if official else "press", first["url"], name, body, at, form)
        self.store.settle(keys, draft=draft["id"])
        return "ask" if form["told"] else "note", draft

    def _same_place(self, place, cases):
        world, pieces = claims.map_of(self.trips), [p[:3] for p in self.trips.cover(*spot(place))]
        voice = {"how": "km" if place["km_to"] is None and place["km_from"] is not None else "stretch", "pieces": pieces}
        return next((case for case in cases if same.backs(voice, case["pieces"], world)), None)

    def _withdrawn_here(self, place):
        """What a person withdrew at a place not long ago, or None."""
        gone = [n for n in self.store.changed_since(self.clock.now() - same.WINDOW) if n["withdrawn"]]
        return self._same_place(place, [{**n, "pieces": [p[:3] for p in self.trips.cover(*spot(n))]} for n in gone])

    def _around(self, voices):
        """The towns or the road that they name, when nobody says the place."""
        world = claims.map_of(self.trips)
        road = next((v["road"] for v in voices if v["road"]), None)
        towns = list(dict.fromkeys(world.main.get(code, "") for v in voices for code in v["codes"]))[:3]
        names = [next((p["name"] for p in civil.seats(self.trips) if p["town"][:5] == world.codes.get(t)), t.title()) for t in towns if t]
        return self.trips.highway_names[road] if road else ", ".join(names) or "sin lugar"

    def _tell(self, what, item):
        if not self.bot:
            return
        try:
            if what in ("publish", "complete", "renew"):
                self.bot.deliver(item, again=what == "renew")
            if what in ("publish", "complete", "backed", "ask", "renew"):
                self.bot.newsroom.tell(what, item)
        except Exception:  # the notice is already on the map: the bot tries again what did not arrive
            log.exception("%s was not told", what)
