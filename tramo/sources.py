"""Read the official sources: Civil Protection bulletins and stations, SMN forecast and cold fronts.

Nothing read here changes the state of a road on its own. A bulletin is quoted with its link, and it
only becomes a notice after the editor confirms the road section and its status.

Run `python -m tramo.sources` to try them live.
"""
import gzip
import html
import json
import re
import zlib
from datetime import datetime
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from tramo.config import CHIAPAS, spoken_time
from tramo.kilometre import find_kms

BULLETINS = "https://proteccioncivil.chiapas.gob.mx/prensa"
STATIONS = "https://proteccioncivil.chiapas.gob.mx/estacionesMetereologicas"
STATION = "https://proteccioncivil.chiapas.gob.mx/api/estaciones/"
HOURS = "https://smn.conagua.gob.mx/tools/GUI/webservices/?method=3"
FRONTS = "https://smn.conagua.gob.mx/tools/GUI/PortalLaravel/public/WebAvisoFfrios"
USER_AGENT = "Mozilla/5.0 (compatible; notice-reader/1.0)"

CARD = re.compile(r'<a href="([^"]+/boletines/(\d{4})/(\d+))"\s+class="prensa-title"\s+title="([^"]*)"')
HEADING = re.compile(r"Comunicado\s*#\s*(\d+)\s*\|\s*(\d{4}-\d{2}-\d{2})\s*</h4>\s*<p[^>]*>(.*?)</p>", re.S)
BODY = re.compile(r'<div class="text-body-secondary"[^>]*>(.*?)</div>', re.S)
ROAD_WORDS = re.compile(
    r"\b(carreter\w*|tramos?|caminos?|puentes?|vialidad\w*|vehicular\w*|"
    r"circulaci[oó]n|derrumbes?|deslizamientos?|socav[oó]n\w*|deslaves?)\b", re.I)
# What tells that something happened to a road, and what only fears it or plans it
DAMAGE = re.compile(
    r"\b(derrumb\w*|desliza\w*|deslaves?|socav[oó]n\w*|hundimientos?|colaps\w*|cierres?|cerrad[oa]s?|restric\w*|afectaci\w*|"
    r"afectad[oa]s?|dañ\w*|interrumpid\w*|obstru\w*|bloquead\w*|bloqueos?|inunda\w*|desbord\w*|incomunicad\w*|ca[ií]da de|ca[ií]d[oa]s?|"
    r"un solo carril|paso provisional)\b", re.I)
MAYBE = re.compile(r"\b(podr[ií]an?|en caso de|probab\w*|posibles?|se recomienda|recomendaci\w*|recomend[oó]|simulacros?|evitar)\b", re.I)
STATION_CARD = re.compile(r'data-id="(\d+)"[^>]*?data-city="([^"]+)"')
OUTSIDE = 43  # the kind of sensor with the rain gauge; the others are of the console, indoors

ROW = re.compile(rb"\{[^{}]*\}")
ISSUED = re.compile(r"Emisi[oó]n:\s*(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})")
FRONT_NUMBER = re.compile(r"No\. Aviso:\s*(\d+)")
FRONT_PDF = re.compile(r'href="(https://smn\.conagua\.gob\.mx/[^"]*generarPDFFrentesFrios/\d+)"')
PERIOD = re.compile(r"\d\s*-\s*Pron[oó]stico para (\d{4}-\d{2}-\d{2})")


class SourceChanged(Exception):
    """The page no longer looks as expected: the editor has to take over."""


def fetch(url):
    with urlopen(Request(url, headers={"User-Agent": USER_AGENT}), timeout=30) as response:
        return response.read()


def fetch_new(url, mark=None):
    """(what the page says, its mark), or (None, mark) if it says that nothing changed since that mark."""
    tag, day = mark or (None, None)
    headers = {"User-Agent": USER_AGENT, "Accept-Encoding": "gzip", **({"If-None-Match": tag} if tag else {}), **({"If-Modified-Since": day} if day else {})}
    try:
        with urlopen(Request(url, headers=headers), timeout=15) as response:
            raw, told = response.read(), response.headers
    except HTTPError as error:
        if error.code == 304:
            error.close()
            return None, mark
        raise
    return gzip.decompress(raw) if told.get("Content-Encoding") == "gzip" else raw, (told.get("ETag"), told.get("Last-Modified"))


def plain(fragment):
    text = re.sub(r"<br\s*/?>|</p>|</li>", "\n", fragment)
    text = html.unescape(re.sub(r"<[^>]+>", "", text)).replace("\xa0", " ")
    return "\n".join(line for line in (" ".join(l.split()) for l in text.split("\n")) if line)


def parse_bulletin_list(page):
    found = [{"id": f"{year}/{number}", "url": url, "title": html.unescape(title)}
             for url, year, number, title in CARD.findall(page)]
    if not found:
        raise SourceChanged("no bulletins in the Civil Protection list")
    return found


def parse_bulletin(page):
    heading = HEADING.search(page)
    body = BODY.search(page, heading.end()) if heading else None
    if not body:
        raise SourceChanged("no heading or text in the Civil Protection bulletin")
    text = plain(body[1])
    sentences = re.split(r"(?<=\.)\s+(?=[A-ZÁÉÍÓÚÑ])|\n", text)
    return {
        "number": heading[1], "date": heading[2], "title": plain(heading[3]), "text": text,
        "road_sentences": [s for s in sentences if ROAD_WORDS.search(s)],
        "roads": [s for s in sentences if ROAD_WORDS.search(s) and DAMAGE.search(s) and not MAYBE.search(s)],
        "kms": find_kms(text),
    }


def parse_station_list(page):
    """[(number, town), ...] of the weather stations of Civil Protection."""
    found = list(dict.fromkeys((number, " ".join(html.unescape(city).split())) for number, city in STATION_CARD.findall(page)))
    if not found:
        raise SourceChanged("no stations in the Civil Protection page")
    return found


def parse_station(raw):
    """The rain that a station has measured and when it said it, or None if it says nothing."""
    try:
        for sensor in json.loads(raw).get("sensors") or []:
            data = sensor.get("data") or []
            if sensor.get("sensor_type") == OUTSIDE and data and data[0].get("rainfall_last_60_min_mm") is not None:
                return {"at": float(data[0]["ts"]), "now_mm": float(data[0].get("rainfall_last_15_min_mm") or 0),
                        "hour_mm": float(data[0]["rainfall_last_60_min_mm"]),
                        "day_mm": float(data[0].get("rainfall_last_24_hr_mm") or 0)}
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise SourceChanged(f"unexpected station: {error!r}") from error
    return None


# States whose towns are on some way to Chiapas: their INEGI number and their name in the file.
STATES = {"07": "Chiapas", "20": "Oaxaca", "27": "Tabasco", "30": "Veracruz"}


def parse_hours(raw, municipalities):
    """Hourly forecast of some municipalities, by INEGI number: {"07068": [hour, hour, ...]}.

    The file holds the whole country, about 100 MB once unzipped, so it is read
    in pieces: a small server does not have the memory to load it at once.
    """
    days = {code: {} for code in municipalities}
    unzip = zlib.decompressobj(zlib.MAX_WBITS | 32)
    wanted, rest = [STATES[state].encode() for state in {code[:2] for code in days}], b""
    try:
        for start in range(0, len(raw), 65536):
            text = rest + (unzip.decompress(raw[start:start + 65536]) if raw[:2] == b"\x1f\x8b" else
                           raw[start:start + 65536])
            end = text.rfind(b"}") + 1
            rest = text[end:]
            for row in ROW.findall(text[:end]):
                if not any(name in row for name in wanted):
                    continue
                try:
                    row = json.loads(row.decode("utf-8"))
                except UnicodeDecodeError:  # the SMN has also served this file in Latin-1
                    row = json.loads(row.decode("latin-1"))
                code = f"{int(row['ides']):02}{int(row['idmun']):03}"
                if code in days:
                    at = datetime.strptime(row["hloc"], "%Y%m%dT%H").replace(tzinfo=CHIAPAS).timestamp()
                    days[code][at] = {
                        "at": at, "rain_chance": float(row["probprec"]), "rain_mm": float(row["prec"]),
                        "temp": float(row["temp"]), "sky": row["desciel"],
                        "wind": float(row["velvien"]), "wind_from": float(row["dirvieng"]),
                        "humidity": float(row["hr"])}
    except (KeyError, TypeError, ValueError, zlib.error) as error:
        raise SourceChanged(f"unexpected SMN forecast: {error!r}") from error
    missing = [code for code, rows in days.items() if not rows]
    if len(missing) > len(days) / 10:  # a few new municipalities are not a broken source
        raise SourceChanged(f"no SMN forecast for {len(missing)} municipalities, such as {missing[:3]}")
    return {code: [rows[at] for at in sorted(rows)] for code, rows in days.items() if rows}


def parse_front(page, state="Chiapas"):
    """The SMN notice of cold fronts: when it was issued and what it says about the state."""
    page = " ".join(html.unescape(page).split())  # the lines of the source are not the lines of the text
    issued, number = ISSUED.search(page), FRONT_NUMBER.search(page)
    if not issued:
        raise SourceChanged("no issue time in the SMN cold front notice")
    day, mentions = None, []
    for line in plain(re.sub(r"</(?:div|h\d|p|li|td|tr)>", "\n", page)).split("\n"):
        heading = PERIOD.search(line)
        if heading:
            day = heading[1]
            line = line[heading.end():]
        for sentence in re.split(r"\.\s+(?=[A-ZÁÉÍÓÚÑ])", line) if day else []:
            for part in sentence.split(";"):
                if state in part and re.search(r"lluvia|chubasco", part, re.I):
                    text = re.sub(r"^\s*(?:así como|y)\s+", "", part).strip(" .")
                    mentions.append({"day": day, "text": text[:1].upper() + text[1:] + "."})
    if not day:
        raise SourceChanged("no forecast periods in the SMN cold front notice")
    at = datetime.strptime(issued[1], "%Y-%m-%d %H:%M:%S").replace(tzinfo=CHIAPAS).timestamp()
    link = FRONT_PDF.search(page)
    return {"number": number[1] if number else None, "issued_at": at,
            "url": link[1] if link else FRONTS, "mentions": mentions}


def main():
    latest = parse_bulletin_list(fetch(BULLETINS).decode("utf-8"))
    print(len(latest), "bulletins. Latest:", latest[0]["id"], latest[0]["title"])
    bulletin = parse_bulletin(fetch(latest[0]["url"]).decode("utf-8"))
    print(bulletin["date"], "| about roads:", bulletin["road_sentences"], "| km:", bulletin["kms"])
    for number, city in parse_station_list(fetch(STATIONS).decode("utf-8"))[:4]:
        print("Station of", city, parse_station(fetch(STATION + number)))
    front = parse_front(fetch(FRONTS).decode("utf-8"))
    print("Cold front notice", front["number"], spoken_time(front["issued_at"]), front["mentions"])
    for code, hours in parse_hours(fetch(HOURS), ["07101", "07068", "27004"]).items():
        print(code, len(hours), "hours. Most rain:", max(hours, key=lambda h: h["rain_chance"]))


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    main()
