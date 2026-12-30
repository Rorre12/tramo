"""The page in English: every sentence of the code has its translation, with the same pieces, and what the server says is understood."""
import json
import re
import shutil
import subprocess
import unittest

from tests.test_app import TRIPS
from tramo import cause, desk, notices, reports, risk, signs
from tramo.config import ROOT

WEB = ROOT / "web"


def sentences(code):
    """The keys of every t`...` of a file, as words.js makes them: 'Afecta {0} viajes'. They can be one inside another."""
    found = []

    def read(i):
        """From just after a ` to just after the one that closes it."""
        key, pieces = "", 0
        while code[i] != "`":
            if code[i] == "\\":
                key, i = key + code[i + 1], i + 2
            elif code.startswith("${", i):
                key, pieces, i, deep = f"{key}{{{pieces}}}", pieces + 1, i + 2, 1
                while deep:
                    if code[i] == "`":
                        mine = bool(re.search(r"\b(?:t|say)$", code[max(0, i - 4):i]))
                        inner, i = read(i + 1)
                        if mine:
                            found.append(inner)
                        continue
                    if code[i] in "'\"":
                        i = code.index(code[i], i + 1)
                    deep += (code[i] == "{") - (code[i] == "}")
                    i += 1
            else:
                key, i = key + code[i], i + 1
        return key, i + 1

    for start in re.finditer(r"(?<![\w.$])(?:t|say)`", code):
        found.append(read(start.end())[0])
    return found


def keys():
    return {key: path.name for path in sorted(WEB.glob("*.js")) if path.name not in ("words.js", "en.js") for key in sentences(path.read_text(encoding="utf-8"))}


@unittest.skipUnless(shutil.which("node"), "it needs Node to read the dictionary")
class English(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """The dictionary, and what `heard` makes of all that the server can say."""
        notice = {"source": "press", "voices": []}
        cls.said = {trips_name for trips_name in {w["name"] for name in ("pichucalco", "palenque", "tonala", "comitan", "arriaga", "tapachula--comitan") for w in TRIPS.options(name, ())}}
        cls.said |= {TRIPS.where("federal-195-villahermosa-escopetazo", 86.4), TRIPS.where("federal-195-villahermosa-escopetazo", 80, 86.4)}
        voice = {"name": "El Orbe", "who": ["pc"], "official": False, "url": "https://x"}
        for status in ("closed", "one_lane", "caution", "open"):
            for family in (None, *cause.FAMILIES):
                for kinds in ([], *([kind] for kind, (of, *_) in cause.KINDS.items() if of == family)):
                    for smoke, flow in (([], ""), (["smoke"], "stop_go"), ([], "turns"), ([], "partial")):
                        cls.said.add(desk.told(status, [{**voice, "causes": [family] if family else []}, {**voice, "name": "N+", "causes": []}], working=True, vague=True, kinds=kinds + smoke, flow=flow))
            for some in range(1, 2 ** len(desk.ORDER)):  # every mixture of what a notice can add, said by its source or by another one
                for by in (desk.OFFICIAL["pc"], "N+"):
                    notes = [{"kind": kind, "by": by, "day": "2026-12-09", "weather": bool(some % 2)} for i, kind in enumerate(desk.ORDER) if some >> i & 1]
                    cls.said.add(desk.told(status, [{**voice, "name": desk.OFFICIAL["pc"], "official": True, "causes": ["slide"]}], vague=True, near="Rancho de Don Germán", notes=notes))
            for count in (1, 2):
                cls.said.add(notices.quoting([{**voice, "name": str(i)} for i in range(count + 1)], False))
        cls.said |= {*risk.NAMES.values(), *risk.PASS.values(), *risk.FLOW.values(), "ya lo apagaron"} | {text for _, text in risk.DANGERS.values()}
        cls.said |= {cause.label(family) for family in cause.FAMILIES} | {cause.label(family, [kind]) for kind, (family, *_) in cause.KINDS.items()}
        cls.said |= set(reports.KINDS.values())
        cls.said |= {f"{sure} {what}" for sure in ("Parece que", "Un viajero dice que") for what in (*signs.SAID.values(), "sigue cerrado", "sigue en un carril")}
        cls.said |= {"Lo dice un viajero. No es oficial.", "Lo dicen 3 viajeros. No es oficial.", "El tránsito volvió a moverse, según TomTom. No es oficial.",
                     "Lo dicen 2 viajeros y el tránsito volvió a moverse, según TomTom. No es oficial.", "norte", "noroeste", "Ahí no pasa ninguno de los caminos que conocemos."}
        code = ("const { EN, HEARD } = await import(process.argv[1]); let text = ''; for await (const part of process.stdin) text += part;"
                "const heard = s => HEARD.reduce((said, [form, words]) => said.replace(form, words), s);"
                "console.log(JSON.stringify({ EN, heard: Object.fromEntries(JSON.parse(text).map(s => [s, heard(s)])) }))")
        out = subprocess.run([shutil.which("node"), "--input-type=module", "-e", code, (WEB / "en.js").as_uri()], input=json.dumps(sorted(cls.said)),
                             capture_output=True, text=True, encoding="utf-8", check=True).stdout
        cls.words = json.loads(out)

    def test_every_sentence_is_translated(self):
        self.assertEqual({}, {key: file for key, file in keys().items() if key not in self.words["EN"]})

    def test_no_translation_is_left_over(self):
        self.assertEqual(set(), set(self.words["EN"]) - set(keys()))

    def test_the_same_pieces(self):
        pieces = lambda text: sorted(re.findall(r"\{\d\}", text))
        self.assertEqual([], [key for key, text in self.words["EN"].items() if pieces(key) != pieces(text)])

    def test_what_the_server_says_is_understood(self):
        spanish = re.compile(r"\b(?:el|la|los|las|por|según|entre|cerrado|paso|ya|sigue|puede|cruzar|material|incendio|humo|vía|cruza|riesgo|intermitente|primero|clima|abrir|abren|carril|dicen?|que|citan?|viajeros?|derrumbe|obras|trabajan|sabe|está|Pasé|norte)\b", re.I)
        left = {text: said for text, said in self.words["heard"].items() if spanish.search(re.sub(r"El Orbe|la Guardia", "", said))}
        self.assertEqual({}, left)



class Colours(unittest.TestCase):
    def test_every_colour_has_a_value_in_both_themes(self):
        css = (WEB / "style.css").read_text(encoding="utf-8")
        light = set(re.findall(r"(--[\w-]+):", css[css.index(":root"):css.index("}", css.index(":root"))]))
        used = set(re.findall(r"var\((--[\w-]+)", css + "".join(path.read_text(encoding="utf-8") for path in WEB.glob("*.js"))))
        given = set(re.findall(r"(--[\w-]+)['\"]?\s*[:,]", "".join(path.read_text(encoding="utf-8") for path in WEB.glob("*.js")) + css.split("[data-theme=dark] {", 1)[1].split("}", 1)[1]))
        self.assertEqual(set(), used - light - given)
        self.assertEqual([], re.findall(r"(--[\w-]+): var\(\1\)", css))
        dark = set(re.findall(r"(--[\w-]+):", css.split("[data-theme=dark] {")[1].split("}")[0]))
        self.assertEqual(set(), dark - light - given)


if __name__ == "__main__":
    unittest.main()
