function expiresAt(sample, maxAge) {
  return sample.age_seconds == null ? Infinity : state.receivedAt + (maxAge - sample.age_seconds) * 1000;
}

function singleSnapshot(snapshot) {
  if (!snapshot) return null;
  const deadline = expiresAt(snapshot, Math.max(10, 3 * CONFIG.collectionSeconds));
  const stale = Date.now() > deadline;
  return {
    ...snapshot, stale, freshOnArrival: deadline >= state.receivedAt,
    expiresAt: stale ? Infinity : deadline,
    summary: stale ? null : snapshot.summary,
    rps: stale ? null : snapshot.rps,
    currentUnhealthy: stale ? null : snapshot.summary?.unhealthy_workers,
  };
}

// History must keep the actual poll, including gaps. Only the overview and
// table may use a previous observation supplied by this Router's store.
function routerViewData({ name, interval, snapshot, previous }) {
  const now = Date.now();
  const maxAge = Math.max(30, 3 * interval);
  // A previous registry cannot establish which deployment is currently serving.
  const deployment = snapshot.summary?.deployment_state;
  const canReuse = deployment !== "unverified" && deployment !== "retrying";
  const last = canReuse && snapshot.registry_ok === false && previous?.ts &&
    Number.isFinite(previous.age_seconds) && previous.registry_ok !== false ? previous : null;
  // Traffic and rank health can outlive the last successful worker registry read.
  const degraded = deployment === "degraded";
  const observed = snapshot.registry_ok || snapshot.rps != null || degraded;
  const deadline = expiresAt(snapshot, maxAge);
  const recentFailure = !observed && !!snapshot.ts && now <= deadline;
  // A failed read ages too. Keep explicit verification states until resolved.
  const sample = observed ? snapshot : last ?? snapshot;
  const timed = observed || (canReuse && !!sample.ts);
  const workerUntil = last ? expiresAt(last, maxAge) : timed ? deadline : Infinity;
  const stale = now > workerUntil;
  const usingPrevious = !!(last?.registry_ok && last.summary && !stale);
  const live = observed && now <= deadline;
  const display = usingPrevious ? { ...last, router_url: snapshot.router_url ?? last.router_url } : snapshot;
  if (usingPrevious && degraded && live) {
    const { deployment_state, healthy_ranks, ranks, registered_ranks, router_load } = snapshot.summary;
    display.summary = { ...last.summary, deployment_state, healthy_ranks, ranks, registered_ranks, router_load };
  }
  const registry = !stale && display.registry_ok ? display.summary : null;
  return {
    name, interval, snapshot: display, stale, usingPrevious,
    freshOnArrival: timed && (observed ? deadline : workerUntil) >= state.receivedAt,
    sample,
    live, recentFailure, rps: live ? snapshot.rps : null,
    rankStats: live && degraded ? snapshot.summary : registry,
    expiresAt: Math.min(stale ? Infinity : workerUntil, live || recentFailure ? deadline : Infinity),
  };
}

// Combine the published Router totals. Ratios need the underlying observations
// because each Router can serve a different number of requests and tokens.
function fleetSnapshot(fleet) {
  const published = fleet.filter(({ sample }) => sample.ts);
  const latest = published.reduce((best, { sample }) =>
    !best || sample.age_seconds < best.age_seconds ? sample : best, null);
  const reporting = published.filter(target => !target.stale && !target.usingPrevious && target.snapshot.registry_ok);
  const snapshots = published.filter(target => !target.stale && target.snapshot.registry_ok && target.snapshot.summary)
    .map(target => target.snapshot);
  const scopes = new Set(snapshots.map(snapshot => snapshot.registry_scope ?? "workers"));
  const totals = snapshots.map(snapshot => snapshot.summary);
  const rows = snapshots.flatMap(snapshot => snapshot.worker_rows ?? []);
  const sum = (items, key) => items.reduce((result, item) =>
    item[key] == null ? result : (result ?? 0) + item[key], null);
  const summary = {};
  for (const key of [
    "workers", "healthy_workers", "unhealthy_workers", "unknown_workers", "metrics_workers",
    "health_missing_workers", "running", "waiting", "tps",
  ]) summary[key] = sum(totals, key);
  const rankStats = published.map(target => target.rankStats).filter(Boolean);
  for (const key of ["ranks", "healthy_ranks"])
    summary[key] = rankStats.every(s => s[key] != null) ? sum(rankStats, key) : null;

  if (rankStats.some(s => s.registered_ranks != null) && summary.ranks != null)
    summary.registered_ranks = rankStats.reduce((n, s) => n + (s.registered_ranks ?? s.ranks), 0);

  const coverage = totals.map(s => s.coverage ?? {});
  summary.coverage = {};
  for (const key of ["gen_tps", "running", "ttft_mean_ms", "kv_pct"])
    summary.coverage[key] = sum(coverage, key);
  const kv = totals.map(s => s.kv_pct).filter(Number.isFinite);
  summary.kv_pct = kv.length ? Math.max(...kv) : null;

  let cached = 0, prompt = 0, latency = 0, count = 0;
  for (const row of rows) {
    if (row.hit_prompt_tokens > 0 && row.hit_cached_tokens != null) {
      prompt += row.hit_prompt_tokens;
      cached += row.hit_cached_tokens;
    }
    const counters = row.counter_window;
    if (counters?.ttft_mean_ms != null && counters.ttft_mean_ms_count > 0) {
      latency += counters.ttft_mean_ms * counters.ttft_mean_ms_count;
      count += counters.ttft_mean_ms_count;
    }
  }
  summary.hit_pct = prompt ? 100 * cached / prompt : null;
  summary.ttft_mean_ms = count ? latency / count : null;

  const running = rows.map(row => row.running).filter(Number.isFinite);
  if (running.length) {
    const maximum = Math.max(...running);
    summary.balance = {
      minimum: Math.min(...running), maximum,
      idle: running.filter(value => value === 0).length,
      max_mean: running.length === summary.workers && summary.running
        ? maximum * running.length / summary.running : null,
    };
  }
  return {
    ts: latest?.ts, collected_at: latest?.collected_at, age_seconds: latest?.age_seconds,
    expiresAt: Math.min(...fleet.map(target => target.expiresAt)),
    usingPrevious: published.some(target => target.usingPrevious),
    hasStale: published.some(target => target.stale),
    freshOnArrival: published.some(target => target.freshOnArrival),
    currentUnhealthy: sum(reporting.map(target => target.snapshot.summary).filter(Boolean), "unhealthy_workers"),
    stale: published.length > 0 && published.every(target => target.stale && !target.live && !target.recentFailure),
    registry_scope: scopes.size > 1 ? "mixed" : snapshots[0]?.registry_scope,
    reporting: reporting.length,
    prom_ok: snapshots.every(snapshot => snapshot.prom_ok),
    // A gateway can report traffic even when it has no worker registry.
    rps: sum(published, "rps"),
    summary,
  };
}
