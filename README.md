# Tramo

**Know, before you leave, whether your road is open and who says so.**

*Tramo avisa a estudiantes foráneos de Chiapas, México, si su carretera está abierta y qué fuente oficial lo dice.*

**Use it: [tramo-production.up.railway.app](https://tramo-production.up.railway.app)** · Telegram: [@tramo_chiapas_bot](https://t.me/tramo_chiapas_bot) · **[Watch the demo (2:22)](https://youtu.be/gUaEz7Fm2BE)**

The page speaks Spanish and English. Built for Cosmo Hacks 2026 (19 December 2026 to 18 January 2027), College/University division.

![The replay of 8 December 2026 on a phone: no notices at 8:00 a.m., the full closure at km 86+400 at 8:30 a.m., the same closure on the map with the other way, and one lane open at 8:30 p.m.](docs/replay.jpg)

## In one minute

- **The problem:** the closure of a road comes out as a post on a social network, with a kilometre that few people can place. Whoever is about to travel finds out late, or on the road.
- **What Tramo does:** you follow your *trip*. It tells you if a notice touches it, who says it, where it is on the map, which way avoids it and what rain you meet at the hour you pass.
- **What it never does:** say that a road is open because nobody spoke. "No notices" is not "open".
- **Try it:** open [the replay of 8 December](https://tramo-production.up.railway.app/8-de-diciembre/cierre/#pichucalco) and touch 8:00 a.m., 8:30 a.m. and 8:30 p.m. Then choose [a trip of today](https://tramo-production.up.railway.app). There is nothing to install and no account.

```mermaid
flowchart LR
  A[Civil Protection<br>Instagram and bulletins] --> D{Same event?<br>Who says it?}
  B[26 news outlets] --> D
  E[A person, from the panel<br>or Telegram] --> D
  D -->|clear enough| N[Notice with its source,<br>its place and its expiry]
  D -->|not clear| Q[Waits, and Tramo<br>looks for who confirms it]
  N --> W[Page and map]
  N --> T[Telegram]
  S[Weather service, SMN] --> W
  S --> T
```

![A trip of today from Tuxtla to San Cristóbal on a computer: the profile of the road, the hour of departure, the rain and one line for each subject.](docs/desktop.jpg)

## Why

On 8 December 2026 federal highway 195 collapsed between Pichucalco and Ixtacomitán, Chiapas. At 8:20 a.m. the state Civil Protection agency announced a full closure at "km 86+400", on Facebook. A student about to travel had to find that post, know that it was their road, and know where km 86+400 is.

Tramo lets students follow a *route* instead of a page: the official notice first, with its source, its time and its place on the map.

## What works today

- **From any municipal seat of Chiapas to any other, and to its beaches, waterfalls and ruins**: 160 places and 25,440 trips, in both directions. They are the 124 municipal seats and 36 places that people do travel to, such as Puerto Arista, Agua Azul and the ruins of Palenque. It starts in Tuxtla Gutiérrez, where most students from out of town live, until you choose another place. They share one network of 2,066 stretches and 7,877 km of roads, so a notice on one stretch reaches exactly the trips that use it. Type "km 86+400" and it lands on the road, using INEGI's kilometre posts. Where posts are missing nearby the place is marked as approximate; outside the known posts there is no point.
- **The landscape is the information.** The mountains are the real altitude of the road, drawn taller than the distance, with the ridges that stand beside it. The sky is the hour at which you pass each place: if night falls halfway, you see where.
- **A bar of hours that answers under the finger.** While you slide it, the rain, the light and the arrival change; nothing waits for you to let go.
- **The same trip on a live map.** The profile of the road bends until it lies on the map. There you can see the rain of the whole state at that hour, the clouds from the satellite, the places that have flooded, the hills that have fallen, the stretches that would leave many people far and every closure.
- **As much map as you want.** The sheet with the details can be pulled down until only the clock is left, and the landscape or the map grows with it. On a computer a button hides the column. The page remembers it.
- **What Civil Protection says about your road.** Its bulletins are read every 15 minutes. If a recent one reports damage on roads and names a municipality of your way, the trip says so with the exact sentence, the date and the link, and whoever follows that trip gets it on Telegram once. It is not a closure: a bulletin rarely gives a kilometre, an hour or the state of the road, and the page says that too.
- **Rain measured now.** Civil Protection has 27 weather stations in Chiapas. The trip shows what the ones along it measured in the last hour and in the last 24, with the age of the reading. One that has been silent for more than 45 minutes is not shown.
- **Another way.** If a stretch is closed, Tramo already knows which way avoids it, how much longer it takes and whether part of it is a dirt road. It never says that the other way is open: it says that there are no notices.
- **Who is left far.** When a road is closed, Tramo looks at the 18,587 towns of Chiapas in the 2020 census and says which ones are now 20 minutes or more farther from the nearest town of 10,000 people, where there is a market, a hospital and a bank. It does it twice, by pavement and counting dirt roads, because nobody knows if a dirt road can be used that day. With the closure of 8 December, Ixtacomitán goes from 11 to 34 minutes by pavement, or to 22 by a dirt road. On the map you can touch any road and ask what would happen if it closed there. It is a calculation: only an authority can say that a town is cut off.
- **The hills that fall, with the rain of the hour you pass.** These roads have 428 landslide zones that the transport ministry recorded in 2011. Tramo says how many of them get moderate or heavy rain in the forecast at the time you go by, and near which towns. Without rain it says that this does not rule out a landslide. It never says "safe".
- **A message before you leave.** Choose the day and the hour on the page or in the bot, and it writes to you the evening before or an hour before: the notices, the rain and the landslide zones of your way at that hour. It always writes, also when there is nothing to tell or when a source could not be read, because a silence must not look like good news. If a new notice comes out while you are on the road, it reaches you.
- **What the way is like.** How high it climbs, the longest way down, where night falls and how cold or warm it gets at the hour you pass. If something matters, it goes first: bring a sweater, bring water, night falls on you.
- **A drive along the profile.** The van moves with a physics engine: suspension, weight and a motor that has to climb the real slopes, as they are drawn.
- **"It seems that the road is open again."** Civil Protection rarely announces the end of a closure. When a notice reaches somebody on Telegram, it brings one question: did you go by, and how is it? With two travellers who say the same, or if the cars that were stopped at that point move again in TomTom's traffic data, the page says what it seems, who says it and that it is not official. It never changes the state of the road: it makes Tramo read the news more often, and one voice less of the media is enough to end the case. TomTom gave data at 23 of the 24 points of these roads where we tried it, on 24 December 2026. We have not seen it act on a real closure yet.
- **Notices with their source.** Each one has a link to an official post, or to every outlet that quotes the authority, its time and an expiry. A trip without notices says so, and never says "open". An expired closure becomes "unconfirmed", not "open".
- **Civil Protection opens, changes and ends each notice.** The agency posts its urgent closures on Facebook, which does not allow programs to read it, and also on Instagram, where Meta's official API does. Tramo reads those posts about every 45 seconds, every 30 while something is happening, and more slowly if Meta's limit gets close. Each notice is a case with its steps: a tree fell, they are taking it away, the hill came down, one lane is open, the road is free. One post is enough for each step, also for the last one. If a post does not say the exact place, Tramo takes it from an outlet that tells the same event, and until then the notice says that the exact point is not known.
- **The media confirm and complete.** Tramo asks 26 outlets what is new every two minutes (22 of the region and 4 national ones, among them the page where N+ copies the reports of the highway police with their kilometre and hour) and every fifteen the bulletins of Civil Protection. Who tells the same as a notice is named in it, with a link. If Civil Protection has said nothing, two independent outlets are enough if one quotes an authority, or three without it. What is not that clear waits in the panel, without interrupting anybody, and for four hours Tramo looks for who confirms it every minute. A notice that nobody confirms in 12 hours says so, and three days later it goes away. [How it works](#how-it-knows-that-two-texts-are-the-same-notice).
- **Publish from Telegram.** The panel makes a link that turns one chat into an editor. Then it is enough to forward or paste a post: the bot shows how the notice would look, asks for what is missing and publishes it with a button. There the editor also gets what Tramo published by itself, with a button to withdraw it, and the few things that only a person can decide.
- **Editor panel** (`/editor`). The same with a form that fills itself, the switch that turns off the automatic part and the state of every source. A notice without a link to an official site, or to one of the outlets, is rejected. The link proves the site, not the account: checking who posted it is the editor's job.
- **Readers** of the Instagram and the bulletins of Civil Protection, the media, the hourly forecast and the cold front notices of the national weather service (SMN). After a restart it goes on from the last thing it read. If a source fails, the page says which one, since when, and that there may be a closure we do not know about.
- **Rain at the hour you pass.** Leaving at 6:00, Bochil is reached at about 7:20, so that is the forecast that counts there. For each of the next three days it gives the daylight departure with the least rain, or says that they are all the same. Weather never changes the state of a road.
- **The warnings of the SMN next to the hourly forecast.** The two can disagree: on 23 December 2026 the cold front notice warned of torrential rain in the north of Chiapas for the next day, while the hourly forecast only gave moderate rain. The page and the bot show both, with the link, and on a day with a warning they do not recommend any hour.
- **One line for each thing.** The sheet of a trip says the main thing of every subject in one line, and the rest opens with a touch. A notice is never folded: its text, its source and its expiry are always in sight.
- **Take the trip with you.** One button keeps the page, the notices, the other ways and the rain in the phone (about 1 MB). Without a connection the same page opens, says at what hour it was read and that nobody knows what happened later, and a notice that expires meanwhile becomes "unconfirmed" there too. The network always goes first. The live map needs a connection.
- **Where signal is not guaranteed.** For each way, the kilometres where Telcel, Altán and AT&T do not answer for their 4G before the regulator. It never promises signal, and it never says that there is none.
- **In Spanish or in English, by day or by night.** The page takes the language and the theme of the phone, and each one can be changed with a touch. The words of an authority are never translated. The sky keeps telling the hour of the trip in both themes. The bot, the panel and the poster are only in Spanish.
- **Relive 8 December.** At the foot of the page, that day in three moments: at 8:00 a.m., when the weather service already warned of intense rain; at 8:30, with the closure and the other way; and at 8:30 p.m., with one lane open. It always says that it is a replay, it has no buttons to pass it on, and search engines are asked not to list it. `TRAMO_RELIVE=no` takes it away.
- **Pass it on.** A picture for a chat with what happened, who says it, the other way and the expiry in large letters, with a code that opens the live page; and a letter-size poster for each destination. There is no picture that says "open" or "no notices", because a picture goes around for days.
- **Large rivers with more water than usual.** At 13 crossings of 11 rivers, if the GloFAS model gives more water than on 95 of every 100 days of 2012 to 2021. Below that it says nothing. We checked it against 8 December 2026: the river of Pichucalco flooded 130 homes and the model saw a normal day, so small rivers are left out, and so is the Grijalva, because dams decide its water.
- **Traveller reports** through the bot, in three taps and without free text. They are shown as "not official", expire in 6 hours, never change the state of a trip and never alert anyone. The editor can hide them.
- **Telegram bot**: follow a trip, receive only its notices, ask with `/estado`, be told before leaving with `/salida`, report with `/reportar`, and leave with `/baja`, which deletes your data. A notice withdrawn by mistake is corrected with whoever received it, and what a failure of the network stopped is sent again.
- **Open notices**, for a radio station, a website or another map: `/api/notices.atom`, each notice as a [CAP 1.2](https://docs.oasis-open.org/emergency/cap/v1.2/CAP-v1.2-os.html) message and `/api/notices.geojson`. Tramo signs as the sender and says that it is not an authority; the official source goes with its link, and every message expires.
- **Public API**: also `/api/board` (what is on screen now), `/api/closure` (what would change if a road closed) and `/api/health` (for whoever watches the server); documentation at `/docs`.
- **It holds the day of a closure.** What everybody asks for is written and compressed once. The first visit downloads about 190 KB, the next ones about 25 KB, and the map about 495 KB the first time. With closures and 56 different starting points asked for in a row, the server used 350 MB in a test on our computer.

Known gaps: the streets that leave each town have no kilometre posts and several posts are missing in INEGI's data. Travel times use the speeds in INEGI's data, without traffic or stops. The landslide zones are from 2011 and the flood points from 2018: they say where it has happened, not where it will. If neither Civil Protection on Instagram nor an outlet that Tramo reads talks about a closure, and nobody pastes a post, Tramo does not know about it. Meta gives access to the posts for 90 days at a time: then a person has to connect the account again, and until then the page says that it cannot read them. The media copy each other and can repeat a mistake: two that share more than a third of their text count as one, but one that rewrites the mistake of another counts as two. Many of the 27 weather stations stay silent for days. Travellers have not tried it yet: only its author, on one phone.

## How it knows that two texts are the same notice

1. **Reading** (`tramo/claims.py`). A piece of news becomes a list of claims, one for each place: the state of the road, the cause, who says it and where. The place is looked for on the network of roads: a kilometre post, a town of the census next to the road or the way between two towns. What is announced, feared, remembered or denied is not a closure.
2. **Comparing** (`tramo/same.py`). Each signal between two claims, such as the metres that separate them, the cause or a rare name that both say, adds or takes evidence, as in the record linkage of [Fellegi and Sunter](https://courses.cs.washington.edu/courses/cse590q/04au/papers/Felligi69.pdf) (1969). The claims join from the closest to the farthest, by the average of all their pairs, so that one coincidence does not chain two events. Two places of one article are never joined.
3. **Counting voices.** Two outlets of one owner, or a text copied from another, are one voice, after [Dong, Berti-Équille and Srivastava](https://www.vldb.org/pvldb/vol2/vldb09-335.pdf) (2009). In the articles about 8 December, those written apart shared up to 27 % of their groups of four words, and a copied one 51 %.
4. **Following each case** (`tramo/desk.py`). Civil Protection decides alone. Its posts are taken in the order in which they came out, and each one goes on with the case that is at its place, also if the cause is another one, or opens a new case. A post that only names the road or the town goes on with a case if no other one fits as well and nothing speaks against it: the end of another landslide does not open a road. If it opens a case without an exact place, that comes from an outlet that tells the same event or, if there is none, the stretch goes out as a stretch, up to 70 km. What says that something is dangerous, and not that the road is closed, is only published with its exact place.
5. **Deciding without it.** Two voices if one quotes an authority, three if nobody does, and one more to say that a road is open again or to contradict what Civil Protection said in the last 12 hours. At least two have to agree on the place: a kilometre that only one gives can be a typo. The media are often late, so a state that a case already left behind does not come back for six hours. If they contradict each other, or the newest is more than 12 hours old, nothing is published.
6. **Asking.** An editor gets a question for what a person withdrew, for a closure of Civil Protection that names a road and cannot be placed, for an end that could be of two cases, for its bulletins, that do not give the hour, and for everything if the automatic part is off.

The weights of step 2 come from evolution, an idea taken from [Isele and Bizer](https://arxiv.org/abs/1208.0291) (2012): `scripts/evolve_matcher.py` invents days of closures on the real roads and tells them as several outlets would, with typos, copies and two damages on one road. The sets of weights that get more notices right have descendants, each generation keeps an odd one, and to publish something false costs forty times what it gains to publish something true.

**What we measured.** In 6,000 invented days that the evolution had not seen (`--check`, seeds 40001 to 40020), 10 of its 5,960 notices were not right: two outlets had a similar typo in the kilometre, or two damages on one road were taken for one. Of the 4,591 closures that three or more outlets told, it published about 90 % by itself, and in 4,905 cases it preferred not to. Invented texts are easier than real ones, because the same person wrote them and the reader. Then we let it live the real articles of these outlets, in the order in which they came out: we collected 270 and 33 say something about a road, 30 of them from June to December 2026 and three from September 2025 and January 2026. It published three notices by itself, and all were real: on 8 December the closed stretch from Pichucalco to Ixtacomitán and the flooded one from Teapa to Pichucalco, and in August the spill at km 26 of the toll road to Arriaga. In 18 cases it waited, always because only one outlet told it. On 8 December the notice of the collapse would have gone out at 12:20 p.m., four hours after the post of Civil Protection, because the media took that long. The weights never saw those articles, but we did while we wrote the rules, so they are not a blind exam.

With the posts of Civil Protection it is different. We let Tramo live 4,000 of them, from 30 May to 23 December 2026, in order. It opened 23 cases, 8 of them with more than one step, and asked once: with the rule of before, that asked for every end and every stretch, it had been 45 times. We compared each notice with its post, and they say the same; whether each post was right we cannot know. Civil Protection only announced the end of 4 of the 23: for the rest the media have to tell it, or the notice says that nobody has confirmed it. With the articles of the media of those days mixed in, the questions went from 52 to 1, and on 19 October one outlet gave the kilometre that a post did not say. We corrected the reader with those posts, so they are not a blind exam either: in 136 readings whose state of the road we marked by hand, it went from 115 right to all of them, and the place we only compared in what it publishes. The blind one was with 600 older posts, from 20 April to 30 May, that nobody had seen: it published nothing false and missed no closure, but those weeks had almost none, so it says little about how it follows a case.

**How long it takes.** With 124 articles in the window, to put them together and decide went from 1.9 seconds to 0.7, and to nothing if there is nothing new. The posts, the media and the weather are now read at the same time: in a reading of the real sources, the posts were ready in 2 seconds, while the media took 21 and the weather stations 18. Before, they waited for each other.

## Run it

Tested with Python 3.14.

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt      (on Linux or macOS: .venv/bin/pip)
.venv\Scripts\python -m tramo.server --replay
```

Open http://127.0.0.1:8000. `--replay` relives the closure of 8 December 2026: the two official posts wait in the editor's inbox at the time they came out, and publishing them is up to you. Without it, Tramo reads today's sources.

Copy `.env.example` to `.env` to set the panel password and, if you want the bot, its token and the public address of the page.

To read Civil Protection on Instagram you need a professional Instagram account linked to a Facebook page and an app of [Meta for Developers](https://developers.facebook.com/docs/instagram-platform/instagram-api-with-facebook-login/business-discovery) with `instagram_basic`, `instagram_manage_insights`, `pages_read_engagement` and `pages_show_list`. Copy a long-lived token and run `scripts/connect_instagram.py`: it tries it and keeps it without showing it. Without it, everything else works the same.

To ask TomTom whether the cars move again at a closure, create a free account at [developer.tomtom.com](https://developer.tomtom.com), copy its key and run `scripts/connect_traffic.py`: it tries it at 24 points of these roads, says how many have data and keeps it.

## Put it on the internet

It needs one process that never sleeps and a folder that is kept, because of the Telegram bot, the readings and SQLite. The `Dockerfile` is enough for any host that gives both. Ours is [Railway](https://railway.com): `.railway/railway.ts` says how it runs (one copy, a volume at `/data`, a health check). Set `TRAMO_DATA=/data`, `TELEGRAM_BOT_TOKEN`, `TRAMO_EDITOR_PASSWORD` and, for Instagram, `INSTAGRAM_ID` and `INSTAGRAM_TOKEN`, and for the traffic `TOMTOM_KEY`, as variables of the service and run `railway up`. Only one Tramo at a time can use the bot: on your computer, add `--no-telegram`.

## Run the tests

```
.venv\Scripts\pip install -r requirements-test.txt
.venv\Scripts\python -m unittest
```

To rebuild the files in `data/`, download the [Red Nacional de Caminos 2026](https://www.inegi.org.mx/programas/rnc/) (GeoPackage), run `pip install -r requirements-data.txt` and see the usage at the top of `scripts/build_state.py`, then `scripts/add_state_context.py` (altitude, flood points and landslide zones), `scripts/build_reach.py` (who is left far), `scripts/build_signal.py` (coverage, about 10 MB read in pieces), `scripts/build_rivers.py` (what is a lot of water for each river, ten minutes) and `scripts/draw_map.py`, which draws the relief under the map.

## Data and licence

Road data: INEGI, Red Nacional de Caminos 2026; towns and people: INEGI, Census 2020; both under INEGI's [terms of free use](https://www.inegi.org.mx/inegi/terminos.html). Bulletins and posts: Protección Civil Chiapas; of a post Tramo keeps its first line, its link and what it says about a road. News: each outlet, listed in `tramo/press.py`; of an article Tramo keeps its title, its link and what it says about a road, not its text, and it follows their `robots.txt`. Forecast and cold fronts: SMN-CONAGUA. Altitude: [Terrain Tiles](https://registry.opendata.aws/terrain-tiles/) (for Mexico, INEGI). Flood points: Atlas Nacional de Riesgos, CENAPRED, 2018. Landslide zones: SCT and IMT, 2011, through the Atlas Nacional de Riesgos. Mobile coverage: CRT, Mapa de Conectividad, second quarter of 2026, as the companies declare it; we have not found its terms of reuse and will ask. Rivers: GloFAS, Copernicus Emergency Management Service, through [Open-Meteo](https://open-meteo.com/) (CC BY 4.0, non-commercial use); the crossings, from OpenStreetMap. Traffic at the closures, if it is connected: TomTom. Satellite pictures: NASA GIBS and NOAA GOES-19. Base map: OpenFreeMap, OpenMapTiles and OpenStreetMap contributors. Map library: MapLibre GL JS (BSD-3-Clause). Physics: Planck.js (MIT). Both are included in `web/vendor`. Typeface: Gabarito (OFL), served by Google Fonts. Icons: Lucide (ISC). Tramo is not affiliated with any of them.

Code: MIT. See also [PRIOR_WORK.md](PRIOR_WORK.md) and [AI_USAGE.md](AI_USAGE.md).
