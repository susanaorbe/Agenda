from collections import Counter
from datetime import datetime
import hashlib
from html import escape
import json
import os

from config import (
    contains_previo_or_previa,
    get_spain_timezone,
    get_time_slot,
    normalize_search_text,
)
from rules import (
    event_similarity_key,
    normalize_competition_label,
    normalize_event_title,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATE_PATH = os.path.join(BASE_DIR, "templates", "agenda.html")
CSS_PATH = os.path.join(BASE_DIR, "static", "agenda.css")
JS_PATH = os.path.join(BASE_DIR, "static", "agenda.js")


def _read_text_file(path: str) -> str:
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def _event_merge_key(ev: dict) -> tuple:
    comp_norm = normalize_search_text(normalize_competition_label(str(ev.get("competicion", ""))))
    ev_norm = normalize_search_text(normalize_event_title(str(ev.get("evento", "")), comp_norm))
    if comp_norm in {"formula 1", "f1", "motogp", "formula e", "indycar"}:
        parts_key = ev_norm
    else:
        sides = [s.strip() for s in ev_norm.split(" - ") if s.strip()]
        parts_key = " || ".join(sorted(sides)) if len(sides) >= 2 else ev_norm
    return (ev.get("date_obj"), str(ev.get("hora", "")).strip(), comp_norm, parts_key)


def generate_html(futbolenlatv_events, daddylive_domain: str = "thedaddy.li"):
    spain_tz = get_spain_timezone()
    today_date = datetime.now(spain_tz).date()
    fecha_act = datetime.now(spain_tz).strftime("%d/%m/%Y - %H:%M")

    clean_daddylive_domain = (
        str(daddylive_domain or "thedaddy.li")
        .strip()
        .replace("https://", "")
        .replace("http://", "")
        .strip("/")
    ) or "thedaddy.li"

    merged_by_key = {}
    merged_order = []

    for ev in (futbolenlatv_events or []):
        comp_raw = str(ev.get("competicion", ""))
        ev_raw = str(ev.get("evento", ""))
        if contains_previo_or_previa(comp_raw, ev_raw):
            continue

        ev_copy = dict(ev)
        src = str(ev_copy.get("source") or "futbolenlatv").strip().lower()
        if src not in {"futbolenlatv", "fctv33"}:
            src = "futbolenlatv"

        comp_canon = normalize_competition_label(comp_raw)
        ev_canon = normalize_event_title(ev_raw, comp_canon)
        ev_copy["competicion"] = comp_canon
        ev_copy["evento"] = ev_canon
        ev_copy["tv_list"] = list(ev_copy.get("tv_list") or [])
        ev_copy["fctv_url"] = str(ev_copy.get("fctv_url") or "").strip()

        m_key = _event_merge_key(ev_copy)
        if m_key not in merged_by_key:
            ev_copy["source"] = "futbolenlatv" if src == "futbolenlatv" else "fctv33"
            ev_copy["is_filtered"] = bool(ev_copy.get("is_filtered")) if src == "futbolenlatv" else False
            merged_by_key[m_key] = ev_copy
            merged_order.append(m_key)
        else:
            existing = merged_by_key[m_key]
            if src == "futbolenlatv":
                existing["competicion"] = comp_canon
                existing["evento"] = ev_canon
                existing["deporte"] = ev_copy.get("deporte") or existing.get("deporte")
                existing["icono"] = ev_copy.get("icono") or existing.get("icono")
                existing["is_filtered"] = bool(ev_copy.get("is_filtered"))
                existing["is_configured"] = bool(ev_copy.get("is_configured"))
                existing["comp_key"] = ev_copy.get("comp_key") or existing.get("comp_key")
                existing["source"] = "futbolenlatv"

            seen_tv = {normalize_search_text(c) for c in existing.get("tv_list", [])}
            for ch in ev_copy.get("tv_list", []):
                ch_norm = normalize_search_text(ch)
                if ch_norm and ch_norm not in seen_tv:
                    existing["tv_list"].append(ch)
                    seen_tv.add(ch_norm)

            if ev_copy.get("fctv_url") and not existing.get("fctv_url"):
                existing["fctv_url"] = ev_copy["fctv_url"]

    unified_events = [merged_by_key[k] for k in merged_order]
    unified_events.sort(key=event_similarity_key)
    futbolenlatv_events = unified_events

    slot_counts = Counter(
        get_time_slot(event["hora"])
        for event in futbolenlatv_events
        if event["date_obj"] == today_date
    )
    total_cnt = sum(1 for event in futbolenlatv_events if event["date_obj"] > today_date)

    def clean_key(s):
        return normalize_search_text(s)

    rows_list = []
    if not futbolenlatv_events:
        rows_list.append(
            '<div class="empty-state">😴 No hay eventos disponibles en este momento.</div>'
        )
    else:
        for ev in futbolenlatv_events:
            tv_badges_list = []
            for channel in ev["tv_list"]:
                safe_channel = escape(str(channel), quote=True)
                tv_badges_list.append(
                    f'<span class="tv-badge" title="Canal {safe_channel}">{safe_channel}</span>'
                )

            if ev.get("fctv_url"):
                fctv_safe_url = escape(ev["fctv_url"], quote=True)
                tv_badges_list.append(
                    f'<a href="{fctv_safe_url}" target="_blank" class="channel-action" title="Ver en FCTV33">▶ FCTV33</a>'
                )

            tv_badges = "".join(tv_badges_list)

            ev_date = ev["date_obj"]
            if ev_date == today_date:
                date_badge_html = '<span class="date-badge today">Hoy</span>'
            else:
                date_badge_html = f'<span class="date-badge">{ev_date.strftime("%d/%m")}</span>'

            slot = get_time_slot(ev["hora"])
            safe_slot = escape(clean_key(slot), quote=True)

            search_text = normalize_search_text(
                " ".join(
                    [str(ev_date), ev["hora"], ev["deporte"], ev["competicion"], ev["evento"], *ev["tv_list"]]
                )
            )
            safe_search = escape(search_text, quote=True)

            if ev["hora"] == "LIVE":
                safe_time = '<span class="time-badge" style="background:#10b981;">LIVE</span>'
                event_timestamp = int(datetime.now(spain_tz).timestamp() * 1000)
            else:
                try:
                    time_obj = datetime.strptime(ev["hora"], "%H:%M").time()
                except ValueError:
                    time_obj = datetime.strptime("00:00", "%H:%M").time()
                event_datetime = datetime.combine(ev_date, time_obj).replace(tzinfo=spain_tz)
                event_timestamp = int(event_datetime.timestamp() * 1000)
                safe_time = f'<span class="time-badge">{escape(str(ev["hora"]))}</span>'

            safe_timestamp = str(event_timestamp)
            safe_date_str = escape(ev_date.isoformat(), quote=True)
            safe_sport_key = escape(clean_key(ev["deporte"]), quote=True)
            safe_source = escape(clean_key(ev.get("source", "futbolenlatv")), quote=True)
            safe_comp_key = escape(str(ev.get("comp_key", "")), quote=True)
            safe_icon = escape(str(ev["icono"]))
            safe_sport = escape(str(ev["deporte"]))
            safe_competition = escape(normalize_competition_label(str(ev["competicion"])))
            safe_event = escape(normalize_event_title(str(ev["evento"]), safe_competition))

            is_fav_ev = bool(ev["is_filtered"])
            is_filtered_str = str(is_fav_ev).lower()
            is_configured_str = str(ev["is_configured"]).lower()

            favorite_pin_html = (
                '<span class="favorite-pin" title="Favorito" aria-label="Favorito">📌</span>'
                if is_fav_ev else ""
            )

            comp_url = ""
            sport_clean = clean_key(ev.get("deporte", ""))
            comp_clean = clean_key(safe_competition)
            if sport_clean == "baloncesto":
                if "euroliga" in comp_clean or "eurloliga" in comp_clean or "euroleague" in comp_clean:
                    comp_url = f"https://{clean_daddylive_domain}/index.php?cat=Euroleague+Basketball+%F0%9F%8F%80"
                elif "acb" in comp_clean:
                    comp_url = f"https://{clean_daddylive_domain}/index.php?cat=ACB+Basketball+%F0%9F%8F%80"
                elif "nba" in comp_clean:
                    comp_url = f"https://{clean_daddylive_domain}/index.php?cat=NBA+Basketball+%F0%9F%8F%80"
            elif sport_clean == "futbol":
                comp_url = f"https://{clean_daddylive_domain}/index.php?cat=All+Soccer+Events+%E2%9A%BD"
            elif sport_clean == "tenis":
                comp_url = f"https://{clean_daddylive_domain}/index.php?cat=Tennis+%F0%9F%8E%BE"
            elif sport_clean == "motor":
                comp_url = f"https://{clean_daddylive_domain}/index.php?cat=Motorsport+%F0%9F%8F%8E%EF%B8%8F%F0%9F%8F%81"

            if safe_competition and comp_url:
                safe_comp_url = escape(comp_url, quote=True)
                comp_html = (
                    f'<span class="comp-meta">({favorite_pin_html}'
                    f'<a href="{safe_comp_url}" target="_blank" rel="noopener noreferrer" class="comp-cat-link" style="color: inherit; text-decoration: underline; text-underline-offset: 2px;">{safe_competition}</a>)</span>'
                )
            elif safe_competition:
                comp_html = f'<span class="comp-meta">({favorite_pin_html}{safe_competition})</span>'
            else:
                comp_html = ""

            rows_list.append(
                f'<div class="stg-event-card" data-date="{safe_date_str}" data-ts="{safe_timestamp}" data-time="{escape(str(ev["hora"]))}" data-slot="{safe_slot}" data-sport="{safe_sport_key}" data-source="{safe_source}" data-comp-key="{safe_comp_key}" data-filtered="{is_filtered_str}" data-configured="{is_configured_str}" data-search="{safe_search}">'
                f'<div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap;">'
                f'{date_badge_html}'
                f'{safe_time}'
                f'<span class="sport-tag">{safe_icon} {safe_sport}</span>'
                f'{comp_html}'
                f'<strong class="stg-event-title" style="color: #fff; font-size: 0.9rem;">{safe_event}</strong>'
                f'</div>'
                f'<div class="stg-channels-row">{tv_badges}</div>'
                f'</div>'
            )

    futbolenlatv_rows_html = "".join(rows_list)

    embedded_channels = []
    try:
        if os.path.exists("channels.json"):
            with open("channels.json", "r", encoding="utf-8") as f:
                raw_ch = json.load(f)
            if isinstance(raw_ch, list):
                embedded_channels = raw_ch
            elif isinstance(raw_ch, dict):
                embedded_channels = (
                    raw_ch.get("channels")
                    or raw_ch.get("data", {}).get("channels")
                    or raw_ch.get("data")
                    or []
                )
    except Exception:
        embedded_channels = []

    safe_channels_json = json.dumps(embedded_channels, ensure_ascii=False).replace("</", "<\/")

    agenda_user = (os.environ.get("AGENDA_USER") or "").strip()
    agenda_pass = (os.environ.get("AGENDA_PASS") or "").strip()
    if agenda_user and agenda_pass:
        auth_hash = hashlib.sha256(f"{agenda_user}:{agenda_pass}".encode("utf-8")).hexdigest()
        auth_ver = auth_hash[:16]
    else:
        auth_hash = ""
        auth_ver = ""

    html_template = _read_text_file(TEMPLATE_PATH)
    agenda_css = _read_text_file(CSS_PATH)
    agenda_js = _read_text_file(JS_PATH)

    html = html_template.replace("{AGENDA_CSS}", agenda_css)
    html = html.replace("{AGENDA_JS}", agenda_js)
    html = html.replace("{FECHA_ACT}", fecha_act)
    html = html.replace("{MADRUGADA_CNT}", str(slot_counts["madrugada"]))
    html = html.replace("{MANANA_CNT}", str(slot_counts["manana"]))
    html = html.replace("{TARDE_CNT}", str(slot_counts["tarde"]))
    html = html.replace("{NOCHE_CNT}", str(slot_counts["noche"]))
    html = html.replace("{TOTAL_CNT}", str(total_cnt))
    html = html.replace("{TODAY_DATE_STR}", today_date.isoformat())
    html = html.replace("{DADDYLIVE_ACTIVE_DOMAIN}", escape(clean_daddylive_domain, quote=True))
    html = html.replace("{FUTBOLENLATV_ROWS_HTML}", futbolenlatv_rows_html)
    html = html.replace("{SPORT_TV_GUIDE_EVENTS_JSON}", "[]")
    html = html.replace("{EMBEDDED_CHANNELS_JSON}", safe_channels_json)
    html = html.replace("{AUTH_HASH}", auth_hash)
    html = html.replace("{AUTH_VER}", auth_ver)
    return html
