import gzip
import json
import unittest

from tramo.sources import SourceChanged, parse_bulletin, parse_bulletin_list, parse_front, parse_hours

# Same structure as the real pages, with invented and shortened text.
LIST = '''<a href="https://example.test/boletines/2026/040" class="prensa-title"
 title="Lluvias por el frente fr&iacute;o">Lluvias</a>'''
BULLETIN = '''<h4>Comunicado # 040   |   2026-12-08</h4>
<p class="fs-5">Lluvias en la regi&oacute;n Norte</p>
<div class="text-body-secondary" style="text-align:justify"><p>Se esperan lluvias.<br>
Hay deslizamientos en el tramo Pichucalco–Ixtacomitán, km 86+400.&nbsp;Evite cruzar ríos.</p></div>'''


FRONT = """<p>No. Aviso: 224</p><p>Emisi&oacute;n: 2026-12-21 22:00:00</p>
<a href="https://smn.conagua.gob.mx/x/generarPDFFrentesFrios/663">PDF</a>
<p>Lluvias en Chiapas dentro de la descripci&oacute;n general.</p>
<h4>1-Pron&oacute;stico para 2026-12-23</h4><div>Lluvias fuertes en Veracruz. Viento en Chiapas.</div>
<h4>2-Pron&oacute;stico para 2026-12-24</h4><div>El frente fr&iacute;o n&uacute;m. 14 dejar&aacute; lluvias
intensas en Oaxaca y Chiapas; as&iacute; como lluvias fuertes en Puebla. Habr&aacute; heladas.</div>"""


def row(**changes):
    return {"nes": "Chiapas", "ides": "7", "nmun": "Nicolás Ruíz", "idmun": "58", "hloc": "20261219T06",
            "desciel": "Nublado", "prec": "5.8", "probprec": "75", "temp": "18.4", "hr": "88.1", "velvien": "12.0",
            "dirvieng": "341.3", **changes}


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


class Hours(unittest.TestCase):
    def parse(self, rows, encoding="utf-8"):
        raw = gzip.compress(json.dumps(rows, ensure_ascii=False).encode(encoding))
        return parse_hours(raw, ["07058"])["07058"]

    def test_both_encodings_keep_the_accents(self):
        rows = [row(hloc="20261219T07"), row(), row(nes="Tabasco", ides="27", probprec="99")]
        for encoding in ("utf-8", "latin-1"):
            with self.subTest(encoding):
                hours = self.parse(rows, encoding)
                self.assertEqual([h["at"] for h in hours], [1797681600.0, 1797685200.0])  # 6 and 7 a.m.
                self.assertEqual(hours[0]["rain_chance"], 75)

    def test_a_long_file_is_read_in_pieces_without_losing_rows(self):
        rows = [row(nes="Oaxaca", ides="20") for _ in range(3000)]
        for i in range(48):
            rows.insert(i * 60, row(hloc=f"202612{19 + i // 24}T{i % 24:02}"))
        self.assertEqual(len(self.parse(rows)), 48)

    def test_towns_of_other_states_and_a_missing_municipality(self):
        rows = [row(nes="Tabasco", ides="27", idmun="4")] + [row(idmun=str(i)) for i in range(1, 12)]
        wanted = ["27004", "07999", *(f"07{i:03}" for i in range(1, 12))]
        hours = parse_hours(gzip.compress(json.dumps(rows).encode()), wanted)
        self.assertEqual(hours["27004"][0]["wind"], 12)
        self.assertNotIn("07999", hours)  # one too new for the weather service does not break the rest

    def test_problems_are_reported_not_ignored(self):
        broken = gzip.compress(json.dumps([row(prec="x")]).encode())
        for raw in (b"<html>", b"[{}]", b"[]", b"\x1f\x8bnot gzip", broken):
            with self.subTest(raw), self.assertRaises(SourceChanged):
                parse_hours(raw, ["07058"])


class Fronts(unittest.TestCase):
    def test_only_the_rain_forecast_for_the_state(self):
        front = parse_front(FRONT)
        self.assertEqual((front["number"], front["issued_at"]), ("224", 1797912000.0))
        self.assertTrue(front["url"].endswith("/663"))
        self.assertEqual(front["mentions"], [{
            "day": "2026-12-24", "text": "El frente frío núm. 14 dejará lluvias intensas en Oaxaca y Chiapas."}])

    def test_a_changed_page_is_reported_not_ignored(self):
        for page in ("<html>Sitio en mantenimiento</html>", "Emisión: 2026-12-21 22:00:00"):
            with self.subTest(page), self.assertRaises(SourceChanged):
                parse_front(page)


if __name__ == "__main__":
    unittest.main()
