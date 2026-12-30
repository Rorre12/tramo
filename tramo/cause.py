"""What exactly happened on a road, and for how long that says something of how it is now.

`claims.CAUSES` has a few families, which are enough to know that two texts tell the same event. Here each family is
looked at closely: a fire can be of grass, with only smoke on the road, or of a truck. What the text does not say stays
as the family, and is never guessed.
"""
import re

HOUR = 3600
# {family: (how a notice says it, how the list of dangers says it)}
FAMILIES = {"slide": ("un derrumbe", "derrumbe"), "sink": ("un hundimiento", "hundimiento"), "flood": ("una inundación", "inundación"),
            "crash": ("un accidente", "accidente"), "tree": ("un árbol caído", "árbol caído"), "fire": ("un incendio", "incendio"),
            "spill": ("un derrame", "derrame"), "protest": ("un bloqueo", "bloqueo"), "works": ("obras", "obras")}
# {kind: (family, words, how a notice says it, how the list of dangers says it)}. In each family the first one found is told
KINDS = {
    "grass": ("fire", r"(?:incendi\w*|quema|fuego)\b[^.;]{0,25}\b(?:pastizal\w*|pasto|zacat\w+|maleza|hierba)", "un incendio de pastizal", "incendio de pastizal"),
    "forest": ("fire", r"incendi\w* (?:\w+ )?forestal\w*", "un incendio forestal", "incendio forestal"),
    "vehicle": ("fire", r"incendi\w*\b[^.;]{0,30}\b(?:vehiculos?|vehicular|automovil\w*|autos?|camion\w*|tractocamion\w*|trailer|autobus\w*|remolque|motociclet\w+)\b|\b(?:vehiculo|automovil|auto|camion|camioneta|tractocamion|trailer|autobus)\b[^.;]{0,30}\b(?:se incendi\w+|en llamas|incendiad[oa])",
                "el incendio de un vehículo", "vehículo incendiado"),
    "tanker": ("spill", r"\b(?:pipa|autotanque)\b", "el accidente de una pipa", "pipa accidentada"),
    "rocks": ("slide", None, "la caída de rocas", "caída de rocas"),
    "hole": ("sink", None, "un socavón", "socavón"),
    "puddle": ("flood", None, "un encharcamiento", "encharcamiento"),
    "rollover": ("crash", r"\bvolca\w*|\bvolco\b", "una volcadura", "volcadura"),
    "collision": ("crash", r"\bchoque\b|\bcho(?:co|caron)\b|\bcolision\w*", "un choque", "choque"),
}
KINDS = {kind: (family, words and re.compile(words), *told) for kind, (family, words, *told) in KINDS.items()}
# The mild name of a family is only for a text that never says the serious one: (its words, the serious ones)
MILD = {"rocks": (r"\b(?:caida|desprendimientos?) de (?:rocas?|piedras?)|\brocas\b", r"derrumb|desliz|deslave|desgaj|remocion de"),
        "hole": (r"\bsocavon", r"hundi|colaps|\bcedi"), "puddle": (r"\bencharc", r"inund|desbord|crecida|anega")}
MILD = {kind: tuple(map(re.compile, words)) for kind, words in MILD.items()}
SMOKE = re.compile(r"\bhumo\b|\bhumareda")
EMPTY = re.compile(r"\b(?:pipa|autotanque)\b[^.;]{0,40}\bvaci[oa]\b")  # it carried nothing
PASSING = {"fire", "crash"}  # what ends the same day, if there was already a way to pass
USUAL, SHORT, ENDING = 12, 4, 2  # hours that a notice is good for: the usual, what passes, and a fire that is already out


def kinds_of(text, families):
    """What a text says, in lower case and without accents, more exactly than its families: ["grass", "smoke"]"""
    found, taken = [], set()
    for kind, (family, words, *_) in KINDS.items():
        if family not in families or family in taken:
            continue
        if words.search(text) if words else MILD[kind][0].search(text) and not MILD[kind][1].search(text):
            if kind != "tanker" or not EMPTY.search(text):
                found.append(kind)
                taken.add(family)
    return found + ["smoke"] * bool("fire" in families and SMOKE.search(text))


def exact(family, kinds):
    """The kind of a family that is known, or None."""
    return next((kind for kind in kinds if kind in KINDS and KINDS[kind][0] == family), None)


def because(family, kinds=()):
    """'el humo de un incendio de pastizal'"""
    kind = exact(family, kinds)
    said = KINDS[kind][2] if kind else FAMILIES[family][0]
    return f"el humo {'del ' + said[3:] if said.startswith('el ') else 'de ' + said}" if family == "fire" and "smoke" in kinds else said


def label(family, kinds=()):
    """'incendio de pastizal'"""
    kind = exact(family, kinds)
    return KINDS[kind][3] if kind else FAMILIES[family][1]


def passes(status, causes):
    """Whether it ends soon by itself. Never a closure: until somebody says that it is open, it is closed."""
    return status in ("one_lane", "caution") and bool(causes) and set(causes) <= PASSING


def lasts(status, causes, notes=()):
    """The hours that a notice is good for without any news."""
    if not passes(status, causes):
        return USUAL
    return ENDING if set(causes) == {"fire"} and any(note["kind"] == "out" for note in notes) else SHORT
