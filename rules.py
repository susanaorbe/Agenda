from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from config import ALLOWED_SPORTS, EXCLUDED_TITLE_KEYWORDS, FAVORITE_RULES, TZ


def normalize_text(text: str) -> str:
    if not text:
        return ""
    text = text.strip().lower()
    replacements = {
        "á": "a",
        "é": "e",
        "í": "i",
        "ó": "o",
        "ú": "u",
        "ü": "u",
        "ñ": "n",
        "ș": "s",
        "ş": "s",
        "ț": "t",
        "ţ": "t",
    }
    for src, dst in replacements.items():
        text = text.replace(src, dst)
    text = re.sub(r"\s+", " ", text)
    return text


def normalize_sport(sport: str) -> str:
    s = normalize_text(sport)
    if any(k in s for k in ("futbol", "football", "soccer")):
        return "FÚTBOL"
    if any(k in s for k in ("baloncesto", "basketball", "basket")):
        return "BALONCESTO"
    if any(k in s for k in ("tenis", "tennis")):
        return "TENIS"
    if any(k in s for k in ("motor", "formula", "f1", "motogp", "indycar", "racing", "motorsport")):
        return "MOTOR"
    return sport.strip().upper() if sport else ""


def is_allowed_sport(sport: str) -> bool:
    return normalize_sport(sport) in ALLOWED_SPORTS


def is_excluded_title(title: str) -> bool:
    norm = normalize_text(title)
    if not norm:
        return True
    for kw in EXCLUDED_TITLE_KEYWORDS:
        if re.search(rf"\b{re.escape(normalize_text(kw))}\b", norm):
            return True
    return False


def is_favorite_event(event: Dict[str, Any]) -> bool:
    source = (event.get("source") or "").upper()
    if source != "FUTBOLENLATV":
        return False

    sport = normalize_sport(event.get("sport") or "")
    title_norm = normalize_text(event.get("title") or "")
    comp_norm = normalize_text(event.get("competition") or "")
    combined = f"{title_norm} {comp_norm}".strip()

    if sport == "FÚTBOL":
        if "real madrid" in combined:
            return True
        if re.search(r"\b(seleccion espanola|espana)\b", combined):
            return True
        return False

    if sport == "BALONCESTO":
        return "real madrid" in combined

    if sport == "TENIS":
        keywords = [normalize_text(k) for k in FAVORITE_RULES.get("tenis", [])]
        return any(re.search(rf"\b{re.escape(k)}\b", combined) for k in keywords)

    if sport == "MOTOR":
        keywords = [normalize_text(k) for k in FAVORITE_RULES.get("motor", [])]
        return any(k in combined for k in keywords)

    return False


def classify_event_status(
    start_dt: Optional[datetime],
    now_dt: datetime,
    is_upcoming_section: bool = False,
) -> Dict[str, Any]:
    if is_upcoming_section or start_dt is None:
        return {
            "tab": "proximamente",
            "status": "UPCOMING",
            "is_live": False,
        }

    if start_dt.tzinfo is None:
        start_dt = start_dt.replace(tzinfo=TZ)
    else:
        start_dt = start_dt.astimezone(TZ)

    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=TZ)
    else:
        now_dt = now_dt.astimezone(TZ)

    elapsed = now_dt - start_dt
    if timedelta(0) <= elapsed <= timedelta(hours=2):
        status = "LIVE"
        is_live = True
    elif start_dt > now_dt:
        status = "SCHEDULED"
        is_live = False
    else:
        status = "FINISHED"
        is_live = False

    if start_dt.date() > now_dt.date():
        tab = "proximamente"
    else:
        hour_val = start_dt.hour + start_dt.minute / 60.0
        if hour_val < 7.0:
            tab = "madrugada"
        elif hour_val < 13.0:
            tab = "manana"
        elif hour_val < 20.5:
            tab = "tarde"
        else:
            tab = "noche"

    return {
        "tab": tab,
        "status": status,
        "is_live": is_live,
    }


def active_tab_for_now(now_dt: datetime) -> str:
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=TZ)
    else:
        now_dt = now_dt.astimezone(TZ)

    hour_val = now_dt.hour + now_dt.minute / 60.0
    if hour_val < 7.0:
        return "madrugada"
    if hour_val < 13.0:
        return "manana"
    if hour_val < 20.5:
        return "tarde"
    return "noche"


def deduplicate_events(events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen: Dict[tuple, int] = {}
    result: List[Dict[str, Any]] = []

    for ev in events:
        sport = normalize_sport(ev.get("sport") or "")
        if not is_allowed_sport(sport):
            continue
        if is_excluded_title(ev.get("title") or ""):
            continue

        start_dt: Optional[datetime] = ev.get("start_dt")
        time_key = start_dt.strftime("%Y-%m-%d %H:%M") if isinstance(start_dt, datetime) else normalize_text(ev.get("time_str") or "")
        title_key = normalize_text(ev.get("title") or "")
        comp_key = normalize_text(ev.get("competition") or "")
        key = (time_key, sport, title_key, comp_key)

        ev_copy = dict(ev)
        ev_copy["sport"] = sport
        ev_copy["is_favorite"] = is_favorite_event(ev_copy)

        if key not in seen:
            seen[key] = len(result)
            result.append(ev_copy)
        else:
            existing = result[seen[key]]
            existing_channels = existing.get("channels") or []
            new_channels = ev_copy.get("channels") or []
            merged_channels = list(dict.fromkeys(existing_channels + new_channels))
            existing["channels"] = merged_channels
            if not existing.get("competition") and ev_copy.get("competition"):
                existing["competition"] = ev_copy["competition"]
            if ev_copy.get("is_live") and not existing.get("is_live"):
                existing["is_live"] = True
                existing["status"] = "LIVE"

    return result
