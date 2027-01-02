from datetime import date
import re

from config import (
    BASKETBALL_TEAM_CANONICAL_MAP,
    BASKET_ALLOWED_COMPETITIONS_RE,
    BASKET_CONTEXT_RE,
    BASKET_WOMEN_RE,
    AUSTRIAN_BUNDESLIGA_RE,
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
    ENGLISH_PREMIER_CLUBS_RE,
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
    UNITED_CUP_RE,
    VOLLEYBALL_RE,
    WHEELCHAIR_TENNIS_RE,
    WOMEN_FOOTBALL_COMPETITIONS,
    WOMEN_RE,
    WORLD_CUP_RE,
    WTA_RE,
    DAVIS_CUP_RE,
    YOUTH_BASKET_RE,
    clean_channel_display_name,
    clean_time,
    contains_previo_or_previa,
    is_excluded_channel,
    normalize_search_text,
)


def _strip_parentheses_padded(text: str) -> str:
    """Devuelve texto normalizado y acolchado sin paréntesis para detectar etiquetas como (COPA DE LA REINA)."""
    norm = normalize_search_text(text)
    without_parens = re.sub(r"[()]+", " ", norm)
    collapsed = re.sub(r"\s+", " ", without_parens).strip()
    return f" {collapsed} "


def _is_basketball_context(competition_label: str, event_text: str = "") -> bool:
    """Determina si el contexto corresponde a baloncesto y no a fútbol u otro deporte."""
    comp_norm = normalize_search_text(competition_label)
    ev_norm = normalize_search_text(event_text)
    combined = f" {comp_norm} {ev_norm} ".strip()

    football_markers = (
        " uefa champions league ",
        " champions league ",
        " laliga ",
        " la liga ",
        " primera division ",
        " copa del rey ",
        " copa de la reina ",
        " liga f ",
        " premier league ",
        " serie a ",
        " bundesliga ",
        " ligue 1 ",
        " primeira liga ",
        " liga portugal ",
        " eurocopa ",
        " nations league ",
        " copa mundial ",
        " world cup ",
        " manchester city ",
        " manchester united ",
        " liverpool ",
        " arsenal ",
        " chelsea ",
        " tottenham ",
    )
    if any(m in f" {combined} " for m in football_markers) and not any(
        b in f" {combined} " for b in (" baloncesto ", " basketball ", " acb ", " euroliga ", " euroleague ", " nba ")
    ):
        return False

    if comp_norm in {"baloncesto", "basketball", "acb", "euroliga", "euroleague", "euro league", "nba", "liga endesa", "liga femenina de baloncesto"}:
        return True

    if BASKET_ALLOWED_COMPETITIONS_RE.search(f" {combined} ") or BASKET_CONTEXT_RE.search(f" {combined} "):
        return True

    return False


def clean_fctv_card_lines(lines: list[str] | None) -> list[str]:
    """Limpia líneas de tarjetas de FCTV33 (cuotas, horas, marcadores, cabeceras de país) antes de evaluar reglas."""
    cleaned: list[str] = []
    for raw in (lines or []):
        txt = re.sub(r"\s+", " ", str(raw or "")).strip().rstrip(":").strip()
        if not txt:
            continue
        norm = normalize_search_text(txt)
        if not norm:
            continue
        if norm in {"1 x 2", "1x2", "vs", "v", "en vivo", "en directo", "directo", "live"}:
            continue
        if re.fullmatch(r"\d{1,2}:\d{2}", txt):
            continue
        if re.fullmatch(r"\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?", txt):
            continue
        if re.fullmatch(r"\d+(?:[.,]\d+)?", txt):
            continue
        if re.fullmatch(r"\d+\s*[-–:]\s*\d+", txt):
            continue
        if txt.endswith(":") and len(norm.split()) <= 3:
            continue
        cleaned.append(txt)
    return cleaned


def normalize_competition_label(comp_text: str) -> str:
    """Normaliza nombres largos o variantes de competición a su etiqueta canónica (prioridad FUTBOLENLATV)."""
    raw = re.sub(r"\s+", " ", str(comp_text or "")).strip()
    if not raw:
        return ""
    norm = normalize_search_text(raw)

    if norm in COMPETITION_CANONICAL_MAP:
        return COMPETITION_CANONICAL_MAP[norm]

    norm_no_year = re.sub(r"\s+20\d{2}(?:[/-]\d{2,4})?$", "", norm).strip()
    if norm_no_year in COMPETITION_CANONICAL_MAP:
        return COMPETITION_CANONICAL_MAP[norm_no_year]

    if "liga portugal" in norm or "primeira liga" in norm or "primeria liga" in norm:
        return COMPETITION_CANONICAL_MAP["primeira liga"]

    return raw.upper()


def _normalize_motor_event_title(event_text: str) -> str:
    """Homogeneiza títulos de motor al estilo FUTBOLENLATV."""
    raw = re.sub(r"\s+", " ", str(event_text or "")).strip()
    if not raw:
        return ""

    norm_raw = normalize_search_text(raw)
    if "abu dhabi" in norm_raw and ("formula 1" in norm_raw or "f1" in norm_raw):
        session_label = ""
        for k, v in MOTOR_SESSION_CANONICAL_MAP.items():
            if re.search(rf"(?<![a-z0-9]){re.escape(k)}(?![a-z0-9])", norm_raw):
                session_label = v
                break
        if session_label:
            return f"FÓRMULA 1 - G.P. ABU DHABI (YAS MARINA) - {session_label}"

    return raw.upper()


def _strip_nba_round_prefix(event_text: str) -> str:
    """Elimina prefijos de ronda como '1/4 DE FINAL - ' en eventos de NBA."""
    cleaned = re.sub(
        r"^(?:1/4\s+de\s+final|cuartos\s+de\s+final|1/8\s+de\s+final|octavos\s+de\s+final|semifinales?|final)\s*[-–—:]\s*",
        "",
        str(event_text or "").strip(),
        flags=re.IGNORECASE,
    ).strip()
    return cleaned


def normalize_event_title(event_text: str, competition_label: str = "") -> str:
    """Homogeneiza nombres de equipos y eventos según contexto (prioridad FUTBOLENLATV)."""
    raw = re.sub(r"\s+", " ", str(event_text or "")).strip()
    if not raw:
        return ""

    comp_norm = normalize_search_text(competition_label)
    if comp_norm in {"formula 1", "f1", "motogp", "formula e", "indycar"}:
        return _normalize_motor_event_title(raw)

    if comp_norm == "nba":
        raw = _strip_nba_round_prefix(raw)
        if not raw:
            return ""

    alias_map = dict(TEAM_CANONICAL_MAP)
    if _is_basketball_context(competition_label, raw):
        alias_map.update(BASKETBALL_TEAM_CANONICAL_MAP)

    sorted_aliases = sorted(
        alias_map.items(),
        key=lambda item: len(normalize_search_text(item[0])),
        reverse=True,
    )

    parts = re.split(r"(\s+(?:vs\.?|v\.|-|–|—|/)\s+)", raw, flags=re.IGNORECASE)
    out_parts = []

    for part in parts:
        if re.fullmatch(r"\s*(?:vs\.?|v\.|-|–|—|/)\s*", part, flags=re.IGNORECASE):
            out_parts.append(" - " if "-" in part or "–" in part or "—" in part else part.strip().upper())
            continue

        part_clean = part.strip()
        if not part_clean:
            continue

        part_norm = normalize_search_text(part_clean)
        replaced = False
        for alias_raw, canonical_name in sorted_aliases:
            alias_norm = normalize_search_text(alias_raw)
            if not alias_norm:
                continue
            pattern = rf"(?<![a-z0-9]){re.escape(alias_norm)}(?![a-z0-9])"
            if re.search(pattern, part_norm):
                out_parts.append(canonical_name.upper())
                replaced = True
                break

        if not replaced:
            out_parts.append(part_clean.upper())

    joined = " ".join(out_parts)
    joined = re.sub(r"\s+-\s+", " - ", joined)
    joined = EVENT_CLEANUP_TRAIL_RE.sub("", joined).strip()
    joined = re.sub(r"\s+", " ", joined).strip()
    return joined


def parse_motor_event(blob: str, raw_tournament: str, text_lines: list[str]) -> tuple[str, str, bool]:
    blob_lower = normalize_search_text(blob)
    padded_motor_blob = f" {blob_lower} "
    if any(
        forbidden in padded_motor_blob
        for forbidden in [
            " academy ", " academie ", " moto2 ", " moto 2 ", " moto3 ", " moto 3 ",
            " motomini ", " moto mini ", " 160cc ", " rookies ", " supercars ",
            " formula 2 ", " fia formula 2 ", " f2 ",
        ]
    ):
        return ("", "", False)
    if any(junk in padded_motor_blob for junk in [" previo ", " post ", " rueda de prensa ", " podio ", " reportaje ", " warm up ", " warmup "]):
        return ("", "", False)
    if re.search(
        r"\b(?:libres|libre|treinos\s+livres|livres|free\s+practice|practice|fp\s*[1-3])\b",
        blob_lower,
    ):
        return ("", "", False)

    comp_name = ""
    if re.search(r"\bformula\s*1\b|\bf1\b", blob_lower):
        comp_name = "Fórmula 1"
    elif re.search(r"\bmotogp\b|\bmoto\s*gp\b", blob_lower):
        comp_name = "MotoGP"
    elif re.search(r"\bformula\s*e\b", blob_lower):
        comp_name = "Fórmula E"
    elif re.search(r"\bindy\s*car\b", blob_lower):
        comp_name = "Indycar"

    if not comp_name:
        return ("", "", False)

    ignored_motor_lines = {
        normalize_search_text(comp_name),
        "motor",
        "deportes de motor",
        "automovilismo",
        "motociclismo",
        "def",
    }
    cleaned_lines = clean_fctv_card_lines(text_lines)
    valid_lines = [
        l for l in cleaned_lines
        if normalize_search_text(l) not in ignored_motor_lines
        and not re.fullmatch(r"def(?:\s+match(?:\s+\d+)?)?", normalize_search_text(l))
    ]
    clean_desc = " - ".join(valid_lines).strip()
    clean_desc = re.sub(
        r"\s*-\s*(?:deportes\s+de\s+motor|motor|automovilismo|motociclismo)\s*$",
        "",
        clean_desc,
        flags=re.IGNORECASE,
    ).strip()
    clean_desc = EVENT_CLEANUP_TRAIL_RE.sub("", clean_desc).strip()

    if not clean_desc or clean_desc == "-":
        clean_desc = "Carrera"

    comp_prefix_re = re.compile(
        r"^(?:f[oó]rmula\s*1|f1|motogp|moto\s*gp|f[oó]rmula\s*e|indycar|indy\s*car)\s*-\s*",
        re.IGNORECASE,
    )
    if normalize_search_text(clean_desc) == normalize_search_text(comp_name):
        event_title = f"{comp_name} - Carrera"
    elif comp_prefix_re.match(clean_desc):
        event_title = clean_desc
    else:
        event_title = f"{comp_name} - {clean_desc}"
    clean_norm = normalize_search_text(event_title)

    if re.search(
        r"\b(?:libres|libre|treinos\s+livres|livres|free\s+practice|practice|fp\s*[1-3])\b",
        clean_norm,
    ):
        return ("", "", False)

    if comp_name == "Fórmula 1":
        allowed_f1_pats = (
            r"\bcarrera\b",
            r"\brace\b",
            r"\bclasificacion(?:es)?\b",
            r"\bqualifying\b",
            r"\bqualification\b",
            r"\bquali\b",
            r"\bsprint\b",
        )
        has_allowed_f1 = any(re.search(pat, clean_norm) for pat in allowed_f1_pats)
        if not has_allowed_f1:
            return ("", "", False)
        return (comp_name, normalize_event_title(event_title, comp_name), True)

    if comp_name == "MotoGP":
        if re.search(r"\bgala\b|\bawards?\b|\bceremonia\b|\bpremi[oa]s?\b", clean_norm):
            return ("", "", False)
        has_allowed_session = any(
            re.search(pat, clean_norm)
            for pat in (r"\bcarrera\b", r"\brace\b", r"\bsprint\b")
        )
        if not has_allowed_session:
            return ("", "", False)
        return (comp_name, normalize_event_title(event_title, comp_name), True)

    is_fav = any(k in clean_norm for k in ["carrera", "race", "sprint"])
    return (comp_name, normalize_event_title(event_title, comp_name), is_fav)


def _is_non_football_premier_event(padded_blob: str) -> bool:
    """Detecta torneos o eventos de otros deportes con la palabra 'premier' (ej. WBSC Premier 12)."""
    if re.search(r"\bwbsc\s+premier(?:\s+\d+)?\b", padded_blob):
        return True
    if " premier 12 " in padded_blob or re.search(r"\bpremier\s*12\b", padded_blob):
        return True
    non_football_tokens = (
        " beisbol ", " baseball ", " wbsc ", " softball ", " softbol ",
        " snooker ", " darts ", " dardos ", " badminton ", " squash ", " table tennis ", " tenis de mesa "
    )
    return any(tok in padded_blob for tok in non_football_tokens)


def _is_english_premier_league(padded_blob: str) -> bool:
    """Valida por lista blanca que una mención a 'Premier League' corresponda realmente a la liga inglesa."""
    if any(tok in padded_blob for tok in (" women ", " femenina ", " femenino ", " u21 ", " u18 ", " sub 21 ", " sub 18 ", " premier 2 ", " premier league 2 ", " premier league cup ", " international cup ", " asia trophy ")):
        return False
    explicit_england_markers = (
        " inglaterra - premier league ",
        " england - premier league ",
        " english premier league ",
        " barclays premier league ",
        " premier league inglesa ",
        " premier league de inglaterra ",
        " england premier league ",
    )
    if any(m in padded_blob for m in explicit_england_markers):
        return True
    if re.search(r"(?:^|\s)premier(?:\s+league)?(?:\s|$)", padded_blob):
        dotless_blob = re.sub(r"\s+", " ", re.sub(r"\.+", "", padded_blob))
        if ENGLISH_PREMIER_CLUBS_RE.search(dotless_blob):
            return True
    return False


def get_sport_and_competition(blob: str, raw_tournament: str, tv_blob: str, text_lines: list[str]) -> tuple[str, str, str, bool, bool, str, str]:
    padded_blob = f" {normalize_search_text(blob)} "
    unparenthesized_blob = _strip_parentheses_padded(blob)
    padded_tv = f" {normalize_search_text(tv_blob)} "

    if _is_non_football_premier_event(padded_blob):
        return ("", "", "", False, False, "", "")
    if re.search(r"\s-\s*b(?:\s|$)|\b(?:equipo\s+b|b\s+team|filial)\b", padded_blob) and not CASTILLA_RE.search(padded_blob):
        return ("", "", "", False, False, "", "")

    is_explicit_basketball = any(
        tok in padded_blob
        for tok in (
            " baloncesto ", " basketball ", " lega basket ",
            " pallacanestro ", " baskets ", " liga femenina de baloncesto "
        )
    )
    is_spain_basket = is_explicit_basketball and bool(SPAIN_SELECTION_RE.search(padded_blob))
    is_explicit_volleyball = any(
        tok in padded_blob
        for tok in (" volleyball ", " volley ", " voleibol ")
    ) or bool(VOLLEYBALL_RE.search(padded_blob))

    if is_explicit_volleyball and not is_explicit_basketball:
        return ("", "", "", False, False, "", "")
    if re.search(r"\b(?:serie\s*a2|a2\s+basket|pallacanestro)\b", padded_blob):
        return ("", "", "", False, False, "", "")

    if FIBA_RE.search(padded_blob) and not is_spain_basket:
        return ("", "", "", False, False, "", "")

    if EXCLUDED_SPORTS_RE.search(padded_blob) or "ehf tv" in padded_tv or "movistar golf" in padded_blob:
        return ("", "", "", False, False, "", "")
    competition_filter_blob = re.sub(r"\b[1-5]\s*[ªaº]?\s*(?:ronda|round)\b", " ", padded_blob, flags=re.IGNORECASE)
    if EXCLUDED_COMPETITIONS_RE.search(competition_filter_blob) and not is_spain_basket:
        return ("", "", "", False, False, "", "")

    blob_normalized = normalize_search_text(padded_blob)

    if DAVIS_CUP_RE.search(padded_blob):
        if GOLF_RE.search(padded_tv) or "movistar golf" in padded_blob:
            return ("", "", "", False, False, "", "")
        if not SPAIN_SELECTION_RE.search(padded_blob):
            return ("", "", "", False, False, "", "")
        comp = raw_tournament if raw_tournament and raw_tournament.lower() not in {"tenis", "atp", "wta", ""} else "Davis Cup"
        return ("Tenis", "🎾", comp, True, True, "", "tenis")

    if WHEELCHAIR_TENNIS_RE.search(padded_blob):
        return ("", "", "", False, False, "", "")

    if UNITED_CUP_RE.search(padded_blob):
        if GOLF_RE.search(padded_tv) or "movistar golf" in padded_blob:
            return ("", "", "", False, False, "", "")
        is_fav = bool(SPANISH_TENNIS_PLAYERS_RE.search(padded_blob) or SPAIN_SELECTION_RE.search(padded_blob))
        if not is_fav:
            return ("", "", "", False, False, "", "")
        comp = raw_tournament if raw_tournament and raw_tournament.lower() not in {"tenis", "atp", "wta", ""} else "United Cup"
        return ("Tenis", "🎾", comp, True, True, "", "tenis")

    if TENNIS_EVENT_RE.search(padded_blob):
        if GOLF_RE.search(padded_tv) or "movistar golf" in padded_blob:
            return ("", "", "", False, False, "", "")
        is_fav = bool(SPANISH_TENNIS_PLAYERS_RE.search(padded_blob))
        if not is_fav:
            return ("", "", "", False, False, "", "")
        tour = "WTA" if WTA_RE.search(padded_blob) else "ATP"
        comp = raw_tournament if raw_tournament and raw_tournament.lower() not in {"tenis", "atp", "wta", ""} else f"{tour} Tour"
        return ("Tenis", "🎾", comp, True, True, "", "tenis")

    if is_explicit_basketball or BASKET_ALLOWED_COMPETITIONS_RE.search(padded_blob):
        if " copa del rey " in padded_blob or " copa acb " in padded_blob:
            return ("", "", "", False, False, "", "")
        if any(
            ex in padded_blob
            for ex in (
                " primera feb ", " leb oro ", " liga espanola de baloncesto oro ",
                " liga femenina endesa ", " euroliga femenina ", " euroleague women ",
                " korean womens basketball league ", " china womens basketball association ",
                " fiba africa basketball league ", " womens basketball ", " women basketball "
            )
        ) or WOMEN_RE.search(padded_blob) or BASKET_WOMEN_RE.search(padded_blob):
            return ("", "", "", False, False, "", "")
        if is_spain_basket:
            comp_name = raw_tournament if raw_tournament and raw_tournament.lower() not in {"baloncesto", "basketball", ""} else (
                "FIBA Copa Mundial" if ("copa mundial" in padded_blob or "world cup" in padded_blob) else "Baloncesto FIBA"
            )
            return ("Baloncesto", "🏀", comp_name, True, True, "", "baloncesto_spain")
        if not BASKET_ALLOWED_COMPETITIONS_RE.search(padded_blob) and " liga femenina de baloncesto " not in padded_blob:
            return ("", "", "", False, False, "", "")
        if NBA_RE.search(padded_blob):
            comp_name = "NBA"
            comp_key = "nba"
        elif EUROLIGA_RE.search(padded_blob):
            comp_name = "EUROLIGA"
            comp_key = "euroliga"
        elif " liga femenina de baloncesto " in padded_blob:
            comp_name = "Liga Femenina de Baloncesto"
            comp_key = "ligaendesa"
        else:
            comp_name = "ACB"
            comp_key = "ligaendesa"
        is_fav = bool(
            REAL_MADRID_RE.search(padded_blob)
            and not YOUTH_BASKET_RE.search(padded_blob)
            and not WOMEN_RE.search(padded_blob)
            and not BASKET_WOMEN_RE.search(padded_blob)
        )
        return ("Baloncesto", "🏀", comp_name, is_fav, True, "", comp_key)

    if " copa de la reina " in unparenthesized_blob:
        if REAL_MADRID_RE.search(unparenthesized_blob):
            return ("Fútbol", "⚽", "Copa de la Reina", True, True, "", "other_football")
        return ("", "", "", False, False, "", "")

    if WOMEN_RE.search(padded_blob) or any(p.search(unparenthesized_blob) for p, _ in WOMEN_FOOTBALL_COMPETITIONS) or ("primera division f" in unparenthesized_blob):
        comp_match = None
        for pattern, name in WOMEN_FOOTBALL_COMPETITIONS:
            if pattern.search(unparenthesized_blob) or ("femenina" in unparenthesized_blob and name.lower() in unparenthesized_blob):
                comp_match = name
                break
        if not comp_match and ("primera division f" in unparenthesized_blob or "liga f" in unparenthesized_blob):
            comp_match = "Liga F"
        if comp_match and REAL_MADRID_RE.search(unparenthesized_blob):
            return ("Fútbol", "⚽", comp_match, True, True, "", "other_football")
        return ("", "", "", False, False, "", "")

    if PRIMERA_RFEF_RE.search(padded_blob) or "primera federacion" in padded_blob or "primera rfef" in padded_blob:
        if not CASTILLA_RE.search(padded_blob):
            return ("", "", "", False, False, "", "")
        return ("Fútbol", "⚽", "PRIMERA FEDERACIÓN", True, True, "", "other_football")

    if COPA_DEL_REY_RE.search(padded_blob) and not WOMEN_RE.search(padded_blob) and not BASKET_CONTEXT_RE.search(padded_blob):
        if REAL_MADRID_RE.search(padded_blob):
            return ("Fútbol", "⚽", "Copa del Rey", True, True, "", "copadelrey")
        return ("", "", "", False, False, "", "")

    non_uefa_champions_re = re.compile(
        r"\b(?:"
        r"caf|concacaf|afc|ofc|conmebol|libertadores|sudamericana|"
        r"championship|league\s+championship|efl\s+championship|"
        r"new\s+zealand|indonesian|indonesia|english|england|portuguese|portugal|"
        r"juniores|junior|u19|u18|u17|u20|u21|u23|sub\s*[-]?\d+|reserve|reserves|b\b"
        r")\b",
        re.IGNORECASE,
    )
    if (
        CHAMPIONS_RE.search(padded_blob)
        and not non_uefa_champions_re.search(padded_blob)
        and not WOMEN_RE.search(padded_blob)
        and not CHAMPIONS_NON_FOOTBALL_RE.search(padded_blob)
    ):
        is_fav = bool(REAL_MADRID_RE.search(padded_blob))
        return ("Fútbol", "⚽", "UEFA Champions League", is_fav, True, "", "champions")

    foreign_primera_markers = (
        "honduras", "bolivia", "bolivian", "paraguay", "paraguayan",
        "costa rica", "colombia", "chile", "peru", "ecuador", "uruguay",
        "mexico", "argentina", "venezuela", "guatemala", "el salvador", "panama",
        "nicaragua", "brazil", "brasil", "portugal", "francia", "france",
        "alemania", "germany", "italia", "italy", "inglaterra", "england"
    )
    has_primera_division_token = (
        " primera division " in padded_blob
        and not any(m in padded_blob for m in foreign_primera_markers)
        and any(sp_m in padded_blob for sp_m in ("espana", "espana -", "real madrid", "barcelona", "atletico", "sevilla", "betis", "valencia", "getafe", "villarreal", "athletic", "real sociedad", "laliga"))
    )
    if LALIGA_RE.search(padded_blob) or has_primera_division_token:
        is_fav = bool(REAL_MADRID_RE.search(padded_blob))
        return ("Fútbol", "⚽", "LaLiga EA Sports", is_fav, True, "", "laliga")

    if PREMIER_RE.search(padded_blob) and _is_english_premier_league(padded_blob):
        return ("Fútbol", "⚽", "Premier League", False, True, "", "premier")

    brazil_serie_a_markers = (
        " brasil ", " brazil ", " brasileirao ", " campeonato brasileiro ",
        " bragantino ", " rb bragantino ", " vasco ", " vasco da gama ",
        " botafogo ", " flamengo ", " palmeiras ", " corinthians ",
        " sao paulo ", " fluminense ", " gremio ", " internacional ",
        " cruzeiro ", " atletico mineiro ", " bahia ", " fortaleza ",
        " athletico paranaense ", " vitoria ", " juventude ", " cuiba ", " criciuma "
    )
    if SERIE_A_RE.search(padded_blob) and any(m in padded_blob for m in brazil_serie_a_markers):
        return ("", "", "", False, False, "", "")

    if SERIE_A_RE.search(padded_blob) and not ("brasil" in padded_blob or "serie a brasil" in padded_blob):
        return ("Fútbol", "⚽", "Serie A", False, True, "", "seriea")

    if BUNDESLIGA_2_RE.search(padded_blob) or AUSTRIAN_BUNDESLIGA_RE.search(padded_blob):
        return ("", "", "", False, False, "", "")

    if BUNDESLIGA_RE.search(padded_blob):
        return ("Fútbol", "⚽", "Bundesliga", False, True, "", "bundesliga")

    if LIGUE1_RE.search(padded_blob):
        return ("Fútbol", "⚽", "Ligue 1", False, True, "", "ligue1")

    if LIGA_PORTUGAL_RE.search(padded_blob):
        return ("Fútbol", "⚽", "Primeira Liga", False, True, "", "ligaportugal")

    has_spain_sel = bool(SPAIN_SELECTION_RE.search(padded_blob) or "espana" in blob_normalized)

    if WORLD_CUP_RE.search(padded_blob):
        if has_spain_sel:
            return ("Fútbol", "⚽", "Copa Mundial de la FIFA", True, True, "", "mundial")
        return ("", "", "", False, False, "", "")

    if EURO_FINAL_RE.search(padded_blob) and not EUROCUP_RE.search(padded_blob):
        if has_spain_sel:
            return ("Fútbol", "⚽", "Eurocopa", True, True, "", "eurocopa")
        return ("", "", "", False, False, "", "")

    if NATIONS_LEAGUE_RE.search(padded_blob):
        if has_spain_sel:
            return ("Fútbol", "⚽", "UEFA Nations League", True, True, "", "nationsleague")
        return ("", "", "", False, False, "", "")

    return ("", "", "", False, False, "", "")


def is_event_allowed_by_futbolenlatv_rules(
    sport_label: str,
    competition_label: str,
    event_title: str,
    raw_lines: list[str] | None = None,
) -> tuple[bool, bool, str, str, str, str, str]:
    """
    Evalúa si un evento y su competición son permitidos exactamente con las mismas reglas
    que FUTBOLENLATV para 'FÚTBOL', 'BALONCESTO', 'TENIS' y 'MOTOR'.
    Retorna: (allowed, is_fav, final_sport_label, final_icon, final_comp_label, final_event_title, comp_key)
    """
    cleaned_input_lines = clean_fctv_card_lines(raw_lines)
    lines = list(cleaned_input_lines)
    raw_comp = str(competition_label or "").strip()
    raw_ev = str(event_title or "").strip()

    if raw_ev and raw_ev not in lines:
        lines.insert(0, raw_ev)
    if raw_comp and raw_comp not in lines:
        lines.append(raw_comp)

    blob = normalize_search_text(f"{raw_comp} {raw_ev} {' '.join(lines)}")
    padded_blob = f" {blob} "

    sport_up = str(sport_label or "").strip().upper()
    if sport_up and sport_up not in {"FÚTBOL", "FUTBOL", "FOOTBALL", "BALONCESTO", "BASKETBALL", "TENIS", "TENNIS", "MOTOR", "DEPORTES DE MOTOR"}:
        return (False, False, "", "", "", "", "")
    if re.search(r"\b(?:serie\s*a2|a2\s+basket|pallacanestro)\b", padded_blob):
        return (False, False, "", "", "", "", "")

    if VOLLEYBALL_RE.search(padded_blob) and not any(
        b in padded_blob for b in (" acb ", " nba ", " euroliga ", " euroleague ", " liga endesa ")
    ):
        return (False, False, "", "", "", "", "")
    if WHEELCHAIR_TENNIS_RE.search(padded_blob):
        return (False, False, "", "", "", "", "")
    if _is_non_football_premier_event(padded_blob):
        return (False, False, "", "", "", "", "")
    if re.search(r"\bchallenger\b", blob) and sport_up in {"FÚTBOL", "FUTBOL", "FOOTBALL", ""}:
        return (False, False, "", "", "", "", "")
    if any(ex in padded_blob for ex in (" leb oro ", " liga espanola de baloncesto oro ", " primera feb ")):
        return (False, False, "", "", "", "", "")
    if sport_up in {"BALONCESTO", "BASKETBALL", ""} and (
        " copa del rey " in padded_blob or " copa acb " in padded_blob
    ):
        return (False, False, "", "", "", "", "")
    is_spain_basket_rule = (
        sport_up in {"BALONCESTO", "BASKETBALL", ""}
        and bool(SPAIN_SELECTION_RE.search(padded_blob))
        and any(k in blob for k in ("baloncesto", "basketball", "fiba", "copa mundial", "world cup", "eurobasket"))
    )
    if FIBA_RE.search(padded_blob) and not is_spain_basket_rule:
        return (False, False, "", "", "", "", "")
    if sport_up in {"BALONCESTO", "BASKETBALL"} and (
        "femenin" in blob or "women" in blob or " (f) " in padded_blob or " (w) " in padded_blob
    ):
        return (False, False, "", "", "", "", "")

    is_motor_candidate = sport_up in {"MOTOR", "DEPORTES DE MOTOR"} or any(
        k in blob
        for k in [
            "formula 1", "fórmula 1", "f1", "motogp",
            "formula e", "fórmula e", "indycar", "indy car",
            "automovilismo", "motociclismo", "motor",
        ]
    )

    if is_motor_candidate:
        motor_lines = cleaned_input_lines or ([raw_ev] if raw_ev else [])
        comp_name, motor_title, is_fav = parse_motor_event(blob, raw_comp, motor_lines)
        if not comp_name:
            return (False, False, "", "", "", "", "")
        comp_canon = normalize_competition_label(comp_name)
        return (
            True,
            bool(is_fav),
            "MOTOR",
            "🏆",
            comp_canon,
            normalize_event_title(motor_title, comp_canon),
            "motor",
        )

    sport, icon, competition, is_favorite, _, _, comp_key = get_sport_and_competition(
        blob, raw_comp, "", lines or [raw_ev]
    )
    if not sport:
        return (False, False, "", "", "", "", "")
    if sport_up in {"BALONCESTO", "BASKETBALL"} and sport.upper() != "BALONCESTO":
        return (False, False, "", "", "", "", "")

    comp_label = normalize_competition_label(competition or raw_comp)
    if sport.upper() == "FÚTBOL" and normalize_search_text(raw_comp) in {"primera division f", "primera division femenina", "liga f"}:
        comp_label = normalize_competition_label("LIGA F")
    norm_comp = normalize_search_text(comp_label)
    if norm_comp == "brasil serie a" or ("brasil" in norm_comp and "serie a" in norm_comp):
        return (False, False, "", "", "", "", "")

    if sport.upper() == "BALONCESTO" and raw_comp:
        norm_raw_comp = normalize_search_text(raw_comp)
        if norm_raw_comp in {
            "eurila", "euroliga", "euroleague", "euro league", "turkish airlines euroleague",
            "nba", "national basketball association", "liga endesa acb", "liga endesa", "acb"
        }:
            comp_label = normalize_competition_label(raw_comp)

    final_ev = raw_ev
    if comp_label:
        final_ev = re.sub(re.escape(comp_label), "", final_ev, flags=re.IGNORECASE)
    if raw_comp:
        final_ev = re.sub(re.escape(raw_comp), "", final_ev, flags=re.IGNORECASE)
    final_ev = re.sub(r"^[\s\-–—]+|[\s\-–—]+$", "", final_ev).strip()
    final_ev = EVENT_CLEANUP_TRAIL_RE.sub("", final_ev).strip()
    if not EVENT_TEXT_RE.search(final_ev):
        return (False, False, "", "", "", "", "")

    context_label = "BALONCESTO" if sport.upper() == "BALONCESTO" else comp_label
    return (
        True,
        bool(is_favorite),
        sport.upper(),
        icon,
        comp_label,
        normalize_event_title(final_ev, context_label),
        comp_key,
    )


def parse_row_elements(item) -> tuple[str, str, list[str], str, list[str]]:
    if item is None or not hasattr(item, "get_text"):
        return "", "", [], "", []

    raw_parts = [part.strip() for part in item.get_text("\n", strip=True).split("\n") if part.strip()]
    if not 3 <= len(raw_parts) <= 30:
        return "", "", [], "", []

    text_full = " | ".join(raw_parts)
    time_match = TIME_RE.search(text_full)
    time_clean = clean_time(time_match.group(0)) if time_match else ""

    if not time_clean:
        return "", "", [], "", []

    channels: list[str] = []
    channel_keys = set()
    text_lines = []

    for part in raw_parts:
        part = JUNK_RESIDUES_RE.sub("", part).strip()
        if not part:
            continue

        part_lower = normalize_search_text(part)
        if TIME_RE.fullmatch(part) or part_lower in {"ver partido", "directo", "(ver en directo)", "ver gratis", "(ver)", "acceder", "(acceder)"}:
            continue
        if re.fullmatch(r"[\s,.|;:/-]*", part):
            continue
        if re.fullmatch(r"\(?[mo]\+?\d+.*\)?", part_lower):
            continue

        is_primera_federacion_channel = part_lower == "primera federacion"
        is_laliga_competition = "laliga" in part_lower and not any(token in part_lower for token in (" tv", "m+", "movistar", "dazn"))
        is_tennis_tv_channel = bool(re.fullmatch(r"(?:atp|wta)\s+tennis\s+tv", part_lower))

        looks_like_channel = (
            is_primera_federacion_channel
            or is_tennis_tv_channel
            or (TV_IDENTIFIERS_RE.search(part) and not is_laliga_competition)
            or CHANNEL_LINE_RE.search(part_lower)
            or any(term in part_lower for term in (
                "m+", "dazn", "youtube", "fanatiz", "onefootball",
                "siroko", "tv footballclub", "aragon tv", "aragon play",
                "cmmplay", "etb1", "beteve", "tvg", "tv3", "esport3", "hbo max", "ehf tv", "videopass", "prime video", "amazon", "à punt", "rcn", "beisbolplay", "app",
                "mediaset", "telecinco", "be mad"
            ))
        )
        if looks_like_channel:
            clean_part = CLEAN_TV_RE.sub("", part).strip()
            clean_part = JUNK_RESIDUES_RE.sub("", clean_part).strip()
            clean_part = re.sub(r"\(m\d+[^)]*\)", "", clean_part, flags=re.IGNORECASE).strip()
            clean_part = re.sub(r"\s*\([^)]*\)", "", clean_part).strip()

            sub_parts = re.split(r"[,|\n]+", clean_part)
            for channel in sub_parts:
                channel = channel.strip().rstrip(":").strip()
                channel = clean_channel_display_name(channel)
                channel_lower = normalize_search_text(channel)

                if (
                    channel
                    and not is_excluded_channel(channel)
                    and normalize_search_text(channel) not in channel_keys
                    and not re.fullmatch(r"\(?[mo]\+?\d+.*\)?", channel_lower)
                    and channel_lower not in {"acceder", "(acceder)", "ver en directo"}
                ):
                    channels.append(channel)
                    channel_keys.add(normalize_search_text(channel))
            continue

        text_lines.append(part)

    if not text_lines or not channels:
        return "", "", [], "", []

    tournament_candidates = []
    matchup_candidates = []
    for part in text_lines:
        part_lower = normalize_search_text(part)
        is_competition_line = any(term in part_lower for term in COMPETITION_TERMS)
        has_match_separator = bool(
            re.search(r"\s+-\s+|\s+vs\.?\s+|\s+v\.\s+", part, re.IGNORECASE)
            or re.search(r"\s\(f\)\s*-\s*", part, re.IGNORECASE)
        )
        is_primera_federacion_group = bool(
            re.search(r"primera\s+federaci[oó]n", part_lower)
            and re.search(r"\bgrupo\s*\d+\b", part_lower)
            and not re.search(r"\bvs\.?\b|\bv\.\b", part_lower)
        )
        if is_primera_federacion_group or (is_competition_line and not has_match_separator):
            tournament_candidates.append(part)
        else:
            matchup_candidates.append(part)

    if tournament_candidates:
        valid_tournaments = [
            t for t in tournament_candidates
            if normalize_search_text(t) not in {
                "fase de grupos", "jornada", "cuartos de final", "semifinales", "final", "ida", "vuelta"
            }
        ]
        tournament = valid_tournaments[0] if valid_tournaments else tournament_candidates[0]
        event_lines = [part for part in matchup_candidates if part != tournament]
    else:
        tournament = text_lines[0]
        event_lines = text_lines[1:]

    matchup = " - ".join(event_lines) if event_lines else tournament
    matchup = EVENT_CLEANUP_TRAIL_RE.sub("", matchup).strip()

    if contains_previo_or_previa(tournament, matchup, *text_lines):
        return "", "", [], "", []

    return time_clean, matchup, channels, tournament, text_lines


def event_similarity_key(x):
    comp_norm = normalize_search_text(normalize_competition_label(x.get("competicion", "")))
    ev_norm = normalize_search_text(normalize_event_title(x.get("evento", ""), comp_norm))

    for k, v in EVENT_SIMILARITY_SYNONYMS.items():
        comp_norm = comp_norm.replace(k, v)
        ev_norm = ev_norm.replace(k, v)

    for w in [" vs ", " - ", "fc", "bc", "basket", "club", "mts", "red", "star"]:
        ev_norm = ev_norm.replace(w, " ")

    ev_core = " ".join(sorted(set([w for w in ev_norm.split() if len(w) > 2])))
    ev_date = x.get("date_obj") or date.min
    return (ev_date, x.get("hora", ""), comp_norm, ev_core)
