"""Read the official sources: Civil Protection bulletins, SMN forecast and cold fronts.

Nothing read here is published on its own. A bulletin only becomes a notice
after the editor confirms the road section and its status.

Run `python -m tramo.sources` to try them live.
"""
import html
import json
import re
import zlib
from datetime import datetime
from urllib.request import Request, urlopen

from tramo.config import CHIAPAS, spoken_time
from tramo.kilometre import find_kms

BULLETINS = "https://proteccioncivil.chiapas.gob.mx/prensa"
HOURS = "https://smn.conagua.gob.mx/tools/GUI/webservices/?method=3"
FRONTS = "https://smn.conagua.gob.mx/tools/GUI/PortalLaravel/public/WebAvisoFfrios"
USER_AGENT = "Tramo/0.2 (+https://github.com/Rorre12/tramo)"

CARD = re.compile(r'<a href="([^"]+/boletines/(\d{4})/(\d+))"\s+class="prensa-title"\s+title="([^"]*)"')
HEADING = re.compile(r"Comunicado\s*#\s*(\d+)\s*\|\s*(\d{4}-\d{2}-\d{2})\s*</h4>\s*<p[^>]*>(.*?)</p>", re.S)
BODY = re.compile(r'<div class="text-body-secondary"[^>]*>(.*?)</div>', re.S)
ROAD_WORDS = re.compile(
    r"\b(carreter\w*|tramos?|caminos?|puentes?|vialidad\w*|vehicular\w*|"
    r"circulaci[oó]n|derrumbes?|deslizamientos?|socav[oó]n\w*|deslaves?)\b", re.I)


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


def parse_hours(raw, municipalities, state="Chiapas"):
    """Hourly forecast of some municipalities: {name: [hour, hour, ...]}.

    The file holds the whole country, about 100 MB once unzipped, so it is read
    in pieces: a small server does not have the memory to load it at once.
    """
    days = {name: {} for name in municipalities}
    unzip = zlib.decompressobj(zlib.MAX_WBITS | 32)
    wanted, rest = f'"{state}"'.encode(), b""
    try:
        for start in range(0, len(raw), 65536):
            text = rest + (unzip.decompress(raw[start:start + 65536]) if raw[:2] == b"\x1f\x8b" else
                           raw[start:start + 65536])
            end = text.rfind(b"}") + 1
            rest = text[end:]
            for row in ROW.findall(text[:end]):
                if wanted not in row:
                    continue
                try:
                    row = json.loads(row.decode("utf-8"))
                except UnicodeDecodeError:  # the SMN has also served this file in Latin-1
                    row = json.loads(row.decode("latin-1"))
                if row["nes"] == state and row["nmun"] in days:
                    at = datetime.strptime(row["hloc"], "%Y%m%dT%H").replace(tzinfo=CHIAPAS).timestamp()
                    days[row["nmun"]][at] = {
                        "at": at, "rain_chance": float(row["probprec"]), "rain_mm": float(row["prec"]),
                        "temp": float(row["temp"]), "sky": row["desciel"]}
    except (KeyError, TypeError, ValueError, zlib.error) as error:
        raise SourceChanged(f"unexpected SMN forecast: {error!r}") from error
    missing = [name for name, rows in days.items() if not rows]
    if missing:
        raise SourceChanged(f"no SMN forecast for {missing}")
    return {name: [rows[at] for at in sorted(rows)] for name, rows in days.items()}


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
    front = parse_front(fetch(FRONTS).decode("utf-8"))
    print("Cold front notice", front["number"], spoken_time(front["issued_at"]), front["mentions"])
    for name, hours in parse_hours(fetch(HOURS), ["Tuxtla Gutiérrez", "Pichucalco"]).items():
        print(name, len(hours), "hours. Most rain:", max(hours, key=lambda h: h["rain_chance"]))


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    main()
