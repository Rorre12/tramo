import unittest
from pathlib import Path

from tramo.kilometre import Road, find_kms, metres_between

ROAD = Road.load(Path(__file__).parent.parent / "data" / "mex-195.json")


def point(km):
    place = ROAD.locate(km)
    return place["lon"], place["lat"]


class FindKms(unittest.TestCase):
    def test_ways_of_writing_it(self):
        for text, expected in {
            "cierre total en el km 86+400, tramo Pichucalco-Ixtacomitán": [86.4],
            "Km. 86 + 400": [86.4],
            "a la altura del kilómetro 87": [87],
            "del km 86+400 al km 87+050": [86.4, 87.05],
            "a 20 km de Pichucalco": [],
            "sin kilómetro": [],
        }.items():
            with self.subTest(text):
                self.assertEqual(find_kms(text), expected)


class RealCase(unittest.TestCase):
    """The sinkhole of 8 December 2026 on federal highway 195."""

    # Posts 86 and 87 as published by INEGI.
    POST_86, POST_87 = (-93.10484, 17.47111), (-93.10252, 17.46404)

    def test_posts_land_on_their_published_position(self):
        self.assertLess(metres_between(point(86), self.POST_86), 40)
        self.assertLess(metres_between(point(87), self.POST_87), 40)

    def test_km_87_matches_the_official_photo(self):
        # Coordinates stamped on the photo of the provisional lane at "km 87".
        self.assertLess(metres_between(point(87), (-93.1032, 17.4642)), 100)

    def test_km_86_400_falls_between_both_posts(self):
        place = ROAD.locate(86.4)
        self.assertEqual(place["between_posts"], [86, 87])
        self.assertFalse(place["approximate"])
        self.assertAlmostEqual(metres_between(point(86), point(86.4)), 400, delta=100)


class Limits(unittest.TestCase):
    def test_missing_posts_are_flagged(self):
        self.assertTrue(ROAD.locate(79)["approximate"])
        self.assertFalse(ROAD.locate(83)["approximate"])

    def test_outside_the_known_posts_there_is_no_point(self):
        self.assertIsNone(ROAD.locate(5))
        self.assertIsNone(ROAD.locate(900))

    def test_last_post(self):
        self.assertEqual(ROAD.locate(253)["between_posts"][1], 253)


if __name__ == "__main__":
    unittest.main()
