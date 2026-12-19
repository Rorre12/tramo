# Tramo

**Know, before you leave, whether your road is open and who says so.**

*Tramo avisa a estudiantes foráneos de Chiapas, México, si su carretera está abierta y qué fuente oficial lo dice.*

Built for Cosmo Hacks 2026 (19 December 2026 to 18 January 2027). Work in progress.

## Why

On 8 December 2026 federal highway 195 collapsed between Pichucalco and Ixtacomitán, Chiapas. At 8:20 a.m. the state Civil Protection agency announced a full closure at "km 86+400", on Facebook. A student about to travel had to find that post, know that it was their road, and know where km 86+400 is.

Tramo will let students follow a *route* instead of a page: the official notice first, with its source, its time and its place on the map.

## What works today

- Placing a kilometre written in a notice ("km 86+400") on highway 195 and on the Tuxtla - San Cristóbal toll road, using INEGI's kilometre posts. If posts are missing nearby, the point is flagged as approximate; outside the known posts, it returns no point.
- Reading the two official sources that can be read automatically: Civil Protection Chiapas bulletins, with the sentences that mention roads, and the daily forecast by municipality from the national weather service (SMN). Try it with `python -m tramo.sources`. If a page changes, it reports it instead of returning nothing.
- Sending a message through the Telegram bot: `python -m tramo.telegram` answers the last person who wrote to it. Needs a token in `.env`.

A limit we found: none of the 15 latest bulletins gives a kilometre. Urgent closures are announced on social media, which we do not scrape, so a person will enter those with a link to the official post.

Not built yet: the map, the notice API, the editor panel and the route subscriptions in Telegram. Two of the four planned routes have road data.

## Run the tests

Nothing to install (tested with Python 3.14):

```
python -m unittest -v
```

To rebuild the files in `data/`, download the [Red Nacional de Caminos 2026](https://www.inegi.org.mx/programas/rnc/) (GeoPackage), run `pip install -r requirements-data.txt` and see the usage at the top of `scripts/extract_road.py`.

## Data and licence

Road data: INEGI, Red Nacional de Caminos 2026, under INEGI's [terms of free use](https://www.inegi.org.mx/inegi/terminos.html). Bulletins: Protección Civil Chiapas. Forecast: SMN-CONAGUA. Tramo is not affiliated with any of them.

Code: MIT. See also [PRIOR_WORK.md](PRIOR_WORK.md) and [AI_USAGE.md](AI_USAGE.md).
