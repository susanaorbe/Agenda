"""Extracción y fusión de eventos desde FUTBOLENLATV y FCTV33."""

from rules import (
    clean_text,
    event_similarity_key,
    filter_channels,
    is_excluded_noise_event,
    is_favorite_futbolenlatv_event,
    normalize_key,
)


def _make_channel_item(name: str, source: str, url: str = "") -> dict:
    return {
        "name": clean_text(name),
        "source": clean_text(source).lower(),
        "url": clean_text(url),
    }


def _dedup_channel_items(items: list[dict]) -> list[dict]:
    seen = set()
    deduped = []
    for item in items or []:
        name = clean_text(item.get("name", ""))
        src = clean_text(item.get("source", "")).lower()
        url = clean_text(item.get("url", ""))
        if not name:
            continue
        sig = (src, normalize_key(name), url)
        if sig not in seen:
            seen.add(sig)
            deduped.append({"name": name, "source": src, "url": url})
    return deduped


def build_normalized_event(
    *,
    source: str,
    date_iso: str,
    time_24h: str,
    timestamp_ms: int,
    slot: str,
    sport_label: str,
    sport_norm: str,
    competition: str,
    title: str,
    tv_list: list[str] | None = None,
    fctv33_url: str = "",
) -> dict | None:
    clean_title = clean_text(title)
    if is_excluded_noise_event(clean_title):
        return None

    src_lower = clean_text(source).lower()
    clean_comp = clean_text(competition)
    clean_sport_norm = normalize_key(sport_norm)

    channel_items: list[dict] = []
    if src_lower == "futbolenlatv":
        valid_tvs = filter_channels(tv_list or [])
        for ch in valid_tvs:
            channel_items.append(_make_channel_item(ch, "futbolenlatv", ""))
        is_fav = is_favorite_futbolenlatv_event(clean_sport_norm, clean_comp, clean_title)
    else:
        valid_tvs = filter_channels(tv_list or [])
        for ch in valid_tvs:
            channel_items.append(_make_channel_item(ch, "fctv33", fctv33_url))
        if fctv33_url and not channel_items:
            channel_items.append(_make_channel_item("FCTV33", "fctv33", fctv33_url))
        is_fav = False

    sim_key = event_similarity_key(clean_sport_norm, clean_comp, clean_title)

    return {
        "source": src_lower,
        "sources": [src_lower],
        "date_iso": clean_text(date_iso),
        "time_24h": clean_text(time_24h),
        "timestamp_ms": int(timestamp_ms),
        "slot": clean_text(slot).lower(),
        "sport_label": clean_text(sport_label),
        "sport_norm": clean_sport_norm,
        "competition": clean_comp,
        "title": clean_title,
        "tv_list": valid_tvs,
        "fctv33_url": clean_text(fctv33_url),
        "channel_items": _dedup_channel_items(channel_items),
        "similarity_key": sim_key,
        "is_filtered": bool(is_fav),
    }


def merge_cross_source_events(events: list[dict]) -> list[dict]:
    """Solapa eventos equivalentes de FUTBOLENLATV y FCTV33 en un solo registro."""
    merged_map: dict[tuple, dict] = {}
    ordered_keys: list[tuple] = []

    for ev in events or []:
        sim_key = ev.get("similarity_key") or event_similarity_key(
            ev.get("sport_norm", ""),
            ev.get("competition", ""),
            ev.get("title", ""),
        )
        merge_key = (
            ev.get("date_iso", ""),
            ev.get("time_24h", ""),
            ev.get("sport_norm", ""),
            sim_key,
        )

        ev_source = clean_text(ev.get("source", "futbolenlatv")).lower()
        incoming_items = list(ev.get("channel_items") or [])
        if not incoming_items:
            for ch in ev.get("tv_list") or []:
                incoming_items.append(_make_channel_item(ch, ev_source, ev.get("fctv33_url", "") if ev_source == "fctv33" else ""))
            if ev_source == "fctv33" and ev.get("fctv33_url"):
                incoming_items.append(_make_channel_item("FCTV33", "fctv33", ev.get("fctv33_url", "")))

        if merge_key not in merged_map:
            copy_ev = dict(ev)
            copy_ev["sources"] = [ev_source] if ev_source else ["futbolenlatv"]
            copy_ev["channel_items"] = _dedup_channel_items(incoming_items)
            merged_map[merge_key] = copy_ev
            ordered_keys.append(merge_key)
        else:
            existing = merged_map[merge_key]
            existing_sources = list(existing.get("sources") or [existing.get("source", "futbolenlatv")])
            if ev_source and ev_source not in existing_sources:
                existing_sources.append(ev_source)
            existing["sources"] = existing_sources
            existing["is_filtered"] = bool(existing.get("is_filtered") or ev.get("is_filtered"))
            existing["channel_items"] = _dedup_channel_items(
                list(existing.get("channel_items") or []) + incoming_items
            )
            if not existing.get("fctv33_url") and ev.get("fctv33_url"):
                existing["fctv33_url"] = ev["fctv33_url"]
            if not existing.get("competition") and ev.get("competition"):
                existing["competition"] = ev["competition"]

    return [merged_map[k] for k in ordered_keys]
