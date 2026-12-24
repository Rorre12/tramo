# Tramo

**Know, before you leave, whether your road is open and who says so.**

*Tramo avisa a estudiantes foráneos de Chiapas, México, si su carretera está abierta y qué fuente oficial lo dice.*

**Use it: [tramo-production.up.railway.app](https://tramo-production.up.railway.app)** · Telegram: [@tramo_chiapas_bot](https://t.me/tramo_chiapas_bot)

Built for Cosmo Hacks 2026 (19 December 2026 to 18 January 2027). Work in progress.

## Why

On 8 December 2026 federal highway 195 collapsed between Pichucalco and Ixtacomitán, Chiapas. At 8:20 a.m. the state Civil Protection agency announced a full closure at "km 86+400", on Facebook. A student about to travel had to find that post, know that it was their road, and know where km 86+400 is.

Tramo will let students follow a *route* instead of a page: the official notice first, with its source, its time and its place on the map.

## What works today

- **123 trips from Tuxtla Gutiérrez**, one to every other municipal seat of Chiapas, with 294 ways to get there. They share one network of roads, so a notice on one stretch reaches exactly the trips that use it. Type "km 86+400" and it lands on the road, using INEGI's kilometre posts. Where posts are missing nearby the place is marked as approximate; outside the known posts there is no point.
- **The landscape is the information.** The mountains are the real altitude of the road, drawn taller than the distance, with the ridges that stand beside it. The sky is the hour at which you pass each place: if night falls halfway, you see where.
- **A bar of hours that answers under the finger.** While you slide it, the rain, the light and the arrival change; nothing waits for you to let go.
- **The same trip on a live map.** The profile of the road bends until it lies on the map. There you can see the rain of the whole state at that hour, the clouds from the satellite, the places that have flooded, the hills that have fallen, the stretches that would leave many people far and every closure.
- **As much map as you want.** The sheet with the details can be pulled down until only the clock is left, and the landscape or the map grows with it. On a computer a button hides the column. The page remembers it.
- **What Civil Protection says about your road.** Its bulletins are read every 15 minutes. If a recent one reports damage on roads and names a municipality of your way, the trip says so with the exact sentence, the date and the link, and whoever follows that trip gets it on Telegram once. It is not a closure: a bulletin rarely gives a kilometre, an hour or the state of the road, and the page says that too.
- **Rain measured now.** Civil Protection has 27 weather stations in Chiapas. The trip shows what the ones along it measured in the last hour and in the last 24, with the age of the reading. One that has been silent for more than 45 minutes is not shown.
- **Another way.** If a stretch is closed, Tramo already knows which way avoids it, how much longer it takes and whether part of it is a dirt road. It never says that the other way is open: it says that there are no notices.
- **Who is left far.** When a road is closed, Tramo looks at the 18,587 towns of Chiapas in the 2020 census and says which ones are now 20 minutes or more farther from the nearest town of 10,000 people, where there is a market, a hospital and a bank. It does it twice, by pavement and counting dirt roads, because nobody knows if a dirt road can be used that day. With the closure of 8 December, Ixtacomitán goes from 11 to 34 minutes by pavement, or to 22 by a dirt road. On the map you can touch any road and ask what would happen if it closed there. It is a calculation: only an authority can say that a town is cut off.
- **The hills that fall, with the rain of the hour you pass.** These roads have 396 landslide zones that the transport ministry recorded in 2011. Tramo says how many of them get moderate or heavy rain in the forecast at the time you go by, and near which towns. Without rain it says that this does not rule out a landslide. It never says "safe".
- **A message before you leave.** Choose the day and the hour on the page or in the bot, and it writes to you the evening before or an hour before: the notices, the rain and the landslide zones of your way at that hour. It always writes, also when there is nothing to tell or when a source could not be read, because a silence must not look like good news. If a new notice comes out while you are on the road, it reaches you.
- **A drive along the profile.** The van moves with a physics engine: suspension, weight and a motor that has to climb the real slopes, as they are drawn.
- **Notices with their source.** Each one has a link to an official post, its time and an expiry. A trip without notices says so, and never says "open". An expired closure becomes "unconfirmed", not "open".
- **Editor panel** (`/editor`). In the 60 latest bulletins, only three reported damaged roads with the name of a municipality, and urgent closures are announced on social media, which we do not scrape. So a person pastes the text of the post, the form fills itself with the road, the kilometre, the state and the link, and the person checks it and publishes it. A notice without a link to an official site is rejected. The link proves the site, not the account: checking who posted it is the editor's job.
- **Readers** of Civil Protection bulletins, the hourly forecast and the cold front notices of the national weather service (SMN). Bulletins about roads wait in the panel; nothing is published by itself. After a restart it goes on from the last thing it read. If a source fails, the page says which one, since when, and that there may be a closure we do not know about.
- **Rain at the hour you pass.** Leaving at 6:00, Bochil is reached at about 7:20, so that is the forecast that counts there. For each of the next three days it gives the daylight departure with the least rain, or says that they are all the same. Weather never changes the state of a road.
- **The warnings of the SMN next to the hourly forecast.** The two can disagree: on 23 December 2026 the cold front notice warned of torrential rain in the north of Chiapas for the next day, while the hourly forecast only gave moderate rain. The page and the bot show both, with the link, and on a day with a warning they do not recommend any hour.
- **One line for each thing.** The sheet of a trip says the main thing of every subject in one line, and the rest opens with a touch. A notice is never folded: its text, its source and its expiry are always in sight.
- **Take the trip with you.** One button keeps the page, the notices, the other ways and the rain in the phone (about 1 MB). Without a connection the same page opens, says at what hour it was read and that nobody knows what happened later, and a notice that expires meanwhile becomes "unconfirmed" there too. The network always goes first. The live map needs a connection.
- **Where signal is not guaranteed.** For each way, the kilometres where Telcel, Altán and AT&T do not answer for their 4G before the regulator. It never promises signal, and it never says that there is none.
- **Pass it on.** A picture for a chat with what happened, who says it, the other way and the expiry in large letters, with a code that opens the live page; and a letter-size poster for each destination. There is no picture that says "open" or "no notices", because a picture goes around for days.
- **Large rivers with more water than usual.** At 13 crossings of 11 rivers, if the GloFAS model gives more water than on 95 of every 100 days of 2012 to 2021. Below that it says nothing. We checked it against 8 December 2026: the river of Pichucalco flooded 130 homes and the model saw a normal day, so small rivers are left out, and so is the Grijalva, because dams decide its water.
- **Traveller reports** through the bot, in three taps and without free text. They are shown as "not official", expire in 6 hours, never change the state of a trip and never alert anyone. The editor can hide them.
- **Telegram bot**: follow a trip, receive only its notices, ask with `/estado`, be told before leaving with `/salida`, report with `/reportar`, and leave with `/baja`, which deletes your data. A notice withdrawn by mistake is corrected with whoever received it, and what a failure of the network stopped is sent again.
- **Open notices**, for a radio station, a website or another map: `/api/notices.atom`, each notice as a [CAP 1.2](https://docs.oasis-open.org/emergency/cap/v1.2/CAP-v1.2-os.html) message and `/api/notices.geojson`. Tramo signs as the sender and says that it is not an authority; the official source goes with its link, and every message expires.
- **Public API**: also `/api/board` (what is on screen now), `/api/closure` (what would change if a road closed) and `/api/health` (for whoever watches the server); documentation at `/docs`.
- **It holds the day of a closure.** What everybody asks for is written and compressed once. The first visit downloads about 170 KB, the next ones about 20 KB, and the map about 490 KB the first time.

Known gaps: the streets that leave each town have no kilometre posts and several posts are missing in INEGI's data. Travel times use the speeds in INEGI's data, without traffic or stops. The landslide zones are from 2011 and the flood points from 2018: they say where it has happened, not where it will. If nobody pastes the post of a closure, Tramo does not know about it. Many of the 27 weather stations stay silent for days. The landscape has not been measured yet on a real phone, and travellers have not tried it yet.

## Run it

Tested with Python 3.14.

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt      (on Linux or macOS: .venv/bin/pip)
.venv\Scripts\python -m tramo.server --replay
```

Open http://127.0.0.1:8000. `--replay` relives the closure of 8 December 2026: the two official posts wait in the editor's inbox at the time they came out. Without it, Tramo reads today's sources.

Copy `.env.example` to `.env` to set the panel password and, if you want the bot, its token and the public address of the page.

## Put it on the internet

It needs one process that never sleeps and a folder that is kept, because of the Telegram bot, the readings and SQLite. The `Dockerfile` is enough for any host that gives both. Ours is [Railway](https://railway.com): `.railway/railway.ts` says how it runs (one copy, a volume at `/data`, a health check). Set `TRAMO_DATA=/data`, `TELEGRAM_BOT_TOKEN` and `TRAMO_EDITOR_PASSWORD` as variables of the service and run `railway up`. Only one Tramo at a time can use the bot: on your computer, add `--no-telegram`.

## Run the tests

```
.venv\Scripts\pip install -r requirements-test.txt
.venv\Scripts\python -m unittest
```

To rebuild the files in `data/`, download the [Red Nacional de Caminos 2026](https://www.inegi.org.mx/programas/rnc/) (GeoPackage), run `pip install -r requirements-data.txt` and see the usage at the top of `scripts/build_state.py`, then `scripts/add_state_context.py` (altitude, flood points and landslide zones), `scripts/build_reach.py` (who is left far), `scripts/build_signal.py` (coverage, about 10 MB read in pieces), `scripts/build_rivers.py` (what is a lot of water for each river, ten minutes) and `scripts/draw_map.py`, which draws the relief under the map.

## Data and licence

Road data: INEGI, Red Nacional de Caminos 2026; towns and people: INEGI, Census 2020; both under INEGI's [terms of free use](https://www.inegi.org.mx/inegi/terminos.html). Bulletins: Protección Civil Chiapas. Forecast and cold fronts: SMN-CONAGUA. Altitude: [Terrain Tiles](https://registry.opendata.aws/terrain-tiles/) (for Mexico, INEGI). Flood points: Atlas Nacional de Riesgos, CENAPRED, 2018. Landslide zones: SCT and IMT, 2011, through the Atlas Nacional de Riesgos. Mobile coverage: CRT, Mapa de Conectividad, second quarter of 2026, as the companies declare it; we have not found its terms of reuse and will ask. Rivers: GloFAS, Copernicus Emergency Management Service, through [Open-Meteo](https://open-meteo.com/) (CC BY 4.0, non-commercial use); the crossings, from OpenStreetMap. Satellite pictures: NASA GIBS and NOAA GOES-19. Base map: OpenFreeMap, OpenMapTiles and OpenStreetMap contributors. Map library: MapLibre GL JS (BSD-3-Clause). Physics: Planck.js (MIT). Both are included in `web/vendor`. Typeface: Gabarito (OFL), served by Google Fonts. Icons: Lucide (ISC). Tramo is not affiliated with any of them.

Code: MIT. See also [PRIOR_WORK.md](PRIOR_WORK.md) and [AI_USAGE.md](AI_USAGE.md).
