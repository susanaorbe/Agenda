from datetime import date, datetime, timedelta
import json
import os
import re
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

from config import (
    DADDYLIVE_DIRECTORY_URL,
    DATE_RE,
    EVENT_CLEANUP_TRAIL_RE,
    EVENT_TEXT_RE,
    FCTV_DIRECTORY_URL,
    REQUEST_HEADERS,
    REQUEST_TIMEOUT,
    WIDGET_URL,
    contains_previo_or_previa,
    create_http_session,
    get_spain_timezone,
    normalize_search_text,
)
from rules import (
    clean_fctv_card_lines,
    event_similarity_key,
    get_sport_and_competition,
    is_event_allowed_by_futbolenlatv_rules,
    normalize_competition_label,
    normalize_event_title,
    parse_motor_event,
    parse_row_elements,
)

FCTV_DIRECTORY_PRIMARY_URL = "https://link-pages.pages.dev/fctvlink"
FCTV_DEFAULT_ACTIVE_DOMAIN = "fctv33go.rest"

BLOCKED_FCTV_DOMAINS = {
    "heylink.me",
    "link-pages.pages.dev",
    "www.heylink.me",
    "taplink.cc",
    "taplink.at",
    "mob.bio",
    "www.mob.bio",
    "cloudflare.com",
    "www.cloudflare.com",
    "challenges.cloudflare.com",
    "google.com",
    "www.google.com",
    "apple.com",
    "apps.apple.com",
    "play.google.com",
    "facebook.com",
    "www.facebook.com",
    "instagram.com",
    "www.instagram.com",
    "tiktok.com",
    "www.tiktok.com",
    "x.com",
    "twitter.com",
    "youtube.com",
    "www.youtube.com",
    "t.me",
}


def _is_blocked_fctv_domain(domain: str) -> bool:
    host = (domain or "").strip().lower()
    if not host:
        return True
    return any(host == b or host.endswith(f".{b}") for b in BLOCKED_FCTV_DOMAINS)


def _extract_host(url_or_href: str, base: str = FCTV_DIRECTORY_PRIMARY_URL) -> str:
    parsed = urlparse(urljoin(base, (url_or_href or "").strip()))
    if parsed.scheme not in ("http", "https"):
        return ""
    host = (parsed.netloc or "").split("@")[-1].split(":")[0].lower()
    if not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", host):
        return ""
    return host


def _has_whole_word(text_norm: str, words: list[str]) -> bool:
    if not text_norm or not words:
        return False
    escaped = "|".join(re.escape(w) for w in words)
    return bool(re.search(rf"(?<![a-z0-9])(?:{escaped})(?![a-z0-9])", text_norm))


def update_channels_json_from_api():
    api_url = "https://api.cdnlivetv.tv/api/v1/channels/?user=cdnlivetv&plan=free"
    try:
        with create_http_session() as session:
            response = session.get(api_url, headers=REQUEST_HEADERS, timeout=10)
            if response.status_code == 200:
                data = response.json()
                with open("channels.json", "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
                print("Catálogo de canales actualizado desde la API correctamente.")
    except Exception as e:
        print(f"Aviso: No se pudo actualizar channels.json desde la API ({e}). Usando versión local.")


def get_active_daddylive_domain() -> str:
    candidate_domains: list[str] = []
    seen: set[str] = set()

    def _collect_from_html(html_text: str) -> None:
        soup = BeautifulSoup(html_text, "html.parser")
        for a in soup.find_all("a", href=True):
            href = (a.get("href") or "").strip()
            if not href.startswith(("http://", "https://")):
                continue
            parsed = urlparse(href)
            domain = (parsed.netloc or "").split("@")[-1].split(":")[0].lower()
            if not domain or domain in {"daddylive.pk", "www.daddylive.pk"}:
                continue
            if not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", domain):
                continue

            parent_txt = normalize_search_text(
                a.parent.get_text(" ", strip=True) if a.parent else a.get_text(" ", strip=True)
            )
            if "offline" in parent_txt and "online" not in parent_txt:
                continue

            if domain not in seen:
                seen.add(domain)
                candidate_domains.append(domain)

    try:
        with create_http_session() as session:
            resp = session.get(
                DADDYLIVE_DIRECTORY_URL,
                headers=REQUEST_HEADERS,
                timeout=REQUEST_TIMEOUT,
                allow_redirects=True,
            )
            if resp.status_code < 500 and resp.text:
                _collect_from_html(resp.text)
    except Exception as e:
        print(f"Aviso HTTP leyendo {DADDYLIVE_DIRECTORY_URL}: {e}")

    if not candidate_domains:
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(
                    headless=True,
                    args=["--disable-blink-features=AutomationControlled", "--no-sandbox"],
                )
                context = browser.new_context(
                    user_agent=REQUEST_HEADERS["User-Agent"],
                    timezone_id="Europe/Madrid",
                )
                page = context.new_page()
                try:
                    page.goto(DADDYLIVE_DIRECTORY_URL, timeout=25000, wait_until="domcontentloaded")
                    page.wait_for_timeout(1500)
                    _collect_from_html(page.content())
                finally:
                    context.close()
                    browser.close()
        except Exception as e:
            print(f"Aviso Playwright leyendo {DADDYLIVE_DIRECTORY_URL}: {e}")

    with create_http_session() as session:
        for domain in candidate_domains:
            try:
                check = session.get(
                    f"https://{domain}/",
                    headers=REQUEST_HEADERS,
                    timeout=8,
                    allow_redirects=True,
                )
                if check.status_code < 500:
                    final_host = (urlparse(check.url).netloc or domain).split("@")[-1].split(":")[0].lower()
                    active = final_host or domain
                    print(f"   -> Dominio DaddyLive activo validado: {active}")
                    return active
            except Exception:
                continue

    if candidate_domains:
        print(f"   -> Dominio DaddyLive candidato seleccionado sin respuesta directa: {candidate_domains[0]}")
        return candidate_domains[0]

    print("Aviso: No se pudo resolver ningún dominio activo de DaddyLive; usando fallback thedaddy.li.")
    return "thedaddy.li"


def fetch_daddylive_24_7_channels(domain: str) -> list[dict]:
    clean_domain = (
        str(domain or "thedaddy.li")
        .strip()
        .replace("https://", "")
        .replace("http://", "")
        .strip("/")
    ) or "thedaddy.li"
    base_url = f"https://{clean_domain}/"
    page_url = urljoin(base_url, "24-7-channels.php")

    html_text = ""
    try:
        with create_http_session() as session:
            resp = session.get(
                page_url,
                headers=REQUEST_HEADERS,
                timeout=REQUEST_TIMEOUT,
                allow_redirects=True,
            )
            if resp.status_code < 400 and resp.text:
                html_text = resp.text
    except Exception as e:
        print(f"Aviso HTTP leyendo {page_url}: {e}")

    if not html_text:
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(
                    headless=True,
                    args=["--disable-blink-features=AutomationControlled", "--no-sandbox"],
                )
                context = browser.new_context(
                    user_agent=REQUEST_HEADERS["User-Agent"],
                    timezone_id="Europe/Madrid",
                )
                page = context.new_page()
                try:
                    page.goto(page_url, timeout=25000, wait_until="domcontentloaded")
                    page.wait_for_timeout(1200)
                    html_text = page.content()
                finally:
                    context.close()
                    browser.close()
        except Exception as e:
            print(f"Aviso Playwright leyendo {page_url}: {e}")

    if not html_text:
        return []

    soup = BeautifulSoup(html_text, "html.parser")
    channels: list[dict] = []
    seen_keys: set[tuple[str, str]] = set()

    for a in soup.find_all("a", href=True):
        name = re.sub(r"\s+", " ", a.get_text(" ", strip=True)).strip()
        href = (a.get("href") or "").strip()
        if not name or not href or href.startswith(("#", "javascript:", "mailto:")):
            continue

        full_url = urljoin(page_url, href)
        key = (normalize_search_text(name), full_url)
        if key in seen_keys:
            continue
        seen_keys.add(key)

        m_id = re.search(r"(?:[?&]id=|stream-)(\d+)", full_url)
        stream_id = m_id.group(1) if m_id else ""

        channels.append({
            "id": f"ddl-{len(channels) + 1}",
            "stream_id": stream_id,
            "name": name,
            "url": full_url,
            "logo": "",
            "source": "daddylive",
            "badge": "DDL",
        })

    print(f"   -> Canales DaddyLive 24/7 obtenidos: {len(channels)}")
    return channels


def _validate_fctv_domain(candidate_domain: str, strict: bool = True) -> str | None:
    domain = (candidate_domain or "").strip().lower()
    if domain.startswith(("http://", "https://")):
        domain = _extract_host(domain, FCTV_DIRECTORY_PRIMARY_URL)
    if not domain or _is_blocked_fctv_domain(domain):
        return None
    try:
        with create_http_session() as session:
            resp = session.get(
                f"https://{domain}/es?ptst=1",
                headers=REQUEST_HEADERS,
                timeout=10,
                allow_redirects=True,
            )
            final_host = (urlparse(resp.url).netloc or domain).split("@")[-1].split(":")[0].lower()
            if _is_blocked_fctv_domain(final_host):
                return None
            if strict and resp.status_code >= 400:
                return None
            return final_host or domain
    except Exception:
        return None if strict else domain


def _resolve_fctv_domain_from_heylink(directory_url: str) -> str | None:
    clean_dir_url = (directory_url or FCTV_DIRECTORY_PRIMARY_URL).strip().rstrip("]")
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                args=["--disable-blink-features=AutomationControlled", "--no-sandbox"],
            )
            context = browser.new_context(
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/122.0.0.0 Safari/537.36"
                ),
                timezone_id="Europe/Madrid",
            )
            page = context.new_page()
            candidate_urls: list[str] = []
            debug_items: list[str] = []
            page_title = ""
            final_page_url = clean_dir_url
            is_not_found = False
            is_cf_challenge = False

            try:
                page.goto(clean_dir_url, timeout=35000, wait_until="domcontentloaded")
                try:
                    page.wait_for_selector("a[href], button[data-href], [role='link']", timeout=15000)
                except Exception:
                    pass
                page.wait_for_timeout(3000)

                page_title = (page.title() or "").strip()
                final_page_url = page.url
                body_text = (page.inner_text("body") or "").lower()
                if (
                    "no encontrada" in page_title.lower()
                    or "not found" in page_title.lower()
                    or "no podemos encontrar la página" in body_text
                ):
                    is_not_found = True
                is_cf_challenge = (
                    "just a moment" in page_title.lower()
                    or "cf-browser-verification" in body_text
                    or "checking your browser" in body_text
                )

                if not is_not_found and not is_cf_challenge:
                    raw_items = page.evaluate(r"""() => {
                        const out = [];
                        const nodes = document.querySelectorAll('a[href], button, [role="link"], [data-href], [data-url]');
                        for (const el of nodes) {
                            const txt = (el.innerText || el.textContent || '').trim();
                            const aria = (el.getAttribute('aria-label') || '').trim();
                            const href = (el.getAttribute('href') || el.getAttribute('data-href') || el.getAttribute('data-url') || '').trim();
                            out.push({ txt, aria, href, tag: el.tagName.toLowerCase() });
                        }
                        return out;
                    }""")

                    priority_hrefs: list[str] = []
                    fallback_hrefs: list[str] = []

                    for item in raw_items:
                        txt = (item.get("txt") or "").strip()
                        aria = (item.get("aria") or "").strip()
                        href = (item.get("href") or "").strip()
                        txt_u = normalize_search_text(txt).upper()
                        aria_u = normalize_search_text(aria).upper()

                        if len(debug_items) < 12:
                            debug_items.append(f"{item.get('tag')}: txt={txt!r} aria={aria!r} href={href!r}")

                        if any(k in txt_u for k in ("APK", "TVBOX", "TV / TVBOX", "TELEGRAM", "TG")):
                            continue

                        if href and not href.startswith(("#", "mailto:", "javascript:")):
                            abs_href = urljoin(final_page_url, href)
                            host = _extract_host(abs_href, final_page_url)
                            if host and not _is_blocked_fctv_domain(host):
                                if (
                                    "OFFICIAL LINK" in txt_u
                                    or "OFFICIAL LINK" in aria_u
                                    or txt_u == "LINK"
                                    or aria_u == "LINK"
                                    or "FCTV" in txt_u
                                    or "FCTV" in aria_u
                                ):
                                    if abs_href not in priority_hrefs:
                                        priority_hrefs.append(abs_href)
                                elif abs_href not in fallback_hrefs:
                                    fallback_hrefs.append(abs_href)

                    candidate_urls = priority_hrefs + fallback_hrefs
            finally:
                context.close()
                browser.close()

        if is_not_found:
            print(f"Aviso: {clean_dir_url} devolvió 404 en HeyLink.me.")
            return None

        if is_cf_challenge:
            print(f"Aviso: Cloudflare bloqueó {clean_dir_url} (Just a moment...).")
            return None

        for cand_url in candidate_urls:
            domain = _extract_host(cand_url, clean_dir_url)
            active = _validate_fctv_domain(domain, strict=True)
            if active:
                print(f"   -> Dominio FCTV activo validado desde heylink.me: {active}")
                return active

        print(f"Aviso: No se encontró el botón Official Link en heylink.me (items={debug_items}).")
        return None
    except Exception as e:
        print(f"Aviso: Error consultando {clean_dir_url} ({e}).")
        return None


def get_dynamic_domain() -> str | None:
    env_dir = (os.getenv("FCTV_DIRECTORY_URL") or FCTV_DIRECTORY_URL or FCTV_DIRECTORY_PRIMARY_URL).strip()
    env_active_domain = (
        os.getenv("FCTV_DOMAIN")
        or os.getenv("FCTV_BASE_URL")
        or FCTV_DEFAULT_ACTIVE_DOMAIN
    ).strip()

    resolved_from_dir = _resolve_fctv_domain_from_heylink(env_dir)
    if resolved_from_dir:
        return resolved_from_dir

    validated_fallback = _validate_fctv_domain(env_active_domain, strict=False)
    if validated_fallback:
        print(f"   -> Usando dominio FCTV activo de respaldo: {validated_fallback}")
        return validated_fallback

    print("Aviso: FCTV33 se omitirá: ni el directorio ni el dominio activo de respaldo son válidos.")
    return None


def dismiss_consent_banner(page) -> None:
    try:
        consent_root = page.locator(".fc-consent-root").first
        if consent_root.count() == 0 or not consent_root.is_visible(timeout=800):
            return

        candidate_buttons = consent_root.locator(
            "button.fc-cta-consent, button[aria-label*='consent' i], button[aria-label*='accept' i], "
            "button[aria-label*='aceptar' i], button[aria-label*='consentir' i], "
            "button:has-text('Consentir'), button:has-text('Aceptar'), "
            "button:has-text('Accept'), button:has-text('Consent'), button:has-text('Agree')"
        )
        for i in range(candidate_buttons.count()):
            btn = candidate_buttons.nth(i)
            try:
                if btn.is_visible(timeout=500) and btn.is_enabled():
                    btn.click(timeout=1500)
                    page.wait_for_timeout(500)
                    return
            except Exception:
                continue

        page.evaluate("""() => {
            for (const el of document.querySelectorAll('.fc-consent-root')) {
                el.style.display = 'none';
            }
        }""")
        page.wait_for_timeout(200)
    except Exception:
        pass


def _navigate_and_settle_fctv_page(page, url: str) -> None:
    try:
        page.goto(url, timeout=20000, wait_until="domcontentloaded")
    except Exception as exc:
        if "ERR_ABORTED" not in str(exc):
            raise
        page.wait_for_timeout(1200)
        try:
            page.wait_for_load_state("domcontentloaded", timeout=10000)
        except Exception:
            pass

    page.wait_for_timeout(1000)
    try:
        page.wait_for_load_state("networkidle", timeout=4000)
    except Exception:
        pass
    page.wait_for_timeout(400)


def fetch_fctv_events(domain: str, today_date: date) -> dict:
    fctv_events_by_sport = {
        "football": [],
        "basketball": [],
        "tennis": [],
        "motorsport": [],
    }
    base_url = f"https://{domain}"
    target_url = f"{base_url}/es?ptst=1"
    time_re = re.compile(r"\b(\d{1,2}):(\d{2})\b")

    def is_event_detail_url(href: str) -> bool:
        parsed = urlparse(href)
        path = (parsed.path or href.split("?", 1)[0]).lower()
        forbidden_filenames = {
            "football.html", "basketball.html", "tennis.html", "motorsport.html",
            "motor.html", "motorsports.html", "futbol.html", "baloncesto.html",
            "tenis.html", "live.html", "others.html", "index.html", "",
        }
        filename = path.split("/")[-1]
        if filename in forbidden_filenames or path in {"/", "/es", "/es/"}:
            return False
        if "-match-" not in path:
            return False
        return True

    def is_relevant_fctv_category(path_str: str) -> bool:
        p_low = path_str.strip("/").lower()
        if not p_low or "-match-" in p_low:
            return False
        if p_low in {"es", "en", "pt", "fr", "de", "it"}:
            return False
        if re.search(r"-(?:19|20)\d{2}(?:\.html)?$", p_low):
            return False
        sport_tokens = (
            "football", "basketball", "tennis", "motorsport", "motor",
            "futbol", "baloncesto", "tenis", "euroleague", "euroliga",
            "nba", "acb", "laliga", "champions", "atp", "wta", "f1", "motogp",
            "united-cup", "united", "davis-cup",
        )
        return any(tok in p_low for tok in sport_tokens)

    spain_tz = get_spain_timezone()

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--disable-blink-features=AutomationControlled", "--no-sandbox"],
        )
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
            timezone_id="Europe/Madrid",
        )
        page = context.new_page()
        try:
            _navigate_and_settle_fctv_page(page, target_url)
            category_links = page.evaluate(r"""() => {
                const links = [];
                for (const a of document.querySelectorAll('a[href]')) {
                    const href = a.getAttribute('href');
                    if (href && !links.includes(href)) links.push(href);
                }
                return links;
            }""")
            valid_categories = []
            seen_cats = set()
            for link in category_links:
                if link.startswith("mailto:") or "javascript:" in link or "taplink" in link or "heylink.me" in link:
                    continue
                path_l = urlparse(link).path.strip("/")
                if path_l and "." in path_l and not path_l.endswith(".html"):
                    continue
                if is_relevant_fctv_category(path_l) and path_l not in seen_cats:
                    seen_cats.add(path_l)
                    valid_categories.append(path_l)
            priority_cats = [
                "es/basketball.html", "es/basketball", "basketball.html", "basketball",
                "es/football.html", "es/football", "es/tennis.html", "es/tennis",
                "es/motorsport.html", "es/motorsport",
            ]
            ordered_cats = list(dict.fromkeys(priority_cats + valid_categories))[:18]
            global_seen_urls = set()
            for cat in ordered_cats:
                cat_url = urljoin(base_url, f"/{cat}")
                if "?" not in cat_url:
                    cat_url += "?ptst=1"
                try:
                    _navigate_and_settle_fctv_page(page, cat_url)
                    try:
                        page.wait_for_selector('a[href*="-match-"]', timeout=3500)
                    except Exception:
                        page.wait_for_timeout(600)
                    candidate_cards = page.evaluate(r"""() => {
                        const out = [];
                        const seen = new Set();
                        for (const a of document.querySelectorAll('a[href]')) {
                            const href = a.getAttribute('href') || '';
                            if (!href || seen.has(a.href)) continue;
                            seen.add(a.href);
                            const cardText = (a.parentElement?.innerText || a.innerText || '').trim();
                            out.push({ href: a.href, cardText, dataAttrs: '' });
                        }
                        return out;
                    }""")
                    for item in candidate_cards:
                        href = item.get("href", "")
                        if not is_event_detail_url(href) or contains_previo_or_previa(href, item.get("cardText", "")):
                            continue
                        full_url = urljoin(page.url or base_url, href)
                        parsed_url = urlparse(full_url)
                        path_lower = parsed_url.path.lower()
                        detected_sport_key, detected_sport_label, detected_icon = "football", "FÚTBOL", "⚽"
                        if any(k in path_lower for k in ["/tennis/", "/es/tennis/", "/tenis/", "/es/tenis/", "united-cup", "davis-cup"]):
                            detected_sport_key, detected_sport_label, detected_icon = "tennis", "TENIS", "🎾"
                        elif any(k in path_lower for k in ["/basketball/", "/es/basketball/", "/baloncesto/", "/es/baloncesto/"]):
                            detected_sport_key, detected_sport_label, detected_icon = "basketball", "BALONCESTO", "🏀"
                        elif any(k in path_lower for k in ["/motorsport/", "/es/motorsport/", "/motor/", "/es/motor/"]):
                            detected_sport_key, detected_sport_label, detected_icon = "motorsport", "MOTOR", "🏆"
                        canonical_url = f"{parsed_url.scheme}://{parsed_url.netloc}{parsed_url.path}"
                        if canonical_url in global_seen_urls:
                            continue
                        t_match = time_re.search(item.get("cardText", ""))
                        if not t_match:
                            continue
                        extracted_time = f"{int(t_match.group(1)):02d}:{t_match.group(2)}"
                        path_parts = [part for part in parsed_url.path.split("/") if part]
                        match_idx = next((i for i, part in enumerate(path_parts) if "-match-" in part), -1)
                        comp_segment = path_parts[match_idx] if match_idx >= 0 else (path_parts[-2] if len(path_parts) >= 2 else "")
                        filename = path_parts[match_idx + 1] if match_idx >= 0 and match_idx + 1 < len(path_parts) else (path_parts[-1] if path_parts else "")
                        comp_str = re.sub(r"-\d{4,}$", "", comp_segment.split("-match-", 1)[0]).replace("-", " ").upper().strip()
                        event_str = re.sub(r"\s+", " ", re.sub(r"\.html?$", "", filename, flags=re.IGNORECASE).replace("-vs-", " - ").replace("-", " ")).strip().upper()
                        allowed, is_fav, final_sport_label, final_icon, final_comp, final_event, comp_key = is_event_allowed_by_futbolenlatv_rules(
                            detected_sport_label, comp_str, event_str, clean_fctv_card_lines(item.get("cardText", "").splitlines())
                        )
                        if not allowed:
                            continue
                        global_seen_urls.add(canonical_url)
                        bucket_key = {"FÚTBOL": "football", "BALONCESTO": "basketball", "TENIS": "tennis", "MOTOR": "motorsport"}.get(final_sport_label, detected_sport_key)
                        fctv_events_by_sport[bucket_key].append({
                            "date_obj": today_date,
                            "hora": extracted_time,
                            "deporte": final_sport_label,
                            "icono": final_icon,
                            "competicion": final_comp,
                            "evento": final_event,
                            "tv_list": [],
                            "fctv_url": full_url,
                            "is_filtered": bool(is_fav),
                            "is_configured": True,
                            "comp_key": comp_key,
                            "source": "fctv33",
                        })
                except Exception as e:
                    print(f"   Aviso escaneando categoría {cat}: {e}")
        finally:
            browser.close()
    return fctv_events_by_sport


def fetch_and_parse_agenda() -> list[dict]:
    futbolenlatv_results = []
    seen_events = set()
    spain_tz = get_spain_timezone()
    today_date = datetime.now(spain_tz).date()
    current_date_obj = today_date

    dynamic_domain = get_dynamic_domain()
    if dynamic_domain:
        fctv_events_by_sport = fetch_fctv_events(dynamic_domain, today_date)
        for sport_key, events_list in fctv_events_by_sport.items():
            for ev in events_list:
                ev_copy = dict(ev)
                ev_copy["source"] = "fctv33"
                comp_canon = normalize_competition_label(ev_copy["competicion"])
                ev_canon = normalize_event_title(ev_copy["evento"], comp_canon)
                ev_copy["competicion"] = comp_canon
                ev_copy["evento"] = ev_canon
                event_key = ("fctv33", ev_copy["date_obj"], ev_copy["hora"], normalize_search_text(comp_canon), normalize_search_text(ev_canon))
                if event_key not in seen_events:
                    seen_events.add(event_key)
                    futbolenlatv_results.append(ev_copy)

    try:
        with create_http_session() as session:
            response = session.get(WIDGET_URL, headers=REQUEST_HEADERS, timeout=REQUEST_TIMEOUT)
            response.raise_for_status()
        soup = BeautifulSoup(response.content, "html.parser")
        elements = soup.find_all("tr") or soup.find_all(["article", "li", "div", "section", "p"])
        for element in elements:
            if not hasattr(element, "get_text"):
                continue
            el_text = element.get_text(" ", strip=True)
            date_match = DATE_RE.search(el_text)
            if date_match:
                try:
                    d, m, y = map(int, date_match.groups())
                    current_date_obj = date(y, m, d)
                except ValueError:
                    pass
            time_clean, event_str, channels, tournament, text_lines = parse_row_elements(element)
            if not time_clean or not channels or contains_previo_or_previa(el_text, event_str, tournament, *text_lines):
                continue
            tv_blob = " ".join(channels).lower()
            blob = normalize_search_text(f"{' '.join(text_lines)} {tournament} {tv_blob}")
            comp_name, motor_event_title, is_fav = parse_motor_event(blob, tournament, text_lines)
            if comp_name:
                comp_label = normalize_competition_label(comp_name)
                motor_ev_canon = normalize_event_title(motor_event_title, comp_label)
                event_key = ("futbolenlatv", current_date_obj, time_clean, comp_label, normalize_search_text(motor_ev_canon))
                if event_key in seen_events:
                    continue
                seen_events.add(event_key)
                futbolenlatv_results.append({
                    "date_obj": current_date_obj, "hora": time_clean, "deporte": "MOTOR", "icono": "🏆",
                    "competicion": comp_label, "evento": motor_ev_canon, "tv_list": channels, "fctv_url": "",
                    "is_filtered": bool(is_fav), "is_configured": True, "comp_key": "motor", "source": "futbolenlatv",
                })
                continue
            sport, icon, competition, is_favorite, is_configured, custom_event, comp_key = get_sport_and_competition(blob, tournament, tv_blob, text_lines)
            if not sport:
                continue
            competition_label = normalize_competition_label(competition)
            final_event = re.sub(r"^[\s\-–—]+|[\s\-–—]+$", "", EVENT_CLEANUP_TRAIL_RE.sub("", custom_event or event_str)).strip()
            if not EVENT_TEXT_RE.search(final_event):
                continue
            final_ev_canon = normalize_event_title(final_event, competition_label)
            event_key = ("futbolenlatv", current_date_obj, time_clean, normalize_search_text(competition_label), normalize_search_text(final_ev_canon))
            if event_key in seen_events:
                continue
            seen_events.add(event_key)
            futbolenlatv_results.append({
                "date_obj": current_date_obj, "hora": time_clean, "deporte": sport.upper(), "icono": icon,
                "competicion": competition_label, "evento": final_ev_canon, "tv_list": channels, "fctv_url": "",
                "is_filtered": bool(is_favorite), "is_configured": is_configured, "comp_key": comp_key, "source": "futbolenlatv",
            })
    except Exception as e:
        print(f"Error cargando la agenda general: {e}")

    futbolenlatv_results.sort(key=event_similarity_key)
    return futbolenlatv_results
