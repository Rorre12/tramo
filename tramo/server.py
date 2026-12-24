"""The web server: map, public API and editor panel.

`python -m tramo.server` starts it; add `--replay` for the 8 December closure.
"""
import argparse
import html
import logging
import mimetypes
import re
import secrets
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import BackgroundTasks, Cookie, Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field
from starlette.datastructures import MutableHeaders

from tramo import civil, feeds
from tramo import replay as replay_day
from tramo.bot import Bot
from tramo.config import ROOT, Clock, Moment, address, setting
from tramo.desk import Desk
from tramo.newsroom import Newsroom
from tramo.notices import SOURCES, STATUSES, Rejected, board, closed, public, worst_of
from tramo.posts import read_post
from tramo.readers import Readers
from tramo.ready import Files, Ready
from tramo.sky import GIBS, Sky
from tramo.store import Store
from tramo.trips import Trips, UnknownPlace
from tramo.weather import along, current_front, everywhere

WEB = ROOT / "web"
LOGIN_TRIES, LOGIN_WINDOW = 5, 60   # for each address
LOGIN_ALL = 30                      # and for all of them together, because an address can be made up
FRESH = 300  # seconds that the rain of a trip is good for everybody: it is by hour
TILES = "https://tiles.openfreemap.org"
RELIEF = "https://s3.amazonaws.com/elevation-tiles-prod/"
MAPS = f"{TILES} {RELIEF} {GIBS}/"
LETTERS = "https://fonts.googleapis.com https://fonts.gstatic.com"  # also asked for by what keeps the page without a connection
CSP = (f"default-src 'self'; connect-src 'self' {MAPS} {LETTERS}; img-src 'self' data: blob: {MAPS}; "
       "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src 'self' https://fonts.gstatic.com; "
       "worker-src 'self' blob:; frame-ancestors 'none'")
for ending in (".js", ".mjs"):  # Windows gives them other names, or none
    mimetypes.add_type("text/javascript", ending)
mimetypes.add_type("application/manifest+json", ".webmanifest")


class SafeHeaders:
    """The headers of every answer. It is not a FastAPI middleware because those fail, and fill the log,
    each time that a phone leaves before its answer arrives."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        path = Request(scope).url.path if scope["type"] == "http" else ""
        safe = scope.get("scheme") == "https"

        async def with_headers(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["X-Content-Type-Options"] = "nosniff"
                headers["X-Frame-Options"] = "DENY"
                headers["Referrer-Policy"] = "no-referrer"
                if safe:
                    headers["Strict-Transport-Security"] = "max-age=31536000"
                if not path.startswith("/docs"):
                    headers["Content-Security-Policy"] = CSP
                if path.startswith("/api/") or path in ("/", "/editor"):
                    headers.setdefault("Cache-Control", "no-store")
            await send(message)

        await self.app(scope, receive, with_headers if path else send)


class OnlyTrips:
    """Of a past day the public sees the trips and nothing else: no panel, no notices for other programs, and nothing
    that a search engine could take for the news of today."""
    SHOWN = re.compile(r"/(|api/(board|places|rain|network|municipalities|closure|trips/[a-z0-9-]+)|[\w-]+\.(js|css|svg|webp|webmanifest)|vendor/[\w./-]+)")

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        async def hidden(message):
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["X-Robots-Tag"] = "noindex"
            await send(message)

        path = scope["path"].removeprefix(scope.get("root_path", ""))
        if scope["method"] not in ("GET", "HEAD") or not self.SHOWN.fullmatch(path):
            return await Response(status_code=404)(scope, receive, hidden)
        await self.app(scope, receive, hidden)


class NoticeIn(BaseModel):
    section: str
    km_from: float | None = Field(None, ge=0, le=2000)
    km_to: float | None = Field(None, ge=0, le=2000)
    status: str
    text: str = Field(max_length=400)
    source: str
    url: str = Field(max_length=500)
    published_at: float
    hours: float = Field(12, gt=0, le=72)
    event: int | None = None   # the event this notice updates
    draft: int | None = None   # the draft it comes from


class Post(BaseModel):
    text: str = Field(min_length=1, max_length=6000)


class Alone(BaseModel):
    on: bool


class Hidden(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=500)


class Login(BaseModel):
    password: str = Field(max_length=200)


def create_app(store, password, replay=False, bot=None, readers=None, background=True,
               use_telegram=True, sky=None, trips=None, relive=False):
    """replay: True for the day of the closure with its panel, or the name of one of its moments. relive: whether
    those moments can also be opened from the page of today."""
    trips, moment = trips or Trips(), replay_day.MOMENTS.get(replay)
    clock = Moment(moment) if moment else Clock(replay_day.START) if replay else Clock()
    bot = bot or Bot(store, trips, replay)
    bot.clock = clock
    sky = sky or Sky()
    readers = readers or Readers(store, trips, clock)
    desk = Desk(store, trips, clock, bot)
    bot.newsroom, readers.news = Newsroom(bot, desk), desk.gather
    readers.ask, readers.hurry, readers.shut = desk.ask, desk.hunting, desk.shut
    sessions, failures, jobs, started, ready = set(), [], {}, clock.now(), Ready(40 if moment else 500)
    if moment:
        replay_day.publish(desk, clock)
    elif replay:
        store.clear_notices()
        replay_day.load(store, clock)

    def front():
        now = clock.now()
        return current_front(replay_day.front(now) if replay else readers.front, now)

    bot.outlook = lambda: {"hours": readers.hours, "front": front(), "sources": None if replay else readers.state(),
                           "bulletins": readers.bulletins, "stations": readers.stations}

    @asynccontextmanager
    async def lifespan(_):
        if background:
            work = {"bot": bot.run, "departures": bot.watch} if use_telegram and setting("TELEGRAM_BOT_TOKEN") else {}
            work |= {} if replay else {"readers": readers.run}
            for name, job in work.items():
                jobs[name] = threading.Thread(target=job, name=name, daemon=True)
                jobs[name].start()
        yield
        bot.stop()
        readers.stop()

    app = FastAPI(title="Tramo", version="0.4", lifespan=lifespan,
                  description="Official road notices for the trips between the municipalities of Chiapas.")
    app.add_middleware(GZipMiddleware, minimum_size=1000)
    app.add_middleware(SafeHeaders)

    def editor(tramo_editor: str = Cookie("")):
        if tramo_editor not in sessions:
            raise HTTPException(401, "Entra con tu contraseña.")

    # Public

    # What does not change until the road data does. The browser may keep it for a while.

    A_WHILE = {"Cache-Control": "max-age=300"}

    def leaving_from(start: str = Query("tuxtla", alias="from", max_length=60)):
        if start not in trips.starts:
            raise HTTPException(404, "Ese punto de salida no existe.")
        return start

    @app.get("/api/places")
    def get_places(request: Request, start: str = Depends(leaving_from)):
        """Every destination from a place, for the list and the map, and every place where a trip can start."""
        return ready.answer(request, f"places {start}", None, lambda: {"places": trips.index(start), "credits": trips.credits, "from": start, "starts": [
            {key: p[key] for key in ("id", "name", "region", "also", "people")} for p in trips.starts.values()]}, **A_WHILE)

    @app.get("/api/network")
    def get_network(request: Request):
        """The roads of all the trips together, simplified, for the map of the state."""
        return ready.answer(request, "network", None, trips.network, **A_WHILE)

    @app.get("/api/municipalities")
    def get_municipalities(request: Request):
        """Their simplified limits, to paint the rain of each one on the map."""
        return ready.answer(request, "municipalities", None, lambda: trips.municipalities, **A_WHILE)

    @app.get("/api/closure")
    def get_closure(response: Response, road: str = Query("", max_length=80),
                    km_from: float | None = Query(None, ge=0, le=2000), km_to: float | None = Query(None, ge=0, le=2000),
                    lon: float | None = Query(None, ge=-95, le=-90), lat: float | None = Query(None, ge=14, le=19)):
        """What would change if a road closed: the trips that need another way and the towns left far.

        Say where with a road and its kilometres, as in a notice, or with a point of the map. It is a
        calculation for any day: it does not say how the road is now.
        """
        try:
            if lon is not None and lat is not None:
                found = trips.nearest(lon, lat)
                if not found:
                    raise UnknownPlace("Ahí no pasa ninguno de los caminos que conocemos.")
                pieces, place = [(*found, found[1])], trips.at(*found)
            else:
                pieces = trips.cover(road, km_from, km_to)
                place = {"where": trips.where(road, km_from, km_to), "point": trips.place(road, km_from, km_to)["point"]}
        except UnknownPlace as error:
            raise HTTPException(404, str(error)) from None
        response.headers.update(A_WHILE)
        return {**place, "trips": trips.without([s for s, *_ in pieces]), "reach": trips.reach.after(pieces)}

    # What changes with the hour

    @app.get("/api/board")
    def get_board(start: str = Depends(leaving_from)):
        """Notices and reports on screen, and the state of the trips from a place that have a notice."""
        now = clock.now()
        return {"now": now, "replay": {"at": replay, "moments": {name: when.timestamp() for name, when in replay_day.MOMENTS.items()}} if moment else replay,
                "relive": f"{replay_day.PLACE}/cierre/" if relive else None, "sources": readers.state(), "telegram": bot.username,
                "front": front(), "address": address() or None,
                "bulletins": [{key: b[key] for key in ("title", "date", "url")} for b in readers.bulletins[:3]],
                **board(store, trips, now, () if start == "tuxtla" else trips.trips_from(start))}

    @app.get("/api/notices")
    def get_notices():
        """Every published notice, newest first."""
        now = clock.now()
        rows = [n for history in store.events() for n in history]
        rows.sort(key=lambda n: n["published_at"], reverse=True)
        return {"now": now, "replay": replay, "notices": [public(n, trips, now) for n in rows]}

    # The same notices for other programs. Any page can read them.

    def served_at(request):
        """Where this is served, also if it lives inside another site."""
        here = f"{request.url.scheme}://{request.url.netloc}{request.scope.get('root_path', '')}"
        return address() or here.rstrip("/")

    OPEN = {"Access-Control-Allow-Origin": "*"}

    @app.get("/api/notices.atom")
    def get_atom(request: Request):
        """The notices of the last 30 days, also the withdrawn ones, for feed readers."""
        body = feeds.atom(store.changed_since(clock.now() - feeds.KEPT), trips, served_at(request), started, replay)
        return ready.answer(request, "atom", body, lambda: body, "application/atom+xml", **OPEN)

    @app.get("/api/notices.geojson")
    def get_geojson(request: Request):
        """What is on screen now, to put on another map."""
        found = feeds.geojson(board(store, trips, clock.now()), trips, served_at(request), replay)
        return ready.answer(request, "geojson", found, lambda: found, "application/geo+json", **OPEN)

    @app.get("/api/notices/{notice}.cap")
    def get_cap(request: Request, notice: int):
        """One notice as a message of the Common Alerting Protocol 1.2."""
        found = store.notice(notice)
        if not found:
            raise HTTPException(404, "Ese aviso no existe.")
        body = feeds.cap(found, store.before(found), trips, replay)
        return ready.answer(request, "cap", body, lambda: body, "application/cap+xml", **OPEN)

    def known(trip: str):
        if trip not in trips.by_id:
            raise HTTPException(404, "Ese viaje no existe.")
        return trips.by_id[trip]["id"]

    def seen():
        """The hour, the notices on screen and what an answer with rain depends on."""
        now = clock.now()
        events = board(store, trips, now)["events"]
        return now, events, (readers.edition, now // FRESH, [(e["id"], e["state"]) for e in events])

    @app.get("/api/trips/{trip}")
    def get_trip(request: Request, trip: str = Depends(known)):
        """The ways to a place: the usual one, the detour if it is closed and the really different ones.
        Each with its state, its relief, the rain that waits at every town, by departure hour, where no company
        guarantees signal, the large rivers with more water than usual, what the stations of Civil Protection
        measure now and its recent bulletins that name a town of the way."""
        now, events, version = seen()
        return ready.answer(request, f"trip {trip}", version, lambda: {
            **{k: trips.by_id[trip][k] for k in ("id", "name", "region", "lon", "lat")},
            "from": {k: trips.start_of(trip)[k] for k in ("id", "name", "lon", "lat")}, "ways": [
                {**way, **worst_of(way["steps"], events), "weather": along(way, readers.hours, now),
                 "rivers": trips.rivers.rising(way["steps"], trips.lengths, readers.flows, now),
                 "measured": civil.rain_on(way, readers.stations, trips, now),
                 "said": civil.said(readers.bulletins, trips, [way], now)}
                for way in trips.options(trip, closed(events))]})

    @app.get("/api/trips/{trip}/find")
    def find(q: str, trip: str = Depends(known)):
        """Where a kilometre is on the usual way."""
        kms, places = trips.find(trip, q[:80])
        return {"understood": kms, "places": places}

    @app.get("/api/rain")
    def get_rain(request: Request, start: str = Depends(leaving_from)):
        """Rain by hour on the way to every place and in every municipality."""
        now, events, version = seen()
        return ready.answer(request, f"rain {start}", version, lambda: everywhere(trips, readers.hours, now, closed(events), start))

    @app.get("/api/sky")
    def get_sky():
        """Satellite pictures of the last hours, for the map."""
        return sky.layer(clock.now())

    @app.head("/api/health", include_in_schema=False)
    @app.get("/api/health")
    def get_health(response: Response):
        """For whoever watches the server: 503 if the database or a thread stopped. A source that does not
        answer is told here, but it is not a reason to restart Tramo."""
        parts = {"database": store.ready(), **{name: job.is_alive() for name, job in jobs.items()}}
        if not all(parts.values()):
            response.status_code = 503
        return {"ok": all(parts.values()), "version": app.version, "now": clock.now(), "started_at": started, "parts": parts,
                "sources": {} if replay else readers.health() if parts["database"] else readers.state()}

    # Editor

    @app.post("/api/login")
    def login(form: Login, request: Request, response: Response):
        now, who = time.monotonic(), request.client.host if request.client else ""
        failures[:] = [(t, a) for t, a in failures if now - t < LOGIN_WINDOW]
        if len(failures) >= LOGIN_ALL or sum(a == who for _, a in failures) >= LOGIN_TRIES:
            raise HTTPException(429, "Demasiados intentos. Espera un minuto.")
        if not password or not secrets.compare_digest(form.password.encode(), password.encode()):
            failures.append((now, who))
            raise HTTPException(401, "Contraseña incorrecta.")
        session = secrets.token_urlsafe(32)
        sessions.add(session)
        response.set_cookie("tramo_editor", session, httponly=True, samesite="strict", max_age=12 * 3600,
                            secure=request.url.scheme == "https")
        return {"ok": True}

    @app.post("/api/logout")
    def logout(response: Response, tramo_editor: str = Cookie("")):
        sessions.discard(tramo_editor)
        response.delete_cookie("tramo_editor")
        return {"ok": True}

    @app.get("/api/editor", dependencies=[Depends(editor)])
    def editor_data():
        return {"drafts": store.open_drafts(), "deliveries": store.delivery_counts(),
                "sources": {key: name for key, (name, _) in SOURCES.items()}, "statuses": STATUSES,
                "roads": trips.roads_for_notices(), "bot_error": bot.error, "health": readers.health(), "alone": desk.alone,
                "editors": [{"chat": e["chat"], "name": e["name"], "since": e["since"]} for e in store.editors()]}

    @app.post("/api/editor/invite", dependencies=[Depends(editor)])
    def invite():
        """A link that lets one Telegram chat publish. It works once and for some minutes."""
        if not bot.username:
            raise HTTPException(409, "El bot de Telegram está apagado.")
        word, until = bot.newsroom.invite()
        return {"url": f"https://t.me/{bot.username}?start=editor_{word}", "until": until}

    @app.post("/api/editors/{chat}/remove", dependencies=[Depends(editor)])
    def remove_editor(chat: int):
        store.drop_editor(chat)
        return {"ok": True}

    @app.post("/api/editor/alone", dependencies=[Depends(editor)])
    def publish_alone(form: Alone):
        """Whether what is sure enough is published without asking."""
        desk.alone = form.on
        return {"alone": desk.alone}

    @app.post("/api/editor/read", dependencies=[Depends(editor)])
    def read(form: Post):
        """What a pasted post says, to fill in the form. It publishes nothing."""
        return read_post(form.text, trips, clock.now())

    @app.post("/api/notices", dependencies=[Depends(editor)])
    def publish(form: NoticeIn, tasks: BackgroundTasks):
        try:
            saved = desk.publish(form.model_dump())
        except Rejected as error:
            raise HTTPException(422, str(error)) from None
        tasks.add_task(bot.deliver, saved)
        return public(saved, trips, clock.now())

    @app.post("/api/notices/{notice}/withdraw", dependencies=[Depends(editor)])
    def withdraw(notice: int, tasks: BackgroundTasks):
        found = desk.withdraw(notice)
        if not found:
            raise HTTPException(404, "Ese aviso ya no está publicado.")
        tasks.add_task(bot.deliver_correction, found)
        return {"ok": True}

    @app.post("/api/reports/hide", dependencies=[Depends(editor)])
    def hide_reports(form: Hidden):
        store.hide_reports(form.ids)
        return {"ok": True}

    @app.post("/api/drafts/{draft}/dismiss", dependencies=[Depends(editor)])
    def dismiss(draft: int):
        store.close_draft(draft)
        return {"ok": True}

    @app.post("/api/sources/check", dependencies=[Depends(editor)])
    def check_sources():
        if replay:
            raise HTTPException(409, "En la repetición no se leen las fuentes de hoy.")
        readers.check(*(key for key in ("instagram", "bulletins", "stations", "fronts") if key in readers.sources))
        return readers.state()

    @app.post("/api/replay/advance", dependencies=[Depends(editor)])
    def advance():
        if not replay:
            raise HTTPException(409, "Solo funciona en la repetición.")
        return {"advanced": replay_day.advance(store, clock)}

    @app.head("/", include_in_schema=False)
    @app.get("/", include_in_schema=False)
    def home():
        return FileResponse(WEB / "index.html")

    @app.head("/editor", include_in_schema=False)
    @app.get("/editor", include_in_schema=False)
    def editor_page():
        return FileResponse(WEB / "editor.html")

    @app.head("/a/{trip}", include_in_schema=False)
    @app.get("/a/{trip}", include_in_schema=False)
    def invitation(request: Request, trip: str = Depends(known)):
        """The link that people pass on. The chat reads its title and its picture, and who opens it goes to the trip.
        It never says how the road is: chats keep the card of a link for days."""
        here = html.escape(served_at(request))
        title, text = f"De {html.escape(trips.called(trip))}: míralo antes de salir", "Los avisos con su fuente, la lluvia a la hora en que pasas y los otros caminos."
        return HTMLResponse(f"""<!doctype html>
<html lang="es-MX"><head><meta charset="utf-8"><title>{title}</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="description" content="{text}">
<meta property="og:type" content="website"><meta property="og:site_name" content="Tramo"><meta property="og:locale" content="es_MX">
<meta property="og:title" content="{title}"><meta property="og:description" content="{text}">
<meta property="og:url" content="{here}/a/{trip}"><meta property="og:image" content="{here}/preview.jpg">
<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630"><meta name="twitter:card" content="summary_large_image">
<meta http-equiv="refresh" content="0; url=../#{trip}"></head>
<body><p><a href="../#{trip}">{title}</a></p></body></html>""")

    @app.get(f"/{replay_day.PLACE}", include_in_schema=False)
    @app.get(f"/{replay_day.PLACE}/{{moment}}", include_in_schema=False)
    def past(moment: str = "cierre"):
        if not relive or moment not in replay_day.MOMENTS:
            raise HTTPException(404, "Esa página no existe.")
        return RedirectResponse(f"/{replay_day.PLACE}/{moment}/")

    for name in replay_day.MOMENTS if relive else ():
        app.mount(f"/{replay_day.PLACE}/{name}", OnlyTrips(create_app(Store(":memory:"), "", name, background=False, use_telegram=False, trips=trips)))
    app.mount("/", Files(ready, directory=WEB), name="web")
    return app


def main():
    import uvicorn
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--replay", action="store_true", help="relive the closure of 8 December 2026")
    cli.add_argument("--no-telegram", action="store_true", help="do not start the bot")
    cli.add_argument("--port", type=int, help="8000 if nobody says another one")
    args = cli.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    password = setting("TRAMO_EDITOR_PASSWORD")
    if not password:
        print("TRAMO_EDITOR_PASSWORD is missing in .env: the editor panel stays locked.")
    # A hosting says its port in PORT. There everybody can come in, through its proxy; at home, only this computer.
    hosted = setting("PORT")
    port, folder = args.port or int(hosted or 8000), Path(setting("TRAMO_DATA", str(ROOT)))
    # The replay keeps its own subscriptions and never touches the real notices.
    store = Store(folder / ("replay.db" if args.replay else "tramo.db"))
    app = create_app(store, password, args.replay, use_telegram=not args.no_telegram, relive=not args.replay and setting("TRAMO_RELIVE", "yes") != "no")
    print(f"Tramo: {address() or f'http://127.0.0.1:{port}'}  Editor: {address() or f'http://127.0.0.1:{port}'}/editor", flush=True)
    uvicorn.run(app, host="0.0.0.0" if hosted else "127.0.0.1", port=port, log_level="warning",
                proxy_headers=bool(hosted), forwarded_allow_ips="*" if hosted else None, timeout_graceful_shutdown=5)


if __name__ == "__main__":
    main()
