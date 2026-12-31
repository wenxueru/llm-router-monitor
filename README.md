<p align="center">
  <img src="https://raw.githubusercontent.com/wenxueru/llm-router-monitor/main/docs/images/logo.svg" alt="" width="56">
</p>
<h1 align="center">LLM Router Monitor</h1>
<p align="center">Compare inference throughput, queue depth, and latency across routers, models, and workers.</p>

<p align="center">
  <a href="https://pypi.org/project/llm-router-monitor/"><img alt="PyPI version" src="https://img.shields.io/pypi/v/llm-router-monitor?color=315ee2"></a>
  <a href="https://github.com/wenxueru/llm-router-monitor/blob/main/pyproject.toml"><img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-315ee2"></a>
  <a href="https://github.com/wenxueru/llm-router-monitor/blob/main/LICENSE"><img alt="Apache License 2.0" src="https://img.shields.io/badge/license-Apache--2.0-008f79"></a>
</p>
<p align="center">
  <a href="https://github.com/wenxueru/llm-router-monitor/blob/main/README.zh-CN.md">简体中文</a> ·
  <a href="#quickstart">Quickstart</a> ·
  <a href="https://github.com/wenxueru/llm-router-monitor/blob/main/docs/guide.md">User guide</a> ·
  <a href="https://github.com/wenxueru/llm-router-monitor/blob/main/docs/guide.md#vs-code">VS Code</a> ·
  <a href="https://github.com/wenxueru/llm-router-monitor/blob/main/docs/architecture.md">Architecture</a>
</p>

![Two routers with East expanded to show Atlas-8B and its workers, above three hours of inference trends.](https://raw.githubusercontent.com/wenxueru/llm-router-monitor/main/docs/images/dashboard.jpg)

*Simulated traffic. All four workers are healthy, yet all nine queued requests are on **East → Atlas-8B → gpu-02**.*

## Quickstart

Use Python 3.10+ and a running router or engine with metrics enabled. Replace the SGLang URL below with your service’s base URL.

```bash
python -m pip install llm-router-monitor
rmon http://127.0.0.1:2730 --unregister-unavailable-after 0
```

Open [localhost:8899](http://localhost:8899/). By default, `rmon` samples every two seconds, keeps history in memory, and shows the last three hours. Prometheus is optional.

> The dashboard listens on `0.0.0.0:8899`. Limit access to trusted clients.
>
> This example disables [SGLang worker cleanup](https://github.com/wenxueru/llm-router-monitor/blob/main/docs/guide.md#registration-cleanup). Without the flag, `rmon` can unregister a worker if all its ranks remain unhealthy with no reported load for 30 minutes and a final probe confirms the worker is unreachable.

| Environment | Command or action |
| --- | --- |
| Standalone vLLM | Run `rmon http://127.0.0.1:8000`. If `/metrics` requires a token, [set both environment variables](https://github.com/wenxueru/llm-router-monitor/blob/main/docs/guide.md#supported-routers). |
| Terminal only | Append `--web-port 0` to either `rmon` command. |
| VS Code | Install the [matching VSIX](https://github.com/wenxueru/llm-router-monitor/releases) locally, run **LLM Router Monitor: Open Dashboard**, and enter the local or forwarded port. |

## Multiple routers

Save your endpoints in `routers.local.json`. Each name becomes an expandable row in **Worker fleet**.

```json
{
  "East": { "endpoint": "http://east.example:2730" },
  "West": { "endpoint": "http://west.example:2730" }
}
```

```bash
rmon --router-config routers.local.json
```

Routers share one dashboard. Each has its own credentials, sampling interval, and history. [JSON configurations](https://github.com/wenxueru/llm-router-monitor/blob/main/docs/guide.md#multiple-routers) disable worker maintenance by default.

## Investigate a slowdown

- **Locate the queue.** Sort **Queue** from highest to lowest. Expand a router to compare model totals and see the busiest workers in each model.
- **Compare latency.** Zoom in on a [queue spike](https://github.com/wenxueru/llm-router-monitor/blob/main/docs/guide.md#compare-two-queue-spikes). The shared cursor aligns throughput, time to first token, and inter-token latency.
- **Check coverage.** Hover over a health value to distinguish unhealthy ranks from [missing reports](https://github.com/wenxueru/llm-router-monitor/blob/main/docs/guide.md#missing-metrics).

## Supported services

| Service | Metrics source |
| --- | --- |
| SGLang, vLLM, vLLM Production Stack | Engine metrics, plus registration and rank health for SGLang |
| LiteLLM, NVIDIA Dynamo | Gateway or frontend metrics by deployment |
| Envoy, NGINX Plus, Traefik | Upstreams discovered through admin APIs, exporters, or health checks |
| NGINX OSS, HAProxy, Kong, Ray Serve | Proxy counters. Add `--worker` for each inference engine. |

[Connection guide](https://github.com/wenxueru/llm-router-monitor/blob/main/docs/guide.md#supported-routers) · [HTTP API](https://github.com/wenxueru/llm-router-monitor/blob/main/docs/guide.md#http-api) · [Prometheus history](https://github.com/wenxueru/llm-router-monitor/blob/main/docs/guide.md#prometheus-history) · [Development](https://github.com/wenxueru/llm-router-monitor/blob/main/docs/architecture.md#development) · [Report a bug](https://github.com/wenxueru/llm-router-monitor/issues)

## License

[Apache 2.0](https://github.com/wenxueru/llm-router-monitor/blob/main/LICENSE). The dashboard bundles Apache ECharts (Apache-2.0), d3 and ZRender (BSD-3-Clause), and tslib (0BSD).
