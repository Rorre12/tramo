"""Read the official sources: Civil Protection bulletins and the SMN forecast.

Nothing read here is published on its own. A bulletin only becomes a notice
after the editor confirms the road section and its status.

Run `python -m tramo.sources` to try both sources live.
"""
import gzip
import html
import json
import re
from urllib.request import Request, urlopen

from tramo.kilometre import find_kms

BULLETINS = "https://proteccioncivil.chiapas.gob.mx/prensa"
FORECAST = "https://smn.conagua.gob.mx/tools/GUI/webservices/?method=1"
USER_AGENT = "Tramo/0.1 (+https://github.com/Rorre12/tramo)"

CARD = re.compile(r'<a href="([^"]+/boletines/(\d{4})/(\d+))"\s+class="prensa-title"\s+title="([^"]*)"')
HEADING = re.compile(r"Comunicado\s*#\s*(\d+)\s*\|\s*(\d{4}-\d{2}-\d{2})\s*</h4>\s*<p[^>]*>(.*?)</p>", re.S)
BODY = re.compile(r'<div class="text-body-secondary"[^>]*>(.*?)</div>', re.S)
ROAD_WORDS = re.compile(
    r"\b(carreter\w*|tramos?|caminos?|puentes?|vialidad\w*|vehicular\w*|"
    r"circulaci[oó]n|derrumbes?|deslizamientos?|socav[oó]n\w*|deslaves?)\b", re.I)


class SourceChanged(Exception):
    """The page no longer looks as expected: the editor has to take over."""


def fetch(url):
    with urlopen(Request(url, headers={"User-Agent": USER_AGENT}), timeout=30) as response:
        return response.read()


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
        "kms": find_kms(text),
    }


def parse_forecast(raw, municipalities, state="Chiapas"):
    """Daily forecast of some municipalities: {name: [day, day, ...]}."""
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:  # the SMN has also served this file in Latin-1
        text = raw.decode("latin-1")
    try:
        days = {name: [] for name in municipalities}
        for row in json.loads(text):
            if row["nes"] == state and row["nmun"] in days:
                day = row["dloc"]
                days[row["nmun"]].append({
                    "date": f"{day[:4]}-{day[4:6]}-{day[6:8]}", "sky": row["desciel"],
                    "rain_mm": float(row["prec"]), "rain_chance": float(row["probprec"]),
                    "gust_kmh": float(row["raf"]),
                })
    except (KeyError, TypeError, ValueError) as error:
        raise SourceChanged(f"unexpected SMN forecast: {error!r}") from error
    missing = [name for name, rows in days.items() if not rows]
    if missing:
        raise SourceChanged(f"no SMN forecast for {missing}")
    for rows in days.values():
        rows.sort(key=lambda d: d["date"])
    return days


def main():
    latest = parse_bulletin_list(fetch(BULLETINS).decode("utf-8"))
    print(len(latest), "bulletins. Latest:", latest[0]["id"], latest[0]["title"])
    bulletin = parse_bulletin(fetch(latest[0]["url"]).decode("utf-8"))
    print(bulletin["date"], "| about roads:", bulletin["road_sentences"], "| km:", bulletin["kms"])
    for name, days in parse_forecast(fetch(FORECAST), ["Tuxtla Gutiérrez", "Pichucalco"]).items():
        print(name)
        for day in days:
            print("  ", day)


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    main()
