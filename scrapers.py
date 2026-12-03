from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from config import (
    CDN_LIVE_URL,
    FUTBOLENLATV_URL,
    NUVIO_LIVE_URL,
    REQUEST_TIMEOUT,
    SPORT_TV_GUIDE_URL,
    TAPLINK_FCTV_URL,
    TZ,
    USER_AGENT,
)
from rules import classify_event_status, normalize_sport, normalize_text


def _get_session() -> requests.Session:
    s = requests.Session()
    s.headers.update(
        {
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
        }
    )
    return s


def _fetch_html(url: str, session: Optional[requests.Session] = None) -> str:
    sess = session or _get_session()
    resp = sess.get(url, timeout=REQUEST_TIMEOUT)
    resp.raise_for_status()
    resp.encoding = resp.apparent_encoding or "utf-8"
    return resp.text


def _parse_hhmm(time_str: str, base_dt: datetime) -> Optional[datetime]:
    if not time_str:
        return None
    m = re.search(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", time_str.strip())
    if not m:
        return None
    hour = int(m.group(1))
    minute = int(m.group(2))
    return base_dt.replace(hour=hour, minute=minute, second=0, microsecond=0, tzinfo=TZ)


def resolve_fctv33_url(session: Optional[requests.Session] = None) -> str:
    sess = session or _get_session()
    html = _fetch_html(TAPLINK_FCTV_URL, sess)
    soup = BeautifulSoup(html, "html.parser")

    for a in soup.find_all("a", href=True):
        href = (a["href"] or "").strip()
        text = normalize_text(a.get_text(" ", strip=True))
        if not href.startswith("http"):
            continue
        if "taplink" in urlparse(href).netloc.lower():
            continue
        if "fctv" in href.lower() or "fctv" in text or "33" in text:
            return href

    for m in re.finditer(r"https?://[^\s\"\'<>()]+", html):
        candidate = m.group(0).rstrip(".,;)")
        if "taplink" not in urlparse(candidate).netloc.lower() and "fctv" in candidate.lower():
            return candidate

    return "https://fctv33.com/"


def scrape_futbolenlatv(now_dt: datetime, session: Optional[requests.Session] = None) -> List[Dict[str, Any]]:
    sess = session or _get_session()
    html = _fetch_html(FUTBOLENLATV_URL, sess)
    soup = BeautifulSoup(html, "html.parser")
    events: List[Dict[str, Any]] = []

    rows = soup.select("tr, .match-row, .event-row, .party-row, li")
    for row in rows:
        txt = row.get_text(" | ", strip=True)
        if not txt or ":" not in txt:
            continue

        time_match = re.search(r"\b([01]?\d|2[0-3]:[0-5]\d)\b", txt)
        if not time_match:
            continue
        time_str = time_match.group(1)
        start_dt = _parse_hhmm(time_str, now_dt)

        links = [a.get_text(" ", strip=True) for a in row.find_all("a") if a.get_text(" ", strip=True)]
        channels = [c for c in links if len(c) <= 35 and not re.search(r"\b[01]?\d:[0-5]\d\b", c)]

        cells = [c.get_text(" ", strip=True) for c in row.find_all(["td", "th", "div", "span"]) if c.get_text(" ", strip=True)]
        title = ""
        competition = ""

        for c in cells:
            if re.fullmatch(r"[01]?\d:[0-5]\d", c):
                continue
            if any(sep in c for sep in (" - ", " vs ", " – ", " — ")) and len(c) > 5 and not title:
                title = c
            elif not competition and len(c) > 3 and c != title and c not in channels:
                competition = c

        if not title:
            parts = [p.strip() for p in txt.split("|") if p.strip()]
            for p in parts:
                if re.fullmatch(r"[01]?\d:[0-5]\d", p):
                    continue
                if len(p) > 4:
                    title = p
                    break

        if not title:
            continue

        sport = normalize_sport(f"{competition} {title} fútbol")
        info = classify_event_status(start_dt, now_dt, is_upcoming_section=False)

        events.append(
            {
                "source": "FUTBOLENLATV",
                "sport": sport,
                "time_str": time_str,
                "start_dt": start_dt,
                "title": title,
                "competition": competition,
                "channels": list(dict.fromkeys(channels)),
                "tab": info["tab"],
                "status": info["status"],
                "is_live": info["is_live"],
            }
        )

    return events


def _parse_generic_agenda_page(
    url: str,
    source_name: str,
    now_dt: datetime,
    session: Optional[requests.Session] = None,
) -> List[Dict[str, Any]]:
    sess = session or _get_session()
    html = _fetch_html(url, sess)
    soup = BeautifulSoup(html, "html.parser")
    events: List[Dict[str, Any]] = []

    current_sport = ""
    is_upcoming = False

    for elem in soup.find_all(["h1", "h2", "h3", "h4", "tr", "li", "div"]):
        tag = elem.name
        text_clean = elem.get_text(" ", strip=True)
        if not text_clean:
            continue

        if tag in ("h1", "h2", "h3", "h4"):
            norm_h = normalize_text(text_clean)
            if any(k in norm_h for k in ("proximamente", "upcoming", "tomorrow", "manana", "mañana")):
                is_upcoming = True
            elif any(k in norm_h for k in ("hoy", "today", "live", "en vivo")):
                is_upcoming = False
            sport_cand = normalize_sport(text_clean)
            if sport_cand in {"FÚTBOL", "BALONCESTO", "TENIS", "MOTOR"}:
                current_sport = sport_cand
            continue

        if tag not in ("tr", "li", "div"):
            continue
        if tag == "div" and elem.find(["tr", "div"], recursive=False):
            continue

        time_m = re.search(r"\b([01]?\d|2[0-3]:[0-5]\d)\b", text_clean)
        if not time_m:
            continue

        time_str = time_m.group(1)
        start_dt = _parse_hhmm(time_str, now_dt)

        sport_cand = normalize_sport(f"{current_sport} {text_clean}")
        if not sport_cand:
            continue

        channels = [
            a.get_text(" ", strip=True)
            for a in elem.find_all("a")
            if a.get_text(" ", strip=True) and len(a.get_text(" ", strip=True)) <= 35
        ]

        title = re.sub(rf"\b{re.escape(time_str)}\b", "", text_clean).strip(" -|:/")
        for ch in channels:
            title = title.replace(ch, "").strip(" -|:/")
        title = re.sub(r"\s+", " ", title).strip()
        if not title:
            continue

        info = classify_event_status(start_dt, now_dt, is_upcoming_section=is_upcoming)
        events.append(
            {
                "source": source_name,
                "sport": sport_cand,
                "time_str": time_str,
                "start_dt": start_dt,
                "title": title,
                "competition": "",
                "channels": list(dict.fromkeys(channels)),
                "tab": info["tab"],
                "status": info["status"],
                "is_live": info["is_live"],
            }
        )

    return events


def scrape_fctv33(now_dt: datetime, session: Optional[requests.Session] = None) -> Tuple[str, List[Dict[str, Any]]]:
    sess = session or _get_session()
    resolved_url = resolve_fctv33_url(sess)
    events = _parse_generic_agenda_page(resolved_url, "FCTV33", now_dt, sess)
    return resolved_url, events


def scrape_sport_tv_guide(now_dt: datetime, session: Optional[requests.Session] = None) -> List[Dict[str, Any]]:
    sess = session or _get_session()
    return _parse_generic_agenda_page(SPORT_TV_GUIDE_URL, "SPORT_TV_GUIDE", now_dt, sess)


def _scrape_live_links(base_url: str, source_label: str, session: Optional[requests.Session] = None) -> List[Dict[str, Any]]:
    sess = session or _get_session()
    html = _fetch_html(base_url, sess)
    soup = BeautifulSoup(html, "html.parser")
    items: List[Dict[str, Any]] = []
    seen_urls = set()

    for a in soup.find_all("a", href=True):
        href = urljoin(base_url, (a["href"] or "").strip())
        label = a.get_text(" ", strip=True)
        if not href.startswith("http") or href in seen_urls:
            continue
        parsed = urlparse(href)
        if not parsed.netloc:
            continue
        if label and len(label) <= 90:
            seen_urls.add(href)
            items.append(
                {
                    "source": source_label,
                    "name": label,
                    "url": href,
                }
            )

    if not items:
        for m in re.finditer(r"https?://[^\s\"\'<>()]+\.(?:m3u8|ts|php|html?)[^\s\"\'<>()]*", html, re.I):
            u = m.group(0)
            if u not in seen_urls:
                seen_urls.add(u)
                items.append(
                    {
                        "source": source_label,
                        "name": u.split("/")[-1] or source_label,
                        "url": u,
                    }
                )

    return items[:60]


def scrape_nuvio_live(session: Optional[requests.Session] = None) -> List[Dict[str, Any]]:
    return _scrape_live_links(NUVIO_LIVE_URL, "NUVIO Live Sports", session)


def scrape_cdn_live(session: Optional[requests.Session] = None) -> List[Dict[str, Any]]:
    return _scrape_live_links(CDN_LIVE_URL, "CDN Live TV", session)
