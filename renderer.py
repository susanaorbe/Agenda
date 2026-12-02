from collections import Counter
from datetime import date, datetime
from html import escape
import json
import os
import re

from config import (
    contains_previo_or_previa,
    get_spain_timezone,
    get_time_slot,
    normalize_search_text,
)
from rules import (
    event_similarity_key,
    normalize_competition_label,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATE_PATH = os.path.join(BASE_DIR, "templates", "agenda.html")
CSS_PATH = os.path.join(BASE_DIR, "static", "agenda.css")
JS_PATH = os.path.join(BASE_DIR, "static", "agenda.js")

_COUNTRY_ALIASES = {
    "GB": "UK",
    "UK": "UK",
    "ES": "ES",
    "SPAIN": "ES",
    "ESPANA": "ES",
    "FR": "FR",
    "FRANCE": "FR",
    "FRANCIA": "FR",
    "DE": "DE",
    "GERMANY": "DE",
    "ALEMANIA": "DE",
    "PT": "PT",
    "PORTUGAL": "PT",
    "IT": "IT",
    "ITALY": "IT",
    "ITALIA": "IT",
    "US": "US",
    "USA": "US",
    "NL": "NL",
    "NETHERLANDS": "NL",
    "HOLANDA": "NL",
    "PL": "PL",
    "POLAND": "PL",
    "POLONIA": "PL",
    "TR": "TR",
    "TURKEY": "TR",
    "TURQUIA": "TR",
    "RO": "RO",
    "ROMANIA": "RO",
    "RUMANIA": "RO",
    "BG": "BG",
    "BULGARIA": "BG",
    "GR": "GR",
    "GREECE": "GR",
    "GRECIA": "GR",
    "CY": "CY",
    "CYPRUS": "CY",
    "CHIPRE": "CY",
    "IL": "IL",
    "ISRAEL": "IL",
    "AU": "AU",
    "AUSTRALIA": "AU",
    "NZ": "NZ",
    "CA": "CA",
    "CANADA": "CA",
    "MX": "MX",
    "MEXICO": "MX",
    "BR": "BR",
    "BRAZIL": "BR",
    "BRASIL": "BR",
    "ARG": "ARG",
    "AR": "ARG",
    "ARGENTINA": "ARG",
    "UY": "UY",
    "URUGUAY": "UY",
    "AT": "AT",
    "AUSTRIA": "AT",
    "SE": "SE",
    "SWEDEN": "SE",
    "SUECIA": "SE",
    "DK": "DK",
    "DENMARK": "DK",
    "DINAMARCA": "DK",
    "FI": "FI",
    "FINLAND": "FI",
    "FINLANDIA": "FI",
    "RU": "RU",
    "RUSSIA": "RU",
    "RUSIA": "RU",
    "KSA": "KSA",
    "SA": "KSA",
    "LAM": "LAM",
    "BE": "BE",
    "BELGIUM": "BE",
    "BELGICA": "BE",
}

_KNOWN_COUNTRY_SUFFIXES = set(_COUNTRY_ALIASES.values()) | {"GB", "AR", "SA"}


def _build_header_external_link_html() -> str:
    """Construye el enlace externo de cabecera de forma configurable."""
    disabled = os.getenv("DISABLE_EXTERNAL_STREAM_LINK", "").strip().lower() in {
        "1",
        "true",
        "yes",
    }
    if disabled:
        return "⚡"

    portal_url = os.getenv("EXTERNAL_STREAM_PORTAL_URL", "https://daddylive.pk/").strip()
    portal_title = os.getenv("EXTERNAL_STREAM_PORTAL_LABEL", "Abrir DaddyLive HD").strip() or "Abrir DaddyLive HD"
    if not portal_url:
        return "⚡"

    safe_url = escape(portal_url, quote=True)
    safe_title = escape(portal_title, quote=True)
    return (
        f'<a href="{safe_url}" target="_blank" rel="noopener noreferrer nofollow" '
        f'class="icon-link" title="{safe_title}">⚡</a>'
    )


def _read_text_file(path: str) -> str:
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def _normalize_country_code(raw_country: str) -> str:
    norm = normalize_search_text(raw_country).upper()
    if not norm:
        return ""
    return _COUNTRY_ALIASES.get(norm, norm)


def _normalize_cdn_channel_signature(raw_name: str, explicit_country: str = "") -> tuple[str, str]:
    """
    Normaliza el nombre de un canal de cdnlive o sport-tv-guide eliminando etiquetas
    de calidad (FHD/UHD/HD/SD) y separando el código de país final si existe.
    Devuelve (base_name_normalized, country_code).
    """
    txt = re.sub(r"[\s\u00a0\u200b\ufeff]+", " ", str(raw_name or "")).strip()
    if not txt:
        return "", ""

    txt = re.sub(r"\[[^\]]*\]", " ", txt)
    txt = re.sub(r"\([^)]*\)", " ", txt)
    txt = txt.replace(".", " ")
    txt = re.sub(r"\s+", " ", txt).strip()

    country = _normalize_country_code(explicit_country)

    tokens = txt.split(" ")
    if len(tokens) >= 2:
        last_tok_up = normalize_search_text(tokens[-1]).upper()
        if last_tok_up in _KNOWN_COUNTRY_SUFFIXES:
            detected_country = _normalize_country_code(last_tok_up)
            if not country:
                country = detected_country
            tokens = tokens[:-1]

    filtered_tokens = [
        t for t in tokens
        if normalize_search_text(t).upper() not in {"FHD", "UHD", "HD", "SD", "4K"}
    ]
    base_norm = normalize_search_text(" ".join(filtered_tokens))
    base_norm = re.sub(r"\s*\+\s*", "+", base_norm).strip()
    return base_norm, country


def _build_online_channels_index(channels_list: list[dict]) -> tuple[set[tuple[str, str]], set[str]]:
    """
    Construye dos conjuntos a partir de los canales con status == 'online' en channels.json:
    - exact_pairs: {(base_norm, country_code)}
    - any_country_names: {base_norm}
    """
    exact_pairs: set[tuple[str, str]] = set()
    any_country_names: set[str] = set()

    for ch in (channels_list or []):
        if not isinstance(ch, dict):
            continue
        status = str(ch.get("status") or "").strip().lower()
        if status != "online":
            continue

        raw_name = str(ch.get("name") or "").strip()
        raw_code = str(ch.get("code") or "").strip()
        if not raw_name:
            continue

        base_norm, country = _normalize_cdn_channel_signature(raw_name, raw_code)
        if not base_norm:
            continue

        exact_pairs.add((base_norm, country))
        any_country_names.add(base_norm)

    return exact_pairs, any_country_names


def _is_channel_online_in_catalog(
    ch_name: str,
    ch_country: str,
    exact_pairs: set[tuple[str, str]],
    any_country_names: set[str],
) -> bool:
    """Verifica si un canal de sport-tv-guide.live existe y está online en channels.json."""
    base_norm, norm_country = _normalize_cdn_channel_signature(ch_name, ch_country)
    if not base_norm:
        return False

    if norm_country:
        return (base_norm, norm_country) in exact_pairs or (base_norm, "") in exact_pairs

    return base_norm in any_country_names


def generate_html(futbolenlatv_events, sport_tv_guide_events=None):
    spain_tz = get_spain_timezone()
    today_date = datetime.now(spain_tz).date()
    fecha_act = datetime.now(spain_tz).strftime("%d/%m/%Y - %H:%M")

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

    online_exact_pairs, online_any_country = _build_online_channels_index(embedded_channels)

    unified_events = []
    for ev in (futbolenlatv_events or []):
        if contains_previo_or_previa(ev.get("competicion", ""), ev.get("evento", "")):
            continue
        ev_copy = dict(ev)
        src = str(ev_copy.get("source") or "futbolenlatv").strip().lower()
        if src not in {"futbolenlatv", "fctv33"}:
            src = "futbolenlatv"
        ev_copy["source"] = src
        if src != "futbolenlatv":
            ev_copy["is_filtered"] = False
        unified_events.append(ev_copy)

    filtered_stg_events = []
    for stg in (sport_tv_guide_events or []):
        try:
            ev_d = date.fromisoformat(str(stg.get("date_iso", "")))
        except ValueError:
            ev_d = today_date

        final_sport = str(stg.get("deporte") or "DEPORTE").strip().upper()
        final_icon = str(stg.get("icono") or "🏅").strip()
        final_comp = normalize_competition_label(str(stg.get("competicion") or ""))
        final_event = str(stg.get("evento") or "").strip().upper()
        if not final_event:
            continue
        comp_key = str(stg.get("comp_key") or normalize_search_text(final_comp))

        raw_stg_channels = []
        seen_ch = set()
        for c in (stg.get("canales") or []):
            c_name = str(c.get("name", "")).strip()
            c_country = str(c.get("country", "")).strip()
            if not c_name:
                continue
            dedup_ch_key = (c_name.lower(), _normalize_country_code(c_country))
            if dedup_ch_key not in seen_ch:
                seen_ch.add(dedup_ch_key)
                is_online = _is_channel_online_in_catalog(
                    c_name, c_country, online_exact_pairs, online_any_country
                )
                raw_stg_channels.append({
                    "name": c_name,
                    "country": c_country,
                    "is_online": is_online,
                })

        if not raw_stg_channels:
            continue

        stg_item = dict(stg)
        stg_item["canales"] = raw_stg_channels
        filtered_stg_events.append(stg_item)

        unified_events.append({
            "date_obj": ev_d,
            "hora": str(stg.get("hora", "")),
            "deporte": final_sport,
            "icono": final_icon,
            "competicion": final_comp,
            "evento": final_event,
            "tv_list": [str(c.get("name", "")).strip() for c in raw_stg_channels],
            "stg_channels": raw_stg_channels,
            "fctv_url": "",
            "is_filtered": False,
            "is_configured": True,
            "comp_key": comp_key,
            "source": "cdnlive",
        })

    unified_events.sort(key=event_similarity_key)
    futbolenlatv_events = unified_events

    slot_counts = Counter(
        get_time_slot(event["hora"])
        for event in futbolenlatv_events
        if event["date_obj"] == today_date and str(event.get("source") or "").lower() != "cdnlive"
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
            if ev.get("source") == "cdnlive":
                for ch_obj in ev.get("stg_channels", []):
                    raw_ch_name = str(ch_obj.get("name", "")).strip()
                    raw_ch_country = str(ch_obj.get("country", "")).strip()
                    if not raw_ch_name:
                        continue
                    safe_ch_name = escape(raw_ch_name, quote=True)
                    safe_ch_country = escape(raw_ch_country, quote=True)
                    tv_badges_list.append(
                        f'<a href="#reproductor" class="channel-action stg-cdn-channel" data-ch-name="{safe_ch_name}" data-ch-country="{safe_ch_country}">▶ {safe_ch_name}</a>'
                    )
            else:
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
                safe_time = '<span class="time-badge is-live">LIVE</span>'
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
            safe_event = escape(str(ev["evento"]))

            is_fav_ev = bool(ev["is_filtered"]) and (ev.get("source") == "futbolenlatv")
            is_filtered_str = str(is_fav_ev).lower()
            is_configured_str = str(ev["is_configured"]).lower()

            favorite_pin_html = (
                '<span class="favorite-pin" title="Favorito" aria-label="Favorito">📌</span>'
                if is_fav_ev else ""
            )
            comp_html = (
                f'<span class="comp-meta">({favorite_pin_html}{safe_competition})</span>'
                if safe_competition else ""
            )

            rows_list.append(
                f'<div class="stg-event-card" data-date="{safe_date_str}" data-ts="{safe_timestamp}" data-time="{escape(str(ev["hora"]))}" data-slot="{safe_slot}" data-sport="{safe_sport_key}" data-source="{safe_source}" data-comp-key="{safe_comp_key}" data-filtered="{is_filtered_str}" data-configured="{is_configured_str}" data-search="{safe_search}">'
                f'<div class="stg-event-header">'
                f'{date_badge_html}'
                f'{safe_time}'
                f'<span class="sport-tag">{safe_icon} {safe_sport}</span>'
                f'{comp_html}'
                f'<strong class="stg-event-title">{safe_event}</strong>'
                f'</div>'
                f'<div class="stg-channels-row">{tv_badges}</div>'
                f'</div>'
            )

    futbolenlatv_rows_html = "".join(rows_list)
    compact_channels = [
        {
            "name": str(ch.get("name", "")).strip(),
            "url": str(ch.get("url", "")).strip(),
            **({"country": str(ch.get("country", "")).strip()} if ch.get("country") else {}),
        }
        for ch in embedded_channels
        if isinstance(ch, dict) and str(ch.get("name", "")).strip()
    ]
    safe_stg_json = json.dumps(filtered_stg_events, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    safe_channels_json = json.dumps(compact_channels, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")

    html_template = _read_text_file(TEMPLATE_PATH)
    agenda_css = _read_text_file(CSS_PATH)
    agenda_js = _read_text_file(JS_PATH)

    html = html_template.replace("{AGENDA_CSS}", agenda_css)
    html = html.replace("{AGENDA_JS}", agenda_js)
    html = html.replace("{HEADER_EXTERNAL_LINK_HTML}", _build_header_external_link_html())
    html = html.replace("{FECHA_ACT}", fecha_act)
    html = html.replace("{MADRUGADA_CNT}", str(slot_counts["madrugada"]))
    html = html.replace("{MANANA_CNT}", str(slot_counts["manana"]))
    html = html.replace("{TARDE_CNT}", str(slot_counts["tarde"]))
    html = html.replace("{NOCHE_CNT}", str(slot_counts["noche"]))
    html = html.replace("{TOTAL_CNT}", str(total_cnt))
    html = html.replace("{TODAY_DATE_STR}", today_date.isoformat())
    html = html.replace("{FUTBOLENLATV_ROWS_HTML}", futbolenlatv_rows_html)
    html = html.replace("{SPORT_TV_GUIDE_EVENTS_JSON}", safe_stg_json)
    html = html.replace("{EMBEDDED_CHANNELS_JSON}", safe_channels_json)
    return html