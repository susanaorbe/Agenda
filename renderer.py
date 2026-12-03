from __future__ import annotations

import html
import json
from datetime import datetime
from typing import Any, Dict, List, Optional

from config import TABS, TZ
from rules import active_tab_for_now


def _format_channels(channels: List[str]) -> str:
    if not channels:
        return ""
    safe = [html.escape(ch.strip()) for ch in channels if ch and ch.strip()]
    if not safe:
        return ""
    return '<div class="channels">' + "".join(f'<span class="ch">{c}</span>' for c in safe) + "</div>"


def _render_event_card(ev: Dict[str, Any]) -> str:
    title = html.escape(ev.get("title") or "")
    sport = html.escape(ev.get("sport") or "")
    comp = html.escape(ev.get("competition") or "")
    time_str = html.escape(ev.get("time_str") or "")
    source = html.escape(ev.get("source") or "")
    status = ev.get("status") or "SCHEDULED"
    is_live = bool(ev.get("is_live"))
    is_fav = bool(ev.get("is_favorite"))

    start_dt: Optional[datetime] = ev.get("start_dt")
    ts_val = int(start_dt.timestamp()) if isinstance(start_dt, datetime) else 0

    status_badge = ""
    if is_live or status == "LIVE":
        status_badge = '<span class="badge badge-live">EN JUEGO</span>'
    elif status == "UPCOMING":
        status_badge = '<span class="badge badge-upcoming">PRÓXIMO</span>'

    fav_badge = '<span class="badge badge-fav">FAV</span>' if is_fav else ""
    comp_html = f'<span class="comp">{comp}</span>' if comp else ""
    channels_html = _format_channels(ev.get("channels") or [])

    live_attr = ' data-live="1"' if (is_live or status == "LIVE") else ' data-live="0"'
    return (
        f'<article class="event-card"{live_attr} data-ts="{ts_val}">'
        f'  <div class="ev-top">'
        f'    <span class="ev-time">{time_str}</span>'
        f'    <span class="ev-sport">{sport}</span>'
        f'    {status_badge}'
        f'    {fav_badge}'
        f'    <span class="ev-src">{source}</span>'
        f'  </div>'
        f'  <div class="ev-title">{title}</div>'
        f'  {comp_html}'
        f'  {channels_html}'
        f'</article>'
    )


def _render_live_list(items: List[Dict[str, Any]], empty_msg: str) -> str:
    if not items:
        return f'<p class="empty-msg">{html.escape(empty_msg)}</p>'
    cards = []
    for it in items:
        name = html.escape(it.get("name") or "Canal")
        url = html.escape(it.get("url") or "#")
        src = html.escape(it.get("source") or "")
        cards.append(
            f'<a class="stream-link" href="{url}" target="_blank" rel="noopener noreferrer">'
            f'  <span class="stream-name">{name}</span>'
            f'  <span class="stream-src">{src}</span>'
            f'</a>'
        )
    return '<div class="stream-grid">' + "".join(cards) + "</div>"


def render_agenda_html(
    events: List[Dict[str, Any]],
    now_dt: datetime,
    fctv33_url: str = "",
    nuvio_items: Optional[List[Dict[str, Any]]] = None,
    cdn_items: Optional[List[Dict[str, Any]]] = None,
    errors: Optional[List[str]] = None,
) -> str:
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=TZ)
    else:
        now_dt = now_dt.astimezone(TZ)

    initial_tab = active_tab_for_now(now_dt)
    updated_str = now_dt.strftime("%d/%m/%Y %H:%M")

    grouped: Dict[str, List[Dict[str, Any]]] = {tab_id: [] for tab_id, _ in TABS}
    for ev in events:
        if ev.get("is_favorite"):
            grouped["favoritos"].append(ev)
        tab_id = ev.get("tab") or "proximamente"
        if tab_id not in grouped:
            tab_id = "proximamente"
        grouped[tab_id].append(ev)

    for tab_id in grouped:
        grouped[tab_id].sort(
            key=lambda x: (
                0 if x.get("is_live") else 1,
                x.get("start_dt").timestamp() if isinstance(x.get("start_dt"), datetime) else float("inf"),
                (x.get("title") or "").lower(),
            )
        )

    tab_buttons_html = []
    for tab_id, label in TABS:
        count = len(grouped.get(tab_id, []))
        active_cls = " active" if tab_id == initial_tab else ""
        selected_attr = "true" if tab_id == initial_tab else "false"
        tab_buttons_html.append(
            f'<button type="button" class="tab-btn{active_cls}" data-tab="{html.escape(tab_id)}" aria-selected="{selected_attr}">'
            f'{html.escape(label)} <span class="tab-count">({count})</span>'
            f'</button>'
        )

    panels_html = []
    for tab_id, label in TABS:
        active_cls = " active" if tab_id == initial_tab else ""
        ev_list = grouped.get(tab_id, [])
        if ev_list:
            cards_str = "\n".join(_render_event_card(ev) for ev in ev_list)
            body_html = f'<div class="events-list">{cards_str}</div>'
        else:
            body_html = f'<p class="empty-msg">No hay eventos en {html.escape(label)}.</p>'

        panels_html.append(
            f'<section id="panel-{html.escape(tab_id)}" class="tab-panel{active_cls}" data-panel="{html.escape(tab_id)}">'
            f'  <div class="scroll-anchor" aria-hidden="true"></div>'
            f'  {body_html}'
            f'</section>'
        )

    nuvio_html = _render_live_list(nuvio_items or [], "Sin enlaces disponibles de NUVIO Live Sports.")
    cdn_html = _render_live_list(cdn_items or [], "Sin enlaces disponibles de CDN Live TV.")
    fctv_info = f' · FCTV33: <a href="{html.escape(fctv33_url)}" target="_blank" rel="noopener noreferrer">{html.escape(fctv33_url)}</a>' if fctv33_url else ""

    err_banner = ""
    if errors:
        escaped_errs = " | ".join(html.escape(e) for e in errors)
        err_banner = f'<div class="warn-banner">Avisos: {escaped_errs}</div>'

    initial_tab_json = json.dumps(initial_tab)

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Agenda Deportiva</title>
<style>
  :root {{
    --bg: #0f141a;
    --surface: #18202a;
    --surface-2: #202b38;
    --text: #eef2f6;
    --muted: #9fb0c3;
    --accent: #2ea043;
    --live: #e5484d;
    --fav: #e5a00d;
    --border: #2c3a4b;
  }}
  * {{ box-sizing: border-box; }}
  html, body {{
    margin: 0;
    padding: 0;
    background: var(--bg);
    color: var(--text);
    font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
    font-size: 16px;
    line-height: 1.4;
    overflow-x: hidden;
  }}
  header {{
    position: sticky;
    top: 0;
    z-index: 20;
    background: rgba(15, 20, 26, 0.96);
    border-bottom: 1px solid var(--border);
    padding: 10px 14px;
  }}
  .header-top {{
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
    margin-bottom: 8px;
  }}
  h1 {{
    margin: 0;
    font-size: 1.25rem;
    font-weight: 700;
  }}
  .meta {{
    font-size: 0.85rem;
    color: var(--muted);
  }}
  .meta a {{
    color: #7cc4fa;
    text-decoration: none;
  }}
  .tabs {{
    display: flex;
    gap: 6px;
    overflow-x: auto;
    padding-bottom: 2px;
    scrollbar-width: thin;
  }}
  .tab-btn {{
    background: var(--surface);
    color: var(--text);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 8px 12px;
    font-size: 0.92rem;
    font-weight: 600;
    cursor: pointer;
    white-space: nowrap;
  }}
  .tab-btn.active {{
    background: var(--accent);
    border-color: var(--accent);
    color: #ffffff;
  }}
  .tab-count {{
    opacity: 0.85;
    font-weight: 500;
  }}
  main {{
    max-width: 1100px;
    margin: 0 auto;
    padding: 12px 14px 36px 14px;
  }}
  .warn-banner {{
    background: #332701;
    border: 1px solid #8a6d04;
    color: #ffd666;
    padding: 8px 12px;
    border-radius: 8px;
    margin-bottom: 12px;
    font-size: 0.85rem;
  }}
  .tab-panel {{
    display: none;
    scroll-margin-top: 120px;
  }}
  .tab-panel.active {{
    display: block;
  }}
  .scroll-anchor {{
    height: 1px;
    scroll-margin-top: 125px;
  }}
  .events-list {{
    display: flex;
    flex-direction: column;
    gap: 10px;
  }}
  .event-card {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 12px 14px;
    scroll-margin-top: 125px;
  }}
  .ev-top {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
    margin-bottom: 6px;
  }}
  .ev-time {{
    font-weight: 700;
    font-size: 1rem;
    color: #7cc4fa;
  }}
  .ev-sport {{
    font-size: 0.78rem;
    font-weight: 700;
    text-transform: uppercase;
    background: var(--surface-2);
    padding: 2px 8px;
    border-radius: 6px;
    color: var(--muted);
  }}
  .badge {{
    font-size: 0.72rem;
    font-weight: 700;
    padding: 2px 7px;
    border-radius: 6px;
    text-transform: uppercase;
  }}
  .badge-live {{
    background: var(--live);
    color: #ffffff;
  }}
  .badge-upcoming {{
    background: #1f6feb;
    color: #ffffff;
  }}
  .badge-fav {{
    background: var(--fav);
    color: #111111;
  }}
  .ev-src {{
    margin-left: auto;
    font-size: 0.75rem;
    color: var(--muted);
  }}
  .ev-title {{
    font-size: 1.05rem;
    font-weight: 600;
    margin-bottom: 4px;
  }}
  .comp {{
    display: block;
    font-size: 0.88rem;
    color: var(--muted);
    margin-bottom: 6px;
  }}
  .channels {{
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    margin-top: 6px;
  }}
  .ch {{
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 2px 8px;
    font-size: 0.82rem;
    color: #dce6f2;
  }}
  .empty-msg {{
    color: var(--muted);
    padding: 16px 4px;
  }}
  .live-sections {{
    margin-top: 28px;
    display: grid;
    grid-template-columns: 1fr;
    gap: 20px;
  }}
  @media (min-width: 780px) {{
    .live-sections {{
      grid-template-columns: 1fr 1fr;
    }}
  }}
  .live-box {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 14px;
  }}
  .live-box h2 {{
    margin: 0 0 10px 0;
    font-size: 1.05rem;
  }}
  .stream-grid {{
    display: flex;
    flex-direction: column;
    gap: 6px;
    max-height: 360px;
    overflow-y: auto;
  }}
  .stream-link {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 10px;
    padding: 7px 10px;
    border-radius: 7px;
    background: var(--surface-2);
    color: var(--text);
    text-decoration: none;
    font-size: 0.88rem;
  }}
  .stream-link:hover, .stream-link:focus {{
    outline: 2px solid var(--accent);
  }}
  .stream-src {{
    font-size: 0.75rem;
    color: var(--muted);
    white-space: nowrap;
  }}
</style>
</head>
<body>
<header id="site-header">
  <div class="header-top">
    <h1>Agenda Deportiva</h1>
    <div class="meta">Actualizado: {html.escape(updated_str)}{fctv_info}</div>
  </div>
  <nav class="tabs" role="tablist" aria-label="Franjas horarias">
    {"".join(tab_buttons_html)}
  </nav>
</header>

<main>
  {err_banner}
  <div id="panels-container">
    {"".join(panels_html)}
  </div>

  <section class="live-sections">
    <div class="live-box">
      <h2>NUVIO Live Sports</h2>
      {nuvio_html}
    </div>
    <div class="live-box">
      <h2>CDN Live TV</h2>
      {cdn_html}
    </div>
  </section>
</main>

<script>
(function() {{
  const INITIAL_TAB = {initial_tab_json};
  const tabButtons = Array.from(document.querySelectorAll('.tab-btn'));
  const tabPanels = Array.from(document.querySelectorAll('.tab-panel'));
  const headerEl = document.getElementById('site-header');

  function getHeaderOffset() {{
    return (headerEl ? headerEl.getBoundingClientRect().height : 110) + 12;
  }}

  function scrollToTargetInPanel(panel, shouldScroll) {{
    if (!shouldScroll || !panel) return;
    const liveOrNext = panel.querySelector('.event-card[data-live="1"]') || panel.querySelector('.event-card');
    const offset = getHeaderOffset();
    if (liveOrNext) {{
      const rect = liveOrNext.getBoundingClientRect();
      const targetY = Math.max(0, window.scrollY + rect.top - offset);
      window.scrollTo({{ top: targetY, behavior: 'auto' }});
    }} else {{
      window.scrollTo({{ top: 0, behavior: 'auto' }});
    }}
  }}

  function activateTab(tabId, shouldScroll) {{
    tabButtons.forEach(btn => {{
      const isMatch = btn.dataset.tab === tabId;
      btn.classList.toggle('active', isMatch);
      btn.setAttribute('aria-selected', isMatch ? 'true' : 'false');
    }});
    let activePanel = null;
    tabPanels.forEach(panel => {{
      const isMatch = panel.dataset.panel === tabId;
      panel.classList.toggle('active', isMatch);
      if (isMatch) activePanel = panel;
    }});
    scrollToTargetInPanel(activePanel, shouldScroll);
  }}

  tabButtons.forEach(btn => {{
    btn.addEventListener('click', () => {{
      activateTab(btn.dataset.tab, true);
    }});
  }});

  function initView() {{
    activateTab(INITIAL_TAB, true);
  }}

  if (document.readyState === 'loading') {{
    document.addEventListener('DOMContentLoaded', initView);
  }} else {{
    initView();
  }}
  window.addEventListener('load', () => {{
    const currentBtn = document.querySelector('.tab-btn.active');
    const currentTab = currentBtn ? currentBtn.dataset.tab : INITIAL_TAB;
    activateTab(currentTab, true);
  }});
}})();
</script>
</body>
</html>
"""
