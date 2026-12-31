# Router Monitor architecture

[简体中文](architecture.zh-CN.md)

Monitor collects Router and worker metrics over HTTP. Each Router has its own configuration, credentials, collection loop, and state. Targets share the Monitor process, web port, and Prometheus history connection.

## Software architecture

```mermaid
flowchart TB
    browser["Browser · ECharts"]
    terminal["Terminal"]
    router["Router"]
    workers["Inference workers"]
    prometheus["Prometheus · optional"]

    subgraph monitor["Router Monitor · Python process"]
        app["MonitorApplication<br/>Configuration and lifecycle"]
        target["RouterTarget<br/>Per-Router lifecycle"]
        collect["RouterCollector<br/>Router adapters, worker metrics, aggregation"]
        store["SnapshotStore<br/>Current snapshot and recent history"]
        web["Web dashboard · FastAPI and Jinja2"]
        rich["Terminal view · Rich"]
        history["Prometheus export and history"]
        keepalive["KeepaliveControl · keepalive"]
        maintenance["AutoUnregister · registration cleanup"]

        app -->|runs one per Router| target
        app -->|starts with a web port| web
        target -->|runs collection| collect
        target -->|publishes results| store
        target -->|updates in single-target mode| rich
        store -->|live data and recent samples| web
        store -->|samples to export| history
        web -->|loads persistent history| history
        collect -->|reconciles registrations| maintenance
        target -->|starts and stops| keepalive
        web -->|updates settings| keepalive
        store -->|worker observations| keepalive
        keepalive -->|publishes scheduling state| store
    end

    browser -->|"GET /, /data, /fleet, /history"| web
    rich -->|displays live metrics| terminal
    collect -->|reads metrics and registrations| router
    collect -->|reads model names and metrics| workers
    maintenance -->|deregisters workers| router
    maintenance -->|probes| workers
    keepalive -->|polls inference counters in adaptive mode| router
    keepalive -->|sends synthetic requests| workers
    prometheus -->|"scrapes /metrics"| web
    history -->|queries stored samples| prometheus
```

## Module responsibilities

| Area | Code | Responsibility |
| --- | --- | --- |
| Entry and configuration | `cli.py`, `config.py`, `app.py` | Parse startup settings and run targets and interfaces. |
| Lifecycle and state | `target.py`, `state.py` | `RouterTarget` manages collection and keepalive for one target. `SnapshotStore` holds live data, recent samples, and keepalive status. |
| Collection | `collection/` | `RouterSource` reads metrics and registrations from each Router type. `WorkerMetricsCollector` reads worker models and metrics. `RouterCollector` aggregates the results. |
| Maintenance | `maintenance/` | `KeepaliveControl` applies settings and manages scheduling. `AutoUnregister` removes mismatched or persistently unavailable registrations. |
| Interfaces | `presentation/`, `templates/` | Serve the web, JSON, and terminal interfaces. Export Prometheus metrics and query history. |

## Runtime flows

1. Read Router metrics and registrations concurrently, then fetch worker models and inference metrics. The collector publishes worker details and per-model summaries to the target's `SnapshotStore`.
2. The browser polls `/fleet` for all configured Routers. It loads each Router's history from `/history?router=NAME` using its sampling interval, then appends fresh snapshot points and fetches missed samples as needed. Single-target mode uses `/data` for snapshots and also updates the terminal.
3. Prometheus stores `/metrics` samples with their collection timestamps. Each export includes a collection marker and available metric values, including zeros. `/history` merges Prometheus and recent local samples by timestamp.
4. Adaptive keepalive polls inference counters independently and preserves its quiet period across settings updates. Model mismatch cleanup uses names reported directly by workers.

The collector retries a worker's `GET /metrics` once after 150 ms if the request times out, the connection fails, or the response cannot be parsed or contains no engine samples. It also retries HTTP 408, 429, 500, 502, 503 and 504 unless the response includes `Retry-After`. The retry timeout is capped at one second. Missing metrics stay missing for that poll. SGLang load data from `/v1/loads` is tracked separately.

See [SGLang worker maintenance](guide.md#sglang-worker-maintenance) for modes and cleanup options.

Local and SSH-forwarded dashboards support writes. For a public dashboard, allow only `GET /settings/keepalive` at the reverse proxy.

## Read worker metrics from a shared file

Use `WorkerSnapshot` in a custom Python collector when workers are unreachable over HTTP. The producer writes a gzip-compressed JSON object with a session ID (`sid`), a Unix timestamp in seconds (`at`), and two maps keyed by worker base URL. Store model IDs in `models` and Prometheus text in `metrics`.

```python
from pathlib import Path
from threading import Event

from router_monitor.collection.snapshot import WorkerSnapshot

stop = Event()
source = WorkerSnapshot(Path("workers.json.gz"), session_id="run-1", models={"http://worker:8000": "alpha"}, stop=stop)
metrics = source.read(["http://worker:8000"])
```

Call `read` once per poll with the requested worker URLs. It returns Prometheus text keyed by URL for workers matching the expected models at the start of the poll. Replace the previous map even when the result is empty.

The reader skips snapshots from other sessions. By default, it also skips snapshots at least 24 seconds old or at least 5 seconds ahead of the reader's clock. File and decoding errors trigger up to four retries with 1.35 seconds of total backoff. Call `stop.set()` to interrupt the wait.

## Development

Run these commands from the repository root with Python 3.10+ and Node.js installed.

```bash
python -m pip install -e '.[dev]'
python -m unittest discover -s tests
ruff check .
ruff format --check router_monitor tests
python -m build
```

[Report a bug](https://github.com/wenxueru/llm-router-monitor/issues) with the router type, monitor version, and a minimal reproduction. Remove credentials from logs and configuration files.
