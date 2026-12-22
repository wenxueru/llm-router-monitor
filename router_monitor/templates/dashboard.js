const $ = (id) => document.getElementById(id);
const routerQuery = CONFIG.router ? "router=" + encodeURIComponent(CONFIG.router) : "";

function readPreference(key) {
  try {
    return JSON.parse(localStorage.getItem(key));
  } catch {
    return null;
  }
}

function savePreference(key, value) {
  try {
    localStorage.setItem(key, value);
  } catch {}
}
const preferences = {
  language: document.documentElement.lang,
  theme: document.documentElement.dataset.themePreference,
};
const escapeHTML = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;",
      })[c],
  );
const state = {
  snapshot: null,
  history: [],
  busy: false,
  pollTimer: null,
  error: null,
  receivedAt: 0,
};
const renderTable = createWorkerTable();
const trends = createTrends();
const media = matchMedia("(prefers-color-scheme: dark)");

function applyTheme(redraw = true) {
  document.documentElement.dataset.theme =
    preferences.theme === "system"
      ? media.matches
        ? "dark"
        : "light"
      : preferences.theme;
  $("theme").value = preferences.theme;
  if (redraw) trends.render();
}

function applyLanguage() {
  formats.clear();
  document.documentElement.lang = preferences.language;
  document.title = t("Router Monitor");
  $("language").value = preferences.language;
  document
    .querySelectorAll("[data-i18n]")
    .forEach(
      (element) => (element.textContent = t(element.dataset.i18n)),
    );
  for (const attribute of ["title", "placeholder", "aria-label"]) {
    document
      .querySelectorAll("[data-i18n-" + attribute + "]")
      .forEach((element) =>
        element.setAttribute(
          attribute,
          t(element.getAttribute("data-i18n-" + attribute)),
        ),
      );
  }
  $("interval").title = t("Sample interval: {seconds} s", {
    seconds: CONFIG.collectionSeconds,
  });

  trends.renderLayout();
  renderDashboard();
  status();
}

function badge(text, kind = "") {
  return `<span class="pill ${kind}">${escapeHTML(text)}</span>`;
}

function coverage(key, s = state.snapshot?.summary) {
  return s?.coverage?.[key] != null
    ? t("{count}/{total} observed", {
        count: number(s.coverage[key]),
        total: number(s.workers),
      })
    : t("No valid observation");
}

function status() {
  const age =
    state.snapshot?.age_seconds == null
      ? null
      : state.snapshot.age_seconds +
        Math.max(0, Date.now() - state.receivedAt) / 1000;
  const stale =
    age != null && age > Math.max(CONFIG.collectionSeconds * 3, 10);
  let label = "Live",
    kind = "",
    note = "";
  let noteValues;
  if (state.error) {
    label = "Disconnected";
    kind = "bad";
    note = state.error;
  } else if (!state.snapshot?.ts) {
    label = "Connecting";
    kind = "wait";
  } else if (stale) {
    label = "Stale snapshot";
    kind = "wait";
    note = "Data stale · {seconds} s";
    noteValues = { seconds: number(age) };
  } else if (!state.snapshot.prom_ok || !state.snapshot.registry_ok) {
    label = "Partial connection";
    kind = "wait";
    note = !state.snapshot.prom_ok
      ? "Metrics unavailable"
      : "Registry unavailable";
  }
  const indicator = $("status");
  const statusLabel = t(label);
  if (indicator.textContent !== statusLabel) indicator.textContent = statusLabel;
  indicator.className = `status ${kind}`;
  const time = state.snapshot?.ts?.slice(11);
  const updated = $("updated");
  updated.textContent = time || "—";
  updated.title = time
    ? [t("Updated {time}", { time }), t("Snapshot age: {seconds} s", { seconds: number(age) })].join(" · ")
    : t("Waiting");
  const notice = $("notice");
  if (notice.dataset.message !== note) {
    notice.dataset.message = note;
    notice.hidden = !note;
  }
  if (!notice.hidden) {
    const message = $("notice-text");
    const text = t(note, noteValues);
    if (message.textContent !== text) message.textContent = text;
  }
}

function renderCards() {
  const s = state.snapshot?.summary || {},
    total = s.workers ?? null;
  const defs = [
    ["Generation", compact(s.tps), "tok/s", coverage("gen_tps")],
    [
      "Running / queue",
      `${number(s.running)} / ${number(s.waiting)}`,
      "",
      coverage("running"),
    ],
    [
      state.snapshot?.registry_scope === "deployments"
        ? "Deployment fleet"
        : "Worker fleet",
      `${number(s.healthy_workers)} / ${number(total)}`,
      "",
      t("{unhealthy} unhealthy · {unknown} unobserved", {
        unhealthy: number(s.unhealthy_workers),
        unknown: number(s.unknown_workers),
      }),
    ],
    [
      "Prefix cache",
      number(s.hit_pct, 1),
      "%",
      t("60 s token-weighted"),
    ],
    [
      "TTFT mean",
      number(s.ttft_mean_ms),
      "ms",
      coverage("ttft_mean_ms"),
    ],
    ["KV high-water", number(s.kv_pct, 1), "%", coverage("kv_pct")],
  ];
  $("cards").innerHTML = defs
    .map(
      ([label, value, unit, note]) =>
        `<div class="card" title="${escapeHTML(note)}"><div class="label">${escapeHTML(t(label))}</div><div class="value">${value} <small>${unit}</small></div></div>`,
    )
    .join("");
  const b = s.balance || {};
  $("balance").innerHTML =
    [
      t("Load ratio {ratio}", {
        ratio: b.max_mean == null ? "—" : number(b.max_mean, 2) + "×",
      }),
      t("Running {min}–{max}", {
        min: number(b.minimum),
        max: number(b.maximum),
      }),
      t("Metrics {count}/{total}", {
        count: number(s.metrics_workers),
        total: number(total),
      }),
      ...(b.idle > 0
        ? [t("Idle {count}", { count: number(b.idle) })]
        : []),
    ]
      .map((text) => `<span>${escapeHTML(text)}</span>`)
      .join("") +
    badge(
      rankHealth(s),
      s.ranks != null && s.healthy_ranks === s.ranks ? "good" : "warn",
    ) +
    (s.health_missing_workers > 0
      ? badge(
          t("Health unknown {count}", {
            count: number(s.health_missing_workers),
          }),
          "warn",
        )
      : "");
}

function rankHealth(row) {
  return row.ranks == null
    ? t("Rank health unreported")
    : t("{healthy}/{total} healthy ranks", {
        healthy: number(row.healthy_ranks),
        total: number(row.ranks),
      });
}

function renderDashboard() {
  const snapshot = state.snapshot;
  $("endpoint").textContent = snapshot?.router_url
    ? snapshot.router_url +
      (snapshot.rps != null
        ? " · " + number(snapshot.rps, 1) + " req/s"
        : "")
    : t("Waiting for router endpoint");
  $("router-kind").textContent = snapshot?.router_label
    ? snapshot.router_label + " / " + t("Live")
    : t("ROUTER MONITOR");
  $("workers-title").textContent = t(
    snapshot?.registry_scope === "deployments"
      ? "Deployment fleet"
      : "Worker fleet",
  );
  renderCards();
  renderTable(snapshot);
  trends.render();
}

async function readJSON(path, options = {}) {
  const controller = new AbortController(),
    timeout = setTimeout(() => controller.abort(), 8000);
  try {
    const response = await fetch(path, {
      ...options,
      signal: controller.signal,
      cache: "no-store",
    });
    if (!response.ok) throw Error(`HTTP ${response.status}`);
    return await response.json();
  } finally {
    clearTimeout(timeout);
  }
}

async function poll() {
  if (state.busy) return;
  clearTimeout(state.pollTimer);
  state.busy = true;
  const windowMinutes = preferences.window;
  try {
    const count = Math.max(
      1,
      Math.ceil((windowMinutes * 60) / CONFIG.collectionSeconds),
    );
    const [snapshotResult, historyResult] = await Promise.allSettled([
      readJSON(routerQuery ? "/data?" + routerQuery : "/data"),
      readJSON("/history?n=" + count + (routerQuery ? "&" + routerQuery : "")),
    ]);
    if (windowMinutes !== preferences.window) return;
    if (snapshotResult.status === "rejected")
      throw snapshotResult.reason;
    state.snapshot = snapshotResult.value;
    state.receivedAt = Date.now();
    state.error = null;
    if (historyResult.status === "fulfilled")
      state.history = historyResult.value;
    else state.error = "History unavailable";

    renderDashboard();
  } catch (error) {
    state.error =
      error.name === "AbortError"
        ? "Request timed out"
        : "Service unavailable";
  } finally {
    state.busy = false;
    status();
    // Coalesce window edits made while the previous request was in flight.
    const delay = windowMinutes === preferences.window ? preferences.interval * 1000 : 0;
    state.pollTimer = setTimeout(poll, delay);
  }
}

function bindControls() {
  const menu = $("router-menu");
  if (menu) {
    function closeOutside(event) {
      if (menu.open && !menu.contains(event.target)) menu.open = false;
    }
    document.addEventListener("click", closeOutside);
    document.addEventListener("focusin", closeOutside);
    menu.addEventListener("keydown", (event) => {
      if (menu.open && event.key === "Escape") {
        menu.open = false;
        menu.querySelector("summary").focus();
      }
    });
  }
  $("dismiss-notice").onclick = () => {
    $("notice").hidden = true;
  };
  bindSettings();
  $("theme").onchange = () => {
    preferences.theme = $("theme").value;
    savePreference("router-monitor-theme", preferences.theme);
    applyTheme();
  };
  media.addEventListener("change", () => {
    if (preferences.theme === "system") applyTheme();
  });
  $("language").onchange = () => {
    preferences.language = $("language").value;
    savePreference("router-monitor-language", preferences.language);
    applyLanguage();
  };
  $("reset-zoom").onclick = () => trends.resetZoom();
  for (const [id, fallback] of [
    ["window", CONFIG.historyWindowMinutes],
    ["interval", CONFIG.intervalMs / 1000],
  ]) {
    const input = $(id);
    input.value = fallback;
    if (id === "interval") {
      try {
        input.value =
          localStorage.getItem("router-monitor-interval") ?? fallback;
      } catch {}
    }
    if (!input.checkValidity()) input.value = fallback;
    preferences[id] = Number(input.value);
    input.oninput = input.onchange = () => {
      if (!input.checkValidity()) return;
      preferences[id] = Number(input.value);
      if (id === "window") {
        trends.resetZoom();
        trends.render();
      } else {
        savePreference("router-monitor-interval", input.value);
      }
      return poll();
    };
  }
}

function initialize() {
  bindControls();
  setInterval(status, 1000);
  applyTheme(false);
  applyLanguage();
  poll();
}
initialize();
