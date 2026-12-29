"""Collect Router discovery, traffic, and inference-engine metrics."""

import logging
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Event

from ..config import MonitorConfig
from ..maintenance.registration import AutoUnregister
from .sources import DIALECTS, Registry, RouterSource, worker_host
from .summary import summarize_workers
from .worker import WorkerMetricsCollector

logger = logging.getLogger(__name__)


class RouterCollector:
    def __init__(
        self,
        config: MonitorConfig,
        *,
        source: RouterSource | None = None,
        worker_metrics: WorkerMetricsCollector | None = None,
        stop: Event | None = None,
    ):
        self.config = config
        self._source = source if source is not None else RouterSource(config)
        self._io_pool = ThreadPoolExecutor(max_workers=2)
        self._worker_metrics = (
            worker_metrics
            if worker_metrics is not None
            else WorkerMetricsCollector(config.interval, config.worker_api_key, stop=stop)
        )
        self._registration = None
        self._previous_requests = None

    def _request_rate(self, samples: list[dict], kind: str) -> float | None:
        now = time.monotonic()
        metric = DIALECTS[kind].requests
        if kind == "nginx" and not any(s["name"] == metric for s in samples):
            metric = "nginxplus_http_requests_total"
        requests = {tuple(sorted(s["labels"].items())): s["value"] for s in samples if s["name"] == metric}
        previous = self._previous_requests
        self._previous_requests = (now, kind, requests)
        if not previous or not requests:
            return None
        last_time, last_kind, last_counts = previous
        elapsed = now - last_time
        if last_kind != kind or not 0 < elapsed <= 60 or requests.keys() != last_counts.keys():
            return None
        deltas = [value - last_counts[key] for key, value in requests.items()]
        return sum(deltas) / elapsed if min(deltas) >= 0 else None

    def _router_stats(self, samples: list[dict], active: dict, kind: str):
        rps = self._request_rate(samples, kind)
        dialect = DIALECTS[kind]
        age = {
            f"{sample['labels']['gt']}~{sample['labels']['le']}s": int(sample["value"])
            for sample in samples
            if sample["name"] == "smg_http_inflight_request_age_count"
        }
        inflight = [s["value"] for s in samples if s["name"] == dialect.inflight] if dialect.inflight else []
        total = None
        if age:
            total = sum(age.values())
        elif inflight:
            total = sum(inflight)
        elif active:
            total = sum(active.values())
        return rps, age, total

    def _group_by_model(self, workers: list[dict], kind: str) -> tuple[dict[str, list[str]], dict[str, str]]:
        by_model: dict[str, list[str]] = defaultdict(list)
        observed: dict[str, str] = {}
        sglang = kind == "sglang"
        refresh = sglang and self.config.auto_unregister
        hosts = {}
        registered_models: dict[str, set[str]] = defaultdict(set)
        for worker in workers:
            url = worker_host(worker["url"])
            if worker.get("is_healthy") is not False:
                hosts[url] = worker
            registered = worker.get("model_id")
            if sglang and worker.get("managed", True) and registered and registered != "unknown":
                registered_models[url].add(registered)
        for url, worker in hosts.items():
            model = None if sglang else worker.get("model_id")
            if not model:
                model = self._worker_metrics.get_model(url, refresh=refresh)
                if model is None:
                    names = registered_models[url]
                    model = next(iter(names)) if len(names) == 1 else "unknown"
                    logger.warning("Failed to identify model for %s; using %s", url, model)
                elif refresh and model != "unknown":
                    observed[url] = model
            by_model[model].append(url)
        # Registry fallback labels metrics without proving a serving-model mismatch.
        return by_model, observed

    def _reconcile_registrations(self, registry: Registry, observed_models: dict[str, str]) -> None:
        if registry.kind == "sglang" and registry.available:
            if self._registration is None and (self.config.auto_unregister or self.config.unregister_unavailable_after > 0):
                self._registration = AutoUnregister(
                    self.config.router_url,
                    model_mismatch=self.config.auto_unregister,
                    unavailable_after=self.config.unregister_unavailable_after,
                    api_key=self.config.api_key,
                )
            if self._registration is not None:
                self._registration.reconcile([w for w in registry.workers if w.get("managed", True)], observed_models)
        elif self._registration is not None:
            self._registration.reconcile([], {})

    def _collect_details(self, registry: Registry, by_model: dict[str, list[str]]) -> dict:
        targets = [url for urls in by_model.values() for url in urls if url not in registry.metrics]
        details = self._worker_metrics.collect(targets)
        for url, deployment_samples in registry.metrics.items():
            details[url] = self._worker_metrics.parse_detail(url, deployment_samples, registry.kind)
        if registry.kind != "sglang":
            for worker in registry.workers:
                worker["rank_health_known"] = False
                # Proxy-side health may be bad while its inference telemetry is present.
                model, url = worker.get("model_id"), worker["url"]
                if model and url in registry.metrics and url not in by_model[model]:
                    by_model[model].append(url)
        return details

    def collect(self) -> dict:
        prometheus_future = self._io_pool.submit(self._source.read_metrics)
        registry_future = self._io_pool.submit(self._source.read_workers)
        samples, raw_registry = prometheus_future.result(), registry_future.result()
        registry = self._source.registry(raw_registry, samples)
        active = defaultdict(float)
        for worker in registry.workers:
            if worker.get("load") is not None:
                active[worker_host(worker["url"])] += worker["load"]
        by_model, observed_models = self._group_by_model(registry.workers, registry.kind)
        self._reconcile_registrations(registry, observed_models)
        details = self._collect_details(registry, by_model)
        rps, age, total_active = self._router_stats(samples, active, registry.kind)
        snapshot = {
            "collected_at": time.time(),
            "registry_ok": registry.available,
            "router_type": registry.kind,
            "registry_scope": registry.scope,
            "router_label": DIALECTS[registry.kind].label,
            "capabilities": {
                "unregister": registry.kind == "sglang",
                "discovery": registry.kind in {"sglang", "vllm", "litellm", "dynamo", "envoy"}
                or any(s["name"] in {"nginxplus_upstream_server_state", "traefik_service_server_up"} for s in samples),
            },
            "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "router_url": self.config.router_url,
            "total_active": total_active,
            "rps": rps,
            "by_model": dict(by_model),
            "active_pw": dict(active),
            "details": details,
            "age": age,
            "prom_ok": bool(samples),
        }
        snapshot.update(summarize_workers(snapshot, registry.workers))
        return snapshot

    def close(self) -> None:
        self._io_pool.shutdown(wait=True, cancel_futures=True)
        self._worker_metrics.close()
        if self._registration is not None:
            self._registration.close()
        self._source.close()
