"""Fetch and aggregate a worker host's DP and TP metrics."""

import json
import logging
import math
from collections import defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Event

import httpx

from ..http import HttpClient
from .metrics import (
    CounterWindow,
    MovingAverage,
    TokenDeltaWindow,
    gauge_values,
    histogram_quantile,
    metric_samples,
    normalize_inference,
)

logger = logging.getLogger(__name__)


# Dashboard field, Prometheus gauge, scale, and reduction across DP ranks.
_RANK_GAUGES = (
    ("running", "sglang:num_running_reqs", 1, sum),
    ("waiting", "sglang:num_queue_reqs", 1, sum),
    ("gen_tps", "sglang:gen_throughput", 1, sum),
    ("kv_pct", "sglang:token_usage", 100, max),
    ("spec_accept_len", "sglang:spec_accept_length", 1, lambda values: sum(values) / len(values)),
    ("swa_pct", "sglang:swa_token_usage", 100, max),
    ("queue_latency_s", "sglang:avg_request_queue_latency", 1, max),
    ("batch_hit_pct", "sglang:cache_hit_rate", 100, None),
)


class WorkerMetricsCollector:
    def __init__(
        self, interval: float, api_key: str = "", *, transport: httpx.BaseTransport | None = None, stop: Event | None = None
    ):
        self._pool = ThreadPoolExecutor(max_workers=8)
        self._http = HttpClient(token=api_key, transport=transport)
        self._stop = stop or Event()
        self._model_cache: dict[str, str] = {}
        self._counter_window = CounterWindow()
        self._throughput = MovingAverage(interval)
        self._hit_token_window = TokenDeltaWindow(60)

    def get_model(self, worker_url: str, *, refresh: bool = False) -> str | None:
        if refresh or worker_url not in self._model_cache:
            try:
                model = json.loads(self._http.fetch(f"{worker_url}/v1/models"))["data"][0]["id"]
            except (ValueError, TypeError, KeyError, IndexError):
                return None
            if not isinstance(model, str) or not model:
                return None
            self._model_cache[worker_url] = model
        return self._model_cache[worker_url]

    def fetch_metrics(
        self, base_url: str, *, timeout: float = 1, parse: Callable[[str], list[dict]] = metric_samples
    ) -> list[dict] | None:
        """Retry only the scrape. The parser must be safe to call twice.

        Return None on failure and [] for a nonblank scrape with no engine samples.
        """
        url = f"{base_url}/metrics"
        received_metadata = False
        for attempt, limit in enumerate((timeout, min(timeout, 1))):
            if self._stop.is_set() or (attempt and self._stop.wait(0.15)):
                return None
            try:
                text = self._http.get_text(url, timeout=limit)
                samples = parse(text)
                if any(sample["name"].startswith(("sglang:", "vllm:")) for sample in samples):
                    return samples
                if text and not text.isspace():
                    received_metadata = True
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code not in {408, 429, 500, 502, 503, 504} or "retry-after" in exc.response.headers:
                    break
            except (
                httpx.TimeoutException,
                httpx.NetworkError,
                httpx.RemoteProtocolError,
                httpx.DecodingError,
                ValueError,
                OverflowError,
            ):
                logger.debug("Transient scrape failure for %s", url, exc_info=True)
            except (httpx.HTTPError, httpx.InvalidURL):
                logger.debug("Failed to fetch %s", url, exc_info=True)
                break
        # A failed retry must not suppress independent load data for a responding worker.
        return [] if received_metadata else None

    def _fetch_detail(self, base_url: str) -> dict:
        """Fetch and aggregate one host's metrics."""
        samples = self.fetch_metrics(base_url)
        if samples is None:
            return {"metrics_ok": False, "endpoint_errors": {"metrics": "Unavailable or empty response"}}
        engine = "vllm" if any(s["name"].startswith("vllm:") for s in samples) else "sglang"
        detail = self.parse_detail(base_url, samples, engine) if samples else {"metrics_ok": False, "dp_metrics": []}
        if engine == "sglang" and not self._stop.is_set():
            detail.update(self._fetch_loads(base_url))
        return detail

    def parse_detail(self, base_url: str, samples: list[dict], engine: str) -> dict:
        samples = normalize_inference(samples, engine)
        by_name = defaultdict(list)
        for sample in samples:
            if sample["name"].startswith("sglang:"):
                by_name[sample["name"]].append(sample)

        detail: dict = {
            "metrics_ok": bool(by_name),
            "counter_window": self._counter_window.observe(base_url, samples),
            "endpoint_errors": {},
        }
        window = detail["counter_window"]
        if "gen_tps" in window:
            detail["gen_tps"] = self._throughput.observe(base_url, window["gen_tps"])
        if "sglang:cached_tokens_total" in by_name:
            cached = sum(s["value"] for s in by_name["sglang:cached_tokens_total"])
            prompt = sum(s["value"] for s in by_name.get("sglang:prompt_tokens_total", ()))
            hit_tokens = self._hit_token_window.observe(base_url, cached, prompt)
            if hit_tokens is not None:
                detail["hit_cached_tokens"], detail["hit_prompt_tokens"] = hit_tokens
                detail["hit_pct"] = hit_tokens[0] / hit_tokens[1] * 100

        ttft = histogram_quantile(samples, "time_to_first_token_seconds", 0.5)
        if ttft is not None:
            detail["ttft_p50_ms"] = ttft * 1000

        # Rank gauges take precedence over rates inferred from token counters.
        self._add_rank_metrics(base_url, engine, by_name, detail)
        if "success_pct" in window:
            detail["success_pct"] = window["success_pct"]
        return detail

    def _add_rank_metrics(self, base_url: str, engine: str, by_name: dict[str, list[dict]], detail: dict) -> None:
        per_rank: dict[str, dict] = defaultdict(dict)
        for name, metric, scale, _ in _RANK_GAUGES:
            if metric not in by_name:
                continue
            maximum = 1 if scale == 100 else math.inf
            for rank, value in gauge_values(metric, by_name[metric]).items():
                if not 0 <= value <= maximum:
                    continue
                if name == "gen_tps":
                    value = self._throughput.observe(f"{base_url}@{rank}", value)
                per_rank[rank][name] = value * scale

        # Health gauges may be labelled by TP/PP rather than DP. Reduce the
        # original samples so distinct series never overwrite the implicit rank 0.
        for key, metric, reducer, scale, maximum in [
            ("health_level", "sglang:engine_health_level", max, 1, None),
            ("success_pct", "sglang:req_success_rate", min, 100, 1),
        ]:
            observed = [
                sample
                for sample in by_name.get(metric, ())
                if sample["value"] >= 0 and (maximum is None or sample["value"] <= maximum)
            ]
            if observed:
                detail[key] = reducer(sample["value"] for sample in observed) * scale
                if key == "health_level":
                    # A request warning on one rank can mask a slower rank in max().
                    detail["slow_compute"] = any(0 < sample["value"] < 90 for sample in observed)
            for sample in observed:
                rank = sample["labels"].get("dp_rank")
                if rank is not None:
                    value = sample["value"] * scale
                    per_rank[rank][key] = reducer(per_rank[rank].get(key, value), value)

        ranks = sorted(per_rank, key=lambda rank: (0, int(rank)) if rank.isdecimal() else (1, rank))
        for name, _, _, aggregate in _RANK_GAUGES:
            if aggregate is None:
                continue
            values = [per_rank[rank][name] for rank in ranks if name in per_rank[rank]]
            if values:
                detail[name] = aggregate(values)
        # DP-attention exposes one cache-hit gauge per rank.  Keep those only when
        # there is more than one rank; ordinary workers use the token-weighted
        # 60-second aggregate above.
        hit_ranks = [per_rank[rank].get("batch_hit_pct") for rank in ranks]
        if len(hit_ranks) > 1 and any(value is not None for value in hit_ranks):
            detail["hit_ranks"] = hit_ranks
        detail["dp_metrics"] = [{"rank": rank, **per_rank[rank]} for rank in ranks] if engine in {"sglang", "vllm"} else []

    def _fetch_loads(self, base_url: str) -> dict:
        """Keep incomplete or invalid DP load coverage separate from metric values."""
        detail = {"endpoint_errors": {}}
        raw_loads = self._http.fetch(f"{base_url}/v1/loads", timeout=1)
        try:
            loads = json.loads(raw_loads).get("loads", []) if raw_loads else []
            valid = [row for row in loads if isinstance(row, dict) and type(row.get("dp_rank")) is int]
            ids = [row["dp_rank"] for row in valid]
            if not valid or len(valid) != len(loads) or sorted(ids) != list(range(len(ids))):
                raise ValueError("Missing or duplicate DP ranks")
            detail["dp_loads"] = [
                {
                    key: value
                    for key, value in row.items()
                    if key in {"dp_rank", "num_running_reqs", "num_waiting_reqs", "num_waiting_uncached_tokens"}
                    and type(value) in (int, float)
                    and math.isfinite(value)
                    and value >= 0
                }
                for row in valid
            ]
            prefill = [row.get("num_waiting_uncached_tokens") for row in detail["dp_loads"]]
            if all(value is not None for value in prefill):
                detail["prefill_tokens"] = sum(prefill)
        except (ValueError, TypeError, AttributeError):
            detail["endpoint_errors"]["loads"] = "Not available; prefill coverage is unknown"

        return detail

    def collect(self, worker_urls: list[str]) -> dict[str, dict]:
        futures = {self._pool.submit(self._fetch_detail, url): url for url in worker_urls}
        details = {}
        for future in as_completed(futures):
            url = futures[future]
            try:
                details[url] = future.result()
            except Exception:
                logger.exception("Failed to collect worker metrics from %s", url)
        return details

    def close(self) -> None:
        self._pool.shutdown(wait=True, cancel_futures=True)
        self._http.close()
