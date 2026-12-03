"""Reglas de normalización, filtrado de canales/eventos y detección de favoritos."""

import re
import unicodedata
from config import (
    EXCLUDED_CHANNELS,
    FAVORITE_BASKETBALL_KEYWORDS,
    FAVORITE_FOOTBALL_KEYWORDS,
    FAVORITE_MOTOR_KEYWORDS,
    FAVORITE_TENNIS_KEYWORDS,
    TEAM_DISPLAY_REPLACEMENTS,
)


def strip_accents(text: str) -> str:
    if not text:
        return ""
    return "".join(
        ch for ch in unicodedata.normalize("NFD", text)
        if unicodedata.category(ch) != "Mn"
    )


def clean_text(text: str) -> str:
    if not text:
        return ""
    return re.sub(r"\s+", " ", text).strip()


def normalize_key(text: str) -> str:
    cleaned = strip_accents(text or "").lower()
    cleaned = re.sub(r"[^a-z0-9]+", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def apply_team_display_replacements(text: str) -> str:
    if not text:
        return text
    result = text
    for old_name, new_name in sorted(
        TEAM_DISPLAY_REPLACEMENTS.items(),
        key=lambda kv: len(kv[0]),
        reverse=True,
    ):
        pattern = re.compile(r"(?<!\w)" + re.escape(old_name) + r"(?!\w)", flags=re.IGNORECASE)
        result = pattern.sub(new_name, result)
    return re.sub(r"\s{2,}", " ", result).strip()


def is_channel_excluded(channel_name: str) -> bool:
    norm = normalize_key(channel_name)
    return norm in {normalize_key(c) for c in EXCLUDED_CHANNELS}


def filter_channels(channels: list[str]) -> list[str]:
    result = []
    seen = set()
    for ch in channels or []:
        c = clean_text(ch)
        if not c or is_channel_excluded(c):
            continue
        k = normalize_key(c)
        if k not in seen:
            seen.add(k)
            result.append(c)
    return result


def is_excluded_noise_event(title: str) -> bool:
    norm = normalize_key(title)
    if not norm:
        return True
    if re.search(r"\b(previo|previa|warm up|warmup)\b", norm):
        return True
    return False


def classify_time_slot(time_24h: str) -> str:
    if not time_24h or ":" not in time_24h:
        return "tarde"
    try:
        parts = time_24h.split(":")
        hh = int(parts[0])
        mm = int(parts[1])
    except (ValueError, IndexError):
        return "tarde"
    total_mins = hh * 60 + mm
    if total_mins <= 419:
        return "madrugada"
    if total_mins <= 779:
        return "manana"
    if total_mins <= 1229:
        return "tarde"
    return "noche"


def event_similarity_key(sport_norm: str, competition: str, title: str) -> str:
    comp_norm = normalize_key(competition)
    core_title = re.sub(r"\b(vs|v|femenino|fem|sub\s*\d+|u\d+|resumen|repeticion|repetición)\b", " ", normalize_key(title))
    core_title = re.sub(r"\s+", " ", core_title).strip()
    return f"{normalize_key(sport_norm)}|{comp_norm}|{core_title}"


def is_favorite_futbolenlatv_event(sport_norm: str, competition: str, title: str) -> bool:
    haystack = f"{normalize_key(sport_norm)} {normalize_key(competition)} {normalize_key(title)}"
    s = normalize_key(sport_norm)
    if s in ("futbol", "football"):
        return any(normalize_key(kw) in haystack for kw in FAVORITE_FOOTBALL_KEYWORDS)
    if s in ("baloncesto", "basketball"):
        return any(normalize_key(kw) in haystack for kw in FAVORITE_BASKETBALL_KEYWORDS)
    if s in ("tenis", "tennis"):
        return any(normalize_key(kw) in haystack for kw in FAVORITE_TENNIS_KEYWORDS)
    if s in ("motor", "motorsport"):
        return any(normalize_key(kw) in haystack for kw in FAVORITE_MOTOR_KEYWORDS)
    return False
