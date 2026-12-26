"""'Write to me before I leave': what is known of a way at the hour somebody chose.

The message always goes out, also when there is nothing to tell. Whoever waits for it must never take a
silence for good news.
"""
from datetime import datetime, timedelta

from tramo import civil
from tramo.config import CHIAPAS, local, spoken_date, spoken_day, spoken_hour, spoken_time
from tramo.notices import STATE_TEXT, closed, no_other, spoken_way, worst_of
from tramo.trips import both
from tramo.weather import by_day, departures, most_rain, strength, wet_points

HOUR = 3600
EVENING = 20        # the evening before, at eight
AHEAD = 5 * 86400   # the forecast does not go further
MOST = 5            # departures that one person can have waiting
HOURS = range(3, 23)  # the ones that the bot offers; the page can bring any other
STAMP = "%Y%m%d%H%M"
RAIN = ("sin lluvia", "lluvia ligera", "lluvia moderada", "lluvia fuerte")
NOT_A_GOOD_SIGN = ("Si mi mensaje no llega, no lo tomes como buena señal: revisa la página o pregunta a Protección Civil.")


def stamp(moment):
    """The hour as it travels in a link or in a button: '202612240600'."""
    return local(moment).strftime(STAMP)


def read_stamp(text):
    if len(text) != 12 or not (text.isascii() and text.isdecimal()):
        return None
    try:
        return datetime.strptime(text, STAMP).replace(tzinfo=CHIAPAS).timestamp()
    except ValueError:
        return None


def at_hour(moment):
    """'a las 6:00 a.m.', 'a la 1:00 p.m.'"""
    text = spoken_hour(moment)
    return ("a la " if text.startswith("1:") else "a las ") + text


def when(moment, now):
    """'mañana, a las 6:00 a.m.'"""
    return f"{spoken_day(moment, now)}, {at_hour(moment)}"


def moments(leave_at, now):
    """When it can be written, without what has already passed: {"n": the evening before, "h": an hour before}."""
    evening = local(leave_at).replace(hour=EVENING, minute=0, second=0, microsecond=0) - timedelta(days=1)
    return {key: moment for key, moment in (("n", evening.timestamp()), ("h", leave_at - HOUR)) if moment > now}


def arrival(trips, trip, leave_at):
    """Until when a new notice matters to whoever left: INEGI's time for the slowest way and half as much again,
    because it counts no traffic and no stops."""
    return leave_at + max(way["minutes"] for way in trips.options(trip)) * 90


def and_list(words):
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} y {words[-1]}"


def warning(front, now, moment=None):
    """The strong rain that the SMN announces, for one day or for the next ones."""
    day = moment and local(moment).date().isoformat()
    return [f"El SMN avisa para {spoken_day(datetime.fromisoformat(m['day'] + 'T12:00-06:00').timestamp(), now)}: {m['warning']}. {front['url']}"
            for m in (front["mentions"] if front else []) if m["warning"] and day in (None, m["day"])]


def quoted(bulletin):
    """'Protección Civil nombra Pichucalco e Ixtacomitán en su comunicado del 8 dic, por daños en caminos: https...'"""
    names = bulletin["towns"]
    towns = both(*names) if len(names) == 2 else and_list(names)
    return f"Protección Civil nombra {towns} en su comunicado del {spoken_date(bulletin['date'])}, por daños en caminos: {bulletin['url']}"


def falling(way, stations, trips, now):
    """What the rain gauges of the way measure now, only if there is rain."""
    return [f"Ahora mismo la estación de Protección Civil en {s['name']} mide lluvia: {s['hour_mm']:.1f} mm en la última hora."
            for s in civil.rain_on(way, stations, trips, now) if s["hour_mm"] > 0]


def brief(trips, trip, leave_at, now, events, outlook):
    """Everything that is known of a trip for that departure, each thing with who says it."""
    ways, name = trips.options(trip, closed(events)), trips.by_id[trip]["name"]
    way = next((w for w in ways if w["kind"] == "detour"), ways[0])
    here = worst_of(way["steps"], events)["events"]
    mine = [e for e in events if trip in e["trips"] or e["event"] in here]
    shut = any(e["status"] == "closed" for e in mine)
    leave, arrive = f"Sales a {name} {when(leave_at, now)}", at_hour(leave_at + way["minutes"] * 60)
    lines = [leave, ""] if shut else [f"{leave}, y llegas como {arrive}: {spoken_way(way)}.", ""]
    for event in mine:
        lines += [f"{STATE_TEXT[event['state']]}: {event['where']}",
                  f"Lo dice {event['source']}, {spoken_time(event['published_at'])}: {event['url']}"]
    if shut:
        lines.append(f"Otro camino que evita ese punto, según INEGI: {spoken_way(way)}. Llegas como {arrive} No sabemos cómo está hoy."
                     if way["kind"] == "detour" else no_other(next(e for e in mine if e["status"] == "closed"), name))
    elif not mine:
        lines.append("Sin avisos de ese camino. Eso no quiere decir que esté abierto.")
    lines += [quoted(b) for b in civil.said(outlook.get("bulletins", []), trips, [way], now)]
    sources = outlook["sources"]
    if sources and any(sources[key]["late"] for key in ("bulletins", "instagram") if key in sources):
        lines.append("No he podido leer a Protección Civil: puede haber un cierre que no conozco.")
    lines.append("")

    if leave_at - now <= 2 * HOUR:
        lines += falling(way, outlook.get("stations", []), trips, now)
    warned = warning(outlook["front"], now, leave_at)
    lines += warned
    worst = most_rain(way, outlook["hours"], leave_at)
    if worst is None:
        return lines + ["No pude leer el pronóstico del SMN para esa hora."]
    level = strength(worst[0])
    lines.append(f"Por hora, lo más fuerte de tu camino es {RAIN[level]} en {worst[2]}, {worst[0]:.1f} mm." if level else
                 "El pronóstico por hora no marca lluvia en tu camino.")
    wet = {}
    for point in wet_points(way, outlook["hours"], leave_at):
        wet.setdefault(point["near"], (point["at"], []))[1].append("slides" == point["kind"])
    if wet:
        kinds = {slide for _, found in wet.values() for slide in found}
        what = "zonas de derrumbe" if kinds == {True} else "puntos inundables" if kinds == {False} else "zonas de derrumbe y puntos inundables"
        lines.append(f"Esa lluvia te toca en {what} cerca de " + and_list([f"{near} ({spoken_hour(at)})" for near, (at, _) in wet.items()]) + ".")
    best = next((d["best"] for d in by_day(departures(way, outlook["hours"], now)) if d["date"] == local(leave_at).date().isoformat()), None)
    if best and not warned and strength(best["rain_mm"]) < level:  # with a warning of the SMN no hour is recommended
        lines.append(f"Ese día, la salida con menos lluvia pronosticada es {at_hour(best['at'])}.")
    if sources and sources["forecast"]["read_at"]:
        lines.append(f"Pronóstico del SMN leído {when(sources['forecast']['read_at'], now)}".rstrip(".") + ".")
    return lines
