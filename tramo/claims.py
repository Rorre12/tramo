"""What a text says about the roads: where, what happened, who says it and when.

A piece of news, a bulletin or a pasted post becomes a list of claims, one for each place. A claim holds facts and
not the words of whoever wrote it. What the text does not say is left out: here nothing is guessed.
"""
import heapq
import math
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import date, timedelta
from functools import lru_cache

from tramo import cause as causing
from tramo.civil import NOT_A_TOWN, ORIGIN, flat, seats
from tramo.config import local
from tramo.kilometre import find_kms, metres_between
from tramo.trips import UnknownPlace, fold

LINK = re.compile(r"https?://[^\s<>\"']+")
# What a list of places starts each line with. If two lines or more have it, each one is another place
ITEM = re.compile(r"(?m)^\W{0,3}?([📍🔹🔸▪●•►🟠🔴🟡🟢])")
NEXT = "¶ "
SENTENCE = re.compile(r"(?<=[.!?…;])\s+(?=[\"“«¿¡(#]*(?:[A-ZÁÉÍÓÚÑ]|\d{1,2}:\d\d))|\s*\n+\s*|\s*[•●▪►🔴🟠🟡🟢⚠✅🚧🚨📍➡]\ufe0f?\s*")

# The patterns read a text in lower case and without accents, but with its commas.
WAY = r"(?:circulacion|transito|trafico|paso|carretera|autopista|tramo|camino|via|vialidad|libramiento|puente)"
OPEN = re.compile(
    rf"\breabr(?:e|en|io|ieron)\b|\breabiert[oa]|\breapertura\b|\bya hay paso\b|\blevanta(?:n|ron) (?:el|los) bloqueo|"
    rf"\bopera con normalidad|\bcirculacion (?:normal|libre)\b|\bpaso (?:libre|liberado|abierto)\b|\blibera(?:n|ron) (?:la|el|ambos|los|todos los) |"
    rf"\blibre (?:la|el) {WAY}\b|\b{WAY} ?liberad[oa]\b|\breapertur(?:a|o|aron) (?:la|el)\b|\b{WAY}\b[^.;]{{0,40}}\b(?:totalmente|completamente) (?:despejad|liberad|abiert)[oa]|"
    rf"\brestablecimiento de (?:la )?circulacion|\brestablec(?:e|en|io|ieron|iendo)(?:se)?\b[^.;]{{0,30}}\b{WAY}\b|"
    rf"\b(?:se|fue|quedo|queda|ha sido)\b(?: \w+)?,? (?:reanud|normaliz|liber|restablec)(?:a|o|ada|ado|ida|ido|e|io)\b[^.;]{{0,40}}\b{WAY}\b|"
    rf"\b{WAY}\b[^.;]{{0,90}}\b(?:fue|quedo|queda|ha sido) (?:liberad|restablecid|reabiert|abiert|reanudad|normalizad)[oa]|"
    rf"\b(?:abr|reanud)(?:e|en|io|ieron|a|an|o|aron) (?:\w+mente |ya |de nuevo )?(?:la|el|ambos|los dos|todos los) (?:{WAY[3:-1]}|carriles|sentidos)\b|\bvuelven? a abrir|\bvolvi(?:o|eron) a abrir|"
    r"\b(?:conclu(?:ye|yen|yo|yeron)|termin(?:a|an|o|aron)|finaliz(?:a|an|o|aron)) (?:el |los |un |este )?(?:bloqueos?|cierres?)\b|"
    rf"\b(?:queda|quedo|esta|fue) (?:\w+ )?abiert[oa] (?:el|la) {WAY}\b|\bya (?:se )?pueden? (?:circular|pasar|transitar|cruzar)\b")
# The end of the story: "logrando retirar el árbol y liberar la vía". What the same sentence says before is of the past
FREE = r"(?:liber|restablec|reabr|despej|rehabilit|habilit|reanud|normaliz)"
RELEASED = re.compile(
    rf"\b(?:logr(?:o|aron|ando|andose)|permiti(?:o|eron)|procedi(?:o|eron) a|consigui\w+|se pudo) (?:\w+,? ){{0,6}}?{FREE}\w*|"
    rf"\b{FREE}(?:ando|iendo) (?:la|el|las|los|ambos|por completo|completamente|totalmente)\b")
PARTLY = re.compile(r"^[^.;]{0,90}?\b(?:un(?: solo)? carril|medio carril|provisional|parcial|intermitente|alternad)")
ONE_LANE = re.compile(
    r"\bun(?: solo)? carril\b|\bmedio carril\b|\buno de (?:los|sus)(?: \w+)? carriles|\bcierre (?:\w+ )?(?:del|de|en) (?:el |uno )?carril\b|\bcarril(?: \w+){0,4}? cerrado|\bcerrado el carril\b|\bpaso (?:esta |se encuentra )?limitado|\bpaso (?:provisional|alternado|intermitente|parcial|controlado)|\b(?:circulacion|transito) (?:alternad[oa]|intermitente|parcial)|"
    r"\bde (?:manera|forma) (?:intermitente|alternada|parcial)|\breduccion de (?:un )?carril|\bmedia calzada|\bcierre parcial|\bparcialmente\b(?! (?:nublad|despejad|solead))|\bobstruccion parcial")
CLOSED = re.compile(
    rf"\bcierres? (?:total|de (?:la |una )?(?:circulacion|carretera|autopista|via\w*|camino)|a la circulacion|carreter|vial|preventiv|en )|\bcorte (?:\w+ )?(?:de |a |en )(?:la )?{WAY}\b|\bcierran\b|\bcierra\b|\bcerraron\b|"
    rf"\bcierre\b|\bse cerro\b|\bcerro (?:la (?:circulacion|carretera|autopista|via|vialidad)|el (?:paso|tramo|transito|camino|acceso)|ambos|por completo|totalmente|temporalmente)\b|\bcerrad[oa]s?\b|\b(?:sin|no hay|nulo) paso\b|\bincomunicad[oa]s?\b|"
    rf"\b{WAY}\b[^.;]{{0,60}}\b(?:suspendid|interrumpid|bloquead|obstruid|impedid)[oa]s?\b|"
    rf"\b(?:suspend|interrump|bloque|obstru|impid|imposibilit)(?:e|en|io|ieron|ido|ida|a|an|o|aron|ada|ado|eo|eos|ye|yo|yen|yeron|ia|ian|iendo|ando)\b[^.;]{{0,60}}\b{WAY}\b|"
    rf"\b(?:{WAY}|acceso vehicular)\b[^.;]{{0,60}}\brestringid[oa]\b(?! (?:a|para) \w+ (?:pesad|de carga))|\brestringid[oa] (?:el|la) {WAY}\b|"
    rf"\bbloqueos? (?:carreter|en |sobre )|\bsuspension (?:\w+ )?(?:de |del )(?:la )?{WAY}\b|"
    r"\bno (?:se )?(?:pueden?|permiten?|es posible|logran?) (?:el )?(?:cruzar|pasar|paso|circular|transitar|transito)\b(?! por alto)|\bimposible (?:el )?(?:cruzar|pasar|paso|circular|transitar|transito)\b|"
    r"\bvolvi(?:o|eron) a (?:cerrar|bloquear|interrumpir)|\bcubr(?:e|en|io|ieron) (?:\w+ )?(?:ambos|los dos|todos los) (?:carriles|sentidos)\b")
STATUS = ("one_lane", ONE_LANE), ("open", OPEN), ("closed", CLOSED)
# What was in the way and is not any more: "retiró la tierra que obstruía medio carril"
WAS = r"[^.;]{0,120}\bque (?:\w+ )?(?:obstru|bloque|imped|interrump|invad|cerra|cubr|afecta|mant)\w*(?:ia|ian|aba|aban|yo|yeron|o|aron)\b(?: (?:parcial|total)mente| por completo| de manera parcial)?"
DONE = r"\b(?:realiz(?:o|aron)|llev(?:o|aron) a cabo|efectu(?:o|aron)|ejecut(?:o|aron)|conclu(?:yo|yeron|imos))\b"
CLEAR = r"\b(?:retir(?:o|ar)|corte|remocion|remover|limpieza|levantamiento|despeje)\b"
SOLVED = re.compile(rf"(?:\b(?:retir(?:o|aron|ada|ado|adas|ados)|removi(?:o|eron)|limpi(?:o|aron)|despej(?:o|aron)|quit(?:o|aron))\b|{DONE}[^.;]{{0,80}}{CLEAR}){WAS}(?:[^.;]{{0,30}}\b(?:un|medio) carril\b)?|"
                    r"(?<!una vez )\bconclu(?:yo|yeron|imos|idos|idas|ir)\b[^.;]{0,40}\b(?:trabajos|labores|maniobras|retiro|limpieza)\b(?:[^.;]{0,160}\bobstru\w+ (?:\w+ )?(?:un|medio) carril\b)?")
# Someone is working on it: it does not say how the road is, but it is news for whoever waits
WORKING = re.compile(r"\b(?:realizan?|se realizaran|continuan?|mantienen?|trabajan?|laboran?|iniciaron|trabajos|labores|maniobras|maquinaria|a la espera de)\b[^.;]{0,90}\b(?:retir(?:o|ar|an|ando)|remocion|remover|"
                     r"limpieza|liberar|liberacion|despejar|restablecer|rehabilitar|rehabilitacion|reparacion|acondicionamiento|trasiego|sofocar|extinguir|(?:combate|control)[^.;]{0,20} (?:del?|al) (?:incendio|fuego|siniestro))\b|\bmaquinaria\b[^.;]{0,50}\b(?:traslad|trabaj|permanec|labor)")
NOW = re.compile(r"\b(?:realizan?|se realizaran|continuan?|mantienen?|trabajan?|laboran?|retiran?|atienden?|permanecen?|se encuentran?|se reporta|se registran?)\b")
# What whoever goes there has to know, besides that it is closed: nobody crosses on foot either, more of the hill can
# come down or still does, the cleaning has not started or already has one lane ready, who will go by first and when
NOTES = {
    "foot": re.compile(r"\bprohib\w*[^.;]{0,90}\ba pie\b|\bno (?:se )?(?:puede[n]?|permite[n]?|hay paso|intent\w+|cru\w+|pas\w+)\b[^.;]{0,50}\b(?:ni(?: siquiera)?|incluso|tampoco) a pie\b|"
                       r"\b(?:paso|acceso|transito) (?:vehicular y )?peatonal\b[^.;]{0,30}\bcerrad[oa]\b|\bcerr\w+ el (?:paso|acceso) (?:vehicular y )?peatonal\b|\bimpid\w+ el paso [^.;]{0,40}\ba pie\b"),
    "rocks": re.compile(r"\b(?:desprendimientos?|caida|deslizamientos?) (?:continu|constante)\w*|\b(?:siguen?|continuan?|aun|todavia) (?:cayendo|(?:el|la|los|con el) (?:desprendimientos?|caida) de)\b"),
    "lane": re.compile(r"\b(?:habilit|limpi|despej|liber)(?:o|aron|ar|ado)\b (?:\w+ ){0,3}?(?:un|medio) carril\b"),
    "light": re.compile(r"\b(?:apertura|abrir\w*|reapertura|paso|circulacion)\b[^.;]{0,40}\b(?:vehiculos?|unidades|autos) (?:compact|liger|pequen|livian|particular)\w*[^.;]{0,90}\b(?:depender\w*|en cuanto|cuando|una vez)\b"),
    "opens": re.compile(r"\b(?:(?:se )?(?:preve[n]?|espera[n]?|estima[n]?)|programad[oa]|reabrir(?:a|an)|se abrira|abriran|quedara abiert[oa]|sera (?:reabiert|abiert)[oa]|se restablecera)\b[^.;]{0,90}"),
    "falling": re.compile(r"\b(?:tem(?:e|en|er|or|ia|ian)|riesgos?|peligro|posib\w+|podri?an?|puede[n]?|pudier\w+|amenaz\w+|persist\w+|siguen?|continuan?|aun|todavia)\b[^.;]{0,60}"
                          r"\b(?:nuevos?|nuevas|otr[oa]s?|mas)\b[^.;]{0,25}\b(?:derrumb|desprend|desliz|desgaj|deslav|caidas? de|rocas|piedras)"),
    "out": re.compile(r"\b(?:sofoc|extingu|liquid|apag)(?:o|aron|io|ieron|ad[oa]|id[oa])\b[^.;]{0,60}\b(?:incendio|fuego|llamas|siniestro)\b|\b(?:incendio|fuego|siniestro)\b[^.;]{0,80}\b(?:sofocado|extinguido|liquidado|apagado)\b|"
                      r"\blogr\w+ (?:\w+ ){0,3}?(?:sofocar|extinguir|apagar)\b|\bliquidacion total\b|\b100 ?% de control"),
    "later": re.compile(r"\b(?:programad[oa]s?|(?:inici|comenz|empez|realiz|reanud|retom|continu)ar(?:a|an|ia|ian))\b[^.;]{0,60}\b(?:primeras? horas?|al? amanecer|manana temprano|dia siguiente)\b(?: (?:de |del )?(?:hoy|manana|dia siguiente))?"),
}
OPENING = re.compile(rf"\b(?:reabr|reapertura|abrir|abiert|apertura|restablec|liber|reanud)\w*")
ONLY = re.compile(r"\b(?:solo|solamente|unicamente|salvo|excepto)\b")
NOT_FEARED = re.compile(r"\b(?:sin|descart\w+|no (?:hay|existe[n]?|se (?:observa|reporta|registra)n?)|evitar|prevenir)\W+(?:\w+\W+){0,4}$")
CAUSES = {
    "slide": r"derrumb|desliza|deslizo|deslave|desgaj|caida de (?:rocas|piedras|material)|\brocas\b|\btalud|remocion de",
    "sink": r"hundimi|hundi[oe]|socav|(?<!arbol )(?<!arboles )colaps|\bgrieta|agriet|\bcedio|\bcedieron|fractura",
    "tree": r"\barbol(?:es)?\b(?: \w+)? (?:caid|colaps|derrib|desgaj)|\bcaida de (?:\w+ ){0,3}arbol|\barbol(?:es)?\b[^.;]{0,30}\bobstru",
    "flood": r"inund|encharc|anega|desbord|crecida",
    "crash": r"choque|chocar|accidente|volca|volco|colision|percance|siniestr|salida del camino|atropell",
    "fire": r"(?<!contra )(?<!sin )incendi(?!os)|\ben llamas\b|\bquema de (?:pastizal|maleza)",
    "spill": r"derrame|autotanque|\bpipa\b(?= (?:de (?:combustible|gas|diesel|doble)|con |carga|volca|siniestra|accidenta|que ))|(?:volca\w+|volco|accidente|percance) (?:de |a )?(?:una |la )pipa\b",
    "protest": r"\bbloqueos\b|\b(?:un|el|del|este) bloqueo\b|\bbloqueo carretero|bloquean|bloquearon|manifesta|manifiest|protest|planton|normalistas|\bcnte\b|magisteri",
    "works": r"\bobras?\b|mantenimiento|rehabilitacion",
}
CAUSES = {cause: re.compile(words) for cause, words in CAUSES.items()}
HAZARD = re.compile("|".join(CAUSES[c].pattern for c in ("slide", "sink", "flood", "tree")) + r"|\bextrem\w+ (?:\w+ )?precauci|neblina|\bbaches?\b")
ROADISH = re.compile(rf"\b(?:{WAY[3:-1]}|carreter\w+|caminos|tramos|puentes|vados?|vias|vialidades|bulevar|boulevard|calzada|carril\w*|vial|federal \d+|km|kilometros?)\b")

ANGRY = re.compile(r"manifest|protest|planton|normalist|\bcnte\b|magisteri|poblador|habitantes|ejidatari|transportist")
NATURAL = {"slide", "sink", "flood", "tree", "crash"}  # "provocó el bloqueo del tránsito" is not a protest
HARMLESS = re.compile(r"\bno (?:se (?:encuentra|ve|ven) )?(?:compromet|afect|represent|impid)\w*|\bsin (?:afecta|representar|comprometer|riesgo|reportes? de|registros? de)\w*|\bno se (?:reporta|registra)n?\b")
RURAL = re.compile(r"\bterraceria\b|\b(?:tramo|camino|carretera) municipal\b|\bcaminos? de acceso\b|\bcaminos? (?:rural|vecinal|saca)|\bcaminos? (?:a|de|al|hacia) (?:(?:la|el|las|los) )?(?:localidad|comunidad|rancheria|colonia|ejido|canton|poblado|zona)")
CLEANED = re.compile(rf"\b(?:retiro|retir(?:aron|ada|ado)|remocion|limpieza|desazolve|desasolve|desrame|poda|derribo)\b[^.;]{{0,70}}(?:{HAZARD.pattern})")

# What has not happened, may happen or happened long ago
MAYBE = re.compile(r"\b(?:podri?an?|(?<!\bya )(?<!\bya se )puede[n]?|pudiera\w*|en caso de|posibles?|probab\w+|riesgos? de|eventual\w*|programad[oa]s?|preve[n]?|prevista?s?|anunci\w+|"
                   r"convoc\w+|amena[zc]\w+|habra|simulacros?|cero|reducci\w+ (?:de|en)|si hay|cuando)\W+(?:[\w+]+\W+){0,6}$")
TIGHT = re.compile(r"\b(?:evitar|respetar|atender|sin(?! embargo)|ni|exige\w*|exigir|amenazan?)\W+(?:\w+\W+){0,2}$")
NOT_YET = re.compile(r"\b(?:mientras|hasta|cuando|para|a fin de|aun no|todavia no|no|sin que|una vez|esperan?|buscan?|podr\w+|permit\w+)\W+(?:\w+\W+){0,4}$")
DENIED = re.compile(r"\bno (?:se |ha |han |esta |estan )?$")  # "el vehículo no obstruye la circulación"
NOT_THIS = re.compile(r"\b(?:les|le|nos)\W+(?:\w+\W+){0,3}$|\bal\W+$")  # "les bloqueó el paso", "al cierre de junio"
AVOIDED = re.compile(r"\b(?:para que|a fin de que|para no|sin que)\b[^.;]{0,60}$")  # "para que no se queden incomunicadas"
DREADED = re.compile(r"\b(?:evit\w+|preven(?!tiv)\w+|riesgos?|posibles?|futur[oa]s?|nuevos)\W+(?:\w+\W+){0,4}$")
LATER = re.compile(r"\W*(?:[\w+]+\W+){0,12}?a partir de(?:l| las| este| el| manana)\b")
# When it is how a sentence says: before, now or later. The news tell in past tense what is still so, "un derrumbe cerró
# la carretera"; what lasted and is told as finished is not, "estuvo cerrada tres días". What is announced is not yet.
UNITS = r"(?:horas?|dias?|noches?|semanas?)"
UNDONE = re.compile(r"\b(?:evit(?:an|aron|o)|intentos? de|intent(?:an|aron|o)|retirar|desalojar|levantar|liberar|disuadir|impedir)\W+(?:(?:el|la|los|un|de|del|este|posibles?)\W+){0,2}$")
# What a text closes and is not a road: its edition, the bars, a bend. And what it only asks
ELSEWHERE = re.compile(r"\bcierres? de (?:la |las |los |su )?(?:edicion|bares?|urnas|casillas|campanas?|ano|mes|jornada|negocios?|comercios?|escuelas?|cantinas?|centros? \w+|locales|empresas?|ventanillas?)\b|"
                       r"\bcurvas? (?:\w+ )?cerradas?\b|\b(?:terminales|negocios|comercios|escuelas|locales|oficinas|puertas|tiendas) (?:\w+ )?cerrad[oa]s\b|¿[^?]*(?:\?|$)")
SHUT = re.compile(r"\bcierre (?:preventivo|total|vial)\b")  # of a road, although the sentence does not say it
GOING_ON = re.compile(r"\b(?:mantenian?|persistian?|estaban?|permanecian?)(?: [\w+]+){0,3} $")
AT_LAST = re.compile(r"\b(?:hasta|al cierre|aun|todavia|al momento)\b")
LASTED = re.compile(rf"\b(?:estuv(?:o|ieron)|permaneci(?:o|eron)|mantuv(?:o|ieron)|habian?|(?:tras|luego de|despues de) (?:haber )?(?:estar|permanecer|quedar))(?: [\w+]+){{0,4}} $|"
                    rf"\b(?:tras|luego de|despues de|al cabo de)(?: [\w+]+){{1,4}} {UNITS}(?: [\w+]+){{0,2}} $")
FINISHED = re.compile(r"^[^.;,]{0,90}?\b(?:duro|concluyo|termino|finalizo|se (?:prolongo|extendio))\b")
HOW_LONG = re.compile(rf"^[^.;]{{0,60}}?\b(?:(?:durante|por)(?: [\w+]+){{0,4}}? {UNITS}|durante (?:toda )?(?:la|el) (?:noche|madrugada|manana|tarde|dia|fin de semana))\b")
AT_ONCE = re.compile(r"\b(?:qued(?:o|aron)|fue(?:ron)?|cerr(?:o|aron)|bloque(?:o|aron)|interrumpi(?:o|eron)|suspendi(?:o|eron)|impidi(?:o|eron)|obstruy(?:o|eron)|realiz(?:o|aron)|instal(?:o|aron)|hicieron|hizo)\b")
RECALLED = re.compile(r"\b(?:en (?:aquella|esa) (?:ocasion|fecha)|en (?:aquel|ese) (?:entonces|dia)|recuerdan?|record(?:o|aron|ar|emos))\b")
WILL = re.compile(r"\b(?:sera|seran|estara|estaran|quedara|quedaran|haran?|tendran?)(?: [\w+]+){0,3} $")
TOMORROW = re.compile(r"(?<!\bla )(?<!\besta )(?<!\buna )(?<!\bcada )\bmanana\b|\bproxim[oa]s? (?:\w+ )?(?:dias?|semanas?|fin de semana|lunes|martes|miercoles|jueves|viernes|sabado|domingo)\b|\bdia siguiente\b")
UNTIL = re.compile(r"\bhasta (?:nuevo aviso|que|nueva orden)\b|\bmientras\b|\bindefinid")
AT_AN_HOUR = re.compile(r"\bde (?:las )?\d{1,2}(?::\d\d)?(?: horas)? a (?:las )?\d{1,2}(?::\d\d)?\b")
GOES_ON = r"(?:mantienen?|mantendran?|continuan?|continuaran?|siguen?|seguiran?|persisten?|permanecen?|permaneceran?|prevalecen?)"
KEPT = re.compile(rf"\b{GOES_ON}(?: [\w+]+){{0,4}}? (?:cierre|cerrad[oa]s?|suspendid[oa]s?|interrumpid[oa]s?|bloquead[oa]s?|incomunicad[oa]s?|obstruid[oa]s?|sin (?:paso|acceso))\b(?!(?: (?:de|en|a|el|un|uno|medio|solo))* carril| (?:vial )?parcial| de manera parcial)")
PRESENT = re.compile(rf"\b(?:{GOES_ON[3:-1]}|aun|todavia|hay|se encuentran?|cierran?|bloquean?|llevan?|cumplen?|hoy|ahora|actualmente|al momento|hasta nuevo aviso|nuevamente|volvi(?:o|eron)|"
                     r"estan? (?:\w+ )?(?:cerrad|bloquead|interrumpid|suspendid|incomunicad|obstruid|sin (?:paso|acceso))\w*|(?:nuev[oa]s?|otr[oa]s?) (?:cierres?|bloqueos?|derrumbes?|desl\w+|hundimientos?))\b")
FEARED = re.compile(r"\b(?:podri?an?|puede[n]?|pudiera\w*|podran?|en caso de|posibles?|probab\w+|riesgo|se recomienda|recomendaci\w+|pronostic\w+|preve[n]?|prevenir|evitar|vigila\w*|susceptib\w+|simulacro\w*)\b")
LONG_AGO = re.compile(r"\bhace (?:\w+ ){1,3}(?:anos?|mes(?:es)?|semanas?)\b|\b(?:ano|mes|semana|temporada) pasad[oa]\b|\bpasad[oa] (?:ano|mes|semana|temporada)\b|durante (?:los|las) ultim|en los ultimos|cada (?:ano|temporada)|en temporada de|aniversario|desde hace|en su momento|tras varias|durante ese mismo|\bhan? (?:sido )?(?:registrad|enfrentad)o")
STILL = re.compile(rf"\b(?:{GOES_ON[3:-1]}|aun|todavia)\b")
OTHERS = re.compile(r"^\W*(?:tambien|ademas|asimismo|en tanto|por otra parte|otr[oa]|mientras tanto|de igual (?:forma|manera))\b|\botr[oa] (?:hundimiento|derrumbe|desl\w+|cierre|bloqueo|socavon|tramo|punto)")

WHO = {
    "pc": r"proteccion civil|\bpc (?:chiapas|estatal|municipal)",
    "gn": r"guardia nacional|\bgn[ _]?carreteras",
    "capufe": r"\bcapufe\b|caminos y puentes federales",
    "sict": r"\bsict\b|infraestructura, comunicaciones y transportes",
    "ssp": r"secretaria de seguridad del pueblo|\bssp\b|guardia estatal|subsecretaria vial|policia estatal",
}
WHO = {who: re.compile(words) for who, words in WHO.items()}
MONTHS = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()
DAY = re.compile(rf"\b(\d{{1,2}})(?:o|º)? de ({'|'.join(MONTHS)})(?: (?:de|del) (\d{{4}}))?")
YEAR = re.compile(r"\b(?:de|en|del|desde) ((?:19|20)\d\d)\b")
WEEKDAY = re.compile(r"\b(?:el|este|pasado) (?:pasado )?(lunes|martes|miercoles|jueves|viernes|sabado|domingo)\b")
WEEKDAYS = "lunes martes miercoles jueves viernes sabado domingo".split()
NUMBERS = {word: n for n, word in enumerate("cero un dos tres cuatro cinco seis siete ocho nueve diez".split())} | {"una": 1}
DAYS_AGO = re.compile(rf"\bhace (\d{{1,2}}|{'|'.join(NUMBERS)}) dias?\b")
IN_MONTH = re.compile(rf"\b(?:en|(?:mes|principios|inicios|mediados|finales|fines) de) ({'|'.join(MONTHS)})\b")
# Many towns have the name of a day: "la comunidad 20 de Noviembre", "Tres de Marzo", "Flor de Mayo"
NAMED_AS_A_DAY = re.compile(rf"\b(?:ejido|colonia|comunidad|barrio|rancheria|poblado|localidad|calle|avenida|crucero|puente|rancho|fraccionamiento|unidad)(?: (?:de|del|la|el))* \d{{1,2}} de (?:{'|'.join(MONTHS)})\b")
# "Cerrada desde el viernes" is of now, and Friday is only when it began
SINCE = re.compile(rf"\b(?:desde|a partir de)(?: el| la| este| esta| hace)?(?: pasad[oa])? (?:{'|'.join(WEEKDAYS)}|\d{{1,2}} de (?:{'|'.join(MONTHS)})(?: (?:de|del) \d{{4}})?|ayer|anoche|antier|anteayer|(?:\w+ ){{1,3}}(?:horas?|dias?|semanas?|mes(?:es)?))(?: pasad[oa])?\b")

# Names. Here the text keeps its capitals: "Reforma" is a town and "reforma" is not.
WORD = r"(?:20 de [Nn]oviembre|[A-Z][\w'’]+)"
NAME = rf"{WORD}(?: (?:(?:de|del|la|las|el|los) ){{0,2}}{WORD})*"
DASHED = re.compile(rf"({NAME}(?:\s*-\s*{NAME})+)")
BETWEEN = re.compile(rf"\b(?:entre|une|conecta|comunica)\b(?: con)?(?: a)?(?: los?| las?)?(?: municipios?| cabeceras?| ciudad(?:es)?)?(?: de)? ({NAME}) (?:y|e|con)(?: el municipio de)? ({NAME})")
FROM_TO = re.compile(rf"\b(?:de|desde) ({NAME}) (?:a|hacia|hasta) ({NAME})")
CALLED = r"(?:conocid[oa] como|denominad[oa]|llamad[oa])"
SITE = re.compile(rf"\b(?:altura|cerca|proximidades|inmediaciones|frente|crucero|entronque|caseta(?: de cobro)?|comunidad|rancheria|ribera|ejido|poblado|localidad|colonia|puente|arroyo|vado|rancho|finca|"
                  rf"(?:punto|lugar|paraje|sitio|zona|tramo|curva|cerro|predio)(?= {CALLED}))"
                  rf"(?: (?:de|del|a|la|el|los|las|al|en|comunidad|rancheria|ribera|ejido|poblado|colonia|capilla|puente|arroyo|caseta|crucero|rancho|finca|{CALLED}))* ({NAME}|[A-Z]\w+)")
BYPASS = re.compile(r"\blibramiento\b[^.;]{0,80}\bk(?:ilometro|m)s?\b|\bk(?:ilometro|m)s?\b[^.;]{0,60}\blibramiento\b")
LABEL = re.compile(r"^(?:La|El|Los|Las|En|Carretera|Autopista|Tramo|Federal|Estatal|Libramiento|Via|Cierran?|Cierre|Total|Bloqueo|Reabren?|Liberan|Hay|Circulacion|Sobre|Punto|Dos|Tres|Por|Con|De|Del|A|Al)\s+(?=[A-Z])")
OFFICE = re.compile(rf"\bProteccion Civil(?: Municipal| Estatal)?(?: (?:y|e) \w+)? (?:de|en) ({NAME})")
HALF = re.compile(r",? (?:y|e|mientras que|en tanto que|asi como|ademas de) |; ")
JOINS = {"de", "del", "la", "las", "el", "los", "y", "e", "en", "a", "al", "por", "con", "sobre", "entre", "km"}
NUMBER = re.compile(r"\b(?:federal|estatal|carretera|mex(?:ico)?|fed|ruta)\b\D{0,12}?(\d{2,3})\b(?!\s*(?:\+|km|kilometro|metros|viviendas|personas))")
RANGE = re.compile(r"\bk(?:ilometros?|ms?)\b\.?\s*(\d{1,4}(?:\s*\+\s*\d{3})?)\s*(?:al?|-|y)\s*(?:el\s+)?(?:k(?:ilometro|m)\.?\s*)?(\d{1,4}(?:\s*\+\s*\d{3})?)(?![\d:])")
COMMON = {"capilla", "caseta", "cobro", "colonia", "comunidad", "ejido", "rancho", "rancheria", "ribera", "seccion", "primera", "segunda", "tercera",
          "barrio", "puente", "arroyo", "universidad", "zona", "norte", "sur", "poblado", "chiapas", "carretera", "tramo", "autopista", "federal"}

SNAP_M = 3000      # a town further than this from the road is not where it happened
EITHER = 1.3       # another way that takes less than this many times the usual one can also be what the text means
STRETCH_M = 45000  # between two towns further apart than this, a notice says nothing useful
WALK_MIN = 100     # how far the way between two towns is looked for
HEADING = 6        # words: a line this short above the place is about it
FIRST = 3          # sentences, with the headline: after them a short line is not a heading
QUIET = 2          # sentences without a place after which a state is not of the last one, and if the text only has one place
QUIET_ALONE = 5
VERSION = 3        # of what this file understands: with a new one, what was read of the last days is read again
STALE = 3          # days: what a text says of an older day is a memory
LOCAL_KM = 70      # every small road starts at 0, and the map does not have the posts of all: up to here a kilometre alone does not tell which one
AROUND_M = 45000   # between a kilometre and the town that is named with it
TOWARDS = .75      # a road goes to a place if it covers at least a quarter of the distance
PAST_END = 2       # kilometres after the last post that is known of a road


# How cars go by when there is a way to pass, but not a free one: a lane, by moments, in turns. Without words for it, ""
FLOWS = (("lane", re.compile(r"\bcarril\b|\bmedia calzada")), ("stop_go", re.compile(r"\bintermiten")), ("turns", re.compile(r"\balternad")),
         ("partial", re.compile(r"\bparcial|\bpaso (?:\w+ ){0,2}?(?:limitado|provisional|controlado)")))


def lower(text):
    return re.sub(r"[‐-―−]", "-", flat(text)).lower()


def capitals(text):
    """Without accents and with its capitals. A headline in capital letters gets the ones it would have."""
    text = re.sub(r"[‐-―−]|(?<=\w)\?(?=[A-Z])", "-", flat(text))
    letters = [c for c in text if c.isalpha()]
    if letters and sum(c.isupper() for c in letters) > .7 * len(letters):
        text = re.sub(r"[A-Za-z]+", lambda w: w[0].lower() if w[0].lower() in JOINS else w[0].capitalize(), text)
    return text


GLUED = re.compile(r"(?<=[a-záéíóúñ\d)])\.(?=[A-ZÁÉÍÓÚÑ][a-záéíóúñ])")  # some feeds join their paragraphs: "a pie.Al lugar acudieron"


def sentences(text):
    """The sentences of a text. The first one of each line of a list of places starts with NEXT."""
    text = re.sub(r"#(?=\w)", "", LINK.sub(" ", text)).replace("\xa0", " ").replace("\u200b", "")
    text = GLUED.sub(". ", text)
    marks = Counter(at[1] for at in ITEM.finditer(text))
    text = ITEM.sub(lambda at: "\n" + NEXT if marks[at[1]] > 1 else at[0], text)
    return [s for s in (" ".join(part.split()) for part in SENTENCE.split(text)) if len(s) > 3]


def sound(name):
    """How a name sounds: the census says Tzinteel and Civil Protection, Tzintehel."""
    name = re.sub(r"g(?=[ei])", "j", name).replace("v", "b").replace("z", "s").replace("h", "").replace("ll", "y").replace("k", "c").replace("qu", "c")
    return re.sub(r"(.)\1+", r"\1", name.replace(" ", ""))


class Map:
    """Finds on the network of roads what a text names."""

    def __init__(self, trips):
        self.trips, self.spots = trips, defaultdict(list)  # {name: [(section, metre, people, is a seat, municipality), ...]}
        self.next = defaultdict(list)  # in both directions: the network only has one lane of the wide roads
        for section in trips.sections.values():
            for a, b in (section["ends"], section["ends"][::-1]):
                self.next[a].append((b, section["cost"], section["id"]))
            for town in section["towns"]:
                self.spots[fold(town["name"])].append((section["id"], town["m"], town["people"], town["seat"], town["id"][:5]))
        self.seats, self.codes = {}, {}
        for place in reversed(seats(trips)):
            for name in filter(None, map(fold, (place["name"], *place["also"].split(",")))):
                self.seats[name], self.codes[name] = place["id"], place["town"][:5]
        for name in ("tuxtla gutierrez", "tuxtla"):
            self.codes[name] = ORIGIN
        self.main = {place["town"][:5]: fold(place["name"]) for place in reversed(seats(trips))} | {ORIGIN: "tuxtla"}
        self.road_of = {section: key for key, sections in trips.highways.items() for section in sections}
        self.roads = {}  # {road: {town or end: km}}
        for key, sections in trips.highways.items():
            found, spans = {}, [trips.roads[s].span for s in sections]
            for s in sections:
                for town in trips.sections[s]["towns"]:
                    km = trips.roads[s].km_at(town["m"])
                    found.setdefault(town["seat"] and self.main.get(town["id"][:5]) or fold(town["name"]), km)
            ends = [fold(re.sub(r"\(.*?\)|E\.C\.|T\.C\.|Ent\.", "", e)) for e in trips.highway_names[key].split(",", 1)[-1].split(" - ")]
            ends[0] = re.sub(r"^(?:autopista|carretera) ", "", ends[0])
            for name, km in ((ends[0], min(a for a, _ in spans)), (ends[-1], max(b for _, b in spans))):
                name = self.main.get(self.codes.get(name) or self.codes.get(name.split(" de ")[0]), name)
                if name:
                    found.setdefault(name, km)
            self.roads[key] = found
        self.towns = {}  # {municipality: {name: [places in the census]}}: many ranches have the same name
        reach = trips.reach
        for i, (name, key) in enumerate(zip(reach.names, reach.ids)):
            self.towns.setdefault("07" + key[:3], {}).setdefault(fold(name), []).append(i)
        self.sounds = {code: defaultdict(list) for code in self.towns}  # the same, by how they sound
        for code, names in self.towns.items():
            for name, same_name in names.items():
                self.sounds[code][sound(name)] += same_name
        words = Counter(word for name in reach.names for word in set(fold(name).split()))
        self.rare = {word: math.log(len(reach.names) / n) for word, n in words.items()}
        self.known = set(self.codes) | set(self.spots) | {name for road in self.roads.values() for name in road}

    def weight(self, word):
        """How much it means that two texts share a word: "Amparito" a lot, "Guadalupe" little."""
        return self.rare.get(word, 9.5)

    def named(self, name):
        """The name as the map has it, or None."""
        name = fold(name)
        for form in (name, name.split(" de ")[0]):
            if form in self.known:
                return self.main.get(self.codes.get(form), form)
        return None

    def touches(self, name, near=None):
        """Every point where a town touches the network: [(section, metre), ...]. A city does it many times. Of
        several towns with one name, the largest or, if they say `near`, the closest."""
        found = self.spots.get(name) or self.spots.get("tuxtla gutierrez" if name == "tuxtla" else name) or []
        if not found and name in self.seats:  # its streets are the end of its trip
            step = self.trips.by_id[self.seats[name]]["routes"][0][-1]
            section = step.lstrip("-")
            return [(section, 0 if step[0] == "-" else self.trips.sections[section]["metres"])]
        if not found:
            return []
        code = self.codes.get(name)
        if not any(f[4] == code for f in found):
            code = (min(found, key=lambda f: metres_between(self.point(f[:2]), self.point(near))) if near else max(found, key=lambda f: f[2]))[4]
        return [f[:2] for f in found if f[4] == code]

    def point(self, spot):
        return self.trips.roads[spot[0]].point_at(spot[1])

    @lru_cache(maxsize=1000)
    def between(self, a, b, toll=None):
        """The ways from a town to another: the usual one and, if there is one almost as short, the other. It is () if
        they are far apart. `toll` says if the text talks of a toll road, or of a free one."""
        time, best = self._walk(a, b, toll)
        if not best or toll and not any(self.trips.sections[s]["toll"] for s, *_ in best):
            return ()
        if toll:
            return (best,)
        if toll is None and any(self.trips.sections[s]["toll"] for s, *_ in best) and (free := self._walk(a, b, False)[1]):
            return best, free
        main = {s for s, *_ in best if not self.trips.sections[s]["minor"]} or {s for s, *_ in best}
        again, other = self._walk(a, b, toll, frozenset(main))
        return (best, other) if other and again < time * EITHER + 3 else (best,)

    def _walk(self, a, b, toll, banned=frozenset()):
        """(minutes, pieces of road) of the shortest way without some sections, or (0, ())."""
        sections = self.trips.sections
        starts = self.touches(a)
        ends = self.touches(b, starts[0]) if starts else []
        starts = self.touches(a, ends[0]) if ends else []

        def usable(section):
            return section not in banned and not (toll is False and sections[section]["toll"])

        def pace(section):
            return sections[section]["minutes"] / sections[section]["metres"]

        best, queue = (WALK_MIN, ()), []
        for section, metre in starts:
            road = sections[section]
            if metre < 200:
                queue.append((0, road["ends"][0], ()))
            if road["metres"] - metre < 200:
                queue.append((0, road["ends"][1], ()))
            if usable(section):
                queue += [(metre * pace(section), road["ends"][0], ((section, 0, metre),)),
                          ((road["metres"] - metre) * pace(section), road["ends"][1], ((section, metre, road["metres"]),))]
                for other, end in ends:
                    if other == section and end != metre:
                        best = min(best, (abs(end - metre) * pace(section), ((section, *sorted((metre, end))),)), key=lambda x: x[0])
        arrivals = defaultdict(list)
        for section, metre in ends:
            road = sections[section]
            for node, piece in ((road["ends"][0], (section, 0, metre)), (road["ends"][1], (section, metre, road["metres"]))):
                if usable(section) or piece[2] - piece[1] < 200:
                    arrivals[node].append(((piece[2] - piece[1]) * pace(section), piece))
        heapq.heapify(queue)
        seen = set()
        while queue and queue[0][0] < best[0]:
            time, node, path = heapq.heappop(queue)
            if node in seen:
                continue
            seen.add(node)
            for more, piece in arrivals.get(node, ()):
                best = min(best, (time + more, (*path, piece)), key=lambda x: x[0])
            for other, cost, section in self.next[node]:
                if other not in seen and usable(section):
                    heapq.heappush(queue, (time + cost, other, (*path, (section, 0, sections[section]["metres"]))))
        return (best[0], tuple(p for p in best[1] if p[2] > p[1])) if best[1] else (0, ())

    def on_road(self, road, low, high):
        try:
            return tuple((s, a, b) for s, a, b, _ in self.trips.cover(road, low, high))
        except UnknownPlace:
            return ()

    def past_end(self, road, km):
        """The end of a road for a kilometre a little after its last known post."""
        spans = [(self.trips.roads[s].span, s) for s in self.trips.highways[road]]
        (low, first), (high, last) = min((a, s) for (a, _), s in spans), max((b, s) for (_, b), s in spans)
        for end, section, away in ((low, first, low - km), (high, last, km - high)):
            if 0 < away <= PAST_END:
                metre = self.trips.roads[section].metres_at(end)[0]
                return ((section, metre, metre),)
        return ()

    def along(self, pieces):
        """The municipalities of the towns beside some pieces of road."""
        return {town["id"][:5] for s, *_ in pieces for town in self.trips.sections[s]["towns"]}

    def by_kilometre(self, kms, towns, federal, toll):
        """The only road with that kilometre close to the towns that the text names, when it does not say which one.

        A low kilometre is in every road, also in the small ones whose posts nobody has: it is only enough if the
        text says that the road is federal or has a toll.
        """
        if not towns or not (federal or toll or kms[0] > LOCAL_KM):
            return None
        near, found = [self.trips.by_id[self.seats[t]] for t in towns if t in self.seats], []
        for road in self.roads:
            fast = self.trips.highway_names[road].startswith("Autopista")
            if fast != bool(toll) or federal and not fast and not road.startswith("federal"):
                continue
            pieces = self.on_road(road, kms[0], kms[-1])
            if pieces and near and all(metres_between(self.point(pieces[0][:2]), (t["lon"], t["lat"])) < AROUND_M for t in near):
                found.append(road)
        return found[0] if len(found) == 1 else None

    def leads(self, spot, other, codes):
        """Whether the road of a spot goes towards another place: "tramo Xochimilco–Plan de Ayala" is not in any road
        that only passes near one of the two."""
        ends = [self.trips.reach.points[i] for code in codes for i in self.towns.get(code, {}).get(other, ())] or [self.point(t) for t in self.touches(other)]
        here = self.point(spot)
        return not ends or any(self.trips.roads[spot[0]].nearest(*end)[1] < max(SNAP_M, metres_between(here, end) * TOWARDS) for end in ends)

    def snap(self, site, codes, pieces):
        """A town of the census as a point of the road that the text names or, without one, of the closest road. It is
        None if two places with that name are next to the road: the text does not say which one."""
        found, forms = [], (site, *(a + site for a in ("la ", "el ", "las ", "los ")))
        same_name = {i for code in codes for name in forms for i in self.towns.get(code, {}).get(name, ())}
        for i in same_name or {i for code in codes for name in forms if len(site) > 5 for i in self.sounds.get(code, {}).get(sound(name), ())}:
            lon, lat = self.trips.reach.points[i]
            best = (SNAP_M, None)
            if not pieces and (point := self.trips.nearest(lon, lat)):
                best = min(best, (self.trips.roads[point[0]].nearest(lon, lat)[1], point), key=lambda b: b[0])
            for section, start, end in pieces:
                metre, away = self.trips.roads[section].nearest(lon, lat)
                if start - 500 <= metre <= end + 500:
                    best = min(best, (away, (section, min(max(metre, start), end))), key=lambda b: b[0])
            if best[1]:
                found.append(best)
        found.sort(key=lambda b: b[0])
        if any(metres_between(self.point(spot), self.point(found[0][1])) > SNAP_M for _, spot in found[1:]):
            return None
        return found[0][1] if found else None


@lru_cache(maxsize=1)
def map_of(trips):
    return Map(trips)


def length(pieces):
    return sum(b - a for _, a, b in pieces)


def _names(text, world):
    """What a sentence names: (pairs of towns, other places, single towns, whether it is a small road of its own, the
    stretches that the network does not know by their two ends)."""
    text, pairs, sites, towns, taken, own, ends = capitals(text), [], [], [], [], [], []

    def clean(name):
        """'Carretera Pichucalco' is Pichucalco, but 'La Trinitaria' is not Trinitaria."""
        while not world.named(name) and (shorter := LABEL.sub("", name)) != name:
            name = shorter
        return name

    def take(names):
        names = [clean(n.strip()) for n in names]
        known = [world.named(n) for n in names]
        if len(names) >= 2 and known[0] and known[-1] and known[0] != known[-1]:
            pairs.append((known[0], known[-1]))
        elif any(ROADISH.search(b) for b in (text[max(0, at.start() - 30):at.start()].lower(),)) or any(known):
            sites.extend(fold(n) for n, k in zip(names, known) if not k)
            ends.append((fold(names[0]), fold(names[-1])))
            own.append(len(names) == 2 and not any(known))  # "el camino Tzajalá-Mesbiljá" is not the highway that passes near
        towns.extend(k for k in known if k)

    for at in DASHED.finditer(text):
        take(re.split(r"\s*-\s*", at[1]))
        taken.append(at.span())
    for pattern in (BETWEEN, FROM_TO):
        for at in pattern.finditer(text):
            if world.named(at[1]) and world.named(at[2]):
                take(at.groups())
                taken.append(at.span())
    for at in SITE.finditer(text):
        name = clean(at[1])
        if not any(a <= at.start(1) < b for a, b in taken):
            towns.append(world.named(name)) if fold(name) in world.codes else sites.append(fold(name))
    for at in re.finditer(NAME, text):
        if not any(a <= at.start() < b for a, b in taken) and not NOT_A_TOWN.search(text[:at.start()]):
            name = clean(at[0])
            if fold(name) in world.codes:
                towns.append(world.named(name))
    return pairs, [s for s in dict.fromkeys(sites) if s not in world.codes and s.count(" ") < 5], list(dict.fromkeys(towns)), any(own), ends


def _kms(text):
    text = lower(text)
    until = RANGE.search(text)
    kms = find_kms(text)
    if until:
        kms += [km for part in until.groups() for km in find_kms("km " + part)]
    kms = sorted(set(kms))
    return kms if until or len(kms) < 2 else kms[:1] if kms[-1] - kms[0] > 5 else kms


def _road(numbers, pairs, towns, kms, toll, world):
    """The road with posts that a text talks about: by its number, by the towns on it and by its kilometres."""
    best, points, tie = None, 0, False
    for key, on in world.roads.items():
        name = world.trips.highway_names[key]
        number = re.search(r"\d{2,3}", name.split(",")[0])
        if numbers and number and number[0] not in numbers or toll is False and name.startswith("Autopista"):
            continue
        both = sum(a in on and b in on for a, b in pairs)
        score = 3 * bool(numbers and number) + 3 * min(both, 1) + min(sum(t in on for t in towns), 2) * .5
        if score and toll is not None and name.startswith("Autopista") == toll:
            score += 1
        if score < 3 and not (kms and score >= 1.5 and toll):
            continue
        if kms:
            if not (world.on_road(key, kms[0], kms[-1]) or score >= 3 and world.past_end(key, kms[0])):
                continue
            score += 2
        if score > points:
            best, points, tie = key, score, False
        elif score == points:
            tie = True
    return None if tie else best


def locate(found, world):
    """Put a claim on the network, as exactly as its words allow: a kilometre, a town on the road or a stretch."""
    kms, pairs, towns = found["kms"], [tuple(p) for p in found["pairs"]], found["towns"]
    towns = towns or ([] if pairs else found["office"])
    codes = list(dict.fromkeys(world.codes[t] for t in (*towns, *(n for p in pairs for n in p)) if t in world.codes and t != "tuxtla"))
    road, pieces, how = _road(found["numbers"], pairs, towns, kms, found["toll"], world), (), ""
    if kms and found["bypass"]:
        road = None  # a bypass counts its own kilometres
    elif kms and not road:
        road = world.by_kilometre(kms, dict.fromkeys((*towns, *(n for p in pairs for n in p))), found["federal"], found["toll"])
    if road and found["toll"] is None and not kms and world.trips.highway_names[road].startswith("Autopista"):
        road = None  # its two ends have a free road too, and the text does not say that it is the one with a toll
    stretches, either = [], []
    for a, b in pairs:
        on = world.roads.get(road, {})
        way = world.on_road(road, *sorted((on[a], on[b]))) if a in on and b in on else ()
        if not way and not (road and found["toll"]):
            ways = world.between(a, b, found["toll"])
            way = ways[0] if len(ways) == 1 else ()
            either.append(sum(ways, ())) if len(ways) == 2 else None
        way = tuple(p for p in way if p[2] > p[1])
        if way:
            stretches.append(way)
    stretch = min(stretches, key=length, default=())
    if not stretch and either:  # two roads go between those towns, and the text does not say which one
        pieces, how = min(either, key=length), "either"
    if kms and not road and stretch and not found["bypass"]:  # the road with posts that goes between those towns
        ways = {world.road_of.get(s) for s, *_ in stretch}
        road = next((r for r in ways if r and near(world.on_road(r, kms[0], kms[-1]), stretch, world, 1000)), None)
    if road and kms:
        pieces, how = world.on_road(road, kms[0], kms[-1]) or world.past_end(road, kms[0]), "km"
        far = stretch and length(stretch) <= STRETCH_M and not near(pieces, stretch, world, 8000)
        if not far and stretch and length(stretch) <= STRETCH_M:  # or it is not next to the place that it names
            spots = [spot for site in found["sites"] if (spot := world.snap(site, codes, stretch))]
            far = spots and not any(near(pieces, ((*spot, spot[1]),), world, 5000) for spot in spots)
        if far:  # the kilometre is not between the towns that the text says: one of the two is wrong
            pieces, how = stretch, "doubt"
    else:
        if stretch:
            pieces, how = stretch, "stretch" if length(stretch) <= STRETCH_M else "road"
        for site in found["sites"] if pieces or not found["own"] else ():
            spot = world.snap(site, {*codes, *world.along(pieces)}, pieces)
            other = next((b if site == a else a for a, b in found["ends"] if site in (a, b) and a != b), None)
            if spot and not pieces and other and not world.leads(spot, other, codes):
                found = {**found, "own": True}
            elif spot:
                pieces, how = ((spot[0], spot[1], spot[1]),), "site"
                break
    if not how and codes:
        how = "own" if found["own"] else "town"  # a small road that the map does not have, or only the town
    return {**found, "road": road, "pieces": [list(p) for p in pieces], "how": how, "codes": codes}


def near(a, b, world, metres):
    return bool(a) and apart(a, b, world.trips) <= metres


def samples(pieces, trips, step=1500):
    return _samples(tuple(map(tuple, pieces)), trips, step)


@lru_cache(maxsize=4000)
def _samples(pieces, trips, step):
    return [trips.roads[s].point_at(start + (end - start) * i / n) for s, start, end in pieces
            for n in [max(1, math.ceil((end - start) / step))] for i in range(n + 1)]


def apart(a, b, trips):
    """Metres between two places of the network, 0 if they share some road."""
    if any(s == t and max(x, u) <= min(y, v) for s, x, y in a for t, u, v in b):
        return 0
    return min((metres_between(p, q) for p in samples(a, trips) for q in samples(b, trips)), default=math.inf)


def _lasted(text, at):
    """Whether a closure that a sentence tells is already of the past: it lasted, and nobody says that it goes on."""
    last = at.end() - len(at[0].split()[-1])  # "la carretera estuvo bloqueada" is one match, with the verb inside
    if LASTED.search(text[:at.start()]) or LASTED.search(text[:last]) or RECALLED.search(text):
        return True
    if (GOING_ON.search(text[:at.start()]) or GOING_ON.search(text[:last])) and not AT_LAST.search(text):
        return True
    if re.search(r"\b(?:cierres?|bloqueos?|cortes?)\b", at[0]) and FINISHED.search(text[at.end():]):
        return True
    return bool(AT_ONCE.search(text[max(0, at.start() - 25):at.end()]) and HOW_LONG.search(text[at.end():]))


def _not_yet(text, at):
    """Whether it is announced: "será cerrada", "cierran mañana la carretera"."""
    if WILL.search(text[:at.start()]) or WILL.search(text[:at.end() - len(at[0].split()[-1])]):
        return not UNTIL.search(text) or bool(TOMORROW.search(text) or AT_AN_HOUR.search(text))
    clause = re.split(r"[;:,]", text[:at.start()])[-1] + re.split(r"[;:,]", text[at.start():])[0]
    return bool(TOMORROW.search(clause)) and not AT_ONCE.search(clause)


def _status(text):
    """(state of the road that a sentence declares, whether it says that it is still so, whether it tells a closure
    that is over)."""
    text = ELSEWHERE.sub(" ", text)
    if (kept := KEPT.search(text)) and not (re.search(r"ran?\b", kept[0].split()[0]) and (TOMORROW.search(text) or AT_AN_HOUR.search(text))):
        return "closed", True, False  # also if one lane is already clean
    for at in RELEASED.finditer(text):
        if not NOT_YET.search(text[:at.start()]):
            return ("one_lane" if PARTLY.match(text[at.end():]) else "open"), False, False
    rest = SOLVED.sub(" ", text)
    if rest != text and not STILL.search(rest) and not ONE_LANE.search(rest):
        return "open", False, False
    over = False
    states = STATUS if not re.search(r"\bvolvi(?:o|eron) a (?:cerrar|bloquear|interrumpir)", text) else STATUS[::-1]
    for status, pattern in states:
        for at in pattern.finditer(text):
            before = re.split(r"[;:]", text[:at.start()])[-1]
            if status == "open" and NOT_YET.search(before) or MAYBE.search(before) or TIGHT.search(before) or NOT_THIS.search(before) or status == "closed" and (DENIED.search(before) or AVOIDED.search(before) or UNDONE.search(before)) or LATER.match(text[at.end():]):
                continue
            if status != "open" and not re.search(r"\bvolvi", at[0]) and _lasted(text, at):
                over = True
            elif not _not_yet(text, at):
                return status, bool(STILL.search(text)), False
    return None, False, over


def _day(text, today):
    """The day that a sentence is about, or None if it does not say it. False: another year or long ago."""
    text = NAMED_AS_A_DAY.sub(" ", text)
    if not LASTED.search(text + " "):
        text = SINCE.sub(" ", text)
    if LONG_AGO.search(text) or any(int(y) != today.year for y in YEAR.findall(text)):
        return False
    for day, month, year in DAY.findall(text):
        try:
            said = date(int(year or today.year), MONTHS.index(month) + 1, int(day))
        except ValueError:
            continue
        if not year and said > today + timedelta(days=180):  # in January, "28 de diciembre" is of last year
            said = said.replace(year=said.year - 1)
        return said
    if (month := IN_MONTH.search(text)) and MONTHS.index(month[1]) + 1 not in {today.month, (today - timedelta(days=STALE)).month, (today + timedelta(days=1)).month}:
        return False
    if at := DAYS_AGO.search(text):
        return today - timedelta(days=NUMBERS.get(at[1]) or int(at[1]))
    if re.search(r"\b(?:antier|anteayer)\b", text):
        return today - timedelta(days=2)
    if re.search(r"\b(?:ayer|anoche)\b", text):
        return today - timedelta(days=1)
    if (at := WEEKDAY.search(text)) and "proxim" not in text[max(0, at.start() - 8):at.end()]:
        return today - timedelta(days=(today.weekday() - WEEKDAYS.index(at[1])) % 7)
    return None


def _facts(sentence, today, world):
    """What one sentence says, still without a place on the map. None if it is not about a road now."""
    text = lower(sentence.removeprefix(NEXT))
    day = _day(text, today)
    if day is False or day and not -1 <= (today - day).days <= STALE:
        return None
    status, still, over = _status(text)
    if day and day > today and not still:
        status = None  # announced for tomorrow
    causes = [cause for cause, words in CAUSES.items() if any(not DREADED.search(text[:at.start()]) for at in words.finditer(text))]
    if "protest" in causes and NATURAL & set(causes) and not ANGRY.search(text):
        causes.remove("protest")
    working = bool(WORKING.search(text)) and status != "open"
    if not status and not over and HAZARD.search(text) and not FEARED.search(text) and not HARMLESS.search(text) and (NOW.search(text) or HAZARD.search(CLEANED.sub(" ", text))):
        status = "caution"
    pairs, sites, towns, own, ends = _names(sentence, world)
    numbers = NUMBER.findall(text)
    toll = True if re.search(r"\bautopista|\bcuota\b", text) else False if re.search(r"\bfederal|\blibre\b", text) else None
    return {"status": status, "still": still or bool(working and STILL.search(text)), "over": over, "firm": bool(status and PRESENT.search(text)), "causes": causes, "numbers": numbers, "kms": _kms(sentence), "pairs": [list(p) for p in pairs],
            "sites": sites, "towns": towns, "toll": toll, "day": day.isoformat() if day else None,
            "who": [who for who, words in WHO.items() if words.search(text)], "road_words": bool(ROADISH.search(text)),
            "another": bool(OTHERS.search(text)), "text": sentence.removeprefix(NEXT), "working": working, "own": own or bool(RURAL.search(text)), "ends": ends, "next": sentence.startswith(NEXT),
            "federal": bool(re.search(r"\bfederal\b", text)), "bypass": bool(BYPASS.search(text)),
            "office": [t for at in OFFICE.finditer(capitals(sentence)) if (t := world.named(at[1])) in world.codes]}


def _coming(text, today):
    """The day to come that some words name, or None."""
    if re.search(r"\bmanana\b", re.sub(r"\b(?:la|esta|por la) manana\b", " ", text)):
        return today + timedelta(days=1)
    if at := DAY.search(text):
        try:
            day = date(int(at[3] or today.year), MONTHS.index(at[2]) + 1, int(at[1]))
        except ValueError:
            return None
        day = day.replace(year=day.year + 1) if not at[3] and (today - day).days > 180 else day
        return day if 0 < (day - today).days < 60 else None
    if at := re.search(rf"\b(?:el|este|proximo) (?:proximo )?({'|'.join(WEEKDAYS)})\b", text):
        return today + timedelta(days=(WEEKDAYS.index(at[1]) - today.weekday()) % 7 or 7)
    return None


def notes(text, at):
    """What else is said for whoever goes there: [{"kind": "foot"}, {"kind": "later", "day": "2026-12-26"}, ...]"""
    text, found = lower(text), []
    for kind, words in NOTES.items():
        for said in words.finditer(text):
            if kind == "out" and (NOT_YET.search(text[:said.start()]) or re.search(r"\b(?:no|falta|sin)\b", said[0])):
                continue
            if kind == "foot" and ONLY.search(said[0]) or kind == "falling" and NOT_FEARED.search(text[:said.start()]):
                continue
            if kind == "opens":  # the day that somebody gives, only if it is still to come
                day = OPENING.search(said[0]) and _coming(said[0], local(at).date())
                if day:
                    found.append({"kind": kind, "day": day.isoformat()})
                    break
                continue
            if kind != "later":
                found.append({"kind": kind, **({"weather": True} if kind == "light" and re.search(r"clima|meteorolog|lluvia|tiempo", text[said.start():].split(".")[0]) else {})})
                break
            whole = text[max(text.rfind(".", 0, said.start()), text.rfind(";", 0, said.start())) + 1:said.end()]
            if not re.search(rf"{CLEAR}|\b(?:retirar|liberar|liberacion|maniobras|labores|trabajos|maquinaria)\b", whole):
                continue
            next_day = re.search(r"dia siguiente|(?<!la )\bmanana\b", said[0]) or not said[0].endswith("hoy") and local(at).hour >= 12
            found.append({"kind": kind, "day": (local(at).date() + timedelta(days=bool(next_day))).isoformat()})
            break
    return found


def spelled(site, text):
    """A place as the text writes it, with its accents and capitals: 'rancho san jose' -> 'Rancho San José'"""
    text = unicodedata.normalize("NFC", text)
    plain = lower(text)
    at = re.search(r"\W+".join(map(re.escape, site.split())), plain) if len(plain) == len(text) else None
    name = " ".join(text[at.start():at.end()].split()) if at else site
    first = re.search(r"\b(?:La|El|Los|Las) +$", text[:at.start()]) if at else None  # "a la altura de La Ventana": it is part of the name
    return (first[0].strip() + " " if first else "") + " ".join(w if w in JOINS else w[:1].upper() + w[1:] for w in (name.lower() if name.isupper() else name).split())


def _halves(sentence, today, world):
    """The facts of a sentence, or of each half if it tells two: 'a slide closes one road and a sinkhole, another'."""
    joined = [at.span() for at in BETWEEN.finditer(capitals(sentence))]
    for at in HALF.finditer(sentence):
        if any(a < at.start() < b for a, b in joined):  # "entre Tecpatán y Mezcalapa" is one place
            continue
        parts = [_facts(part, today, world) for part in (sentence[:at.start()], sentence[at.end():])]
        if all(p and (p["status"] or p["causes"]) and p["road_words"] and (_placed(p) or p["towns"]) for p in parts):
            towns = [{*p["towns"], *(n for pair in p["pairs"] for n in pair)} for p in parts]
            if all(towns) and not towns[0] & towns[1]:
                return parts[:1] + _halves(sentence[at.end():], today, world)
    return [_facts(sentence, today, world)]


def words_of(sites):
    return {w for s in sites for w in s.split() if len(w) > 3 and w not in COMMON}


def _placed(facts):
    return bool(facts["kms"] or facts["pairs"] or facts["sites"])


def _same_spot(a, b, world):
    """Whether two sentences of one text talk about the same place."""
    if a["kms"] and b["kms"]:
        return a["kms"][0] - 1 <= b["kms"][-1] and b["kms"][0] - 1 <= a["kms"][-1]
    sites = words_of(a["sites"]), words_of(b["sites"])
    if all(sites):
        return bool(sites[0] & sites[1])
    pairs = [{frozenset(p) for p in x["pairs"]} for x in (a, b)]
    if all(pairs):
        if pairs[0] & pairs[1]:
            return not b["another"] and not ((a["kms"] or sites[0]) and (b["kms"] or sites[1]))
        return False
    if b["another"]:
        return False
    if any(pairs) and any(sites) and not (pairs[0] and sites[0] or pairs[1] and sites[1]):
        return False  # one says a stretch and the other a town: nothing tells that they are the same
    towns = [set(x["towns"]) | {town for pair in x["pairs"] for on in world.roads.values() if pair[0] in on and pair[1] in on for town in on}
             for x in (a, b)]
    return not all(towns) or bool(towns[0] & towns[1])


def _join(claim, facts):
    if facts["status"]:
        now, new = claim["status"], facts["status"]
        if now in (None, "caution") or facts["still"] and new != "caution" or new in ("open", "one_lane") and not claim["still"]:
            claim["status"], claim["still"] = new, facts["still"]
        claim["firm"] = claim["firm"] or facts["firm"]
    for key in ("causes", "numbers", "kms", "pairs", "sites", "towns", "who", "office", "ends"):
        claim[key] = claim[key] + [x for x in facts[key] if x not in claim[key]]
    claim["kms"].sort()
    claim["working"] = claim["status"] != "open" and (facts["working"] or claim["working"])
    for key in ("federal", "bypass", "own"):
        claim[key] = claim[key] or facts[key]
    claim["toll"] = facts["toll"] if claim["toll"] is None else claim["toll"]
    claim["day"] = claim["day"] or facts["day"]
    claim["text"] += " " + facts["text"]


def _about(told, claim, claims, world):
    """Whether a sentence that tells a closure as finished talks about a claim of the same text."""
    towns = [{*x["towns"], *(n for pair in x["pairs"] for n in pair)} for x in (told, claim)]
    if not told["kms"] and not towns[0]:
        return claim is next(c for c in claims if c["status"])
    return _same_spot(told, claim, world) or bool(towns[0] & towns[1]) and not (told["kms"] and claim["kms"])


def how_it_was(claim, at):
    """The moment of which a claim speaks: a text of today can tell only how the road was yesterday."""
    day = claim.get("as_of")
    return min(at, local(at).replace(hour=23, minute=59, second=0, microsecond=0).timestamp() - (local(at).date() - date.fromisoformat(day)).days * 86400) if day else at


def read(title, body, at, trips):
    """The claims of a text published at `at`: [{status, causes, kms, pieces, how, who, day, text...}, ...]."""
    world, today = map_of(trips), local(at).date()
    claims, last, quiet, heading, line, over = [], None, 0, None, 0, []
    for facts in (f for s in [title or ""] + sentences(body) for f in _halves(s, today, world)):
        line += bool(not facts or facts["text"])
        if not facts:
            last = None
            continue
        if facts["over"]:
            over.append(facts)
        if facts["next"]:
            last = None  # another place of a list: what it says is not of the one before
        if line <= FIRST and not claims and facts["status"] in ("closed", "one_lane", "open") and not _placed(facts) and not facts["towns"] and len(facts["text"].split()) <= HEADING:
            heading = facts["status"]  # "CIERRE TOTAL", and the place in the next line
        if _placed(facts) and (facts["road_words"] or facts["pairs"]):
            twin = next((c for c in reversed(claims) if _same_spot(c, facts, world)), None)
            if twin:
                _join(twin, facts)
                last = twin
            else:  # it may only be the place, and what happened there comes next: without a state it is left out at the end
                last = facts
                claims.append(last)
            quiet = 0
        elif last and quiet < (QUIET if len(claims) > 1 else QUIET_ALONE) and facts["status"] and (facts["road_words"] or facts["still"] and SHUT.search(lower(facts["text"]))) and not facts["another"] and (
                not facts["towns"] or set(facts["towns"]) & {*last["towns"], *(n for p in last["pairs"] for n in p)}):
            _join(last, facts)
            quiet += 1
        elif facts["status"] and facts["road_words"] and facts["towns"]:
            last, quiet = facts, 0
            claims.append(last)
        else:
            if last and facts["working"] and not facts["towns"] and quiet < QUIET and last["status"] != "open":
                last["working"] = True  # "Continúan los trabajos de limpieza"
            quiet += 1
    everyone = [who for who, words in WHO.items() if words.search(lower(f"{title}. {body}"))]
    found = []
    if heading and claims and (not claims[0]["status"] or heading == "open" and len(claims) == 1 and claims[0]["status"] != "one_lane"):
        claims[0].update(status=heading, working=claims[0]["working"] and heading != "open")
    whole = f"{title or ''}. {body}"
    natural = [] if ANGRY.search(lower(whole)) else [cause for cause in CAUSES if cause in NATURAL and CAUSES[cause].search(lower(whole))]
    several = sum(bool(c["status"]) for c in claims) > 1
    for claim in claims:
        claim["notes"] = notes(claim["text"] if several else whole, at) if claim["status"] != "open" else []
        if any(note["kind"] == "later" for note in claim["notes"]):
            claim["working"] = False  # the machines are there and wait for the light
        if natural and "protest" in claim["causes"]:  # "el bloqueo de la carretera ocurrió..." and it was a rock
            claim["causes"] = [c for c in claim["causes"] if c != "protest"] or natural[:1]
        plain = lower(claim["text"] if several else whole)
        if "crash" in claim["causes"] and "fire" in claim["causes"] and not re.search(CAUSES["crash"].pattern.replace("|siniestr", ""), plain):
            claim["causes"].remove("crash")  # "el siniestro" was the fire
        claim["kinds"] = causing.kinds_of(plain, claim["causes"])
        claim["flow"] = next((flow for flow, words in FLOWS if words.search(lower(claim["text"]))), "") if claim["status"] == "one_lane" else ""
        near = next((s for s in claim["sites"] if not any(s in ends for ends in claim["ends"])), None)  # not the end of a road
        claim["near"] = spelled(near, claim["text"]) if near else ""
        if not claim["status"] and claim["working"] and (claim["still"] or claim["causes"]):
            claim["status"] = "caution"  # it says that they work there, and not how the road is
        if not claim["status"] and "fire" in claim["causes"] and any(note["kind"] == "out" for note in claim["notes"]):
            claim["status"] = "caution"  # the fire is out: whoever has its notice wants to know it
        if not claim["status"] or claim["status"] in ("closed", "caution") and not claim["firm"] and any(_about(told, claim, claims, world) for told in over):
            continue  # the text tells it as something that is over
        claim = locate(claim, world)
        if claim["how"]:
            found.append({k: claim[k] for k in ("status", "causes", "road", "kms", "sites", "codes", "pieces", "how", "day", "text", "working", "notes", "near", "kinds", "flow")} |
                         {"who": claim["who"] or everyone, "as_of": claim["day"] if not claim["firm"] and claim["day"] and claim["day"] < today.isoformat() else None})
    return found
