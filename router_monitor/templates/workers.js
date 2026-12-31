// An adapter may withhold a sample before it can verify which deployment is serving.
function registryWarning(snapshot, expanded = false) {
  switch (snapshot.summary?.deployment_state) {
    case "unverified":
      return expanded ? "Router status could not be verified. Worker health is unknown." : "Status unverified";
    case "retrying": return "Retrying";
    case "degraded": return "Worker metrics unavailable";
    default: return expanded && snapshot.registry_ok !== false ? "No workers" : "Registry unavailable";
  }
}

function createWorkerTable() {
  let routers = [];
  const prefill = $("prefill-header");
  const columnCount = () => prefill.hidden ? 11 : 12;
  // Multi-Router dashboards keep configuration order until a header is clicked.
  let sortKey = CONFIG.multiple ? null : "url";
  let ascending = true;
  const views = new Map();
  const filters = { model: "", health: "" };

  function routerView(name) {
    if (!views.has(name)) {
      const collapseKey = "router-monitor-collapsed:" + routerQuery(name);
      const saved = readPreference(collapseKey);
      views.set(name, {
        key: encodeURIComponent(name),
        collapseKey,
        collapsedModels: new Set(Array.isArray(saved) ? saved : []),
        expandedWorkers: new Set(),
        open: CONFIG.openSelected && name === CONFIG.router,
        unavailableExpanded: false,
      });
    }
    return views.get(name);
  }

  function workerValue(row) {
    const key = sortKey ?? "url";
    return row[key] ?? row.counter_window?.[key] ?? null;
  }

  function routerValue({ name, stats }) {
    if (sortKey === "url") return name;
    if (sortKey === "status") return stats.workers ? stats.healthy_workers / stats.workers : null;
    if (sortKey === "gen_tps") return stats.tps;
    return stats[sortKey];
  }

  function rankRow(dp, load) {
    const cells = [
      escapeHTML(dp.rank),
      number(load?.num_running_reqs ?? dp.running),
      number(load?.num_waiting_reqs ?? dp.waiting),
      compact(load?.num_waiting_uncached_tokens),
      number(dp.kv_pct, 1),
      number(dp.swa_pct, 1),
      number(dp.batch_hit_pct, 1),
      number(dp.gen_tps),
      number(dp.health_level),
      number(dp.success_pct, 1),
    ];
    return `<tr>${cells.map((value) => `<td>${value}</td>`).join("")}</tr>`;
  }

  function rankDetail(row) {
    const window = row.counter_window || {};
    const loads = new Map(
      (row.dp_loads || []).map((load) => [String(load.dp_rank), load]),
    );
    const ranks = row.dp_metrics || [];
    const details = [
      rankHealth(row),
      t("Counter window {seconds} s", {
        seconds: number(window.seconds, 2),
      }),
      t("Request success {percent}%", {
        percent: number(row.success_pct, 1),
      }),
      t("Accept length {length}", {
        length: number(row.spec_accept_len, 2),
      }),
      t("TTFT p50 {value} ms", { value: number(row.ttft_p50_ms) }),
    ];
    const errors = Object.keys(row.endpoint_errors || {}).map(
      (endpoint) =>
        t("No {endpoint} data", {
          endpoint: t(
            { metrics: "Metrics", loads: "DP load" }[endpoint] ||
              endpoint,
          ),
        }),
    );
    const headings = [
      "DP rank",
      "Running",
      "Queue",
      "Prefill tokens",
      "KV %",
      "SWA %",
      "Batch hit %",
      "TPS",
      "Engine level",
      "Success %",
    ];
    return `<div class="diagnostic">
      <div class="meta">${details.map((text) => `<span>${escapeHTML(text)}</span>`).join("")}</div>
      ${errors.length ? `<p class="warning">${errors.map(escapeHTML).join(" · ")}</p>` : ""}
      <div class="table-wrap"><table>
        <thead><tr>${headings.map((text) => `<th>${escapeHTML(t(text))}</th>`).join("")}</tr></thead>
        <tbody>${
          ranks.length
            ? ranks
                .map((dp) => rankRow(dp, loads.get(String(dp.rank))))
                .join("")
            : `<tr><td colspan="10" class="empty">${escapeHTML(t("No DP data"))}</td></tr>`
        }</tbody>
      </table></div>
    </div>`;
  }

  function compareValues(x, y) {
    if (x == null) return y == null ? 0 : 1;
    if (y == null) return -1;
    const order = typeof x === "number" ? x - y : String(x).localeCompare(String(y));
    return ascending ? order : -order;
  }

  // History omits queue latency and reports retractions as a rate. Derive
  // these columns from the full snapshot before applying any filters.
  function totalStats(summary, rows) {
    const stats = {
      ...summary,
      coverage: { ...summary?.coverage, queue_latency_s: 0, retract_delta: 0, hit_pct: 0 },
      queue_latency_s: null,
      retract_delta: null,
    };
    // Registry-only models may be absent from the inference time series.
    const countHealth = stats.healthy_workers == null && rows.length;
    if (countHealth) Object.assign(stats, {
      workers: rows.length, healthy_workers: 0, unhealthy_workers: 0, unknown_workers: 0,
      metrics_workers: 0, ranks: 0, healthy_ranks: 0,
    });
    for (const row of rows) {
      if (countHealth) {
        stats[row.status + "_workers"]++;
        if (row.metrics_ok) stats.metrics_workers++;
        if (row.ranks == null) stats.ranks = stats.healthy_ranks = null;
        else if (stats.ranks != null) {
          stats.ranks += row.ranks;
          stats.healthy_ranks += row.healthy_ranks;
        }
      }
      if (row.hit_pct != null) stats.coverage.hit_pct++;
      const delta = row.counter_window?.retract_delta;
      if (delta != null) {
        stats.coverage.retract_delta++;
        stats.retract_delta = (stats.retract_delta ?? 0) + delta;
      }
      if (row.queue_latency_s != null) {
        stats.coverage.queue_latency_s++;
        stats.queue_latency_s = Math.max(stats.queue_latency_s ?? 0, row.queue_latency_s);
      }
    }
    return stats;
  }

  function routerAddress(endpoint) {
    try {
      const url = new URL(endpoint);
      const port = url.port || (url.protocol === "https:" ? "443" : "80");
      return url.hostname ? url.hostname + ":" + port : "";
    } catch {
      return "";
    }
  }

  function groupWorkers({ name, snapshot, stale = state.snapshot.stale, usingPrevious }) {
    const rows = snapshot.worker_rows ?? [];
    const models = new Map();
    for (const row of rows) {
      if (!models.has(row.model)) models.set(row.model, []);
      models.get(row.model).push(row);
    }
    const groups = [...models]
      .sort(([a], [b]) => modelName(a).localeCompare(modelName(b)))
      .map(([model, rows]) => ({
        model, rows, stats: totalStats(snapshot.by_model_stats?.[model], rows),
      }));
    return {
      name, snapshot, stale, usingPrevious, groups, view: routerView(name),
      address: routerAddress(snapshot.router_url),
      stats: CONFIG.multiple ? totalStats(snapshot.summary, rows) : null,
    };
  }

  // Reveal matches without changing the user's saved expansion state.
  function tableView(view, filtering) {
    if (!filtering) return view;
    return view.filtered ??= {
      key: view.key, open: true, collapsedModels: new Set(),
      unavailableExpanded: true, expandedWorkers: new Set(view.expandedWorkers),
    };
  }

  let lastFilter;
  function renderWorkers() {
    const focused = document.activeElement?.dataset;
    const query = $("search").value.trim().toLowerCase();
    const { model: selected, health } = filters;
    const filtering = !!(query || selected || health);
    const current = JSON.stringify([query, selected, health]);
    if (current !== lastFilter) {
      for (const view of views.values()) view.filtered = null;
      lastFilter = current;
    }
    const visible = [];
    // Use the full fleet so expanding a Router or filtering rows never moves columns.
    prefill.hidden = sortKey !== "prefill_tokens" && !routers.some(({ groups }) =>
      groups.some(({ rows }) => rows.some(row => row.prefill_tokens != null)));

    const ordered = CONFIG.multiple && sortKey
      ? [...routers].sort((a, b) => compareValues(routerValue(a), routerValue(b)))
      : routers;
    for (const target of ordered) {
      const router = filtering ? { ...target, view: tableView(target.view, filtering) } : target;
      const { name, snapshot, groups, view } = router;
      const routerMatch = !query || (CONFIG.multiple &&
        [name, router.address, snapshot.router_url].join(" ").toLowerCase().includes(query));
      const open = !CONFIG.multiple || view.open;
      const details = [];
      const unavailable = [];
      let matched = false, count = 0;

      for (const { model, rows, stats } of groups) {
        if (selected && selected !== model) continue;
        const modelMatch = routerMatch || [model, modelName(model)].some(name => name?.toLowerCase().includes(query));
        const matches = rows.filter((row) =>
          (!health || row.status === health) &&
          (modelMatch || row.url.toLowerCase().includes(query)),
        );
        if (!matches.length) continue;
        matched = true;
        if (!open) break;
        const show = !view.collapsedModels.has(model);
        details.push(summaryRow(router, show, stats, model));
        if (!show) continue;

        const offline = [];
        for (const row of matches.sort((a, b) => compareValues(workerValue(a), workerValue(b)))) {
          if (isUnavailableWorker(row)) offline.push(row);
          else details.push(workerRow(row, router));
        }
        count += offline.length;
        if (view.unavailableExpanded && offline.length) {
          unavailable.push(`<tr class="worker-group"><td colspan="${columnCount()}">${escapeHTML(modelName(model))}</td></tr>`);
          for (const row of offline) unavailable.push(workerRow(row, router));
        }
      }
      if (!matched && (selected || health || !routerMatch)) continue;
      if (CONFIG.multiple) visible.push(summaryRow(router, open, router.stats));
      if (!open) continue;
      if (!groups.length) {
        const message = !snapshot.ts ? "Connecting" : registryWarning(snapshot, true);
        visible.push(emptyRow(message));
      }
      visible.push(...details);
      if (count) {
        visible.push(`<tr class="worker-group"><td colspan="${columnCount()}">
          <button type="button" data-unavailable="${view.key}" aria-expanded="${view.unavailableExpanded}">
            ${view.unavailableExpanded ? "▾" : "▸"} ${escapeHTML(t("Unavailable workers ({count})", { count: number(count) }))}
          </button></td></tr>`, ...unavailable);
      }
    }
    $("worker-rows").innerHTML = visible.join("") || emptyRow(routers.length ? "No matches" : "No data");
    bindRowControls(focused, filtering);
    bindHealthTips(focused);
  }

  function emptyRow(message) {
    return `<tr><td colspan="${columnCount()}" class="empty">${escapeHTML(t(message))}</td></tr>`;
  }

  function bindRowControls(focused, filtering) {
    function bind(attribute, field, handle) {
      document.querySelectorAll(`[data-${attribute}]`).forEach((button) => {
        const key = button.dataset[field];
        const scope = button.dataset.scope;
        if (focused && key === focused[field] && scope === focused.scope) button.focus({ preventScroll: true });
        button.onclick = () => {
          const name = decodeURIComponent(scope ?? key);
          handle(tableView(routerView(name), filtering), decodeURIComponent(key));
        };
      });
    }
    bind("router-toggle", "routerToggle", (view) => {
      view.open = !view.open;
      renderWorkers();
    });
    bind("unavailable", "unavailable", (view) => {
      view.unavailableExpanded = !view.unavailableExpanded;
      renderWorkers();
    });
    bind("model-toggle", "modelToggle", (view, model) => {
      toggleItem(view.collapsedModels, model);
      if (!filtering) savePreference(view.collapseKey, JSON.stringify([...view.collapsedModels]));
      renderWorkers();
    });
    bind("worker", "worker", (view, url) => {
      toggleItem(view.expandedWorkers, url);
      renderWorkers();
    });
  }

  function toggleItem(items, key) {
    if (!items.delete(key)) items.add(key);
  }

  function healthCell(key, content, lines) {
    const id = "health-" + encodeURIComponent(JSON.stringify(key));
    const details = lines.map(([label, value]) =>
      `<span>${escapeHTML(label)}</span><b>${escapeHTML(value)}</b>`).join("");
    return `<td tabindex="0" data-health-key="${id}" aria-describedby="${id}">
      <span class="worker-health">${content}</span>
      <span class="health-tip" id="${id}" role="tooltip" hidden>${details}</span>
    </td>`;
  }

  // Keep the tooltip inside the webview, outside the table's scroll clipping.
  let activeCell, dismissedKey;
  function showHealthTip(cell) {
    if (activeCell) activeCell.lastElementChild.hidden = true;
    activeCell = null;
    if (!cell || dismissedKey === cell.dataset.healthKey) return;
    const tip = cell.lastElementChild;
    const box = cell.firstElementChild.getBoundingClientRect();
    if (box.bottom <= 0 || box.top >= innerHeight || box.right <= 0 || box.left >= innerWidth) return;
    activeCell = cell;
    tip.hidden = false;
    const gap = 8, width = tip.offsetWidth, height = tip.offsetHeight;
    const left = box.left + (box.width - width) / 2;
    const top = box.bottom + gap + height <= innerHeight - gap ? box.bottom + gap : box.top - gap - height;
    tip.style.left = Math.max(gap, Math.min(left, innerWidth - width - gap)) + "px";
    tip.style.top = Math.max(gap, top) + "px";
  }

  function bindHealthTips(focused) {
    const openKey = activeCell?.dataset.healthKey;
    let restore;
    for (const cell of document.querySelectorAll("[data-health-key]")) {
      const key = cell.dataset.healthKey;
      if (key === focused?.healthKey) {
        cell.focus({ preventScroll: true });
        if (openKey === key) restore = cell;
      }
      cell.onmouseenter = cell.onfocus = () => showHealthTip(cell);
      cell.onmouseleave = cell.onblur = () => {
        if (dismissedKey === key) dismissedKey = undefined;
        if (activeCell === cell) showHealthTip(null);
      };
    }
    // Polling replaces the rows even when the pointer hasn't moved.
    showHealthTip(document.querySelectorAll("[data-health-key]:hover")[0] ?? restore);
  }

  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && activeCell) {
      dismissedKey = activeCell.dataset.healthKey;
      showHealthTip(null);
    }
  });
  // Keyboard focus can scroll the table after the focus event fires.
  document.addEventListener("scroll", () => {
    if (activeCell) showHealthTip(activeCell === document.activeElement ? activeCell : null);
  }, true);

  function summaryRow(router, open, stats, model) {
    const { name, snapshot, view } = router;
    const isRouter = model === undefined;
    const label = isRouter ? name : modelName(model);
    const kind = router.stale || router.usingPrevious ? "warn"
      : stats.unhealthy_workers ? "bad" : stats.unknown_workers || !stats.workers ? "warn" : "good";
    const unit = snapshot.registry_scope === "deployments" ? "Healthy deployments" : "Healthy workers";
    const title = [
      label,
      ...(isRouter && snapshot.router_url ? [snapshot.router_url] : []),
      t(isRouter ? "Router totals · filters apply to details only" : "Model totals · filters apply to details only"),
      t("Metrics {count}/{total}", {
        count: number(stats.metrics_workers ?? 0), total: number(stats.workers),
      }),
      t("Queue time and KV / SWA show maxima. Cache hit is token-weighted. TTFT and ITL are count-weighted."),
    ].join("\n");
    const degraded = stats.deployment_state === "degraded";
    const count = `${number(stats.healthy_workers)}/${number(stats.workers)}`;
    const lines = [];
    let health = "";
    if (stats.workers != null && !degraded) {
      health = badge(count, kind);
      lines.push([t(unit), count]);
      if (stats.unhealthy_workers) lines.push([t("Unhealthy"), number(stats.unhealthy_workers)]);
      if (stats.unknown_workers) lines.push([t("Unobserved"), number(stats.unknown_workers)]);
    }
    const registered = stats.registered_ranks ?? stats.ranks;
    const missing = missingRanks(stats);
    if (registered != null) lines.push([t("Healthy ranks"), `${number(stats.healthy_ranks)}/${number(registered)}`]);
    if (!degraded && stats.unhealthy_ranks > 0) lines.push([t("Unhealthy ranks"), number(stats.unhealthy_ranks)]);
    if (missing) lines.push([t("Unobserved"), missing]);
    if (stats.metrics_workers != null) lines.push([t("Reporting metrics"), `${number(stats.metrics_workers)}/${number(stats.workers)}`]);
    let heading;
    if (isRouter) {
      const warning = !snapshot.ts ? "Connecting"
        : router.stale ? "Stale snapshot"
        : !snapshot.registry_ok ? registryWarning(snapshot)
        : !snapshot.prom_ok && !missing ? "Metrics unavailable" : "";
      const diagnostics = [];
      if (missing) diagnostics.push(missing);
      if (stats.healthy_ranks != null && (stats.healthy_ranks < registered || (degraded && !missing)))
        diagnostics.push(t("{healthy}/{total} ranks", {
          healthy: number(stats.healthy_ranks), total: number(registered),
        }));
      if (stats.router_load != null)
        diagnostics.push(t("Router load {load}", { load: number(stats.router_load) }));
      if (diagnostics.length) health += badge(diagnostics.join(" · "), "warn");
      if (router.stale && state.snapshot.stale && snapshot.registry_ok && snapshot.ts)
        health = badge(t("Previous sample {time}", { time: snapshot.ts.slice(11) }), "warn");
      else if (router.usingPrevious)
        health = badge(t("Previous sample {time}", { time: snapshot.ts.slice(11) }), "warn") + health;
      else if (warning && (router.stale || !degraded))
        health = badge(t(warning), "warn") + health;
      if (warning && !lines.length) {
        lines.push([t("Status"), t(warning)]);
        if (!router.stale && stats.deployment_state === "unverified")
          lines.push([t("Worker health"), t("Unknown")]);
      }
      if (snapshot.ts && !router.stale && snapshot.registry_ok === false)
        lines.push([t("Sample time"), snapshot.ts.slice(11)]);
      heading = `<div class="router-heading">
        <button class="model-toggle" type="button" data-router-toggle="${view.key}" aria-expanded="${open}" title="${escapeHTML(title)}">
          <span class="model-name">${escapeHTML(label)}</span>
        </button>
        ${router.address ? `<code class="router-address">${escapeHTML(router.address)}</code>` : ""}
      </div>`;
    } else {
      heading = `<button class="model-toggle" type="button" data-scope="${view.key}" data-model-toggle="${encodeURIComponent(model)}" aria-expanded="${open}" title="${escapeHTML(title)}">
        <span class="model-name">${escapeHTML(label)}</span>
      </button>`;
    }
    return `<tr class="${isRouter ? "worker-router" : "worker-model"}">
      <th scope="row">${heading}</th>
      ${healthCell([name, model], health, lines)}
      ${metricCells(stats)}
    </tr>`;
  }

  function isUnavailableWorker(row) {
    return (
      row.status === "unhealthy" &&
      !row.metrics_ok &&
      row.healthy_ranks === 0
    );
  }

  function workerHealthLabel(row) {
    if (row.status !== "unhealthy") return t(row.status);
    const reasons = [];
    if (row.ranks != null && (row.registry_failed ?? row.healthy_ranks < row.ranks))
      reasons.push(t("Rank unhealthy"));
    else if (row.registry_failed) reasons.push(t("Upstream unhealthy"));
    if (row.health_level >= 100) reasons.push(t("Suspected stall"));
    else if (row.slow_compute) reasons.push(t("Slow compute"));
    else if (row.counter_window?.success_pct < 90)
      reasons.push(t("High request error rate"));
    return reasons.length ? reasons.join(" · ") : t(row.status);
  }

  function workerRow(row, { view, stale, usingPrevious }) {
    const key = encodeURIComponent(row.url),
      open = view.expandedWorkers.has(row.url),
      kind = stale || usingPrevious ? "warn" : { healthy: "good", unhealthy: "bad" }[row.status] || "warn";
    const partial = row.ranks != null && row.healthy_ranks < row.ranks;
    const label = workerHealthLabel(row);
    const lines = [[t("Health"), label]];
    if (row.ranks != null) lines.push([t("Healthy ranks"), `${number(row.healthy_ranks)}/${number(row.ranks)}`]);
    if (row.unhealthy_ranks > 0) lines.push([t("Unhealthy ranks"), number(row.unhealthy_ranks)]);
    lines.push([t("Metrics"), t(row.metrics_ok ? "Reporting" : "Unavailable")]);
    let health = badge(label, kind);
    if (partial) health += `<span class="muted">${number(row.healthy_ranks)}/${number(row.ranks)}</span>`;
    return `<tr class="worker-row">
      <td><button type="button" class="worker-toggle" title="${escapeHTML(t(open ? "Hide DP ranks" : "Inspect DP ranks"))}" data-scope="${view.key}" data-worker="${key}" aria-expanded="${open}">${escapeHTML(row.url.replace(/^https?:\/\//, ""))}</button></td>
      ${healthCell([view.key, row.model, row.url], health, lines)}
      ${metricCells(row)}
    </tr>${open ? `<tr class="detail-row"><td colspan="${columnCount()}">${rankDetail(row)}</td></tr>` : ""}`;
  }

  function metricCells(row) {
    const counters = row.counter_window ?? row;
    const value = (key, text) => {
      const count = row.coverage?.[key];
      if (count > 0 && count < row.workers)
        return `<span class="partial-metric" title="${escapeHTML(coverage(key, row))}">${text}</span>`;
      return text;
    };
    let hit = number(row.hit_pct, 1);
    const hitRanks = row.hit_ranks ?? row.dp_metrics?.map(rank => rank.batch_hit_pct);
    if (hitRanks?.some(Number.isFinite)) {
      const rates = hitRanks.filter(Number.isFinite);
      if (row.hit_pct == null) {
        const low = number(Math.min(...rates)), high = number(Math.max(...rates));
        hit = "DP " + (low === high ? low : low + "–" + high);
      }
      const detail = hitRanks.map(rate => number(rate, 1)).join(" / ");
      hit = `<span title="DP · ${detail}%">${hit}</span>`;
    }
    const kv = value("kv_pct", number(row.kv_pct, 1));
    const swa = value("swa_pct", number(row.swa_pct, 1));
    const used = Math.min(100, Math.max(0, row.kv_pct || 0));
    const memory = row.kv_pct == null && row.swa_pct == null ? "—" :
      `${kv} / ${swa}<span class="meter"><i style="width:${used}%"></i></span>`;
    return `<td>${value("running", number(row.running, 1))}</td>
      <td class="${row.waiting > 0 ? "warning" : "muted"}">${value("waiting", number(row.waiting))}</td>
      ${prefill.hidden ? "" : `<td class="${row.prefill_tokens ? "" : "muted"}">${value("prefill_tokens", compact(row.prefill_tokens))}</td>`}
      <td class="${row.queue_latency_s == null ? "muted" : ""}">${value("queue_latency_s", number(row.queue_latency_s, 2))}</td>
      <td class="${used >= 90 ? "warning" : ""}">${memory}</td>
      <td>${value("hit_pct", hit)}</td>
      <td>${value("gen_tps", number(row.gen_tps ?? row.tps))}</td>
      <td>${value("ttft_mean_ms", number(counters.ttft_mean_ms))}</td>
      <td>${value("itl_ms", number(counters.itl_ms, 1))}</td>
      <td class="${counters.retract_delta > 0 ? "warning" : "muted"}">${value("retract_delta", number(counters.retract_delta))}</td>`;
  }

  const trigger = $("filter-trigger");
  const menu = $("worker-filters");
  let previousMenu = "";
  for (const key of Object.keys(filters)) $("clear-" + key).onclick = () => changeFilter(key, "");

  function changeFilter(key, value) {
    menu.hidePopover?.();
    filters[key] = filters[key] === value ? "" : value;
    updateFilters();
    renderWorkers();
    trigger.focus({ preventScroll: true });
  }

  function updateFilters() {
    const active = document.activeElement;
    // Base choices on the full table, including rows from previous samples.
    const models = new Set(), states = new Set();
    for (const { groups } of routers) {
      for (const { model, rows } of groups) {
        models.add(model);
        for (const row of rows) states.add(row.status);
      }
    }
    function group(key, title, options) {
      const chip = $("clear-" + key);
      if (options.size < 2 || !options.has(filters[key])) filters[key] = "";
      chip.hidden = !filters[key];
      if (!chip.hidden) {
        const label = options.get(filters[key]);
        chip.textContent = label;
        chip.title = label;
        chip.setAttribute("aria-label", t("Remove filter: {label}", { label }));
      }
      if (options.size < 2) return "";
      const buttons = [...options].map(([value, label]) =>
        `<button type="button" data-worker-filter="${key}" data-value="${encodeURIComponent(value)}"
          aria-pressed="${filters[key] === value}">${escapeHTML(label)}</button>`);
      return `<fieldset><legend>${escapeHTML(t(title))}</legend>${buttons.join("")}</fieldset>`;
    }
    const health = [["healthy", t("Healthy")], ["unhealthy", t("Unhealthy")], ["unknown", t("Unobserved")]];
    const html = group("health", "Status", new Map(health.filter(([status]) => states.has(status)))) +
      group("model", "Model", new Map([...models].sort().map(name => [name, modelName(name)])));
    // Keep focus and scroll position when metrics refresh while the menu is open.
    if (html === previousMenu) return;
    const focused = active?.dataset;
    trigger.hidden = !html;
    if (!html) menu.hidePopover?.();
    menu.innerHTML = previousMenu = html;
    let restore;
    document.querySelectorAll("[data-worker-filter]").forEach(button => {
      const { workerFilter, value } = button.dataset;
      button.onclick = () => changeFilter(workerFilter, decodeURIComponent(value));
      if (focused?.workerFilter === workerFilter && focused.value === value) restore = button;
    });
    if (focused?.workerFilter || (active?.hidden && [trigger, $("clear-model"), $("clear-health")].includes(active)))
      (restore ?? (html ? trigger : $("search"))).focus({ preventScroll: !restore });
  }

  $("search").addEventListener("input", renderWorkers);
  document.querySelectorAll("[data-key]").forEach((th) => {
    th.tabIndex = 0;
    const sort = () => {
      ascending = sortKey !== th.dataset.key || !ascending;
      sortKey = th.dataset.key;
      document
        .querySelectorAll("[data-key]")
        .forEach((t) => t.removeAttribute("aria-sort"));
      th.setAttribute(
        "aria-sort",
        ascending ? "ascending" : "descending",
      );
      renderWorkers();
    };
    th.onclick = sort;
    th.onkeydown = (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        sort();
      }
    };
  });
  return function renderTable(fleet) {
    routers = fleet.map(groupWorkers);
    updateFilters();
    renderWorkers();
  };
}
