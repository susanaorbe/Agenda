import os
import sys

from renderer import generate_html
from scrapers import (
    fetch_and_parse_agenda,
    fetch_sport_tv_guide_favorite_events,
    get_sources_health,
    update_channels_json_from_api,
)


def main() -> int:
    update_channels_json_from_api()
    futbolenlatv_events = fetch_and_parse_agenda()
    sport_tv_guide_events = fetch_sport_tv_guide_favorite_events()

    health = get_sources_health()
    total_events = len(futbolenlatv_events) + len(sport_tv_guide_events)

    print("=== Resumen de salud del scraping ===")
    for source_name, info in health.items():
        print(
            f" - {source_name}: raw={info['raw_items']}, "
            f"parsed={info['parsed_items']}, warnings={len(info['warnings'])}"
        )
        for warn in info["warnings"]:
            print(f"   ! {warn}")

    html = generate_html(futbolenlatv_events, sport_tv_guide_events)
    with open("index.html", "w", encoding="utf-8") as f:
        f.write(html)

    strict_mode = os.getenv("STRICT_SCRAPE_CHECK", "").strip().lower() in {"1", "true", "yes"}
    min_events = int(os.getenv("MIN_EXPECTED_EVENTS", "1") or "1")

    if total_events < min_events:
        msg = (
            f"ERROR: Se obtuvieron {total_events} eventos "
            f"(mínimo esperado: {min_events}). Posible fallo de selectores o bloqueo de fuentes."
        )
        if strict_mode:
            print(msg, file=sys.stderr)
            return 1
        print(f"AVISO: {msg} (STRICT_SCRAPE_CHECK desactivado; se mantiene ejecución).")

    return 0


if __name__ == "__main__":
    sys.exit(main())
