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
    SPORT_TV_GUIDE_FAVORITE_PAGES,
    SPORT_TV_GUIDE_LOGIN_URL,
    TAPLINK_URL,
    WIDGET_URL,
    clean_time,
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
    parse_motor_event,
    parse_row_elements,
)


def _has_whole_word(text_norm: str, words: list[str]) -> bool:
    """Comprueba si alguna palabra aparece como palabra completa en un texto normalizado."""
    if not text_norm or not words:
        return False
    escaped = "|".join(re.escape(w) for w in words)
    return bool(re.search(rf"(?<![a-z0-9])(?:{escaped})(?![a-z0-9])", text_norm))


def _clean_station_name(raw_name: str) -> str:
    """Limpia sufijos tipo ' - Live: ...' dejando solo el nombre del canal."""
    cleaned = re.sub(r"[\s\u00a0\u200b\ufeff]+", " ", str(raw_name or "")).strip()
    cleaned = re.sub(r"\s*(?:[-–—|]+|:)\s*live\s*:.*$", "", cleaned, flags=re.IGNORECASE).strip()
    cleaned = re.sub(r"\s+-\s+live\b.*$", "", cleaned, flags=re.IGNORECASE).strip()
    return cleaned


def _split_station_and_country(raw_name: str, raw_country: str = "") -> tuple[str, str]:
    """Separa 'Canal · País' si viene en el título y normaliza el código de país."""
    name = _clean_station_name(raw_name)
    country = str(raw_country or "").strip().upper()
    if country == "GB":
        country = "UK"

    if "·" in name:
        parts_dot = [p.strip() for p in name.split("·") if p.strip()]
        if len(parts_dot) >= 2:
            name = _clean_station_name(parts_dot[0])
            if not country:
                country = parts_dot[-1].upper()
                if country == "GB":
                    country = "UK"

    return name, country


FCTV_DOMAIN_CACHE_PATH = "fctv_domain_cache.json"

SOURCE_HEALTH: dict[str, dict] = {
    "channels_api": {"raw_items": 0, "parsed_items": 0, "warnings": []},
    "fctv33": {"raw_items": 0, "parsed_items": 0, "warnings": []},
    "futbolenlatv": {"raw_items": 0, "parsed_items": 0, "warnings": []},
    "sport_tv_guide": {"raw_items": 0, "parsed_items": 0, "warnings": []},
}


def _record_source_health(
    source_key: str,
    raw_items: int | None = None,
    parsed_items: int | None = None,
    warning: str | None = None,
) -> None:
    """Registra métricas y avisos de integridad de scraping por fuente."""
    entry = SOURCE_HEALTH.setdefault(
        source_key, {"raw_items": 0, "parsed_items": 0, "warnings": []}
    )
    if raw_items is not None:
        entry["raw_items"] = raw_items
    if parsed_items is not None:
        entry["parsed_items"] = parsed_items
    if warning and warning not in entry["warnings"]:
        entry["warnings"].append(warning)
        print(f"AVISO [{source_key}]: {warning}")


def get_sources_health() -> dict[str, dict]:
    """Devuelve una copia del estado de salud de todas las fuentes raspadas."""
    return {
        k: {
            "raw_items": v.get("raw_items", 0),
            "parsed_items": v.get("parsed_items", 0),
            "warnings": list(v.get("warnings", [])),
        }
        for k, v in SOURCE_HEALTH.items()
    }


def _normalize_fctv_domain(raw_value: str) -> str | None:
    """Normaliza una URL o dominio de FCTV33 devolviendo el host válido o None."""
    val = str(raw_value or "").strip()
    if not val:
        return None
    if "://" not in val:
        val = f"https://{val}"
    parsed = urlparse(val)
    domain = (parsed.netloc or "").split("@")[-1].split(":")[0].lower()
    if parsed.scheme not in ("http", "https") or not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", domain):
        return None
    if "taplink.cc" in domain or "taplink.at" in domain:
        return None
    return domain


def _load_cached_fctv_domain() -> str | None:
    """Recupera el último dominio válido de FCTV33 guardado en caché local."""
    try:
        if os.path.exists(FCTV_DOMAIN_CACHE_PATH):
            with open(FCTV_DOMAIN_CACHE_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            return _normalize_fctv_domain((data or {}).get("domain", ""))
    except Exception:
        pass
    return None


def _save_cached_fctv_domain(domain: str) -> None:
    """Guarda el último dominio válido de FCTV33 en caché local."""
    clean_dom = _normalize_fctv_domain(domain)
    if not clean_dom:
        return
    try:
        with open(FCTV_DOMAIN_CACHE_PATH, "w", encoding="utf-8") as f:
            json.dump({"domain": clean_dom}, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def update_channels_json_from_api():
    """Consulta la API oficial de CDN Live TV y actualiza channels.json correctamente."""
    api_url = "https://api.cdnlivetv.tv/api/v1/channels/?user=cdnlivetv&plan=free"
    try:
        with create_http_session() as session:
            response = session.get(api_url, headers=REQUEST_HEADERS, timeout=10)
            if response.status_code == 200:
                data = response.json()
                channels_list = (
                    data if isinstance(data, list)
                    else (data.get("channels") if isinstance(data, dict) else [])
                )
                if not isinstance(channels_list, list) or len(channels_list) == 0:
                    _record_source_health(
                        "channels_api",
                        raw_items=0,
                        parsed_items=0,
                        warning="La API de canales respondió HTTP 200 pero sin lista válida de canales.",
                    )
                    return
                with open("channels.json", "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
                _record_source_health(
                    "channels_api",
                    raw_items=len(channels_list),
                    parsed_items=len(channels_list),
                )
                print(f"Catálogo de canales actualizado desde la API correctamente ({len(channels_list)} canales).")
            else:
                _record_source_health(
                    "channels_api",
                    warning=f"API de canales devolvió HTTP {response.status_code}; se mantiene channels.json local.",
                )
    except Exception as e:
        _record_source_health(
            "channels_api",
            warning=f"No se pudo actualizar channels.json desde la API ({e}). Usando versión local.",
        )


def get_dynamic_domain() -> str | None:
    """Devuelve el dominio activo de FCTV33 (override env, Taplink o caché local)."""
    override_raw = (os.environ.get("FCTV33_DOMAIN_OVERRIDE") or "").strip()
    if override_raw:
        override_dom = _normalize_fctv_domain(override_raw)
        if override_dom:
            print(f"   -> Usando dominio FCTV configurado por entorno: {override_dom}")
            return override_dom
        _record_source_health(
            "fctv33",
            warning=f"FCTV33_DOMAIN_OVERRIDE inválido ({override_raw}); se intentará Taplink.",
        )

    def _fallback_to_cache(reason: str) -> str | None:
        cached_dom = _load_cached_fctv_domain()
        if cached_dom:
            _record_source_health(
                "fctv33",
                warning=f"{reason} Se usa dominio en caché: {cached_dom}.",
            )
            return cached_dom
        _record_source_health(
            "fctv33",
            warning=f"{reason} Sin dominio en caché; FCTV33 se omitirá.",
        )
        return None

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
            return _fallback_to_cache("No se encontró el botón LINK en Taplink.")

        domain = _normalize_fctv_domain(urljoin(TAPLINK_URL, link_href))
        if not domain:
            return _fallback_to_cache(f"El botón LINK de Taplink apunta a un destino inválido ({link_href}).")

        with create_http_session() as session:
            resp = session.get(
                f"https://{domain}/es?ptst=1",
                headers=REQUEST_HEADERS,
                timeout=10,
                allow_redirects=True,
            )
            if resp.status_code >= 500:
                return _fallback_to_cache(f"El dominio activo {domain} no responde (HTTP {resp.status_code}).")

        _save_cached_fctv_domain(domain)
        print(f"   -> Dominio FCTV activo validado desde Taplink: {domain}")
        return domain
    except Exception as e:
        return _fallback_to_cache(f"Error resolviendo dominio activo desde Taplink ({e}).")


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


def _parse_sport_tv_time(raw_time: str) -> str:
    txt = re.sub(r"\s+", "", str(raw_time or "")).upper()
    if not txt:
        return ""
    m12 = re.match(r"^(\d{1,2}):(\d{2})(AM|PM)$", txt)
    if m12:
        hour = int(m12.group(1))
        minute = int(m12.group(2))
        period = m12.group(3)
        if not (1 <= hour <= 12 and 0 <= minute <= 59):
            return ""
        if period == "AM":
            hour = 0 if hour == 12 else hour
        else:
            hour = 12 if hour == 12 else hour + 12
        return f"{hour:02d}:{minute:02d}"
    m24 = re.match(r"^(\d{1,2}):(\d{2})$", txt)
    if m24:
        hour = int(m24.group(1))
        minute = int(m24.group(2))
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return f"{hour:02d}:{minute:02d}"
    return clean_time(raw_time)


def _infer_sport_icon_from_label(sport_label: str, fallback_icon: str = "🏅") -> tuple[str, str]:
    norm = normalize_search_text(sport_label)
    if any(k in norm for k in ("futbol", "football", "soccer")):
        return "FÚTBOL", "⚽"
    if any(k in norm for k in ("baloncesto", "basketball")):
        return "BALONCESTO", "🏀"
    if any(k in norm for k in ("tenis", "tennis")):
        return "TENIS", "🎾"
    if any(k in norm for k in ("motor", "formula", "motogp", "moto2", "moto3", "indycar", "rally", "nascar")):
        return "MOTOR", "🏆"
    if any(k in norm for k in ("balonmano", "handball")):
        return "BALONMANO", "🤾"
    if any(k in norm for k in ("ciclismo", "cycling")):
        return "CICLISMO", "🚴"
    clean_lbl = re.sub(r"\s+", " ", str(sport_label or "")).strip()
    return (clean_lbl.upper() if clean_lbl else "DEPORTE"), fallback_icon


def _build_station_entry(raw_name: str, raw_country: str, img_src: str = "") -> dict | None:
    """Normaliza una emisora y su país para devolver un dict listo o None si está vacía."""
    name, country = _split_station_and_country(raw_name, raw_country)
    if not name:
        return None
    if not country and img_src:
        low_src = img_src.lower()
        for code_low, code_up in (
            ("tvm-station-pt-", "PT"),
            ("tvm-station-fr-", "FR"),
            ("tvm-station-uk-", "UK"),
            ("tvm-station-es-", "ES"),
            ("tvm-station-it-", "IT"),
            ("tvm-station-de-", "DE"),
            ("tvm-station-us-", "US"),
        ):
            if code_low in low_src:
                country = code_up
                break
    return {"name": name, "country": country}


def _fetch_live_other_stations_via_request(req_ctx, event_url: str, fallback_channels: list[dict]) -> list[dict]:
    """Obtiene los canales de .liveOtherStations mediante petición HTTP en el contexto de Playwright."""
    if not event_url or "/event/" not in event_url:
        return fallback_channels

    try:
        resp = req_ctx.get(event_url, timeout=15000)
        if not resp.ok:
            return fallback_channels
        soup = BeautifulSoup(resp.text(), "html.parser")
        container = soup.select_one(".liveOtherStations")
        if not container:
            return fallback_channels

        clean_list = []
        seen_clean = set()

        def _add_station(raw_name: str, raw_country: str, img_src: str = "") -> None:
            entry = _build_station_entry(raw_name, raw_country, img_src)
            if not entry:
                return
            dedup_k = (entry["name"].lower(), entry["country"])
            if dedup_k not in seen_clean:
                seen_clean.add(dedup_k)
                clean_list.append(entry)

        for el in container.select(".stg-station, a, li, .station-item, [title]"):
            img = el.find("img")
            country_el = el.select_one(".stg-station-country, .country, .flag-code")
            img_title = (img.get("title") or "") if img else ""
            img_alt = (img.get("alt") or "") if img else ""
            img_src = ((img.get("data-src") or img.get("src")) or "") if img else ""

            name = el.get("title") or img_title or img_alt
            if not name and not img:
                for c_node in el.select(".stg-station-country, .country, .flag-code"):
                    c_node.decompose()
                name = el.get_text(" ", strip=True)

            country_text = country_el.get_text(" ", strip=True) if country_el else ""
            _add_station(name, country_text, img_src)

        if not clean_list:
            for img in container.find_all("img"):
                _add_station(
                    img.get("title") or img.get("alt") or "",
                    "",
                    img.get("data-src") or img.get("src") or "",
                )

        return clean_list if clean_list else fallback_channels
    except Exception as e:
        print(f"   Aviso leyendo .liveOtherStations (request) en {event_url}: {e}")
        return fallback_channels


def fetch_sport_tv_guide_favorite_events() -> list[dict]:
    """
    Inicia sesión en sport-tv-guide.live y extrae los eventos de las páginas configuradas
    con sus canales de .liveOtherStations (sin aplicar reglas de filtro de FUTBOLENLATV).
    """
    username = (os.environ.get("SPORT_TV_GUIDE_USER") or "").strip()
    password = os.environ.get("SPORT_TV_GUIDE_PASS") or ""

    if not username or not password:
        _record_source_health(
            "sport_tv_guide",
            warning="SPORT_TV_GUIDE_USER o SPORT_TV_GUIDE_PASS no están definidas; fuente omitida.",
        )
        return []

    spain_tz = get_spain_timezone()
    today_date = datetime.now(spain_tz).date()
    events: list[dict] = []
    seen: set[tuple[str, str, str, str]] = set()
    stations_cache: dict[str, list[dict]] = {}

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
            page.goto(SPORT_TV_GUIDE_LOGIN_URL, timeout=30000, wait_until="domcontentloaded")
            page.wait_for_timeout(1000)
            dismiss_consent_banner(page)

            login_form = page.locator("form:has(input[type='password'])").first
            if login_form.count() == 0:
                login_form = page.locator("form").first

            user_input = login_form.locator(
                "input[type='email'], input[type='text'], "
                "input[name*='user' i], input[name*='login' i], input[name*='email' i]"
            ).first
            pass_input = login_form.locator("input[type='password']").first

            if user_input.count() == 0 or pass_input.count() == 0:
                _record_source_health(
                    "sport_tv_guide",
                    warning="No se localizaron los campos de usuario o contraseña en el formulario de login.",
                )
                return []

            user_input.fill(username)
            pass_input.fill(password)
            dismiss_consent_banner(page)

            submit_btn = login_form.locator(
                "button[type='submit']:visible, input[type='submit']:visible, button:not([type='button']):visible"
            ).first
            if submit_btn.count() > 0:
                try:
                    submit_btn.click(timeout=4000)
                except Exception:
                    pass_input.press("Enter")
            else:
                pass_input.press("Enter")

            try:
                page.wait_for_load_state("domcontentloaded", timeout=12000)
            except Exception:
                pass
            page.wait_for_timeout(1500)
            dismiss_consent_banner(page)

            still_on_login = (
                "/user/login" in page.url
                and page.locator("form input[type='password']").count() > 0
            )
            if still_on_login:
                _record_source_health(
                    "sport_tv_guide",
                    warning="No se completó el inicio de sesión en sport-tv-guide.live.",
                )
                return []

            for section_key, (section_label, section_icon, section_url) in SPORT_TV_GUIDE_FAVORITE_PAGES.items():
                try:
                    page.goto(section_url, timeout=25000, wait_until="domcontentloaded")
                    page.wait_for_timeout(1000)
                    dismiss_consent_banner(page)

                    try:
                        page.wait_for_selector("div.stg-match, div.row", timeout=4500)
                    except Exception:
                        pass

                    prev_count = 0
                    prev_height = 0
                    unchanged_rounds = 0
                    for _ in range(15):
                        curr_count = page.locator("div.stg-match").count()
                        curr_height = page.evaluate("document.documentElement.scrollHeight")
                        if curr_count == prev_count and curr_height == prev_height and curr_count > 0:
                            unchanged_rounds += 1
                            if unchanged_rounds >= 2:
                                break
                        else:
                            unchanged_rounds = 0
                        prev_count = curr_count
                        prev_height = curr_height
                        page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
                        page.wait_for_timeout(1000)
                    page.evaluate("window.scrollTo(0, 0)")
                    page.wait_for_timeout(200)

                    raw_items = page.evaluate(r"""() => {
                        const out = [];
                        const dayPattern = /(\d{1,2})\s*(?:de\s+)?(ene|feb|mar|abr|may|jun|jul|ago|sep|oct|nov|dic|lun|mar|mié|mie|jue|vie|sáb|sab|dom)/i;

                        const stgMatches = document.querySelectorAll('div.stg-match');
                        if (stgMatches.length > 0) {
                            for (const el of stgMatches) {
                                if (el.classList.contains('stg-adblock-over-limit')) continue;
                                const reminderBtn = el.querySelector('.stg-match-reminder[data-start-at], [data-start-at]');
                                const startAtUtc = reminderBtn ? (reminderBtn.getAttribute('data-start-at') || '').trim() : '';

                                const timeEl = el.querySelector('.stg-match-clock time, time');
                                const hora = (
                                    (timeEl && (timeEl.innerText || timeEl.textContent || timeEl.getAttribute('datetime') || '')) ||
                                    ''
                                ).trim();

                                const sportEl = el.querySelector('.stg-match-sport');
                                const deporteDom = (sportEl ? (sportEl.innerText || sportEl.textContent) : '').replace(/\s+/g, ' ').trim();

                                const linkEl = el.querySelector('a.stg-match-event-link, .stg-match-title-row a, a[href*="/event/"]');
                                let eventHref = '';
                                for (const a of el.querySelectorAll('a[href]')) {
                                    const h = (a.getAttribute('href') || '').trim();
                                    if (h.includes('/event/') && !h.includes('createEventICS')) {
                                        eventHref = a.href || h;
                                        break;
                                    }
                                }
                                const evento = (
                                    (linkEl && (linkEl.innerText || linkEl.textContent)) ||
                                    (reminderBtn && reminderBtn.getAttribute('data-event-title')) ||
                                    ''
                                ).replace(/\s+/g, ' ').trim();

                                const compEl = el.querySelector('.stg-match-competition');
                                const competicion = (
                                    (compEl && (compEl.innerText || compEl.textContent)) ||
                                    el.getAttribute('data-league') ||
                                    el.getAttribute('data-primary-league') ||
                                    ''
                                ).replace(/\s+/g, ' ').trim();

                                let dayText = '';
                                const groupEl = el.closest('section.stg-schedule-group, [data-day], [data-date], .date-group');
                                if (groupEl) {
                                    const attrDate = groupEl.getAttribute('data-day') || groupEl.getAttribute('data-date') || '';
                                    const headingEl = groupEl.querySelector('h1, h2, h3, h4, .stg-schedule-heading, .stg-group-title');
                                    const headingTxt = headingEl ? (headingEl.innerText || headingEl.textContent || '').replace(/\s+/g, ' ').trim() : '';
                                    dayText = attrDate || (dayPattern.test(headingTxt) ? headingTxt : '');
                                }

                                const canales = [];
                                const seenCh = new Set();
                                for (const st of el.querySelectorAll('.stg-match-stations .stg-station, .stg-station')) {
                                    const img = st.querySelector('img');
                                    const countryEl = st.querySelector('.stg-station-country');
                                    const chName = (
                                        st.getAttribute('title') ||
                                        (img && (img.getAttribute('alt') || img.getAttribute('title'))) ||
                                        ''
                                    ).replace(/\s+/g, ' ').trim();
                                    if (!chName) continue;

                                    let countryCode = (countryEl ? (countryEl.innerText || countryEl.textContent) : '')
                                        .replace(/\s+/g, ' ').trim().toUpperCase();
                                    if (countryCode === 'GB') countryCode = 'UK';

                                    const key = chName.toLowerCase() + '|' + countryCode;
                                    if (!seenCh.has(key)) {
                                        seenCh.add(key);
                                        canales.push({ name: chName, country: countryCode });
                                    }
                                }

                                out.push({
                                    dayText,
                                    startAtUtc,
                                    hora,
                                    deporteDom,
                                    evento,
                                    eventHref,
                                    competicion,
                                    canales
                                });
                            }
                            return out;
                        }

                        let currentDayText = '';
                        const nodes = document.querySelectorAll('div.row, h2, h3, h4, .dateHeader, .day-header, [class*="date"]');
                        for (const el of nodes) {
                            if (el.matches('div.row')) {
                                const timeEl = el.querySelector('.main.time b, .main b');
                                const inlineCols = el.querySelectorAll('.col-inline > div');
                                if (!timeEl || inlineCols.length === 0) continue;

                                const hora = (timeEl.innerText || timeEl.textContent || '').trim();
                                let eventHref = '';
                                for (const a of el.querySelectorAll('a[href]')) {
                                    const h = (a.getAttribute('href') || '').trim();
                                    if (h.includes('/event/') && !h.includes('createEventICS')) {
                                        eventHref = a.href || h;
                                        break;
                                    }
                                }
                                const evento = (inlineCols[0]?.innerText || inlineCols[0]?.textContent || '').replace(/\s+/g, ' ').trim();
                                const competicion = (inlineCols[1]?.innerText || inlineCols[1]?.textContent || '').replace(/\s+/g, ' ').trim();

                                const channelImgs = el.querySelectorAll('.col-xs-4.mobile-normal img, img[data-src*="tvm-station"], img[src*="tvm-station"]');
                                const canales = [];
                                const seenCh = new Set();
                                for (const img of channelImgs) {
                                    const chName = (img.getAttribute('title') || img.getAttribute('alt') || '').replace(/\s+/g, ' ').trim();
                                    const src = (img.getAttribute('data-src') || img.getAttribute('src') || '').toLowerCase();
                                    if (!chName) continue;
                                    let countryHint = '';
                                    if (src.includes('tvm-station-pt-')) countryHint = 'PT';
                                    else if (src.includes('tvm-station-fr-')) countryHint = 'FR';
                                    else if (src.includes('tvm-station-uk-')) countryHint = 'UK';
                                    else if (src.includes('tvm-station-es-')) countryHint = 'ES';
                                    else if (src.includes('tvm-station-it-')) countryHint = 'IT';
                                    else if (src.includes('tvm-station-de-')) countryHint = 'DE';
                                    else if (src.includes('tvm-station-us-')) countryHint = 'US';

                                    const key = chName.toLowerCase() + '|' + countryHint;
                                    if (!seenCh.has(key)) {
                                        seenCh.add(key);
                                        canales.push({ name: chName, country: countryHint });
                                    }
                                }

                                out.push({
                                    dayText: currentDayText,
                                    startAtUtc: '',
                                    hora,
                                    deporteDom: '',
                                    evento,
                                    eventHref,
                                    competicion,
                                    canales
                                });
                            } else {
                                const txt = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
                                if (txt && txt.length <= 40 && dayPattern.test(txt)) {
                                    currentDayText = txt;
                                }
                            }
                        }
                        return out;
                    }""")

                    section_count = 0
                    for item in raw_items:
                        evento_raw = re.sub(r"[\s\u00a0\u200b\ufeff]+", " ", str(item.get("evento", ""))).strip()
                        competicion_raw = re.sub(r"[\s\u00a0\u200b\ufeff]+", " ", str(item.get("competicion", ""))).strip()
                        deporte_dom = re.sub(r"[\s\u00a0\u200b\ufeff]+", " ", str(item.get("deporteDom", ""))).strip()
                        raw_event_href = str(item.get("eventHref", "")).strip()
                        event_url = urljoin("https://sport-tv-guide.live", raw_event_href) if raw_event_href else section_url

                        ev_date = today_date
                        hora = ""
                        raw_hora = str(item.get("hora", "")).strip()
                        iso_dt_match = re.search(r"(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})", raw_hora)
                        if iso_dt_match:
                            try:
                                ev_date = date.fromisoformat(iso_dt_match.group(1))
                                hora = iso_dt_match.group(2)
                            except ValueError:
                                pass

                        if not hora and item.get("startAtUtc"):
                            try:
                                dt_utc = datetime.fromisoformat(str(item["startAtUtc"]).replace("Z", "+00:00"))
                                dt_es = dt_utc.astimezone(spain_tz)
                                ev_date = dt_es.date()
                                hora = dt_es.strftime("%H:%M")
                            except ValueError:
                                pass

                        if not hora:
                            hora = _parse_sport_tv_time(raw_hora)

                        if not hora or not evento_raw:
                            continue

                        if not iso_dt_match and not item.get("startAtUtc"):
                            day_txt = str(item.get("dayText", ""))
                            iso_day_match = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", day_txt)
                            if iso_day_match:
                                try:
                                    ev_date = date.fromisoformat(iso_day_match.group(1))
                                except ValueError:
                                    ev_date = today_date
                            else:
                                day_num_match = re.search(r"\b(\d{1,2})\b", day_txt)
                                if day_num_match:
                                    try:
                                        d_num = int(day_num_match.group(1))
                                        if 1 <= d_num <= 31:
                                            if d_num >= today_date.day:
                                                ev_date = today_date.replace(day=d_num)
                                            else:
                                                next_month = (today_date.replace(day=28) + timedelta(days=4)).replace(day=1)
                                                ev_date = next_month.replace(day=d_num)
                                    except ValueError:
                                        ev_date = today_date

                        fallback_canales = []
                        seen_fb = set()
                        for c in (item.get("canales") or []):
                            c_name, c_country = _split_station_and_country(c.get("name", ""), c.get("country", ""))
                            if not c_name:
                                continue
                            fb_k = (c_name.lower(), c_country)
                            if fb_k not in seen_fb:
                                seen_fb.add(fb_k)
                                fallback_canales.append({"name": c_name, "country": c_country})

                        if event_url and "/event/" in event_url:
                            if event_url not in stations_cache:
                                fetched_stations = _fetch_live_other_stations_via_request(
                                    context.request, event_url, fallback_canales
                                )
                                if not fetched_stations and fallback_canales:
                                    fetched_stations = fallback_canales
                                stations_cache[event_url] = fetched_stations
                            canales = stations_cache[event_url]
                        else:
                            canales = fallback_canales

                        valid_canales = [c for c in canales if str(c.get("name", "")).strip()]

                        final_sport, final_icon = _infer_sport_icon_from_label(deporte_dom, section_icon)
                        final_comp = normalize_competition_label(competicion_raw)
                        final_event = evento_raw.upper()

                        dedup_key = (
                            ev_date.isoformat(),
                            hora,
                            normalize_search_text(final_comp),
                            normalize_search_text(final_event),
                        )
                        if dedup_key in seen:
                            continue
                        seen.add(dedup_key)

                        try:
                            t_obj = datetime.strptime(hora, "%H:%M").time()
                        except ValueError:
                            t_obj = datetime.strptime("00:00", "%H:%M").time()
                        ev_ts = int(datetime.combine(ev_date, t_obj).replace(tzinfo=spain_tz).timestamp() * 1000)

                        events.append({
                            "date_iso": ev_date.isoformat(),
                            "ts": ev_ts,
                            "fecha_label": "Hoy" if ev_date == today_date else ev_date.strftime("%d/%m"),
                            "hora": hora,
                            "deporte": final_sport,
                            "icono": final_icon,
                            "competicion": final_comp,
                            "evento": final_event,
                            "comp_key": normalize_search_text(final_comp),
                            "is_filtered": False,
                            "event_url": event_url,
                            "canales": valid_canales,
                        })
                        section_count += 1

                    print(f"   -> [{section_label}] Eventos extraídos de sport-tv-guide.live: {section_count}")
                except Exception as e:
                    print(f"   [{section_label}] Error extrayendo {section_url}: {e}")

        except Exception as e:
            print(f"Error en sport-tv-guide.live: {e}")
        finally:
            context.close()
            browser.close()

    by_day = {}
    for ev in events:
        d_key = ev.get("date_iso", "")
        by_day[d_key] = by_day.get(d_key, 0) + 1
    print(f"   -> Resumen sport-tv-guide.live por día: {by_day}")

    events.sort(key=lambda x: (x["date_iso"], x["hora"], normalize_search_text(x["evento"])))
    _record_source_health(
        "sport_tv_guide",
        raw_items=len(events),
        parsed_items=len(events),
        warning=(
            "sport-tv-guide.live devolvió 0 eventos tras iniciar sesión (posible cambio de selectores .stg-match)."
            if not events
            else None
        ),
    )
    return events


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

    total_fctv = sum(len(v) for v in fctv_events_by_sport.values())
    _record_source_health(
        "fctv33",
        raw_items=total_fctv,
        parsed_items=total_fctv,
        warning=(
            f"FCTV33 ({domain}) devolvió 0 eventos relevantes (posible cambio de estructura HTML)."
            if total_fctv == 0
            else None
        ),
    )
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
    fltv_count = sum(1 for ev in futbolenlatv_results if ev.get("source") == "futbolenlatv")
    _record_source_health(
        "futbolenlatv",
        raw_items=len(elements) if "elements" in locals() else 0,
        parsed_items=fltv_count,
        warning=(
            "futbolenlatv.es devolvió 0 eventos permitidos (posible cambio de estructura del widget)."
            if fltv_count == 0
            else None
        ),
    )
    return futbolenlatv_results