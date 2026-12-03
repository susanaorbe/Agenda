from datetime import date, datetime, timedelta
import json
import os
import re
from playwright.sync_api import sync_playwright

from config import (
    REQUEST_HEADERS,
    SPORT_TV_GUIDE_FAVORITE_PAGES,
    SPORT_TV_GUIDE_LOGIN_URL,
    get_spain_timezone,
)
from renderer import generate_html
from rules import normalize_competition_label
from scrapers import (
    _infer_sport_icon_from_label,
    _parse_sport_tv_time,
    dismiss_consent_banner,
    fetch_and_parse_agenda,
    fetch_sport_tv_guide_favorite_events,
    update_channels_json_from_api,
)


def _dump_stg_diagnostic() -> None:
    username = (os.environ.get("SPORT_TV_GUIDE_USER") or "").strip()
    password = os.environ.get("SPORT_TV_GUIDE_PASS") or ""
    spain_tz = get_spain_timezone()
    today_date = datetime.now(spain_tz).date()

    report = {
        "generated_at_spain": datetime.now(spain_tz).isoformat(),
        "today_date": today_date.isoformat(),
        "has_user": bool(username),
        "has_pass": bool(password),
        "sections": {},
    }

    if not username or not password:
        print("Aviso diagnóstico STG: faltan SPORT_TV_GUIDE_USER o SPORT_TV_GUIDE_PASS.")
        with open("debug_stg.json", "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        return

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

            report["url_after_login"] = page.url
            report["still_on_login"] = (
                "/user/login" in page.url and page.locator("form input[type='password']").count() > 0
            )
            print(f"[DIAG STG] URL tras login: {report['url_after_login']} | still_on_login: {report['still_on_login']}")

            for section_key, (section_label, section_icon, section_url) in SPORT_TV_GUIDE_FAVORITE_PAGES.items():
                page.goto(section_url, timeout=25000, wait_until="domcontentloaded")
                page.wait_for_timeout(1200)
                dismiss_consent_banner(page)

                prev_count = 0
                for _ in range(6):
                    curr_count = page.locator("div.stg-match").count()
                    if curr_count == prev_count and curr_count > 0:
                        break
                    prev_count = curr_count
                    page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
                    page.wait_for_timeout(400)
                page.evaluate("window.scrollTo(0, 0)")
                page.wait_for_timeout(200)

                raw_items = page.evaluate(r"""() => {
                    const out = [];
                    const dayPattern = /(\d{1,2})\s*(?:de\s+)?(ene|feb|mar|abr|may|jun|jul|ago|sep|oct|nov|dic|lun|mar|mié|mie|jue|vie|sáb|sab|dom)/i;
                    for (const el of document.querySelectorAll('div.stg-match')) {
                        const adblockSkipped = el.classList.contains('stg-adblock-over-limit');
                        const reminderBtn = el.querySelector('.stg-match-reminder[data-start-at], [data-start-at]');
                        const startAtUtc = reminderBtn ? (reminderBtn.getAttribute('data-start-at') || '').trim() : '';
                        const timeEl = el.querySelector('.stg-match-clock time, time');
                        const hora = ((timeEl && (timeEl.innerText || timeEl.textContent || timeEl.getAttribute('datetime') || '')) || '').trim();
                        const sportEl = el.querySelector('.stg-match-sport');
                        const deporteDom = (sportEl ? (sportEl.innerText || sportEl.textContent) : '').replace(/\s+/g, ' ').trim();
                        const linkEl = el.querySelector('a.stg-match-event-link, .stg-match-title-row a, a[href*="/event/"]');
                        const evento = ((linkEl && (linkEl.innerText || linkEl.textContent)) || (reminderBtn && reminderBtn.getAttribute('data-event-title')) || '').replace(/\s+/g, ' ').trim();
                        const compEl = el.querySelector('.stg-match-competition');
                        const competicion = ((compEl && (compEl.innerText || compEl.textContent)) || el.getAttribute('data-league') || el.getAttribute('data-primary-league') || '').replace(/\s+/g, ' ').trim();
                        let dayText = '';
                        const groupEl = el.closest('section.stg-schedule-group, [data-date], .date-group');
                        if (groupEl) {
                            const attrDate = groupEl.getAttribute('data-date') || '';
                            const headingEl = groupEl.querySelector('h1, h2, h3, h4, .stg-schedule-heading, .stg-group-title');
                            const headingTxt = headingEl ? (headingEl.innerText || headingEl.textContent || '').replace(/\s+/g, ' ').trim() : '';
                            dayText = attrDate || (dayPattern.test(headingTxt) ? headingTxt : '');
                        }
                        const canales = [];
                        const seenCh = new Set();
                        for (const st of el.querySelectorAll('.stg-match-stations .stg-station, .stg-station')) {
                            const img = st.querySelector('img');
                            const countryEl = st.querySelector('.stg-station-country');
                            const chName = (st.getAttribute('title') || (img && (img.getAttribute('alt') || img.getAttribute('title'))) || '').replace(/\s+/g, ' ').trim();
                            let countryCode = (countryEl ? (countryEl.innerText || countryEl.textContent) : '').replace(/\s+/g, ' ').trim().toUpperCase();
                            if (countryCode === 'GB') countryCode = 'UK';
                            const key = chName.toLowerCase() + '|' + countryCode;
                            if (!seenCh.has(key)) {
                                seenCh.add(key);
                                canales.push({ name: chName, country: countryCode });
                            }
                        }
                        out.push({ adblockSkipped, dayText, startAtUtc, hora, deporteDom, evento, competicion, canales });
                    }
                    return out;
                }""")

                parsed, dropped = [], []
                for idx, item in enumerate(raw_items):
                    if item.get("adblockSkipped"):
                        dropped.append({"idx": idx, "reason": "stg-adblock-over-limit", "item": item})
                        continue
                    evento_raw = re.sub(r"[\s\u00a0\u200b\ufeff]+", " ", str(item.get("evento", ""))).strip()
                    competicion_raw = re.sub(r"[\s\u00a0\u200b\ufeff]+", " ", str(item.get("competicion", ""))).strip()
                    deporte_dom = re.sub(r"[\s\u00a0\u200b\ufeff]+", " ", str(item.get("deporteDom", ""))).strip()
                    valid_canales = [c for c in (item.get("canales") or []) if str(c.get("name", "")).strip()]

                    ev_date = today_date
                    hora = ""
                    raw_hora = str(item.get("hora", "")).strip()
                    iso_dt = re.search(r"(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})", raw_hora)
                    if iso_dt:
                        ev_date = date.fromisoformat(iso_dt.group(1))
                        hora = iso_dt.group(2)
                    elif item.get("startAtUtc"):
                        try:
                            dt_es = datetime.fromisoformat(str(item["startAtUtc"]).replace("Z", "+00:00")).astimezone(spain_tz)
                            ev_date, hora = dt_es.date(), dt_es.strftime("%H:%M")
                        except ValueError:
                            pass
                    if not hora:
                        hora = _parse_sport_tv_time(raw_hora)

                    if not hora or not evento_raw or not valid_canales:
                        dropped.append({
                            "idx": idx,
                            "reason": f"missing(hora={bool(hora)},ev={bool(evento_raw)},ch={len(valid_canales)})",
                            "item": item,
                        })
                        continue

                    if not iso_dt and not item.get("startAtUtc"):
                        day_txt = str(item.get("dayText", ""))
                        iso_day = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", day_txt)
                        if iso_day:
                            ev_date = date.fromisoformat(iso_day.group(1))
                        else:
                            day_num = re.search(r"\b(\d{1,2})\b", day_txt)
                            if day_num:
                                d_num = int(day_num.group(1))
                                if 1 <= d_num <= 31:
                                    if d_num >= today_date.day:
                                        ev_date = today_date.replace(day=d_num)
                                    else:
                                        next_month = (today_date.replace(day=28) + timedelta(days=4)).replace(day=1)
                                        ev_date = next_month.replace(day=d_num)

                    final_sport, _ = _infer_sport_icon_from_label(deporte_dom, section_icon)
                    parsed.append({
                        "date_iso": ev_date.isoformat(),
                        "hora": hora,
                        "deporte": final_sport,
                        "competicion_raw": competicion_raw,
                        "competicion_norm": normalize_competition_label(competicion_raw),
                        "evento_raw": evento_raw,
                        "canales_count": len(valid_canales),
                    })

                report["sections"][section_key] = {
                    "url": section_url,
                    "raw_count": len(raw_items),
                    "parsed_count": len(parsed),
                    "dropped_count": len(dropped),
                    "parsed": parsed,
                    "dropped": dropped,
                }
                print(f"[DIAG STG] [{section_label}] raw={len(raw_items)} parsed={len(parsed)} dropped={len(dropped)}")
        except Exception as e:
            report["error"] = str(e)
            print(f"[DIAG STG] Error: {e}")
        finally:
            context.close()
            browser.close()

    with open("debug_stg.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print("[DIAG STG] Guardado debug_stg.json")


def main():
    update_channels_json_from_api()
    _dump_stg_diagnostic()
    agenda_events = fetch_and_parse_agenda()
    stg_events = fetch_sport_tv_guide_favorite_events()
    final_html = generate_html(agenda_events, stg_events)
    with open("index.html", "w", encoding="utf-8") as out_f:
        out_f.write(final_html)
    print("index.html generado correctamente.")


if __name__ == "__main__":
    main()
