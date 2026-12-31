const $ = (id) => document.getElementById(id);
function routerQuery(name) {
  return name ? "router=" + encodeURIComponent(name) : "";
}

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
  fleet: [],
  snapshot: null,
  histories: new Map(),
  historyFailures: [],
  liveRequest: null,
  pollTimer: null,
  error: null,
  receivedAt: 0,
};
const syncKeepaliveRouters = bindSettings();
const renderTable = createWorkerTable();
const trends = createTrends();
const media = matchMedia("(prefers-color-scheme: dark)");

function applyTheme(redraw = true) {
  const { dataset } = document.documentElement;
  const automatic = dataset.editorTheme ?? (media.matches ? "dark" : "light");
  dataset.theme = preferences.theme === "system" ? automatic : preferences.theme;
  const logo = $("router-logo");
  logo.dataset.theme = dataset.theme;
  $("favicon").href = "data:image/svg+xml," + encodeURIComponent(logo.outerHTML);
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
  trends.renderLayout();
  renderOverview();
  trends.render();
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

function isStale(age, interval) {
  return age > Math.max(interval * 3, 10);
}

function snapshotAge(snapshot) {
  return snapshot?.age_seconds == null
    ? null
    : snapshot.age_seconds + Math.max(0, Date.now() - state.receivedAt) / 1000;
}

function status() {
  const age = snapshotAge(state.snapshot);
  let label = "Live",
    kind = "",
    note = "";
  let noteValues;
  if (state.error) {
    label = state.error === "Request timed out" ? "Refresh delayed" : "Disconnected";
    kind = "wait";
    note = state.error;
  } else if (!state.snapshot?.ts) {
    label = "Connecting";
    kind = "wait";
  } else if (state.snapshot.stale) {
    const delayed = state.snapshot.freshOnArrival;
    label = delayed ? "Refresh delayed" : "Collection overdue";
    kind = "wait";
    note = delayed ? "Last sample {seconds} s ago. Waiting for refresh."
      : "No new sample for {seconds} s.";
    noteValues = { seconds: number(age) };
  } else if (CONFIG.multiple && (state.snapshot.usingPrevious || state.snapshot.reporting < state.fleet.length)) {
    label = "Missing data";
    kind = "wait";
    if (state.snapshot.usingPrevious)
      note = state.snapshot.hasStale
        ? "Totals include previous samples and exclude stale Routers."
        : "Totals include previous samples.";
    else if (state.snapshot.hasStale)
      note = "Stale Routers are excluded from totals.";
  } else if (!state.snapshot.prom_ok || state.snapshot.registry_ok === false ||
             state.snapshot.summary?.unknown_workers || missingRanks(state.snapshot.summary)) {
    label = "Missing data";
    kind = "wait";
    if (state.snapshot.registry_ok === false) note = registryWarning(state.snapshot);
    else if (!state.snapshot.prom_ok && !state.snapshot.summary?.unknown_workers) note = "Metrics unavailable";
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

function fleetLabel() {
  const scope = state.snapshot?.registry_scope;
  if (scope === "deployments") return "Deployment fleet";
  return scope === "mixed" ? "Workers and deployments" : "Worker fleet";
}

const metricIcons = {
  throughput: "M2 13h5l4-10 4 18 3-8h4",
  load: "M4 5h16M4 12h10M4 19h10M18 9l4 3-4 3z",
  health: "M12 3 4 6v5q0 6 8 10 8-4 8-10V6zM8.5 12l2.5 2.5 5-5",
  cache: "M3 6a9 3 0 1 0 18 0 9 3 0 1 0-18 0v12a9 3 0 0 0 18 0V6M3 12a9 3 0 0 0 18 0",
  latency: "M9 2h6m-3 0v3m6 2 2-2m-8 8 3-3M4 13a8 8 0 1 0 16 0 8 8 0 1 0-16 0",
  memory: "M5 5h14v14H5zM9 9h6v6H9zM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3",
};

function renderCards() {
  const s = state.snapshot?.summary || {},
    total = s.workers ?? null;
  const defs = [
    ["Generation", compact(s.tps), "tok/s", coverage("gen_tps"), metricIcons.throughput],
    [
      "Running / queue",
      `${number(s.running)} / ${number(s.waiting)}`,
      "",
      coverage("running"),
      metricIcons.load,
    ],
    [
      state.snapshot?.registry_scope === "deployments" ? "Healthy deployments"
        : state.snapshot?.registry_scope === "mixed" ? "Healthy targets" : "Healthy workers",
      `${number(s.healthy_workers)} / ${number(total)}`,
      "",
      t("{unhealthy} unhealthy · {unknown} unobserved", {
        unhealthy: number(s.unhealthy_workers),
        unknown: number(s.unknown_workers),
      }),
      metricIcons.health,
    ],
    [
      "Prefix cache",
      number(s.hit_pct, 1),
      "%",
      t("60 s token-weighted"),
      metricIcons.cache,
    ],
    [
      "TTFT mean",
      number(s.ttft_mean_ms),
      "ms",
      coverage("ttft_mean_ms"),
      metricIcons.latency,
    ],
    ["KV high-water", number(s.kv_pct, 1), "%", coverage("kv_pct"), metricIcons.memory],
  ];
  $("cards").innerHTML = defs
    .map(
      ([label, value, unit, note, icon]) =>
        `<div class="card" title="${escapeHTML(note)}">
          <div class="label"><svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${icon}"/></svg>${escapeHTML(t(label))}</div>
          <div class="value">${value} <small>${unit}</small></div>
        </div>`,
    )
    .join("");
  const b = s.balance || {};
  const metrics = t("Metrics {count}/{total}", {
    count: number(s.metrics_workers), total: number(total),
  });
  $("workers-title").title = [metrics, rankHealth(s)].join(" · ");
  const notes = [];
  if (b.max_mean != null)
    notes.push(t("Load ratio {ratio}", { ratio: number(b.max_mean, 2) + "×" }));
  if (b.minimum != null && b.minimum !== b.maximum)
    notes.push(t("Running {min}–{max}", { min: number(b.minimum), max: number(b.maximum) }));
  if (b.idle > 0) notes.push(t("Idle {count}", { count: number(b.idle) }));
  const warnings = [];
  const unhealthy = state.snapshot?.currentUnhealthy;
  if (unhealthy > 0)
    warnings.push(badge(t("Service issues · {count}", { count: number(unhealthy) }), "bad"));
  if (s.unknown_workers > 0)
    warnings.push(badge(t("Unobserved · {count}", { count: number(s.unknown_workers) }), "warn"));
  else if (s.metrics_workers != null && s.metrics_workers < total) warnings.push(badge(metrics, "warn"));
  if (!CONFIG.multiple && missingRanks(s))
    warnings.push(badge(missingRanks(s), "warn"));
  if (s.healthy_ranks != null && s.healthy_ranks < (s.registered_ranks ?? s.ranks))
    warnings.push(badge(rankHealth(s), "warn"));
  if (s.health_missing_workers > 0)
    warnings.push(badge(t("Engine health unreported · {count}", { count: number(s.health_missing_workers) }), "warn"));
  $("balance").innerHTML = notes.map(text => `<span>${escapeHTML(text)}</span>`).join("") +
    warnings.join("");
}

function missingRanks(row) {
  return row?.registered_ranks != null && row.ranks > row.registered_ranks
    ? t("{count} ranks missing", { count: number(row.ranks - row.registered_ranks) })
    : "";
}

function rankHealth(row) {
  return row.ranks == null
    ? t("Rank health unreported")
    : t("{healthy}/{total} healthy ranks", {
        healthy: number(row.healthy_ranks),
        total: number(row.registered_ranks ?? row.ranks),
      });
}

function renderOverview() {
  const fleet = CONFIG.multiple ? state.fleet.map(routerViewData) : state.fleet;
  const snapshot = CONFIG.multiple ? fleetSnapshot(fleet) : singleSnapshot(fleet[0]?.snapshot);
  state.snapshot = snapshot;
  const intervals = [...new Set(fleet.map(target => target.interval))].sort((a, b) => a - b);
  if (preferences.autoInterval && intervals.length && preferences.interval !== intervals[0]) {
    preferences.interval = intervals[0];
    $("interval").value = preferences.interval;
  }
  $("interval").title = t("Sample interval: {seconds} s", {
    seconds: intervals.join(" / ") || CONFIG.collectionSeconds,
  });
  let scope = snapshot?.router_url;
  if (CONFIG.multiple && fleet.length) {
    scope = snapshot.stale || snapshot.reporting === fleet.length
      ? t(fleet.length === 1 ? "{count} router" : "{count} routers", { count: fleet.length })
      : t("{count}/{total} routers reporting", { count: snapshot.reporting, total: fleet.length });
  }
  $("endpoint").textContent = scope
    ? scope + (snapshot.rps != null ? " · " + number(snapshot.rps, 1) + " req/s" : "")
    : t("Waiting for router endpoint");
  $("router-kind").textContent = snapshot?.router_label ?? "";
  $("workers-title").textContent = t(fleetLabel());
  renderCards();
  renderTable(fleet);
}

async function readJSON(path, options = {}, controller = new AbortController()) {
  const timeout = setTimeout(() => controller.abort(), 8000);
  try {
    const response = await fetch(path, {
      ...options,
      signal: controller.signal,
      cache: "no-store",
    });
    if (!response.ok) throw Object.assign(Error(`HTTP ${response.status}`), { status: response.status });
    return await response.json();
  } finally {
    clearTimeout(timeout);
  }
}

function historyCount(interval) {
  return Math.max(1, Math.ceil(preferences.window * 60 / interval));
}

async function readHistory({ name, interval, snapshot }, count) {
  const query = routerQuery(name);
  const fetchSamples = (n) => readJSON("/history?n=" + n + (query ? "&" + query : ""), { priority: "low" });
  const cached = state.histories.get(name);
  const last = cached?.samples.at(-1)?.at;
  const at = snapshot?.collected_at;
  // Fleet snapshots carry exactly the point published to the history store.
  // Load the full window only on first use, window changes or cache misses.
  const reusable = CONFIG.multiple && cached?.count === count;
  if (reusable && at === last) return cached;
  if (reusable && at > last) {
    const elapsed = (at - last) / interval;
    if (elapsed < 1.5 && snapshot.by_model_stats)
      return { count, samples: cached.samples.concat({ at, by_model: snapshot.by_model_stats }).slice(-count) };
    const n = Math.ceil(elapsed) + 2;
    if (n < count) {
      const tail = await fetchSamples(n);
      const overlap = tail.findIndex((point) => point.at === last);
      if (overlap >= 0)
        return { count, samples: cached.samples.concat(tail.slice(overlap + 1)).slice(-count) };
    }
  }
  return { count, samples: await fetchSamples(count) };
}

function syncRouters(fleet) {
  const changed = fleet.length !== state.fleet.length || fleet.some(({ name, interval, snapshot }, i) => {
    const previous = state.fleet[i];
    return name !== previous.name || interval !== previous.interval ||
      snapshot.router_url !== previous.snapshot.router_url;
  });
  if (!changed) return false;

  // Names can be reused for new endpoints when the monitor restarts.
  const endpoints = new Map(fleet.map(({ name, snapshot }) => [name, snapshot.router_url]));
  const replaced = new Set();
  for (const { name, snapshot } of state.fleet) {
    if (!endpoints.has(name) || endpoints.get(name) !== snapshot.router_url) {
      state.histories.delete(name);
      replaced.add(name);
    }
  }
  if (CONFIG.multiple) syncKeepaliveRouters(endpoints, replaced);
  return true;
}

// Reserve connections for live requests on HTTP/1.1 forwarded ports.
async function readHistories(fleet, counts, minutes) {
  const pending = fleet.entries();
  const results = [];
  async function load() {
    for (const [i, target] of pending) {
      if (minutes !== preferences.window || nextHistory?.changed) return;
      results[i] = await readHistory(target, counts[i]).catch(() => null);
    }
  }
  await Promise.all(Array.from({ length: Math.min(4, fleet.length) }, load));
  return results;
}

// Keep one history batch in flight. While it runs, coalesce live updates
// into a single catch-up using the newest fleet and time window.
let loadingHistory = false;
let nextHistory = null;
async function refreshHistory(fleetChanged) {
  // Coalesce requests, never observations. A missing point breaks the line
  // even if the history endpoint stays offline across several live polls.
  if (!nextHistory || fleetChanged) nextHistory = { changed: fleetChanged, points: new Map() };
  for (const { name, interval, snapshot } of state.fleet) {
    if (!snapshot.by_model_stats || snapshot.collected_at == null) continue;
    const points = nextHistory.points.get(name) ?? [];
    if (points.at(-1)?.at === snapshot.collected_at) continue;
    points.push({ at: snapshot.collected_at, by_model: snapshot.by_model_stats });
    if (points.length > historyCount(interval)) points.shift();
    nextHistory.points.set(name, points);
  }
  if (loadingHistory) return;
  loadingHistory = true;
  try {
    while (nextHistory) {
      const { fleet } = state;
      const minutes = preferences.window;
      let { changed, points } = nextHistory;
      nextHistory = null;
      const counts = fleet.map(({ interval }) => historyCount(interval));
      const results = await readHistories(fleet, counts, minutes);
      // A Router name may have been reassigned while its old request was in flight.
      if (minutes !== preferences.window || nextHistory?.changed) continue;
      state.historyFailures = [];
      results.forEach((history, index) => {
        const { name } = fleet[index];
        const cached = state.histories.get(name);
        if (!history) {
          state.historyFailures.push(name);
          // Omit count so recovery fetches the complete window.
          const samples = cached?.samples ?? [];
          const last = samples.at(-1)?.at ?? 0;
          const fresh = points.get(name)?.filter(point => point.at > last);
          if (!fresh?.length) return;
          state.histories.set(name, { samples: samples.concat(fresh).slice(-counts[index]) });
        } else {
          if (cached === history) return;
          state.histories.set(name, history);
        }
        changed = true;
      });
      trends.render(changed);
    }
  } finally {
    loadingHistory = false;
  }
}

function startedRetrying(fleet) {
  const retrying = ({ snapshot }) => snapshot.summary?.deployment_state === "retrying";
  const pending = fleet.filter(retrying);
  if (!pending.length) return false;
  const previous = new Map(state.fleet.filter(retrying).map(({ name, snapshot }) => [name, snapshot.router_url]));
  return pending.some(({ name, snapshot }) => !previous.has(name) || previous.get(name) !== snapshot.router_url);
}

async function poll(isRecheck = false) {
  if (state.liveRequest) return;
  clearTimeout(state.pollTimer);
  const controller = new AbortController();
  state.liveRequest = controller;
  const started = Date.now();
  let recheck = false;
  try {
    const query = routerQuery(CONFIG.router);
    const path = CONFIG.multiple ? "/fleet" : "/data" + (query ? "?" + query : "");
    const data = await readJSON(path, { priority: "high" }, controller);
    if (state.liveRequest !== controller) return;
    const fleet = CONFIG.multiple ? data
      : [{ name: CONFIG.router, interval: CONFIG.collectionSeconds, snapshot: data }];
    const initial = !state.fleet.length;
    const changed = syncRouters(fleet);
    // One follow-up per regular poll, even if different Routers fail in turn.
    recheck = preferences.autoInterval && !isRecheck && startedRetrying(fleet);
    state.fleet = fleet;
    state.receivedAt = Date.now();
    state.error = null;
    renderOverview();
    // Clear old series as soon as a Router changes, even if history stalls.
    if (changed && !initial) trends.render();
    refreshHistory(changed).catch(error => {
      console.error("Unable to render trends", error);
      state.historyFailures = state.fleet.map(target => target.name);
      trends.render(false);
    });
  } catch (error) {
    if (state.liveRequest !== controller) return;
    state.error = error.name === "AbortError" ? "Request timed out" : "Monitor unreachable";
  } finally {
    if (state.liveRequest === controller) {
      state.liveRequest = null;
      status();
      const elapsed = Math.max(0, Date.now() - started);
      const interval = preferences.interval * 1000;
      const delay = state.error ? Math.min(interval, 3000) : Math.max(0, interval - elapsed);
      state.pollTimer = recheck && delay > 1000 && !state.error
        ? setTimeout(() => poll(true), 1000)
        : setTimeout(poll, delay);
    }
  }
}

function resumePolling() {
  if (document.hidden) return;
  // A background request can still be carrying a pre-suspend snapshot.
  state.liveRequest?.abort();
  state.liveRequest = null;
  return poll();
}

function bindControls() {
  $("dismiss-notice").onclick = () => {
    $("notice").hidden = true;
  };
  const { dataset } = document.documentElement;
  if (dataset.embedded === "vscode") {
    $("theme-auto").dataset.i18n = "Follow editor";
    window.parent.postMessage({ type: "rmon:ready" }, "*");
    window.addEventListener("message", ({ source, data }) => {
      if (source !== window.parent || data?.type !== "rmon:theme") return;
      if (!["dark", "light"].includes(data.theme) || data.theme === dataset.editorTheme) return;
      dataset.editorTheme = data.theme;
      applyTheme();
    });
  }
  $("theme").onchange = () => {
    preferences.theme = $("theme").value;
    savePreference(dataset.themeKey, preferences.theme);
    applyTheme();
  };
  media.addEventListener("change", () => {
    if (!dataset.editorTheme && preferences.theme === "system") applyTheme();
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
      input.value = readPreference("router-monitor-interval") ?? "";
      preferences.autoInterval = !input.checkValidity();
      if (preferences.autoInterval) input.value = fallback;
    }
    preferences[id] = Number(input.value);
    input.oninput = input.onchange = () => {
      if (!input.checkValidity()) return;
      preferences[id] = Number(input.value);
      if (id === "window") {
        trends.resetZoom();
        trends.render();
      } else {
        preferences.autoInterval = false;
        savePreference("router-monitor-interval", String(preferences.interval));
      }
      return poll();
    };
  }
}

function initialize() {
  bindControls();
  document.addEventListener("visibilitychange", resumePolling);
  setInterval(() => {
    if (Date.now() > state.snapshot?.expiresAt) renderOverview();
    status();
  }, 1000);
  applyTheme(false);
  applyLanguage();
  poll();
}
initialize();
