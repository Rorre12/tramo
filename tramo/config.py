"""Settings from the environment or the .env file, and the clock."""
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).parent.parent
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


class Clock:
    """The current time, or a past day that is being replayed."""

    def __init__(self, start=None):
        self.offset = start.timestamp() - time.time() if start else 0

    def now(self):
        return time.time() + self.offset

    def jump_to(self, moment):
        self.offset = moment.timestamp() - time.time()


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


def spoken_day(timestamp, now):
    """'hoy', 'mañana' or 'el viernes 25'"""
    day, today = local(timestamp).date(), local(now).date()
    name = "lunes martes miércoles jueves viernes sábado domingo".split()[day.weekday()]
    return {0: "hoy", 1: "mañana"}.get((day - today).days, f"el {name} {day.day}")
