# Router Monitor 架构

[English](architecture.md)

Monitor 通过 HTTP 采集 Router 和 worker 的指标。每个 Router 有独立的配置、凭据、采集循环和状态。各目标共享一个 Monitor 进程、Web 端口和 Prometheus 历史连接。

## 软件架构

```mermaid
flowchart TB
    browser["浏览器 · ECharts"]
    terminal["终端"]
    router["Router"]
    workers["推理 worker"]
    prometheus["Prometheus · 可选"]

    subgraph monitor["Router Monitor · Python 进程"]
        app["MonitorApplication<br/>配置与生命周期"]
        target["RouterTarget<br/>单 Router 生命周期"]
        collect["RouterCollector<br/>Router 适配、worker 指标与聚合"]
        store["SnapshotStore<br/>当前快照与近期历史"]
        web["Web 面板 · FastAPI 和 Jinja2"]
        rich["终端视图 · Rich"]
        history["Prometheus 指标导出与历史"]
        keepalive["KeepaliveControl · 保活"]
        maintenance["AutoUnregister · 注册清理"]

        app -->|每个 Router 运行一个目标| target
        app -->|配置 Web 端口时启动| web
        target -->|运行采集| collect
        target -->|发布采集结果| store
        target -->|单目标模式下刷新| rich
        store -->|实时数据与近期样本| web
        store -->|提供待导出样本| history
        web -->|读取持久历史| history
        collect -->|核对注册记录| maintenance
        target -->|启动和关闭| keepalive
        web -->|更新配置| keepalive
        store -->|提供 worker 观测| keepalive
        keepalive -->|发布调度状态| store
    end

    browser -->|"GET /、/data、/fleet、/history"| web
    rich -->|展示实时指标| terminal
    collect -->|读取指标与注册记录| router
    collect -->|读取模型名与指标| workers
    maintenance -->|注销 worker| router
    maintenance -->|探测| workers
    keepalive -->|自适应模式读取推理计数| router
    keepalive -->|发出保活请求| workers
    prometheus -->|"抓取 /metrics"| web
    history -->|查询已存样本| prometheus
```

## 模块职责

| 模块 | 代码 | 职责 |
| --- | --- | --- |
| 入口和配置 | `cli.py`、`config.py`、`app.py` | 解析启动配置，启动各目标和界面。 |
| 生命周期与状态 | `target.py`、`state.py` | `RouterTarget` 管理单个目标的采集和保活。`SnapshotStore` 保存实时状态、近期样本和保活状态。 |
| 采集 | `collection/` | `RouterSource` 适配各类 Router 的指标和注册记录。`WorkerMetricsCollector` 查询 worker 的模型和指标。`RouterCollector` 汇总结果。 |
| 维护 | `maintenance/` | `KeepaliveControl` 应用配置并管理保活调度。`AutoUnregister` 清理模型不匹配或持续不可用的注册记录。 |
| 接口与展示 | `presentation/`、`templates/` | 提供 Web、JSON 和终端界面，导出 Prometheus 指标并查询历史。 |

## 运行流程

1. 并行读取 Router 指标和注册记录，再读取 worker 模型和推理指标。采集器生成 worker 明细及模型汇总，按目标发布到 `SnapshotStore`。
2. 浏览器轮询 `/fleet` 获取所有 Router 的快照，按各自的采样间隔从 `/history?router=NAME` 加载历史。后续刷新从快照追加采样，漏采时从历史接口补齐。单目标模式使用 `/data` 获取快照，同时更新终端。
3. Prometheus 用采集时间戳保存 `/metrics` 的样本。导出包含采集标记和已有的指标值，包括零值。`/history` 按时间合并 Prometheus 样本和近期本地数据。
4. 自适应保活单独轮询推理计数，热更新时延续静默期。模型不匹配清理使用 worker 直接报告的模型名。

直连 Worker 的 `GET /metrics` 请求超时、连接失败、响应无法解析或缺少引擎指标时，采集器会等待 150 毫秒后重试一次，重试超时上限为 1 秒。HTTP 408、429、500、502、503、504 也会触发重试，除非响应带有 `Retry-After`。本轮缺失的指标不会用旧值填补。SGLang 的 `/v1/loads` 负载数据单独统计。

保活模式和注册清理参数见 [SGLang worker 维护](guide.zh-CN.md#sglang-worker-维护)。

本机和 SSH 转发入口可以修改设置。公开面板时，在反向代理仅放行 `GET /settings/keepalive`。

## 从共享文件读取 Worker 指标

无法通过 HTTP 直连 Worker 时，可以在自定义 Python 采集器中用 `WorkerSnapshot` 读取共享文件。写入端将 JSON 对象用 gzip 压缩。对象中的 `sid` 是会话 ID，`at` 是以秒为单位的 Unix 时间戳。`models` 和 `metrics` 都以 Worker 基础 URL 为键，分别保存模型 ID 和 Prometheus 指标原文。

```python
from pathlib import Path
from threading import Event

from router_monitor.collection.snapshot import WorkerSnapshot

stop = Event()
source = WorkerSnapshot(Path("workers.json.gz"), session_id="run-1", models={"http://worker:8000": "alpha"}, stop=stop)
metrics = source.read(["http://worker:8000"])
```

每轮调用一次 `read`，传入需要采集的 Worker 地址。采集器以本轮开始时的模型配置为准，只返回模型匹配的 Worker 地址和指标原文。即使结果为空，也要用它替换上一轮数据。

采集器会跳过其他会话的快照。默认情况下，生成已满 24 秒或时间戳超前本机至少 5 秒的快照也会被跳过。文件读取或解码失败时最多重试 4 次，累计等待 1.35 秒。调用 `stop.set()` 可中断等待。

## 本地开发

安装 Python 3.10 或更高版本以及 Node.js 后，在仓库根目录运行以下命令。

```bash
python -m pip install -e '.[dev]'
python -m unittest discover -s tests
ruff check .
ruff format --check router_monitor tests
python -m build
```

[反馈问题](https://github.com/wenxueru/llm-router-monitor/issues)时，请附上 Router 类型、监控工具版本和最小复现步骤，并移除日志和配置中的凭据。
