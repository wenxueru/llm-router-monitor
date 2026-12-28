<p align="center">
  <img src="https://raw.githubusercontent.com/wenxueru/llm-router-monitor/main/docs/images/logo.svg" alt="" width="72">
</p>
<h1 align="center">LLM Router Monitor</h1>
<p align="center">Monitor throughput, queues and latency across LLM routers, models and workers.</p>

<p align="center">
  <a href="https://pypi.org/project/llm-router-monitor/"><img alt="PyPI" src="https://img.shields.io/pypi/v/llm-router-monitor?color=3478c8"></a>
  <a href="https://github.com/wenxueru/llm-router-monitor/blob/main/pyproject.toml"><img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-3478c8"></a>
  <a href="https://github.com/wenxueru/llm-router-monitor/blob/main/LICENSE"><img alt="Apache License 2.0" src="https://img.shields.io/badge/license-Apache--2.0-16816b"></a>
</p>
<p align="center">
  <a href="https://github.com/wenxueru/llm-router-monitor/blob/main/README.zh-CN.md">简体中文</a> ·
  <a href="#quickstart">Quickstart</a> ·
  <a href="https://github.com/wenxueru/llm-router-monitor/blob/main/docs/guide.md">User guide</a> ·
  <a href="https://github.com/wenxueru/llm-router-monitor/blob/main/docs/architecture.md">Architecture</a>
</p>

![Live dashboard with two models, four workers and synchronized throughput and queue charts. Simulated data.](https://raw.githubusercontent.com/wenxueru/llm-router-monitor/main/docs/images/dashboard.jpg)

## Quickstart

Use Python 3.10+ and a running router or inference engine with metrics enabled. Replace the URL below with its **base URL**.

```bash
python -m pip install llm-router-monitor
rmon http://127.0.0.1:2730 --unregister-unavailable-after 0
```

Open [localhost:8899](http://localhost:8899/). By default, `rmon` collects samples every two seconds and keeps history in memory. You can use the dashboard without a Prometheus server.

> The dashboard listens on `0.0.0.0:8899`. Limit access to trusted clients.
>
> For SGLang, the example disables automatic worker removal. When given a URL without the flag, the monitor can unregister a worker if all ranks stay unhealthy and idle for 30 minutes and a final probe fails.

For a terminal-only view, append `--web-port 0`. Run `rmon --help` for all options. The full command name is `llm-router-monitor`.

## Investigate a slowdown

1. **Find the affected model.** Drag the slider handles under *Queued requests* to zoom in on a spike. Compare time to first token (TTFT), inter-token latency (ITL) and throughput over the same interval.
2. **Check individual workers.** Expand the model and sort by queue depth or KV cache usage. Filtering workers preserves the model totals. Hover over an underlined value to check how many workers reported it.
3. **Inspect a worker.** Click its address to see data-parallel rank details when available. Check whether a few ranks are handling most of the requests.

[Compare two queue spikes](https://github.com/wenxueru/llm-router-monitor/blob/main/docs/guide.md#compare-two-queue-spikes) · [Explore the HTTP API](https://github.com/wenxueru/llm-router-monitor/blob/main/docs/guide.md#http-api)

## Supported routers

| Deployment | Where metrics come from |
| --- | --- |
| SGLang | Router registrations, rank health and worker metrics |
| vLLM and vLLM Production Stack | Direct engine metrics or worker discovery from router metric labels |
| LiteLLM and NVIDIA Dynamo | Gateway or frontend metrics grouped by deployment |
| Envoy, NGINX Plus and Traefik | Upstream discovery through admin endpoints, exporters or health checks |
| NGINX OSS, HAProxy, Kong and Ray Serve | Proxy metrics. Add `--worker` for each inference engine |

If the router exposes metrics on a separate port, pass the full URL with `--metrics-url`. When passing a URL directly, `ROUTER_API_KEY` authenticates router requests and `WORKER_API_KEY` authenticates worker requests, including those to discovered addresses. [Connection examples and discovery requirements](https://github.com/wenxueru/llm-router-monitor/blob/main/docs/guide.md#supported-routers)

## Multiple routers

Save this as `routers.local.json`, replacing the example endpoints. Each key names a row in **Worker fleet**. Expand several Routers to compare their models and workers.

```json
{
  "Production": { "endpoint": "http://router.example:2730" },
  "Staging": { "endpoint": "http://staging.example:8000", "interval": 5 }
}
```

```bash
rmon --router-config routers.local.json
```

Each router has its own collection loop, credentials and history. All targets share one web port. Worker maintenance defaults to off in JSON configurations. [Configure multiple routers](https://github.com/wenxueru/llm-router-monitor/blob/main/docs/guide.md#multiple-routers)

## Operations

- **[Prometheus history](https://github.com/wenxueru/llm-router-monitor/blob/main/docs/guide.md#prometheus-history)** — Scrape `/metrics` for all routers and query past samples across restarts.
- **[SGLang worker maintenance](https://github.com/wenxueru/llm-router-monitor/blob/main/docs/guide.md#sglang-worker-maintenance)** — Send optional warm-up requests to selected models or configure registration cleanup. Keepalive generates inference traffic and is off by default.

## Development

From a checkout, install the development dependencies and run the checks. The frontend tests also require Node.js.

```bash
python -m pip install -e '.[dev]'
python -m unittest discover -s tests
ruff check .
ruff format --check router_monitor tests
python -m build
```

See the [architecture guide](https://github.com/wenxueru/llm-router-monitor/blob/main/docs/architecture.md) for the collection pipeline and module boundaries. When [reporting a bug](https://github.com/wenxueru/llm-router-monitor/issues), include the router type, monitor version and a minimal reproduction with credentials removed.

## License

[Apache License 2.0](https://github.com/wenxueru/llm-router-monitor/blob/main/LICENSE). The dashboard bundles Apache ECharts (Apache-2.0), d3 and ZRender (BSD-3-Clause), and tslib (0BSD).
