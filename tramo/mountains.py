"""The mountains beside a road: what stands to one side of it, near, further and far away."""
import base64
import json
import math
import zlib

BANDS_KM = ((3, 7), (8, 15), (17, 30))
COLUMNS = 64
OUTSIDE = .1       # part of the way also looked at before the start and after the end, so the view does not stop there
AHEAD = .07        # part of the way, before and after a point, that says where the road is heading
KM_PER_DEGREE = 111.2
COMPASS = ("este", "noreste", "norte", "noroeste", "oeste", "suroeste", "sur", "sureste")


class Mountains:
    def __init__(self, path):
        grid = json.loads(path.read_text(encoding="utf-8"))
        self.west, self.south, self.step = grid["west"], grid["south"], grid["step"]
        self.wide, self.tall, self.metres = grid["wide"], grid["tall"], grid["metres"]
        self.cells = zlib.decompress(base64.b64decode(grid["cells"]))

    def top(self, lon, lat):
        """The highest point of the square kilometre around a place, in metres."""
        x, y = int((lon - self.west) / self.step), int((lat - self.south) / self.step)
        return self.cells[y * self.wide + x] * self.metres if 0 <= x < self.wide and 0 <= y < self.tall else 0

    def beside(self, road):
        """The side of a road with the highest mountains, as three lines of heights along it.

        One side for the whole way: it is the view from one window of the car.
        """
        sides, across = {1: [], -1: []}, [0, 0]
        for i in range(COLUMNS):
            part = (1 + 2 * OUTSIDE) * i / (COLUMNS - 1) - OUTSIDE
            inside = min(1, max(0, part))
            lon, lat = road.point_at(inside * road.metres)
            (x1, y1), (x2, y2) = (road.point_at(min(1, max(0, inside + d)) * road.metres) for d in (-AHEAD, AHEAD))
            shrink = math.cos(math.radians(lat))
            dx, dy = (x2 - x1) * shrink, y2 - y1
            size = math.hypot(dx, dy) or 1
            beyond = (part - inside) * road.metres / 1000 / KM_PER_DEGREE / size
            lon, lat = lon + dx * beyond / shrink, lat + dy * beyond
            nx, ny = -dy / size, dx / size  # to the left of the road
            across = [across[0] + nx, across[1] + ny]
            for side, columns in sides.items():
                columns.append([max(self.top(lon + side * nx * km / KM_PER_DEGREE / shrink, lat + side * ny * km / KM_PER_DEGREE)
                                    for km in range(near, far + 1)) for near, far in BANDS_KM])
        side = max(sides, key=lambda s: sum(map(sum, sides[s])))
        turn = math.degrees(math.atan2(side * across[1], side * across[0]))
        return {"side": COMPASS[round(turn / 45) % 8], "km": [round((a + b) / 2) for a, b in BANDS_KM],
                "bands": [smooth(band) for band in zip(*sides[side])]}


def smooth(values):
    around = (values[0], *values, values[-1])
    return [round((a + 2 * b + c) / 4) for a, b, c in zip(around, around[1:], around[2:])]
