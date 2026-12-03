"""Renderizado HTML de eventos y canales para Agenda Deportiva."""

import html
from urllib.parse import quote
from config import FUTBOLENLATV_CHANNEL_PLATFORMS, FUTBOLENLATV_PLATFORMS
from rules import apply_team_display_replacements, clean_text


def build_platform_attrs(channel_name: str, source: str) -> str:
    if (source or "").strip().lower() != "futbolenlatv":
        return ""
    key = " ".join((channel_name or "").lower().split())
    platform_id = FUTBOLENLATV_CHANNEL_PLATFORMS.get(key)
    if not platform_id:
        return ""
    cfg = FUTBOLENLATV_PLATFORMS.get(platform_id)
    if not cfg:
        return ""

    pc_url = cfg["pc_url"]
    mobile_pkg = cfg["mobile_pkg"]
    firetv_pkg = cfg["firetv_pkg"]
    encoded_fallback = quote(pc_url, safe="")

    mobile_intent = f"intent://#Intent;package={mobile_pkg};S.browser_fallback_url={encoded_fallback};end;"
    firetv_intent = f"intent://#Intent;package={firetv_pkg};S.browser_fallback_url={encoded_fallback};end;"

    return (
        f' data-platform-link="1"'
        f' data-pc-url="{html.escape(pc_url, quote=True)}"'
        f' data-mobile-intent="{html.escape(mobile_intent, quote=True)}"'
        f' data-firetv-intent="{html.escape(firetv_intent, quote=True)}"'
    )


def render_event_channels_html(channel_items: list[dict]) -> str:
    chunks = []
    for item in channel_items or []:
        display_name = apply_team_display_replacements(clean_text(item.get("name", "")))
        if not display_name:
            continue
        src = clean_text(item.get("source", "futbolenlatv")).lower()
        url = clean_text(item.get("url", ""))
        esc_name = html.escape(display_name)

        if src == "fctv33" and url:
            chunks.append(
                f'<a href="{html.escape(url, quote=True)}" target="_blank" rel="noopener noreferrer" '
                f'class="channel-action stg-channel-item" data-channel-source="fctv33">▶ {esc_name}</a>'
            )
        else:
            platform_attrs = build_platform_attrs(display_name, src)
            link_cls = " platform-channel-link" if platform_attrs else ""
            chunks.append(
                f'<span class="tv-badge stg-channel-item{link_cls}" '
                f'data-channel-source="{html.escape(src, quote=True)}"{platform_attrs}>{esc_name}</span>'
            )
    return "".join(chunks)


def render_event_card_html(ev: dict) -> str:
    sources = ev.get("sources") or [ev.get("source", "futbolenlatv")]
    primary_source = clean_text(ev.get("source", sources[0] if sources else "futbolenlatv")).lower()
    sources_attr = ",".join(clean_text(s).lower() for s in sources if clean_text(s))

    date_iso = html.escape(clean_text(ev.get("date_iso", "")))
    time_24h = html.escape(clean_text(ev.get("time_24h", "")))
    timestamp_ms = int(ev.get("timestamp_ms", 0))
    slot = html.escape(clean_text(ev.get("slot", "tarde")).lower())
    sport_norm = html.escape(clean_text(ev.get("sport_norm", "futbol")).lower())
    sport_label = html.escape(apply_team_display_replacements(clean_text(ev.get("sport_label", "⚽ FÚTBOL"))))
    competition = html.escape(apply_team_display_replacements(clean_text(ev.get("competition", ""))))
    title = html.escape(apply_team_display_replacements(clean_text(ev.get("title", ""))))
    is_filtered = "true" if ev.get("is_filtered") else "false"
    fav_pin = ' <span class="favorite-pin" title="Favorito">📌</span>' if ev.get("is_filtered") else ""

    channels_html = render_event_channels_html(ev.get("channel_items") or [])

    return (
        f'<div class="stg-event-card" '
        f'data-source="{html.escape(primary_source, quote=True)}" '
        f'data-sources="{html.escape(sources_attr, quote=True)}" '
        f'data-date="{date_iso}" '
        f'data-time="{time_24h}" '
        f'data-ts="{timestamp_ms}" '
        f'data-slot="{slot}" '
        f'data-sport="{sport_norm}" '
        f'data-filtered="{is_filtered}">'
        f'  <div class="stg-card-top">'
        f'    <span class="stg-time">{time_24h}</span>'
        f'    <span class="sport-tag">{sport_label}</span>'
        f'    <span class="comp-meta">({competition}){fav_pin}</span>'
        f'  </div>'
        f'  <div class="stg-event-title">{title}</div>'
        f'  <div class="stg-channels-row">{channels_html}</div>'
        f'</div>'
    )


def render_events_stack_html(events: list[dict]) -> str:
    if not events:
        return '<div class="empty-state">😴 No hay eventos disponibles.</div>'
    return "\n".join(render_event_card_html(ev) for ev in events)
