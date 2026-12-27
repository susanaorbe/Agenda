import json
import os
from datetime import datetime
from zoneinfo import ZoneInfo


def generate_html(
    agenda_events: list[dict],
    daddylive_domain: str = "dlstreams.pk",
    daddylive_channels: list[dict] | None = None,
) -> str:
    base_dir = os.path.dirname(os.path.abspath(__file__))
    tpl_path = os.path.join(base_dir, "templates", "agenda.html")
    js_path = os.path.join(base_dir, "static", "agenda.js")
    css_path = os.path.join(base_dir, "static", "agenda.css")

    with open(tpl_path, "r", encoding="utf-8") as f:
        tpl = f.read()
    with open(js_path, "r", encoding="utf-8") as f:
        agenda_js = f.read()
    agenda_css = ""
    if os.path.exists(css_path):
        with open(css_path, "r", encoding="utf-8") as f:
            agenda_css = f.read()

    now_madrid = datetime.now(ZoneInfo("Europe/Madrid"))
    fecha_act = now_madrid.strftime("%d/%m/%Y %H:%M")
    today_date_str = now_madrid.strftime("%Y-%m-%d")

    ddl_json = (
        json.dumps(daddylive_channels or [], ensure_ascii=False)
        .replace("</", "<\\/")
    )
    embedded_channels_json = "[]"
    auth_hash = os.environ.get("AGENDA_AUTH_HASH", "")
    auth_ver = os.environ.get("AGENDA_AUTH_VER", "")

    agenda_js_rendered = (
        agenda_js
        .replace("{TODAY_DATE_STR}", today_date_str)
        .replace("{DADDYLIVE_ACTIVE_DOMAIN}", daddylive_domain)
        .replace("{EMBEDDED_CHANNELS_JSON}", embedded_channels_json)
        .replace("{AUTH_HASH}", auth_hash)
        .replace("{AUTH_VER}", auth_ver)
    )

    rows_html = ""
    html = (
        tpl
        .replace("{AGENDA_CSS}", agenda_css)
        .replace("{DADDYLIVE_ACTIVE_DOMAIN}", daddylive_domain)
        .replace("{FECHA_ACT}", fecha_act)
        .replace("{FUTBOLENLATV_ROWS_HTML}", rows_html)
        .replace("{EMBEDDED_DADDYLIVE_CHANNELS_JSON}", ddl_json)
        .replace("{AGENDA_JS}", agenda_js_rendered)
    )
    return html
