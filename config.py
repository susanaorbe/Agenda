"""Configuración centralizada de Agenda Deportiva (FUTBOLENLATV y FCTV33)."""

TIMEZONE_NAME = "Europe/Madrid"
ACTIVE_SOURCES = ("futbolenlatv", "fctv33")

EXCLUDED_CHANNELS = {
    "m+ laliga hdr",
    "m+ laliga hdr 2",
}

FUTBOLENLATV_PLATFORMS = {
    "prime_video": {
        "pc_url": "https://www.primevideo.com/",
        "mobile_pkg": "com.amazon.avod.thirdpartyclient",
        "firetv_pkg": "com.amazon.amazonvideo.livingroom",
    },
    "movistar_plus": {
        "pc_url": "https://ver.movistarplus.es/",
        "mobile_pkg": "es.plus.yomvi",
        "firetv_pkg": "com.movistarplus.androidtv",
    },
    "dazn": {
        "pc_url": "https://www.dazn.com/es-ES/welcome",
        "mobile_pkg": "com.dazn",
        "firetv_pkg": "com.dazn",
    },
}

FUTBOLENLATV_CHANNEL_PLATFORMS = {
    # Prime Video
    "amazon prime video": "prime_video",
    # Movistar+
    "movistar plus+": "movistar_plus",
    "m+ baloncesto": "movistar_plus",
    "m+ baloncesto 2": "movistar_plus",
    "m+ baloncesto 3": "movistar_plus",
    "m+ baloncesto 4": "movistar_plus",
    "m+ baloncesto 5": "movistar_plus",
    "m+ vamos": "movistar_plus",
    "m+ laliga": "movistar_plus",
    "m+ laliga 2": "movistar_plus",
    "m+ laliga 3": "movistar_plus",
    "m+ liga de campeones": "movistar_plus",
    "dazn 3": "movistar_plus",
    "dazn 4": "movistar_plus",
    # DAZN
    "dazn": "dazn",
    "dazn 1": "dazn",
    "dazn 2": "dazn",
    "dazn f1": "dazn",
    "dazn baloncesto": "dazn",
    "dazn baloncesto 2": "dazn",
    "dazn baloncesto 3": "dazn",
}

TEAM_DISPLAY_REPLACEMENTS = {
    "ANADOLU EFES SPORTS CLUB": "ANADOLU EFES ISTANBUL",
    "PAMESA VALENCIA": "VALENCIA BASKET",
    "FENERBAHE BEKO": "FENERBAHCE ISTANBUL",
    "FENERBAHCE BEKO": "FENERBAHCE ISTANBUL",
    "CRVENA ZVEZDA RED STAR": "CRVENA ZVEZDA MTS BELGRADE",
    "HAPOEL TEL AVIV": "HAPOEL TEL AVIV BC",
    "OLIMPIA MILANO": "AX OLIMPIA MILANO",
    "BAYERN MUNCHEN": "FC BAYERN BASKETBALL",
    "BAYERN MÜNCHEN": "FC BAYERN BASKETBALL",
    "REAL MADRID TEKA": "REAL MADRID BALONCESTO",
    "WINTERTHUR FC BARCELONA": "BARÇA BASKET",
    "SASKI BASKONIA": "BASKONIA",
    "MACCABI TEL AVIV": "MACCABI TEL AVIV BC",
    "VIRTUS PALLACANESTRO BOLOGNA": "VIRTUS BOLOGNA",
    "KK PARTIZAN": "BC PARTIZAN BEOGRAD",
    "TOTTENHAM HOTSPUR": "TOTTENHAM",
}

FAVORITE_FOOTBALL_KEYWORDS = (
    "real madrid",
    "real madrid femenino",
    "real madrid castilla",
    "espana",
    "españa",
    "seleccion espanola",
    "selección española",
)

FAVORITE_BASKETBALL_KEYWORDS = (
    "real madrid",
)

FAVORITE_TENNIS_KEYWORDS = (
    "alcaraz",
    "badosa",
    "davidovich",
    "bucsa",
    "bucșa",
    "jodar",
    "merida",
)

FAVORITE_MOTOR_KEYWORDS = (
    "formula 1",
    "fórmula 1",
    "f1",
    "motogp",
    "indycar",
    "formula e",
    "fórmula e",
)
