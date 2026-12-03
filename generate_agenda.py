from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List

from config import now_madrid
from renderer import render_agenda_html
from rules import deduplicate_events
from scrapers import (
    _get_session,
    scrape_cdn_live,
    scrape_fctv33,
    scrape_futbolenlatv,
    scrape_nuvio_live,
    scrape_sport_tv_guide,
)


def main() -> None:
    now_dt = now_madrid()
    session = _get_session()
    all_events: List[Dict[str, Any]] = []
    errors: List[str] = []
    fctv33_url = ""
    nuvio_items: List[Dict[str, Any]] = []
    cdn_items: List[Dict[str, Any]] = []

    try:
        all_events.extend(scrape_futbolenlatv(now_dt, session=session))
    except Exception as exc:
        errors.append(f"FUTBOLENLATV: {exc}")

    try:
        fctv33_url, fctv_events = scrape_fctv33(now_dt, session=session)
        all_events.extend(fctv_events)
    except Exception as exc:
        errors.append(f"FCTV33: {exc}")

    try:
        all_events.extend(scrape_sport_tv_guide(now_dt, session=session))
    except Exception as exc:
        errors.append(f"SPORT_TV_GUIDE: {exc}")

    try:
        nuvio_items = scrape_nuvio_live(session=session)
    except Exception as exc:
        errors.append(f"NUVIO: {exc}")

    try:
        cdn_items = scrape_cdn_live(session=session)
    except Exception as exc:
        errors.append(f"CDN_LIVE: {exc}")

    clean_events = deduplicate_events(all_events)
    html_output = render_agenda_html(
        events=clean_events,
        now_dt=now_dt,
        fctv33_url=fctv33_url,
        nuvio_items=nuvio_items,
        cdn_items=cdn_items,
        errors=errors,
    )

    out_dir = Path(os.environ.get("AGENDA_OUTPUT_DIR", "docs"))
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / "index.html"
    out_file.write_text(html_output, encoding="utf-8")


if __name__ == "__main__":
    main()
