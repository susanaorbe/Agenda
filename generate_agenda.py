"""Orquestador principal para generar la Agenda Deportiva (FUTBOLENLATV y FCTV33)."""

import json
import os
from datetime import datetime
from zoneinfo import ZoneInfo

from config import TIMEZONE_NAME
from renderer import render_events_stack_html
from scrapers import merge_cross_source_events


def collect_events() -> list[dict]:
    # Integra aquí las llamadas a tus extractores de FUTBOLENLATV y FCTV33
    # devolviendo una lista de dicts normalizados con build_normalized_event(...).
    raw_events: list[dict] = []
    return merge_cross_source_events(raw_events)


def build_html_output(
    events: list[dict],
    template_html_path: str,
    css_path: str,
    js_path: str,
    channels_json_path: str = "channels.json",
) -> str:
    tz = ZoneInfo(TIMEZONE_NAME)
    now = datetime.now(tz)
    today_str = now.strftime("%Y-%m-%d")
    fecha_act_str = now.strftime("%d/%m/%Y %H:%M")

    with open(template_html_path, "r", encoding="utf-8") as f:
        html_tpl = f.read()
    with open(css_path, "r", encoding="utf-8") as f:
        css_str = f.read()
    with open(js_path, "r", encoding="utf-8") as f:
        js_str = f.read()

    embedded_channels = []
    if os.path.exists(channels_json_path):
        with open(channels_json_path, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, list):
                embedded_channels = data
            elif isinstance(data, dict):
                embedded_channels = data.get("channels") or data.get("data") or []

    rows_html = render_events_stack_html(events)

    return (
        html_tpl
        .replace("{AGENDA_CSS}", css_str)
        .replace("{AGENDA_JS}", js_str)
        .replace("{FECHA_ACT}", fecha_act_str)
        .replace("{TODAY_DATE_STR}", today_str)
        .replace("{FUTBOLENLATV_ROWS_HTML}", rows_html)
        .replace("{EMBEDDED_CHANNELS_JSON}", json.dumps(embedded_channels, ensure_ascii=False))
    )


def main() -> None:
    events = collect_events()
    output_html = build_html_output(
        events=events,
        template_html_path=os.path.join("templates", "agenda.html"),
        css_path=os.path.join("static", "agenda.css"),
        js_path=os.path.join("static", "agenda.js"),
        channels_json_path="channels.json",
    )
    os.makedirs("docs", exist_ok=True)
    with open(os.path.join("docs", "index.html"), "w", encoding="utf-8") as f:
        f.write(output_html)


if __name__ == "__main__":
    main()
