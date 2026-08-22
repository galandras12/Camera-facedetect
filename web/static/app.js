/**
 * A webes felület logikája: fülek, állapotfrissítés, eseménylista, riasztás.
 *
 * Szándékosan sima JavaScript, build lépés nélkül: a fájl közvetlenül
 * szerkeszthető, és a rendszer telepítéséhez nem kell Node.js.
 */
"use strict";

const PAGE_SIZE = Number(document.body.dataset.eventsPageSize || 24);
const ALERT_MINUTES = Number(document.body.dataset.unknownAlertMinutes || 5);
const STATUS_INTERVAL_MS = 3000;
const EVENTS_REFRESH_MS = 15000;

const state = {
  view: "live",
  page: 1,
  pages: 0,
  total: 0,
  filters: { camera: "", type: "", from: "", to: "", person: "" },
  lastUnknownId: null,
  dismissedUnknownId: null,
  events: [],
};

/* ------------------------------------------------------------------ segédek */
const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => Array.from(document.querySelectorAll(selector));

async function getJson(url) {
  const response = await fetch(url, { cache: "no-store" });
  if (!response.ok) {
    throw new Error(`${response.status} ${response.statusText}`);
  }
  return response.json();
}

function setBadge(element, text, modifier, keepClasses = "") {
  element.textContent = text;
  element.className = `${keepClasses} status status--${modifier}`.trim();
}

function formatTime(isoString) {
  const moment = new Date(isoString);
  const today = new Date();
  const sameDay = moment.toDateString() === today.toDateString();
  const time = moment.toLocaleTimeString("hu-HU", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  if (sameDay) {
    return `ma ${time}`;
  }
  return `${moment.toLocaleDateString("hu-HU")} ${time}`;
}

function minutesSince(isoString) {
  return (Date.now() - new Date(isoString).getTime()) / 60000;
}

/* -------------------------------------------------------------------- fülek */
function showView(name) {
  state.view = name;
  $$(".tab").forEach((tab) => {
    const active = tab.dataset.view === name;
    tab.classList.toggle("tab--active", active);
    tab.setAttribute("aria-selected", String(active));
  });
  $$(".view").forEach((view) => {
    const active = view.id === `view-${name}`;
    view.classList.toggle("view--active", active);
    view.hidden = !active;
  });

  // Az MJPEG kapcsolatot elengedjük, amíg nem látszik: így a rejtett fül nem
  // eszi a sávszélességet és a szerver erőforrásait.
  $$(".tile__image").forEach((image) => {
    if (name === "live") {
      if (!image.getAttribute("src")) {
        image.src = image.dataset.stream;
      }
    } else {
      image.removeAttribute("src");
    }
  });

  if (name === "events") {
    loadEvents();
  }
}

/* --------------------------------------------------------- állapot / statok */
async function refreshStatus() {
  try {
    const data = await getJson("/health");
    const connected = data.cameras_connected;
    const total = data.cameras_total;
    setBadge(
      $("#summary"),
      `${connected}/${total} kamera él`,
      connected === total && total > 0 ? "online" : "offline"
    );
    $("#live-dot").classList.toggle("topbar__dot--live", connected > 0);

    for (const camera of data.cameras) {
      const tile = document.querySelector(`.tile[data-camera="${CSS.escape(camera.camera)}"]`);
      if (!tile) continue;

      const badge = tile.querySelector(".tile__status");
      if (camera.connected) {
        setBadge(badge, `élő – ${camera.fps} FPS`, "online", "tile__status");
      } else {
        setBadge(badge, camera.last_error || "csatlakozás…", "offline", "tile__status");
      }

      const detection = camera.detection || {};
      const objects = Object.entries(detection.objects || {}).map(
        ([label, count]) => (count > 1 ? `${label} ×${count}` : label)
      );
      tile.querySelector(".tile__objects").textContent = objects.join(", ");

      const faceInfo = detection.faces || {};
      const names = faceInfo.known || [];
      const unknown = faceInfo.unknown || 0;
      const labels = [...names];
      if (unknown > 0) {
        labels.push(unknown > 1 ? `${unknown} ismeretlen` : "ismeretlen");
      }
      const faces = tile.querySelector(".tile__faces");
      faces.textContent = labels.join(" · ");
      faces.className = names.length ? "tile__faces tile__faces--known" : "tile__faces";
    }
  } catch (error) {
    setBadge($("#summary"), "a szerver nem válaszol", "offline");
  }
}

async function refreshStats() {
  try {
    const data = await getJson("/api/stats");
    $("#stat-events").textContent = data.events_today;
    $("#stat-cameras").textContent = `${data.cameras_active}/${data.cameras_total}`;
    $("#stat-unknown").textContent = data.unknown_faces_24h;
    $("#stat-known").textContent = data.known_people_24h;
    $("#stat-unknown-tile").classList.toggle("stat--alert", data.unknown_faces_24h > 0);
    updateAlert(data.last_unknown);
  } catch (error) {
    /* a fejléc állapotjelzője már jelzi, ha nincs szerver */
  }
}

/* ----------------------------------------------------------------- riasztás */
function updateAlert(lastUnknown) {
  const banner = $("#alert");
  if (!lastUnknown) {
    banner.hidden = true;
    return;
  }

  state.lastUnknownId = lastUnknown.id;
  const fresh = minutesSince(lastUnknown.timestamp) <= ALERT_MINUTES;
  const dismissed = state.dismissedUnknownId === lastUnknown.id;

  banner.hidden = !fresh || dismissed;
  banner.querySelector(".alert__text").textContent =
    `Ismeretlen arc – ${lastUnknown.camera_id} · ${formatTime(lastUnknown.timestamp)}`;
}

/* ------------------------------------------------------------- eseménylista */
function buildQuery() {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(state.filters)) {
    if (value) params.set(key, value);
  }
  params.set("page", String(state.page));
  params.set("per_page", String(PAGE_SIZE));
  return params.toString();
}

async function loadEvents() {
  const container = $("#events");
  try {
    const data = await getJson(`/api/events?${buildQuery()}`);
    state.total = data.total;
    state.pages = data.pages;
    state.events = data.items;

    container.innerHTML = "";
    if (!data.items.length) {
      container.innerHTML =
        '<p class="empty">Nincs a szűrésnek megfelelő esemény. ' +
        "A rendszer akkor rögzít eseményt, ha felismer valamit a kamera képén.</p>";
    }
    for (const event of data.items) {
      container.appendChild(renderCard(event));
    }

    $("#events-meta").textContent = data.total
      ? `${data.total} esemény · ${state.page}. oldal a(z) ${data.pages}-ból`
      : "0 esemény";
    $("#page-info").textContent = data.pages ? `${state.page} / ${data.pages}` : "–";
    $("#page-prev").disabled = state.page <= 1;
    $("#page-next").disabled = state.page >= data.pages;
  } catch (error) {
    container.innerHTML = `<p class="empty">Az események nem tölthetők be: ${error.message}</p>`;
  }
}

function renderCard(event) {
  const card = document.createElement("article");
  card.className = "card";
  card.tabIndex = 0;
  card.dataset.eventId = event.id;

  const faces = event.faces || [];
  const unknownCount = event.face_count && !faces.length ? 0 : 0;

  card.innerHTML = `
    <div class="card__thumb">
      ${
        event.image_url
          ? `<img loading="lazy" src="${event.image_url}" alt="${event.object_type} – ${event.camera_id}">`
          : '<span class="card__noimage">nincs kép</span>'
      }
      <span class="card__type">${event.object_type}</span>
    </div>
    <div class="card__body">
      <span class="card__camera">${event.camera_id}</span>
      <span class="card__time">${formatTime(event.timestamp)}</span>
      <span class="card__confidence">${Math.round(event.confidence * 100)}%</span>
    </div>
  `;

  if (event.face_count) {
    const badges = document.createElement("div");
    badges.className = "card__faces";
    badges.textContent = `${event.face_count} arc`;
    card.querySelector(".card__body").appendChild(badges);
  }

  card.addEventListener("click", () => openLightbox(event.id));
  card.addEventListener("keydown", (keyEvent) => {
    if (keyEvent.key === "Enter" || keyEvent.key === " ") {
      keyEvent.preventDefault();
      openLightbox(event.id);
    }
  });
  return card;
}

/* ------------------------------------------------------------------ nagy kép */
async function openLightbox(eventId) {
  const lightbox = $("#lightbox");
  const details = $("#lightbox-details");
  details.innerHTML = "<p>Betöltés…</p>";
  $("#lightbox-image").src = `/api/events/${eventId}/image`;
  lightbox.hidden = false;
  document.body.classList.add("no-scroll");

  try {
    const event = await getJson(`/api/events/${eventId}`);
    const faces = (event.faces || [])
      .map(
        (face) => `
        <li class="face ${face.is_known ? "face--known" : "face--unknown"}">
          ${face.image_url ? `<img src="${face.image_url}" alt="${face.person_name}">` : ""}
          <span class="face__name">${face.is_known ? face.person_name : "ismeretlen"}</span>
          <span class="face__score">${Math.round(face.similarity * 100)}%</span>
        </li>`
      )
      .join("");

    details.innerHTML = `
      <h2>${event.object_type} – ${event.camera_id}</h2>
      <dl class="meta">
        <dt>Időpont</dt><dd>${formatTime(event.timestamp)}</dd>
        <dt>Magabiztosság</dt><dd>${Math.round(event.confidence * 100)}%</dd>
        <dt>Azonosító</dt><dd>#${event.id}</dd>
      </dl>
      ${faces ? `<h3>Arcok</h3><ul class="faces">${faces}</ul>` : "<p>Ehhez az eseményhez nem tartozik arc.</p>"}
    `;
  } catch (error) {
    details.innerHTML = `<p>Az esemény nem tölthető be: ${error.message}</p>`;
  }
}

function closeLightbox() {
  $("#lightbox").hidden = true;
  $("#lightbox-image").removeAttribute("src");
  document.body.classList.remove("no-scroll");
}

/* ------------------------------------------------------------------- szűrők */
async function loadFilterOptions() {
  try {
    const data = await getJson("/api/filters");
    fillSelect($("#filter-camera"), data.cameras, "mind");
    fillSelect($("#filter-type"), data.types, "mind");
    $("#people").innerHTML = data.people
      .map((name) => `<option value="${name}"></option>`)
      .join("");
  } catch (error) {
    /* szűrő nélkül is használható a lista */
  }
}

function fillSelect(select, values, emptyLabel) {
  const current = select.value;
  select.innerHTML = `<option value="">${emptyLabel}</option>`;
  for (const value of values) {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = value;
    select.appendChild(option);
  }
  select.value = current;
}

function applyFilters() {
  state.filters = {
    camera: $("#filter-camera").value,
    type: $("#filter-type").value,
    from: $("#filter-from").value,
    to: $("#filter-to").value,
    person: $("#filter-person").value.trim(),
  };
  state.page = 1;
  loadEvents();
}

function debounce(callback, delay) {
  let timer = null;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => callback(...args), delay);
  };
}

/* --------------------------------------------------------------- bekötések */
function wireUp() {
  $$(".tab").forEach((tab) => tab.addEventListener("click", () => showView(tab.dataset.view)));

  $("#filter-camera").addEventListener("change", applyFilters);
  $("#filter-type").addEventListener("change", applyFilters);
  $("#filter-from").addEventListener("change", applyFilters);
  $("#filter-to").addEventListener("change", applyFilters);
  $("#filter-person").addEventListener("input", debounce(applyFilters, 300));

  $("#filter-unknown").addEventListener("click", () => {
    $("#filter-person").value = "unknown";
    applyFilters();
  });
  $("#filter-reset").addEventListener("click", () => {
    $("#filters").reset();
    applyFilters();
  });

  $("#page-prev").addEventListener("click", () => {
    if (state.page > 1) {
      state.page -= 1;
      loadEvents();
    }
  });
  $("#page-next").addEventListener("click", () => {
    if (state.page < state.pages) {
      state.page += 1;
      loadEvents();
    }
  });

  $("#alert-open").addEventListener("click", () => {
    showView("events");
    if (state.lastUnknownId) openLightbox(state.lastUnknownId);
  });
  $("#alert-dismiss").addEventListener("click", () => {
    state.dismissedUnknownId = state.lastUnknownId;
    $("#alert").hidden = true;
  });

  $$("[data-close]").forEach((element) => element.addEventListener("click", closeLightbox));
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") closeLightbox();
  });
}

function start() {
  wireUp();
  refreshStatus();
  refreshStats();
  loadFilterOptions();
  setInterval(refreshStatus, STATUS_INTERVAL_MS);
  setInterval(refreshStats, STATUS_INTERVAL_MS);
  setInterval(() => {
    if (state.view === "events") loadEvents();
  }, EVENTS_REFRESH_MS);
}

start();
