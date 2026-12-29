"""Settings from the environment or the .env file, and the clock."""
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).parent.parent
NIGHT = 6, 22  # out of these hours what can wait arrives without a sound
CHIAPAS = timezone(timedelta(hours=-6))  # no daylight saving time since 2022


def setting(name, default=""):
    value = os.environ.get(name, "")
    env = ROOT / ".env"
    if not value and env.exists():
        for line in env.read_text(encoding="utf-8-sig").splitlines():
            key, _, rest = line.partition("=")
            if key.strip() == name:
                value = rest.strip()
    return value or default


def address():
    """Where people open the page, without a final slash. Empty if it only lives in this computer."""
    domain = setting("RAILWAY_PUBLIC_DOMAIN")  # the hosting says it by itself
    return setting("TRAMO_URL", f"https://{domain}" if domain else "").rstrip("/")


class Clock:
    """The current time, or a past day that is being replayed."""

    def __init__(self, start=None):
        self.offset = start.timestamp() - time.time() if start else 0

    def now(self):
        return time.time() + self.offset

    def jump_to(self, moment):
        self.offset = moment.timestamp() - time.time()


class Moment:
    """An hour that does not go on."""

    def __init__(self, moment):
        self.jump_to(moment)

    def now(self):
        return self.time

    def jump_to(self, moment):
        self.time = moment.timestamp()


def local(timestamp):
    return datetime.fromtimestamp(timestamp, CHIAPAS)


def spoken_hour(timestamp):
    """'8:20 a.m.'"""
    moment = local(timestamp)
    return f"{moment.hour % 12 or 12}:{moment.minute:02} {'a.m.' if moment.hour < 12 else 'p.m.'}"


def spoken_time(timestamp):
    """'8 dic, 8:20 a.m.'"""
    moment = local(timestamp)
    month = "ene feb mar abr may jun jul ago sep oct nov dic".split()[moment.month - 1]
    return f"{moment.day} {month}, {spoken_hour(timestamp)}"


def spoken_date(iso):
    """'8 dic', from '2026-12-08'"""
    return spoken_time(datetime.fromisoformat(iso + "T12:00:00").replace(tzinfo=CHIAPAS).timestamp()).split(",")[0]


def spoken_moment(timestamp, now):
    """'hoy, 8:20 a.m.', 'ayer, 9:43 p.m.' or 'el viernes 25, 9:43 p.m.'"""
    day = "ayer" if (local(now).date() - local(timestamp).date()).days == 1 else spoken_day(timestamp, now)
    return f"{day}, {spoken_hour(timestamp)}"


def at_night(timestamp):
    """The hours in which a message that can wait arrives without a sound."""
    return not NIGHT[0] <= local(timestamp).hour < NIGHT[1]


def spoken_day(timestamp, now):
    """'hoy', 'mañana' or 'el viernes 25'"""
    day, today = local(timestamp).date(), local(now).date()
    name = "lunes martes miércoles jueves viernes sábado domingo".split()[day.weekday()]
    return {0: "hoy", 1: "mañana"}.get((day - today).days, f"el {name} {day.day}")
