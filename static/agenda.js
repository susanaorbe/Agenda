<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Agenda Deportiva</title>
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap" rel="stylesheet">
    <style>
{AGENDA_CSS}
    </style>
</head>
<body>
<div class="app-shell" id="appShell">
<div class="container">
    <div class="sticky-panel" id="stickyPanel">
    <header>
        <div><h1><a href="https://{DADDYLIVE_ACTIVE_DOMAIN}/" target="_blank" rel="noopener noreferrer" class="icon-link" title="Abrir DaddyLive HD">⚡</a> Agenda Deportiva</h1></div>
        <div class="header-controls">
            <button class="nav-tab-btn active" id="btn-view-futbolenlatv" onclick="switchView('futbolenlatv')">EVENTOS</button>
            <button class="nav-tab-btn" id="btn-view-channels" onclick="switchView('channels')">CANALES</button>
            <button class="btn-update" onclick="location.reload()">🔄 Actualizar</button>
        </div>
        <div class="last-update">
            <span>Hora actual: <strong id="liveClock">--:--:--</strong></span>
            <span>Última actualización: <strong>{FECHA_ACT}</strong></span>
        </div>
    </header>

    <div id="futbolenlatv-controls">
        <div class="stats-grid">
            <div class="stat-card active-card" id="card-favoritos" onclick="setFilter('favoritos')">
                <div><div class="lbl">Favoritos</div><div class="val" style="color:#a78bfa">0</div></div><div style="font-size:1.1rem">📌</div>
            </div>
            <div class="stat-card" id="card-madrugada" onclick="setFilter('madrugada')">
                <div><div class="lbl">00:00 - 06:59</div><div class="val" style="color:#60a5fa">0</div></div><div style="font-size:1.1rem">💤</div>
            </div>
            <div class="stat-card" id="card-manana" onclick="setFilter('manana')">
                <div><div class="lbl">07:00 - 12:59</div><div class="val" style="color:#fbbf24">0</div></div><div style="font-size:1.1rem">☀️</div>
            </div>
            <div class="stat-card" id="card-tarde" onclick="setFilter('tarde')">
                <div><div class="lbl">13:00 - 20:29</div><div class="val" style="color:#f97316">0</div></div><div style="font-size:1.1rem">🌇</div>
            </div>
            <div class="stat-card" id="card-noche" onclick="setFilter('noche')">
                <div><div class="lbl">20:30 - 23:59</div><div class="val" style="color:#a78bfa">0</div></div><div style="font-size:1.1rem">🌙</div>
            </div>
            <div class="stat-card" id="card-proximamente" onclick="setFilter('proximamente')">
                <div><div class="lbl">Próximamente</div><div class="val">0</div></div><div style="font-size:1.1rem">📅</div>
            </div>
        </div>

        <div class="comp-filter-panel">
            <div class="comp-filter-header">
                <div style="display: flex; gap: 15px; align-items: center; flex-wrap: wrap;">
                    <span>⚙️ Deportes</span>
                    <div class="comp-checkboxes" style="display: flex; gap: 12px; align-items: center; flex-wrap: wrap;">
                        <label><input type="checkbox" class="comp-chk" id="chk-futbol" value="futbol" checked onchange="handleSportChange('futbol')"> ⚽ FÚTBOL</label>
                        <label><input type="checkbox" class="comp-chk" id="chk-baloncesto" value="baloncesto" checked onchange="handleSportChange('baloncesto')"> 🏀 BALONCESTO</label>
                        <label><input type="checkbox" class="comp-chk" id="chk-tenis" value="tenis" checked onchange="handleSportChange('tenis')"> 🎾 TENIS</label>
                        <label><input type="checkbox" class="comp-chk" id="chk-motor" value="motor" checked onchange="handleSportChange('motor')"> 🏆 MOTOR</label>
                        <label><input type="checkbox" class="comp-chk" id="chk-todos" value="todos" checked onchange="handleSportChange('todos')"> TODOS</label>
                    </div>
                </div>
            </div>
        </div>

        <div class="search-wrapper" style="display: flex; gap: 8px; align-items: center; margin-bottom: 12px;">
            <div style="position: relative; flex: 1; min-width: 0;">
                <input type="text" id="agendaSearch" placeholder="Buscar por hora, evento o canal..." oninput="toggleClearBtn('agendaSearch', 'clearAgendaSearch'); applyFilters()" style="width: 100%; padding: 10px 36px 10px 14px; background: var(--card-bg); border: 1px solid var(--border-color); border-radius: 8px; color: var(--text-main); font-size: 0.9rem;">
                <button type="button" id="clearAgendaSearch" onclick="clearSearchInput('agendaSearch', 'clearAgendaSearch', applyFilters)" title="Borrar búsqueda" style="display: none; position: absolute; right: 10px; top: 50%; transform: translateY(-50%); background: none; border: none; color: var(--text-muted); font-size: 1rem; font-weight: 700; cursor: pointer; padding: 2px 6px; line-height: 1;">✕</button>
            </div>
            <select id="agendaCompetitionFilter" onchange="applyFilters()" aria-label="Filtrar por competición" style="padding: 10px 12px; background: var(--card-bg); border: 1px solid var(--border-color); border-radius: 8px; color: var(--text-main); font-size: 0.9rem; max-width: 280px; cursor: pointer;">
                <option value="">Todas las competiciones</option>
            </select>
        </div>
    </div>

    <div id="channels-controls" style="display: none; margin-bottom: 10px;">
        <div class="search-wrapper" style="position: relative; margin-bottom: 8px;">
            <input type="text" id="channelSearch" placeholder="Buscar canal..." oninput="toggleClearBtn('channelSearch', 'clearChannelSearch'); filterChannels()" style="width: 100%; padding: 10px 36px 10px 14px; background: var(--card-bg); border: 1px solid var(--border-color); border-radius: 8px; color: var(--text-main); font-size: 0.9rem;">
            <button type="button" id="clearChannelSearch" onclick="clearSearchInput('channelSearch', 'clearChannelSearch', filterChannels)" title="Borrar búsqueda" style="display: none; position: absolute; right: 10px; top: 50%; transform: translateY(-50%); background: none; border: none; color: var(--text-muted); font-size: 1rem; font-weight: 700; cursor: pointer; padding: 2px 6px; line-height: 1;">✕</button>
        </div>
        <div style="display: flex; flex-wrap: wrap; gap: 4px; justify-content: center;">
            <a href="https://sport-tv-guide.live/es/live/my-leagues" onclick="openGuideLink(event)" class="letter-btn" style="text-decoration: none;">Guía</a>
            <button class="letter-btn active" data-mode="FAVORITOS" onclick="filterChannelsByLetter('FAVORITOS')">⭐ Favoritos</button>
            <button class="letter-btn" data-mode="Todos" onclick="filterChannelsByLetter('Todos')">Todos</button>
            <button class="letter-btn" data-mode="#" onclick="filterChannelsByLetter('#')">#</button>
            <button class="letter-btn" data-mode="A" onclick="filterChannelsByLetter('A')">A</button>
            <button class="letter-btn" data-mode="B" onclick="filterChannelsByLetter('B')">B</button>
            <button class="letter-btn" data-mode="C" onclick="filterChannelsByLetter('C')">C</button>
            <button class="letter-btn" data-mode="D" onclick="filterChannelsByLetter('D')">D</button>
            <button class="letter-btn" data-mode="E" onclick="filterChannelsByLetter('E')">E</button>
            <button class="letter-btn" data-mode="F" onclick="filterChannelsByLetter('F')">F</button>
            <button class="letter-btn" data-mode="G" onclick="filterChannelsByLetter('G')">G</button>
            <button class="letter-btn" data-mode="H" onclick="filterChannelsByLetter('H')">H</button>
            <button class="letter-btn" data-mode="I" onclick="filterChannelsByLetter('I')">I</button>
            <button class="letter-btn" data-mode="J" onclick="filterChannelsByLetter('J')">J</button>
            <button class="letter-btn" data-mode="K" onclick="filterChannelsByLetter('K')">K</button>
            <button class="letter-btn" data-mode="L" onclick="filterChannelsByLetter('L')">L</button>
            <button class="letter-btn" data-mode="M" onclick="filterChannelsByLetter('M')">M</button>
            <button class="letter-btn" data-mode="N" onclick="filterChannelsByLetter('N')">N</button>
            <button class="letter-btn" data-mode="O" onclick="filterChannelsByLetter('O')">O</button>
            <button class="letter-btn" data-mode="P" onclick="filterChannelsByLetter('P')">P</button>
            <button class="letter-btn" data-mode="Q" onclick="filterChannelsByLetter('Q')">Q</button>
            <button class="letter-btn" data-mode="R" onclick="filterChannelsByLetter('R')">R</button>
            <button class="letter-btn" data-mode="S" onclick="filterChannelsByLetter('S')">S</button>
            <button class="letter-btn" data-mode="T" onclick="filterChannelsByLetter('T')">T</button>
            <button class="letter-btn" data-mode="U" onclick="filterChannelsByLetter('U')">U</button>
            <button class="letter-btn" data-mode="V" onclick="filterChannelsByLetter('V')">V</button>
            <button class="letter-btn" data-mode="W" onclick="filterChannelsByLetter('W')">W</button>
            <button class="letter-btn" data-mode="X" onclick="filterChannelsByLetter('X')">X</button>
            <button class="letter-btn" data-mode="Y" onclick="filterChannelsByLetter('Y')">Y</button>
            <button class="letter-btn" data-mode="Z" onclick="filterChannelsByLetter('Z')">Z</button>
        </div>
        <div id="okru-buttons-bar" style="display: flex; flex-wrap: wrap; gap: 6px; justify-content: center; margin-top: 8px;">
            <button type="button" class="letter-btn" onclick="openOkRuModal('Los problemas crecen', 'https://ok.ru/video/c8967461')">▶ Los problemas crecen</button>
            <button type="button" class="letter-btn" onclick="openOkRuModal('4x12 - La Mamá del Año', 'https://ok.ru/videoembed/4195682486821?nochat=1')">▶ 4x12 - La Mamá del Año</button>
            <button type="button" class="letter-btn" onclick="openOkRuModal('Semper Fidelis', 'https://ok.ru/videoembed/4195682683429?nochat=1')">▶ 4x13 - Semper Fidelis</button>
            <button type="button" class="letter-btn" onclick="openOkRuModal('Pies de Barro', 'https://ok.ru/videoembed/4195682945573?nochat=1')">▶ 4x14 - Pies de Barro</button>
            <button type="button" class="letter-btn" onclick="openOkRuModal('Aniversario Infernal', 'https://ok.ru/videoembed/4195683142181?nochat=1')">▶ 4x15 - Aniversario Infernal</button>
            <button type="button" class="letter-btn" onclick="openOkRuModal('Un Hijo con Suerte', 'https://ok.ru/videoembed/4195683207717?nochat=1')">▶ 4x16- Un Hijo con Suerte</button>
            <button type="button" class="letter-btn" onclick="openOkRuModal('A Doble Banda', 'https://ok.ru/videoembed/4195683404325?nochat=1')">▶ 4x17 - A Doble Banda</button>
            <button type="button" class="letter-btn" onclick="openOkRuModal('El Entrevistador', 'https://ok.ru/videoembed/4195683666469?nochat=1')">▶ 4x18 - El Entrevistador</button>
            <button type="button" class="letter-btn" onclick="openOkRuModal('Programa noventa, quién lo iba a decir', 'https://ok.ru/videoembed/4195683994149?nochat=1')">▶ 4x19 - Programa noventa, quién lo iba a decir</button>
            <button type="button" class="letter-btn" onclick="openOkRuModal('Segunda Oportunidad', 'https://ok.ru/videoembed/4195684125221?nochat=1')">▶ 4x20- Segunda Oportunidad</button>
            <button type="button" class="letter-btn" onclick="openOkRuModal('Vacaciones en el Mar1', 'https://ok.ru/videoembed/4195689695781?nochat=1')">▶ 4x21 - Vacaciones en el Mar1</button>
            <button type="button" class="letter-btn" onclick="openOkRuModal('Vacaciones en el Mar2', 'https://ok.ru/videoembed/4195689761317?nochat=1')">▶ 4x22 - Vacaciones en el Mar2</button>
        </div>
    </div>
    </div>

    <div class="table-card" id="futbolenlatv-view-container">
        <div class="events-stack" id="futbolenlatvTable">
            {FUTBOLENLATV_ROWS_HTML}
        </div>
    </div>

    <div class="table-card" id="channels-view-container" style="display: none;">
        <div id="channelsGrid" class="channels-grid">
            <div class="empty-state">Cargando canales...</div>
        </div>
    </div>
</div>

<dialog id="player-dialog">
    <div class="player-head">
        <strong id="player-title" style="color: #38bdf8; font-size: 0.95rem;">Reproductor</strong>
        <div style="display: flex; align-items: center; gap: 8px;">
            <button type="button" id="player-fullscreen-btn" onclick="togglePlayerFullscreen()" title="Pantalla completa" style="background: rgba(56,189,248,0.14); border: 1px solid rgba(56,189,248,0.35); color: #38bdf8; border-radius: 6px; padding: 4px 10px; font-size: 0.82rem; font-weight: 600; cursor: pointer;">⛶ Pantalla completa</button>
            <button type="button" onclick="closePlayerModal()" aria-label="Cerrar reproductor" style="background: none; border: none; color: var(--text-muted); font-size: 1.2rem; cursor: pointer;">✕</button>
        </div>
    </div>
    <div class="player-body" id="player-content"></div>
</dialog>
</div>

<div id="auth-overlay" class="auth-overlay" style="display: none;" role="dialog" aria-modal="true" aria-labelledby="auth-title">
    <form id="auth-form" class="auth-modal" onsubmit="handleAuthSubmit(event)">
        <h2 id="auth-title">Acceso restringido</h2>
        <p class="auth-subtitle">Introduce tu usuario y contraseña para ver la agenda.</p>
        <label class="auth-label" for="auth-user">Usuario</label>
        <input type="text" id="auth-user" class="auth-input" autocomplete="username" required>
        <label class="auth-label" for="auth-pass">Contraseña</label>
        <input type="password" id="auth-pass" class="auth-input" autocomplete="current-password" required>
        <div id="auth-error" class="auth-error" style="display: none;"></div>
        <button type="submit" id="auth-submit-btn" class="auth-submit">Entrar</button>
    </form>
</div>

<script>
const EMBEDDED_DADDYLIVE_CHANNELS = {EMBEDDED_DADDYLIVE_CHANNELS_JSON};
{AGENDA_JS}
</script>
</body>
</html>