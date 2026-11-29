(function () {
  "use strict";

  const TWO_HOURS_MS = 2 * 60 * 60 * 1000;

  function parseJsonScript(id) {
    const el = document.getElementById(id);
    if (!el || !el.textContent) {
      return [];
    }
    try {
      const parsed = JSON.parse(el.textContent);
      return Array.isArray(parsed) ? parsed : [];
    } catch (_) {
      return [];
    }
  }

  function normalizeText(value) {
    return String(value || "")
      .toLowerCase()
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .replace(/[^a-z0-9\s:+-]/g, " ")
      .replace(/\s+/g, " ")
      .trim();
  }

  function getTimeSlotFromMinutes(totalMinutes) {
    if (totalMinutes <= 419) {
      return "madrugada";
    }
    if (totalMinutes <= 779) {
      return "manana";
    }
    if (totalMinutes <= 1229) {
      return "tarde";
    }
    return "noche";
  }

  function getCurrentTimeSlot(nowDate) {
    const minutes = nowDate.getHours() * 60 + nowDate.getMinutes();
    return getTimeSlotFromMinutes(minutes);
  }

  function getEventSlot(ev, todayIso) {
    const evDateIso = String(ev.date_iso || "");
    if (evDateIso && todayIso && evDateIso > todayIso) {
      return "proximamente";
    }
    const hora = String(ev.hora || "");
    const match = hora.match(/^(\d{1,2}):(\d{2})$/);
    if (!match) {
      return "noche";
    }
    const h = parseInt(match[1], 10);
    const m = parseInt(match[2], 10);
    return getTimeSlotFromMinutes(h * 60 + m);
  }

  function isEventLiveNow(ev, nowMs) {
    const ts = Number(ev.ts || 0);
    if (!ts) {
      return false;
    }
    return nowMs >= ts && nowMs - ts <= TWO_HOURS_MS;
  }

  function matchesSearch(ev, queryNorm) {
    if (!queryNorm) {
      return true;
    }
    const channelNames = Array.isArray(ev.tv_items)
      ? ev.tv_items.map((c) => (c && c.name ? c.name : "")).join(" ")
      : "";
    const haystack = normalizeText(
      [
        ev.deporte,
        ev.competicion,
        ev.evento,
        ev.hora,
        ev.fecha_label,
        channelNames,
      ].join(" ")
    );
    return haystack.includes(queryNorm);
  }

  function createEventCard(ev, nowMs) {
    const card = document.createElement("article");
    card.className = "event-card";

    const isLive = isEventLiveNow(ev, nowMs);
    const ts = Number(ev.ts || 0);
    const isUpcoming = !isLive && ts > nowMs;

    if (isLive) {
      card.classList.add("is-live");
      card.dataset.state = "live";
    } else if (isUpcoming) {
      card.dataset.state = "upcoming";
    } else {
      card.dataset.state = "past";
    }

    const header = document.createElement("div");
    header.className = "event-header";

    const timeBox = document.createElement("div");
    timeBox.className = "event-time-box";

    const dateSpan = document.createElement("span");
    dateSpan.className = "event-date";
    dateSpan.textContent = ev.fecha_label || "";

    const hourSpan = document.createElement("span");
    hourSpan.className = "event-hour";
    hourSpan.textContent = ev.hora || "";

    timeBox.appendChild(dateSpan);
    timeBox.appendChild(hourSpan);

    if (isLive) {
      const liveBadge = document.createElement("span");
      liveBadge.className = "live-badge";
      liveBadge.textContent = "EN JUEGO";
      timeBox.appendChild(liveBadge);
    }

    const metaBox = document.createElement("div");
    metaBox.className = "event-meta";

    const compSpan = document.createElement("span");
    compSpan.className = "event-comp";
    compSpan.textContent = `${ev.icono || "⚽"} ${ev.competicion || ev.deporte || ""}`.trim();

    const titleEl = document.createElement("h3");
    titleEl.className = "event-title";
    titleEl.textContent = ev.evento || "";

    metaBox.appendChild(compSpan);
    metaBox.appendChild(titleEl);

    header.appendChild(timeBox);
    header.appendChild(metaBox);
    card.appendChild(header);

    const channelsBox = document.createElement("div");
    channelsBox.className = "event-channels";

    const tvItems = Array.isArray(ev.tv_items) ? ev.tv_items : [];
    for (const item of tvItems) {
      if (!item || !item.name) {
        continue;
      }
      const link = document.createElement("a");
      link.className = "channel-pill";
      link.textContent = item.name;
      if (item.url) {
        link.href = item.url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
      }
      channelsBox.appendChild(link);
    }

    if (ev.fctv_url) {
      const fctvLink = document.createElement("a");
      fctvLink.className = "channel-pill fctv-pill";
      fctvLink.textContent = "FCTV33";
      fctvLink.href = ev.fctv_url;
      fctvLink.target = "_blank";
      fctvLink.rel = "noopener noreferrer";
      channelsBox.appendChild(fctvLink);
    }

    if (channelsBox.childNodes.length > 0) {
      card.appendChild(channelsBox);
    }

    return card;
  }

  function scrollToTargetEvent(container) {
    const target =
      container.querySelector('.event-card[data-state="live"]') ||
      container.querySelector('.event-card[data-state="upcoming"]');
    if (!target) {
      return;
    }

    const headerEl = document.querySelector(".app-header");
    const headerHeight = headerEl ? headerEl.getBoundingClientRect().height : 0;
    const targetTop = target.getBoundingClientRect().top + window.scrollY;
    const desiredScrollY = Math.max(0, Math.round(targetTop - headerHeight - 12));

    window.scrollTo({
      top: desiredScrollY,
      behavior: "auto",
    });
  }

  function renderCdnChannels(channelsData) {
    const container = document.getElementById("cdnChannelsContainer");
    if (!container || !Array.isArray(channelsData) || channelsData.length === 0) {
      return;
    }

    container.textContent = "";
    const list = document.createElement("div");
    list.className = "cdn-channels-grid";

    const maxItems = Math.min(channelsData.length, 60);
    for (let i = 0; i < maxItems; i++) {
      const ch = channelsData[i];
      if (!ch || typeof ch !== "object") {
        continue;
      }
      const name = String(ch.name || ch.channel_name || ch.title || "").trim();
      if (!name) {
        continue;
      }
      const badge = document.createElement("span");
      badge.className = "cdn-channel-item";
      badge.textContent = name;
      list.appendChild(badge);
    }

    if (list.childNodes.length > 0) {
      container.appendChild(list);
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    const agendaEvents = parseJsonScript("agenda-data");
    const stgEvents = parseJsonScript("stg-agenda-data");
    const channelsData = parseJsonScript("channels-data");

    const allEvents = [...agendaEvents, ...stgEvents];

    const bodyEl = document.body;
    const todayIso = (bodyEl && bodyEl.dataset.todayIso) || "";
    const initialSlotAttr = (bodyEl && bodyEl.dataset.initialSlot) || "";

    const tabButtons = Array.from(document.querySelectorAll(".tab-btn[data-tab]"));
    const eventsContainer = document.getElementById("eventsContainer");
    const statusBar = document.getElementById("statusBar");
    const searchInput = document.getElementById("searchInput");
    const clearSearchBtn = document.getElementById("clearSearchBtn");

    renderCdnChannels(channelsData);

    const nowDate = new Date();
    const validTabs = new Set([
      "favoritos",
      "madrugada",
      "manana",
      "tarde",
      "noche",
      "proximamente",
    ]);

    let activeTab = validTabs.has(initialSlotAttr)
      ? initialSlotAttr
      : getCurrentTimeSlot(nowDate);

    function updateTabUi() {
      for (const btn of tabButtons) {
        const isSelected = btn.dataset.tab === activeTab;
        btn.classList.toggle("is-active", isSelected);
        btn.setAttribute("aria-selected", isSelected ? "true" : "false");
      }
    }

    function renderEvents(shouldScroll) {
      if (!eventsContainer) {
        return;
      }

      const nowMs = Date.now();
      const queryNorm = normalizeText(searchInput ? searchInput.value : "");

      const filtered = allEvents.filter((ev) => {
        if (!ev) {
          return false;
        }
        if (activeTab === "favoritos") {
          const isFutbolEnLaTv = (ev.source || "futbolenlatv") === "futbolenlatv";
          if (!isFutbolEnLaTv || !ev.is_filtered) {
            return false;
          }
        } else {
          const slot = getEventSlot(ev, todayIso);
          if (slot !== activeTab) {
            return false;
          }
        }
        return matchesSearch(ev, queryNorm);
      });

      filtered.sort((a, b) => {
        const tsDiff = Number(a.ts || 0) - Number(b.ts || 0);
        if (tsDiff !== 0) {
          return tsDiff;
        }
        return String(a.evento || "").localeCompare(String(b.evento || ""), "es");
      });

      eventsContainer.textContent = "";

      if (statusBar) {
        const liveCount = filtered.filter((ev) => isEventLiveNow(ev, nowMs)).length;
        const baseLabel = `${filtered.length} ${filtered.length === 1 ? "evento" : "eventos"}`;
        statusBar.textContent =
          liveCount > 0 ? `${baseLabel} · ${liveCount} EN JUEGO` : baseLabel;
      }

      if (filtered.length === 0) {
        const emptyEl = document.createElement("p");
        emptyEl.className = "empty-state";
        emptyEl.textContent = "No hay eventos disponibles para este filtro.";
        eventsContainer.appendChild(emptyEl);
        return;
      }

      const fragment = document.createDocumentFragment();
      for (const ev of filtered) {
        fragment.appendChild(createEventCard(ev, nowMs));
      }
      eventsContainer.appendChild(fragment);

      if (shouldScroll) {
        requestAnimationFrame(function () {
          requestAnimationFrame(function () {
            scrollToTargetEvent(eventsContainer);
          });
        });
      }
    }

    for (const btn of tabButtons) {
      btn.addEventListener("click", function () {
        const nextTab = btn.dataset.tab;
        if (!validTabs.has(nextTab)) {
          return;
        }
        activeTab = nextTab;
        updateTabUi();
        renderEvents(true);
      });
    }

    if (searchInput) {
      searchInput.addEventListener("input", function () {
        renderEvents(false);
      });
    }

    if (clearSearchBtn && searchInput) {
      clearSearchBtn.addEventListener("click", function () {
        searchInput.value = "";
        renderEvents(false);
        searchInput.focus();
      });
    }

    updateTabUi();
    renderEvents(true);
  });
})();