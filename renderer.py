from datetime import date, datetime, timedelta
import html
import json
import os
import re
from urllib.parse import quote

from config import (
    get_spain_timezone,
    get_time_slot,
    normalize_search_text,
)
from rules import (
    contains_previo_or_previa,
    event_similarity_key,
    is_event_allowed_by_futbolenlatv_rules,
    normalize_competition_label,
)


def _filter_sport_tv_guide_events_for_agenda(
    sport_tv_guide_events: list[dict] | None,
    today_date: date,
    spain_tz,
) -> list[dict]:
    """Filtra y normaliza eventos de sport-tv-guide.live aplicando las mismas reglas que FUTBOLENLATV."""
    if not sport_tv_guide_events:
        return []

    filtered: list[dict] = []
    seen_keys: set[tuple[str, str, str, str]] = set()

    for ev in sport_tv_guide_events:
        if not isinstance(ev, dict):
            continue

        evento_raw = str(ev.get("evento", "")).strip()
        comp_raw = str(ev.get("competicion", "")).strip()
        deporte_raw = str(ev.get("deporte", "")).strip()
        hora = str(ev.get("hora", "")).strip()
        canales = ev.get("canales") or []

        if not evento_raw or not hora or not canales:
            continue
        if contains_previo_or_previa(evento_raw, comp_raw):
            continue

        date_iso = str(ev.get("date_iso", "")).strip()
        ev_date = today_date
        if date_iso:
            try:
                ev_date = date.fromisoformat(date_iso[:10])
            except ValueError:
                ev_date = today_date

        allowed, is_fav, final_sport, final_icon, final_comp, final_event, comp_key = (
            is_event_allowed_by_futbolenlatv_rules(
                sport_label=deporte_raw,
                competition_label=comp_raw,
                event_title=evento_raw,
                raw_lines=[evento_raw, comp_raw, deporte_raw],
            )
        )
        if not allowed:
            continue

        dedup_key = (
            ev_date.isoformat(),
            hora,
            normalize_search_text(final_comp),
            normalize_search_text(final_event),
        )
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)

        try:
            t_obj = datetime.strptime(hora, "%H:%M").time()
        except ValueError:
            t_obj = datetime.strptime("00:00", "%H:%M").time()
        ev_ts = int(
            datetime.combine(ev_date, t_obj).replace(tzinfo=spain_tz).timestamp() * 1000
        )

        filtered.append({
            "date_iso": ev_date.isoformat(),
            "ts": ev_ts,
            "fecha_label": "Hoy" if ev_date == today_date else ev_date.strftime("%d/%m"),
            "hora": hora,
            "deporte": final_sport,
            "icono": final_icon,
            "competicion": final_comp,
            "evento": final_event,
            "comp_key": comp_key,
            "is_filtered": bool(is_fav),
            "canales": canales,
        })

    filtered.sort(key=lambda x: (x["date_iso"], x["hora"], normalize_search_text(x["evento"])))
    return filtered


def _serialize_events_for_js(events_list: list[dict], today_date: date, spain_tz) -> list[dict]:
    """Convierte la lista interna de eventos en estructuras JSON seguras para el frontend."""
    serialized: list[dict] = []
    for ev in events_list:
        ev_date: date = ev.get("date_obj") or today_date
        hora = str(ev.get("hora", "")).strip()
        try:
            t_obj = datetime.strptime(hora, "%H:%M").time()
        except ValueError:
            t_obj = datetime.strptime("00:00", "%H:%M").time()
        ev_ts = int(
            datetime.combine(ev_date, t_obj).replace(tzinfo=spain_tz).timestamp() * 1000
        )

        tv_items: list[dict] = []
        seen_tv = set()
        for ch in (ev.get("tv_list") or []):
            ch_str = str(ch).strip()
            if not ch_str:
                continue
            ch_key = normalize_search_text(ch_str)
            if ch_key in seen_tv:
                continue
            seen_tv.add(ch_key)
            tv_items.append({
                "name": ch_str,
                "url": f"https://www.google.com/search?q={quote(ch_str)}",
            })

        serialized.append({
            "date_iso": ev_date.isoformat(),
            "ts": ev_ts,
            "fecha_label": "Hoy" if ev_date == today_date else ev_date.strftime("%d/%m"),
            "hora": hora,
            "deporte": str(ev.get("deporte", "")).strip(),
            "icono": str(ev.get("icono", "⚽")).strip(),
            "competicion": normalize_competition_label(str(ev.get("competicion", "")).strip()),
            "evento": str(ev.get("evento", "")).strip(),
            "comp_key": str(ev.get("comp_key", "")).strip(),
            "is_filtered": bool(ev.get("is_filtered", False)),
            "source": str(ev.get("source", "futbolenlatv")).strip(),
            "fctv_url": str(ev.get("fctv_url", "")).strip(),
            "tv_items": tv_items,
        })
    return serialized


def generate_html(
    events: list[dict],
    sport_tv_guide_events: list[dict] | None = None,
    output_path: str = "index.html",
) -> str:
    """Genera el archivo HTML estático con los datos serializados de la agenda."""
    spain_tz = get_spain_timezone()
    now_spain = datetime.now(spain_tz)
    today_date = now_spain.date()
    tomorrow_date = today_date + timedelta(days=1)

    events_today_tomorrow = [
        ev for ev in events
        if (ev.get("date_obj") or today_date) in (today_date, tomorrow_date)
    ]
    events_today_tomorrow.sort(key=event_similarity_key)

    filtered_stg_events = _filter_sport_tv_guide_events_for_agenda(
        sport_tv_guide_events=sport_tv_guide_events,
        today_date=today_date,
        spain_tz=spain_tz,
    )

    js_events = _serialize_events_for_js(events_today_tomorrow, today_date, spain_tz)
    js_stg_events = filtered_stg_events

    initial_slot = get_time_slot(now_spain.strftime("%H:%M"))

    channels_data = []
    if os.path.exists("channels.json"):
        try:
            with open("channels.json", "r", encoding="utf-8") as f:
                raw_ch = json.load(f)
                if isinstance(raw_ch, list):
                    channels_data = raw_ch
                elif isinstance(raw_ch, dict):
                    channels_data = raw_ch.get("channels") or raw_ch.get("data") or []
        except Exception:
            channels_data = []

    events_json = json.dumps(js_events, ensure_ascii=False).replace("</", "<\\/")
    stg_events_json = json.dumps(js_stg_events, ensure_ascii=False).replace("</", "<\\/")
    channels_json = json.dumps(channels_data, ensure_ascii=False).replace("</", "<\\/")

    generated_at_str = now_spain.strftime("%d/%m/%Y %H:%M")

    html_content = f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Agenda Deportiva</title>
  <link rel="stylesheet" href="static/agenda.css" />
</head>
<body data-initial-slot="{html.escape(initial_slot)}" data-today-iso="{html.escape(today_date.isoformat())}">
  <header class="app-header">
    <div class="header-top">
      <div>
        <h1>Agenda Deportiva</h1>
        <p class="subtitle">Actualizado: {html.escape(generated_at_str)} (Europa/Madrid)</p>
      </div>
      <div class="header-actions">
        <input
          id="searchInput"
          type="search"
          placeholder="Buscar equipo, competición o canal..."
          aria-label="Buscar evento o canal"
        />
        <button id="clearSearchBtn" type="button" title="Limpiar búsqueda">Limpiar</button>
      </div>
    </div>

    <nav class="tabs-bar" role="tablist" aria-label="Franjas horarias y secciones">
      <button class="tab-btn" data-tab="favoritos" role="tab" aria-selected="false">⭐ Favoritos</button>
      <button class="tab-btn" data-tab="madrugada" role="tab" aria-selected="false">🌙 Madrugada</button>
      <button class="tab-btn" data-tab="manana" role="tab" aria-selected="false">🌅 Mañana</button>
      <button class="tab-btn" data-tab="tarde" role="tab" aria-selected="false">☀️ Tarde</button>
      <button class="tab-btn" data-tab="noche" role="tab" aria-selected="false">🌃 Noche</button>
      <button class="tab-btn" data-tab="proximamente" role="tab" aria-selected="false">📅 Próximamente</button>
    </nav>
  </header>

  <main id="mainContent" class="main-content">
    <section id="agendaSection" class="agenda-section">
      <div id="statusBar" class="status-bar"></div>
      <div id="eventsContainer" class="events-list"></div>
    </section>

    <section id="streamsSection" class="streams-section">
      <div class="stream-card">
        <h2>NUVIO Live Sports</h2>
        <p>Enlace directo a la parrilla de eventos deportivos en vivo.</p>
        <a class="stream-link" href="https://nuviosports.xyz" target="_blank" rel="noopener noreferrer">Abrir NUVIO Live Sports</a>
      </div>

      <div class="stream-card">
        <h2>CDN Live TV</h2>
        <p>Canales y emisiones disponibles en CDN Live TV.</p>
        <a class="stream-link" href="https://cdnlivetv.tv" target="_blank" rel="noopener noreferrer">Abrir CDN Live TV</a>
        <div id="cdnChannelsContainer" class="cdn-channels"></div>
      </div>
    </section>
  </main>

  <script id="agenda-data" type="application/json">{events_json}</script>
  <script id="stg-agenda-data" type="application/json">{stg_events_json}</script>
  <script id="channels-data" type="application/json">{channels_json}</script>
  <script src="static/agenda.js"></script>
</body>
</html>
"""

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html_content)

    return output_path