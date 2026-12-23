"""Turn the "km 86+400" of an official notice into a point on the map."""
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
    """A section of road: its line and its posts, [[metres from the start, km], ...]."""

    def __init__(self, line, metres, posts=()):
        self.line, self.metres = line, metres
        self._at = [0.0]
        for a, b in zip(line, line[1:]):
            self._at.append(self._at[-1] + metres_between(a, b))
        # The metres were measured before simplifying the line.
        self._scale = self._at[-1] / metres
        # The kilometres may fall along the section: with this sign they always grow.
        self._sign = -1 if posts and posts[-1][1] < posts[0][1] else 1
        self._posts = [m for m, _ in posts]
        self._kms = [self._sign * km for _, km in posts]
        self.span = tuple(sorted(self.km_at(m) for m in (0, metres))) if posts else None

    def point_at(self, metres):
        at = metres * self._scale
        i = min(max(bisect_right(self._at, at) - 1, 0), len(self.line) - 2)
        a, b = self.line[i], self.line[i + 1]
        length = self._at[i + 1] - self._at[i]
        t = min(1, (at - self._at[i]) / length) if length else 0
        return [round(a[0] + (b[0] - a[0]) * t, 6), round(a[1] + (b[1] - a[1]) * t, 6)]

    def nearest(self, lon, lat):
        """(metres along the road, metres away) of its closest point."""
        wide, best = math.cos(math.radians(lat)), (0, float("inf"))
        for i, (a, b) in enumerate(zip(self.line, self.line[1:])):
            x, y, dx, dy = (lon - a[0]) * wide, lat - a[1], (b[0] - a[0]) * wide, b[1] - a[1]
            length = dx * dx + dy * dy
            t = min(1, max(0, (x * dx + y * dy) / length)) if length else 0
            off = math.hypot(x - t * dx, y - t * dy)
            if off < best[1]:
                best = (self._at[i] + t * (self._at[i + 1] - self._at[i])) / self._scale, off
        return best[0], math.radians(best[1]) * 6371008.8

    def stretch(self, start_m, end_m):
        """The line between two distances along the road."""
        start, end = sorted((start_m, end_m))
        inside = [p for p, at in zip(self.line, self._at) if start * self._scale < at < end * self._scale]
        return [self.point_at(start), *inside, self.point_at(end)]

    def km_at(self, metres):
        """The kilometre at a distance along the road. Past the last post, the real distance counts."""
        i = min(max(bisect_right(self._posts, metres) - 1, 0), len(self._posts) - 2)
        (m0, m1), (k0, k1) = self._posts[i:i + 2], self._kms[i:i + 2]
        if m0 <= metres <= m1:
            return self._sign * (k0 + (k1 - k0) * (metres - m0) / (m1 - m0))
        return self._sign * (k0 + (metres - m0) / 1000 if metres < m0 else k1 + (metres - m1) / 1000)

    def metres_at(self, km):
        """(distance along the road, whether it is approximate) of a kilometre, or None if it is not here.

        It is approximate if a post is missing on either side. Outside the section
        there is no point: better none than a made-up one.
        """
        if not self.span or not self.span[0] - .02 <= km <= self.span[1] + .02:
            return None
        km *= self._sign
        i = bisect_right(self._kms, km) - 1
        if i < 0 or km > self._kms[-1]:
            near = 0 if i < 0 else -1
            found = self._posts[near] + (km - self._kms[near]) * 1000, True
        else:
            i = min(i, len(self._kms) - 2)
            (m0, m1), (k0, k1) = self._posts[i:i + 2], self._kms[i:i + 2]
            found = m0 + (m1 - m0) * (km - k0) / (k1 - k0), km not in (k0, k1) and k1 - k0 > 1
        return min(max(found[0], 0), self.metres), found[1]
