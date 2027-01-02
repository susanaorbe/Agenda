from datetime import date, datetime, timedelta
import json
import re
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from config import (
    DADDYLIVE_DIRECTORY_URL,
    DATE_RE,
    EVENT_CLEANUP_TRAIL_RE,
    EVENT_TEXT_RE,
    FCTV_DIRECTORY_URL,
    REQUEST_HEADERS,
    REQUEST_TIMEOUT,
    WIDGET_URL,
    contains_previo_or_previa,
    create_http_session,
    get_spain_timezone,
    normalize_search_text,
)
from rules import (
    clean_fctv_card_lines,
    event_merge_key,
    event_similarity_key,
    get_sport_and_competition,
    is_event_allowed_by_futbolenlatv_rules,
    normalize_competition_label,
    normalize_event_title,
    parse_motor_event,
    parse_row_elements,
)

_SLUG_DATE_TAIL_RE = re.compile(r"(?:[-_\s]+\d{1,2}){1,2}[-_\s]+20\d{2}$|[-_\s]+20\d{2}$")
_TEXT_DATE_TAIL_RE = re.compile(r"\b\d{1,2}\s+20\d{2}\b|\b20\d{2}\b")


def get_dynamic_domain() -> str:
    try:
        with create_http_session() as session:
            resp = session.get(FCTV_DIRECTORY_URL, headers=REQUEST_HEADERS, timeout=REQUEST_TIMEOUT)
            resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            if "fctv" in href.lower() and href.startswith("http"):
                return href.rstrip("/")
    except Exception:
        pass
    return ""


def get_active_daddylive_domain() -> str:
    try:
        with create_http_session() as session:
            resp = session.get(DADDYLIVE_DIRECTORY_URL, headers=REQUEST_HEADERS, timeout=REQUEST_TIMEOUT)
            resp.raise_for_status()
        return resp.url.rstrip("/")
    except Exception:
        return DADDYLIVE_DIRECTORY_URL.rstrip("/")


def fetch_daddylive_24_7_channels() -> list[dict]:
    domain = get_active_daddylive_domain()
    if not domain:
        return []
    channels = []
    try:
        with create_http_session() as session:
            resp = session.get(f"{domain}/24-7-channels.php", headers=REQUEST_HEADERS, timeout=REQUEST_TIMEOUT)
            resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        for a in soup.find_all("a", href=True):
            name = a.get_text(" ", strip=True)
            href = urljoin(domain + "/", a["href"].strip())
            if name and "stream" in href:
                channels.append({"name": name, "url": href})
    except Exception:
        pass
    return channels


def update_channels_json_from_api(channels_path: str = "channels.json") -> bool:
    try:
        with open(channels_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return False
        return True
    except Exception:
        return False


def clean_fctv_event_title(raw_title: str, competition_label: str = "") -> str:
    txt = str(raw_title or "").strip()
    if not txt:
        return ""
    txt = re.sub(r"\.html?$", "", txt, flags=re.IGNORECASE)
    txt = re.sub(r"-vs-|\bvs\.?\b", " - ", txt, flags=re.IGNORECASE)
    txt = _SLUG_DATE_TAIL_RE.sub("", txt)
    txt = txt.replace("-", " - ") if " - " not in txt and txt.count("-") == 1 else txt
    txt = re.sub(r"[_]+", " ", txt)
    txt = _TEXT_DATE_TAIL_RE.sub(" ", txt)
    txt = re.sub(r"\s+-\s+", " - ", txt)
    txt = re.sub(r"\s+", " ", txt).strip(" -")
    return normalize_event_title(txt, competition_label)


def fetch_fctv_events(domain: str, today_date: date) -> dict[str, list[dict]]:
    events_by_sport: dict[str, list[dict]] = {}
    if not domain:
        return events_by_sport
    try:
        with create_http_session() as session:
            resp = session.get(domain, headers=REQUEST_HEADERS, timeout=REQUEST_TIMEOUT)
            resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        for a in soup.find_all("a", href=True):
            href = urljoin(domain + "/", a["href"].strip())
            parsed_path = urlparse(href).path.strip("/")
            slug = parsed_path.split("/")[-1] if parsed_path else ""
            raw_title = a.get_text(" ", strip=True) or slug
            lines = clean_fctv_card_lines([raw_title])
            if not lines:
                continue
            title_clean = clean_fctv_event_title(lines[0])
            if not title_clean or contains_previo_or_previa(title_clean):
                continue
            blob = normalize_search_text(title_clean)
            sport, icon, comp, is_fav, is_cfg, _, comp_key = get_sport_and_competition(blob, "", "", lines)
            if not sport:
                continue
            rec = {
                "date_obj": today_date,
                "hora": "",
                "deporte": sport.upper(),
                "icono": icon,
                "competicion": normalize_competition_label(comp),
                "evento": title_clean,
                "tv_list": ["FCTV33"],
                "fctv_url": href,
                "is_filtered": bool(is_fav),
                "is_configured": is_cfg,
                "comp_key": comp_key,
                "source": "fctv33",
            }
            events_by_sport.setdefault(sport.upper(), []).append(rec)
    except Exception:
        pass
    return events_by_sport


def _merge_event_records(existing: dict, incoming: dict) -> dict:
    merged = dict(existing)
    incoming_is_tv = incoming.get("source") == "futbolenlatv"
    existing_is_tv = existing.get("source") == "futbolenlatv"

    if incoming_is_tv and not existing_is_tv:
        merged["evento"] = incoming.get("evento") or existing.get("evento")
        merged["competicion"] = incoming.get("competicion") or existing.get("competicion")
        merged["deporte"] = incoming.get("deporte") or existing.get("deporte")
        merged["icono"] = incoming.get("icono") or existing.get("icono")
        merged["source"] = "futbolenlatv"

    tv_list = list(existing.get("tv_list") or [])
    seen_tv = {normalize_search_text(ch) for ch in tv_list}
    for ch in (incoming.get("tv_list") or []):
        k = normalize_search_text(ch)
        if k and k not in seen_tv:
            seen_tv.add(k)
            tv_list.append(ch)
    merged["tv_list"] = tv_list

    if not merged.get("fctv_url") and incoming.get("fctv_url"):
        merged["fctv_url"] = incoming["fctv_url"]

    merged["is_filtered"] = bool(existing.get("is_filtered") or incoming.get("is_filtered"))
    merged["is_configured"] = bool(existing.get("is_configured") or incoming.get("is_configured"))
    return merged


def fetch_and_parse_agenda() -> list[dict]:
    merged_by_key: dict[tuple, dict] = {}
    spain_tz = get_spain_timezone()
    today_date = datetime.now(spain_tz).date()
    current_date_obj = today_date

    dynamic_domain = get_dynamic_domain()
    if dynamic_domain:
        fctv_events_by_sport = fetch_fctv_events(dynamic_domain, today_date)
        for _, events_list in fctv_events_by_sport.items():
            for ev in events_list:
                ev_copy = dict(ev)
                ev_copy["source"] = "fctv33"
                comp_canon = normalize_competition_label(ev_copy.get("competicion", ""))
                ev_canon = clean_fctv_event_title(ev_copy.get("evento", ""), comp_canon)
                if not ev_canon:
                    continue
                ev_copy["competicion"] = comp_canon
                ev_copy["evento"] = ev_canon
                key = event_merge_key(ev_copy)
                if key in merged_by_key:
                    merged_by_key[key] = _merge_event_records(merged_by_key[key], ev_copy)
                else:
                    merged_by_key[key] = ev_copy

    try:
        with create_http_session() as session:
            response = session.get(WIDGET_URL, headers=REQUEST_HEADERS, timeout=REQUEST_TIMEOUT)
            response.raise_for_status()
        soup = BeautifulSoup(response.content, "html.parser")
        elements = soup.find_all("tr") or soup.find_all(["article", "li", "div", "section", "p"])

        for element in elements:
            if not hasattr(element, "get_text"):
                continue
            el_text = element.get_text(" ", strip=True)
            date_match = DATE_RE.search(el_text)
            if date_match:
                try:
                    d, m, y = map(int, date_match.groups())
                    current_date_obj = date(y, m, d)
                except ValueError:
                    pass

            time_clean, event_str, channels, tournament, text_lines = parse_row_elements(element)
            if not time_clean or not channels or contains_previo_or_previa(el_text, event_str, tournament, *text_lines):
                continue

            tv_blob = " ".join(channels).lower()
            blob = normalize_search_text(f"{' '.join(text_lines)} {tournament} {tv_blob}")

            comp_name, motor_event_title, is_fav = parse_motor_event(blob, tournament, text_lines)
            if comp_name:
                comp_label = normalize_competition_label(comp_name)
                motor_ev_canon = normalize_event_title(motor_event_title, comp_label)
                record = {
                    "date_obj": current_date_obj,
                    "hora": time_clean,
                    "deporte": "MOTOR",
                    "icono": "🏆",
                    "competicion": comp_label,
                    "evento": motor_ev_canon,
                    "tv_list": channels,
                    "fctv_url": "",
                    "is_filtered": bool(is_fav),
                    "is_configured": True,
                    "comp_key": "motor",
                    "source": "futbolenlatv",
                }
                key = event_merge_key(record)
                if key in merged_by_key:
                    merged_by_key[key] = _merge_event_records(merged_by_key[key], record)
                else:
                    merged_by_key[key] = record
                continue

            sport, icon, competition, is_favorite, is_configured, custom_event, comp_key = get_sport_and_competition(
                blob, tournament, tv_blob, text_lines
            )
            if not sport:
                continue

            competition_label = normalize_competition_label(competition)
            final_event = re.sub(
                r"^[\s\-–—]+|[\s\-–—]+$",
                "",
                EVENT_CLEANUP_TRAIL_RE.sub("", custom_event or event_str),
            ).strip()
            if not EVENT_TEXT_RE.search(final_event):
                continue

            final_ev_canon = normalize_event_title(final_event, competition_label)
            record = {
                "date_obj": current_date_obj,
                "hora": time_clean,
                "deporte": sport.upper(),
                "icono": icon,
                "competicion": competition_label,
                "evento": final_ev_canon,
                "tv_list": channels,
                "fctv_url": "",
                "is_filtered": bool(is_favorite),
                "is_configured": is_configured,
                "comp_key": comp_key,
                "source": "futbolenlatv",
            }
            key = event_merge_key(record)
            if key in merged_by_key:
                merged_by_key[key] = _merge_event_records(merged_by_key[key], record)
            else:
                merged_by_key[key] = record
    except Exception as e:
        print(f"Error cargando la agenda general: {e}")

    results = list(merged_by_key.values())
    results.sort(key=event_similarity_key)
    return results