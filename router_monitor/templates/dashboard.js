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
  pending: false,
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
  const stale = CONFIG.multiple ? state.snapshot?.stale : isStale(age, CONFIG.collectionSeconds);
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
  } else if (CONFIG.multiple && (state.snapshot.usingPrevious || state.snapshot.reporting < state.fleet.length)) {
    label = "Partial connection";
    kind = "wait";
    if (state.snapshot.usingPrevious)
      note = state.snapshot.hasStale
        ? "Totals include previous samples and exclude stale Routers."
        : "Totals include previous samples.";
    else if (state.snapshot.hasStale)
      note = "Stale Routers are excluded from totals.";
  } else if (!state.snapshot.prom_ok || state.snapshot.registry_ok === false) {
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

function fleetLabel() {
  const scope = state.snapshot?.registry_scope;
  if (scope === "deployments") return "Deployment fleet";
  return scope === "mixed" ? "Workers and deployments" : "Worker fleet";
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
      state.snapshot?.registry_scope === "deployments" ? "Healthy deployments"
        : state.snapshot?.registry_scope === "mixed" ? "Healthy targets" : "Healthy workers",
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
  if (s.metrics_workers != null && s.metrics_workers < total) warnings.push(metrics);
  if (s.ranks != null && s.healthy_ranks < s.ranks) warnings.push(rankHealth(s));
  if (s.health_missing_workers > 0)
    warnings.push(t("Engine health unreported · {count}", { count: number(s.health_missing_workers) }));
  $("balance").innerHTML = notes.map(text => `<span>${escapeHTML(text)}</span>`).join("") +
    warnings.map(text => badge(text, "warn")).join("");
}

function rankHealth(row) {
  return row.ranks == null
    ? t("Rank health unreported")
    : t("{healthy}/{total} healthy ranks", {
        healthy: number(row.healthy_ranks),
        total: number(row.ranks),
      });
}

function renderOverview() {
  const fleet = CONFIG.multiple ? state.fleet.map(routerViewData) : state.fleet;
  const snapshot = CONFIG.multiple ? fleetSnapshot(fleet) : fleet[0]?.snapshot;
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
    scope = snapshot.reporting === fleet.length
      ? t("{count} routers", { count: fleet.length })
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

async function readJSON(path, options = {}) {
  const controller = new AbortController(),
    timeout = setTimeout(() => controller.abort(), 8000);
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

function appendSnapshot(cached, snapshot, count) {
  const point = { at: snapshot.collected_at, by_model: snapshot.by_model_stats };
  return [...(cached?.samples ?? []), point].slice(-count);
}

async function readHistory({ name, interval, snapshot }, count) {
  const query = routerQuery(name);
  const fetchSamples = (n) => readJSON("/history?n=" + n + (query ? "&" + query : ""));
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
      return { count, samples: appendSnapshot(cached, snapshot, count) };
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
  syncKeepaliveRouters(endpoints, replaced);
  return true;
}

function showFleet(fleet, error = null) {
  state.fleet = fleet;
  state.receivedAt = Date.now();
  state.error = error;
  renderOverview();
  status();
}

async function poll() {
  if (state.pending) return;
  clearTimeout(state.pollTimer);
  const minutes = preferences.window;
  state.pending = true;
  try {
    const fleet = CONFIG.multiple
      ? await readJSON("/fleet")
      : [{ name: CONFIG.router, interval: CONFIG.collectionSeconds }];
    const counts = fleet.map(({ interval }) => Math.max(1, Math.ceil(minutes * 60 / interval)));
    const load = (target, i) => readHistory(target, counts[i]);
    let changed = CONFIG.multiple ? syncRouters(fleet) : !state.fleet.length;
    let results;
    if (CONFIG.multiple) {
      // Publish the fleet immediately, even if a history backend is slow.
      showFleet(fleet);
      results = await Promise.allSettled(fleet.map(load));
    } else {
      const query = routerQuery(CONFIG.router);
      const [snapshot, history] = await Promise.allSettled([
        readJSON("/data" + (query ? "?" + query : "")), load(fleet[0], 0),
      ]);
      if (snapshot.status === "rejected") throw snapshot.reason;
      fleet[0].snapshot = snapshot.value;
      showFleet(fleet, history.status === "rejected" ? "History unavailable" : null);
      results = [history];
    }
    if (minutes !== preferences.window) return;
    state.historyFailures = [];
    results.forEach((result, index) => {
      const { name, snapshot } = fleet[index];
      const cached = state.histories.get(name);
      if (result.status === "rejected") {
        state.historyFailures.push(name);
        // Keep live points, but omit count so recovery fetches the complete window.
        if (!snapshot.by_model_stats || !(snapshot.collected_at > (cached?.samples.at(-1)?.at ?? 0))) return;
        state.histories.set(name, { samples: appendSnapshot(cached, snapshot, counts[index]) });
      } else {
        if (cached === result.value) return;
        state.histories.set(name, result.value);
      }
      changed = true;
    });
    trends.render(changed);
  } catch (error) {
    state.error =
      error.name === "AbortError"
        ? "Request timed out"
        : "Service unavailable";
  } finally {
    state.pending = false;
    status();
    // Coalesce window edits made while the previous request was in flight.
    const delay = minutes === preferences.window ? preferences.interval * 1000 : 0;
    state.pollTimer = setTimeout(poll, delay);
  }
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
  setInterval(() => {
    if (CONFIG.multiple && Date.now() > state.snapshot?.expiresAt) renderOverview();
    status();
  }, 1000);
  applyTheme(false);
  applyLanguage();
  poll();
}
initialize();
