# Tramo

**Know, before you leave, whether your road is open and who says so.**

*Tramo avisa a estudiantes foráneos de Chiapas, México, si su carretera está abierta y qué fuente oficial lo dice.*

Built for Cosmo Hacks 2026 (19 December 2026 to 18 January 2027). Work in progress.

## Why

On 8 December 2026 federal highway 195 collapsed between Pichucalco and Ixtacomitán, Chiapas. At 8:20 a.m. the state Civil Protection agency announced a full closure at "km 86+400", on Facebook. A student about to travel had to find that post, know that it was their road, and know where km 86+400 is.

Tramo will let students follow a *route* instead of a page: the official notice first, with its source, its time and its place on the map.

## What works today

It runs on your own computer; it is not on the internet yet.

- **Map of four trips from Tuxtla Gutiérrez**: San Cristóbal de las Casas, Cintalapa, Villaflores and Pichucalco. Type "km 86+400" and it lands on the road, using INEGI's kilometre posts. Where posts are missing nearby the place is marked as approximate; outside the known posts there is no point.
- **Notices with their source.** Each one has a link to an official post, its time and an expiry. A trip without notices says so, and never says "open". An expired closure becomes "unconfirmed", not "open".
- **Editor panel** (`/editor`). None of the 15 latest bulletins we read gave a kilometre: urgent closures are announced on social media, which we do not scrape. So a person enters them, and a notice without a link to an official site is rejected. The link proves the site, not the account: checking who posted it is the editor's job.
- **Readers** of Civil Protection bulletins, the hourly forecast and the cold front notices of the national weather service (SMN). Bulletins about roads wait in the panel; nothing is published by itself. If a page changes or fails, it is shown.
- **Rain at the hour you pass.** Leaving at 6:00, Bochil is reached at about 7:20, so that is the forecast that counts there. For each of the next three days it gives the daylight departure with the least rain, or says that they are all the same. Weather never changes the state of a road.
- **Traveller reports** through the bot, in three taps and without free text. They are shown as "not official", expire in 6 hours, never change the state of a trip and never alert anyone. The editor can hide them.
- **Telegram bot**: follow a trip, receive only its notices, ask with `/estado`, report with `/reportar`, and leave with `/baja`, which deletes your data. A notice withdrawn by mistake is corrected with whoever received it.
- **Public API**: `/api/notices` and `/api/board`; documentation at `/docs`.

Known gaps: the streets that leave each town have no kilometre posts, several posts are missing in INEGI's data, and the trip to Cintalapa follows the free highway 190, not the toll road. Travel times use the speeds in INEGI's data, without traffic or stops.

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

To rebuild the files in `data/`, download the [Red Nacional de Caminos 2026](https://www.inegi.org.mx/programas/rnc/) (GeoPackage), run `pip install -r requirements-data.txt` and see the usage at the top of `scripts/extract_road.py` then `scripts/build_trips.py` and then `scripts/add_context.py`.

## Data and licence

Road data: INEGI, Red Nacional de Caminos 2026, under INEGI's [terms of free use](https://www.inegi.org.mx/inegi/terminos.html). Bulletins: Protección Civil Chiapas. Forecast and cold fronts: SMN-CONAGUA. Altitude: [Terrain Tiles](https://registry.opendata.aws/terrain-tiles/) (for Mexico, INEGI). Flood points: Atlas Nacional de Riesgos, CENAPRED, 2018. Satellite pictures: NASA GIBS and NOAA GOES-19. Base map: OpenFreeMap, OpenMapTiles and OpenStreetMap contributors. Map library: MapLibre GL JS (BSD-3-Clause, included in `web/vendor`). Icons: Lucide (ISC). Tramo is not affiliated with any of them.

Code: MIT. See also [PRIOR_WORK.md](PRIOR_WORK.md) and [AI_USAGE.md](AI_USAGE.md).
