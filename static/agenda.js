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
let currentLetterFilter = 'FAVORITOS';
let allCatalogChannels = [];
let catalogChannelMap = new Map();
let hasPerformedInitialScroll = false;
let fixedFavoritesCount = null;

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

function getFavoriteChannels() {
    try {
        const stored = localStorage.getItem('favorite_channels');
        return stored ? JSON.parse(stored) : [];
    } catch {
        return [];
    }
}

function toggleChannelFavorite(channelName) {
    let favs = getFavoriteChannels();
    const idx = favs.indexOf(channelName);
    if (idx > -1) favs.splice(idx, 1);
    else favs.push(channelName);
    try { localStorage.setItem('favorite_channels', JSON.stringify(favs)); } catch (_) {}
    filterChannels();
}

function updateStickyHeadingOffset() {
    const panel = document.getElementById('stickyPanel');
    if (!panel) return;
    document.documentElement.style.setProperty('--sticky-panel-height', panel.getBoundingClientRect().height + 'px');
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
            sources: Array.isArray(ch.sources) ? ch.sources : [],
            image: ch.logo || ch.image || '',
            source: 'daddylive',
            badge: 'DDL'
        })).filter(ch => ch.name)
        : [];

    allCatalogChannels = [...ddlList];
    allCatalogChannels.sort((a, b) => (a.name || '').trim().localeCompare((b.name || '').trim(), 'es', { sensitivity: 'accent', numeric: true }));
    rebuildCatalogIndex();
    filterChannels();
    linkAgendaChannelsToCdn();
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

function isAllowedDaddyLiveStreamUrl(rawUrl) {
    try {
        const u = new URL(String(rawUrl || '').trim());
        if (u.protocol !== 'https:' && u.protocol !== 'http:') return false;
        const host = u.hostname.toLowerCase();
        const activeHost = String(DADDYLIVE_ACTIVE_DOMAIN || '').toLowerCase().replace(/^www\./, '');
        const allowedHost = DADDYLIVE_ALLOWED_HOSTS.has(host)
            || host.endsWith('.dlstreams.pk')
            || (activeHost && (host === activeHost || host === `www.${activeHost}`));
        if (!allowedHost) return false;
        return !/\/watch\.php$/i.test(u.pathname);
    } catch (_) {
        return false;
    }
}

function buildDaddyLiveOptions(ch) {
    const options = [];
    const seen = new Set();

    const addOpt = (label, url) => {
        const cleanUrl = String(url || '').trim();
        if (!cleanUrl || seen.has(cleanUrl) || !isAllowedDaddyLiveStreamUrl(cleanUrl)) return;
        seen.add(cleanUrl);
        options.push({ label: label || `Opción ${options.length + 1}`, url: cleanUrl });
    };

    if (Array.isArray(ch?.sources)) {
        ch.sources.forEach((src, idx) => {
            if (typeof src === 'string') addOpt(`Opción ${idx + 1}`, src);
            else if (src && src.url) addOpt(src.label || `Opción ${idx + 1}`, src.url);
        });
    }

    const rawUrl = String(ch?.url || ch?.player_url || '').trim();
    let origin = 'https://dlstreams.pk';
    try {
        if (rawUrl) {
            const u = new URL(rawUrl);
            origin = `${u.protocol}//${u.host}`;
        }
    } catch (_) {}

    addOpt('Principal', rawUrl);

    const streamId = ch?.stream_id || extractDaddyLiveId(rawUrl) || extractDaddyLiveId(ch?.id);
    if (streamId) {
        addOpt('Stream', `${origin}/stream/stream-${streamId}.php`);
        addOpt('Cast', `${origin}/cast/stream-${streamId}.php`);
    }
    return options;
}

function safeDaddyLiveUrl(ch) {
    return buildDaddyLiveOptions(ch)[0]?.url || null;
}

function safePlayerUrl(ch) {
    if (!ch) return null;
    const raw = String(ch.player_url || ch.url || '').trim();
    if (!raw) return null;
    try {
        const u = new URL(raw);
        if (u.protocol !== 'https:' || !['cdnlivetv.tv', 'www.cdnlivetv.tv'].includes(u.hostname)) return null;
        return u.href;
    } catch (_) {
        return null;
    }
}

function renderPlayerSourceBar(options, activeIndex = 0) {
    if (!Array.isArray(options) || options.length <= 1) return '';
    const buttons = options.map((opt, idx) => {
        const active = idx === activeIndex;
        const safeLabel = String(opt.label || `Opción ${idx + 1}`)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
        return `<button type="button" data-player-opt="${idx}" style="padding:4px 10px;border-radius:6px;font-size:0.78rem;font-weight:700;cursor:pointer;border:1px solid ${active ? '#38bdf8' : 'var(--border-color)'};background:${active ? 'rgba(56,189,248,0.2)' : 'var(--card-bg)'};color:${active ? '#e0f2fe' : 'var(--text-main)'};">${safeLabel}</button>`;
    }).join('');
    return `<div id="player-sources-bar" style="display:flex;flex-wrap:wrap;gap:6px;padding:8px 12px;background:rgba(15,23,42,0.92);border-bottom:1px solid var(--border-color);align-items:center;">${buttons}</div>`;
}

function openPlayerModal(name, url, options = null) {
    const titleEl = document.getElementById('player-title');
    const contentEl = document.getElementById('player-content');
    const dialog = document.getElementById('player-dialog');
    if (!titleEl || !contentEl || !dialog) return;
    titleEl.textContent = `Reproduciendo: ${name}`;

    const normalizedOpts = Array.isArray(options) && options.length > 0
        ? options.filter(o => o && o.url)
        : (() => {
            const validUrl = safePlayerUrl({ url });
            return validUrl ? [{ label: 'Principal', url: validUrl }] : [];
        })();

    if (normalizedOpts.length === 0) {
        contentEl.innerHTML = `<div style="display:flex;height:100%;align-items:center;justify-content:center;padding:20px;text-align:center;color:#94a3b8;">No hay URL válida para <strong>${name}</strong>.</div>`;
    } else {
        const loadOption = (idx) => {
            const chosen = normalizedOpts[idx] || normalizedOpts[0];
            const barHtml = renderPlayerSourceBar(normalizedOpts, idx);
            const iframeStyle = barHtml
                ? 'width:100%; height:calc(100% - 41px); border:none; display:block;'
                : 'width:100%; height:100%; border:none; display:block;';
            contentEl.innerHTML = `${barHtml}<iframe src="${chosen.url}" style="${iframeStyle}" frameborder="0" allow="autoplay; encrypted-media; fullscreen" allowfullscreen referrerpolicy="no-referrer-when-downgrade"></iframe>`;
            contentEl.querySelectorAll('[data-player-opt]').forEach(btn => {
                btn.addEventListener('click', () => loadOption(Number(btn.getAttribute('data-player-opt'))));
            });
        };
        loadOption(0);
    }

    if (!dialog.open) dialog.showModal();
}

function openDaddyLivePlayerById(channelId) {
    const ch = catalogChannelMap.get(String(channelId));
    if (!ch) return openPlayerModal('Canal DaddyLive', '');
    const options = buildDaddyLiveOptions(ch);
    openPlayerModal(ch.name || 'Canal DaddyLive', options[0]?.url || '', options);
}

function closePlayerModal() {
    const dialog = document.getElementById('player-dialog');
    if (document.fullscreenElement && typeof document.exitFullscreen === 'function') {
        document.exitFullscreen().catch(() => {});
    }
    document.getElementById('player-content').innerHTML = '';
    dialog.close();
}

function togglePlayerFullscreen() {
    const dialog = document.getElementById('player-dialog');
    const target = document.getElementById('player-content') || dialog;
    if (!target) return;
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    else if (target.requestFullscreen) target.requestFullscreen().catch(() => {});
}

function switchView(viewName) {
    currentActiveView = viewName;
    document.getElementById('btn-view-futbolenlatv')?.classList.toggle('active', viewName === 'futbolenlatv');
    document.getElementById('btn-view-channels')?.classList.toggle('active', viewName === 'channels');
    document.getElementById('futbolenlatv-view-container').style.display = viewName === 'futbolenlatv' ? 'block' : 'none';
    document.getElementById('channels-view-container').style.display = viewName === 'channels' ? 'block' : 'none';
    document.getElementById('futbolenlatv-controls').style.display = viewName === 'futbolenlatv' ? 'block' : 'none';
    document.getElementById('channels-controls').style.display = viewName === 'channels' ? 'block' : 'none';
    if (viewName === 'channels') filterChannels();
    updateStickyHeadingOffset();
}

function filterChannelsByLetter(mode) {
    currentLetterFilter = mode;
    document.querySelectorAll('#channels-controls .letter-btn[data-mode]').forEach(btn => {
        btn.classList.toggle('active', (btn.getAttribute('data-mode') || '') === mode);
    });
    filterChannels();
}

function filterChannels() {
    const grid = document.getElementById('channelsGrid');
    if (!grid) return;
    const query = (document.getElementById('channelSearch')?.value || '').toLowerCase();
    const favs = getFavoriteChannels();

    const filtered = allCatalogChannels.filter(ch => {
        const name = (ch.name || '').trim();
        if (!name.toLowerCase().includes(query)) return false;
        if (currentLetterFilter === 'FAVORITOS') return favs.includes(name);
        if (currentLetterFilter === 'Todos') return true;
        const firstChar = name.charAt(0).toUpperCase();
        return currentLetterFilter === '#' ? /^[^A-Z]/i.test(firstChar) : firstChar === currentLetterFilter;
    });

    grid.innerHTML = filtered.length === 0
        ? '<div class="empty-state">😴 No hay canales disponibles.</div>'
        : filtered.map(ch => {
            const isDdl = ch.source === 'daddylive';
            const url = isDdl ? safeDaddyLiveUrl(ch) : safePlayerUrl(ch);
            const isFav = favs.includes(ch.name);
            const escapedName = ch.name.replace(/'/g, "\\'");
            const escapedId = String(ch.id || '').replace(/'/g, "\\'");
            const badgeHtml = isDdl
                ? '<span style="font-size:0.65rem;font-weight:700;color:#fbbf24;background:rgba(251,191,36,0.12);border:1px solid rgba(251,191,36,0.35);padding:1px 5px;border-radius:4px;margin-left:6px;">DDL</span>'
                : '';
            const actionHtml = url
                ? (isDdl
                    ? `<a href="#reproductor" class="channel-action" onclick="event.preventDefault(); openDaddyLivePlayerById('${escapedId}')">▶ Ver</a>`
                    : `<a href="#reproductor" class="channel-action" onclick="event.preventDefault(); openPlayerModal('${escapedName}', '${url}')">▶ Ver</a>`)
                : '<span style="font-size:0.7rem; color:var(--text-muted)">No disponible</span>';
            return `<div class="channel-card"><div class="channel-info"><div class="channel-name" title="${ch.name}">${ch.name}${badgeHtml}</div></div><div class="channel-actions"><button class="channel-fav-btn ${isFav ? 'is-fav' : ''}" onclick="toggleChannelFavorite('${escapedName}')">⭐</button>${actionHtml}</div></div>`;
        }).join('');
}

function linkAgendaChannelsToCdn() {}
function highlightPreviousEvents() {}
function setFilter(f) { currentFilter = cleanStr(f); }
function applyFilters() {}
function handleSportChange() {}
function scrollToTargetEvent() {}
function toggleClearBtn() {}
function clearSearchInput() {}
function openGuideLink(e) { if (e) e.preventDefault(); }

window.addEventListener('load', async () => {
    if (!hasValidStoredSession()) {
        showAuthPrompt();
        return;
    }
    hideAuthPrompt();
    await startAgendaApp(false);
});
