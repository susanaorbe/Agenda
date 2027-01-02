from datetime import datetime
import re
import zoneinfo
from zoneinfo import ZoneInfoNotFoundError

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


# ============================================================================
# CONFIGURACIÓN GENERAL Y CONSTANTES
# ============================================================================

WIDGET_URL = "https://www.futbolenlatv.es/deporte"

REQUEST_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "Chrome/122.0.0.0 Safari/537.36"
    )
}

REQUEST_TIMEOUT = 15
FCTV_DIRECTORY_URL = "https://link-pages.pages.dev/fctvlink"
DADDYLIVE_DIRECTORY_URL = "https://daddylive.pk/"

_NORMALIZE_TRANSLATION = str.maketrans({
    "\u00a0": " ",
    "\u200b": None,
    "\ufeff": None,
    "á": "a",
    "é": "e",
    "í": "i",
    "ó": "o",
    "ú": "u",
    "ç": "c",
    "ñ": "n",
    "º": "ª",
})
_SEPARATORS_RE = re.compile(r"[|,;:/]+")
_WHITESPACE_RE = re.compile(r"\s+")


# ============================================================================
# UTILIDADES DE FECHA, RED Y NORMALIZACIÓN DE TEXTO
# ============================================================================

def get_spain_timezone():
    """Devuelve Europe/Madrid; usa la zona local como último recurso."""
    try:
        return zoneinfo.ZoneInfo("Europe/Madrid")
    except ZoneInfoNotFoundError:
        return datetime.now().astimezone().tzinfo


def create_http_session() -> requests.Session:
    """Sesión HTTP con reintentos limitados ante errores transitorios."""
    session = requests.Session()
    retry_options = {
        "total": 3,
        "connect": 3,
        "read": 2,
        "status": 2,
        "backoff_factor": 0.5,
        "status_forcelist": (429, 500, 502, 503, 504),
        "raise_on_status": False,
    }
    try:
        retry = Retry(**retry_options, allowed_methods=frozenset({"GET"}))
    except TypeError:
        retry = Retry(**retry_options, method_whitelist=frozenset({"GET"}))
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


def normalize_search_text(text: str) -> str:
    value = str(text or "").lower().translate(_NORMALIZE_TRANSLATION)
    value = re.sub(r"[-_]+", " ", value)
    value = _SEPARATORS_RE.sub(" ", value)
    return _WHITESPACE_RE.sub(" ", value).strip()


def contains_previo_or_previa(*texts) -> bool:
    """Devuelve True si algún texto contiene la palabra 'previo' o 'previa'."""
    for txt in texts:
        if not txt:
            continue
        norm = normalize_search_text(str(txt))
        if re.search(r"\bprevi[oa]s?\b", norm):
            return True
    return False


def get_time_slot(time_str: str) -> str:
    try:
        if time_str == "LIVE":
            return "noche"
        parts = time_str.split(":")
        h = int(parts[0])
        m = int(parts[1]) if len(parts) > 1 else 0
        total_mins = h * 60 + m
        if total_mins <= 419:
            return "madrugada"
        elif total_mins <= 779:
            return "manana"
        elif total_mins <= 1229:
            return "tarde"
        else:
            return "noche"
    except Exception:
        return "noche"


def clean_time(time_str: str) -> str:
    if not time_str:
        return ""
    match = re.search(r"\b(\d{1,2}):(\d{2})\b", str(time_str))
    if not match:
        return ""
    hours, minutes = map(int, match.groups())
    if not (0 <= hours <= 23 and 0 <= minutes <= 59):
        return ""
    return f"{hours:02d}:{minutes:02d}"


def clean_channel_display_name(channel_name: str) -> str:
    cleaned = str(channel_name or "").strip()
    cleaned = re.sub(
        r"\s*[-–—]\s*orange\s+tv\s*$",
        "",
        cleaned,
        flags=re.IGNORECASE,
    ).strip()
    if normalize_search_text(cleaned) == "tennis channel":
        return "Tennis Channel"
    return cleaned


def rx(*patterns: str) -> re.Pattern:
    return re.compile(r"(?:%s)" % "|".join(patterns), re.IGNORECASE)


# ============================================================================
# MAPAS DE EQUIVALENCIAS CANÓNICAS (PRIORIDAD FUTBOLENLATV)
# ============================================================================

COMPETITION_CANONICAL_MAP = {
    "espana - primera federacion": "PRIMERA FEDERACIÓN", "eurila": "EUROLIGA", "euro league": "EUROLIGA", "euroleague": "EUROLIGA", "euroliga": "EUROLIGA",
    "french ligue 1": "LIGUE 1",
    "laliga ea sports": "LALIGA EA SPORTS", "liga asociacion de clubs de baloncesto": "ACB", "liga endesa": "ACB", "liga endesa acb": "ACB", "liga f": "LIGA F",
    "liga portugal": "PRIMEIRA LIGA", "ligue 1": "LIGUE 1",
    "national basketball association": "NBA", "nba": "NBA", "nba basketball": "NBA",
    "portuguese primeira liga": "PRIMEIRA LIGA", "portuguese primeria liga": "PRIMEIRA LIGA", "primeira liga": "PRIMEIRA LIGA", "primera division f": "LIGA F",
    "primera division femenina": "LIGA F", "primeria liga": "PRIMEIRA LIGA",
    "spanish la liga": "LALIGA EA SPORTS", "spanish primera division de la liga de futbol femenino": "LIGA F",
    "spanish primera division rfef": "PRIMERA FEDERACIÓN",
    "turkish airlines euroleague": "EUROLIGA",
    "uefa women's champions league": "UEFA WOMEN'S CHAMPIONS LEAGUE", "uefa womens champions league": "UEFA WOMEN'S CHAMPIONS LEAGUE",
    "us nba": "NBA", "usa nba": "NBA",
}

BASKETBALL_TEAM_CANONICAL_MAP = {
    "anadolu efes sports club": "ANADOLU EFES ISTANBUL", "asvel lyon villeurbanne": "ASVEL LYON-VILLEURBANNE", "asvel villeurbanne lyon": "ASVEL LYON-VILLEURBANNE", "ax olimpia milano": "MILANO",
    "barcelona": "BARÇA BASKET", "bayern munchen": "FC BAYERN BASKETBALL", "besiktas basketball": "BESIKTAS JK ISTANBUL", "bizkaia bilbao basket": "BILBAO BASKET",
    "cb breogan lugo": "RÍO BREOGÁN", "ciutat i provincia lleida": "ILERNA LLEIDA", "club basquet coruna": "BÁSQUET CORUÑA", "crvena zvezda red star": "CRVENA ZVEZDA MTS BELGRADE",
    "dkv joventut": "JOVENTUT BADALONA", "dubai": "DUBAI BASKETBALL",
    "fenerbahe beko": "FENERBAHCE ISTANBUL",
    "hapoel tel aviv": "HAPOEL TEL AVIV BC",
    "isla de tenerife canarias": "LA LAGUNA TENERIFE",
    "kk partizan": "BC PARTIZAN BEOGRAD",
    "la bruixa d'or manresa": "KIDS&US MANRESA", "la bruixa dor manresa": "KIDS&US MANRESA",
    "maccabi tel aviv": "MACCABI TEL AVIV BC",
    "oklahoma city thunder": "OKLAHOMA C. THUNDER", "olimpia milano": "MILANO",
    "pamesa valencia": "VALENCIA BASKET", "panathinaikos": "PANATHINAIKOS BC", "paris basketball": "PARIS",
    "real madrid teka": "REAL MADRID BALONCESTO",
    "saski baskonia": "BASKONIA",
    "unicaja malaga": "UNICAJA MÁLAGA",
    "virtus pallacanestro bologna": "VIRTUS BOLOGNA",
    "winterthur fc barcelona": "BARCELONA",
    "zalgiris": "ZALGIRIS KAUNAS",
}

TEAM_CANONICAL_MAP = {
    "1 fc union berlin": "1. FC UNION BERLIN", "1 fsv mainz 05": "MAINZ 05",
    "aek athens": "AEK FC", "aj auxerre": "AUXERRE", "angers sco": "ANGERS", "as roma women": "AS ROMA FEMENINO", "atletico madrid": "AT. MADRID",
    "bayer 04 leverkusen": "BAYER LEVERKUSEN", "bayern munich": "FC BAYERN", "blackburn rovers": "BLACKBURN", "borussia monchengladbach": "BORUSSIA M'GLADBACH",
    "bournemouth afc": "BOURNEMOUTH", "brighton hove albion": "BRIGHTON",
    "ca osasuna": "OSASUNA", "cd alaves women": "ALAVÉS FEMENINO", "cf estrela amadora sad": "ESTRELA AMADORA", "como": "COMO 1907", "coventry": "COVENTRY CITY",
    "deportivo alaves": "ALAVÉS", "deportivo alavs": "ALAVÉS",
    "elche cf": "ELCHE",
    "fc famalicao": "FC FAMALICÃO", "fc augsburg": "AUGSBURG", "fc bayern munich": "FC BAYERN", "fc kln": "FC KÖLN", "fc shakhtar donetsk": "SHAKHTAR DONETSK",
    "fk bodo glimt": "BODØ/GLIMT",
    "havre athletic club": "LE HAVRE AC", "hull": "HULL CITY",
    "lecce": "US LECCE", "leeds united": "LEEDS UTD", "losc lille": "LILLE", "lyon": "O. LYONNAIS",
    "madrid cff women": "MADRID CFF", "man utd": "MANCHESTER UNITED", "man united": "MANCHESTER UNITED", "manchester utd": "MANCHESTER UNITED",
    "maritimo": "MARÍTIMO", "marseille": "O. MARSEILLE",
    "nacional da madeira": "CD NACIONAL", "newcastle united": "NEWCASTLE", "norwich": "NORWICH CITY",
    "ogc nice": "NICE",
    "paris saint germain": "PSG", "paris saint-germain": "PSG", "plymouth argyle": "PLYMOUTH", "preston north end": "PRESTON",
    "queens park rangers": "QPR",
    "rc celta": "CELTA", "rc deportivo": "DEPORTIVO", "rc lens": "LENS", "rc strasbourg alsace": "STRASBOURG ALSACE", "rcd espanyol de barcelona": "ESPANYOL",
    "real jaen cf": "REAL JAÉN", "real madrid castilla": "RM CASTILLA", "real madrid women": "REAL MADRID FEMENINO",
    "sabah baku": "SABAH FK", "sc freiburg": "FREIBURG", "sc paderborn 07": "PADERBORN 07", "sd huesca": "HUESCA", "sk slavia praha": "SLAVIA PRAHA",
    "sporting braga": "SC BRAGA", "stade brestois 29": "STADE BRESTOIS", "stade rennais fc": "RENNES", "sv 07 elversberg": "SV ELVERSBERG",
    "sv werder bremen": "WERDER BREMEN",
    "tottenham hotspur": "TOTTENHAM", "toulouse fc": "TOULOUSE", "tsg hoffenheim": "HOFFENHEIM",
    "venezia": "VENEZIA FC", "vfb stuttgart": "STUTTGART", "viking": "VIKING FK", "villarreal cf": "VILLARREAL",
    "west bromwich albion": "WEST BROM",
    "gales": "WALES",
    "northern ireland": "IRLANDA DEL NORTE",
    "republica irlanda": "IRELAND",
    "rumania": "ROMANIA",
}

MOTOR_SESSION_CANONICAL_MAP = {
    "qualification 1": "CLASIFICACIÓN",
    "qualification": "CLASIFICACIÓN",
    "qualifying": "CLASIFICACIÓN",
    "clasificacion": "CLASIFICACIÓN",
    "clasificaciones": "CLASIFICACIÓN",
    "race": "CARRERA",
    "carrera": "CARRERA",
    "sprint": "SPRINT",
}


# ============================================================================
# EXPRESIONES REGULARES Y DICCIONARIOS DE EXCLUSIÓN / SINÓNIMOS
# ============================================================================

REAL_MADRID_RE = rx(r" real madrid ", r" rm castilla ", r" r\.?\s*madrid ")
CASTILLA_RE = rx(r" real madrid castilla ", r" rm castilla ", r" castilla ")
YOUTH_BASKET_RE = rx(r" sub\s*[-]?\d+ ", r" junior ", r" cadete ", r" infantil ")
SPAIN_SELECTION_RE = rx(r"\bspain\b", r"\bespaña\b", r"\bespana\b")
FIBA_RE = rx(r"\bfiba\b")
WHEELCHAIR_TENNIS_RE = rx(
    r" tenis en silla ",
    r" silla de ruedas ",
    r" wheelchair tennis ",
    r" wheelchair ",
    r" cto de espana de tenis en silla ",
    r" campeonato de espana de tenis en silla ",
)

VOLLEYBALL_RE = rx(
    r" volleyball ", r" volley ", r" voleibol ", r" superliga de voleibol ",
    r" cv guaguas ", r" cv manacor ", r" cv teruel ", r" unicaja costa de almeria ",
    r" c\.?\s*v\.?\s+[a-z0-9]+"
)

EXCLUDED_SPORTS_RE = rx(
    r" hockey ", r" patines ", r" nfl ", r" cowboys ", r" packers ",
    r" balonmano ", r" asobal ", r" handball ", r" waterpolo ", r" rugby ", r" rutby ", r" rucby ", r" rubgy ",
    r" ehf ", r" ihf ", r" futsal ", r" futbol sala ", r" golf ", r" beisbol ", r" baseball ", r" wbsc ",
    r" padel ", r" padell ",
    r" badminton ", r" bwf ", r" cricket ", r" t20 ", r" list a ", r" emerging teams ",
    r" snooker ", r" darts ", r" dardos ", r" boxing ", r" ufc ", r" mma "
)

EXCLUDED_COMPETITIONS_RE = rx(
    r" national league ", r" vanarama national league ", r" liga u ",
    r" tercera ", r" 3[ªa]\s*(?:rfef|federacion|division|grupo) ", r" grupo 8 ", r" tercera federacion ",
    r" basketball champions league ", r" champions league americas ", r" basketball champions league americas ", r" bcl americas ", r" futsal champions ",
    r" leb oro ", r" liga espanola de baloncesto oro ", r" primera feb ",
    r" copa del rey (?:de )?(?:baloncesto|basket) ", r" copa acb ",
    r" tenis en silla(?: de ruedas)? ", r" wheelchair(?:\s+tennis)? ",
    r" 2\.?\s*bundesliga ", r" bundesliga\s*2(?:\s|$) ", r" 2nd\s*bundesliga ", r" zweite\s*bundesliga ", r" austrian\s*bundesliga ", r" austria\s*bundesliga ", r" serie a femminile ",
    r" laliga hypermotion ", r" segunda division ", r" hypermotion ",
    r" serie\s*a2 ", r" a2\s+basket ", r" pallacanestro ",
    r" brasil\s*[-–—]?\s*serie\s+a ",
    r" argentina ", r" torneo clausura ", r" torneo apertura ",
    r" liga profesional ", r" primera division argentina ",
    r" international cup ", r" eurocup ",
    r" hong kong open ", r" international league t20 ", r" emerging teams asia cup ",
    r" fia formula 2 ", r" formula 2 ", r" f2 ",
    r" challenger(?:\s|$) ",
    r" liga portugal\s*2(?:\s|$) ", r" liga portugal ii(?:\s|$) ",
    r" segunda liga(?:\s+portugal|\s+portuguesa)?(?:\s|$) ",
    r" portugal\s*2(?:\s|$) ",
    r" gcc champions league ", r" gcc champions ", r" gulf club champions ",
    r" benin ligue 1 "
)

SPANISH_TENNIS_PLAYERS_RE = rx(
    r" carlos alcaraz ", r" alcaraz ", r" alejandro davidovich ", r" davidovich ",
    r" cristina bucsa ", r" bucsa ", r" paula badosa ", r" badosa ", r" p\.?\s*badosa ",
    r" jaume munar ", r" munar ", r" rafael jodar ", r" r\.?\s*jodar ", r" jodar ",
    r" dani merida ", r" merida ", r" espana ", r" españa ", r" spain "
)

WTA_RE = re.compile(r" wta ", re.IGNORECASE)
WOMEN_RE = rx(r" femenina ", r" femenino ", r" frauen ", r" women ", r"\(f\) ", r"\(w\) ")
PRIMERA_RFEF_RE = rx(
    r" primera federacion ", r" primera rfef ", r" 1[ªa]\s*federacion ",
    r" spanish primera division rfef ", r" primera division rfef "
)
LALIGA_RE = rx(
    r" liga ea sports ", r" liga ea ", r" espana - la liga ", r" spanish la liga ",
    r" laliga(?![\s\-]*(?:hypermotion|smartbank|tv hypermotion|123)) ",
    r" la liga(?![\s\-]*(?:hypermotion|smartbank|tv hypermotion|123)) ",
    r" primera division de espana ", r" primera division espana "
)
BASKET_ALLOWED_COMPETITIONS_RE = rx(
    r" liga endesa ", r" acb ", r" euroliga ", r" euroleague ", r" euro league ",
    r" liga asociacion de clubs de baloncesto ", r" liga asociacion de clubs ",
    r" copa acb ", r" supercopa endesa ",
    r"(?<![a-z0-9])(?<!g )(?<!nba )nba(?![a-z0-9])(?!\s*(?:g\s*league|gleague|summer\s*league|2k|draft))",
    r"\bnational\s+basketball\s+association\b(?!\s+(?:g\s*league|gleague|summer\s*league|development\s*league))"
)

WOMEN_FOOTBALL_COMPETITIONS = (
    (rx(r" liga f ", r" primera division femenina ", r" primera division (?:\w+ ){0,6}femenino "), "Liga F"),
    (rx(r" copa de la reina "), "Copa de la Reina"),
    (rx(r" supercopa de espana femenina ", r" supercopa femenina "), "Supercopa de España Femenina"),
    (rx(r" women'?s champions league ", r" champions league femenina "), "UEFA Women's Champions League"),
)

TIME_RE = re.compile(r"\b\d{1,2}:\d{2}\b")
DATE_RE = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")

CLEAN_TV_RE = re.compile(
    r"\(ver en directo\)|\(ver gratis\)|\(acceder\)|\(ver\)|\(m\d+[^)]*\)|ver partido|acceder",
    re.IGNORECASE
)
EVENT_TEXT_RE = re.compile(r"[a-zA-Z0-9]")
TV_IDENTIFIERS_RE = rx(r"(?:m\+|movistar|dazn|channel|eurosport|rtve|laliga|teledeporte|tv|desport|disney\+?|videopass|prime video|amazon|à punt|mediaset|telecinco|be mad)")
CHANNEL_LINE_RE = rx(r" tennis channel ", r" orange tv ", r" channel\s*[-–—]\s*orange tv ", r" prime video ", r" à punt mèdia ", r" à punt ", r" mediaset infinity ", r" telecinco ", r" be mad ")
JUNK_RESIDUES_RE = rx(r"\(\s*(?:cataluña|catalunya|barcelona|país vasco|pais vasco|galicia|andalucía|andalucia)\s*\)", r"\(\s*(?:ver gratis|ver en directo|acceder|ver)\s*\)", r"\(\s*\d+\s*\)")
EVENT_CLEANUP_TRAIL_RE = re.compile(
    r"\s*-\s*(?:etb\s*[12](?:\s*\([^)]*\))?|betev[eé](?:\s*\([^)]*\))?|orange\s*f[uú]tbol\s*\d*|movistar[^\-]*|dazn[^\-]*|nba\s+league\s+pass|primera\s+federaci[oó]n(?:\s*\(\s*[mo]\d+(?:\s+[mo]\d+)*\s*\))?|\(\s*\d+(?:\s*y\s*\d+)?\s*\))\s*$",
    re.IGNORECASE
)

TENNIS_EVENT_RE = rx(
    r" tenis ", r" atp ", r" wta ", r" masters ", r" open ",
    r" itf ", r" torneo de ", r" united cup "
)
DAVIS_CUP_RE = rx(r" davis cup ", r" copa davis ", r" billie jean king cup ", r" united cup ")
GOLF_RE = rx(r" golf ")
NBA_RE = rx(
    r"(?<![a-z0-9])(?<!g )(?<!nba )nba(?![a-z0-9])(?!\s*(?:g\s*league|gleague|summer\s*league|2k|draft))",
    r"\bnational\s+basketball\s+association\b(?!\s+(?:g\s*league|gleague|summer\s*league|development\s*league))"
)
EUROLIGA_RE = rx(r" euroliga ", r" euroleague ", r" euro league ", r" eurila ")
BASKET_WOMEN_RE = rx(r"\(f\) ", r"\(w\) ")
COPA_DEL_REY_RE = rx(r" copa del rey ")
BASKET_CONTEXT_RE = rx(r" basket ", r" baloncesto ", r" acb ")
CHAMPIONS_RE = rx(r" uefa champions league ", r" champions league ")
CHAMPIONS_NON_FOOTBALL_RE = rx(r" basketball ", r" cl ", r" afc ", r" asia ", r" gcc ", r" gulf club ")
ENGLISH_PREMIER_CLUBS_RE = rx(
    r" arsenal ", r" aston villa ", r" bournemouth ", r" brentford ", r" brighton ",
    r" burnley ", r" chelsea ", r" coventry ", r" coventry city ", r" crystal palace ",
    r" everton ", r" fulham ", r" hull ", r" hull city ", r" ipswich ", r" leeds ",
    r" leicester ", r" liverpool ", r" luton ", r" manchester city ", r" man city ",
    r" manchester united ", r" manchester utd ", r" man utd ", r" man united ",
    r" newcastle ", r" nottingham forest ", r" sheffield united ", r" southampton ",
    r" sunderland ", r" tottenham ", r" spurs ", r" west ham ", r" wolverhampton ", r" wolves ",
    r" middlesbrough ", r" norwich ", r" norwich city ", r" watford ", r" west brom ",
    r" queens park rangers ", r" qpr ", r" blackburn ", r" preston ", r" millwall ",
    r" bristol city ", r" cardiff city ", r" swansea ", r" plymouth ", r" stoke "
)

PREMIER_RE = rx(
    r" inglaterra - premier league ",
    r" england - premier league ",
    r" english premier league ",
    r" barclays premier league ",
    r" premier league inglesa ",
    r" premier league de inglaterra ",
    r"(?<!\w\s)premier league(?!\s+(?:cup|2|ii|u21|u18|women|femenina|international))",
    r"(?<!\w\s)premier(?!\s+(?:division|league|cup|12|padel))"
)
SERIE_A_RE = rx(r"(?<!ligapro )(?<!brazilian )(?<!brasil )(?<!femminile )serie a(?!\s*(?:2|a2|ligapro|brazilian|brasil|femminile|basket|baloncesto|pallacanestro))")
BUNDESLIGA_RE = rx(r" bundesliga ", r" alemania - bundesliga ")
BUNDESLIGA_2_RE = rx(
    r"2\.?\s*bundesliga",
    r"bundesliga\s*2(?:\s|$)",
    r"2nd\s*bundesliga",
    r"zweite\s*bundesliga",
)
AUSTRIAN_BUNDESLIGA_RE = rx(
    r"austrian\s*bundesliga",
    r"austria\s*bundesliga",
    r"bundesliga\s*austria",
)
LIGUE1_RE = rx(
    r" francia - ligue 1 ",
    r" french ligue 1 ",
    r"(?<!benin )(?<!mauritania )(?<!mauritanian )(?<!algeria )(?<!algerian )(?<!tunisia )(?<!tunisian )(?<!morocco )(?<!moroccan )ligue 1(?!\s+(?:benin|mauritania|mauritanian|algeria|algerian|tunisia|tunisian|morocco|moroccan))"
)
EREDIVISIE_RE = rx(r" eredivisie ")
LIGA_PORTUGAL_RE = rx(
    r" liga portugal betclic ", r" portugal betclic ", r" betclic ",
    r" liga portugal(?!\s*(?:2|ii|b)(?:\s|$)) ",
    r" primeira liga(?!\s*(?:2|ii|b)(?:\s|$)) ",
    r" primeria liga(?!\s*(?:2|ii|b)(?:\s|$)) ",
    r" portuguese primeria liga(?!\s*(?:2|ii|b)(?:\s|$)) ",
    r" portuguese primeira liga(?!\s*(?:2|ii|b)(?:\s|$)) ",
    r" liga portugues[ae](?!\s+(?:sub\s*[-]?\d+|u\d+|2|ii|b|femenina|women)) "
)
WORLD_CUP_RE = rx(
    r"(?<!fiba )copa mundial(?!\s+sub\s*[-]?\d+|\s+u\d+|\s+femenina|\s+women)",
    r"(?<!fiba )mundial de la fifa(?!\s+sub\s*[-]?\d+|\s+u\d+|\s+femenina|\s+women)",
    r"(?<!fiba )(?<!u17\s)(?<!u20\s)(?<!u21\s)(?<!u23\s)(?<!sub17\s)(?<!sub20\s)(?<!sub21\s)(?<!sub23\s)(?<!womens\s)(?<!women\s)(?<!'s\s)world cup(?!\s+u\d+|\s+sub\s*[-]?\d+|\s+women)"
)
EUROCUP_RE = rx(r" eurocup ")
EURO_FINAL_RE = rx(r" eurocopa ", r" euro\s*20\d{2} ", r" euro\s*cup ")
NATIONS_LEAGUE_RE = rx(r" nations league ")

EXCLUDED_CHANNELS = {
    "* sin tv en directo *", "antel tv internacional", "aragón play", "aragón tv",
    "asobal tv", "atp tennis tv", "athletic-club.eus", "baloncesto tv",
    "baloncesto tv ppv", "barclays women's super league youtube", "be mad", "betevé", "betevé web",
    "beisbolplay", "canal 9 soria youtube", "cayotv youtube", "cmmplay",
    "concacaf youtube", "conmebol libertadores youtube", "dazn 1 bar(m148)", "dazn 1 bar", "dazn 2 bar(m149)",
    "dazn 2 bar", "deportes tvcanaria youtube", "eleventv youtube", "esport3 web",
    "esport3(cataluña)", "esport3", "etb1", "etb1(país vasco)", "etb2", "etb2(país vasco)",
    "f1 academy youtube", "fanatiz", "fanplay",
    "fanplay tv", "fanseat", "fc barcelona ppv youtube", "fff tv youtube", "fiba youtube",
    "flamengo tv youtube", "hbo max", "j.league international youtube", "la 7", "la 7 tv",
    "la ocho mediterráneo", "la xarxa+", "laliga tv bar", "laliga tv m2",
    "laliga tv m3", "laliga tv m4", "laliga tv m5", "laliga+ plus",
    "liga futve youtube", "ligafutve app", "lleida televisió", "m+ #vamos bar", "m+ #vamos bar 2",
    "m+ #vamos bar 2(308)", "m+ #vamos bar(307)", "m+ laliga hdr", "m+ laliga hdr2", "m+ laliga hdr(m440 o111)",
    "mediaset infinity", "motogp videopass", "movistar+ lite",
    "nwsl+", "onefootball", "onefootball ppv", "orange fútbol 1(107)",
    "orange fútbol 2(108)", "orange fútbol 3(109)", "popular tv murcia", "prosieben maxx(m+ astra)", "rcd deportivo tv youtube",
    "rcdeportivo tv youtube", "rcn nuestra tele", "red bull tv", "rfef tv youtube",
    "rfef.es", "rtve play", "sefutbol youtube", "sevilla fc +",
    "siroko tv", "tv 3", "tv footballclub(acceder)", "tv footballclub", "tv canaria",
    "tv galicia", "tv3(cataluña)", "tvg(galicia)", "tvg2", "tvg 2", "tvg2(galicia)", "tv footballclub ▾",
    "tvg", "tv5monde", "uefa tv", "uefa youtube",
    "win sports tv youtube", "wta tv", "web directo", "zapping internacional",
    "a-leagues youtube", "liga u youtube", "marca youtube", "german football youtube", "l1 max youtube",
    "the afc hub youtube", "hc eivissa youtube", "vinxtv youtube",
    "valencia cf youtube", "valencia cf app", "à punt", "à punt mèdia",
    "fip - international padel federation youtube", "fip youtube"
}


def channel_exclusion_key(channel: str) -> str:
    base = re.sub(r"\([^)]*\)", "", normalize_search_text(channel))
    return re.sub(r"[^a-z0-9]+", "", base)


EXCLUDED_CHANNEL_KEYS = {channel_exclusion_key(c) for c in EXCLUDED_CHANNELS}


def is_excluded_channel(channel: str) -> bool:
    key = channel_exclusion_key(channel)
    if not key:
        return True
    return key in EXCLUDED_CHANNEL_KEYS


COMPETITION_TERMS = (
    "liga", "primera", "segunda", "tercera", "federacion", "division", "grupo",
    "torneo", "serie a", "endesa", "bundesliga", "atp", "wta", "masters",
    "copa", "champions", "superbike", "eredivisie", "euroliga", "euroleague",
    "nba", "portugal", "portuguesa", "united cup",
)

EVENT_SIMILARITY_SYNONYMS = {
    "euroleague": "euroliga",
    "national basketball association": "nba",
    "french ligue 1": "ligue 1",
    "spanish la liga": "laliga ea sports",
    "spanish primera division de la liga de futbol femenino": "liga f",
    "spanish primera division rfef": "primera federacion",
    "espana - primera federacion": "primera federacion",
    "uefa women's champions league": "uefa womens champions league",
    "ax olimpia milano": "milano",
    "gales": "wales",
    "northern ireland": "irlanda del norte",
    "olimpia milano": "milano",
    "paris basketball": "paris",
    "republica irlanda": "ireland",
    "rumania": "romania",
    "saski baskonia": "baskonia",
    "winterthur fc barcelona": "barcelona",
}
