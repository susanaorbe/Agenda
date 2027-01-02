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

_DATE_TAIL_RE = re.compile(r"\b\d{1,2}\s+\d{4}\b|\b20\d{2}\b")
_STOPWORDS_MERGE = {
    "fc", "cf", "bc", "cd", "sc", "ac", "as", "fk", "sk", "bk", "sv",
    "club", "basket", "baloncesto", "futbol", "football", "de", "del", "la", "el",
    "los", "las", "ud", "at", "atletico", "real", "equipo", "01", "2027",
}
_NO_SPACE_COMPETITION_TOKENS = {
    "laliga", "euroliga", "euroleague", "nba", "acb", "ligaf", "premier",
    "bundesliga", "seriea", "ligue1", "eredivisie", "primeiraliga",
}


def _pad_match_text(text: str) -> str:
    norm = normalize_search_text(text)
    return f" {norm} " if norm else " "


def _canonical_from_map(value: str, mapping: dict[str, str], strip_comp_tokens: bool = False) -> str:
    norm = normalize_search_text(value)
    if not norm:
        return ""
    if norm in mapping:
        return mapping[norm]
    if strip_comp_tokens:
        compact = re.sub(r"[^a-z0-9]+", "", norm)
        for key, target in mapping.items():
            key_compact = re.sub(r"[^a-z0-9]+", "", normalize_search_text(key))
            if compact and compact == key_compact:
                return target
            if compact in _NO_SPACE_COMPETITION_TOKENS and compact == key_compact:
                return target
    return str(value or "").strip()


def normalize_competition_label(label: str) -> str:
    raw = str(label or "").strip()
    if not raw:
        return ""
    mapped = _canonical_from_map(raw, COMPETITION_CANONICAL_MAP, strip_comp_tokens=True)
    if mapped != raw:
        return mapped
    return raw.upper()


def _strip_nba_round_prefix(title: str) -> str:
    return re.sub(r"^(?:nba\s+)?(?:ronda|round|juego|game)\s*\d+\s*[-–—:]\s*", "", title, flags=re.IGNORECASE).strip()


def _strip_parentheses_padded(text: str) -> str:
    return re.sub(r"\([^)]*\)", " ", str(text or ""))


def _normalize_motor_event_title(title: str) -> str:
    txt = str(title or "").strip()
    if not txt:
        return ""
    norm = normalize_search_text(txt)
    for k, v in MOTOR_SESSION_CANONICAL_MAP.items():
        if norm == k:
            return v
    return txt.upper()


def normalize_event_title(title: str, competition_label: str = "") -> str:
    txt = _strip_nba_round_prefix(str(title or "").strip())
    if not txt:
        return ""
    comp_norm = normalize_search_text(competition_label)
    if "motor" in comp_norm or "formula" in comp_norm or "motogp" in comp_norm:
        return _normalize_motor_event_title(txt)

    parts = re.split(r"\s+-\s+|\s+vs\.?\s+", txt, flags=re.IGNORECASE)
    if len(parts) == 2:
        left = _canonical_from_map(parts[0], BASKETBALL_TEAM_CANONICAL_MAP)
        if left == parts[0].strip():
            left = _canonical_from_map(parts[0], TEAM_CANONICAL_MAP)
        right = _canonical_from_map(parts[1], BASKETBALL_TEAM_CANONICAL_MAP)
        if right == parts[1].strip():
            right = _canonical_from_map(parts[1], TEAM_CANONICAL_MAP)
        return f"{left.upper()} - {right.upper()}"
    return txt.upper()


def clean_fctv_card_lines(lines: list[str]) -> list[str]:
    cleaned = []
    for line in lines or []:
        s = CLEAN_TV_RE.sub("", str(line or "")).strip()
        s = JUNK_RESIDUES_RE.sub("", s).strip()
        if s and EVENT_TEXT_RE.search(s):
            cleaned.append(s)
    return cleaned


def parse_row_elements(element) -> tuple[str, str, list[str], str, list[str]]:
    text_lines = [
        line.strip()
        for line in element.get_text("\n", strip=True).splitlines()
        if line.strip()
    ]
    time_clean = ""
    event_str = ""
    tournament = ""
    channels: list[str] = []

    for line in text_lines:
        if not time_clean:
            m = TIME_RE.search(line)
            if m:
                time_clean = clean_time(m.group(0))
                continue
        if is_excluded_channel(line):
            continue
        if CHANNEL_LINE_RE.search(_pad_match_text(line)) or TV_IDENTIFIERS_RE.search(_pad_match_text(line)):
            disp = clean_channel_display_name(line)
            if disp and not is_excluded_channel(disp) and disp not in channels:
                channels.append(disp)
            continue
        if any(term in normalize_search_text(line) for term in COMPETITION_TERMS) and not tournament:
            tournament = line
            continue
        if not event_str:
            event_str = EVENT_CLEANUP_TRAIL_RE.sub("", line).strip()

    return time_clean, event_str, channels, tournament, text_lines


def _is_basketball_context(blob: str, tournament: str = "") -> bool:
    padded = _pad_match_text(f"{blob} {tournament}")
    if COPA_DEL_REY_RE.search(padded) and BASKET_CONTEXT_RE.search(padded):
        return True
    return bool(
        NBA_RE.search(padded)
        or EUROLIGA_RE.search(padded)
        or BASKET_ALLOWED_COMPETITIONS_RE.search(padded)
    )


def _is_english_premier_league(blob: str, tournament: str = "") -> bool:
    padded = _pad_match_text(f"{blob} {tournament}")
    if PREMIER_RE.search(padded):
        return True
    return bool(ENGLISH_PREMIER_CLUBS_RE.search(padded) and not _is_basketball_context(blob, tournament))


def _is_non_football_premier_event(blob: str) -> bool:
    padded = _pad_match_text(blob)
    return bool(TENNIS_EVENT_RE.search(padded) or GOLF_RE.search(padded))


def _is_spanish_tennis_favorite(blob: str) -> bool:
    padded = _pad_match_text(blob)
    return bool(SPANISH_TENNIS_PLAYERS_RE.search(padded) and not WHEELCHAIR_TENNIS_RE.search(padded))


def parse_motor_event(blob: str, tournament: str, text_lines: list[str]) -> tuple[str, str, bool]:
    padded = _pad_match_text(f"{blob} {tournament}")
    if EXCLUDED_COMPETITIONS_RE.search(padded):
        return "", "", False
    if "warm up" in padded or "warmup" in padded or "libre" in padded or "practice" in padded:
        return "", "", False

    is_f1 = bool(re.search(r"\b(?:f1|formula\s*1)\b", padded))
    is_motogp = bool(re.search(r"\bmotogp\b", padded))
    is_indy = bool(re.search(r"\bindycar\b", padded))
    is_fe = bool(re.search(r"\bformula\s*e\b", padded))
    if not (is_f1 or is_motogp or is_indy or is_fe):
        return "", "", False

    is_sprint = "sprint" in padded
    is_quali = bool(re.search(r"\b(?:qualifying|qualification|clasificacion)\b", padded))
    is_race = bool(re.search(r"\b(?:race|carrera|gp|gran premio)\b", padded))

    if is_sprint and (is_f1 or is_motogp):
        session = "SPRINT"
    elif is_quali and is_f1:
        session = "CLASIFICACIÓN"
    elif is_race and (is_f1 or is_motogp or is_indy or is_fe):
        session = "CARRERA"
    else:
        return "", "", False

    comp_name = "FORMULA 1" if is_f1 else ("MOTOGP" if is_motogp else ("INDYCAR" if is_indy else "FORMULA E"))
    title = text_lines[0] if text_lines else session
    return comp_name, title, True


def get_sport_and_competition(blob: str, tournament: str, tv_blob: str, text_lines: list[str]):
    padded = _pad_match_text(f"{blob} {tournament}")

    if VOLLEYBALL_RE.search(padded) or EXCLUDED_SPORTS_RE.search(padded):
        return None, "", "", False, False, "", ""
    if EXCLUDED_COMPETITIONS_RE.search(padded):
        return None, "", "", False, False, "", ""
    if WHEELCHAIR_TENNIS_RE.search(padded):
        return None, "", "", False, False, "", ""

    # Tenis
    if TENNIS_EVENT_RE.search(padded) or WTA_RE.search(padded) or DAVIS_CUP_RE.search(padded):
        comp = "WTA" if WTA_RE.search(padded) else ("ATP" if " atp " in padded else "TENIS")
        is_fav = _is_spanish_tennis_favorite(padded)
        return "TENIS", "🎾", comp, is_fav, True, "", "tenis"

    # Baloncesto
    if _is_basketball_context(blob, tournament):
        if COPA_DEL_REY_RE.search(padded) and BASKET_CONTEXT_RE.search(padded):
            return None, "", "", False, False, "", ""
        if YOUTH_BASKET_RE.search(padded) or FIBA_RE.search(padded):
            return None, "", "", False, False, "", ""
        comp = "NBA" if NBA_RE.search(padded) else ("EUROLIGA" if EUROLIGA_RE.search(padded) else "LIGA ENDESA")
        is_fav = bool(REAL_MADRID_RE.search(padded) and not BASKET_WOMEN_RE.search(padded) and not YOUTH_BASKET_RE.search(padded))
        return "BALONCESTO", "🏀", comp, is_fav, True, "", "baloncesto"

    # Fútbol femenino
    if WOMEN_RE.search(padded):
        comp_label = "FÚTBOL FEMENINO"
        for pattern, label in WOMEN_FOOTBALL_COMPETITIONS:
            if pattern.search(padded):
                comp_label = label
                break
        is_fav = bool(REAL_MADRID_RE.search(padded) or (SPAIN_SELECTION_RE.search(padded) and " seleccion " in padded))
        return "FÚTBOL", "⚽", comp_label, is_fav, True, "", "futbol_fem"

    # Primera RFEF: solo Real Madrid Castilla
    if PRIMERA_RFEF_RE.search(padded):
        if not CASTILLA_RE.search(padded):
            return None, "", "", False, False, "", ""
        return "FÚTBOL", "⚽", "PRIMERA FEDERACIÓN", True, True, "", "primera_rfef"

    # Competiciones de fútbol permitidas
    comp_key = ""
    comp_label = ""
    if LALIGA_RE.search(padded):
        comp_key, comp_label = "laliga", "LALIGA EA SPORTS"
    elif CHAMPIONS_RE.search(padded) and not CHAMPIONS_NON_FOOTBALL_RE.search(padded):
        comp_key, comp_label = "champions", "CHAMPIONS LEAGUE"
    elif COPA_DEL_REY_RE.search(padded):
        comp_key, comp_label = "copa_rey", "COPA DEL REY"
    elif WORLD_CUP_RE.search(padded):
        comp_key, comp_label = "mundial", "COPA DEL MUNDO"
    elif EURO_FINAL_RE.search(padded) and not EUROCUP_RE.search(padded):
        comp_key, comp_label = "eurocopa", "EUROCOPA"
    elif NATIONS_LEAGUE_RE.search(padded):
        comp_key, comp_label = "nations", "NATIONS LEAGUE"
    elif _is_english_premier_league(blob, tournament) and not _is_non_football_premier_event(blob):
        comp_key, comp_label = "premier", "PREMIER LEAGUE"
    elif BUNDESLIGA_RE.search(padded) and not BUNDESLIGA_2_RE.search(padded) and not AUSTRIAN_BUNDESLIGA_RE.search(padded):
        comp_key, comp_label = "bundesliga", "BUNDESLIGA"
    elif SERIE_A_RE.search(padded):
        comp_key, comp_label = "serie_a", "SERIE A"
    elif LIGUE1_RE.search(padded):
        comp_key, comp_label = "ligue1", "LIGUE 1"
    elif LIGA_PORTUGAL_RE.search(padded):
        comp_key, comp_label = "portugal", "LIGA PORTUGAL"
    elif EREDIVISIE_RE.search(padded):
        comp_key, comp_label = "eredivisie", "EREDIVISIE"
    else:
        return None, "", "", False, False, "", ""

    is_fav = bool(REAL_MADRID_RE.search(padded) or (SPAIN_SELECTION_RE.search(padded) and comp_key in {"mundial", "eurocopa", "nations"}))
    return "FÚTBOL", "⚽", comp_label, is_fav, True, "", comp_key


def is_event_allowed_by_futbolenlatv_rules(ev: dict) -> bool:
    sport = str(ev.get("deporte") or "").upper()
    blob = normalize_search_text(f"{ev.get('evento', '')} {ev.get('competicion', '')}")
    if sport == "MOTOR":
        comp_name, _, ok = parse_motor_event(blob, ev.get("competicion", ""), [ev.get("evento", "")])
        return bool(comp_name and ok)
    s, _, _, _, _, _, _ = get_sport_and_competition(blob, ev.get("competicion", ""), "", [ev.get("evento", "")])
    return bool(s)


def event_similarity_key(ev: dict) -> tuple:
    ev_date = ev.get("date_obj") or date.min
    hora = str(ev.get("hora") or "")
    sport = str(ev.get("deporte") or "")
    comp = str(ev.get("competicion") or "")
    evento = str(ev.get("evento") or "")
    return (ev_date, hora, sport, comp, evento)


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