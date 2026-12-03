import re
from functools import cache

from actas import municipality, names as person_names
from actas.money import FIRST_NAMES, legal_form, strip_accents
from actas.web.privacy import redact

PARTICULAR = "un particular"
PARTICLES = {"DE", "DEL", "LA", "LAS", "LOS", "Y"}
COMPANY_NIF = re.compile(r"[A-HJNPQRSUVW]\d{7}[0-9A-J]")
_TOKEN = re.compile(r"\w+")


def normalize_nif(nif: str | None) -> str:
    return re.sub(r"[\s./-]", "", nif or "").upper()


def is_company_nif(nif: str | None) -> bool:
    return bool(COMPANY_NIF.fullmatch(normalize_nif(nif)))


def is_person(nif: str | None) -> bool:
    """Anything that is not a Spanish company NIF (a DNI, a NIE, a foreign or odd number, none) is a private person."""
    return not is_company_nif(nif)


_UP = "A-ZÁÉÍÓÚÑÜÀÈÌÒÙÂÊÎÔÛÄËÏÖÇ"
_LOW = "a-záéíóúñüçàèìòùâêîôûäëïö"
_TITLE_WORD = re.compile(rf"[{_UP}][{_LOW}]+(?:-[{_UP}][{_LOW}]+)?(?![{_UP}{_LOW}])")
_UPPER_WORD = re.compile(rf"[{_UP}]{{2,}}(?![{_UP}{_LOW}])")
_LOWER_WORD = re.compile(rf"[{_LOW}]{{3,}}(?![{_UP}{_LOW}])")
_INITIAL = re.compile(r"(?:M\.?ª|M\.?º|M\.|Fco\.)(?=[ \t])")
_GAP = re.compile(r"[ \t]+")
_NAME_PARTICLES = {"de", "del", "la", "las", "los"}
_HONORIFIC = re.compile(r"(?<![\w.])(?:D\.ª|Dª|D\.|Dña\.?|Doña|DOÑA|Don|DON|Sr\.|Sra\.)[ \t]+")
# The same meaning in every shape the Plataforma's titles use: the person who sued, claimed or died.
_CONTEXT = re.compile(r"(?:\binterpuest[oa]s?[ \t]+por|\ba[ \t]+instancias?[ \t]+de|\binstad[oa]s?[ \t]+por|"
                      r"\bpromovid[oa]s?[ \t]+por|\breclamaci[oó]n[ \t]+de|\bdemanda[ \t]+de|\brecurso[ \t]+de|"
                      r"\bfallecimiento(?:[ \t]+de)?|\bfuneral(?:[ \t]+de)?|\bbaja[ \t]+laboral(?:[ \t]+de)?|"
                      r"(?P<case>(?<![\w.])(?:P\.[ \t]?[AO]\.|DSP|D\.F\.|Sentencia)[ \t]*\d+/\d+))[ \t.,:(-]*", re.I)
_NOT_NAMES = {"apelacion", "casacion", "reposicion", "alzada", "suplicacion", "amparo", "revision", "queja"}
_COMPANY_WORDS = {"sindicato", "asociacion", "comunidad", "ayuntamiento", "consejeria", "ministerio", "federacion",
                  "fundacion", "club", "cooperativa", "colegio", "junta", "confederacion", "mancomunidad", "sociedad",
                  "construcciones", "empresa", "grupo", "partido", "parroquia", "cofradia", "hermandad", "union",
                  "comunidades", "agrupacion", "entidad", "servicios", "hermanos", "hijos"}
# The legal form may come after more words of the name: «Energía Renovable Región de Murcia, S.A.».
_LEGAL_TAIL = re.compile(r"[\w \t]*?,?[ \t]*(?<![\w.])(?:S\.?[ \t]?L\.?[ \t]?[UPL]?\.?|S\.?[ \t]?A\.?[ \t]?U?\.?|S\.?[ \t]?Coop\.?|"
                         r"C\.?[ \t]?B\.?|S\.?[ \t]?C\.?|S\.?A\.?T\.?|A\.?I\.?E\.?|UTE)(?![A-Za-z])", re.I)


def _name_run(text: str, pos: int, loose: bool = False) -> tuple[int, list[str]] | None:
    """End and words of the person's name that starts at ``pos``: given names, then at most two surnames.

    ``loose`` (after an honorific) also takes a lower-case surname followed by another one: «D. Antonio llorens Botella».
    """
    words, end, upper, surnames, given_next = [], pos, False, 0, True
    while True:
        at = end
        if words:
            if not (gap := _GAP.match(text, end)):
                break
            at = gap.end()
        glue = []
        while words and (p := re.compile(r"(?:de|del|la|las|los)(?=[ \t])", re.I).match(text, at)):
            glue.append(p.group(0))
            at = _GAP.match(text, p.end()).end()
        if not glue and surnames == 0 and (m := _INITIAL.match(text, at)):
            words.append(m.group(0))
            end, given_next = m.end(), True
            continue
        word = None
        if (m := _UPPER_WORD.match(text, at)) and (upper or (not words and strip_accents(m.group(0)) in FIRST_NAMES)):
            word, upper = m, True
        elif not upper and (m := _TITLE_WORD.match(text, at)):
            word = m
        elif (loose and words and not upper and not glue and surnames == 0 and (m := _LOWER_WORD.match(text, at))
              and m.group(0) not in _NAME_PARTICLES and (gap := _GAP.match(text, m.end()))
              and _TITLE_WORD.match(text, gap.end())):
            word = m
        if word is None:
            break
        if not (given_next or (surnames == 0 and not glue and strip_accents(word.group(0)).upper() in FIRST_NAMES)):
            if surnames == 2:
                break
            surnames += 1
        words += glue + [word.group(0)]
        end, given_next = word.end(), False
    return (end, words) if words else None


def _named(words: list[str]) -> list[str]:
    return [w for w in words if w.lower() not in _NAME_PARTICLES]


def _has_first_name(words: list[str]) -> bool:
    return any(strip_accents(w).upper() in FIRST_NAMES for w in words)


def _company(text: str, start: int, end: int, words: list[str]) -> bool:
    return (any(person_names.normalize(w) in _COMPANY_WORDS for w in words) or bool(legal_form(text[start:end]))
            or bool(_LEGAL_TAIL.match(text, end)))


def _phrase_spans(text: str, reviewed: dict[str, str] | None) -> list[tuple[int, int]]:
    norm = person_names.normalize(text)
    spans = []
    for phrase in reviewed or {}:
        body = r"\s+".join(re.escape(person_names.normalize(w)) for w in phrase.split())
        # Letters, not \b: «Tenorio30-10-21» still holds «Don Juan Tenorio».
        spans += [m.span() for m in re.finditer(rf"(?<![^\W\d_]){body}(?![^\W\d_])", norm)]
    return spans


def _inside(start: int, end: int, allowed: list[tuple[int, int]]) -> bool:
    return any(a <= start and end <= b for a, b in allowed)


# Beyond money.FIRST_NAMES, with short forms («Inma», «Juanjo», «Nacho»); not names that are mostly common words or
# places («Paloma», «Belén», «Victoria», «Gil»).
GIVEN_NAMES = FIRST_NAMES | set("""
VANESA VANESSA NEREA ENGRACIA JOSEFINA ENCARNA INES NOEMI MARI MARIBEL MARISA MARISOL MAITE JUANA LUISA LOLA
LOURDES MONICA OLGA SANDRA SOFIA VIRGINIA ADELA AMELIA ARACELI AURORA BEGONA CARLA CAROLINA CECILIA CELIA CONSUELO
DIANA ELISA ELVIRA EMILIA ESTEFANIA EUGENIA FATIMA FELISA GEMA GEMMA GRACIA GUADALUPE HERMINIA JACINTA JESSICA
JENNIFER JUDITH LETICIA LEONOR MAGDALENA MARGARITA MATILDE MIRIAN NIEVES PETRA PURIFICACION RAMONA REBECA ROSALIA
ROSANA RUTH SAGRARIO TAMARA TATIANA VALERIA YAIZA ANABEL ANGELES ASUNCION CONCHI PEPA PURI LOLI AINHOA AITANA
HECTOR RODRIGO LUCAS MATEO SAMUEL AITOR IKER ASIER JOEL ERIC MARC PAU FERMIN BENITO TEODORO LEANDRO EZEQUIEL
BASILIO LORENZO FULGENCIO BIENVENIDO ABEL ALFREDO ANSELMO AURELIO BERNARDO CAMILO CLEMENTE ELIAS ELOY EUGENIO
FEDERICO FABIAN FAUSTINO FELIPE GERARDO GUSTAVO HILARIO ISAAC JACINTO JERONIMO LEONARDO LEOPOLDO LAZARO MARCELINO
MATIAS MAXIMO MOISES OCTAVIO PATRICIO ROGELIO ROMAN SALVIO SIMON VALENTIN XAVIER ADOLFO AVELINO BALTASAR BENJAMIN
CARMELO DAMIAN DIONISIO ERNESTO EVARISTO FIDEL FLORENCIO HIPOLITO MACARIO MARCIAL NAZARIO PACO PEPE RAMIRO
SEVERINO VENANCIO WENCESLAO AARON ALEX OMAR GERARD ENCARNITA JEREMY RICHARD JOHN MICHAEL PETER PAUL MOHAMED AHMED YOUSSEF
INMA JUANJO JUANMA JUANFRA JUANLU JOSEMA JOSELE JOSELU PEPE PEPITO PACO PAQUI PAQUITA FRAN CURRO NACHO JAVI CHEMA
TXEMA QUIQUE KIKE RAFA LOLI CHARO TONI TONO MANOLO MANOLI MANU MAITE MAYTE MARIBEL MARILO MARILUZ
MARIJOSE MARIPAZ MARICARMEN MARIAJO MARISA MARISOL ISA ENCARNI CONCHA CONCHITA CHELO CHUS CHUCHI SUSI ROSI
ROSARITO PURI ANGELITA LOLITA PEPI PILI PEPA CUCA NIEVES MATI LUCHI NINES MERCHE MAGDA MARGA TERE TERESITA
VERO SONI PATRI PAU NURI NANDO FERNAN ALFON ALEX ALEXIS ADRI DANI EDU GUILLE ISMA JULI LUISMI MIGUELO NICO PABLITO
RAMONCHU SANTI SEBAS TOMI CHIMO XIMO QUIM JOSEP XAVI JORDI PERE LLUIS ENRIC MIQUEL ORIOL ARNAU
SHEILA ZACARIAS MAXIMILIANO ASCENSIO MARCO CANDIDO CONRADO RODOLFO GILBERTO LEOCADIO EMETERIO FRUCTUOSO SENEN
HONORATO MELCHOR CAYETANO GASPAR ISIDRO ABDON ANTIMO BERNARDINO CLAUDIO FABIO MARCELO RENE STEFAN EDISON
FRANKLIN JAMES JONATHAN ISRAEL ALEXANDER CESAR LUCIANO JULIO MARIANA MARTINA ADELIA AINA AINOA AROA ARIADNA AMALIA
APOLONIA BIANCA CARLOTA CLARA CYNTHIA ELIA ESPE GABRIELA HORTENSIA LYDIA MARIONA PAOLA PASCUALA PENELOPE
PIEDAD SALVADORA SEVERINA SHEREZADE VICENTA YAJAIRA YVETTE LOUISE NAZARET TRINIDAD ESPERANZA MILAGROS SOLEDAD
JOAQUINA JACINTO EULALIA EUSEBIO EUSEBIA ROSENDO ROSAURA ARSENIO ANACLETO GENOVEVA LEONCIO FILOMENA GERTRUDIS
CASIMIRO TEODORA ELADIO ELADIA OTILIA ELOISA ESTELA ROMUALDO SATURNINO DESIDERIO EPIFANIO EVELIO PRUDENCIO AMADOR
INOCENCIO FAUSTINA FERMINA HERMINIO TIBURCIO CRISPIN CIRIACO CELESTINO CELSO DIMAS ELISEO ERNESTINA FROILAN GENARO
GERVASIO HERIBERTO HONORIO ISIDORO JOVITA LIBORIO LUCIO MODESTO NARCISO OLEGARIO PANCRACIO PLACIDO REMEDIOS SALUSTIANO
SECUNDINO SIXTO SOFIA TELESFORO VALERIANO VIRGILIO ZOILO AGAPITO ANASTASIO ANDREU ANSELMA ARACELI BALBINA
BRAULIO CANDIDA CEFERINO CIPRIANO CRESCENCIO DONATO EDELMIRO ENEDINA EUFEMIA EVANGELINA FACUNDO FELICIANO
GUMERSINDO HIGINIO IRIS JENARO LAUREANO LEONOR LUCIANA MACARENA MARCELINA NOEMI OBDULIA PRIMITIVO REGINA ROSENDA
SALOME TRANQUILINO URSULA VALENTINA WALDO ZENON EDGAR KEVIN BRYAN ERIK HUGO IKER UNAI GORKA INAKI XABIER ANDONI
PAZ NAIARA AMAIA IRATXE ITZIAR MAIALEN LEIRE GARAZI ZURINE ANDER JON MIKEL ASIER ENEKO KOLDO
""".split())
# Initials and short forms the Plataforma writes for a given name.
_GIVEN_SHORT = {"Mª", "M.ª", "Mº", "M.º", "MA.", "FCO.", "FEO.", "FDO.", "J.", "M."}
# «J.J. Gómez», «M.A. Ruiz», «JJ Benítez»: two initials stand for two given names.
_GIVEN_ABBREV = re.compile(r"(?:(?:[JM]\.[ \t]?[A-Z]|F\.[ \t]?J)\.|(?:JJ|JM|JL|JA|JC|JR|MJ|FJ)(?![\w.])|M\.?ª|M\.?º|Ma\.|Fco\.|Feo\.|"
                           r"Fdo\.|J\.|M\.)(?=[ \t])")
# «María del Mar», «María de los Ángeles»: a given name only right after another one.
_COMPOUND = re.compile(r"(?:del|de[ \t]+la|de[ \t]+los|de[ \t]+las)[ \t]+(?:Mar|Carmen|Pilar|Rosario|[ÁA]ngeles|"
                       r"Dolores|Cruz|Mercedes|Remedios|Luz|Consuelo|Asunci[oó]n|Roc[ií]o|Socorro|Valle|Camino|"
                       r"Gracia|Paz|Nieves|Fuensanta|Salud|Soledad|Esperanza|Concepci[oó]n|Milagros|Amparo|"
                       r"Encarnaci[oó]n)(?![\w])", re.I)
_INITIAL_ONLY = re.compile(r"[JM]\.")
# «Ascensio L.»: an initial after a given name stands for a surname.
_SURNAME_INITIAL = re.compile(rf"[{_UP}]\.(?![\w.])")
# «Ferretería Tomás Marzo», «Domingo de Resurrección», «Mercedes Benz», «Peter Pan»: not the surname of a person.
_NOT_SURNAMES = {"enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "setiembre",
                 "octubre", "noviembre", "diciembre", "resurreccion", "ramos", "benz", "popular", "pan", "compostela",
                 "programa", "albaran", "factura", "presupuesto", "proyecto", "concierto", "fiestas", "feria",
                 "ferreteria", "carpinteria", "panaderia", "cerrajeria", "fontaneria", "electricidad", "talleres",
                 "taller", "bar", "cafeteria", "restaurante", "academia", "estudio", "tienda", "almacen", "muebles",
                 "violinista", "pianista", "guitarrista", "cantante", "muestra", "examen", "exposicion", "taller"}
_START = re.compile(r"(?<![\w.'ªº/])(?=\w)")
_COMMON_WORDS = {"julio", "tomas", "rosa", "pilar", "dolores", "mercedes", "remedios", "angel", "angeles", "alba",
                 "amparo", "concepcion", "asuncion", "encarnacion", "rocio", "consuelo", "nieves", "gracia", "salvador",
                 "domingo", "pascual", "blas", "marina", "rosario", "aurora", "clemente", "fidel", "maximo", "justo",
                 "general", "patricio", "sagrario", "purificacion", "soledad", "milagros", "inmaculada", "ascension",
                 "paz", "concha", "isa", "marco", "clara", "estrella", "esperanza", "piedad", "trinidad", "felicidad",
                 "urbano", "modesto", "regina", "iris", "pau", "cris", "mati", "eli", "nina", "lucio", "celso",
                 "placido", "mar", "luz", "sol", "reyes", "socorro", "blanca", "paloma", "belen", "victoria"}
# Given names that are mostly common words or places («Mar Nuestro», «Reyes Magos»): a name only before a surname.
_CONDITIONAL_GIVEN = {"MAR", "LUZ", "SOL", "REYES", "SOCORRO", "BLANCA", "PALOMA", "BELEN", "VICTORIA"}
_PARTICLE = re.compile(r"(?:de|del|la|las|los)(?=[ \t])", re.I)
# A street, a building, a prize or a saint named after someone: only the words written right after it.
_ATTACHED = re.compile(r"(?<![\w.])(?:(?:calles?|avenida|plaza|paseo|camino|carretera|traves[ií]a|colegio|CEIP|IES|"
                       r"instituto|escuela|centro|complejo|pabell[oó]n|polideportivo|museo|teatro|auditorio|parque|"
                       r"jard[ií]n|residencia|biblioteca|sala|premios?|certamen|festival|trofeo|memorial|san|santa|"
                       r"santo|sant[ií]sim[oa]|virgen|señora|beato|beata|infante|infanta|doctor|general|alf[eé]rez|"
                       r"sindicato|asociaci[oó]n|fundaci[oó]n|club|cofrad[ií]a|hermandad|peña|federaci[oó]n|"
                       r"agrupaci[oó]n|arcipreste|cl|avda|pza|pz|ctra|cp|dr|sta|sto)(?![\w])\.?|"
                       r"c/|p[ºo]\.|av\.|C\.P\.|pol\.)", re.I)
# A company named after its founder: «Lorenzo Valdés e Hijos».
_COMPANY_TAIL = re.compile(r"[ \t]+(?:(?:e|y)[ \t]+(?:hij[oa]s?|hermanos|c[ií]a\.?)|hermanos)(?![\w])", re.I)
_NAME_TITLES = person_names.POSTS | {
    "pintor", "pintora", "doctor", "doctora", "dr", "dra", "historiador", "medico", "tallista", "infante", "infanta",
    "arcipreste", "tenista", "municipal", "pedaneo", "pedanea", "maestro", "maestra", "musico", "poeta", "escultor",
    "escritor", "escritora", "padre", "sacerdote", "general", "cronista", "profesor", "profesora", "cardenal", "obispo",
    "papa", "rey", "reina", "principe", "princesa", "capitan", "coronel", "compositor", "fray", "sor", "hermano",
    "hermana", "polideportivo", "deportivo", "cultural", "auditorio", "nuestra", "señora", "san", "santa"}
_HONORIFIC_WORDS = {"D.", "Dª", "D.ª", "Dña.", "Doña", "Don", "Sto.", "Sta.", "S.", "Dr.", "Dra."}
_CHUNK_WORD = re.compile(rf"(?:[{_UP}][\w'ªº]*(?:-[{_UP}][\w]*)?\.?|[IVXLC]+)(?![\w])")
_LEGAL_FORM = (r"(?i:S\.?[ \t]?L\.?[ \t]?[UPL]?\.?|S\.?[ \t]?A\.?[ \t]?U?\.?|S\.?[ \t]?Coop\.?|C\.?[ \t]?B\.?|S\.?[ \t]?C\.?|"
               r"S\.?A\.?T\.?|A\.?I\.?E\.?|UTE)(?![A-Za-z])")
# A legal form right after the name, or after a few more words of it: «José López Hermanos, S.L.».
_LEGAL_NEAR = re.compile(rf"(?:[ \t]+(?:[{_UP}][\w'-]*|de|del|y|&)){{0,3}},?[ \t]*(?<![\w.]){_LEGAL_FORM}")
_PEOPLE = re.compile(r"(?:\bdemandantes?|\b(?:interp\.|interpuest[oa]s?|instad[oa]s?|promovid[oa]s?)[ \t]+por|"
                     r"\ba[ \t]+instancias?[ \t]+de|(?P<case>(?<![\w.])(?:P\.?[ \t]?[AOS]\.|DSP|D\.F\.|Sentencia|Recurso|"
                     r"Diligencias(?:[ \t]+Previas)?)[ \t]*(?:n[º°]\.?[ \t]*)?\d+/\d+))[ \t.,:]*", re.I)
_SEPARATOR = re.compile(r"[ \t]*[,;][ \t]*|[ \t]+y[ \t]+", re.I)
_OTHERS = re.compile(r"[ \t]+y[ \t]+otr[oa]s(?![\w])", re.I)
_LIST_STOP = {"sobre", "para", "por", "con", "contra", "en", "sin", "desde", "hasta", "entre", "ante", "tras", "segun"}
_PERSON_GROUPS = {"hermanos", "hijos"}


def _given_word(word: str) -> bool:
    return all(strip_accents(w).upper() in GIVEN_NAMES for w in word.split("-"))


def _lower_given(text: str, at: int) -> int | None:
    """A given name written in lower case («carmen Galiano»), except those that are also common words."""
    m = _LOWER_WORD.match(text, at)
    return m.end() if m and _given_word(m.group(0)) and person_names.normalize(m.group(0)) not in _COMMON_WORDS else None


def _given_at(text: str, at: int, style: str | None, known: set[str]) -> tuple[int, str | None] | None:
    if m := _GIVEN_ABBREV.match(text, at):
        return m.end(), style
    for kind, rx in (("title", _TITLE_WORD), ("upper", _UPPER_WORD)):
        if style in (None, kind) and (m := rx.match(text, at)) and (
                _given_word(m.group(0)) or (_norm(m.group(0)) in _CONDITIONAL_GIVEN and _known_next(text, m.end(), known))):
            return m.end(), kind
    return None


def _known_next(text: str, end: int, known: set[str]) -> bool:
    """The next capitalised word is a known surname: «Mar Riquelme», «Paz ROS»."""
    gap = _GAP.match(text, end)
    m = gap and (_TITLE_WORD.match(text, gap.end()) or _UPPER_WORD.match(text, gap.end()))
    return bool(m and _norm(m.group(0)) in known and not _not_surname(m.group(0)))


def _surname_at(text: str, at: int, style: str | None, known: set[str] = frozenset()) -> tuple[int, str] | None:
    for kind, rx in (("title", _TITLE_WORD), ("upper", _UPPER_WORD)):
        if style in (None, kind) and (m := rx.match(text, at)) and not _not_surname(m.group(0)):
            return m.end(), kind
    # «Paz ROS»: a known surname may come in capitals after a given name that does not.
    if style == "title" and (m := _UPPER_WORD.match(text, at)) and _norm(m.group(0)) in known:
        return m.end(), "upper"
    return None


def _not_surname(word: str) -> bool:
    return person_names.normalize(word) in _NOT_SURNAMES


def _full_name(text: str, pos: int, known: set[str] = frozenset()) -> int | None:
    """End of a full name at ``pos``: one or more given names, then up to two surnames; None under two words."""
    words, end, style = 0, pos, None
    if low := _lower_given(text, pos):
        words, end, style = 1, low, "title"
        if not _GAP.match(text, end):
            return None
    while given := _given_at(text, end if not words else _GAP.match(text, end).end(), style, known):
        # «M. Servicio» is «Contrato Menor»: a bare initial starts a name only before a given name.
        if not words and _INITIAL_ONLY.fullmatch(text, pos, given[0]) and not _given_at(text, given[0] + 1, None, known):
            return None
        end, style = given
        words += 1
        if (gap := _GAP.match(text, end)) and (c := _COMPOUND.match(text, gap.end())):
            end = c.end()
        if not _GAP.match(text, end):
            break
    if not words:
        return None
    # «Julio C.» may be a month: only a name that is not also a common word takes an initial for a surname.
    common = person_names.normalize(text[pos:end].split()[-1]) in _COMMON_WORDS
    surnames = 0
    while surnames < 2 and (gap := _GAP.match(text, end)):
        at = gap.end()
        while p := _PARTICLE.match(text, at):
            at = _GAP.match(text, p.end()).end()
        if at == gap.end() and not common and (initial := _SURNAME_INITIAL.match(text, at)):
            end, surnames, words = initial.end(), surnames + 1, words + 1
            continue
        if not (word := _surname_at(text, at, style, known if surnames == 0 else frozenset())):
            break
        end, style = word
        surnames += 1
        words += 1
    return end if words >= 2 else None


def _attached_starts(text: str) -> set[int]:
    """Where the name of a street, building, prize or saint starts: after the word and any titles («calle Pintor …»)."""
    starts = set()
    for m in _ATTACHED.finditer(text):
        at = m.end()
        while True:
            nxt = at + re.match(r"[ \t\"“«'´>]*", text[at:]).end()
            while p := _PARTICLE.match(text, nxt):
                nxt = _GAP.match(text, p.end()).end()
            w = _CHUNK_WORD.match(text, nxt)
            if not (w and (person_names.normalize(w.group(0).rstrip(".")) in _NAME_TITLES or w.group(0) in _HONORIFIC_WORDS)):
                starts.add(nxt)
                break
            at = w.end()
    return starts


def _exempt(text: str, start: int, end: int, allowed: list[tuple[int, int]], attached: set[int],
            company: set[str] = frozenset()) -> bool:
    return (_inside(start, end, allowed) or start in attached or bool(legal_form(text[start:end]))
            or bool(_LEGAL_NEAR.match(text, end)) or bool(_COMPANY_TAIL.match(text, end))
            or _of_company(text[start:end], company) or _devotion(text, start))


def _company_words(name: str | None) -> set[str]:
    return {_norm(w) for w in _TOKEN.findall(name or "")}


def _of_company(span: str, company: set[str]) -> bool:
    """The contractor company's own name in its own contract: «Construcciones JJ Gómez» for CONSTRUCCIONES J. J. GOMEZ."""
    if not company:
        return False
    words = []
    for w in _TOKEN.findall(span):
        if w.lower() not in _NAME_PARTICLES:
            words += list(w) if w.isupper() and len(w) <= 3 and _norm(w) not in company else [_norm(w)]
    return bool(words) and all(w in company for w in words)


_DEVOTION = re.compile(r"(?<![\w.])(?:cristo|virgen|nuestra[ \t]+señora|ntra\.[ \t]*sra\.|santo|santa|san|ermita|"
                       r"cofrad[ií]a|hermandad|parroquia|iglesia|bas[ií]lica|santuario|romer[ií]a|calle|plaza|barrio|"
                       r"paraje|casa|teatro|colegio|avenida|avda\.|paseo|camino)[ \t]+(?:del|de[ \t]+la)[ \t]+$", re.I)


def _devotion(text: str, start: int) -> bool:
    """«Cristo de la Paz», «calle del Rosario»: a given name that is also a common word, after a devotion or a place."""
    word = re.match(r"\w+", text[start:])
    return bool(word and person_names.normalize(word.group(0)) in _COMMON_WORDS and _DEVOTION.search(text[:start]))


def full_name_spans(text: str, reviewed: dict[str, str] | None = None, company: str | None = None,
                    known: set[str] = frozenset()) -> list[tuple[int, int]]:
    """Runs shaped like a person's full name (a given name and another capitalised word), outside the exemptions."""
    allowed, attached, own = _phrase_spans(text, reviewed), _attached_starts(text), _company_words(company)
    spans, last = [], 0
    for m in _START.finditer(text):
        if m.start() < last or not (end := _full_name(text, m.start(), known or SURNAMES)):
            continue
        last = end
        if not _exempt(text, m.start(), end, allowed, attached, own):
            spans.append((m.start(), end))
    return spans


def _item_run(text: str, pos: int) -> tuple[int, list[str]] | None:
    """A capitalised name in a list of people; a lower-case surname may follow a given name: «Dolores sánchez Lerma»."""
    words, end = [], pos
    while len(_named(words)) < 5:
        at = _GAP.match(text, end).end() if words and _GAP.match(text, end) else end
        if words and at == end:
            break
        glue = []
        while words and (p := _PARTICLE.match(text, at)):
            glue.append(p.group(0))
            at = _GAP.match(text, p.end()).end()
        m = _GIVEN_ABBREV.match(text, at) or _TITLE_WORD.match(text, at) or _UPPER_WORD.match(text, at)
        if not m and not glue and len(words) == 1 and _given_word(words[0]):
            low = _LOWER_WORD.match(text, at)
            if (low and person_names.normalize(low.group(0)) not in _LIST_STOP
                    and (gap := _GAP.match(text, low.end())) and _TITLE_WORD.match(text, gap.end())):
                m = low
        if not m or text[m.end():m.end() + 1].isdigit():
            break
        words += glue + [m.group(0)]
        end = m.end()
    return (end, words) if words else None


def _list_spans(text: str, pos: int, case: bool, known: bool = False) -> list[tuple[int, int]]:
    """Names in the list of people after «demandante:», «interpuesto por» or a case number, up to the first other text."""
    items, at = [], pos
    while True:
        if text.startswith(PARTICULAR, at):
            start, end, words = at, at + len(PARTICULAR), None
        else:
            honorific = _HONORIFIC.match(text, at)
            if not (run := _item_run(text, honorific.end() if honorific else at)):
                break
            start, (end, words) = at, run
        items.append((start, end, words))
        if _OTHERS.match(text, end) or not (sep := _SEPARATOR.match(text, end)):
            break
        at = sep.end()
    named = [(s, e, w) for s, e, w in items if w]
    people = [(s, e) for s, e, w in named if len(_named(w)) >= 2 and _person_item(text, e, w)]
    group = any(person_names.normalize(w[0]) in _PERSON_GROUPS for _, _, w in named)
    # After a case number anything may follow («P.A. 449/2024 Puntuaciones Bolsa Empleo»): the list needs a sign of people.
    if case and not (len(named) < len(items) or group or len(people) >= 2
                     or any(_has_given(w) for _, _, w in named)):
        return []
    singles = [(s, e) for s, e, w in named if len(_named(w)) == 1 and _given_word(w[0]) and not _not_surname(w[0])]
    if known:
        return singles
    return people + (singles if people or len(named) < len(items) else [])


def _has_given(words: list[str]) -> bool:
    return any(_given_word(w) or w.upper() in _GIVEN_SHORT for w in words)


def _person_item(text: str, end: int, words: list[str]) -> bool:
    named = [person_names.normalize(w) for w in _named(words)]
    return (named[0] not in _NOT_NAMES and not any(w in _COMPANY_WORDS - _PERSON_GROUPS for w in named)
            and not legal_form(" ".join(words)) and not _LEGAL_NEAR.match(text, end)
            and not (len(named) == 1 and words[0].isupper()) and not _ATTACHED.fullmatch(words[0]))


def person_spans(text: str, reviewed: dict[str, str] | None = None, company: str | None = None,
                 known: set[str] = frozenset()) -> list[tuple[int, int]]:
    """Spans of names of people that are not the adjudicatario: after an honorific or a context such as «interpuesto por»."""
    allowed = _phrase_spans(text, reviewed)
    spans = []

    # Only a name wholly inside a reviewed phrase is kept: «D. Lucio» must not cover «D. Lucio García Pérez».
    def keep(start, end, name_start=None):
        if not _inside(name_start if name_start is not None else start, end, allowed):
            spans.append((start, end))

    for m in _HONORIFIC.finditer(text):
        run = _name_run(text, m.end(), loose=True)
        if run and person_names.normalize(run[1][0]) not in person_names.POSTS:
            keep(m.start(), run[0], m.end())
    for m in _CONTEXT.finditer(text):
        start = m.end()
        honorific = _HONORIFIC.match(text, start)
        run = _name_run(text, honorific.end() if honorific else start)
        if not run:
            continue
        end, words = run
        # A case number is followed by anything («P.A. 449/2024 Puntuaciones Bolsa Empleo»): a given name is needed.
        if (len(_named(words)) >= 2 and person_names.normalize(_named(words)[0]) not in _NOT_NAMES
                and (not m.group("case") or _has_first_name(words)) and not _company(text, start, end, words)):
            keep(start, end)
    for m in _PEOPLE.finditer(text):
        for start, end in _list_spans(text, m.end(), bool(m.group("case"))):
            keep(start, end)
    for start, end in full_name_spans(text, reviewed, company, known):
        spans.append((start, end))
        # A lone given name listed next to a full name: «Josefa Lerma y Ana».
        if sep := _SEPARATOR.match(text, end):
            for item in _list_spans(text, sep.end(), case=False, known=True):
                keep(*item)
    for m in re.finditer(r"\(", text):
        run = _name_run(text, m.end())
        if (run and text.startswith(")", run[0]) and len(_named(run[1])) >= 2 and _has_first_name(run[1][:1])
                and not _company(text, m.end(), run[0], run[1])):
            keep(m.end(), run[0])
    return _merge(spans)


def _merge(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    merged = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged


def _norm(word: str) -> str:
    word = strip_accents(word).upper()
    return "MARIA" if word in ("MA", "M\u00aa") else word


def _name_words(name: str | None) -> set[str]:
    return {w for w in map(_norm, _TOKEN.findall(name or "")) if w not in PARTICLES}


def _runs(title: str, names: set[str], minimum: int) -> list[tuple[int, int]]:
    """Spans of the title made of name words (particles may sit between them) with at least ``minimum`` of them."""
    tokens = [(m.start(), m.end(), _norm(m.group(0))) for m in _TOKEN.finditer(title)]
    spans, current = [], []
    for tok in tokens + [None]:
        if tok is not None and (tok[2] in names or (current and tok[2] in PARTICLES)):
            current.append(tok)
            continue
        while current and current[-1][2] in PARTICLES:
            current.pop()
        if sum(t[2] not in PARTICLES for t in current) >= minimum:
            spans.append((current[0][0], current[-1][1]))
        current = []
    return spans


def _replace(title: str, spans: list[tuple[int, int]]) -> str:
    for start, end in reversed(spans):
        if m := re.search(r"(?:M\.?ª|M\.?º|M\.)[ \t]+$", title[:start]):
            start = m.start()
        title = title[:start] + PARTICULAR + title[end:]
    return title


class _Names:
    """Name-word sets of every particular, indexed by word."""

    def __init__(self, rows: list[dict]):
        self.words: dict[str, set[str]] = {}
        for row in rows:
            if is_person(row.get("nif")) and row.get("adjudicatario"):
                self.words.setdefault(row["adjudicatario"], _name_words(row["adjudicatario"]))
        self.index: dict[str, list[str]] = {}
        for name, words in self.words.items():
            for w in words:
                self.index.setdefault(w, []).append(name)

    # 3, not 2: two words repeat across names and streets («Juan Manuel», «José García»); the context and
    # honorific rules (person_spans) hide a two-word name where the title says it is a person.
    def matches(self, title: str, minimum: int = 3) -> tuple[list[tuple[int, int]], set[str]]:
        """Spans of ``title`` holding at least ``minimum`` distinct words of one particular, and those particulars."""
        tokens = [(m.start(), m.end(), _norm(m.group(0))) for m in _TOKEN.finditer(title)]
        spans, found, run = [], set(), []
        for tok in tokens + [None]:
            if tok is not None and (tok[2] in self.index or (run and tok[2] in PARTICLES)):
                run.append(tok)
                continue
            if run:
                self._run(run, minimum, spans, found)
            run = []
        return spans, found

    def _run(self, run, minimum, spans, found):
        distinct = {t[2] for t in run if t[2] not in PARTICLES}
        covered = set()
        for word in distinct:
            for name in self.index[word]:
                hit = distinct & self.words[name]
                if len(hit) >= minimum:
                    covered |= hit
                    found.add(name)
        group = []
        for tok in run + [None]:
            if tok is not None and (tok[2] in covered or (group and tok[2] in PARTICLES)):
                group.append(tok)
                continue
            while group and group[-1][2] in PARTICLES:
                group.pop()
            if group:
                spans.append((group[0][0], group[-1][1]))
            group = [tok] if tok is not None and tok[2] in covered else []


# Common Spanish surnames, many of them from the Region of Murcia (one more there is harmless elsewhere): with the particulars' own names, what rule 4 takes for a surname.
SURNAMES = set("""
GARCIA MARTINEZ LOPEZ SANCHEZ PEREZ GOMEZ ORTEGA ORTUNO AZORIN PUCHE MUNOZ HERNANDEZ NAVARRO CANDELA SORIANO PALAO
YAGO IBANEZ RODRIGUEZ GONZALEZ FERNANDEZ DIAZ MORENO JIMENEZ RUIZ ROMERO ALONSO GUTIERREZ TORRES DOMINGUEZ VAZQUEZ
RAMOS GIL RAMIREZ SERRANO MOLINA MORALES SUAREZ ORTIZ DELGADO CASTRO RUBIO MARIN SANZ NUNEZ IGLESIAS MEDINA GARRIDO
CORTES CASTILLO SANTOS LOZANO GUERRERO CANO PRIETO MENDEZ CALVO GALLEGO VIDAL LEON MARQUEZ HERRERA FLORES CABRERA
CAMPOS VEGA FUENTES CARRASCO DIEZ CABALLERO REYES NIETO AGUILAR PASCUAL SANTANA HERRERO LORENZO MONTERO HIDALGO
GIMENEZ FERRER DURAN SANTIAGO BENITEZ MORA VICENTE VARGAS ARIAS CARMONA CRESPO ROMAN PASTOR SOTO SAEZ VELASCO MOYA
SOLER PARRA ESTEBAN BRAVO GALLARDO ROJAS LAJARA CHINCHILLA MAS ALBERT SPUCHE POLO BANON PALAZON LORENTE ORTIN
QUILEZ MEGIAS TOMAS ANDRES RICO GUIRAO ESTEVAN GONZALVEZ MARTI AMAT FORTE VALERO HURTADO GUARDIOLA FRANCES PINA
LENCINA CARPENA VERDU CONEJERO CALATAYUD MIRA ABELLAN RUANO ARENAS CASTANO VILLARROEL ASENSI CANTERO AGUADO MANAS
ALBERTOS VILLAESCUSA CERDAN JOVER NAVALON TORMO OLIVARES CARCELEN MELLINAS PUJANTE QUILES ARRES CEREZO CASADO
MUNERA ESTEVE BOTIA LLAMAS MAÑAS AZORIN GUILLAMON CUTILLAS RIQUELME ESPI DECLARA PELLIN HELLIN GANDIA SANTA
FAJARDO PALENCIA SORIA SAURA TARRAGA DISLA RODENAS SALINAS ROS FERRI FERRIZ SERNA OLIVER CAMPOY GALVEZ CHUMILLA
MOLLA BOTELLA BERNAL MARCO ALCARAZ ALBALADEJO CANOVAS CONESA EGEA ESCLAPEZ MATAIX MENGUAL MIRALLES ORTUÑO PIQUERAS
ROMERA ABASCAL ALVAREZ GALLEGO MONTOYA AVILA ESPINOSA BENITO CAMPILLO BELMONTE PALACIOS LUCAS ESCUDERO ANDREU
PARDO MANZANO SALAZAR BLAZQUEZ PONCE BARRIO MARTOS VILLALBA MOLINERO PEINADO RUEDA SOLANO VELA ACOSTA ROLDAN
GARCES PEDRENO MESEGUER SERRA QUIROS MACIA ALEMAN ARAGON BAEZA CORTIJO GUILLEN MOLERO NICOLAS PINERO SEVILLA
""".split())
# Common nouns that are also surnames: next to a trade word they name the shop, not the person («Bar Castillo»).
COMMON_NOUNS = {"CASTILLO", "TORRES", "IGLESIAS", "PASTOR", "HERRERO", "CAMPOS", "FUENTES", "FUENTE", "RUBIO", "BLANCO",
                "CALVO", "MORA", "ROSA", "PRIETO", "CRESPO", "MOLINA", "VEGA", "PENA", "CRUZ", "LEON", "BRAVO", "SERRANO",
                "RICO", "HIDALGO", "PARRA", "GALLEGO", "ROMERO", "CABALLERO", "REYES", "SANTOS", "RAMOS", "PINAR",
                "PALACIOS", "RIVERA", "SALINAS", "MONTES", "ARENAS", "PINO", "VALLE", "MORAL", "PAZ", "SANTA", "SALA",
                "SILLA", "MAR", "RIO", "RIOS", "POZO", "GRANJA", "CAVA", "BUENO", "FRANCO", "COSTA", "SIERRA", "TORO",
                "VERA", "OCIO", "VIDEO", "SOFTWARE", "INTERNET", "SYSTEM", "LIMITED", "PARA", "DEL", "LOS", "LES",
                "MARCO", "BARRA", "CHAPA", "MATA", "PICO", "PONTE", "ROJO", "ROBLES", "ESTRELLA", "GRAS", "SELVA",
                "OLIVA", "CEREZO", "CASADO", "TOMAS", "ANDRES", "SANTIAGO", "LORENZO", "VICENTE", "PASCUAL", "ESTEBAN",
                "ROMAN", "MAS", "MIRA", "POLO", "ALBERT", "SEGURA", "ESPANA", "FLORES"}


@cache
def _common_nouns() -> frozenset[str]:
    """With the town and the places of municipio.json, which also name shops: «Muebles Yecla»."""
    town = municipality.load()
    places = {_norm(w) for place in (town.name, *town.places) for w in re.findall(r"\w{3,}", place)}
    return frozenset(COMMON_NOUNS | places)


_CAP_WORD = re.compile(rf"(?<![\w.])(?:[{_UP}][{_LOW}]+|[{_UP}]{{2,}})(?![\w])")
_RUN_GAP = re.compile(r"[ \t]+(?:(?:de|del|la|las|los)[ \t]+)*", re.I)


_PERSON_NIF = re.compile(r"[XYZ]?\d{7,8}[A-Z]|.*\*.*")


def particular_words(rows: list[dict]) -> set[str]:
    """Words of 3+ letters of the names of particulars with a DNI or NIE (a foreign VAT number is mostly a company)."""
    return {_norm(w) for r in rows if is_person(r.get("nif")) and _PERSON_NIF.fullmatch(normalize_nif(r.get("nif")))
            and r.get("adjudicatario") and not legal_form(r["adjudicatario"])
            for w in re.findall(r"[^\W\d_]{3,}", r["adjudicatario"])} - PARTICLES


def _own_name_spans(title: str, own: set[str], surnames: set[str], reviewed: dict[str, str] | None) -> list[tuple[int, int]]:
    """In a particular's own contract, a word of their name next to a surname or given name: «de Conesa Vidal».

    A trade name keeps its common noun and stays: «Carpintería Lorente», «Ferretería Benigno».
    """
    allowed, attached = _phrase_spans(title, reviewed), _attached_starts(title)

    def named(word):
        w = _norm(word)
        return w in own or ((w in surnames or _given_word(word)) and w not in _common_nouns())

    spans, run = [], []
    for m in _CAP_WORD.finditer(title):
        if run and named(m.group(0)) and _RUN_GAP.fullmatch(title, run[-1].end(), m.start()):
            run.append(m)
            continue
        spans += _own_run(run, own, allowed, attached)
        run = [m] if named(m.group(0)) else []
    return spans + _own_run(run, own, allowed, attached)


def _own_run(run, own, allowed, attached) -> list[tuple[int, int]]:
    if len(run) < 2 or not any(_norm(m.group(0)) in own for m in run):
        return []
    start, end = run[0].start(), run[-1].end()
    return [] if _inside(start, end, allowed) or start in attached else [(start, end)]


# A trade or company word before surnames names a business: «Construcciones Martínez Martínez».
_TRADE_WORDS = _COMPANY_WORDS | {"talleres", "taller", "maquinaria", "autos", "transportes", "bodegas", "marmoles",
                                 "granitos", "ferreteria", "carpinteria", "cristaleria", "electricidad", "instalaciones",
                                 "suministros", "almacen", "almacenes", "muebles", "panaderia", "pasteleria", "obrador",
                                 "excavaciones", "hormigones", "materiales", "reformas", "pinturas", "autocares",
                                 "viajes", "imprenta", "graficas", "papeleria", "libreria", "floristeria", "viveros",
                                 "gruas"}
_ARTICLE_BEFORE = re.compile(r"(?:\b(?:el|la|las|los|del)|[\w.]*[/-])[ \t]*$", re.I)


def _chain_starts(title: str, start: int) -> set[int]:
    """Where each capitalised word right before ``start`` begins: «pabellón José Ortega Chumilla» gives «José»."""
    starts = set()
    while m := re.search(rf"(?<![\w.])(?:[{_UP}][{_LOW}]+|[{_UP}]{{2,}})[ \t]+(?:(?:de|del|la|las|los)[ \t]+)*$", title[:start]):
        start = m.start()
        starts.add(start)
    return starts


def _surname_spans(title: str, surnames: set[str], reviewed: dict[str, str] | None,
                   company: str | None) -> list[tuple[int, int]]:
    """Two surnames in a row, without a given name («exposición de Tambó Rius»), outside streets and businesses."""
    allowed, attached, own = _phrase_spans(title, reviewed), _attached_starts(title), _company_words(company)
    spans, run = [], []

    def close():
        if len(run) >= 2 and any(_norm(m.group(0)) not in _common_nouns() for m in run):
            start, end = run[0].start(), run[-1].end()
            before = re.search(r"(\w+)[ \t]+(?:(?:de|del|y)[ \t]+)*$", title[:start])
            if not (_exempt(title, start, end, allowed, attached, own) or attached & _chain_starts(title, start)
                    or _ARTICLE_BEFORE.search(title[:start])
                    or (before and person_names.normalize(before.group(1)) in _TRADE_WORDS)):
                spans.append((start, end))

    for m in _CAP_WORD.finditer(title):
        word = m.group(0)
        if _norm(word) in surnames and not _given_word(word):
            if run and (_RUN_GAP.fullmatch(title, run[-1].end(), m.start()) is None or run[-1].group(0).isupper() != word.isupper()):
                close()
                run = []
            run.append(m)
            continue
        close()
        run = []
    close()
    return spans


def _lower_surname_tail(title: str, end: int, surnames: set[str]) -> int:
    """«José Luis navalón»: a lower-case surname right after a hidden name goes with it."""
    if (gap := _GAP.match(title, end)) and (m := _LOWER_WORD.match(title, gap.end())):
        w = _norm(m.group(0))
        if len(w) >= 4 and w in surnames and w not in _common_nouns() and not _given_word(m.group(0)):
            return m.end()
    return end


def public_rows(rows: list[dict], reviewed: dict[str, str] | None = None) -> list[dict]:
    names = _Names(rows)
    surnames = (particular_words(rows) | SURNAMES) - GIVEN_NAMES
    aliases: dict[str, str] = {}
    out = []
    for row in rows:
        new = dict(row)
        new["particular"] = person = is_person(row.get("nif"))
        title = row.get("titulo") or ""
        # All rules on the same text, then one replacement: hiding part of a name first would leave the rest
        # too short for the next rule («un particular BERMEJO»).
        company = None if person else row.get("adjudicatario")
        spans = (person_spans(title, reviewed, company, surnames) + names.matches(title)[0]
                 + _surname_spans(title, surnames, reviewed, company))
        if person:
            own = _name_words(row.get("adjudicatario"))
            spans += _runs(title, own, 2) + _own_name_spans(title, own, surnames, reviewed)
        spans = [(start, _lower_surname_tail(title, end, surnames)) for start, end in _merge(spans)]
        title = _replace(title, _merge(spans))
        if person:
            new["adjudicatario"] = PARTICULAR
            new["nif"] = ""
            original = str(row.get("clave", ""))
            new["clave"] = aliases.setdefault(original, f"particular-{len(aliases) + 1}")
        new["titulo"] = redact(title)
        out.append(new)
    return out


def leftover_names(original: list[dict], public: list[dict]) -> list[str]:
    names = _Names(original)
    found = []
    for row in public:
        for name in sorted(names.matches(row.get("titulo") or "")[1]):
            found.append(f"{row.get('id')}: {name}")
    return found


def full_names(text: str, reviewed: dict[str, str] | None = None, company: str | None = None) -> list[str]:
    """The build's own check, word by word: a given name and up to two more capitalised words, outside the exemptions."""
    allowed, attached, own = _phrase_spans(text, reviewed), _attached_starts(text), _company_words(company)
    tokens = list(re.finditer(r"M\.[ªº]|[^\W\d_]+(?:-[^\W\d_]+)*\.?", text))
    found, i = [], 0
    while i < len(tokens):
        first = tokens[i]
        style = _token_style(first.group(0), text, first.start())
        j, last, surnames, given = i + 1, None, 0, True
        if first.group(0) in ("J.", "M.") and not (j < len(tokens) and _given_word(tokens[j].group(0).rstrip("."))):
            style = None
        while style and j < len(tokens) and surnames < 2 and _GAP.fullmatch(text[tokens[j - 1].end():tokens[j].start()]):
            word = tokens[j].group(0)
            if word.lower() in _NAME_PARTICLES:
                j += 1
                continue
            if not (kind := _word_style(word)) or _not_surname(word.rstrip(".")):
                break
            if kind != "short":
                if style == "short":
                    style = kind
                elif kind != style:
                    break
            given = given and (kind == "short" or _given_word(word.rstrip(".")))
            surnames += 0 if given else 1
            last, j = j, j + 1
            if word.endswith(".") and kind != "short":
                break
        end = tokens[last].end() - (_word_style(tokens[last].group(0)) != "short" and tokens[last].group(0).endswith(".")) \
            if last is not None else 0
        if last is None:
            i += 1
            continue
        if not _exempt(text, first.start(), end, allowed, attached, own):
            found.append(text[first.start():end])
        i = last + 1
    return found


def _word_style(word: str) -> str | None:
    if word.upper() in _GIVEN_SHORT:
        return "short"
    bare = word.rstrip(".")
    if _TITLE_WORD.fullmatch(bare):
        return "title"
    return "upper" if _UPPER_WORD.fullmatch(bare) else None


def _token_style(word: str, text: str, start: int) -> str | None:
    if start and (text[start - 1].isalnum() or text[start - 1] in ".'/"):
        return None
    kind = _word_style(word)
    if kind == "short":
        return kind if word.endswith((".", "ª", "º")) else None
    if not kind and _LOWER_WORD.fullmatch(word) and _lower_given(word, 0):
        return "title"
    return kind if kind and not word.endswith(".") and _given_word(word) else None


def _company_of(row: dict) -> str | None:
    return None if row.get("particular") else row.get("adjudicatario")


def leftover_full_names(public: list[dict], reviewed: dict[str, str] | None = None) -> list[str]:
    return [f"{row.get('id')}: {name}" for row in public
            for name in full_names(row.get("titulo") or "", reviewed, _company_of(row))]


def leftover_persons(public: list[dict], reviewed: dict[str, str] | None = None) -> list[str]:
    """Names after an honorific or a context that reached a public title (the same rules, and names.HONORIFIC)."""
    found = []
    for row in public:
        title = row.get("titulo") or ""
        allowed = _phrase_spans(title, reviewed)
        hits = [title[a:b] for a, b in person_spans(title, reviewed, _company_of(row))]
        hits += [m.group(0) for m in person_names.HONORIFIC.finditer(title) if person_names.honorific_names(m.group(0))
                 and not _inside(*m.span(1), allowed)]
        found += [f"{row.get('id')}: {h}" for h in dict.fromkeys(hits)]
    return found


# The build's last net has its own signal and its own exemptions, so a gap in the substitution's lists cannot hide
# from it: the words of every particular's name, taken from the data, and a given-name list of its own.
_NET_GIVEN = set("""
ANTONIO JOSE MANUEL FRANCISCO JUAN DAVID JAVIER JESUS DANIEL CARLOS MIGUEL ALEJANDRO RAFAEL PEDRO ANGEL PABLO LUIS
SERGIO FERNANDO JORGE ALBERTO ALVARO DIEGO ADRIAN RAUL ENRIQUE RAMON VICENTE IVAN RUBEN OSCAR ANDRES JOAQUIN
EDUARDO VICTOR ROBERTO JAIME MARIO IGNACIO ALFONSO RICARDO MARCOS EMILIO JULIAN GUILLERMO GABRIEL AGUSTIN MARTIN
FELIX GONZALO HUGO ISMAEL CRISTIAN MARIANO SEBASTIAN NICOLAS GREGORIO GINES BARTOLOME CRISTOBAL ARTURO HECTOR
RODRIGO LUCAS MATEO SAMUEL FERMIN BENITO LORENZO FULGENCIO ALFREDO FEDERICO FELIPE GERARDO GUSTAVO MAXIMILIANO
ZACARIAS ASCENSIO CANDIDO MARCO CESAR CLAUDIO NARCISO GERARD MICHEL JAMES JOHN RICHARD PETER
MARIA CARMEN ANA ISABEL LAURA DOLORES PILAR TERESA CRISTINA MARTA FRANCISCA ANTONIA LUCIA ELENA ROSA MERCEDES
MANUELA RAQUEL SARA PAULA JOSEFA ROCIO CONCEPCION BEATRIZ JULIA ENCARNACION SILVIA NURIA IRENE PATRICIA ANDREA
INMACULADA SONIA ALICIA ESTHER NATALIA CLAUDIA ANGELA EVA VERONICA SUSANA YOLANDA AMPARO CATALINA FUENSANTA NOELIA
LORENA ALEJANDRA LIDIA MIRIAM VANESA VANESSA NEREA JOSEFINA INES MONICA OLGA SANDRA SOFIA VIRGINIA MACARENA SHEILA
CYNTHIA HORTENSIA CONSUELO GEMA LOURDES MAGDALENA MARGARITA NIEVES PAZ CONCHA
INMA JUANJO JUANMA JUANFRA JOSEMA PEPE PACO PAQUI FRAN CURRO NACHO JAVI CHEMA TXEMA QUIQUE KIKE RAFA LOLA LOLI
CHARO TONI MANOLO MANOLI MANU MAITE MAYTE MARI MARIBEL MARISA MARISOL MARICARMEN ISA ENCARNI ENCARNA CONCHI CHELO
PURI PEPA PEPI PILI MERCHE TERE DANI SANTI XAVI JORDI MAR LUZ SOCORRO BLANCA PALOMA BELEN
""".split())
# Words before a name that make it a street, a building, a saint, a prize or an association.
_NET_PREFIX = {
    "CALLE", "CALLES", "CL", "C", "AVENIDA", "AVDA", "AV", "PLAZA", "PZA", "PASEO", "CAMINO", "CARRETERA", "CTRA",
    "TRAVESIA", "RONDA", "COLEGIO", "CEIP", "CP", "IES", "INSTITUTO", "ESCUELA", "CENTRO", "COMPLEJO", "PABELLON",
    "POLIDEPORTIVO", "MUSEO", "TEATRO", "AUDITORIO", "PARQUE", "JARDIN", "RESIDENCIA", "BIBLIOTECA", "SALA", "PREMIO",
    "PREMIOS", "CERTAMEN", "FESTIVAL", "TROFEO", "MEMORIAL", "SAN", "SANTA", "SANTO", "STA", "STO", "VIRGEN", "BEATO",
    "INFANTE", "INFANTA", "DOCTOR", "DR", "GENERAL", "SINDICATO", "ASOCIACION", "FUNDACION", "CLUB", "COFRADIA",
    "HERMANDAD", "PEÑA", "PENA", "FEDERACION", "AGRUPACION", "CRISTO", "NUESTRA", "SEÑORA", "SENORA", "IGLESIA",
    "ERMITA", "PARROQUIA", "CASA", "BARRIO", "ESTADIO", "CAMPO", "POL", "PZ", "PZ", "CONSTRUCCIONES", "TALLERES",
    "MAQUINARIA", "AUTOS", "TRANSPORTES", "BODEGAS", "HERMANOS", "GRUPO", "CAMINOS", "NTRA", "SRA", "BASILICA",
    "SANTUARIO", "PARAJE", "ROMERIA"}
_NET_TITLES = {"PINTOR", "PINTORA", "DOCTOR", "DOCTORA", "DR", "DRA", "D", "DON", "DOÑA", "DONA", "S", "MAESTRO",
               "MUSICO", "POETA", "ESCULTOR", "ESCRITOR", "PADRE", "FRAY", "SOR", "ALCALDE", "MUNICIPAL", "TENISTA",
               "TALLISTA", "ARCIPRESTE", "PEDANEO", "HISTORIADOR", "INFANTA", "INFANTE", "MA", "M"}
_NET_WORD = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)*")
_NET_LEGAL = re.compile(r"^[^.;:()]{0,40}?(?<![\w.])(?:S\.?[ \t]?L\.?[ \t]?[UPL]?\.?|S\.?[ \t]?A\.?[ \t]?U?\.?|S\.?[ \t]?Coop\.?|"
                        r"C\.?[ \t]?B\.?|SLU|UTE|A\.?I\.?E\.?|e[ \t]+hij[oa]s|hermanos)(?![A-Za-z])", re.I)


def net_names(rows: list[dict]) -> tuple[set[str], set[str]]:
    """Name words (the particulars' names, the net's given names) and the weak ones: surnames that titles also
    write in lower case as common words («castillo», «torres»)."""
    names = (particular_words(rows) | _NET_GIVEN) - PARTICLES
    lower = {strip_accents(w).upper() for r in rows for w in re.findall(r"(?<![^\W\d_])[a-zñáéíóúü]+", r.get("titulo") or "")}
    return names, (names & lower) - _NET_GIVEN


def _net_key(word: str) -> str:
    return strip_accents(word).upper()


def _net_prefixed(text: str, tokens: list, i: int) -> bool:
    j = i - 1
    while j >= 0 and text[tokens[j].end():tokens[j + 1].start()].strip(" \t\"“«'´>./ª") == "":
        key = _net_key(tokens[j].group(0))
        if key in _NET_PREFIX:
            return True
        # «Caminos de la Vera Cruz»: only a street or devotion word before the particle exempts the name.
        if tokens[j].group(0) in ("de", "del", "la", "las", "los"):
            j -= 1
            continue
        if key not in _NET_TITLES and len(key) > 2:
            return False
        j -= 1
    return False


def name_pairs(text: str, names: set[str], weak: set[str], reviewed: dict[str, str] | None = None,
               company: str | None = None) -> list[str]:
    """Two capitalised name words in a row, not both weak, outside a street, a company or a reviewed phrase."""
    allowed = _phrase_spans(text, reviewed)
    own = {_net_key(w) for w in _NET_WORD.findall(company or "")}
    tokens = list(_NET_WORD.finditer(text))
    found, prefixed = [], False
    for i, tok in enumerate(tokens):
        word, key = tok.group(0), _net_key(tok.group(0))
        prev = tokens[i - 1] if i else None
        joined = prev is not None and re.fullmatch(r"[ \t]+(?:(?:de|del|la|las|los)[ \t]+)*", text[prev.end():tok.start()],
                                                  re.I)
        if not (word[0].isupper() and joined and prev.group(0)[0].isupper()):
            # A new run of capitalised words: exempt when a street or building word sits right before it, or an
            # article («Cristo de la Paz»).
            prefixed = key in _NET_PREFIX or _net_prefixed(text, tokens, i)
            continue
        prefixed = prefixed or key in _NET_PREFIX | _NET_TITLES or _net_key(prev.group(0)) in _NET_PREFIX | _NET_TITLES
        a, b = prev.group(0), word
        if (len(a) < 2 or len(b) < 2 or a.isupper() != b.isupper() or not (a.isupper() or a[1:].islower())
                or not (b.isupper() or b[1:].islower())):
            continue
        ka, kb = _net_key(a), key
        if ka not in names or kb not in names or (ka in weak and kb in weak) or prefixed:
            continue
        if (_inside(prev.start(), tok.end(), allowed) or (ka in own and kb in own)
                or _NET_LEGAL.match(text[tok.end():])):
            continue
        found.append(text[prev.start():tok.end()])
    return found


def leftover_name_pairs(original: list[dict], public: list[dict], reviewed: dict[str, str] | None = None) -> list[str]:
    names, weak = net_names(original)
    return [f"{row.get('id')}: «{hit}» en «{row.get('titulo')}»" for row in public
            for hit in name_pairs(row.get("titulo") or "", names, weak, reviewed,
                                  _company_of(row))]


# Quotes, brackets and line breaks end a name: word lists in the code («"ANTONIO", "JOSE"…») do not run together.
_TEXT_PIECE = re.compile(r"[\"'|()\[\]{}\n=:;<>]")


def leaked_particulars(files: dict[str, bytes], rows: list[dict]) -> list[str]:
    """Files holding the full NIF of a particular of the contracts, or three or more words of their name with two
    surnames among them (given names alone are lists, not a person)."""
    names = _Names(rows)
    nifs = {nif for r in rows if is_person(r.get("nif")) and len(nif := normalize_nif(r.get("nif"))) >= 8 and "*" not in nif}
    nif_token = re.compile(r"(?<![A-Z0-9])(?:" + "|".join(map(re.escape, sorted(nifs))) + r")(?![A-Z0-9])") if nifs else None
    given = {_norm(n) for n in FIRST_NAMES}
    out = []
    for path, raw in files.items():
        text = raw.decode("utf-8", errors="ignore")
        if nif_token and (m := nif_token.search(text.upper())):
            out.append(f"{path}: NIF {m.group(0)}")
        for piece in _TEXT_PIECE.split(text):
            for a, b in names.matches(piece)[0]:
                words = {_norm(w) for w in _TOKEN.findall(piece[a:b])} - PARTICLES
                if len(words - given) >= 2:
                    out.append(f"{path}: {piece[a:b]}")
    return out
