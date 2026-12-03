from datetime import date, datetime, timedelta
import json
import os
import re
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

from config import (
    DATE_RE,
    EVENT_CLEANUP_TRAIL_RE,
    EVENT_TEXT_RE,
    REQUEST_HEADERS,
    REQUEST_TIMEOUT,
    TAPLINK_URL,
    WIDGET_URL,
    clean_time,
    contains_previo_or_previa,
    create_http_session,
    get_spain_timezone,
    is_excluded_channel,
    normalize_search_text,
)
from rules import (
    clean_fctv_card_lines,
    event_similarity_key,
    get_sport_and_competition,
    is_event_allowed_by_futbolenlatv_rules,
    normalize_competition_label,
    parse_motor_event,
    parse_row_elements,
)

STG_MY_LEAGUES_URL = "https://sport-tv-guide.live/es/live/my-leagues"
STG_MY_TEAMS_URL = "https://sport-tv-guide.live/es/live/my-teams"
STG_FAVORITES_URL = "https://sport-tv-guide.live/es/live/my-favorites"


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


def get_dynamic_domain() -> str | None:
    """Devuelve el dominio activo de FCTV33 leyendo el botón LINK de Taplink."""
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
            link_href = None
            try:
                page.goto(TAPLINK_URL, timeout=35000, wait_until="domcontentloaded")
                page.wait_for_selector("a[href]", timeout=20000)
                page.wait_for_timeout(1500)

                anchors = page.locator("a[href]").all()
                for a in anchors:
                    txt = (a.inner_text() or "").strip().upper()
                    if txt == "LINK":
                        link_href = a.get_attribute("href")
                        break
            finally:
                context.close()
                browser.close()

        if not link_href:
            print("Aviso: No se encontró el botón LINK en Taplink. FCTV33 se omitirá.")
            return None

        parsed = urlparse(urljoin(TAPLINK_URL, link_href))
        domain = (parsed.netloc or "").split("@")[-1].split(":")[0].lower()

        if parsed.scheme not in ("http", "https") or not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", domain):
            print(f"Aviso: El botón LINK de Taplink apunta a un destino inválido ({link_href}). FCTV33 se omitirá.")
            return None
        if "taplink.cc" in domain or "taplink.at" in domain:
            print("Aviso: El botón LINK de Taplink sigue apuntando a Taplink. FCTV33 se omitirá.")
            return None

        with create_http_session() as session:
            resp = session.get(
                f"https://{domain}/es?ptst=1",
                headers=REQUEST_HEADERS,
                timeout=10,
                allow_redirects=True,
            )
            if resp.status_code >= 500:
                print(f"Aviso: El dominio activo {domain} no responde (HTTP {resp.status_code}). FCTV33 se omitirá.")
                return None

        print(f"   -> Dominio FCTV activo validado desde Taplink: {domain}")
        return domain
    except Exception as e:
        print(f"Aviso: No se pudo obtener el dominio activo desde Taplink ({e}). FCTV33 se omitirá.")
        return None


def _format_stg_channel(raw_name: str, country_code: str = "") -> str:
    txt = re.sub(r"\s+", " ", str(raw_name or "")).strip()
    if not txt:
        return ""
    txt = re.sub(r"\s+-\s+Live:.*$", "", txt, flags=re.IGNORECASE).strip()
    cc = re.sub(r"\s+", " ", str(country_code or "")).strip().upper()
    if cc and f"[{cc}]" not in txt.upper():
        return f"{txt} [{cc}]"
    return txt


def _clean_stg_card_channel_name(raw_name: str) -> str:
    """Limpia y normaliza el nombre de un canal tal como aparece en la tarjeta del listado."""
    txt = _format_stg_channel(raw_name)
    if not txt:
        return ""
    txt = re.sub(r"\s*[·/]+\s*", " ", txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt


def _prioritize_ficha_channel(channels: list[str]) -> list[str]:
    """Coloca el canal 'Ficha' (o 'Ficha [CC]') en primera posición si está presente."""
    ficha_items: list[str] = []
    other_items: list[str] = []
    for ch in channels:
        norm = normalize_search_text(ch)
        if norm == "ficha" or norm.startswith("ficha "):
            ficha_items.append(ch)
        else:
            other_items.append(ch)
    return ficha_items + other_items


def _login_sport_tv_guide_if_needed(page, target_url: str) -> None:
    """Inicia sesión en sport-tv-guide.live si hay credenciales configuradas y registra traza de diagnóstico."""
    user = (os.environ.get("SPORT_TV_GUIDE_USER") or "").strip()
    password = (os.environ.get("SPORT_TV_GUIDE_PASS") or "").strip()
    print(
        f"[STG LOGIN] creds_presentes={bool(user and password)} user_len={len(user)} url_inicial={page.url}"
    )
    if not user or not password:
        print("[STG LOGIN] omitido: faltan SPORT_TV_GUIDE_USER o SPORT_TV_GUIDE_PASS")
        return

    try:
        pass_input = page.locator('input[type="password"]').first
        if pass_input.count() == 0:
            login_trigger = page.locator(
                'a[href*="login"], button:has-text("Iniciar sesión"), button:has-text("Entrar"), '
                'button:has-text("Log in"), button:has-text("Sign in"), a:has-text("Iniciar sesión"), a:has-text("Log in")'
            ).first
            trigger_count = login_trigger.count()
            print(f"[STG LOGIN] pass_input_inicial=0 trigger_count={trigger_count}")
            if trigger_count > 0:
                login_trigger.click()
                page.wait_for_timeout(1000)

        user_input = page.locator(
            'input[type="email"], input[name*="user" i], input[name*="login" i], input[name*="email" i], input[type="text"]'
        ).first
        pass_input = page.locator('input[type="password"]').first
        u_cnt = user_input.count()
        p_cnt = pass_input.count()
        print(f"[STG LOGIN] campos_detectados user_input={u_cnt} pass_input={p_cnt}")

        if u_cnt > 0 and p_cnt > 0:
            user_input.fill(user)
            pass_input.fill(password)
            submit_btn = page.locator(
                'button[type="submit"], input[type="submit"], button:has-text("Iniciar"), '
                'button:has-text("Entrar"), button:has-text("Log in"), button:has-text("Sign in")'
            ).first
            if submit_btn.count() > 0:
                print("[STG LOGIN] enviando formulario mediante botón submit")
                submit_btn.click()
            else:
                print("[STG LOGIN] enviando formulario mediante Enter")
                pass_input.press("Enter")
            page.wait_for_timeout(1800)
            try:
                page.wait_for_load_state("networkidle", timeout=7000)
            except Exception:
                pass
            print(f"[STG LOGIN] url_tras_login={page.url}")
            if page.url.rstrip("/") != target_url.rstrip("/"):
                page.goto(target_url, timeout=30000, wait_until="domcontentloaded")
                page.wait_for_timeout(1200)
                print(f"[STG LOGIN] url_tras_volver_a_objetivo={page.url}")
        else:
            print("[STG LOGIN] no se encontró formulario de login visible (posible sesión ya activa o ruta distinta)")
    except Exception as exc:
        print(f"[STG LOGIN] error durante login: {exc}")


def _extract_stg_card_channels(match_div) -> list[str]:
    """Extrae exclusivamente los canales visibles en la tarjeta del evento dentro del listado,
    priorizando 'Ficha' en primer lugar."""
    channels: list[str] = []
    seen_keys: set[str] = set()

    station_nodes = match_div.select(
        ".stg-match-stations .stg-station, .stg-station, .stg-match-channels a, .stg-match-channels span"
    )
    if not station_nodes:
        station_nodes = match_div.select(
            "[class*='station'] img[alt], [class*='channel'] img[alt], a[href*='/channel/'], a[href*='/tv/']"
        )

    for node in station_nodes:
        if node.find_parent(id="fullGuide") or node.find_parent("table"):
            continue
        cc_el = node.select_one(".stg-station-country") if hasattr(node, "select_one") else None
        cc = cc_el.get_text(" ", strip=True) if cc_el else ""

        if getattr(node, "name", "") == "img":
            raw_title = (node.get("alt") or node.get("title") or "").strip()
        else:
            raw_title = (node.get("title") or "").strip() if hasattr(node, "get") else ""
            if not raw_title and hasattr(node, "select_one"):
                img = node.select_one("img[alt]")
                raw_title = (img.get("alt") or "").strip() if img else ""
            if not raw_title and hasattr(node, "get_text"):
                raw_title = re.sub(r"\s+", " ", node.get_text(" ", strip=True)).strip()

        formatted = _format_stg_channel(raw_title, cc)
        cleaned = _clean_stg_card_channel_name(formatted)
        if not cleaned or is_excluded_channel(cleaned):
            continue

        norm_key = normalize_search_text(cleaned)
        if norm_key and norm_key not in seen_keys:
            seen_keys.add(norm_key)
            channels.append(cleaned)

    return _prioritize_ficha_channel(channels)


def fetch_sport_tv_guide_favorite_events(today_date: date | None = None) -> list[dict]:
    """Extrae eventos de My Leagues, Mis equipos y Mis Favoritos de sport-tv-guide.live usando Playwright,
    mostrando únicamente los canales de la tarjeta del listado con 'Ficha' primero y registrando trazas."""
    spain_tz = get_spain_timezone()
    if today_date is None:
        today_date = datetime.now(spain_tz).date()

    sources = [
        ("my_leagues", STG_MY_LEAGUES_URL),
        ("my_teams", STG_MY_TEAMS_URL),
        ("favorites", STG_FAVORITES_URL),
    ]

    merged_events: dict[tuple, dict] = {}
    logged_in = False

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

        try:
            for view_name, page_url in sources:
                try:
                    page.goto(page_url, timeout=30000, wait_until="domcontentloaded")
                    if not logged_in:
                        _login_sport_tv_guide_if_needed(page, page_url)
                        logged_in = True

                    try:
                        page.wait_for_selector("section.stg-schedule-group, div.stg-match", timeout=8000)
                    except Exception:
                        page.wait_for_timeout(1200)
                except Exception as exc:
                    print(f"Aviso: Error cargando {page_url} con Playwright ({exc}).")
                    continue

                soup = BeautifulSoup(page.content(), "html.parser")
                raw_cards = (
                    soup.select("section.stg-schedule-group > div.stg-match")
                    or soup.select("div.stg-match")
                )
                print(f"   -> STG [{view_name}] ({page.url}): {len(raw_cards)} tarjetas .stg-match detectadas")

                if view_name == "my_teams":
                    matches_mb = [
                        re.sub(r"\s+", " ", c.get_text(" ", strip=True)).strip()
                        for c in raw_cards
                        if any(tok in normalize_search_text(c.get_text(" ", strip=True)) for tok in ("madrid", "barcelona"))
                    ]
                    print(
                        f"[STG MY_TEAMS SEARCH] madrid_o_barcelona_en_tarjetas={len(matches_mb)} "
                        f"muestras={matches_mb[:5]}"
                    )
                    body_norm = normalize_search_text(soup.get_text(" ", strip=True))
                    print(
                        f"[STG MY_TEAMS BODY] tiene_madrid={'madrid' in body_norm} "
                        f"tiene_barcelona={'barcelona' in body_norm} tiene_euroleague={'euroleague' in body_norm or 'euroliga' in body_norm}"
                    )

                sections = soup.select("section.stg-schedule-group")
                if not sections and raw_cards:
                    sections = [soup]

                for sec in sections:
                    sec_day_str = (sec.get("data-day") or "").strip() if hasattr(sec, "get") else ""
                    sec_date = None
                    if sec_day_str:
                        try:
                            sec_date = date.fromisoformat(sec_day_str)
                        except ValueError:
                            sec_date = None

                    match_nodes = (
                        sec.select(":scope > div.stg-match")
                        if hasattr(sec, "select") and sec is not soup
                        else soup.select("div.stg-match")
                    )
                    for match_div in match_nodes:
                        time_el = match_div.select_one("time")
                        dt_attr = (time_el.get("datetime") or "").strip() if time_el else ""
                        raw_time_txt = time_el.get_text(" ", strip=True) if time_el else ""

                        ev_date = sec_date
                        hora_clean = clean_time(raw_time_txt)
                        if dt_attr:
                            try:
                                dt_parsed = datetime.fromisoformat(dt_attr.replace("Z", "+00:00"))
                                if dt_parsed.tzinfo is not None:
                                    dt_parsed = dt_parsed.astimezone(spain_tz)
                                ev_date = dt_parsed.date()
                                hora_clean = f"{dt_parsed.hour:02d}:{dt_parsed.minute:02d}"
                            except ValueError:
                                if not ev_date and len(dt_attr) >= 10:
                                    try:
                                        ev_date = date.fromisoformat(dt_attr[:10])
                                    except ValueError:
                                        pass
                                if not hora_clean:
                                    hora_clean = clean_time(dt_attr)

                        if not ev_date:
                            ev_date = today_date
                        if ev_date < today_date or not hora_clean:
                            continue

                        link_el = match_div.select_one("a.stg-match-event-link")
                        title_raw = link_el.get_text(" ", strip=True) if link_el else ""
                        href_raw = (link_el.get("href") or "").strip() if link_el else ""
                        event_url = urljoin(page.url or page_url, href_raw) if href_raw else ""

                        sport_el = match_div.select_one(".stg-match-sport")
                        comp_el = match_div.select_one(".stg-match-competition")
                        sport_raw = sport_el.get_text(" ", strip=True) if sport_el else ""
                        comp_raw = (
                            comp_el.get_text(" ", strip=True)
                            if comp_el
                            else (match_div.get("data-primary-league") or match_div.get("data-league") or "")
                        )

                        print(
                            f"[STG RAW] view={view_name} fecha={ev_date} hora={hora_clean} "
                            f"deporte='{sport_raw}' comp='{comp_raw}' titulo='{title_raw}' url='{event_url}'"
                        )

                        if contains_previo_or_previa(title_raw, comp_raw, sport_raw):
                            print(f"[STG DROP] motivo=previo titulo='{title_raw}' comp='{comp_raw}' deporte='{sport_raw}'")
                            continue
                        if "warm up" in normalize_search_text(title_raw):
                            print(f"[STG DROP] motivo=warmup titulo='{title_raw}' comp='{comp_raw}' deporte='{sport_raw}'")
                            continue

                        allowed, _, final_sport, final_icon, final_comp, final_event, comp_key = (
                            is_event_allowed_by_futbolenlatv_rules(
                                sport_label=sport_raw,
                                competition_label=comp_raw,
                                event_title=title_raw,
                                raw_lines=[sport_raw, comp_raw, title_raw],
                            )
                        )
                        if not allowed:
                            print(f"[STG DROP] motivo=rules titulo='{title_raw}' comp='{comp_raw}' deporte='{sport_raw}'")
                            continue

                        event_channels = _extract_stg_card_channels(match_div)
                        comp_label = normalize_competition_label(final_comp)
                        print(
                            f"[STG KEEP] fecha={ev_date} hora={hora_clean} "
                            f"deporte='{final_sport}' comp='{comp_label}' evento='{final_event}' canales={event_channels}"
                        )

                        dedup_key = (
                            ev_date.isoformat(),
                            hora_clean,
                            normalize_search_text(final_sport),
                            normalize_search_text(comp_label),
                            normalize_search_text(final_event),
                        )

                        if dedup_key in merged_events:
                            existing = merged_events[dedup_key]
                            existing_keys = {normalize_search_text(c) for c in existing["tv_list"]}
                            for ch in event_channels:
                                k = normalize_search_text(ch)
                                if k and k not in existing_keys:
                                    existing_keys.add(k)
                                    existing["tv_list"].append(ch)
                            existing["tv_list"] = _prioritize_ficha_channel(existing["tv_list"])
                            if view_name not in existing["stg_views"]:
                                existing["stg_views"].append(view_name)
                            if not existing.get("event_url") and event_url:
                                existing["event_url"] = event_url
                        else:
                            merged_events[dedup_key] = {
                                "date_obj": ev_date,
                                "hora": hora_clean,
                                "deporte": final_sport.upper(),
                                "icono": final_icon,
                                "competicion": comp_label,
                                "evento": final_event.upper(),
                                "tv_list": event_channels,
                                "event_url": event_url,
                                "stg_views": [view_name],
                                "is_filtered": False,
                                "is_configured": True,
                                "comp_key": comp_key,
                                "source": "sport_tv_guide",
                            }
        finally:
            context.close()
            browser.close()

    result = list(merged_events.values())
    result.sort(key=event_similarity_key)
    print(f"   -> Total eventos STG válidos tras filtros: {len(result)}")
    return result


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

    time_re = re.compile(r"(\d{1,2}):(\d{2})")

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
                if link.startswith("mailto:") or "javascript:" in link or "taplink" in link:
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

                        dm_match = re.search(r"(\d{1,2})[/-](\d{1,2})(?:[/-](20\d{2}))?", card_text)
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
                            r"(\d{1,2})\s+(?:de\s+)?([a-z]{3,10})|([a-z]{3,10})\s+(\d{1,2})",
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

                        iso_text_match = re.search(r"(20\d{2})-(\d{1,2})-(\d{1,2})(?:[T\s]+(\d{1,2}):(\d{2}))?", card_text)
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

                        iso_attr_match = re.search(r"(20\d{2})-(\d{1,2})-(\d{1,2})(?:[T\s]+(\d{1,2}):(\d{2}))?", time_attrs_blob)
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

                        ts_match = re.search(r"(1[7-9]\d{8}|2\d{9})(\d{3})?", time_attrs_blob)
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
                        if any(k in path_lower for k in ["/volleyball/", "/es/volleyball/", "/voleibol/", "/es/voleibol/"]):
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
                        normalized_url = f"{parsed_url.scheme or 'https'}://{parsed_url.netloc}{parsed_url.path}?{query}"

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
                event_key = ("fctv33", ev_copy["date_obj"], ev_copy["hora"], normalize_search_text(ev_copy["competicion"]), normalize_search_text(ev_copy["evento"]))
                if event_key not in seen_events:
                    seen_events.add(event_key)
                    futbolenlatv_results.append(ev_copy)
    else:
        print("Aviso: FCTV33 se omitirá en esta generación: no hay un dominio activo válido (Taplink no disponible).")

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
                event_key = ("futbolenlatv", current_date_obj, time_clean, comp_label, normalize_search_text(motor_event_title))
                if event_key in seen_events:
                    continue
                seen_events.add(event_key)

                futbolenlatv_results.append({
                    "date_obj": current_date_obj,
                    "hora": time_clean,
                    "deporte": "MOTOR",
                    "icono": "🏆",
                    "competicion": comp_label,
                    "evento": motor_event_title.upper(),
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

            event_key = ("futbolenlatv", current_date_obj, time_clean, normalize_search_text(competition_label), normalize_search_text(final_event))
            if event_key in seen_events:
                continue
            seen_events.add(event_key)

            futbolenlatv_results.append({
                "date_obj": current_date_obj,
                "hora": time_clean,
                "deporte": sport.upper(),
                "icono": icon,
                "competicion": competition_label,
                "evento": final_event.upper(),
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
