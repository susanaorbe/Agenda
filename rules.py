from datetime import date
import re

from config import (
    AUSTRIAN_BUNDESLIGA_RE,
    BASKETBALL_TEAM_CANONICAL_MAP,
    BASKET_ALLOWED_COMPETITIONS_RE,
    BASKET_CONTEXT_RE,
    BASKET_WOMEN_RE,
    BUNDESLIGA_2_RE,
    BUNDESLIGA_RE,
    CASTILLA_RE,
    CHAMPIONS_NON_FOOTBALL_RE,
    CHAMPIONS_RE,
    CHANNEL_LINE_RE,
    CLEAN_TV_RE,
    COMPETITION_CANONICAL_MAP,
    COMPETITION_TERMS,
    COPA_DEL_REY_RE,
    DAVIS_CUP_RE,
    ENGLISH_PREMIER_CLUBS_RE,
    EREDIVISIE_RE,
    EUROCUP_RE,
    EUROLIGA_RE,
    EURO_FINAL_RE,
    EVENT_CLEANUP_TRAIL_RE,
    EVENT_SIMILARITY_SYNONYMS,
    EVENT_TEXT_RE,
    EXCLUDED_COMPETITIONS_RE,
    EXCLUDED_SPORTS_RE,
    FIBA_RE,
    GOLF_RE,
    JUNK_RESIDUES_RE,
    LALIGA_RE,
    LIGA_PORTUGAL_RE,
    LIGUE1_RE,
    MOTOR_SESSION_CANONICAL_MAP,
    NATIONS_LEAGUE_RE,
    NBA_RE,
    PREMIER_RE,
    PRIMERA_RFEF_RE,
    REAL_MADRID_RE,
    SERIE_A_RE,
    SPAIN_SELECTION_RE,
    SPANISH_TENNIS_PLAYERS_RE,
    TEAM_CANONICAL_MAP,
    TENNIS_EVENT_RE,
    TIME_RE,
    TV_IDENTIFIERS_RE,
    VOLLEYBALL_RE,
    WHEELCHAIR_TENNIS_RE,
    WOMEN_FOOTBALL_COMPETITIONS,
    WOMEN_RE,
    WORLD_CUP_RE,
    WTA_RE,
    YOUTH_BASKET_RE,
    clean_channel_display_name,
    clean_time,
    contains_previo_or_previa,
    is_excluded_channel,
    normalize_search_text,
)

# Reutiliza exactamente las funciones de reglas de rules_5.py
from rules_5 import (  # noqa: F401
    _is_basketball_context,
    _is_english_premier_league,
    _is_non_football_premier_event,
    _is_spanish_tennis_favorite,
    _normalize_motor_event_title,
    _strip_nba_round_prefix,
    _strip_parentheses_padded,
    clean_fctv_card_lines,
    event_similarity_key,
    get_sport_and_competition,
    is_event_allowed_by_futbolenlatv_rules,
    normalize_competition_label,
    normalize_event_title,
    parse_motor_event,
    parse_row_elements,
)

_DATE_TAIL_RE = re.compile(r"\b\d{1,2}\s+\d{4}\b|\b20\d{2}\b")
_STOPWORDS_MERGE = {
    "fc", "cf", "bc", "cd", "sc", "ac", "as", "fk", "sk", "bk", "sv",
    "club", "basket", "baloncesto", "futbol", "football", "de", "del", "la", "el",
    "los", "las", "ud", "at", "atletico", "real", "equipo", "01", "2027",
}


def event_merge_key(ev: dict) -> tuple:
    ev_date = ev.get("date_obj") or date.min
    hora = str(ev.get("hora") or "").strip()
    comp_norm = normalize_search_text(normalize_competition_label(ev.get("competicion", "")))
    title_norm = normalize_search_text(normalize_event_title(ev.get("evento", ""), comp_norm))
    title_norm = _DATE_TAIL_RE.sub(" ", title_norm)
    for k, v in EVENT_SIMILARITY_SYNONYMS.items():
        comp_norm = comp_norm.replace(k, v)
        title_norm = title_norm.replace(k, v)
    tokens = sorted(
        t for t in re.split(r"[^a-z0-9]+", title_norm)
        if len(t) > 1 and t not in _STOPWORDS_MERGE
    )
    return (ev_date, hora, comp_norm, " ".join(tokens))