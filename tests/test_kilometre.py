import unittest

from tramo.kilometre import Road, find_kms, metres_between
from tramo.trips import Trips

TRIPS = Trips()
ROAD = "federal-195-villahermosa-escopetazo"
TOLL_ROAD = "autopista-tuxtla-gutierrez-san-cristobal-de-las-casas"


def point(km, road=ROAD):
    return TRIPS.place(road, km)["point"]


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
        self.assertFalse(TRIPS.place(ROAD, 86.4)["approximate"])
        self.assertAlmostEqual(metres_between(point(86), point(86.4)), 400, delta=100)


class Posts(unittest.TestCase):
    # A straight road to the east, 5 km long, with the kilometres falling and post 8 missing.
    LINE = [(-93, 17), (-93 + 5000 / (111320 * .9563), 17)]
    ROAD = Road(LINE, 5000, [[500, 10], [1500, 9], [3500, 7], [4500, 6]])

    def at(self, km):
        metres, approximate = self.ROAD.metres_at(km)
        return round(metres), approximate

    def test_between_two_posts_in_a_row_it_is_exact(self):
        self.assertEqual(self.at(9.5), (1000, False))
        self.assertEqual(self.at(7), (3500, False))

    def test_a_missing_post_is_flagged(self):
        self.assertEqual(self.at(8), (2500, True))

    def test_past_the_last_post_the_real_distance_counts(self):
        self.assertEqual(self.ROAD.span, (5.5, 10.5))
        self.assertEqual(self.at(10.2), (300, True))
        self.assertEqual(self.at(5.6), (4900, True))

    def test_outside_the_road_there_is_no_point(self):
        self.assertIsNone(self.ROAD.metres_at(5))
        self.assertIsNone(self.ROAD.metres_at(86.4))
        self.assertIsNone(Road(self.LINE, 5000).metres_at(8))


class TollRoad(unittest.TestCase):
    """Tuxtla - San Cristóbal, the toll road. The free one is also highway 190."""

    def test_it_covers_the_whole_toll_road(self):
        for km in (2, 25, 44):
            self.assertEqual(TRIPS.place(TOLL_ROAD, km)["sections"][0][:9], "cuota-190")

    def test_post_25_is_missing_so_its_place_is_approximate(self):
        self.assertTrue(TRIPS.place(TOLL_ROAD, 25)["approximate"])

    def test_the_free_road_kilometres_are_not_on_it(self):
        self.assertEqual(TRIPS.find("san-cristobal", "60")[1], [])


if __name__ == "__main__":
    unittest.main()
