"""Times of the satellite pictures of clouds that the map can show.

The pictures (GOES-19, by NOAA) are served by NASA GIBS and go straight to the
browser; here we only ask which ones exist.
"""
import logging
import re
import threading
import time
from datetime import datetime, timedelta, timezone

from tramo.sources import fetch

log = logging.getLogger("tramo.sky")
GIBS = "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best"
LAYER = "GOES-East_ABI_GeoColor"
MATRIX, MAX_ZOOM = "GoogleMapsCompatible_Level7", 7
HOURS, STEP = 3, timedelta(minutes=30)
KEEP, RETRY = 600, 60
STAMP = "%Y-%m-%dT%H:%M:%SZ"


def parse_times(text):
    """'A/B/PT10M,C' -> every time between A and B, and C."""
    domain = re.search(r"<Domain>([^<]*)</Domain>", text)
    times = []
    for part in filter(None, (domain[1] if domain else "").split(",")):
        start, _, rest = part.partition("/")
        moment = datetime.strptime(start, STAMP)
        end = datetime.strptime(rest.split("/")[0], STAMP) if rest else moment
        while moment <= end:
            times.append(moment)
            moment += timedelta(minutes=10)
    return times


class Sky:
    def __init__(self, fetch=fetch):
        self.fetch, self._lock = fetch, threading.Lock()
        self._frames, self._until, self._asked = [], 0, None

    def frames(self, now):
        """Times of the last hours, oldest first. Empty if NASA does not answer."""
        end = datetime.fromtimestamp(now, timezone.utc).replace(tzinfo=None)
        asked = end.replace(minute=end.minute // 10 * 10, second=0, microsecond=0)
        with self._lock:
            if time.monotonic() < self._until and self._asked and abs(asked - self._asked) <= timedelta(minutes=20):
                return self._frames
            span = f"{(asked - timedelta(hours=HOURS + 1)).strftime(STAMP)}/{asked.strftime(STAMP)}"
            try:
                times = parse_times(self.fetch(
                    f"{GIBS}/wmts.cgi?SERVICE=WMTS&REQUEST=DescribeDomains&VERSION=1.0.0&LAYER={LAYER}"
                    f"&TILEMATRIXSET={MATRIX}&TIME={span}").decode("utf-8"))
                picked = []
                for moment in reversed(times):
                    if not picked or picked[-1] - moment >= STEP:
                        picked.append(moment)
                self._frames = [m.strftime(STAMP) for m in reversed(picked[:HOURS * 2 + 1])]
                self._until = time.monotonic() + KEEP
            except Exception as error:
                log.warning("no satellite times: %r", error)
                self._frames, self._until = [], time.monotonic() + RETRY
            self._asked = asked
            return self._frames

    def layer(self, now):
        return {"frames": self.frames(now), "max_zoom": MAX_ZOOM,
                "tiles": f"{GIBS}/{LAYER}/default/{{time}}/{MATRIX}/{{z}}/{{y}}/{{x}}.png",
                "credit": "NASA GIBS, NOAA GOES-19"}
