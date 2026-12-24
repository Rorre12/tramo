"""The news that may repeat an official notice: which outlets are read, and how.

Civil Protection announces its closures on Facebook, that a program may not read. The media of Chiapas copy them
sometimes hours later, and most offer a feed for programs. Only feeds that their robots.txt allows are read, a few times
per hour. Of an article Tramo keeps what it says about a road, its title and its link, and not its text.

`python -m tramo.press` reads them now and prints what it understands.
"""
import html
import json
import logging
import re
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from email.utils import parsedate_to_datetime
from typing import NamedTuple
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

from tramo import claims
from tramo.config import CHIAPAS, local
from tramo.sources import USER_AGENT, SourceChanged, fetch, plain
from tramo.trips import fold

log = logging.getLogger("tramo.press")
DAY = 86400


class Outlet(NamedTuple):
    name: str
    owner: str          # two outlets of one owner are one voice
    url: str
    kind: str = "feed"  # "map": a news sitemap; "log": the page of the day with the closures of the whole country
    of_chiapas: bool = True


OUTLETS = {
    "diario": Outlet("Diario de Chiapas", "diario", "https://diariodechiapas.com/feed/"),
    "cuarto": Outlet("Cuarto Poder", "cuarto", "https://cuartopoder.mx/feedgooglenews/chiapas"),
    "heraldo": Outlet("El Heraldo de Chiapas", "oem", "https://oem.com.mx/elheraldodechiapas/rss"),
    "sur": Outlet("Diario del Sur", "oem", "https://oem.com.mx/diariodelsur/rss"),
    "orbe": Outlet("El Orbe", "orbe", "https://elorbe.com/feed"),
    "siete": Outlet("Sie7e de Chiapas", "siete", "https://www.sie7edechiapas.com/blog-feed.xml"),
    "paralelo": Outlet("Chiapas Paralelo", "paralelo", "https://www.chiapasparalelo.com/feed/"),
    "alerta": Outlet("Alerta Chiapas", "alerta", "https://alertachiapas.com/feed/"),
    "quadratin": Outlet("Quadratín Chiapas", "quadratin", "https://chiapas.quadratin.com.mx/feed/"),
    "portavoz": Outlet("Portavoz Chiapas", "portavoz", "https://portavozchiapas.com.mx/feed/"),
    "ultimatum": Outlet("Ultimátum Chiapas", "ultimatum", "https://ultimatumchiapas.com/feed/"),
    "minutos": Outlet("3 Minutos Informa", "minutos", "https://3minutosinforma.com/feed/"),
    "reportero": Outlet("Reporte Ciudadano", "reportero", "https://reporteciudadanochiapas.com/feed/"),
    "noticias": Outlet("Noticias de Chiapas", "noticias", "https://www.noticiasdechiapas.com.mx/feed/"),
    "contacto": Outlet("Chiapas en Contacto", "contacto", "https://chiapasencontacto.com/feed/"),
    "asich": Outlet("ASICh", "asich", "https://www.asich.com/feed/"),
    "heraldonet": Outlet("Heraldo Net", "heraldonet", "https://heraldonet.com/feed/"),
    "tabascohoy": Outlet("Tabasco Hoy", "tabascohoy", "https://www.tabascohoy.com/feed/", of_chiapas=False),
    "tabasco": Outlet("Diario de Tabasco", "tabasco", "https://www.diariodetabasco.mx/feed/", of_chiapas=False),
    "quadratintab": Outlet("Quadratín Tabasco", "quadratin", "https://tabasco.quadratin.com.mx/feed/", of_chiapas=False),
    "heraldotab": Outlet("El Heraldo de Tabasco", "oem", "https://oem.com.mx/elheraldodetabasco/rss", of_chiapas=False),
    "ahora": Outlet("Ahora Noticias", "ahora", "https://ahoranoticias.com.mx/feed/", of_chiapas=False),
    "capital": Outlet("Capital México", "capital", "https://www.capitalmexico.com.mx/feed/", of_chiapas=False),
    "heraldomx": Outlet("El Heraldo de México", "heraldomx", "https://heraldodemexico.com.mx/rss/", of_chiapas=False),
    "uno": Outlet("Uno TV", "uno", "https://www.unotv.com/news-sitemap.xml", "map", False),
    "nmas": Outlet("N+", "nmas", "https://www.nmas.com.mx/sitemaps/sitemap_news.xml", "log", False),
}
NEWS = 2 * DAY         # older articles say nothing about now
PAGES = 6              # articles opened for each outlet and reading, at most
AT_ONCE = 4            # owners read at the same time
PAUSE = 2              # seconds between two requests to one owner
LARGEST = 40000        # characters of an article that are read

ITEM = re.compile(r"<item\b.*?</item>", re.S)
URL = re.compile(r"<url>.*?</url>", re.S)
LD_BODY = re.compile(r'"articleBody"\s*:\s*("(?:[^"\\]|\\.)*")')
JUNK = re.compile(r"(?s)<(script|style|nav|footer|aside|form|figcaption)\b.*?</\1>")
DAILY = re.compile(r"carreteras?-(?:bloquead|con-bloqueo|cerrad)|bloqueos-(?:en-)?carreter|cierres?-carreter")
ENTRY = re.compile(r"\b(\d{1,2}):(\d{2}) horas?\s*[.:]\s*")
ENDS = re.compile(r"Más de la Sección|Cargando|Noticias? relacionadas?|Historias recomendadas|\bFotos?:|pic\.twitter")
URL_DAY = re.compile(r"(\d{1,2})-de-([a-z]+)-(?:de-)?(20\d\d)")


def tag(name, item):
    found = re.search(rf"<{name}\b[^>]*>(.*?)</{name}>", item, re.S)
    text = found[1].strip() if found else ""
    return text[9:-3].strip() if text.startswith("<![CDATA[") else html.unescape(text)


def moment(text):
    """The many ways to write a date in a feed, as a timestamp. None if it is not one."""
    text = text.strip()
    try:
        return parsedate_to_datetime(text).timestamp()
    except (TypeError, ValueError, IndexError):
        pass
    try:
        at = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return (at if at.tzinfo else at.replace(tzinfo=CHIAPAS)).timestamp()
    except ValueError:
        pass
    parts = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4}) (\d{1,2}):(\d{2}):\d{2} ([ap])", text)  # '12/23/2026 06:00:00 a. m.'
    if parts:
        month, day, year, hour, minute = map(int, parts.groups()[:5])
        return datetime(year, month, day, hour % 12 + 12 * (parts[6] == "p"), minute, tzinfo=CHIAPAS).timestamp()
    return None


def parse_feed(raw):
    """[{url, title, text, at}, ...]. The text is the whole article or only its summary: each outlet decides."""
    found = []
    for item in ITEM.findall(raw):
        at, text = moment(tag("pubDate", item) or tag("dc:date", item)), max(tag("content:encoded", item), tag("description", item), key=len)
        url = next((u for u in (tag("link", item), tag("guid", item)) if u.startswith("https://")), None)
        if at and url:
            found.append({"url": url, "title": plain(tag("title", item)), "text": plain(JUNK.sub(" ", text)), "at": at})
    if not found:
        raise SourceChanged("no articles in the feed")
    return found


def parse_map(raw):
    found = [{"url": tag("loc", item), "title": tag("news:title", item), "text": "", "at": moment(tag("news:publication_date", item))}
             for item in URL.findall(raw)]
    found = [f for f in found if f["at"] and f["url"].startswith("https://")]
    if not found:
        raise SourceChanged("no articles in the sitemap")
    return found


def parse_article(page):
    """The text of an article: the one it gives to search engines or, without it, its paragraphs."""
    body = LD_BODY.search(page)
    if body and len(body[1]) > 200:
        try:
            return plain(json.loads(body[1], strict=False))[:LARGEST]
        except ValueError:
            pass
    page = JUNK.sub(" ", page)
    main = re.search(r"(?s)<(article|main)\b.*</\1>", page)
    return "\n".join(filter(None, map(plain, re.findall(r"(?s)<p\b[^>]*>(.*?)</p>", main[0] if main else page))))[:LARGEST]


def parse_log(page, url, at):
    """The page that N+ fills through the day with what the National Guard and CAPUFE report: [(when, text), ...]"""
    text = " ".join(plain(re.sub(r"<[^>]+>", " ", JUNK.sub(" ", page))).split())
    start = local(at).replace(hour=0, minute=0, second=0, microsecond=0)
    if day := URL_DAY.search(url):
        try:
            start = start.replace(year=int(day[3]), month=claims.MONTHS.index(day[2]) + 1, day=int(day[1]))
        except ValueError:
            pass
    parts, found = ENTRY.split(text), []
    for hour, minute, said in zip(parts[1::3], parts[2::3], parts[3::3]):
        said = ENDS.split(said)[0].strip()[:600]
        if int(hour) < 24 and int(minute) < 60 and said:
            found.append((start.timestamp() + int(hour) * 3600 + int(minute) * 60, re.sub(r"\.\s+", ", ", said)))
    if not found:
        raise SourceChanged("no entries in the page of the day")
    return found


def about_roads(title, text, of_chiapas=True):
    """Whether an article is worth reading: a road and something that happened to it."""
    words = claims.lower(f"{title}. {text}")
    return bool((of_chiapas or "chiapas" in words) and claims.ROADISH.search(words) and
                any(p.search(words) for p in (claims.CLOSED, claims.ONE_LANE, claims.OPEN, claims.HAZARD, claims.CAUSES["crash"])))


def marks(text, keep=1):
    """The groups of four words of a text, as numbers. With `keep`, one of each so many: enough to know a copy."""
    words = fold(text).split()
    return sorted({n for i in range(len(words) - 3) if (n := zlib.crc32(" ".join(words[i:i + 4]).encode())) % keep == 0})


class Press:
    """Reads every outlet and gives its new articles about roads."""

    def __init__(self, trips, fetch=fetch, sleep=time.sleep):
        self.trips, self.fetch, self.sleep = trips, fetch, sleep
        self.answers, self._rules = {}, {}

    def allowed(self, url, now):
        """What robots.txt says, asked once a day. If the site does not answer, today it is not read."""
        site = "https://" + urlsplit(url).netloc
        asked, rules = self._rules.get(site, (0, None))
        if not rules or now - asked > DAY:
            rules = RobotFileParser()
            try:
                rules.parse(self.fetch(site + "/robots.txt").decode("utf-8", "replace").splitlines())
            except HTTPError as error:
                rules.parse([] if error.code in (404, 410) else ["User-agent: *", "Disallow: /"])
            self._rules[site] = now, rules
        return rules.can_fetch(USER_AGENT.split("compatible; ")[1].split("/")[0], url)

    def page(self, url):
        self.sleep(PAUSE)
        return self.fetch(url).decode("utf-8", "replace")

    def understand(self, key, item, title, text, at):
        outlet, found = OUTLETS[key], []
        for claim in claims.read(title, text, at, self.trips):
            if outlet.of_chiapas or claim["codes"]:
                said = claim.pop("text")
                found.append({**claim, "marks": marks(said)})
        return {"key": item, "outlet": key, "title": (title or text)[:200], "at": at, "claims": found, "marks": marks(text, 3)}

    def read(self, key, now, known=lambda key: False):
        """The articles of an outlet that nobody had read: [{key, outlet, title, at, claims, marks}, ...]"""
        outlet, found, opened = OUTLETS[key], [], 0
        if not self.allowed(outlet.url, now):
            raise PermissionError("robots.txt")
        raw = self.fetch(outlet.url).decode("utf-8", "replace")
        items = [i for i in (parse_feed if outlet.kind == "feed" else parse_map)(raw) if now - i["at"] < NEWS]
        if outlet.kind == "log":
            for item in [i for i in items if DAILY.search(i["url"])][:2]:
                page = self.page(item["url"])
                for at, said in parse_log(page, item["url"], item["at"]):
                    entry = f"{item['url']}#{local(at):%H%M}-{zlib.crc32(said.encode()):x}"
                    if at <= now + 600 and now - at < NEWS and not known(entry):
                        article = self.understand(key, entry, "", said, at)
                        for claim in article["claims"]:
                            claim["who"] = claim["who"] or ["gn"]  # the page says that the list is theirs
                        found.append(article)
            return found
        for item in items:
            if known(item["url"]):
                continue
            text, at = item["text"], min(item["at"], now)
            if about_roads(item["title"], text, outlet.of_chiapas or outlet.kind == "map") or (
                    outlet.kind == "map" and "chiapas" in claims.lower(item["url"] + item["title"]) and claims.HAZARD.search(claims.lower(item["title"]))):
                if len(text) < 800 and outlet.owner != "oem" and opened < PAGES:  # OEM closes its pages to programs
                    opened += 1
                    try:
                        if self.allowed(item["url"], now):
                            text = max(text, parse_article(self.page(item["url"])), key=len)
                    except OSError as error:
                        log.info("%s: %r", item["url"], error)
                found.append(self.understand(key, item["url"], item["title"], text if outlet.of_chiapas or about_roads(item["title"], text, False) else "", at))
            else:
                found.append({"key": item["url"], "outlet": key, "title": item["title"][:200], "at": at, "claims": [], "marks": []})
        return found

    def read_all(self, now, known=lambda key: False):
        """Every outlet, a few at a time. `answers` keeps how each one went."""
        owners = {}
        for key, outlet in OUTLETS.items():
            owners.setdefault(outlet.owner, []).append(key)

        def one(keys):
            found = []
            for i, key in enumerate(keys):
                if i:
                    self.sleep(PAUSE)
                try:
                    found += self.read(key, now, known)
                    self.answers[key] = {"at": now, "error": None}
                except Exception as error:  # one outlet that fails is not a reason to stop the rest
                    self.answers[key] = {**self.answers.get(key, {"at": None}), "error": type(error).__name__}
                    log.info("%s: %r", key, error)
            return found

        with ThreadPoolExecutor(AT_ONCE) as pool:
            return [article for some in pool.map(one, owners.values()) for article in some]


def main():
    from tramo.trips import Trips
    press, now = Press(Trips()), time.time()
    for article in sorted(press.read_all(now), key=lambda a: a["at"]):
        if article["claims"]:
            print(f"\n{local(article['at']):%d %b %H:%M} {OUTLETS[article['outlet']].name}: {article['title'][:120]}")
            for c in article["claims"]:
                print("   ", c["status"], c["how"], c["causes"], c["road"], c["kms"], c["sites"], c["codes"], c["who"])
    print({k: v["error"] for k, v in press.answers.items() if v["error"]} or "every outlet answered", round(time.time() - now), "s")


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    main()
