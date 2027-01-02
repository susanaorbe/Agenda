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

function escapeHtml(str) {
    return String(str || '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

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
        const safeLabel = escapeHtml(compName || '');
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
  ['m. laliga', 'M+ LALIGA'],
  ['m+ laliga', 'M+ LALIGA'],
  ['movistar laliga', 'M+ LALIGA'],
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
    ['m+ laliga', 'M+ LALIGA'],
    ['m. laliga', 'M+ LALIGA'],
    ['movistar laliga', 'M+ LALIGA'],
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
    ['m+ baloncesto 5', 'M+ Baloncesto 5 ID: 27']
]);

const CHANNEL_DISPLAY_NAMES = new Map([
    ['m+ laliga', 'M+ LALIGA'],
    ['m. laliga', 'M+ LALIGA'],
    ['movistar laliga', 'M+ LALIGA'],
    ['movistar la liga', 'M+ LALIGA'],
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
    ['m+ baloncesto 5', 'M+ Baloncesto 5']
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
    { key: 'movistar laliga', name: 'M+ LALIGA', streamId: '84' },
    { key: 'dazn baloncesto', name: 'DAZN Baloncesto', streamId: '166' },
    { key: 'dazn baloncesto 2', name: 'DAZN Baloncesto 2', streamId: '167' },
    { key: 'dazn baloncesto 3', name: 'DAZN Baloncesto 3', streamId: '168' },
    { key: 'm+ baloncesto', name: 'M+ Baloncesto', streamId: '25' },
    { key: 'm+ baloncesto 2', name: 'M+ Baloncesto 2', streamId: '18' },
    { key: 'm+ baloncesto 3', name: 'M+ Baloncesto 3', streamId: '28' },
    { key: 'm+ baloncesto 4', name: 'M+ Baloncesto 4', streamId: '26' },
    { key: 'm+ baloncesto 5', name: 'M+ Baloncesto 5', streamId: '27' }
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

function getEventsForCatalogChannel(channelOrName) {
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
    const targetKey = normalizeCatalogLookupKey(channelName) || cleanStr(channelName);
    if (!targetKey) return [];
    return channelEventsIndex.get(targetKey) || channelEventsIndex.get(cleanStr(channelName)) || [];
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

function renderChannelEventsDrawer(channelDisplayName, eventsList) {
    if (!eventsList.length) {
        return '<div class="empty-state" style="padding:12px;">Sin eventos para este canal.</div>';
    }

    const sorted = [...eventsList].sort((a, b) => (a.ts || 0) - (b.ts || 0));
    const grouped = new Map();
    for (const ev of sorted) {
        const key = ev.dateIso || 'sin-fecha';
        if (!grouped.has(key)) {
            grouped.set(key, { label: ev.dateLabel || key, items: [] });
        }
        grouped.get(key).items.push(ev);
    }

    const sectionsHtml = Array.from(grouped.values()).map(group => {
        const rowsHtml = group.items.map(ev => {
            const liveClass = ev.isLive ? ' is-live' : '';
            const livePill = ev.isLive ? '<span class="ch-event-live">EN JUEGO</span>' : '';
            const otherChannels = (ev.channels || [])
                .filter(c => cleanStr(getChannelDisplayName(c)) !== cleanStr(channelDisplayName))
                .map(c => `<span class="ch-event-pill">${escapeHtml(getChannelDisplayName(c))}</span>`)
                .join('');

            return `
                <div class="ch-event-row${liveClass}">
                    <div class="ch-event-time">
                        <span class="ch-event-hour">${escapeHtml(ev.hora || '--:--')}</span>
                        ${livePill}
                    </div>
                    <div class="ch-event-main">
                        <span class="ch-event-sport">${escapeHtml(ev.sportTagText || '')}</span>
                        ${ev.compName ? `<span class="ch-event-comp">${escapeHtml(ev.compName)}</span>` : ''}
                        <span class="ch-event-title">${escapeHtml(ev.title || '')}</span>
                    </div>
                    ${otherChannels ? `<div class="ch-event-pills">${otherChannels}</div>` : ''}
                </div>
            `;
        }).join('');

        return `
            <div class="ch-events-group">
                <div class="ch-events-group-label">${escapeHtml(group.label)}</div>
                <div class="ch-events-rows">${rowsHtml}</div>
            </div>
        `;
    }).join('');

    return `
        <div class="channel-drawer">
            <div class="channel-drawer-head">
                <span>Eventos en <strong>${escapeHtml(channelDisplayName)}</strong></span>
                <span class="channel-drawer-count">${sorted.length} ${sorted.length === 1 ? 'evento' : 'eventos'}</span>
            </div>
            ${sectionsHtml}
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

    const htmlChunks = [];

    for (const ch of channels) {
        const isDdl = ch.source === 'daddylive';
        const url = isDdl ? safeDaddyLiveUrl(ch) : safePlayerUrl(ch);
        const playable = Boolean(url);
        const chId = String(ch.id || '');
        const isExpanded = expandedChannelIds.has(chId);
        const eventsList = getEventsForCatalogChannel(ch);
        const eventsCount = eventsList.length;

        const displayName = getChannelDisplayName(ch.name);
        const escapedNameJs = displayName.replace(/\\/g, '\\\\').replace(/'/g, "\\'");
        const escapedIdJs = chId.replace(/\\/g, '\\\\').replace(/'/g, "\\'");
        const safeDisplayName = escapeHtml(displayName);
        const safeUrl = escapeHtml(url || '');

        const actionHtml = playable
            ? (isDdl
                ? `<a href="#reproductor" class="channel-action" onclick="event.preventDefault(); openDaddyLivePlayerById('${escapedIdJs}')">▶ Ver</a>`
                : `<a href="#reproductor" class="channel-action" onclick="event.preventDefault(); openPlayerModal('${escapedNameJs}', '${safeUrl}', '${safeUrl}')">▶ Ver</a>`)
            : '<span style="font-size:0.7rem; color:var(--text-muted)">No disponible</span>';

        const eventsToggleHtml = eventsCount > 0
            ? `<button type="button" class="letter-btn ${isExpanded ? 'active' : ''}" onclick="toggleChannelEvents('${escapedIdJs}')" style="font-size:0.72rem;padding:3px 7px;">${isExpanded ? '▾' : '▸'} ${eventsCount}</button>`
            : '';

        htmlChunks.push(`
            <div class="channel-card${isExpanded ? ' is-expanded' : ''}">
                <div class="channel-info" style="width:100%;">
                    <div class="channel-name" title="${safeDisplayName}">${safeDisplayName}</div>
                </div>
                <div class="channel-actions" style="width:100%; justify-content:flex-start;">
                    ${eventsToggleHtml}
                    ${actionHtml}
                </div>
            </div>
        `);

        if (isExpanded) {
            htmlChunks.push(`
                <div class="channel-drawer-slot">
                    ${renderChannelEventsDrawer(displayName, eventsList)}
                </div>
            `);
        }
    }

    grid.innerHTML = htmlChunks.join('');
}
