function createWorkerTable() {
  const collapseKey = "router-monitor-collapsed:" + routerQuery;
  const saved = readPreference(collapseKey);
  const collapsedModels = new Set(Array.isArray(saved) ? saved : []);
  const expandedWorkers = new Set();
  let unavailableExpanded = false;
  let sortKey = "url";
  let ascending = true;
  let groups = [];

  function workerValue(row, key) {
    return row[key] ?? row.counter_window?.[key] ?? null;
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

  function compareWorkers(a, b) {
    const x = workerValue(a, sortKey);
    const y = workerValue(b, sortKey);
    if (x == null) return y == null ? 0 : 1;
    if (y == null) return -1;
    const order = typeof x === "number" ? x - y : String(x).localeCompare(String(y));
    return ascending ? order : -order;
  }

  // Build once per snapshot. Filtering must never change the model totals.
  function groupWorkers(snapshot) {
    const result = new Map();
    for (const row of snapshot?.worker_rows ?? []) {
      const { model } = row;
      if (!result.has(model)) {
        const summary = snapshot.by_model_stats?.[model];
        const stats = {
          ...summary,
          coverage: { ...summary?.coverage, queue_latency_s: 0, retract_delta: 0, hit_pct: 0 },
          queue_latency_s: null,
          retract_delta: null,
        };
        // Registry-only models can be absent from the inference time series.
        const countHealth = summary?.healthy_workers == null;
        if (countHealth) Object.assign(stats, { workers: 0, healthy_workers: 0, unhealthy_workers: 0, unknown_workers: 0 });
        result.set(model, { rows: [], stats, countHealth });
      }
      const { rows, stats, countHealth } = result.get(model);
      rows.push(row);
      if (countHealth) {
        stats.workers++;
        stats[row.status + "_workers"]++;
      }
      // History reports retractions as a rate and omits queue latency.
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
    return [...result];
  }

  function renderWorkers() {
    const focused = document.activeElement;
    const query = $("search").value.toLowerCase();
    const selected = $("model").value;
    const health = $("health").value;
    const visible = [];
    const unavailable = [];
    let count = 0;

    for (const [model, { rows, stats }] of groups) {
      if (selected && selected !== model) continue;
      const matches = rows.filter((row) =>
        (!health || row.status === health) &&
        (!query || (row.url + " " + model).toLowerCase().includes(query)),
      );
      if (!matches.length) continue;
      const open = !collapsedModels.has(model);
      visible.push(modelSummaryRow(model, open, stats));
      if (!open) continue;

      const offline = [];
      for (const row of matches.sort(compareWorkers)) {
        if (isUnavailableWorker(row)) offline.push(row);
        else visible.push(workerRow(row));
      }
      count += offline.length;
      if (unavailableExpanded && offline.length) {
        unavailable.push(`<tr class="worker-group"><td colspan="12">${escapeHTML(modelName(model))}</td></tr>`);
        for (const row of offline) unavailable.push(workerRow(row));
      }
    }
    if (!visible.length) {
      const text = t(groups.length ? "No matches" : "No workers");
      visible.push(`<tr><td colspan="12" class="empty">${escapeHTML(text)}</td></tr>`);
    }
    $("worker-rows").innerHTML = visible.join("");
    $("unhealthy-group").hidden = !count;
    $("unhealthy-group").innerHTML = count
      ? `<tr class="worker-group"><td colspan="12">
          <button id="unhealthy-toggle" type="button" aria-expanded="${unavailableExpanded}" aria-controls="unhealthy-rows">
            ${unavailableExpanded ? "▾" : "▸"} ${escapeHTML(t("Unavailable workers ({count})", { count: number(count) }))}
          </button></td></tr>`
      : "";
    $("unhealthy-rows").hidden = !unavailableExpanded;
    $("unhealthy-rows").innerHTML = unavailable.join("");
    bindRowControls(focused);
  }

  function bindRowControls(focused) {
    const toggle = $("unhealthy-toggle");
    if (toggle) {
      if (focused?.id === toggle.id) toggle.focus({ preventScroll: true });
      toggle.onclick = () => {
        unavailableExpanded = !unavailableExpanded;
        renderWorkers();
      };
    }
    document.querySelectorAll("[data-model-toggle]").forEach((button) => {
      if (button.dataset.modelToggle === focused?.dataset.modelToggle) button.focus({ preventScroll: true });
      button.onclick = () => {
        toggleItem(collapsedModels, decodeURIComponent(button.dataset.modelToggle));
        savePreference(collapseKey, JSON.stringify([...collapsedModels]));
        renderWorkers();
      };
    });
    document.querySelectorAll("[data-worker]").forEach((button) => {
      if (button.dataset.worker === focused?.dataset.worker) button.focus({ preventScroll: true });
      button.onclick = () => {
        toggleItem(expandedWorkers, decodeURIComponent(button.dataset.worker));
        renderWorkers();
      };
    });
  }

  function toggleItem(items, key) {
    if (!items.delete(key)) items.add(key);
  }

  function modelSummaryRow(model, open, stats) {
    const kind = stats.unhealthy_workers ? "bad" : stats.unknown_workers ? "warn" : "good";
    const health = `${number(stats.healthy_workers)}/${number(stats.workers)}`;
    const unit = state.snapshot.registry_scope === "deployments" ? "Deployments" : "Workers";
    const title = [
      modelName(model),
      t("Model totals · filters apply to details only"),
      t("Metrics {count}/{total}", {
        count: number(stats.metrics_workers ?? 0), total: number(stats.workers),
      }),
      t("Queue time and KV / SWA show maxima. Cache hit is token-weighted. TTFT and ITL are count-weighted."),
    ].join("\n");
    const status = t("{unhealthy} unhealthy · {unknown} unobserved", {
      unhealthy: number(stats.unhealthy_workers),
      unknown: number(stats.unknown_workers),
    });
    return `<tr class="worker-model">
      <th scope="row"><button class="model-toggle" type="button" data-model-toggle="${encodeURIComponent(model)}" aria-expanded="${open}" title="${escapeHTML(title)}">
        <span class="model-name">${escapeHTML(modelName(model))}</span>
        <span class="muted">${escapeHTML(t("Total"))}</span>
      </button></th>
      <td title="${escapeHTML(status)}"><span class="worker-health">${badge(health, kind)}<span class="muted">${escapeHTML(t(unit))}</span></span></td>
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
    if (row.ranks != null && row.healthy_ranks < row.ranks)
      reasons.push(t("Rank unhealthy"));
    else if (row.registry_failed) reasons.push(t("Upstream unhealthy"));
    if (row.health_level >= 100) reasons.push(t("Suspected stall"));
    else if (
      row.health_level >= 90 ||
      (row.health_level == null &&
        row.success_pct != null &&
        row.success_pct < 90)
    )
      reasons.push(t("High request error rate"));
    else if (row.health_level > 0) reasons.push(t("Slow compute"));
    return reasons.length ? reasons.join(" · ") : t(row.status);
  }

  function workerRow(row) {
    const key = encodeURIComponent(row.url),
      open = expandedWorkers.has(row.url),
      kind = { healthy: "good", unhealthy: "bad" }[row.status] || "warn";
    const ranks = row.ranks == null ? "—" : `${number(row.healthy_ranks)}/${number(row.ranks)}`;
    return `<tr class="worker-row">
      <td><button type="button" class="worker-toggle" title="${escapeHTML(t(open ? "Hide DP ranks" : "Inspect DP ranks"))}" data-worker="${key}" aria-expanded="${open}">${escapeHTML(row.url.replace(/^https?:\/\//, ""))}</button></td>
      <td><span class="worker-health">
        ${badge(workerHealthLabel(row), kind)}
        <span class="muted" title="${escapeHTML(rankHealth(row))}">${ranks}</span>
      </span></td>
      ${metricCells(row)}
    </tr>${open ? `<tr class="detail-row"><td colspan="12">${rankDetail(row)}</td></tr>` : ""}`;
  }

  function metricCells(row) {
    const counters = row.counter_window ?? row;
    const value = (key, text) => {
      const count = row.coverage?.[key];
      if (count > 0 && count < row.workers)
        return `<span class="partial-metric" title="${escapeHTML(coverage(key, row))}">${text}</span>`;
      return text;
    };
    const hit = Array.isArray(row.hit_ranks)
      ? row.hit_ranks.map((x) => number(x)).join(" / ")
      : number(row.hit_pct, 1);
    const kv = value("kv_pct", number(row.kv_pct, 1));
    const swa = value("swa_pct", number(row.swa_pct, 1));
    const used = Math.min(100, Math.max(0, row.kv_pct || 0));
    return `<td>${value("running", number(row.running, 1))}</td>
      <td class="${row.waiting > 0 ? "warning" : "muted"}">${value("waiting", number(row.waiting))}</td>
      <td class="${row.prefill_tokens ? "" : "muted"}">${value("prefill_tokens", compact(row.prefill_tokens))}</td>
      <td class="${row.queue_latency_s == null ? "muted" : ""}">${value("queue_latency_s", number(row.queue_latency_s, 2))}</td>
      <td class="${used >= 90 ? "warning" : ""}">${kv} / ${swa}<span class="meter"><i style="width:${used}%"></i></span></td>
      <td>${value("hit_pct", hit)}</td>
      <td>${value("gen_tps", number(row.gen_tps ?? row.tps))}</td>
      <td>${value("ttft_mean_ms", number(counters.ttft_mean_ms))}</td>
      <td>${value("itl_ms", number(counters.itl_ms, 1))}</td>
      <td class="${counters.retract_delta > 0 ? "warning" : "muted"}">${value("retract_delta", number(counters.retract_delta))}</td>`;
  }

  function updateModels() {
    const selected = $("model").value;
    groups.sort(([a], [b]) => modelName(a).localeCompare(modelName(b)));
    const names = groups.map(([name]) => name).sort();
    $("model").replaceChildren(
      new Option(t("All models"), ""),
      ...names.map((m) => new Option(modelName(m), m)),
    );
    if (names.includes(selected)) $("model").value = selected;
  }
  for (const id of ["search", "model", "health"])
    $(id).addEventListener(id === "search" ? "input" : "change", () => {
      if (id === "health" && $("health").value === "unhealthy")
        unavailableExpanded = true;
      renderWorkers();
    });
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
  return function renderTable(snapshot) {
    groups = groupWorkers(snapshot);
    updateModels();
    renderWorkers();
  };
}
