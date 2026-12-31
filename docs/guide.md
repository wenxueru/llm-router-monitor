# LLM Router Monitor guide

[Back to README](../README.md) · [简体中文](guide.zh-CN.md)

[Connection options](#connection-options) · [Multiple routers](#multiple-routers) · [Supported routers](#supported-routers) · [Dashboard](#reading-the-dashboard) · [HTTP API](#http-api) · [Prometheus](#prometheus-history) · [SGLang maintenance](#sglang-worker-maintenance)

## Connection options

Enable metrics on the inference service and pass its base URL to `rmon`. If metrics use a separate port, supply the full endpoint with `--metrics-url`.

```bash
rmon http://127.0.0.1:2730 --metrics-url http://127.0.0.1:29000/metrics --unregister-unavailable-after 0
```

This example disables automatic removal of unavailable SGLang workers. The grace period defaults to 30 minutes when you run `rmon` without `--router-config`. Cleanup defaults to off in JSON configurations. See [Registration cleanup](#registration-cleanup).

| Option | Purpose |
| --- | --- |
| `--router-config FILE` | JSON configuration of named Routers |
| `--metrics-url URL` | Prometheus or NGINX `stub_status` endpoint |
| `--admin-url URL` | Separate admin endpoint |
| `--worker URL` | Add a worker. Repeat for multiple endpoints |
| `--router-type TYPE` | Override automatic detection |
| `--web-port PORT` | Dashboard port. Default `8899`. Use `0` for terminal only, without `--router-config` or Prometheus history |
| `--interval SECONDS` | Collection interval. Default `2` |
| `--history-window MINUTES` | Initial chart window in minutes. Default `180` (3 hours) |

The dashboard listens on `0.0.0.0`. Restrict access to trusted clients. Set `ROUTER_API_KEY` for Router authentication and `WORKER_API_KEY` for worker authentication. The positional URL takes precedence over `--router-url` and `ROUTER_URL`.

## Multiple routers

Save the Router configuration in `routers.local.json` using dashboard display names as keys.

```json
{
  "inference": {
    "endpoint": "http://router.example:2730",
    "router_type": "sglang",
    "interval": 2
  },
  "gateway": {
    "endpoint": "http://gateway.example:8080",
    "router_type": "nginx",
    "metrics_endpoint": "http://gateway.example:8080/stub_status",
    "worker_urls": ["http://engine.example:8000"]
  }
}
```

```bash
rmon --router-config routers.local.json --web-port 8899
```

- Set an HTTP(S) `endpoint` for each target. Supply Router and worker credentials in `api_key` and `worker_api_key`. Other optional fields include `router_type`, `worker_urls`, `metrics_endpoint`, `admin_url`, and `interval`.
- Targets share the web port, initial history window, and Prometheus history configuration. Enable the web port for multiple Routers.
- Each target has its own collection loop. Open `/?router=gateway` to expand the second Router and preselect it in Keepalive settings.
- Maintenance defaults to off. Configure `keepalive`, `keepalive_unconditional`, `auto_unregister`, or `unregister_unavailable_after` per target. See [SGLang worker maintenance](#sglang-worker-maintenance).
- This repository ignores `routers.local.json` only at its root. Keep files containing credentials out of version control.

## Supported routers

Enable the Router's metrics endpoint or exporter for collection.

| Router | Discovery and metrics |
| --- | --- |
| SGLang | `/workers` provides registration, rank health, and load. Inference metrics come from workers |
| vLLM Production Stack | Worker discovery from Router metric labels |
| Standalone vLLM | Worker metrics come from `<base URL>/metrics`, even with `--metrics-url`. If `/metrics` requires authentication, set `ROUTER_API_KEY` for discovery and `WORKER_API_KEY` for worker metrics. In JSON, use `api_key` and `worker_api_key`. |
| [LiteLLM](https://docs.litellm.ai/docs/proxy/prometheus) | `/model/info` and deployment metrics. Enable the Prometheus callback |
| NVIDIA Dynamo | Model deployments and frontend metrics |
| Envoy | Admin `/clusters?format=json` and upstream metrics |
| NGINX Plus | Upstreams exposed by the Prometheus exporter |
| Traefik | Upstreams exposed by enabled health checks |
| NGINX OSS | `stub_status` request totals or exporter metrics. Configure engines with `--worker` |
| HAProxy, Kong, Ray Serve | Proxy metrics. Configure engines with `--worker` |
| Other proxies | Configure SGLang/vLLM engines with `--worker` |

To measure request rates with `stub_status`, set `metrics_endpoint` in JSON or pass `--metrics-url` when passing the router URL directly. Use `worker_urls` or `--worker` to collect inference metrics from engines.

**Check discovered addresses before setting a worker key.** The monitor sends the worker key to both discovered and manually configured workers. Envoy and NGINX Plus discovery can produce HTTP URLs. Adding an HTTPS URL with `--worker` leaves the discovered HTTP URL active.

For LiteLLM and Dynamo, specifying workers switches the dashboard from deployment metrics to the supplied workers.

Monitor Envoy through its separate admin port.

```bash
rmon http://127.0.0.1:8080 \
  --admin-url http://127.0.0.1:9901 \
  --metrics-url http://127.0.0.1:9901/stats/prometheus
```

Collect Router metrics from an exporter and specify worker addresses.

```bash
rmon http://127.0.0.1:8080 \
  --metrics-url http://127.0.0.1:9113/metrics \
  --worker http://worker-a:8000 --worker http://worker-b:8000
```

## Reading the dashboard

- With multiple Routers, **Worker fleet** starts with a totals row for each Router, including its host and port. Click a name to expand its models and workers. You can keep several Routers open. Click a column heading to sort Router totals and the workers within each model. With one Router, the table starts at the model level.
- The header counts Routers with a current worker registry. The request rate uses fresh traffic readings, including those from gateways without a registry. Expanding or filtering rows leaves the totals unchanged.
- **Refresh delayed** means the page is waiting for a fresh snapshot. **Collection overdue** means the snapshot was already stale when it arrived. **Missing data** indicates incomplete observations. Only workers reported unhealthy in the current sample count toward **Service issues**.
- **Status unverified** and **Retrying** exclude previous worker data from totals. Hover over or focus the Router status to see the sample time. For a single Router, check the time in the header.
- **Registry unavailable** means the collector could not read a valid registry. If a recent sample from the same deployment is available, the multi-Router dashboard shows **Previous sample** and its time. Worker totals include the last sample until its age exceeds 30 seconds or three collection intervals, whichever is longer. The row then shows a stale warning and the old values drop out of the totals. History, Prometheus exports and keepalive use actual observations only.
- When the registered rank count is available, the health ratio uses that count as its denominator. Missing ranks appear separately. If the Router still reports rank health and load during a gap in worker metrics, the row shows those readings even after the worker sample expires.
- Expand a Router to see a separate row for each model, even when there is only one. Expand or collapse each model to show or hide its workers.
- Search by Router, model, or worker to expand matching rows. The filter button appears beside the search box when workers have different models or health states. Click a selected filter to remove it. Clearing the search and filters restores the previous layout.
- Filters narrow the list of workers without changing Router or model totals. Queue time and KV/SWA show the highest observed values. Hover over a dotted underline to see how many workers reported that metric.
- For SGLang, **Health** counts workers with healthy ranks and no slow or stalled engine. Hover over a health value or focus it with the keyboard to see rank health and metrics coverage.
- Drag a chart title to reorder it. Drag the lower-right corner to resize all charts and fit the column count to the available width. Double-click the corner to reset the width. The browser remembers the layout and collapsed models.
- **Inference trends** compares all Routers on a shared time axis. Each model has a separate line per Router. Hover over a chart to line up the same time across panels. For a single curve without a chart legend, the header shows the value at the cursor. Move the pointer away to see the latest sample. Zoom is synchronized across charts. Double-click a plot to reset the time range. Charts stay in place and show **No data in this time range** when there are no samples. Zero values are plotted normally.
- When Routers and models map one to one, the legend shows Router names. Hover over a legend name or focus it with the keyboard to highlight the same line in every chart. Hovering also reveals the model name. Select a color swatch to set a model's color in this browser. **Reset colors** restores the defaults for the listed models. The same model keeps its color across Routers. Line patterns repeat after eight Routers, so use the Router names to isolate overlapping lines. Select a name to hide or show that line across all charts.
- TTFT and ITL charts connect valid observations. Other charts use dashed lines across missing intervals of up to 30 seconds. Lines break during collection outages or model unavailability.
- Select × to dismiss the current warning. It returns if the warning changes, the condition recurs, or the page reloads.

### Metrics and history

- TTFT and ITL means are weighted by the number of new observations between samples.
- The **Prefix cache** card and model totals weight cache hits by token count over 60 seconds. Worker rows use the same rate when available. Hover over the value or expand a worker for batch hit rates by data-parallel rank. A value marked **DP** shows the range of reported batch rates when the weighted rate is missing.
- If a worker model lookup fails, the dashboard uses the single known model name in its managed Router registrations. For missing or conflicting names, available metrics appear under “Unknown model”.
- History is stored in memory by default. Configure [Prometheus history](#prometheus-history) to query scraped samples across restarts.

### VS Code

1. [Start the monitor](#connection-options) on a host that can reach your routers. For Remote SSH, forward the dashboard port in the **Ports** view.
2. Download the matching `.vsix` from [GitHub Releases](https://github.com/wenxueru/llm-router-monitor/releases). In your local VS Code, run **Extensions: Install from VSIX...** and select the file.
3. Run **LLM Router Monitor: Open Dashboard** and enter the local port (default `8899`). For a forwarded port, use the number in **Forwarded Address**.

The dashboard follows the editor theme by default. Choose **Light** or **Dark** in **Settings → Display → Color theme**. Browser tabs keep their own preference. See [Build from source](../vscode/README.md#build-from-source) to package the extension.

### Dashboard settings

- Live readings refresh independently of the charts. Returning to the page triggers an immediate snapshot request.
- **Display** controls the history window, refresh interval, language, and theme. By default the dashboard refreshes at the fastest Router's sampling interval. Changing the window affects only this page and leaves stored history intact. The browser saves the other settings.
- On a local or port-forwarded dashboard, open **Settings → Keepalive** to adjust SGLang keepalive. If you monitor multiple Routers, select one first. **Apply** changes only that Router's running configuration. Restarting Monitor restores the startup settings.

### Compare two queue spikes

![Throughput, queue depth and latency for two simulated models](images/trends.jpg)

Both queues peak at 14 requests. Around 14:05, Nova-32B has about 11.6K uncached tokens waiting for prefill and a mean time to first token of 1.3 s. A minute later, Atlas-8B peaks with about 8.3K tokens and a mean of 1.1 s.

Drag the slider handles below **Queued requests** to zoom in on either peak. All charts follow the same time range.

### Missing metrics

| Symptom | What to check |
| --- | --- |
| **Status unverified** or **Retrying** | Worker health is unknown until the collector confirms a fresh sample. When a routine refresh first sees a Router in **Retrying**, the dashboard checks once more within a second. Setting a manual refresh interval disables this extra check. If the warning persists, check the deployment heartbeat and collector logs. |
| **Partial connection** | Read the warning to see whether the metrics endpoint or worker registry failed. Check the URL and credentials from the machine running `rmon`. |
| Proxy counters appear but the worker list is empty | Check the discovery method above. For a proxy without discovery, repeat `--worker` for each engine. |
| A latency value shows `—` | TTFT and ITL need two valid counter samples with a positive change in observation count. Hover over **TTFT mean** for TTFT coverage, or a dotted model value for partial coverage. |

## HTTP API

For a named router, use `/data?router=inference` or `/history?n=100&router=inference`. The first configured router is the default. `/metrics` covers all targets.

| Endpoint | Response |
| --- | --- |
| `/data` | Router metadata, summaries, worker rows, and per-model metrics |
| `/fleet` | Router names, sampling intervals and current `snapshot` in configuration order. An optional `previous` observation is for display only. Once stale, it contains only the original timestamp and age. |
| `/history?n=100` | Samples with `at` (Unix seconds) and `by_model` |
| `/metrics` | Timestamped model metrics for all Router targets |

## Prometheus history

Assign each Monitor a separate Prometheus scrape job. `/metrics` provides model metrics with collection timestamps.

```yaml
scrape_configs:
  - job_name: router-monitor
    scrape_interval: 2s
    honor_timestamps: true
    static_configs:
      - targets: ["monitor.example:8899"]
```

Enable `honor_timestamps` and set the scrape interval to the shortest target collection interval or less.

```bash
rmon http://router.example:2730 --unregister-unavailable-after 0 \
  --history-prometheus-url http://prometheus.example:9090
```

| Option | Default | Purpose |
| --- | --- | --- |
| `--history-prometheus-url` | Unset | Prometheus base URL for history queries |
| `--history-prometheus-job` | `router-monitor` | Prometheus scrape job name |
| `--history-prometheus-lookback-hours` | `24` | Maximum history query window in hours |

These options require an enabled web port and apply to both single-Router and multi-Router configurations.

- `/history` merges Prometheus samples with recent local data. Prometheus retention controls how long scraped samples stay available. A failed history query returns `503`.
- Filter the metrics by `router` and `model` in Grafana or PromQL. For example, query `router_monitor_model_tps{job="router-monitor"}`.

## SGLang worker maintenance

### Keepalive

Keepalive sends synthetic requests directly to SGLang workers. It is off by default. Choose a mode in **Settings → Keepalive** or at startup.

| Mode | Option | Scheduling |
| --- | --- | --- |
| Adaptive | `--keepalive` | Warm idle workers in rounds. Cancel requests when inference traffic arrives and resume after five quiet seconds once workers are idle. |
| Unconditional | `--keepalive-unconditional` | Replace each successful request immediately, including during inference traffic. Retry failed requests individually. |

For a named Router, set `"keepalive": true` for adaptive mode or `"keepalive_unconditional": true` for unconditional mode.

#### Model selection

All known models are selected by default. In **Settings → Keepalive**, choose **Selected models only** to check models with available workers. Clear the selection to pause requests.

Repeat `--keepalive-model` at startup to select multiple models.

```bash
rmon http://127.0.0.1:2730 --keepalive-unconditional --unregister-unavailable-after 0 \
  --keepalive-model model-a --keepalive-model model-b
```

Set `keepalive_models` to a list of names, `null` for all known models, or `[]` to pause requests. These values work in named router configurations and in the API. The legacy JSON field `keepalive_model` and the environment variable `KEEPALIVE_MODEL` (direct URL mode) each select one model.

Call `GET /settings/keepalive` through `localhost` or `127.0.0.1`. If `editable` is true, edit the returned `settings` object and send that entire object as the body of `PUT /settings/keepalive`. For a named router, append the same query string to both requests, such as `?router=inference`.

#### Tuning

Adaptive mode pauses when Router metrics are missing or worker observations are stale. Failed rounds use exponential backoff. The `keepalive` field in `/data` reports status, in-flight requests, dispatches, and cancellations.

| Option | Default | Purpose |
| --- | --- | --- |
| `--keepalive-concurrency` | `8` | Concurrent requests per worker |
| `--keepalive-interval` | `5` | Delay in seconds after an adaptive round or a failed unconditional request |
| `--keepalive-traffic-poll-interval` | `1` | Seconds between adaptive mode traffic polls |
| `--keepalive-max-interval` | `60` | Adaptive mode's maximum retry delay in seconds |
| `--keepalive-prompt-words` | `512` | Synthetic context word limit, with random lengths from one eighth to the limit |
| `--keepalive-min-tokens` | `0` | Minimum generated tokens, with `0` using the worker default |
| `--keepalive-max-tokens` | `64` | Generation budget limit. The random budget starts at one quarter of the limit, or the configured minimum if higher |

Concurrency is per worker. With the default of eight, three eligible workers can run up to 24 requests. Monitor accepts and ignores the legacy `--keepalive-total-concurrency` option and `keepalive_total_concurrency` JSON field.

Random length and budget lower bounds round down to a minimum of 1.

### Registration cleanup

- `--auto-unregister` is off by default. If a registered model differs from the first model ID reported by `GET /v1/models`, the monitor can unregister the entire worker host, including all DP ranks. This check bypasses the grace period and final probe.
- `--unregister-unavailable-after` sets the grace period. Monitor unregisters a worker when all ranks remain unhealthy with no reported load throughout the grace period and the final probe confirms unavailability. The default is `1800` seconds without `--router-config` and `0` (disabled) for a JSON configuration.
- A missing `load` field counts as zero. The final `GET /v1/models` probe treats connection failures, connect or read timeouts and remote protocol errors as unavailability. An HTTP response such as `401` or `503` alone does not trigger removal. Worker recovery, re-registration, or failed registry collection resets the timer.

Run `bash scripts/router.sh` with a compatible `sglang_router` runtime exposing `RouterArgs` to start a local SGLang Router. The default API port is `2730` and the metrics port is `29000`.
