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

FCTV_DIRECTORY_PRIMARY_URL = "https://heylink.me/fctvlink"
FCTV_DEFAULT_ACTIVE_DOMAIN = "fctv33go.rest"

BLOCKED_FCTV_DOMAINS = {
    "heylink.me",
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
    """Comprueba si alguna palabra aparece como palabra completa en un texto normalizado."""
    if not text_norm or not words:
        return False
    escaped = "|".join(re.escape(w) for w in words)
    return bool(re.search(rf"(?<![a-z0-9])(?:{escaped})(?![a-z0-9])", text_norm))


def update_channels_json_from_api():
    """Consulta la API oficial de CDN Live TV y actualiza channels.json correctamente."""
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
    """Obtiene el primer dominio activo de DaddyLive consultando https://daddylive.pk/."""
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


def _extract_daddylive_stream_sources(page, channel_url: str, stream_id: str) -> list[dict]:
    """Intenta obtener las URLs de iframe/stream reales de un canal (incluyendo PLAYER 1..7) sin incluir watch.php."""
    sources: list[dict] = []
    seen_urls: set[str] = set()
    observed_urls: list[str] = []

    def _is_valid_player_url(raw_u: str) -> str:
        clean_u = (raw_u or "").strip()
        if not clean_u or clean_u.startswith(("data:", "blob:", "javascript:")):
            return ""
        abs_u = urljoin(channel_url, clean_u)
        parsed_u = urlparse(abs_u)
        if parsed_u.scheme not in ("http", "https") or not parsed_u.netloc:
            return ""
        path_l = (parsed_u.path or "").lower()
        if "/watch.php" in path_l:
            return ""
        if any(ext in path_l for ext in (".css", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".woff", ".woff2")):
            return ""
        return abs_u

    def _add(label: str, raw_u: str) -> None:
        abs_u = _is_valid_player_url(raw_u)
        if not abs_u or abs_u in seen_urls:
            return
        seen_urls.add(abs_u)
        sources.append({"label": label, "url": abs_u})

    def _record_observed(raw_u: str) -> None:
        abs_u = _is_valid_player_url(raw_u)
        if abs_u and abs_u not in observed_urls:
            observed_urls.append(abs_u)

    def _on_request(req) -> None:
        if req.resource_type in ("document", "iframe"):
            _record_observed(req.url)

    def _on_frame_nav(frame) -> None:
        if frame != page.main_frame:
            _record_observed(frame.url)

    page.on("request", _on_request)
    page.on("framenavigated", _on_frame_nav)

    try:
        page.goto(channel_url, timeout=18000, wait_until="domcontentloaded")
        page.wait_for_timeout(1200)

        def _collect_current_iframes(prefix: str) -> None:
            iframe_srcs = page.evaluate("""() => {
                const out = [];
                for (const el of document.querySelectorAll('iframe')) {
                    const src = el.getAttribute('src') || el.getAttribute('data-src') || el.src || '';
                    if (src) out.push(src);
                }
                return out;
            }""")
            for idx, src in enumerate(iframe_srcs, start=1):
                label = prefix if idx == 1 else f"{prefix} ({idx})"
                _add(label, src)

        _collect_current_iframes("Player 1")

        player_buttons = page.evaluate("""() => {
            const re = /^(?:player|server|stream|ch|canal|opci[oó]n)\\s*#?\\s*([1-9]|10)$/i;
            const results = [];
            const seenText = new Set();
            const roots = [document];
            for (const f of document.querySelectorAll('iframe')) {
                try { if (f.contentDocument) roots.push(f.contentDocument); } catch (_) {}
            }
            for (const root of roots) {
                const els = root.querySelectorAll('button, a, [role="tab"], [data-player], [onclick]');
                for (const el of els) {
                    const txt = (el.innerText || el.textContent || '').replace(/\\s+/g, ' ').trim();
                    const m = txt.match(re);
                    if (!m) continue;
                    const key = txt.toLowerCase();
                    if (seenText.has(key)) continue;
                    seenText.add(key);
                    results.push({ text: txt, num: parseInt(m[1], 10) });
                }
            }
            results.sort((a, b) => a.num - b.num);
            return results;
        }""")

        for btn in player_buttons[:10]:
            label = f"Player {btn['num']}"
            before_count = len(observed_urls)
            try:
                loc = page.get_by_role("button", name=re.compile(rf"^\s*{re.escape(btn['text'])}\s*$", re.I)).first
                if loc.count() == 0:
                    loc = page.locator("button, a, [role='tab']").filter(
                        has_text=re.compile(rf"^\s*{re.escape(btn['text'])}\s*$", re.I)
                    ).first
                if loc.count() > 0:
                    loc.click(timeout=2500)
                    page.wait_for_timeout(900)
                    _collect_current_iframes(label)
                    for obs_u in observed_urls[before_count:]:
                        if obs_u != channel_url and obs_u not in seen_urls:
                            _add(label, obs_u)
                            break
            except Exception:
                continue
    except Exception:
        pass
    finally:
        try:
            page.remove_listener("request", _on_request)
            page.remove_listener("framenavigated", _on_frame_nav)
        except Exception:
            pass

    parsed_ch = urlparse(channel_url)
    origin = f"{parsed_ch.scheme or 'https'}://{parsed_ch.netloc}" if parsed_ch.netloc else ""
    if origin and stream_id:
        _add("Cast", f"{origin}/cast/stream-{stream_id}.php")
        _add("Stream", f"{origin}/stream/stream-{stream_id}.php")

    return sources


def fetch_daddylive_24_7_channels(domain: str) -> list[dict]:
    """Obtiene los canales 24/7 de DaddyLive desde /24-7-channels.php."""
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
            "sources": [],
            "logo": "",
            "source": "daddylive",
            "badge": "DDL",
        })

    resolve_limit = 0
    try:
        resolve_limit = max(0, int(os.getenv("DADDYLIVE_RESOLVE_SOURCES_LIMIT", "0")))
    except ValueError:
        resolve_limit = 0

    if resolve_limit > 0 and channels:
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
                    for ch in channels[:resolve_limit]:
                        ch["sources"] = _extract_daddylive_stream_sources(
                            page, ch["url"], ch.get("stream_id", "")
                        )
                finally:
                    context.close()
                    browser.close()
        except Exception as e:
            print(f"Aviso resolviendo sources de DaddyLive: {e}")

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
    """Intenta resolver el dominio activo de FCTV33 desde heylink.me (Official Link)."""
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

                        if any(k in txt_u for k in ("APK", "TVBOX", "TV / TVBOX", "TELEGRAM")):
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
    """
    1. Intenta resolver el dominio activo desde https://heylink.me/fctvlink (o FCTV_DIRECTORY_URL).
    2. Si no puede, usa el dominio activo configurado/por defecto (FCTV_DOMAIN / fctv33go.rest).
    """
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
    """Intenta cerrar o aceptar el banner de consentimiento (fc-consent-root) si bloquea la vista."""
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
    """Navega a una URL de FCTV33 tolerando redirecciones/ERR_ABORTED y estabilizando el contexto."""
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
    """Extrae eventos de FCTV33 filtrados estrictamente por las reglas de FUTBOLENLATV."""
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
                    if (href && !links.includes(href)) {
                        links.push(href);
                    }
                }
                return links;
            }""")

            valid_categories = []
            seen_cats = set()
            for link in category_links:
                if link.startswith("mailto:") or "javascript:" in link or "taplink" in link or "heylink.me" in link:
                    continue
                parsed_l = urlparse(link)
                path_l = parsed_l.path.strip("/")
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
            ordered_cats = []
            for pc in priority_cats:
                if pc not in ordered_cats:
                    ordered_cats.append(pc)
            for c in valid_categories:
                if c not in ordered_cats:
                    ordered_cats.append(c)
            valid_categories = ordered_cats[:18]
            global_seen_urls = set()

            for cat in valid_categories:
                cat_url = urljoin(base_url, f"/{cat}")
                if "?" not in cat_url:
                    cat_url += "?ptst=1"

                try:
                    _navigate_and_settle_fctv_page(page, cat_url)
                    try:
                        page.wait_for_selector('a[href*="-match-"]', timeout=3500)
                    except Exception:
                        page.wait_for_timeout(600)

                    for _ in range(3):
                        try:
                            page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
                            page.wait_for_timeout(200)
                        except Exception:
                            break
                    try:
                        page.evaluate("window.scrollTo(0, 0)")
                    except Exception:
                        pass

                    candidate_cards = page.evaluate(r"""() => {
                        const out = [];
                        const seen = new Set();
                        const timePattern = / \d{1,2}:\d{2} /;
                        for (const a of document.querySelectorAll('a[href]')) {
                            const href = a.getAttribute('href') || '';
                            if (!href) continue;
                            const absolute = a.href;
                            if (seen.has(absolute)) continue;
                            seen.add(absolute);

                            let node = a;
                            let cardText = (a.innerText || a.textContent || '').trim();
                            let bestNode = a;

                            for (let level = 0; level < 6 && node && node.parentElement; level++) {
                                const parent = node.parentElement;
                                const matchLinks = parent.querySelectorAll('a[href*="-match-"]');
                                if (matchLinks.length > 1) {
                                    break;
                                }
                                bestNode = parent;
                                const txt = (parent.innerText || parent.textContent || '').trim();
                                if (timePattern.test(txt)) {
                                    cardText = txt;
                                }
                                node = parent;
                            }

                            cardText = (bestNode.innerText || bestNode.textContent || cardText).trim();

                            const dataAttrs = [];
                            for (const el of [bestNode, ...bestNode.querySelectorAll('*')]) {
                                for (const attr of el.attributes) {
                                    if (attr.name.startsWith('data-') || attr.name === 'datetime' || attr.name === 'title') {
                                        dataAttrs.push(attr.name + '=' + attr.value);
                                    }
                                }
                            }

                            out.push({
                                href: absolute,
                                cardText,
                                dataAttrs: dataAttrs.join(' | ')
                            });
                        }
                        return out;
                    }""")

                    valid_candidates = [
                        item for item in candidate_cards
                        if is_event_detail_url(item.get("href", ""))
                    ]

                    month_map = {
                        "ene": 1, "jan": 1, "feb": 2, "mar": 3, "abr": 4, "apr": 4,
                        "may": 5, "jun": 6, "jul": 7, "ago": 8, "aug": 8,
                        "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dic": 12, "dec": 12,
                    }

                    def parse_fctv_datetime(item_dict: dict) -> tuple[date | None, str]:
                        card_text = item_dict.get("cardText", "")
                        data_attrs = item_dict.get("dataAttrs", "")
                        text_norm = normalize_search_text(card_text)

                        t_match = time_re.search(card_text)
                        if not t_match:
                            return None, ""
                        extracted_t = f"{int(t_match.group(1)):02d}:{t_match.group(2)}"

                        has_explicit_past_marker = _has_whole_word(text_norm, ["ayer", "yesterday"])
                        if has_explicit_past_marker:
                            return today_date - timedelta(days=1), extracted_t

                        dm_match = re.search(r"\b(\d{1,2})[/-](\d{1,2})(?:[/-](20\d{2}))?\b", card_text)
                        if dm_match:
                            try:
                                d_val, m_val = int(dm_match.group(1)), int(dm_match.group(2))
                                y_val = int(dm_match.group(3)) if dm_match.group(3) else today_date.year
                                if not dm_match.group(3) and m_val < today_date.month - 6:
                                    y_val += 1
                                return date(y_val, m_val, d_val), extracted_t
                            except ValueError:
                                pass

                        txt_date_match = re.search(
                            r"\b(\d{1,2})\s+(?:de\s+)?([a-z]{3,10})\b|\b([a-z]{3,10})\s+(\d{1,2})\b",
                            text_norm,
                        )
                        if txt_date_match:
                            if txt_date_match.group(1) and txt_date_match.group(2):
                                d_str, mon_str = txt_date_match.group(1), txt_date_match.group(2)[:3]
                            else:
                                mon_str, d_str = txt_date_match.group(3)[:3], txt_date_match.group(4)
                            if mon_str in month_map:
                                try:
                                    m_val = month_map[mon_str]
                                    d_val = int(d_str)
                                    y_val = today_date.year + (1 if m_val < today_date.month - 6 else 0)
                                    return date(y_val, m_val, d_val), extracted_t
                                except ValueError:
                                    pass

                        if _has_whole_word(text_norm, ["hoy", "today"]):
                            return today_date, extracted_t
                        if _has_whole_word(text_norm, ["manana", "tomorrow"]):
                            return today_date + timedelta(days=1), extracted_t

                        iso_text_match = re.search(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})(?:[T\s]+(\d{1,2}):(\d{2}))?", card_text)
                        if iso_text_match:
                            try:
                                y, m, d = int(iso_text_match.group(1)), int(iso_text_match.group(2)), int(iso_text_match.group(3))
                                ev_d = date(y, m, d)
                                if iso_text_match.group(4) and iso_text_match.group(5):
                                    return ev_d, f"{int(iso_text_match.group(4)):02d}:{int(iso_text_match.group(5)):02d}"
                                return ev_d, extracted_t
                            except ValueError:
                                pass

                        time_attr_pairs = re.findall(
                            r"(?:datetime|data-(?:time|start|date|timestamp|kickoff|ts)[a-z0-9_-]*)=([^|]+)",
                            data_attrs,
                            flags=re.IGNORECASE,
                        )
                        time_attrs_blob = " | ".join(time_attr_pairs)

                        iso_attr_match = re.search(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})(?:[T\s]+(\d{1,2}):(\d{2}))?", time_attrs_blob)
                        if iso_attr_match:
                            try:
                                y, m, d = int(iso_attr_match.group(1)), int(iso_attr_match.group(2)), int(iso_attr_match.group(3))
                                ev_d = date(y, m, d)
                                if ev_d >= today_date:
                                    if iso_attr_match.group(4) and iso_attr_match.group(5):
                                        return ev_d, f"{int(iso_attr_match.group(4)):02d}:{int(iso_attr_match.group(5)):02d}"
                                    return ev_d, extracted_t
                            except ValueError:
                                pass

                        ts_match = re.search(r"\b(1[7-9]\d{8}|2\d{9})(\d{3})?\b", time_attrs_blob)
                        if ts_match:
                            try:
                                ts_sec = int(ts_match.group(1))
                                dt_spain = datetime.fromtimestamp(ts_sec, tz=spain_tz)
                                ev_d = dt_spain.date()
                                if ev_d >= today_date:
                                    return ev_d, f"{dt_spain.hour:02d}:{dt_spain.minute:02d}"
                            except Exception:
                                pass

                        return today_date, extracted_t

                    for item in valid_candidates:
                        href = item.get("href", "")
                        if not href:
                            continue
                        if contains_previo_or_previa(href, item.get("cardText", "")):
                            continue

                        full_url = urljoin(page.url or base_url, href)
                        parsed_url = urlparse(full_url)

                        path_lower = parsed_url.path.lower()
                        if any(
                            k in path_lower
                            for k in (
                                "/volleyball/", "/es/volleyball/", "/voleibol/", "/es/voleibol/",
                                "silla-de-ruedas", "wheelchair",
                            )
                        ):
                            continue

                        detected_sport_key = "football"
                        detected_sport_label = "FÚTBOL"
                        detected_icon = "⚽"

                        if any(k in path_lower for k in ["/tennis/", "/es/tennis/", "/tenis/", "/es/tenis/"]):
                            detected_sport_key = "tennis"
                            detected_sport_label = "TENIS"
                            detected_icon = "🎾"
                        elif any(k in path_lower for k in ["/basketball/", "/es/basketball/", "/baloncesto/", "/es/baloncesto/"]):
                            detected_sport_key = "basketball"
                            detected_sport_label = "BALONCESTO"
                            detected_icon = "🏀"
                        elif any(k in path_lower for k in ["/motorsport/", "/es/motorsport/", "/motor/", "/es/motor/"]):
                            detected_sport_key = "motorsport"
                            detected_sport_label = "MOTOR"
                            detected_icon = "🏆"

                        canonical_url = f"{parsed_url.scheme}://{parsed_url.netloc}{parsed_url.path}"
                        if canonical_url in global_seen_urls:
                            continue

                        current_event_date, extracted_time = parse_fctv_datetime(item)
                        if not current_event_date or not extracted_time or extracted_time == "LIVE":
                            continue

                        if current_event_date < today_date:
                            continue

                        path_parts = [part for part in parsed_url.path.split("/") if part]
                        comp_str = detected_sport_label
                        event_str = "EVENTO FCTV33"
                        try:
                            match_idx = next((i for i, part in enumerate(path_parts) if "-match-" in part), -1)
                            if match_idx >= 0:
                                comp_segment = path_parts[match_idx]
                                raw_comp_slug = comp_segment.split("-match-", 1)[0]
                                filename = path_parts[match_idx + 1] if match_idx + 1 < len(path_parts) else ""
                            else:
                                filename = path_parts[-1] if path_parts else ""
                                comp_segment = path_parts[-2] if len(path_parts) >= 2 else ""
                                raw_comp_slug = re.sub(r"-\d{4,}$", "", comp_segment)

                            comp_str = re.sub(r"-\d{4,}$", "", raw_comp_slug).replace("-", " ").upper().strip()
                            filename = re.sub(r"\.html?$", "", filename, flags=re.IGNORECASE)
                            clean_slug = re.sub(r"-\d{1,2}-\d{4}$", "", filename)
                            clean_slug = re.sub(r"-vs-", " @VS_SEP@ ", clean_slug, flags=re.IGNORECASE)
                            event_str = clean_slug.replace("-", " ").replace("@VS_SEP@", "-").upper()
                            event_str = re.sub(r"\s+", " ", event_str).strip()
                        except Exception:
                            pass

                        if not event_str or event_str == "EVENTO FCTV33":
                            continue
                        if contains_previo_or_previa(comp_str, event_str):
                            continue

                        raw_lines = clean_fctv_card_lines(str(item.get("cardText", "")).splitlines())
                        title_candidate = event_str
                        if detected_sport_label == "MOTOR" and raw_lines:
                            non_comp_lines = [
                                ln for ln in raw_lines
                                if normalize_search_text(ln) not in {
                                    normalize_search_text(comp_str),
                                    "motor",
                                    "deportes de motor",
                                    "automovilismo",
                                    "motociclismo",
                                    "formula 1",
                                    "fórmula 1",
                                    "f1",
                                    "motogp",
                                    "moto gp",
                                }
                            ]
                            if non_comp_lines:
                                title_candidate = " - ".join(non_comp_lines).upper()

                        allowed, is_fav, final_sport_label, final_icon, final_comp, final_event, comp_key = is_event_allowed_by_futbolenlatv_rules(
                            sport_label=detected_sport_label,
                            competition_label=comp_str,
                            event_title=title_candidate,
                            raw_lines=raw_lines or [title_candidate],
                        )
                        if not allowed:
                            continue

                        bucket_map = {
                            "FÚTBOL": "football",
                            "BALONCESTO": "basketball",
                            "TENIS": "tennis",
                            "MOTOR": "motorsport",
                        }
                        bucket_key = bucket_map.get(final_sport_label, detected_sport_key)

                        if normalize_search_text(final_comp) == normalize_search_text(final_event):
                            final_comp = final_sport_label

                        query = parsed_url.query
                        if "icg=" not in query:
                            query = f"{query}&" if query else ""
                            query += "icg=RVM&ilang=es"
                        elif "ilang=" not in query:
                            query += "&ilang=es"
                        scheme = parsed_url.scheme or "https"
                        normalized_url = f"{scheme}://{parsed_url.netloc}{parsed_url.path}?{query}"

                        global_seen_urls.add(canonical_url)

                        fctv_events_by_sport[bucket_key].append({
                            "date_obj": current_event_date,
                            "hora": extracted_time,
                            "deporte": final_sport_label,
                            "icono": final_icon,
                            "competicion": final_comp,
                            "evento": final_event,
                            "tv_list": [],
                            "fctv_url": normalized_url,
                            "is_filtered": bool(is_fav),
                            "is_configured": True,
                            "comp_key": comp_key,
                            "source": "fctv33",
                        })
                except Exception as e:
                    print(f"   Aviso escaneando categoría {cat}: {e}")

        except Exception as e:
            print(f"Error general en exploración FCTV: {e}")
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
                event_key = (
                    "fctv33",
                    ev_copy["date_obj"],
                    ev_copy["hora"],
                    normalize_search_text(comp_canon),
                    normalize_search_text(ev_canon),
                )
                if event_key not in seen_events:
                    seen_events.add(event_key)
                    futbolenlatv_results.append(ev_copy)
    else:
        print("Aviso: FCTV33 se omitirá en esta generación: no hay un dominio activo válido.")

    try:
        with create_http_session() as session:
            response = session.get(WIDGET_URL, headers=REQUEST_HEADERS, timeout=REQUEST_TIMEOUT)
            response.raise_for_status()
        soup = BeautifulSoup(response.content, "html.parser")

        elements = soup.find_all("tr")
        if not elements:
            elements = soup.find_all(["article", "li", "div", "section", "p"])
        if not elements:
            elements = [node for node in soup.descendants if getattr(node, "name", None)]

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
            if not time_clean or not channels:
                continue
            if contains_previo_or_previa(el_text, event_str, tournament, *text_lines):
                continue

            tv_blob = " ".join(channels).lower()
            blob = normalize_search_text(f"{' '.join(text_lines)} {tournament} {tv_blob}")

            is_motor_row = bool(
                re.search(
                    r"(?<![a-z0-9])(?:formula\s*1|f1|formula\s*2|fia\s*formula\s*2|f2|motogp|moto\s*2|moto2|moto\s*3|moto3|formula\s*e|f[oó]rmula\s*e|indycar|indy\s*car|automovilismo|motociclismo|motor|libres|libre|fp\s*[1-3])(?![a-z0-9])",
                    blob,
                )
            )
            comp_name, motor_event_title, is_fav = parse_motor_event(blob, tournament, text_lines)
            if is_motor_row and not comp_name:
                continue
            if comp_name:
                comp_label = normalize_competition_label(comp_name)
                motor_ev_canon = normalize_event_title(motor_event_title, comp_label)
                event_key = ("futbolenlatv", current_date_obj, time_clean, comp_label, normalize_search_text(motor_ev_canon))
                if event_key in seen_events:
                    continue
                seen_events.add(event_key)

                futbolenlatv_results.append({
                    "date_obj": current_date_obj,
                    "hora": time_clean,
                    "deporte": "MOTOR",
                    "icono": "🏆",
                    "competicion": comp_label,
                    "evento": motor_ev_canon,
                    "tv_list": channels,
                    "fctv_url": "",
                    "is_filtered": bool(is_fav),
                    "is_configured": True,
                    "comp_key": "motor",
                    "source": "futbolenlatv",
                })
                continue

            sport, icon, competition, is_favorite, is_configured, custom_event, comp_key = get_sport_and_competition(
                blob, tournament, tv_blob, text_lines
            )

            if not sport:
                continue

            competition_label = normalize_competition_label(competition)
            normalized_competition = normalize_search_text(competition_label)
            if (
                normalized_competition == "brasil serie a"
                or ("brasil" in normalized_competition and "serie a" in normalized_competition)
            ):
                continue

            final_event = custom_event if custom_event else event_str
            if competition_label:
                comp_clean_pattern = re.compile(re.escape(competition_label), re.IGNORECASE)
                final_event = comp_clean_pattern.sub("", final_event)

            final_event = re.sub(r"^[\s\-–—]+|[\s\-–—]+$", "", final_event).strip()
            final_event = EVENT_CLEANUP_TRAIL_RE.sub("", final_event).strip()

            if not EVENT_TEXT_RE.search(final_event):
                continue

            final_ev_canon = normalize_event_title(final_event, competition_label)
            event_key = ("futbolenlatv", current_date_obj, time_clean, normalize_search_text(competition_label), normalize_search_text(final_ev_canon))
            if event_key in seen_events:
                continue
            seen_events.add(event_key)

            futbolenlatv_results.append({
                "date_obj": current_date_obj,
                "hora": time_clean,
                "deporte": sport.upper(),
                "icono": icon,
                "competicion": competition_label,
                "evento": final_ev_canon,
                "tv_list": channels,
                "fctv_url": "",
                "is_filtered": bool(is_favorite),
                "is_configured": is_configured,
                "comp_key": comp_key,
                "source": "futbolenlatv",
            })

    except Exception as e:
        print(f"Error cargando la agenda general: {e}")

    futbolenlatv_results.sort(key=event_similarity_key)
    return futbolenlatv_results