"""Read-only Router discovery and metric dialects."""

import json
import re
from collections import defaultdict
from dataclasses import dataclass, field
from urllib.parse import quote

import httpx

from ..config import MonitorConfig, RouterType
from ..http import HttpClient
from .metrics import metric_samples


@dataclass
class Registry:
    kind: str
    workers: list[dict]
    available: bool
    # Gateway deployments have no directly scrapeable worker endpoint.
    metrics: dict[str, list[dict]] = field(default_factory=dict)
    scope: str = "workers"


def worker_host(url: str) -> str:
    """Strip the rank suffix from a SGLang worker URL."""
    return url.partition("@")[0]


def json_object(text: str):
    try:
        return json.loads(text) if text else None
    except ValueError:
        return None


@dataclass(frozen=True)
class RouterDialect:
    label: str
    prefixes: str | tuple[str, ...]
    requests: str | None = None
    inflight: str | None = None


# First matching dialect wins when an exporter includes several metric families.
DIALECTS = {
    "sglang": RouterDialect("SGLang", "smg_", "smg_http_requests_total"),
    "litellm": RouterDialect("LiteLLM", "litellm_", "litellm_proxy_total_requests_metric_total", "litellm_in_flight_requests"),
    "dynamo": RouterDialect("Dynamo", "dynamo_", "dynamo_frontend_requests_total", "dynamo_frontend_active_requests"),
    "envoy": RouterDialect("Envoy", "envoy_", "envoy_http_downstream_rq_total", "envoy_http_downstream_rq_active"),
    "nginx": RouterDialect("NGINX", ("nginx_", "nginxplus_"), "nginx_http_requests_total"),
    "haproxy": RouterDialect("HAProxy", "haproxy_", "haproxy_frontend_http_requests_total"),
    "traefik": RouterDialect("Traefik", "traefik_", "traefik_service_requests_total"),
    "kong": RouterDialect("Kong", "kong_", "kong_http_requests_total"),
    "ray": RouterDialect("Ray Serve", "ray_serve_", "ray_serve_num_http_requests_total", "ray_serve_num_ongoing_http_requests"),
    "vllm": RouterDialect("vLLM", "vllm:"),
    "generic": RouterDialect("Unidentified Router", ()),
}


def detect_router(samples: list[dict]) -> str:
    names = {sample["name"] for sample in samples}
    for kind, dialect in DIALECTS.items():
        if any(name.startswith(dialect.prefixes) for name in names):
            return kind
    return "generic"


class RouterSource:
    def __init__(self, config: MonitorConfig, *, transport: httpx.BaseTransport | None = None):
        self.config = config
        self._http = HttpClient(
            token=config.api_key, origins=(config.router_url, config.admin_endpoint, config.prom_url), transport=transport
        )
        self.metrics_url = config.prom_url
        self.kind = config.router_type.value

    def read_workers(self) -> str:
        if self.config.router_type in (RouterType.auto, RouterType.sglang):
            return self._http.fetch(f"{self.config.router_url}/workers")
        return ""

    def read_metrics(self) -> list[dict]:
        # The configured URL is authoritative. Only default locations fall back.
        urls = [self.metrics_url]
        if not self.config.metrics_endpoint:
            urls.extend((f"{self.config.router_url}/metrics", f"{self.config.admin_endpoint}/stats/prometheus"))
            if self.kind in {"auto", "sglang"}:
                urls.append(self.config.separate_prom_url)
        for url in dict.fromkeys(urls):
            text = self._http.fetch(url)
            if not text:
                continue
            text = text.lstrip()
            if text.startswith(("<", "{", "[")):
                continue
            if self.kind in {"auto", "nginx"} and text.startswith("Active connections:"):
                counter = re.search(r"accepts[ \t]+handled[ \t]+requests\s+\d+\s+\d+\s+(\d+)(?:\s|$)", text)
                if counter:
                    self.metrics_url = url
                    return [{"name": "nginx_http_requests_total", "labels": {}, "value": int(counter[1])}]
            try:
                samples = metric_samples(text)
                if samples:
                    self.metrics_url = url
                    return samples
            except ValueError:
                continue
        return []

    def read_inference_requests(self) -> float | None:
        metric = DIALECTS["sglang"].requests
        total = None
        for sample in self.read_metrics():
            if sample["name"] != metric:
                continue
            labels = sample["labels"]
            if "method" not in labels or "path" not in labels:
                continue
            if total is None:
                total = 0.0
            if labels["method"] == "POST" and labels["path"] in (
                "/generate",
                "/classify",
                "/rerank",
                "/v1/chat/completions",
                "/v1/classify",
                "/v1/completions",
                "/v1/embeddings",
                "/v1/rerank",
                "/v1/responses",
            ):
                total += sample["value"]
        return total

    def registry(self, raw: str, samples: list[dict]) -> Registry:
        data = json_object(raw)
        workers = data.get("workers") if isinstance(data, dict) else data
        is_sglang = (
            isinstance(workers, list)
            and all(isinstance(worker, dict) and {"url", "id", "is_healthy"} <= worker.keys() for worker in workers)
            and (isinstance(data, dict) or bool(workers) or self.kind == "sglang")
        )
        if self.config.router_type == RouterType.auto:
            detected = "sglang" if is_sglang else detect_router(samples)
            if detected != "generic":
                self.kind = detected
        kind = self.kind if self.kind != "auto" else "generic"
        if kind == "sglang":
            result = Registry(kind, workers if is_sglang else [], is_sglang)
        elif kind == "litellm":
            result = self._litellm(samples)
        elif kind == "vllm":
            result = self._vllm(samples)
        elif kind == "envoy":
            result = self._envoy()
        elif kind in {"nginx", "traefik"}:
            result = self._upstreams(kind, samples)
        elif kind == "dynamo":
            result = self._dynamo(samples)
        else:
            result = Registry(kind, [], False)
        if kind == "generic" and self.config.router_type == RouterType.auto:
            candidate = self._litellm(samples)
            if candidate.available:
                result = candidate
                self.kind = candidate.kind
        known = {worker_host(worker["url"]) for worker in result.workers}
        if result.scope == "deployments" and self.config.worker_urls:
            result.workers.clear()
            result.metrics.clear()
            result.scope = "workers"
        for url in self.config.worker_urls:
            if url not in known:
                result.workers.append({"id": url, "url": url, "is_healthy": None, "managed": False, "rank_health_known": False})
        if self.config.worker_urls:
            result.available = True
        return result

    def _vllm(self, samples: list[dict]) -> Registry:
        hosts = {}
        for sample in samples:
            url = sample["labels"].get("server")
            if not url or not url.startswith(("http://", "https://")):
                continue
            worker = hosts.setdefault(url, {"id": url, "url": url, "is_healthy": None})
            if sample["name"] == "vllm:healthy_pods_total":
                worker["is_healthy"] = sample["value"] > 0
            elif sample["name"] == "vllm:num_requests_running":
                worker["load"] = sample["value"]
        # A directly exposed vLLM engine is also useful as a one-worker fleet.
        if not hosts and any(s["name"].startswith("vllm:") for s in samples):
            url = self.config.router_url
            hosts[url] = {"id": url, "url": url, "is_healthy": None}
        return Registry("vllm", list(hosts.values()), bool(samples))

    def _upstreams(self, kind: str, samples: list[dict]) -> Registry:
        metric, label = {
            "nginx": ("nginxplus_upstream_server_state", "server"),
            "traefik": ("traefik_service_server_up", "url"),
        }[kind]
        hosts = {}
        for sample in samples:
            if sample["name"] != metric:
                continue
            address = sample["labels"].get(label, "")
            if not address or address.startswith("unix:"):
                continue
            url = address if address.startswith(("http://", "https://")) else "http://" + address
            hosts[url] = {"id": url, "url": url, "is_healthy": sample["value"] == 1}
        return Registry(kind, list(hosts.values()), bool(hosts))

    def _dynamo(self, samples: list[dict]) -> Registry:
        groups = defaultdict(list)
        for sample in samples:
            model = sample["labels"].get("model")
            if model and sample["name"].startswith("dynamo_frontend_"):
                groups[model].append(sample)
        workers, metrics = [], {}
        for model, observed in groups.items():
            url = "dynamo://" + quote(model, safe="")
            workers.append({"id": model, "url": url, "model_id": model, "is_healthy": None})
            metrics[url] = observed
        return Registry("dynamo", workers, bool(groups), metrics, "deployments")

    def _envoy(self) -> Registry:
        data = json_object(self._http.fetch(f"{self.config.admin_endpoint}/clusters?format=json"))
        if not isinstance(data, dict) or "cluster_statuses" not in data:
            return Registry("envoy", [], False)
        hosts = {}
        for cluster in data["cluster_statuses"]:
            for host in cluster.get("host_statuses", []):
                socket = host.get("address", {}).get("socket_address", {})
                address, port = socket.get("address"), socket.get("port_value")
                if not address or port is None:
                    continue
                address = f"[{address}]" if ":" in address else address
                url = f"http://{address}:{port}"
                health = host.get("health_status", {})
                failed = any(value is True for key, value in health.items() if key.startswith(("failed_", "excluded_")))
                eds = health.get("eds_health_status")
                healthy = None
                if failed or eds == "UNHEALTHY":
                    healthy = False
                elif eds == "HEALTHY":
                    healthy = True
                hosts[url] = {"id": url, "url": url, "is_healthy": healthy}
        return Registry("envoy", list(hosts.values()), True)

    def _litellm(self, samples: list[dict]) -> Registry:
        # Do not call /health: LiteLLM may issue billable inference probes there.
        data = json_object(self._http.fetch(f"{self.config.router_url}/model/info"))
        models = data.get("data") if isinstance(data, dict) else None
        registry_ok = (
            isinstance(models, list)
            and (bool(models) or self.kind == "litellm")
            and all(isinstance(m, dict) and "model_name" in m for m in models)
        )
        deployments = {}
        for model in models if registry_ok else []:
            model_id = str(model.get("model_info", {}).get("id", model["model_name"]))
            deployments[model_id] = model["model_name"]
        grouped = defaultdict(list)
        has_ids = bool(deployments) or any(s["labels"].get("model_id") for s in samples)
        for sample in samples:
            if not sample["name"].startswith("litellm_"):
                continue
            labels = sample["labels"]
            model_id = labels.get("model_id")
            model = labels.get("requested_model") or labels.get("model_group") or labels.get("model")
            if model_id:
                key = model_id
            elif model and not has_ids:
                key = model
            else:
                continue  # Never duplicate a model-wide series across deployments.
            if key not in deployments:
                deployments[key] = model or labels.get("litellm_model_name") or key
            grouped[key].append(sample)
        workers, metrics = [], {}
        for model_id, model in deployments.items():
            url = "litellm://" + quote(model_id, safe="")
            observed = grouped[model_id]
            states = [s["value"] for s in observed if s["name"] == "litellm_deployment_state"]
            workers.append({"id": model_id, "url": url, "model_id": model, "is_healthy": max(states) == 0 if states else None})
            metrics[url] = observed
        return Registry("litellm", workers, registry_ok or bool(deployments), metrics, "deployments")

    def close(self) -> None:
        self._http.close()
