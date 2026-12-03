from datetime import datetime
from zoneinfo import ZoneInfo

TZ_NAME = "Europe/Madrid"
TZ = ZoneInfo(TZ_NAME)

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

REQUEST_TIMEOUT = 25

TAPLINK_FCTV_URL = "https://taplink.cc/fctvlink"
FUTBOLENLATV_URL = "https://futbolenlatv.es/"
SPORT_TV_GUIDE_URL = "https://sport-tv-guide.live/"
NUVIO_LIVE_URL = "https://nuviosports.xyz/"
CDN_LIVE_URL = "https://cdnlivetv.tv/"

TABS = [
    ("favoritos", "Favoritos"),
    ("madrugada", "Madrugada"),
    ("manana", "Mañana"),
    ("tarde", "Tarde"),
    ("noche", "Noche"),
    ("proximamente", "Próximamente"),
]

EXCLUDED_TITLE_KEYWORDS = [
    "previo",
    "previa",
    "warm up",
    "warmup",
]

FAVORITE_RULES = {
    "futbol": [
        "real madrid",
        "selección española",
        "seleccion espanola",
        "españa",
        "espana",
    ],
    "baloncesto": [
        "real madrid",
    ],
    "tenis": [
        "alcaraz",
        "badosa",
        "davidovich",
        "bucsa",
        "bucșa",
        "jodar",
        "jódar",
        "merida",
        "mérida",
    ],
    "motor": [
        "fórmula 1",
        "formula 1",
        "f1",
        "motogp",
        "indycar",
        "fórmula e",
        "formula e",
    ],
}

ALLOWED_SPORTS = {
    "FÚTBOL",
    "BALONCESTO",
    "TENIS",
    "MOTOR",
}


def now_madrid() -> datetime:
    return datetime.now(TZ)
