"""Turn the "km 86+400" of an official notice into a point on the map."""
import json
import math
import re
from bisect import bisect_right

# "km 86+400", "Km. 86 + 400", "kilómetro 87"
KM = re.compile(r"\bk(?:il[oó]metros?|ms?)\b\.?\s*(\d{1,4})(?:\s*\+\s*(\d{3}))?(?!\d)", re.IGNORECASE)


def find_kms(text):
    """Every kilometre mentioned in a text, as floats: 'km 86+400' -> [86.4]."""
    return [int(km) + int(metres or 0) / 1000 for km, metres in KM.findall(text)]


def metres_between(a, b):
    """Distance between two (lon, lat) points."""
    lon1, lat1, lon2, lat2 = map(math.radians, (*a, *b))
    h = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2)
    return 2 * 6371008.8 * math.asin(math.sqrt(h))


class Road:
    def __init__(self, data):
        self.code, self.name, self.posts = data["code"], data["name"], data["posts"]
        self.line = data["line"]
        self._at = [0.0]
        for a, b in zip(self.line, self.line[1:]):
            self._at.append(self._at[-1] + metres_between(a, b))
        # The posts were measured on a projected map; rescale to this line.
        self._scale = self._at[-1] / data["length_m"]

    @classmethod
    def load(cls, path):
        with open(path, encoding="utf-8") as file:
            return cls(json.load(file))

    def _point_at(self, metres):
        i = min(max(bisect_right(self._at, metres) - 1, 0), len(self.line) - 2)
        a, b = self.line[i], self.line[i + 1]
        length = self._at[i + 1] - self._at[i]
        t = (metres - self._at[i]) / length if length else 0
        return a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t

    def metres_at(self, km):
        """Distance along the road of a kilometre, or None outside the known posts."""
        kms = [post["km"] for post in self.posts]
        if not kms[0] <= km <= kms[-1]:
            return None
        i = min(bisect_right(kms, km) - 1, len(kms) - 2)
        low, high = self.posts[i], self.posts[i + 1]
        t = (km - low["km"]) / (high["km"] - low["km"])
        return low["at_m"] + (high["at_m"] - low["at_m"]) * t

    def stretch(self, start_m, end_m):
        """The line between two distances along the road."""
        start, end = sorted((start_m * self._scale, end_m * self._scale))
        inside = [p for p, at in zip(self.line, self._at) if start < at < end]
        return [list(self._point_at(start)), *inside, list(self._point_at(end))]

    def locate(self, km):
        """Place a kilometre between its two nearest posts.

        Returns None outside the known posts: better no point than a made-up one.
        `approximate` is True when a post is missing between the two used.
        """
        metres = self.metres_at(km)
        if metres is None:
            return None
        kms = [post["km"] for post in self.posts]
        i = min(bisect_right(kms, km) - 1, len(kms) - 2)
        low, high = self.posts[i], self.posts[i + 1]
        lon, lat = self._point_at(metres * self._scale)
        return {
            "lon": round(lon, 6), "lat": round(lat, 6),
            "between_posts": [low["km"], high["km"]],
            "approximate": km not in (low["km"], high["km"]) and high["km"] - low["km"] > 1,
        }
