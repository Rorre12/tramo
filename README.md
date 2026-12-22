# Tramo

**Know, before you leave, whether your road is open and who says so.**

*Tramo avisa a estudiantes foráneos de Chiapas, México, si su carretera está abierta y qué fuente oficial lo dice.*

Built for Cosmo Hacks 2026 (19 December 2026 to 18 January 2027). Work in progress.

## Why

On 8 December 2026 federal highway 195 collapsed between Pichucalco and Ixtacomitán, Chiapas. At 8:20 a.m. the state Civil Protection agency announced a full closure at "km 86+400", on Facebook. A student about to travel had to find that post, know that it was their road, and know where km 86+400 is.

Tramo will let students follow a *route* instead of a page: the official notice first, with its source, its time and its place on the map.

## What works today

It runs on your own computer; it is not on the internet yet.

- **123 trips from Tuxtla Gutiérrez**, one to every other municipal seat of Chiapas, with 294 ways to get there. They share one network of roads, so a notice on one stretch reaches exactly the trips that use it. Type "km 86+400" and it lands on the road, using INEGI's kilometre posts. Where posts are missing nearby the place is marked as approximate; outside the known posts there is no point.
- **The landscape is the information.** The mountains are the real altitude of the road, drawn taller than the distance, with the ridges that stand beside it. The sky is the hour at which you pass each place: if night falls halfway, you see where.
- **A bar of hours that answers under the finger.** While you slide it, the rain, the light and the arrival change; nothing waits for you to let go.
- **The same trip on a live map.** The profile of the road bends until it lies on the map. There you can see the rain of the whole state at that hour, the clouds from the satellite, the places that have flooded, the towns with a single road and every closure.
- **Another way.** If a stretch is closed, Tramo already knows which way avoids it, how much longer it takes and whether part of it is a dirt road. It never says that the other way is open: it says that there are no notices.
- **A drive along the profile.** The van moves with a physics engine: suspension, weight and a motor that has to climb the real slopes, as they are drawn.
- **Notices with their source.** Each one has a link to an official post, its time and an expiry. A trip without notices says so, and never says "open". An expired closure becomes "unconfirmed", not "open".
- **Editor panel** (`/editor`). None of the 15 latest bulletins we read gave a kilometre: urgent closures are announced on social media, which we do not scrape. So a person enters them, and a notice without a link to an official site is rejected. The link proves the site, not the account: checking who posted it is the editor's job.
- **Readers** of Civil Protection bulletins, the hourly forecast and the cold front notices of the national weather service (SMN). Bulletins about roads wait in the panel; nothing is published by itself. If a page changes or fails, it is shown.
- **Rain at the hour you pass.** Leaving at 6:00, Bochil is reached at about 7:20, so that is the forecast that counts there. For each of the next three days it gives the daylight departure with the least rain, or says that they are all the same. Weather never changes the state of a road.
- **Traveller reports** through the bot, in three taps and without free text. They are shown as "not official", expire in 6 hours, never change the state of a trip and never alert anyone. The editor can hide them.
- **Telegram bot**: follow a trip, receive only its notices, ask with `/estado`, report with `/reportar`, and leave with `/baja`, which deletes your data. A notice withdrawn by mistake is corrected with whoever received it.
- **Public API**: `/api/notices` and `/api/board`; documentation at `/docs`.

Known gaps: the streets that leave each town have no kilometre posts and several posts are missing in INEGI's data. Travel times use the speeds in INEGI's data, without traffic or stops. The list of towns with a single road looks at one cut at a time, so a longer closure can leave out more people. The landscape has not been measured yet on a real phone.

## Run it

Tested with Python 3.14.

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt      (on Linux or macOS: .venv/bin/pip)
.venv\Scripts\python -m tramo.server --replay
```

Open http://127.0.0.1:8000. `--replay` relives the closure of 8 December 2026: the two official posts wait in the editor's inbox at the time they came out. Without it, Tramo reads today's sources.

Copy `.env.example` to `.env` to set the panel password and, if you want the bot, its token.

## Run the tests

```
.venv\Scripts\pip install -r requirements-test.txt
.venv\Scripts\python -m unittest
```

To rebuild the files in `data/`, download the [Red Nacional de Caminos 2026](https://www.inegi.org.mx/programas/rnc/) (GeoPackage), run `pip install -r requirements-data.txt` and see the usage at the top of `scripts/build_state.py`, then `scripts/add_state_context.py` and then `scripts/draw_map.py`, which draws the relief under the map.

## Data and licence

Road data: INEGI, Red Nacional de Caminos 2026, under INEGI's [terms of free use](https://www.inegi.org.mx/inegi/terminos.html). Bulletins: Protección Civil Chiapas. Forecast and cold fronts: SMN-CONAGUA. Altitude: [Terrain Tiles](https://registry.opendata.aws/terrain-tiles/) (for Mexico, INEGI). Flood points: Atlas Nacional de Riesgos, CENAPRED, 2018. Satellite pictures: NASA GIBS and NOAA GOES-19. Base map: OpenFreeMap, OpenMapTiles and OpenStreetMap contributors. Map library: MapLibre GL JS (BSD-3-Clause). Physics: Planck.js (MIT). Both are included in `web/vendor`. Typeface: Gabarito (OFL), served by Google Fonts. Icons: Lucide (ISC). Tramo is not affiliated with any of them.

Code: MIT. See also [PRIOR_WORK.md](PRIOR_WORK.md) and [AI_USAGE.md](AI_USAGE.md).
