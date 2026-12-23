"""The notices for other programs: CAP 1.2, Atom and GeoJSON."""
import re
import time
import unittest
from datetime import datetime
from math import cos, hypot, radians
from xml.etree import ElementTree

from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.test_app import FACEBOOK, HOUR, NOW, TRIPS, FakeTelegram, draft
from tramo import feeds
from tramo.bot import Bot
from tramo.notices import check
from tramo.server import create_app
from tramo.store import Store

CAP, ATOM = "{urn:oasis:names:tc:emergency:cap:1.2}", "{http://www.w3.org/2005/Atom}"
# From https://docs.oasis-open.org/emergency/cap/v1.2/CAP-v1.2.xsd: the order of the elements, the ones that
# cannot be missing (with !) and the words that each one accepts.
ORDER = {
    "alert": "identifier! sender! sent! status! msgType! source scope! restriction addresses code note references incidents info",
    "info": "language category! event! responseType urgency! severity! certainty! audience eventCode effective onset expires "
            "senderName headline description instruction web contact parameter resource area",
    "area": "areaDesc! polygon circle geocode altitude ceiling", "parameter": "valueName! value!"}
WORDS = {
    "status": "Actual Exercise System Test Draft", "msgType": "Alert Update Cancel Ack Error", "scope": "Public Restricted Private",
    "category": "Geo Met Safety Security Rescue Fire Health Env Transport Infra CBRNE Other",
    "responseType": "Shelter Evacuate Prepare Execute Avoid Monitor Assess AllClear None",
    "urgency": "Immediate Expected Future Past Unknown", "severity": "Extreme Severe Moderate Minor Unknown",
    "certainty": "Observed Likely Possible Unlikely Unknown"}


class Feeds(unittest.TestCase):
    def setUp(self):
        self.now = time.time()
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)
        self.web = TestClient(self.app())

    def app(self, **options):
        return create_app(self.store, "x", bot=Bot(self.store, TRIPS, api=FakeTelegram()), background=False, trips=TRIPS, **options)

    def publish(self, event=None, ago=1, **changes):
        notice = check(draft(published_at=self.now - ago * HOUR, **changes), TRIPS, self.now)
        return self.store.add_notice(notice, event)

    def valid(self, element, name="alert"):
        """Follows the official schema. Gives back what each element says."""
        rules = ORDER[name].split()
        order, found = [rule.rstrip("!") for rule in rules], [child.tag.removeprefix(CAP) for child in element]
        self.assertEqual(found, sorted(found, key=order.index))
        self.assertLessEqual({rule[:-1] for rule in rules if rule.endswith("!")}, set(found))
        said = {}
        for child, tag in zip(element, found):
            if tag in ORDER:
                said.setdefault(tag, []).append(self.valid(child, tag))
                continue
            said[tag] = child.text
            if tag in WORDS:
                self.assertIn(child.text, WORDS[tag].split())
            if tag in ("sent", "effective", "expires"):
                self.assertRegex(child.text, r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[-+]\d\d:\d\d$")
            if tag in ("identifier", "sender"):
                self.assertNotRegex(child.text, r"[\s,<&]")
        return said

    def cap(self, notice, web=None):
        answer = (web or self.web).get(f"/api/notices/{notice['id']}.cap")
        self.assertEqual((answer.status_code, answer.headers["content-type"]), (200, "application/cap+xml"))
        said = self.valid(ElementTree.fromstring(answer.content))
        return said, said["info"][0]

    def entries(self, web=None, inside=""):
        feed = ElementTree.fromstring((web or self.web).get(inside + "/api/notices.atom").content)
        return [{"title": e.findtext(ATOM + "title"), "updated": e.findtext(ATOM + "updated"),
                 **{link.get("rel"): link.get("href") for link in e.iter(ATOM + "link")}} for e in feed.iter(ATOM + "entry")]

    def test_a_closure_and_what_came_after(self):
        first = self.publish(ago=3)
        said, info = self.cap(first)
        self.assertEqual((said["msgType"], said["status"], said["source"]), ("Alert", "Actual", "Protección Civil Chiapas"))
        self.assertEqual((info["web"], info["responseType"], info["severity"]), (FACEBOOK, "Avoid", "Unknown"))
        self.assertIn("Cierre total: Federal 195, km 86+400", info["headline"])
        self.assertIn("no es una autoridad", info["senderName"])
        second = self.publish(first["event"], ago=2, status="one_lane")
        third = self.publish(first["event"], status="open")
        said, info = self.cap(third)
        self.assertEqual((said["msgType"], info["responseType"], info["urgency"]), ("Update", "AllClear", "Past"))
        self.assertEqual(said["references"].split(), [f"{feeds.SENDER},tramo-{n['id']},{self.cap(n)[0]['sent']}" for n in (first, second)])
        self.assertEqual(said["incidents"], self.cap(first)[0]["incidents"])

    def test_a_withdrawn_notice_cancels_its_message_and_does_not_say_that_it_is_open(self):
        first = self.publish()
        self.publish(section="federal-200-tapanatepec-talisman", km_from=100, ago=2)
        sent = self.cap(first)[0]["sent"]
        self.store.withdraw(first["id"], self.now + 60)
        said, info = self.cap(first)
        self.assertEqual((said["msgType"], said["references"]), ("Cancel", f"{feeds.SENDER},tramo-{first['id']},{sent}"))
        self.assertIn("no quiere decir que la carretera esté abierta", said["note"])
        self.assertNotEqual(info["responseType"], "AllClear")
        newest, other = self.entries()
        self.assertTrue(newest["title"].startswith("Aviso retirado. Cierre total"))
        self.assertGreater(datetime.fromisoformat(newest["updated"]), datetime.fromisoformat(other["updated"]))
        self.assertEqual(len(self.web.get("/api/notices.geojson").json()["features"]), 1)

    def test_the_feed_leads_to_each_message(self):
        self.assertEqual(self.entries(), [])
        for i in range(3):
            self.publish(km_from=86 + i, ago=3 - i)
        for entry in self.entries():
            self.assertEqual(entry["alternate"], FACEBOOK)
            self.assertEqual(self.web.get(entry["related"].removeprefix("http://testserver")).status_code, 200)
        self.assertEqual(self.web.get("/api/notices/99.cap").status_code, 404)

    def test_the_links_work_inside_another_site(self):
        self.publish()
        outside = FastAPI()
        outside.mount("/caminos", self.app())
        entry, = self.entries(TestClient(outside), "/caminos")
        self.assertRegex(entry["related"], r"^http://testserver/caminos/api/notices/\d+\.cap$")

    def test_a_copied_text_does_not_break_it(self):
        found = self.publish(text="Cierre\x0b total & <b>derrumbe</b> \u200b🚧")
        self.assertIn("Cierre total & <b>derrumbe</b>", self.cap(found)[1]["description"])
        self.assertEqual(len(self.entries()), 1)

    def test_the_circle_holds_the_whole_stretch(self):
        whole = TRIPS.usual("pichucalco")["steps"][0].lstrip("-")
        for where in ({}, {"km_to": 95}, {"section": whole, "km_from": None}):
            with self.subTest(where):
                found = self.publish(**where)
                lat, lon, radius = map(float, re.split("[ ,]", self.cap(found)[1]["area"][0]["circle"]))
                for line in TRIPS.place(found["section"], found["km_from"], found["km_to"])["lines"]:
                    for x, y in line:
                        self.assertLessEqual(hypot((x - lon) * 111.32 * cos(radians(lat)), (y - lat) * 110.57), radius)

    def test_the_map_of_another_page(self):
        empty = self.web.get("/api/notices.geojson")
        self.assertEqual((empty.json()["features"], empty.headers["content-type"]), ([], "application/geo+json"))
        self.assertEqual(empty.headers["access-control-allow-origin"], "*")
        self.assertIn("no quiere decir que esté abierto", empty.json()["about"])
        self.publish()
        self.publish(km_from=60, km_to=70)
        point, line = sorted(self.web.get("/api/notices.geojson").json()["features"], key=lambda f: f["id"])
        self.assertEqual((point["geometry"]["type"], line["geometry"]["type"]), ("Point", "LineString"))
        lon, lat = point["geometry"]["coordinates"]
        self.assertTrue(-94.2 < lon < -90.3 and 14.5 < lat < 18)
        self.assertEqual((point["properties"]["state"], point["properties"]["url"]), ("closed", FACEBOOK))
        self.assertIn("Pichucalco", point["properties"]["trips"])

    def test_asking_again_costs_nothing_until_something_changes(self):
        for path in ("/api/notices.atom", "/api/notices.geojson"):
            with self.subTest(path):
                tag = self.web.get(path).headers["etag"]
                again = self.web.get(path, headers={"If-None-Match": tag})
                self.assertEqual((again.status_code, again.content), (304, b""))
                self.publish()
                self.assertEqual(self.web.get(path, headers={"If-None-Match": tag}).status_code, 200)

    def test_only_this_is_open_to_other_pages(self):
        self.assertNotIn("access-control-allow-origin", self.web.get("/api/board").headers)

    def test_a_replay_is_an_exercise(self):
        web = TestClient(self.app(replay=True))
        found = self.store.add_notice(check(draft(), TRIPS, NOW))
        said, _ = self.cap(found, web)
        self.assertEqual(said["status"], "Exercise")
        self.assertIn("No es un aviso de hoy", said["note"])
        self.assertIn("REPETICIÓN", web.get("/api/notices.atom").text)


if __name__ == "__main__":
    unittest.main()
