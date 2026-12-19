import gzip
import json
import unittest

from tramo.sources import SourceChanged, parse_bulletin, parse_bulletin_list, parse_forecast

# Same structure as the real pages, with invented and shortened text.
LIST = '''<a href="https://example.test/boletines/2026/040" class="prensa-title"
 title="Lluvias por el frente fr&iacute;o">Lluvias</a>'''
BULLETIN = '''<h4>Comunicado # 040   |   2026-12-08</h4>
<p class="fs-5">Lluvias en la regi&oacute;n Norte</p>
<div class="text-body-secondary" style="text-align:justify"><p>Se esperan lluvias.<br>
Hay deslizamientos en el tramo Pichucalco–Ixtacomitán, km 86+400.&nbsp;Evite cruzar ríos.</p></div>'''


def row(**changes):
    return {"nes": "Chiapas", "nmun": "Nicolás Ruíz", "dloc": "20261219T00", "desciel": "Nublado",
            "prec": "5.8", "probprec": "75", "raf": "12.3", **changes}


class Bulletins(unittest.TestCase):
    def test_list(self):
        self.assertEqual(parse_bulletin_list(LIST), [{
            "id": "2026/040", "url": "https://example.test/boletines/2026/040",
            "title": "Lluvias por el frente frío"}])

    def test_bulletin(self):
        bulletin = parse_bulletin(BULLETIN)
        self.assertEqual((bulletin["number"], bulletin["date"]), ("040", "2026-12-08"))
        self.assertEqual(bulletin["title"], "Lluvias en la región Norte")
        self.assertEqual(bulletin["road_sentences"],
                         ["Hay deslizamientos en el tramo Pichucalco–Ixtacomitán, km 86+400."])
        self.assertEqual(bulletin["kms"], [86.4])

    def test_a_changed_page_is_reported_not_ignored(self):
        for parse in (parse_bulletin_list, parse_bulletin):
            with self.subTest(parse.__name__), self.assertRaises(SourceChanged):
                parse("<html>Sitio en mantenimiento</html>")


class Forecast(unittest.TestCase):
    def test_both_encodings_keep_the_accents(self):
        rows = [row(dloc="20261220T00"), row(), row(nes="Tabasco", prec="99")]
        for encoding in ("utf-8", "latin-1"):
            with self.subTest(encoding):
                raw = gzip.compress(json.dumps(rows, ensure_ascii=False).encode(encoding))
                days = parse_forecast(raw, ["Nicolás Ruíz"])["Nicolás Ruíz"]
                self.assertEqual([d["date"] for d in days], ["2026-12-19", "2026-12-20"])
                self.assertEqual(days[0]["rain_mm"], 5.8)

    def test_problems_are_reported_not_ignored(self):
        for raw in (b"<html>", b"[{}]", b"[]"):
            with self.subTest(raw), self.assertRaises(SourceChanged):
                parse_forecast(raw, ["Pichucalco"])


if __name__ == "__main__":
    unittest.main()
