const TODAY_DATE_STR = "{TODAY_DATE_STR}";
const DADDYLIVE_ACTIVE_DOMAIN = "{DADDYLIVE_ACTIVE_DOMAIN}";
const EMBEDDED_CHANNELS = {EMBEDDED_CHANNELS_JSON};
const AUTH_HASH = "{AUTH_HASH}";
const AUTH_VER = "{AUTH_VER}";
const AUTH_STORAGE_KEY = "agenda_auth_v1";
let isAgendaAuthenticated = false;

const DADDYLIVE_ALLOWED_HOSTS = new Set([
    'dlstreams.pk',
    'www.dlstreams.pk'
]);

let playerFallbackTimer = null;

async function sha256Hex(text) {
    const data = new TextEncoder().encode(text);
    const hashBuffer = await crypto.subtle.digest("SHA-256", data);
    return Array.from(new Uint8Array(hashBuffer))
        .map(b => b.toString(16).padStart(2, "0"))
        .join("");
}

function hasValidStoredSession() {
    if (!AUTH_HASH || !AUTH_VER) return true;
    try {
        const raw = localStorage.getItem(AUTH_STORAGE_KEY);
        if (!raw) return false;
        const parsed = JSON.parse(raw);
        return parsed && parsed.ver === AUTH_VER && parsed.token === AUTH_HASH;
    } catch (_) {
        return false;
    }
}

function showAuthPrompt(message = "") {
    isAgendaAuthenticated = false;
    document.body.classList.add("auth-locked");
    const overlay = document.getElementById("auth-overlay");
    const errEl = document.getElementById("auth-error");
    if (errEl) {
        if (message) {
            errEl.textContent = message;
            errEl.style.display = "block";
        } else {
            errEl.textContent = "";
            errEl.style.display = "none";
        }
    }
    if (overlay) overlay.style.display = "flex";
    const userInp = document.getElementById("auth-user");
    if (userInp) setTimeout(() => userInp.focus(), 20);
}

function hideAuthPrompt() {
    isAgendaAuthenticated = true;
    document.body.classList.remove("auth-locked");
    const overlay = document.getElementById("auth-overlay");
    if (overlay) overlay.style.display = "none";
}

async function handleAuthSubmit(event) {
    event.preventDefault();
    const userInp = document.getElementById("auth-user");
    const passInp = document.getElementById("auth-pass");
    const btn = document.getElementById("auth-submit-btn");
    const errEl = document.getElementById("auth-error");

    const u = (userInp?.value || "").trim();
    const p = passInp?.value || "";
    if (!u || !p) return;

    if (btn) btn.disabled = true;
    if (errEl) errEl.style.display = "none";

    try {
        if (!window.crypto || !window.crypto.subtle) {
            throw new Error("Tu navegador no soporta verificación criptográfica en este contexto.");
        }
        const computed = await sha256Hex(`${u}:${p}`);
        if (computed === AUTH_HASH) {
            try {
                localStorage.setItem(AUTH_STORAGE_KEY, JSON.stringify({ ver: AUTH_VER, token: AUTH_HASH }));
            } catch (_) {}
            if (passInp) passInp.value = "";
            hideAuthPrompt();
            await startAgendaApp(true);
        } else {
            showAuthPrompt("Usuario o contraseña incorrectos.");
        }
    } catch (err) {
        showAuthPrompt(err?.message || "No se pudo verificar el acceso.");
    } finally {
        if (btn) btn.disabled = false;
    }
}

async function startAgendaApp(forceScroll = false) {
    await initApp();
    highlightPreviousEvents();
    setFilter(getCurrentTimeSlotFilter());
    updateStickyHeadingOffset();
    if (forceScroll) {
        scrollToTargetEvent(true);
    }
}

let currentFilter = getCurrentTimeSlotFilter();
function getCurrentTimeSlotFilter() {
    try {
        const now = new Date();
        const formatter = new Intl.DateTimeFormat('en-GB', {
            timeZone: 'Europe/Madrid',
            hour: '2-digit',
            minute: '2-digit',
            hour12: false
        });
        const parts = formatter.formatToParts(now);
        const hh = parseInt(parts.find(p => p.type === 'hour')?.value || '0', 10);
        const mm = parseInt(parts.find(p => p.type === 'minute')?.value || '0', 10);
        const totalMins = hh * 60 + mm;
        if (totalMins <= 419) return 'madrugada';
        if (totalMins <= 779) return 'manana';
        if (totalMins <= 1229) return 'tarde';
        return 'noche';
    } catch (_) {
        return 'tarde';
    }
}

let currentActiveView = 'futbolenlatv';
let currentLetterFilter = 'EVENTOS';
let allCatalogChannels = [];
let catalogChannelMap = new Map();
let channelEventsIndex = new Map();
let expandedChannelIds = new Set();
let hasPerformedInitialScroll = false;
let fixedFavoritesCount = null;

function isMobileOrFireTv() {
    const ua = navigator.userAgent || '';
    const isFireTv = / (?:aft|fire\s*tv|silk) /i.test(ua);
    const isMobile = / (?:android|iphone|ipad|ipod|mobile|webos|blackberry|opera mini) /i.test(ua)
        || (navigator.maxTouchPoints > 0 && window.matchMedia && window.matchMedia('(max-width: 900px)').matches);
    return isFireTv || isMobile;
}

function hydrateCompetitionLinks() {
    document.querySelectorAll('#futbolenlatvTable .stg-event-card').forEach(card => {
        const compMeta = card.querySelector('.comp-meta');
        if (!compMeta) return;
        const compName = extractCardCompetitionName(card);
        const pinEl = compMeta.querySelector('.favorite-pin');
        const pinHtml = pinEl ? pinEl.outerHTML : '';
        const safeLabel = (compName || '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
        compMeta.innerHTML = `(${pinHtml}${safeLabel})`;
    });
}

function openGuideLink(event) {
    const anchor = event?.currentTarget;
    const url = anchor?.getAttribute('href') || 'https://sport-tv-guide.live/es/live/my-leagues';
    if (event) event.preventDefault();
    if (isMobileOrFireTv()) {
        window.location.assign(url);
    } else {
        window.open(url, '_blank', 'noopener,noreferrer');
    }
}

function toggleClearBtn(inputId, btnId) {
    const inp = document.getElementById(inputId);
    const btn = document.getElementById(btnId);
    if (!inp || !btn) return;
    btn.style.display = inp.value.length > 0 ? 'block' : 'none';
}

function clearSearchInput(inputId, btnId, callback) {
    const inp = document.getElementById(inputId);
    const btn = document.getElementById(btnId);
    if (inp) {
        inp.value = '';
        inp.focus();
    }
    if (btn) btn.style.display = 'none';
    if (typeof callback === 'function') callback();
}

const AGENDA_CHANNEL_ALIASES = new Map([
  ['dazn f1', 'DAZN F1 FHD'],
  ['m. laliga', 'M+ LALIGA ID: 84'],
  ['m+ laliga', 'M+ LALIGA ID: 84'],
  ['m+ deportes', 'Movistar Deportes 1 FHD'],
  ['teledeporte', 'Teledeporte FHD'],
  ['altitude', 'Altitude Sports HD US'],
  ['cytavision sports 5', 'Cytavision Sports 5 HD CY'],
  ['cytavision sports 6', 'Cytavision Sports 6 HD CY'],
  ['cytavision sports 7', 'Cytavision Sports 7 HD CY'],
  ['dazn 1 deutschland', 'DAZN 1 FHD DE'],
  ['dazn 2 deutschland', 'DAZN 2 FHD DE'],
  ['dazn laliga', 'DAZN La Liga HD'],
  ['dazn eleven 1', 'DAZN 1 FHD PT'],
  ['dazn eleven 2', 'DAZN 2 FHD PT'],
  ['dazn eleven 3', 'DAZN 3 HD PT'],
  ['dazn eleven 4', 'DAZN 4 FHD PT'],
  ['dazn eleven 5', 'DAZN 5 FHD PT'],
  ['dazn eleven 6', 'DAZN 6 FHD PT'],
  ['diema sport 3', 'Diema Sport 3 FHD BG'],
  ['espn deportes', 'ESPN Deportes US'],
  ['max sport 3', 'Max Sport 3 FHD BG'],
  ['nova sport', 'Nova Sport HD BG'],
  ['sport tv+', 'Sport TV+ PT'],
  ['sport tv 1', 'Sport TV 1 FHD PT'],
  ['sport tv 2', 'Sport TV 2 FHD PT'],
  ['sport tv 3', 'Sport TV 3 HD PT'],
  ['sport tv 4', 'Sport TV 4 HD PT'],
  ['sport tv 5', 'Sport TV 5 HD PT'],
  ['sport tv 6', 'Sport TV 6 FHD PT'],
  ['sky sports f1', 'Sky Sports F1 FHD UK'],
  ['sky sports tennis', 'Sky Sports Tennis FHD UK'],
  ['tennis channel', 'Tennis Channel HD US'],
  ['v sport motor', 'V Sport Motor SE'],
  ['yes', 'YES Network US']
]);

const EVENT_TO_CHANNEL_EQUIVALENCES = new Map([
    ['m+ laliga', 'M+ LALIGA ID: 84'],
    ['m. laliga', 'M+ LALIGA ID: 84'],
    ['dazn laliga', 'DAZN La Liga HD'],
    ['m+ vamos', '#Vamos Spain ID: 521'],
    ['movistar plus+', 'Movistar Supercopa de España (ID 437)'],
    ['m+ liga de campeones', 'Movistar Liga de Campeones ID: 435'],
    ['dazn 1', 'DAZN 1 Spain ID: 445'],
    ['dazn 2', 'DAZN 2 Spain ID: 446'],
    ['dazn 3', 'DAZN 3 Spain ID: 447'],
    ['dazn 4', 'DAZN 4 Spain ID: 448'],
    ['dazn baloncesto', 'DAZN Baloncesto ID: 166'],
    ['dazn baloncesto 2', 'DAZN Baloncesto 2 ID: 167'],
    ['dazn baloncesto 3', 'DAZN Baloncesto 3 ID: 168'],
    ['m+ baloncesto', 'M+ Baloncesto ID: 25'],
    ['m+ baloncesto 2', 'M+ Baloncesto 2 ID: 18'],
    ['m+ baloncesto 3', 'M+ Baloncesto 3 ID: 28'],
    ['m+ baloncesto 4', 'M+ Baloncesto 4 ID: 26'],
    ['m+ baloncesto 5', 'M+ Baloncesto 5 ID: 27'],
    ['tennis channel', 'Tennis Channel ID: 40'],
    ['teledeporte', 'Teledeporte ID: 529']
]);

const CHANNEL_DISPLAY_NAMES = new Map([
    ['m+ laliga', 'M+ LALIGA'],
    ['m. laliga', 'M+ LALIGA'],
    ['movistar laliga', 'M+ LALIGA'],
    ['movistar la liga', 'M+ LALIGA'],
    ['m+ laliga tv', 'M+ LALIGA'],
    ['dazn la liga hd', 'DAZN LaLiga'],
    ['dazn laliga', 'DAZN LaLiga'],
    ['#vamos spain', 'M+ Vamos'],
    ['movistar supercopa de espana', 'Movistar Plus+'],
    ['movistar liga de campeones', 'M+ Liga de Campeones'],
    ['dazn 1 spain', 'DAZN 1'],
    ['dazn 2 spain', 'DAZN 2'],
    ['dazn 3 spain', 'DAZN 3'],
    ['dazn 4 spain', 'DAZN 4'],
    ['dazn baloncesto', 'DAZN Baloncesto'],
    ['dazn baloncesto 2', 'DAZN Baloncesto 2'],
    ['dazn baloncesto 3', 'DAZN Baloncesto 3'],
    ['m+ baloncesto', 'M+ Baloncesto'],
    ['m+ baloncesto 2', 'M+ Baloncesto 2'],
    ['m+ baloncesto 3', 'M+ Baloncesto 3'],
    ['m+ baloncesto 4', 'M+ Baloncesto 4'],
    ['m+ baloncesto 5', 'M+ Baloncesto 5'],
    ['tennis channel', 'Tennis Channel'],
    ['teledeporte', 'Teledeporte']
]);

function getChannelDisplayName(rawName) {
    const cleaned = String(rawName || '')
        .replace(/\s*\(\s*id\s*:?\s*\d+\s*\)/gi, '')
        .replace(/\s*id\s*:?\s*\d+\b/gi, '')
        .replace(/\s+/g, ' ')
        .trim();
    const lookupKey = cleanStr(cleaned);
    return CHANNEL_DISPLAY_NAMES.get(lookupKey) || cleaned;
}

const UNMAPPED_EVENT_CHANNEL_KEYS = new Set([
    'dazn',
    'dazn app gratis',
    'fctv33'
]);

const EXPLICIT_STREAM_ID_EQUIVALENCES = [
    { key: 'm+ laliga', name: 'M+ LALIGA', streamId: '84' },
    { key: 'm. laliga', name: 'M+ LALIGA', streamId: '84' },
    { key: 'dazn baloncesto', name: 'DAZN Baloncesto', streamId: '166' },
    { key: 'dazn baloncesto 2', name: 'DAZN Baloncesto 2', streamId: '167' },
    { key: 'dazn baloncesto 3', name: 'DAZN Baloncesto 3', streamId: '168' },
    { key: 'm+ baloncesto', name: 'M+ Baloncesto', streamId: '25' },
    { key: 'm+ baloncesto 2', name: 'M+ Baloncesto 2', streamId: '18' },
    { key: 'm+ baloncesto 3', name: 'M+ Baloncesto 3', streamId: '28' },
    { key: 'm+ baloncesto 4', name: 'M+ Baloncesto 4', streamId: '26' },
    { key: 'm+ baloncesto 5', name: 'M+ Baloncesto 5', streamId: '27' },
    { key: 'tennis channel', name: 'Tennis Channel', streamId: '40' },
    { key: 'teledeporte', name: 'Teledeporte', streamId: '529' }
];

function getExplicitStreamEquivalence(rawName) {
    const key = cleanStr(
        String(rawName || '')
            .replace(/\[\s*\]/g, '')
            .replace(/\b(?:id\s*:?\s*\d+|\(\s*id\s*:?\s*\d+\s*\))/gi, ' ')
            .replace(/\s+/g, ' ')
            .trim()
    );
    if (!key) return null;
    return EXPLICIT_STREAM_ID_EQUIVALENCES.find(eq => eq.key === key) || null;
}

function resolveDaddyLiveBaseOrigin() {
    const raw = String(typeof DADDYLIVE_ACTIVE_DOMAIN !== 'undefined' ? DADDYLIVE_ACTIVE_DOMAIN : '').trim();
    if (!raw || raw.startsWith('{')) return 'https://dlstreams.pk';
    const host = raw.replace(/^https?:\/\//i, '').replace(/\/.*$/, '').trim();
    return host ? `https://${host}` : 'https://dlstreams.pk';
}

function ensureEquivalentDaddyLiveChannels() {
    const baseOrigin = resolveDaddyLiveBaseOrigin();
    for (const eq of EXPLICIT_STREAM_ID_EQUIVALENCES) {
        const exists = allCatalogChannels.some(ch =>
            cleanStr(ch.name) === eq.key ||
            cleanStr(getChannelDisplayName(ch.name)) === cleanStr(eq.name) ||
            String(ch.stream_id || '') === eq.streamId
        );
        if (!exists) {
            allCatalogChannels.push({
                id: `ddl-eq-${eq.streamId}`,
                stream_id: eq.streamId,
                name: eq.name,
                url: `${baseOrigin}/cast/stream-${eq.streamId}.php`,
                source: 'daddylive',
                badge: 'DDL'
            });
        }
    }
}


function normalizeCatalogLookupKey(name) {
    const base = cleanStr(
        String(name || '')
            .replace(/\b(?:id\s*:?\s*\d+|\(\s*id\s*:?\s*\d+\s*\))/gi, ' ')
            .replace(/[()+]/g, ' ')
            .replace(/\s+/g, ' ')
            .trim()
    );
    const mapped = CHANNEL_DISPLAY_NAMES.get(base);
    if (mapped) return cleanStr(mapped);
    return base
        .replace(/\b(?:fhd|hd|sd|hevc|4k|us|uk|pt|es|fr|it|de|bg|cy|dk|se)\b/g, ' ')
        .replace(/\s+/g, ' ')
        .trim();
}

function resolveExplicitChannelEquivalence(rawName) {
    const key = cleanStr(
        String(rawName || '')
            .replace(/\[\s*\]/g, '')
            .replace(/\s+/g, ' ')
            .trim()
    );
    if (!key || UNMAPPED_EVENT_CHANNEL_KEYS.has(key)) return null;
    return EVENT_TO_CHANNEL_EQUIVALENCES.get(key) || null;
}

function updateLiveClock() {
    const now = new Date();
    const options = { timeZone: 'Europe/Madrid', hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false };
    const timeStr = new Intl.DateTimeFormat('es-ES', options).format(now);
    const clockElem = document.getElementById('liveClock');
    if (clockElem) clockElem.textContent = timeStr;
}
setInterval(updateLiveClock, 1000);
updateLiveClock();

function cleanStr(str) {
    return (str || '')
        .toLowerCase()
        .replace(/á/g, 'a').replace(/é/g, 'e').replace(/í/g, 'i')
        .replace(/ó/g, 'o').replace(/ú/g, 'u').replace(/ç/g, 'c')
        .replace(/ñ/g, 'n')
        .replace(/[|,;/]+/g, ' ')
        .replace(/\s+/g, ' ')
        .trim();
}

function normalizeTimeQuery(rawQuery) {
    const q = (rawQuery || '').toLowerCase().trim();
    if (!q) return '';
    const exactTimeMatch = q.match(/^(\d{1,2}):(\d{2})$/);
    if (exactTimeMatch) {
        const hh = exactTimeMatch[1].padStart(2, '0');
        const mm = exactTimeMatch[2];
        return `${hh}:${mm}`;
    }
    const hourColonMatch = q.match(/^(\d{1,2}):$/);
    if (hourColonMatch) {
        return `${hourColonMatch[1].padStart(2, '0')}:`;
    }
    const colonMinMatch = q.match(/^:(\d{1,2})$/);
    if (colonMinMatch) {
        return `:${colonMinMatch[1]}`;
    }
    if (q === ':') {
        return ':';
    }
    if (/^\d{1,2}$/.test(q)) {
        return q;
    }
    return '';
}

function extractCardCompetitionName(tr) {
    if (!tr) return '';
    const compEl = tr.querySelector('.comp-meta');
    if (compEl) {
        const clone = compEl.cloneNode(true);
        clone.querySelectorAll('.favorite-pin').forEach(pin => pin.remove());
        let txt = (clone.textContent || '').replace(/\s+/g, ' ').trim();
        if (txt.startsWith('(') && txt.endsWith(')') && txt.length >= 2) {
            txt = txt.slice(1, -1).trim();
        }
        if (txt) return txt;
    }
    const sportTag = (tr.querySelector('.sport-tag')?.textContent || '').replace(/\s+/g, ' ').trim();
    if (sportTag) {
        return sportTag.replace(/^[^\p{L}\p{N}]+\s*/u, '').trim();
    }
    return '';
}

function matchesTimeOrTextSearch(tr, rawQuery) {
    const trimmed = (rawQuery || '').trim();
    if (!trimmed) return true;

    const rowTime = (tr.getAttribute('data-time') || '').trim();
    const eventText = cleanStr(tr.querySelector('.stg-event-title')?.textContent || '');
    const channelTexts = Array.from(
        tr.querySelectorAll('.stg-channels-row .tv-badge, .stg-channels-row .stg-cdn-channel, .stg-channels-row .channel-action')
    ).map(el => cleanStr((el.textContent || '').replace(/^▶\s*/, '')));
    const channelsCombined = channelTexts.join(' ');
    const normQuery = cleanStr(trimmed);

    const timeNorm = normalizeTimeQuery(trimmed);
    if (timeNorm && rowTime) {
        if (/^\d{1,2}$/.test(timeNorm)) {
            const hh = rowTime.split(':')[0] || '';
            const mm = rowTime.split(':')[1] || '';
            if (
                hh === timeNorm.padStart(2, '0') ||
                hh.startsWith(timeNorm) ||
                String(parseInt(hh, 10)) === timeNorm ||
                mm.startsWith(timeNorm)
            ) {
                return true;
            }
        } else if (timeNorm.endsWith(':')) {
            const hhWanted = timeNorm.slice(0, -1).padStart(2, '0');
            if (rowTime.startsWith(`${hhWanted}:`)) return true;
        } else if (timeNorm.startsWith(':')) {
            if (timeNorm === ':') {
                if (rowTime.includes(':')) return true;
            } else {
                const mmWanted = timeNorm.slice(1);
                const mmActual = rowTime.split(':')[1] || '';
                if (mmActual.startsWith(mmWanted)) return true;
            }
        } else {
            if (rowTime === timeNorm || rowTime.startsWith(timeNorm)) return true;
        }
    }

    return eventText.includes(normQuery) || channelsCombined.includes(normQuery);
}

function updateStickyHeadingOffset() {
    const panel = document.getElementById('stickyPanel');
    if (!panel) return;
    document.documentElement.style.setProperty('--sticky-panel-height', panel.getBoundingClientRect().height + 'px');
}

function handleSportChange(changedSport) {
    const chkFutbol = document.getElementById('chk-futbol');
    const chkBaloncesto = document.getElementById('chk-baloncesto');
    const chkTenis = document.getElementById('chk-tenis');
    const chkMotor = document.getElementById('chk-motor');
    const chkTodos = document.getElementById('chk-todos');

    const sportCheckboxes = [chkFutbol, chkBaloncesto, chkTenis, chkMotor];

    if (changedSport === 'todos') {
        const state = chkTodos.checked;
        sportCheckboxes.forEach(chk => chk.checked = state);
    } else {
        const allChecked = sportCheckboxes.every(chk => chk.checked);
        if (allChecked) {
            chkTodos.checked = true;
        } else {
            chkTodos.checked = false;
        }
    }
    applyFilters();
}

function setFilter(filterType) {
    currentFilter = cleanStr(filterType);
    const isFavView = (currentFilter === 'favoritos');

    document.body.classList.toggle('favorites-view', isFavView);
    document.querySelectorAll('#futbolenlatv-controls .stat-card').forEach(card => card.classList.remove('active-card'));

    const activeCard = document.getElementById('card-' + currentFilter);
    if (activeCard) activeCard.classList.add('active-card');

    const compCheckboxes = document.querySelectorAll('.comp-chk');
    compCheckboxes.forEach(chk => {
        if (isFavView) {
            chk.checked = true;
            chk.disabled = true;
            chk.style.opacity = '0.6';
            chk.style.cursor = 'not-allowed';
        } else {
            chk.disabled = false;
            chk.style.opacity = '1';
            chk.style.cursor = 'pointer';
        }
    });

    applyFilters();
}

function updateStatsForActiveView() {
    if (currentActiveView === 'futbolenlatv') {
        const table = document.getElementById('futbolenlatvTable');
        if (!table) return;
        const trs = table.getElementsByClassName('stg-event-card');

        if (fixedFavoritesCount === null) {
            let initialFavs = 0;
            for (let i = 0; i < trs.length; i++) {
                const tr = trs[i];
                if (tr.id === 'dynamicEmptyState') continue;
                const isFiltered = tr.getAttribute('data-filtered') === 'true';
                if (isFiltered) {
                    initialFavs++;
                }
            }
            fixedFavoritesCount = initialFavs;
        }

        let madCount = 0;
        let manCount = 0;
        let tarCount = 0;
        let nocCount = 0;
        let proxCount = 0;

        const checkedSports = new Set();
        document.querySelectorAll('.comp-chk:checked').forEach(chk => { checkedSports.add(cleanStr(chk.value)); });

        const rawSearchQuery = document.getElementById('agendaSearch')?.value || '';

        for (let i = 0; i < trs.length; i++) {
            const tr = trs[i];
            if (tr.id === 'dynamicEmptyState') continue;

            const rowSlot = cleanStr(tr.getAttribute('data-slot'));
            const sport = cleanStr(tr.getAttribute('data-sport'));
            const rowDate = tr.getAttribute('data-date');
            const isToday = (rowDate === TODAY_DATE_STR);

            const matchesSport = checkedSports.has('todos') || checkedSports.has(sport);
            const matchesSearch = matchesTimeOrTextSearch(tr, rawSearchQuery);

            if (matchesSport && matchesSearch) {
                if (rowDate > TODAY_DATE_STR) proxCount++;
                else if (isToday) {
                    if (rowSlot === 'madrugada') madCount++;
                    else if (rowSlot === 'manana') manCount++;
                    else if (rowSlot === 'tarde') tarCount++;
                    else if (rowSlot === 'noche') nocCount++;
                }
            }
        }

        const cardFav = document.querySelector('#card-favoritos .val');
        const cardMad = document.querySelector('#card-madrugada .val');
        const cardMan = document.querySelector('#card-manana .val');
        const cardTar = document.querySelector('#card-tarde .val');
        const cardNoc = document.querySelector('#card-noche .val');
        const cardProx = document.querySelector('#card-proximamente .val');

        if (cardFav) cardFav.textContent = fixedFavoritesCount;
        if (cardMad) cardMad.textContent = madCount;
        if (cardMan) cardMan.textContent = manCount;
        if (cardTar) cardTar.textContent = tarCount;
        if (cardNoc) cardNoc.textContent = nocCount;
        if (cardProx) cardProx.textContent = proxCount;
    }
}

function switchView(viewName) {
    currentActiveView = viewName;
    const btnFutbolenlatv = document.getElementById('btn-view-futbolenlatv');
    const btnChannels = document.getElementById('btn-view-channels');

    const futbolenlatvContainer = document.getElementById('futbolenlatv-view-container');
    const channelsContainer = document.getElementById('channels-view-container');

    const futbolenlatvControls = document.getElementById('futbolenlatv-controls');
    const channelsControls = document.getElementById('channels-controls');

    if (btnFutbolenlatv) btnFutbolenlatv.classList.remove('active');
    if (btnChannels) btnChannels.classList.remove('active');

    futbolenlatvContainer.style.display = 'none';
    channelsContainer.style.display = 'none';
    futbolenlatvControls.style.display = 'none';
    channelsControls.style.display = 'none';

    if (viewName === 'futbolenlatv') {
        if (btnFutbolenlatv) btnFutbolenlatv.classList.add('active');
        futbolenlatvContainer.style.display = 'block';
        futbolenlatvControls.style.display = 'block';
        setFilter(getCurrentTimeSlotFilter());
    } else if (viewName === 'channels') {
        if (btnChannels) btnChannels.classList.add('active');
        channelsContainer.style.display = 'block';
        channelsControls.style.display = 'block';
        currentLetterFilter = 'EVENTOS';
        document.querySelectorAll('#channels-controls .letter-btn[data-mode]').forEach(btn => {
            btn.classList.toggle('active', (btn.getAttribute('data-mode') || btn.textContent.trim()) === 'EVENTOS');
        });
        loadChannelsCatalog();
    }
    updateStickyHeadingOffset();
}

function rebuildCatalogIndex() {
    catalogChannelMap = new Map();
    allCatalogChannels.forEach((ch, idx) => {
        if (!ch.id) ch.id = `ch-${idx + 1}`;
        catalogChannelMap.set(String(ch.id), ch);
    });
}

async function initApp() {
    const ddlList = (typeof EMBEDDED_DADDYLIVE_CHANNELS !== 'undefined' && Array.isArray(EMBEDDED_DADDYLIVE_CHANNELS))
        ? EMBEDDED_DADDYLIVE_CHANNELS.map((ch, i) => ({
            id: ch.id || `ddl-${i + 1}`,
            stream_id: ch.stream_id || ch.id || '',
            name: String(ch.name || '').trim(),
            url: ch.url || '',
            image: ch.logo || ch.image || '',
            source: 'daddylive',
            badge: 'DDL'
        })).filter(ch => ch.name)
        : [];

    allCatalogChannels = [...ddlList];
    ensureEquivalentDaddyLiveChannels();

    allCatalogChannels.sort((a, b) => {
        const nameA = (a.name || '').trim();
        const nameB = (b.name || '').trim();
        return nameA.localeCompare(nameB, 'es', { sensitivity: 'accent', numeric: true });
    });

    rebuildCatalogIndex();
    rebuildChannelEventsIndex();
    filterChannels();
    linkAgendaChannelsToCdn();
    hydrateCompetitionLinks();
}

async function loadChannelsCatalog() {
    if (allCatalogChannels.length > 0) {
        rebuildChannelEventsIndex();
        filterChannels();
        return;
    }
    await initApp();
}

function normalizeChannelName(name) {
    return String(name || '').toLowerCase()
        .normalize('NFD').replace(/[\u0300-\u036f]/g, '')
        .replace(/ (?:id\s*:?\s*\d+|spain|espana|england|deutschland|portugal|france|italia) /g, ' ')
        .replace(/ (hd|fhd|sd|hevc|4k|us|uk|pt|es|fr|it|de) /g, ' ')
        .replace(/[^a-z0-9]/g, '')
        .trim();
}

function extractCountryCodeFromLabel(label) {
    const norm = cleanStr(label);
    if (!norm) return '';
    if (/ (?:estados unidos|ee\.?\s*uu\.?|usa|u\.s\.) /.test(norm)) return 'US';
    if (/ (?:reino unido|uk|u\.k\.) /.test(norm)) return 'UK';
    if (/ (?:portugal|pt) /.test(norm)) return 'PT';
    if (/ (?:espana|españa|es) /.test(norm)) return 'ES';
    if (/ (?:alemania|deutschland|de) /.test(norm)) return 'DE';
    if (/ (?:francia|fr) /.test(norm)) return 'FR';
    if (/ (?:italia|it) /.test(norm)) return 'IT';
    if (/ (?:bulgaria|bg) /.test(norm)) return 'BG';
    if (/ (?:chipre|cy) /.test(norm)) return 'CY';
    if (/ (?:dinamarca|dk) /.test(norm)) return 'DK';
    if (/ (?:suecia|se) /.test(norm)) return 'SE';
    return '';
}

function resolveMappedFavoriteName(channelName, countryHint = '') {
    const rawClean = cleanStr(String(channelName || '').replace(/\[\s*\]/g, '').replace(/\s+/g, ' ').trim());
    const baseKey = rawClean.replace(/\s*[·–—-]\s*[^·–—-]+$/u, '').trim();
    const countryUpper = String(
        countryHint || extractCountryCodeFromLabel(channelName) || ''
    ).toUpperCase().trim();

    if (baseKey === 'sky sport tennis' || baseKey === 'sky sports tennis') {
        return countryUpper === 'DE' ? 'Sky Sport Tennis FHD DE' : 'Sky Sports Tennis FHD UK';
    }

    if (AGENDA_CHANNEL_ALIASES.has(rawClean)) {
        return AGENDA_CHANNEL_ALIASES.get(rawClean);
    }
    if (baseKey && AGENDA_CHANNEL_ALIASES.has(baseKey)) {
        return AGENDA_CHANNEL_ALIASES.get(baseKey);
    }
    return null;
}

function findCatalogChannel(channelName, countryHint = '') {
    const mappedName = resolveMappedFavoriteName(channelName, countryHint);
    const targetName = mappedName || channelName;
    const wanted = normalizeChannelName(targetName);
    if (!wanted) return null;

    if (mappedName) {
        const directMapped = allCatalogChannels.find(ch =>
            cleanStr(ch.name) === cleanStr(mappedName) || normalizeChannelName(ch.name) === wanted
        );
        if (directMapped) return directMapped;
    }

    const hintLower = String(countryHint || '').toLowerCase().trim();
    if (hintLower) {
        const exactWithCountry = allCatalogChannels.find(ch => {
            const rawLower = String(ch.name || '').toLowerCase();
            return normalizeChannelName(ch.name) === wanted && rawLower.includes(` ${hintLower}`);
        });
        if (exactWithCountry) return exactWithCountry;
    }

    let found = allCatalogChannels.find(ch => normalizeChannelName(ch.name) === wanted);
    if (found) return found;

    found = allCatalogChannels.find(ch => {
        const cName = normalizeChannelName(ch.name);
        return cName.includes(wanted) || wanted.includes(cName);
    });
    if (found) return found;

    return null;
}

function extractDaddyLiveId(rawUrlOrId) {
    const str = String(rawUrlOrId || '').trim();
    if (/^\d+$/.test(str)) return str;
    try {
        const u = new URL(str);
        const qId = u.searchParams.get('id');
        if (qId && /^\d+$/.test(qId)) return qId;
        const m = u.pathname.match(/stream-(\d+)\.php/i);
        if (m) return m[1];
    } catch (_) {
        const m = str.match(/(?:[?&]id=|stream-)(\d+)/i);
        if (m) return m[1];
    }
    return null;
}

function safeDaddyLiveUrl(ch) {
    const rawUrl = String(ch?.url || ch?.player_url || '').trim();
    let origin = 'https://dlstreams.pk';
    try {
        if (rawUrl) {
            const u = new URL(rawUrl);
            origin = `${u.protocol}//${u.host}`;
        }
    } catch (_) {}

    const streamId = ch?.stream_id || extractDaddyLiveId(rawUrl) || extractDaddyLiveId(ch?.id);
    if (streamId) {
        return `${origin}/cast/stream-${streamId}.php`;
    }

    if (!rawUrl) return null;
    try {
        const u = new URL(rawUrl);
        if ((u.protocol === 'https:' || u.protocol === 'http:') && !u.pathname.toLowerCase().includes('/watch.php')) {
            return u.href;
        }
    } catch (_) {}
    return null;
}

function safePlayerUrl(ch) {
    if (!ch) return null;
    const raw = String(ch.player_url || ch.url || '').trim();
    if (!raw) return null;
    try {
        const u = new URL(raw);
        if (u.protocol !== 'https:' || !['cdnlivetv.tv', 'www.cdnlivetv.tv'].includes(u.hostname)) {
            return null;
        }
        return u.href;
    } catch (_) {
        return null;
    }
}

function safeOkRuEmbedUrl(rawUrl) {
    const trimmed = String(rawUrl || '').trim();
    if (!trimmed) return null;
    const normalized = trimmed.startsWith('//') ? `https:${trimmed}` : trimmed;
    try {
        const u = new URL(normalized);
        const validHost = u.hostname === 'ok.ru' || u.hostname === 'www.ok.ru';
        const validPath = /^\/videoembed\/[A-Za-z0-9_-]+\/?$/.test(u.pathname);
        if (u.protocol !== 'https:' || !validHost || !validPath) {
            return null;
        }
        const videoId = u.pathname.match(/^\/videoembed\/([A-Za-z0-9_-]+)/)?.[1];
        if (!videoId) return null;
        return `https://ok.ru/videoembed/${videoId}?nochat=1`;
    } catch (_) {
        return null;
    }
}

function syncFullscreenButtonLabel() {
    const btn = document.getElementById('player-fullscreen-btn');
    if (!btn) return;
    const dialog = document.getElementById('player-dialog');
    const content = document.getElementById('player-content');
    const fsEl = document.fullscreenElement;
    const isActive = Boolean(fsEl && (fsEl === dialog || fsEl === content || (dialog && dialog.contains(fsEl))));
    btn.textContent = isActive ? '🗗 Salir pantalla completa' : '⛶ Pantalla completa';
}

async function togglePlayerFullscreen() {
    const dialog = document.getElementById('player-dialog');
    const target = document.getElementById('player-content') || dialog;
    if (!target) return;

    try {
        const fsEl = document.fullscreenElement;
        if (fsEl && (fsEl === dialog || fsEl === target || (dialog && dialog.contains(fsEl)))) {
            if (typeof document.exitFullscreen === 'function') {
                await document.exitFullscreen();
            }
        } else if (typeof target.requestFullscreen === 'function') {
            await target.requestFullscreen({ navigationUI: 'hide' });
        }
    } catch (_) {
    } finally {
        syncFullscreenButtonLabel();
    }
}

document.addEventListener('fullscreenchange', syncFullscreenButtonLabel);

function clearPlayerFallbackTimer() {
    if (playerFallbackTimer !== null) {
        clearTimeout(playerFallbackTimer);
        playerFallbackTimer = null;
    }
}

function configureExternalFallback(externalUrl) {
    const link = document.getElementById('player-external-link');
    const notice = document.getElementById('player-fallback-notice');
    clearPlayerFallbackTimer();
    if (notice) notice.style.display = 'none';

    const cleanExternal = String(externalUrl || '').trim();
    if (!link) return;

    if (!cleanExternal) {
        link.removeAttribute('href');
        link.style.display = 'none';
        return;
    }

    link.href = cleanExternal;
    link.style.display = 'inline-flex';
    link.onclick = (e) => {
        if (isMobileOrFireTv()) {
            e.preventDefault();
            window.location.assign(cleanExternal);
        }
    };

    playerFallbackTimer = setTimeout(() => {
        if (notice) notice.style.display = 'flex';
    }, 6500);
}

function openOkRuModal(name, rawUrl) {
    const titleEl = document.getElementById('player-title');
    const contentEl = document.getElementById('player-content');
    const dialog = document.getElementById('player-dialog');
    if (!titleEl || !contentEl || !dialog) return;

    titleEl.textContent = `Reproduciendo: ${name}`;
    const validUrl = safeOkRuEmbedUrl(rawUrl);
    configureExternalFallback(validUrl || rawUrl || '');

    if (!validUrl) {
        contentEl.innerHTML =
            `<div style="display:flex;height:100%;align-items:center;justify-content:center;padding:20px;text-align:center;color:#94a3b8;">URL de OK.ru no válida para <strong>${name}</strong>.</div>`;
    } else {
        contentEl.innerHTML =
            `<iframe src="${validUrl}" style="width:100%; height:100%; border:none;" frameborder="0" allow="autoplay; encrypted-media; fullscreen" allowfullscreen referrerpolicy="no-referrer"></iframe>`;
    }
    if (!dialog.open) dialog.showModal();
    syncFullscreenButtonLabel();
}

function openPlayerModal(name, url, externalUrl = '') {
    const titleEl = document.getElementById('player-title');
    const contentEl = document.getElementById('player-content');
    const dialog = document.getElementById('player-dialog');
    if (!titleEl || !contentEl || !dialog) return;

    titleEl.textContent = `Reproduciendo: ${name}`;
    const cleanUrl = String(url || '').trim();
    configureExternalFallback(externalUrl || cleanUrl);

    if (!cleanUrl) {
        contentEl.innerHTML =
            `<div style="display:flex;height:100%;align-items:center;justify-content:center;padding:20px;text-align:center;color:#94a3b8;">No hay URL válida para <strong>${name}</strong>.</div>`;
    } else {
        contentEl.innerHTML =
            `<iframe src="${cleanUrl}" style="width:100%; height:100%; border:none; display:block;" frameborder="0" allow="autoplay; encrypted-media; fullscreen" allowfullscreen referrerpolicy="no-referrer"></iframe>`;
    }

    if (!dialog.open) dialog.showModal();
    syncFullscreenButtonLabel();
}

function openDaddyLivePlayerById(channelId) {
    const ch = catalogChannelMap.get(String(channelId));
    if (!ch) {
        openPlayerModal('Canal DaddyLive', '', '');
        return;
    }
    const castUrl = safeDaddyLiveUrl(ch);
    const fallbackUrl = String(ch.url || castUrl || '').trim();
    openPlayerModal(ch.name || 'Canal DaddyLive', castUrl || '', fallbackUrl);
}

function linkAgendaChannelsToCdn() {
    document.querySelectorAll('#futbolenlatvTable .stg-cdn-channel').forEach(btn => {
        const rawName = String(btn.getAttribute('data-ch-name') || '').replace(/\[\s*\]/g, '').replace(/\s+/g, ' ').trim();
        const countryHint = String(
            btn.getAttribute('data-ch-country') || extractCountryCodeFromLabel(rawName) || ''
        ).trim();
        const mappedName = resolveMappedFavoriteName(rawName, countryHint);
        const catalogCh = findCatalogChannel(rawName, countryHint);
        const displayLabel = catalogCh?.name || mappedName || rawName;

        btn.textContent = '▶ ' + displayLabel;
        btn.onclick = (e) => {
            e.preventDefault();
            if (catalogCh?.source === 'daddylive') {
                openDaddyLivePlayerById(catalogCh.id);
                return;
            }
            const eq = getExplicitStreamEquivalence(rawName) || getExplicitStreamEquivalence(mappedName);
            if (eq) {
                const eqUrl = safeDaddyLiveUrl({
                    stream_id: eq.streamId,
                    url: `${resolveDaddyLiveBaseOrigin()}/cast/stream-${eq.streamId}.php`
                });
                openPlayerModal(catalogCh?.name || eq.name, eqUrl || '', eqUrl || '');
                return;
            }
            const playerUrl = catalogCh ? safePlayerUrl(catalogCh) : null;
            openPlayerModal(displayLabel, playerUrl || '', catalogCh?.url || '');
        };
    });

    document.querySelectorAll('#futbolenlatvTable .stg-event-card').forEach(row => {
        row.querySelectorAll('.tv-badge').forEach(badge => {
            badge.removeAttribute('href');
            badge.classList.remove('channel-chip-link');
            badge.onclick = null;
            badge.textContent = badge.textContent.replace(' 🔗', '').replace(' ▶', '').trim();
        });
    });
}

function isEventInPlay(dateIso, timestamp, nowMs = Date.now()) {
    const TWO_HOURS_MS = 2 * 3600 * 1000;
    if (dateIso !== TODAY_DATE_STR) return false;
    return Number.isFinite(timestamp) && timestamp <= nowMs && (nowMs - timestamp) <= TWO_HOURS_MS;
}

function extractEventChannelsForIndex(card) {
    if (!card) return [];
    const names = [];
    const seen = new Set();

    card.querySelectorAll('.stg-channels-row .tv-badge, .stg-channels-row .stg-cdn-channel').forEach(el => {
        if (el.classList.contains('channel-action')) return;
        const raw = String(el.getAttribute('data-ch-name') || el.textContent || '')
            .replace(/^▶\s*/, '')
            .replace(/\s*🔗\s*$/, '')
            .trim();
        const mappedName = resolveExplicitChannelEquivalence(raw);
        if (!mappedName) return;

        const wantedStreamId = extractDaddyLiveId(mappedName);
        const mappedLookup = normalizeCatalogLookupKey(mappedName);
        const catalogCh = Array.isArray(allCatalogChannels)
            ? (
                (wantedStreamId
                    ? allCatalogChannels.find(ch => String(ch.stream_id || extractDaddyLiveId(ch.url) || '') === String(wantedStreamId))
                    : null) ||
                allCatalogChannels.find(ch => cleanStr(ch.name) === cleanStr(mappedName)) ||
                allCatalogChannels.find(ch => normalizeCatalogLookupKey(ch.name) === mappedLookup)
            )
            : null;
        const display = (catalogCh?.name || mappedName).trim();
        const displayKey = cleanStr(getChannelDisplayName(display));
        const key = wantedStreamId ? `id:${wantedStreamId}` : (normalizeCatalogLookupKey(display) || cleanStr(display));
        if (key && !seen.has(key)) {
            seen.add(key);
            names.push({ key, display, displayKey, streamId: wantedStreamId || '' });
        }
    });

    return names;
}

let channelEventsDataIndex = new Map();

function escapeHtmlText(str) {
    return String(str || '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;');
}

function formatDateGroupLabel(dateIso) {
    if (!dateIso) return 'Fecha por confirmar';
    if (dateIso === TODAY_DATE_STR) return 'Hoy';
    const parts = dateIso.split('-');
    if (parts.length === 3) {
        return `${parts[2]}/${parts[1]}/${parts[0]}`;
    }
    return dateIso;
}

function extractEventRecordFromCard(card) {
    const dateIso = card.getAttribute('data-date') || '';
    const ts = Number(card.getAttribute('data-ts')) || 0;
    const hora = (card.getAttribute('data-time') || '').trim();
    const isLive = card.classList.contains('previous-event') || isEventInPlay(dateIso, ts);
    const isFav = card.getAttribute('data-filtered') === 'true';
    const sportTag = (card.querySelector('.sport-tag')?.textContent || '').replace(/\s+/g, ' ').trim();
    const compName = extractCardCompetitionName(card);
    const title = (card.querySelector('.stg-event-title')?.textContent || '').replace(/\s+/g, ' ').trim();

    const secondaryChannels = [];
    const fctvLinks = [];
    card.querySelectorAll('.stg-channels-row .tv-badge, .stg-channels-row .stg-cdn-channel').forEach(el => {
        const txt = (el.textContent || '').replace(/^▶\s*/, '').replace(/\s*🔗\s*$/, '').trim();
        if (txt) secondaryChannels.push(txt);
    });
    card.querySelectorAll('.stg-channels-row a.channel-action').forEach(a => {
        const href = (a.getAttribute('href') || '').trim();
        const label = (a.textContent || '▶ FCTV33').trim();
        if (href) fctvLinks.push({ href, label });
    });

    return {
        dateIso,
        ts,
        hora,
        isLive,
        isFav,
        sportTag,
        compName,
        title,
        secondaryChannels,
        fctvLinks
    };
}

function rebuildChannelEventsIndex() {
    channelEventsIndex = new Map();
    channelEventsDataIndex = new Map();

    const cards = Array.from(document.querySelectorAll('#futbolenlatvTable .stg-event-card'))
        .filter(card => card.id !== 'dynamicEmptyState')
        .filter(card => cleanStr(card.getAttribute('data-source') || '') !== 'fctv33');

    for (const card of cards) {
        const clone = card.cloneNode(true);
        clone.removeAttribute('id');
        clone.style.display = '';
        clone.querySelectorAll('a.channel-action').forEach(a => {
            if (/fctv33/i.test(a.textContent || '') || /fctv/i.test(a.getAttribute('href') || '')) {
                a.remove();
            }
        });

        const record = extractEventRecordFromCard(card);
        const channels = extractEventChannelsForIndex(card);
        if (!channels.length) continue;

        const dedupSig = `${record.dateIso}|${record.hora}|${cleanStr(record.compName)}|${cleanStr(record.title)}`;

        for (const chEntry of channels) {
            const keys = typeof chEntry === 'string'
                ? [normalizeCatalogLookupKey(chEntry) || cleanStr(chEntry)]
                : [chEntry.key, chEntry.displayKey ? `disp:${chEntry.displayKey}` : ''].filter(Boolean);
            for (const key of keys) {
                if (!channelEventsIndex.has(key)) {
                    channelEventsIndex.set(key, []);
                }
                if (!channelEventsIndex.get(key).includes(clone.outerHTML)) {
                    channelEventsIndex.get(key).push(clone.outerHTML);
                }

                if (!channelEventsDataIndex.has(key)) {
                    channelEventsDataIndex.set(key, []);
                }
                const list = channelEventsDataIndex.get(key);
                if (!list.some(item => item._sig === dedupSig)) {
                    list.push({ ...record, _sig: dedupSig });
                }
            }
        }
    }
}

function getEventsRecordsForCatalogChannel(channelOrName) {
    const isObj = channelOrName && typeof channelOrName === 'object';
    const channelName = isObj ? (channelOrName.name || '') : String(channelOrName || '');
    const streamId = isObj
        ? String(channelOrName.stream_id || extractDaddyLiveId(channelOrName.url) || '')
        : String(extractDaddyLiveId(channelName) || '');
    if (streamId && channelEventsDataIndex.has(`id:${streamId}`)) {
        return channelEventsDataIndex.get(`id:${streamId}`);
    }
    const dispKey = cleanStr(getChannelDisplayName(channelName));
    if (dispKey && channelEventsDataIndex.has(`disp:${dispKey}`)) {
        return channelEventsDataIndex.get(`disp:${dispKey}`);
    }
    return [];
}

function getEventsHtmlForCatalogChannel(channelOrName) {
    const isObj = channelOrName && typeof channelOrName === 'object';
    const channelName = isObj ? (channelOrName.name || '') : String(channelOrName || '');
    const streamId = isObj
        ? String(channelOrName.stream_id || extractDaddyLiveId(channelOrName.url) || '')
        : String(extractDaddyLiveId(channelName) || '');
    if (streamId && channelEventsIndex.has(`id:${streamId}`)) {
        return channelEventsIndex.get(`id:${streamId}`);
    }
    const dispKey = cleanStr(getChannelDisplayName(channelName));
    if (dispKey && channelEventsIndex.has(`disp:${dispKey}`)) {
        return channelEventsIndex.get(`disp:${dispKey}`);
    }
    return [];
}

function toggleChannelEvents(channelId) {
    const key = String(channelId);
    if (expandedChannelIds.has(key)) {
        expandedChannelIds.delete(key);
    } else {
        expandedChannelIds.add(key);
    }
    filterChannels();
}

function renderChannelAccordionDrawer(ch, displayName, playable, isDdl, url, escapedId, escapedName) {
    const records = [...getEventsRecordsForCatalogChannel(ch)].sort((a, b) => {
        if (a.dateIso !== b.dateIso) return a.dateIso.localeCompare(b.dateIso);
        return (a.ts || 0) - (b.ts || 0);
    });

    if (!records.length) {
        return `<div class="channel-accordion-drawer"><div class="empty-state" style="padding:10px;">Sin eventos para este canal.</div></div>`;
    }

    const groups = new Map();
    for (const rec of records) {
        const key = rec.dateIso || 'sin-fecha';
        if (!groups.has(key)) groups.set(key, []);
        groups.get(key).push(rec);
    }

    const actionBtnHtml = playable
        ? (isDdl
            ? `<a href="#reproductor" class="channel-action" onclick="event.preventDefault(); openDaddyLivePlayerById('${escapedId}')">▶ Ver</a>`
            : `<a href="#reproductor" class="channel-action" onclick="event.preventDefault(); openPlayerModal('${escapedName}', '${url}', '${url}')">▶ Ver</a>`)
        : '';

    const groupsHtml = Array.from(groups.entries()).map(([dateIso, items]) => {
        const rowsHtml = items.map(rec => {
            const dateLabel = escapeHtmlText(formatDateGroupLabel(rec.dateIso));
            const horaLabel = rec.hora === 'LIVE'
                ? '<span class="time-badge" style="background:#10b981;">LIVE</span>'
                : `<span class="time-badge">${escapeHtmlText(rec.hora || '--:--')}</span>`;
            const liveBadge = rec.isLive ? '<span class="live-badge">EN JUEGO</span>' : '';
            const favPin = rec.isFav ? '<span class="favorite-pin" title="Favorito">📌</span>' : '';
            const sportComp = [rec.sportTag, rec.compName ? `(${favPin}${rec.compName})` : ''].filter(Boolean).join(' ');
            const otherBadges = rec.secondaryChannels
                .filter(c => {
                    const mapped = resolveExplicitChannelEquivalence(c);
                    if (!mapped) return false;
                    return cleanStr(getChannelDisplayName(c)) !== cleanStr(displayName);
                })
                .slice(0, 4)
                .map(c => `<span class="tv-badge">${escapeHtmlText(getChannelDisplayName(c))}</span>`)
                .join('');
            const fctvHtml = rec.fctvLinks
                .map(l => `<a href="${escapeHtmlText(l.href)}" target="_blank" rel="noopener noreferrer" class="channel-action">${escapeHtmlText(l.label)}</a>`)
                .join('');

            return `
                <div class="channel-event-row ${rec.isLive ? 'is-live' : ''}">
                    <div class="channel-event-main">
                        <span class="date-badge ${rec.dateIso === TODAY_DATE_STR ? 'today' : ''}">${dateLabel}</span>
                        ${horaLabel}
                        ${liveBadge}
                        <span class="channel-event-sep">·</span>
                        <span class="sport-tag">${sportComp}</span>
                        <span class="channel-event-sep">·</span>
                        <span class="channel-event-title">${escapeHtmlText(rec.title)}</span>
                    </div>
                    <div class="channel-event-side">
                        ${otherBadges}
                        ${actionBtnHtml}
                    </div>
                </div>
            `;
        }).join('');

        return `
            <div class="channel-date-group">
                <div class="channel-date-divider">${escapeHtmlText(formatDateGroupLabel(dateIso))}</div>
                ${rowsHtml}
            </div>
        `;
    }).join('');

    return `
        <div class="channel-accordion-drawer">
            <div class="channel-accordion-meta">
                <span>Eventos en ${escapeHtmlText(displayName)}</span>
                <span>${records.length} ${records.length === 1 ? 'evento' : 'eventos'}</span>
            </div>
            ${groupsHtml}
        </div>
    `;
}

function renderChannelsGrid(channels) {
    const grid = document.getElementById('channelsGrid');
    if (!grid) return;

    grid.style.display = 'grid';
    grid.style.flexDirection = '';
    grid.style.gap = '';

    if (channels.length === 0) {
        grid.innerHTML = '<div class="empty-state">😴 No hay canales disponibles.</div>';
        return;
    }

    grid.innerHTML = channels.map(ch => {
        const isDdl = ch.source === 'daddylive';
        const url = isDdl ? safeDaddyLiveUrl(ch) : safePlayerUrl(ch);
        const playable = Boolean(url);
        const chId = String(ch.id || '');
        const isExpanded = expandedChannelIds.has(chId);
        const eventsCount = getEventsRecordsForCatalogChannel(ch).length;

        const displayName = getChannelDisplayName(ch.name);
        const escapedName = displayName.replace(/'/g, "\\'");
        const escapedId = chId.replace(/'/g, "\\'");
        const safeTitle = escapeHtmlText(displayName);

        const actionHtml = playable
            ? (isDdl
                ? `<a href="#reproductor" class="channel-action" onclick="event.preventDefault(); openDaddyLivePlayerById('${escapedId}')">▶ Ver</a>`
                : `<a href="#reproductor" class="channel-action" onclick="event.preventDefault(); openPlayerModal('${escapedName}', '${url}', '${url}')">▶ Ver</a>`)
            : '<span style="font-size:0.7rem; color:var(--text-muted)">No disponible</span>';

        const eventsToggleHtml = eventsCount > 0
            ? `<button type="button" class="letter-btn ${isExpanded ? 'active' : ''}" onclick="toggleChannelEvents('${escapedId}')" style="font-size:0.72rem;padding:3px 7px;">${isExpanded ? '▾' : '▸'} ${eventsCount}</button>`
            : '';

        const drawerHtml = isExpanded
            ? renderChannelAccordionDrawer(ch, displayName, playable, isDdl, url, escapedId, escapedName)
            : '';

        return `
            <div class="channel-card ${isExpanded ? 'is-expanded' : ''}">
                <div class="channel-card-head">
                    <div class="channel-info">
                        <div class="channel-name" title="${safeTitle}">${safeTitle}</div>
                    </div>
                    <div class="channel-actions">
                        ${eventsToggleHtml}
                        ${actionHtml}
                    </div>
                </div>
                ${drawerHtml}
            </div>
        `;
    }).join('');
}

function filterChannelsByLetter(mode) {
    currentLetterFilter = mode;
    document.querySelectorAll('#channels-controls .letter-btn[data-mode]').forEach(btn => {
        btn.classList.toggle('active', (btn.getAttribute('data-mode') || btn.textContent.trim()) === mode);
    });
    filterChannels();
}

function filterChannels() {
    const grid = document.getElementById('channelsGrid');
    if (grid) {
        grid.style.display = 'grid';
    }

    const query = (document.getElementById('channelSearch')?.value || '').toLowerCase();

    const filtered = allCatalogChannels.filter(ch => {
        const rawName = (ch.name || '').trim();
        const displayName = getChannelDisplayName(rawName);
        const lowerDisplay = displayName.toLowerCase();
        const lowerRaw = rawName.toLowerCase();

        const matchesQuery = lowerDisplay.includes(query) || lowerRaw.includes(query);

        let matchesLetter = true;
        if (currentLetterFilter === 'EVENTOS') {
            matchesLetter = getEventsHtmlForCatalogChannel(ch).length > 0;
        } else if (currentLetterFilter !== 'Todos') {
            const firstChar = displayName.charAt(0).toUpperCase();
            if (currentLetterFilter === '#') {
                matchesLetter = /^[^A-Z]/i.test(firstChar);
            } else {
                matchesLetter = (firstChar === currentLetterFilter);
            }
        }

        return matchesQuery && matchesLetter;
    });

    if (currentLetterFilter === 'EVENTOS') {
        const seenDisplay = new Map();
        for (const ch of filtered) {
            const dispKey = cleanStr(getChannelDisplayName(ch.name));
            const existing = seenDisplay.get(dispKey);
            const chEvents = getEventsHtmlForCatalogChannel(ch).length;
            const existingEvents = existing ? getEventsHtmlForCatalogChannel(existing).length : -1;
            if (!existing || chEvents > existingEvents) {
                seenDisplay.set(dispKey, ch);
            }
        }
        filtered.length = 0;
        filtered.push(...seenDisplay.values());
    }

    filtered.sort((a, b) => {
        const nameA = getChannelDisplayName(a.name);
        const nameB = getChannelDisplayName(b.name);
        return nameA.localeCompare(nameB, 'es', { sensitivity: 'accent', numeric: true });
    });

    renderChannelsGrid(filtered);
}

function closePlayerModal() {
    const dialog = document.getElementById('player-dialog');
    clearPlayerFallbackTimer();
    const notice = document.getElementById('player-fallback-notice');
    if (notice) notice.style.display = 'none';
    if (document.fullscreenElement && typeof document.exitFullscreen === 'function') {
        document.exitFullscreen().catch(() => {});
    }
    document.getElementById('player-content').innerHTML = '';
    dialog.close();
    syncFullscreenButtonLabel();
}

function highlightPreviousEvents() {
    const now = Date.now();
    const rows = Array.from(document.querySelectorAll('#futbolenlatvTable .stg-event-card[data-ts]'));

    rows.forEach(row => {
        const dateIso = row.getAttribute('data-date') || '';
        const timestamp = Number(row.getAttribute('data-ts'));
        if (isEventInPlay(dateIso, timestamp, now)) {
            row.classList.add('previous-event');
        } else {
            row.classList.remove('previous-event');
        }
    });
}

function scrollToTargetEvent(forceScroll = false) {
    if (!forceScroll && typeof hasPerformedInitialScroll !== 'undefined' && hasPerformedInitialScroll) return;
    const table = document.getElementById('futbolenlatvTable');
    if (!table) return;
    const visibleRows = Array.from(table.getElementsByClassName('stg-event-card')).filter(r => r.style.display !== 'none');
    if (visibleRows.length === 0) return;

    let targetRow = visibleRows.find(r => r.classList.contains('previous-event'));

    if (!targetRow) {
        const now = Date.now();
        targetRow = visibleRows.find(r => {
            const ts = Number(r.getAttribute('data-ts'));
            return Number.isFinite(ts) && ts > now;
        });
    }

    if (!targetRow) {
        targetRow = visibleRows[0];
    }

    if (targetRow) {
        updateStickyHeadingOffset();
        const panelHeight = document.getElementById('stickyPanel')?.getBoundingClientRect().height || 0;
        const rect = targetRow.getBoundingClientRect();
        const absoluteTop = rect.top + window.scrollY - panelHeight - 14;
        window.scrollTo({
            top: Math.max(0, absoluteTop),
            behavior: 'auto'
        });
        hasPerformedInitialScroll = true;
    }
}

window.addEventListener('load', async () => {
    setInterval(highlightPreviousEvents, 60000);
    if (!hasValidStoredSession()) {
        try { localStorage.removeItem(AUTH_STORAGE_KEY); } catch (_) {}
        showAuthPrompt();
        return;
    }
    hideAuthPrompt();
    await startAgendaApp(false);
});

window.addEventListener('resize', () => { updateStickyHeadingOffset(); });

if ('ResizeObserver' in window) {
    const stickyPanel = document.getElementById('stickyPanel');
    if (stickyPanel) {
        const stickyObserver = new ResizeObserver(updateStickyHeadingOffset);
        stickyObserver.observe(stickyPanel);
    }
}

function syncCompetitionDropdown(cards) {
    const selectEl = document.getElementById('agendaCompetitionFilter');
    if (!selectEl) return;

    const currentSelected = selectEl.value;
    const compMap = new Map();

    for (const tr of cards) {
        const rawComp = extractCardCompetitionName(tr);
        const normKey = cleanStr(rawComp);
        if (rawComp && normKey && !compMap.has(normKey)) {
            compMap.set(normKey, rawComp);
        }
    }

    const sortedComps = Array.from(compMap.entries()).sort((a, b) =>
        a[1].localeCompare(b[1], 'es', { sensitivity: 'base', numeric: true })
    );

    const optionsHtml = ['<option value="">Todas las competiciones</option>'];
    for (const [normKey, displayLabel] of sortedComps) {
        const escapedVal = normKey.replace(/"/g, '&quot;');
        const escapedLbl = displayLabel.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
        optionsHtml.push(`<option value="${escapedVal}">${escapedLbl}</option>`);
    }

    selectEl.innerHTML = optionsHtml.join('');
    if (currentSelected && compMap.has(currentSelected)) {
        selectEl.value = currentSelected;
    } else {
        selectEl.value = '';
    }
}

function applyFilters() {
    if (currentActiveView === 'futbolenlatv') {
        const checkedSports = new Set();
        document.querySelectorAll('.comp-chk:checked').forEach(chk => { checkedSports.add(cleanStr(chk.value)); });

        const rawSearchQuery = document.getElementById('agendaSearch')?.value || '';

        const table = document.getElementById('futbolenlatvTable');
        if (!table) return;
        const trs = Array.from(table.getElementsByClassName('stg-event-card')).filter(tr => tr.id !== 'dynamicEmptyState');

        const baseMatchingCards = [];
        for (const tr of trs) {
            const rowSlot = cleanStr(tr.getAttribute('data-slot'));
            const isFiltered = tr.getAttribute('data-filtered') === 'true';
            const sport = cleanStr(tr.getAttribute('data-sport'));
            const rowDate = tr.getAttribute('data-date');

            let matchesFilter = false;
            const matchesSport = checkedSports.has('todos') || checkedSports.has(sport);
            const matchesSearch = matchesTimeOrTextSearch(tr, rawSearchQuery);

            if (currentFilter === 'favoritos') {
                matchesFilter = isFiltered;
            } else if (currentFilter === 'proximamente') {
                matchesFilter = (rowDate > TODAY_DATE_STR);
            } else {
                const isToday = (rowDate === TODAY_DATE_STR);
                matchesFilter = isToday && (rowSlot === currentFilter);
            }

            if (matchesFilter && matchesSport && matchesSearch) {
                baseMatchingCards.push(tr);
            }
        }

        syncCompetitionDropdown(baseMatchingCards);
        const activeCompFilter = cleanStr(document.getElementById('agendaCompetitionFilter')?.value || '');

        let visibleCount = 0;
        const baseSet = new Set(baseMatchingCards);
        for (const tr of trs) {
            if (!baseSet.has(tr)) {
                tr.style.display = 'none';
                continue;
            }
            const cardCompKey = cleanStr(extractCardCompetitionName(tr));
            if (activeCompFilter && cardCompKey !== activeCompFilter) {
                tr.style.display = 'none';
            } else {
                tr.style.display = '';
                visibleCount++;
            }
        }

        updateStatsForActiveView();

        let emptyRow = table.querySelector('#dynamicEmptyState');
        if (visibleCount === 0) {
            if (!emptyRow) {
                emptyRow = document.createElement('div');
                emptyRow.id = 'dynamicEmptyState';
                emptyRow.className = 'empty-state';
                emptyRow.textContent = '😴 No hay eventos que coincidan con la selección.';
                table.appendChild(emptyRow);
            } else { emptyRow.style.display = ''; }
        } else {
            if (emptyRow) emptyRow.style.display = 'none';
            scrollToTargetEvent(false);
        }
    }
}

// Patch directo para M+ LALIGA (ID 84) - excluyendo ID 276 (LaLigaTV UK)
(function patchMplusLaLiga84() {
  const TARGET_ID = '84';
  const BLOCKED_ID = '276';
  const origRebuild = window.rebuildChannelEventsIndex;
  if (typeof origRebuild === 'function') {
    window.rebuildChannelEventsIndex = function patchedRebuild() {
      origRebuild.apply(this, arguments);
      const cards = Array.from(document.querySelectorAll('#futbolenlatvTable .stg-event-card'))
        .filter(c => c.id !== 'dynamicEmptyState');
      for (const card of cards) {
        const chText = Array.from(card.querySelectorAll('.stg-channels-row .tv-badge, .stg-channels-row .stg-cdn-channel'))
          .map(el => (el.getAttribute('data-ch-name') || el.textContent || '').toLowerCase())
          .join(' ');
        if (/\bm[+.]\s*laliga\b/.test(chText) && !chText.includes('276')) {
          const clone = card.cloneNode(true);
          clone.removeAttribute('id');
          clone.style.display = '';
          const rec = extractEventRecordFromCard(card);
          const sig = `${rec.dateIso}|${rec.hora}|${cleanStr(rec.compName)}|${cleanStr(rec.title)}`;
          for (const key of [`id:${TARGET_ID}`, 'disp:m+ laliga']) {
            if (!channelEventsIndex.has(key)) channelEventsIndex.set(key, []);
            if (!channelEventsIndex.get(key).includes(clone.outerHTML)) {
              channelEventsIndex.get(key).push(clone.outerHTML);
            }
            if (!channelEventsDataIndex.has(key)) channelEventsDataIndex.set(key, []);
            if (!channelEventsDataIndex.get(key).some(item => item._sig === sig)) {
              channelEventsDataIndex.get(key).push({ ...rec, _sig: sig });
            }
          }
        }
      }
    };
  }
})();
