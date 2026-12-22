# LLM Router Monitor 使用指南

[返回首页](../README.zh-CN.md) · [English](guide.md)

[连接参数](#连接参数) · [多 Router](#多-router) · [支持的 Router](#支持的-router) · [查看面板](#查看面板) · [HTTP 接口](#http-接口) · [Prometheus 持久历史](#prometheus-持久历史) · [SGLang Worker 维护](#sglang-worker-维护)

## 连接参数

先启用推理服务的指标接口，再将服务的基础地址传给 `rmon`。如果指标在独立端口，使用 `--metrics-url` 指定完整地址。

```bash
rmon http://127.0.0.1:2730 --metrics-url http://127.0.0.1:29000/metrics --unregister-unavailable-after 0
```

这个示例关闭了 SGLang 不可用 Worker 的自动注销。直接传入 URL 时，默认宽限期为 30 分钟。使用 JSON 配置时，默认关闭自动注销。详见[注册清理](#注册清理)。

| 参数 | 用途 |
| --- | --- |
| `--router-config 文件` | 命名 Router 的 JSON 配置 |
| `--metrics-url URL` | Prometheus 或 NGINX `stub_status` 地址 |
| `--admin-url URL` | 独立管理接口地址 |
| `--worker URL` | 添加 Worker，可重复传入 |
| `--router-type TYPE` | 手动指定 Router 类型 |
| `--web-port PORT` | 面板端口，默认 `8899`。设为 `0` 时仅显示终端界面 |
| `--interval 秒数` | 采集间隔，默认 `2` 秒 |
| `--history-window 分钟数` | 每次打开页面的初始窗口，默认 `120` 分钟（2 小时） |

面板监听 `0.0.0.0`，请限制访问来源。Router 认证使用 `ROUTER_API_KEY`，Worker 认证使用 `WORKER_API_KEY`。位置参数 URL 优先于 `--router-url` 和 `ROUTER_URL`。

## 多 Router

将 Router 配置写入 `routers.local.json`，以面板上的显示名称为键。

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
rmon --router-config routers.local.json --web-port 8899 --history-window 120
```

- 每个目标填写 HTTP(S) `endpoint`，用 `api_key` 和 `worker_api_key` 分别配置 Router 和 Worker 的凭据。可选字段还包括 `router_type`、`worker_urls`、`metrics_endpoint`、`admin_url` 和 `interval`。
- 所有目标共享 Web 端口、初始历史窗口和 Prometheus 历史配置。多 Router 模式需要启用 Web 端口。
- 各目标独立采集。可通过 `/?router=gateway` 直接打开示例中第二个 Router 的面板。
- 默认关闭维护操作。按目标配置 `keepalive`、`keepalive_unconditional`、`auto_unregister` 或 `unregister_unavailable_after`。参数见 [SGLang Worker 维护](#sglang-worker-维护)。
- `routers.local.json` 由 Git 忽略。

## 支持的 Router

开启 Router 指标接口或 exporter 以采集指标。

| Router | 发现方式与指标 |
| --- | --- |
| SGLang | `/workers` 提供注册、rank 健康和负载。推理指标从 Worker 采集 |
| vLLM Production Stack | 从 Router 指标标签发现 Worker |
| 独立 vLLM | 即使设置了 `--metrics-url`，Worker 指标仍从 `<基础地址>/metrics` 采集。需要认证时设置 `WORKER_API_KEY`。 |
| [LiteLLM](https://docs.litellm.ai/docs/proxy/prometheus) | `/model/info` 和部署指标。开启 Prometheus callback |
| NVIDIA Dynamo | 模型部署与前端指标 |
| Envoy | 管理接口 `/clusters?format=json` 及上游指标 |
| NGINX Plus | Prometheus exporter 提供的上游信息 |
| Traefik | 健康检查提供的上游信息 |
| NGINX OSS | `stub_status` 请求计数或 exporter 指标。用 `--worker` 指定引擎 |
| HAProxy、Kong、Ray Serve | 代理指标。用 `--worker` 指定引擎 |
| 其他代理 | 通过 `--worker` 指定 SGLang/vLLM 引擎 |

使用 `stub_status` 统计请求速率时，在 JSON 中设置 `metrics_endpoint`，或在命令行直接传入 `--metrics-url`。用 `worker_urls` 或 `--worker` 配置推理指标的来源。

**设置 Worker 密钥前，请先核对自动发现的地址。** 监控服务会向自动发现和手动配置的 Worker 发送同一把密钥。Envoy 和 NGINX Plus 自动发现的地址可能使用 HTTP。即使用 `--worker` 添加 HTTPS 地址，原 HTTP 地址仍会被访问。

接入 LiteLLM 或 Dynamo 时，手动指定 Worker 会将面板从部署指标切换到这些 Worker 的指标。

通过独立管理端口监控 Envoy。

```bash
rmon http://127.0.0.1:8080 \
  --admin-url http://127.0.0.1:9901 \
  --metrics-url http://127.0.0.1:9901/stats/prometheus
```

通过 exporter 采集 Router 指标，并指定 Worker 地址。

```bash
rmon http://127.0.0.1:8080 \
  --metrics-url http://127.0.0.1:9113/metrics \
  --worker http://worker-a:8000 --worker http://worker-b:8000
```

## 查看面板

- 在右上角切换 Router。超过三个或名称较长时，点击当前名称展开菜单。将鼠标悬停在更新时间上可查看快照距今多久。
- 点击模型名可折叠或展开 Worker 明细。筛选明细不会改变模型总计。排队时长和 KV/SWA 取最大值。带虚线下划线的数值只有部分 Worker 上报，悬停可查看上报数量。
- 拖动图表标题可调整顺序。拖动右下角可统一调整图表宽度，列数随可用空间变化。双击右下角恢复默认宽度。浏览器会记住布局和折叠的模型。
- 图表显示所选时间窗口内有观测的模型，包含零值。各图同步缩放，点击图例可切换模型的显示状态。
- TTFT 和 ITL 图连接有效观测点。其他图表以虚线连接 30 秒以内的缺测区间。采集中断或模型不可用时，线段在对应区间断开。
- 点击 × 收起当前提示。提示内容变化、异常再次发生或页面刷新时，提示重新显示。

### 指标与历史

- TTFT 和 ITL 均值按两次采样之间新增的观测次数加权。
- 「前缀缓存」卡片和模型汇总行按 60 秒内的 token 数计算加权命中率。Worker 行中用斜线分隔的多个数值表示各个数据并行（DP）rank 的批次缓存命中率。
- Worker 模型查询失败时，面板使用该主机受管注册记录中唯一明确的模型名。名称缺失或冲突时归入「未知模型」，并显示已采集的指标。
- 默认使用内存历史。跨重启查询已抓取的样本需配置 [Prometheus 持久历史](#prometheus-持久历史)。

### 面板设置

- **显示**可调整当前页面的历史窗口。浏览器保存此处设置的刷新频率、语言和主题。
- **保活**可在本机或通过端口转发修改。点击**应用**更新所选 Router 的运行配置。Monitor 重启时加载启动配置。

### 对比两次排队高峰

![两个模型的吞吐量、排队和延迟趋势，使用模拟数据](images/trends.jpg)

图中 Nova-32B 的排队请求在 14:05 左右增多，Atlas-8B 则在 14:06 左右出现高峰。放大任意一张图，其他图表会同步缩放，便于对照同一时段的首 token 延迟和待预填充计算量。

### 指标缺失时如何排查

| 现象 | 排查方法 |
| --- | --- |
| 只有部分连接可用 | 查看提示，区分指标接口和注册表故障。在运行 `rmon` 的机器上检查对应地址和凭据。 |
| 能看到代理请求数，但 Worker 列表为空 | 对照上方的自动发现条件。代理不支持发现时，为每个推理引擎传入一次 `--worker`。 |
| 延迟显示为 `—` | 计算 TTFT 和 ITL 需要连续两次有效采样，且观测次数有增加。悬停在「TTFT 均值」卡片上可查看 TTFT 上报情况。模型汇总行中带虚线下划线的数值也可悬停查看上报数量。 |

## HTTP 接口

按名称查询可用 `/data?router=inference` 或 `/history?n=100&router=inference`。省略名称时默认查询第一个 Router。`/metrics` 始终覆盖全部目标。

| 接口 | 内容 |
| --- | --- |
| `/data` | Router 信息、汇总、Worker 明细与分模型指标 |
| `/history?n=100` | 包含 `at`（Unix 秒）和 `by_model` 的历史采样 |
| `/metrics` | 所有 Router 目标的带时间戳模型指标 |

## Prometheus 持久历史

为每个 Monitor 配置独立的 Prometheus 抓取任务。`/metrics` 提供带采集时间戳的模型指标。

```yaml
scrape_configs:
  - job_name: router-monitor
    scrape_interval: 2s
    honor_timestamps: true
    static_configs:
      - targets: ["monitor.example:8899"]
```

开启 `honor_timestamps`，并将抓取间隔设为各目标的最短采集间隔或更短。

```bash
rmon http://router.example:2730 --unregister-unavailable-after 0 \
  --history-prometheus-url http://prometheus.example:9090
```

| 参数 | 默认值 | 用途 |
| --- | --- | --- |
| `--history-prometheus-url` | 未设置 | Prometheus 基础地址，启用持久历史查询 |
| `--history-prometheus-job` | `router-monitor` | Prometheus 抓取任务名 |
| `--history-prometheus-lookback-hours` | `24` | 历史查询的最大时长，单位为小时 |

启用 Web 端口后，可在单 Router 和多 Router 模式下使用这些参数。

- `/history` 合并 Prometheus 样本与近期本地数据。Prometheus 的保留策略决定样本保存时间。查询失败时 `/history` 返回 `503`。
- 在 Grafana 或 PromQL 中按 `router` 和 `model` 标签筛选指标，例如 `router_monitor_model_tps{job="router-monitor"}`。

## SGLang Worker 维护

### 保活

保活直接向 SGLang Worker 发送模拟请求，默认关闭。可在 **设置 → 保活** 或启动时选择模式。

| 模式 | 启动参数 | 调度行为 |
| --- | --- | --- |
| 自适应 | `--keepalive` | 分轮向空闲 Worker 发送请求。检测到推理流量时取消，等待 5 秒无推理流量且 Worker 空闲后恢复。 |
| 无条件 | `--keepalive-unconditional` | 每个请求成功后立即补位，失败则单独重试。有推理流量时照常运行。 |

多 Router 配置中，设 `"keepalive": true` 启用自适应模式，或设 `"keepalive_unconditional": true` 启用无条件模式。

#### 模型选择

默认选择所有已识别模型。在 **设置 → 保活** 中选择 **仅选中的模型** 后，可勾选当前有可用 Worker 的模型。取消全部勾选即可暂停请求。

启动时可重复传入 `--keepalive-model` 选择多个模型。

```bash
rmon http://127.0.0.1:2730 --keepalive-unconditional --unregister-unavailable-after 0 \
  --keepalive-model model-a --keepalive-model model-b
```

多 Router 配置和 API 都支持 `keepalive_models`。传入模型名列表可指定模型，`null` 选择所有已识别模型，`[]` 暂停请求。旧 JSON 字段 `keepalive_model` 和单 Router 模式下的环境变量 `KEEPALIVE_MODEL` 均可指定单个模型。

通过 `localhost` 或 `127.0.0.1` 调用 `GET /settings/keepalive` 读取当前配置。如果 `editable` 为 `true`，修改返回的 `settings` 对象，将完整的对象作为请求体提交到 `PUT /settings/keepalive`。操作命名 Router 时，两次请求都要带上相同的查询参数，例如 `?router=inference`。

#### 参数调整

自适应模式在 Router 指标缺失或 Worker 观测过期时暂停。失败后按轮指数退避。`/data` 的 `keepalive` 字段记录运行状态、在途数、发出数和取消数。

| 参数 | 默认值 | 用途 |
| --- | --- | --- |
| `--keepalive-concurrency` | `8` | 单 Worker 并发上限 |
| `--keepalive-interval` | `5` | 自适应模式一轮结束后的等待时间，或无条件模式单请求失败后的重试间隔（秒） |
| `--keepalive-traffic-poll-interval` | `1` | 自适应模式检测推理流量的间隔，单位为秒 |
| `--keepalive-max-interval` | `60` | 自适应模式失败后的最大退避秒数 |
| `--keepalive-prompt-words` | `512` | 合成上下文词数上限，随机长度为上限的八分之一至上限 |
| `--keepalive-min-tokens` | `0` | 生成 token 下限，`0` 使用 Worker 默认值 |
| `--keepalive-max-tokens` | `64` | 生成预算上限，随机预算的下界为上限四分之一与生成下限的较大值 |

并发上限按 Worker 计算。使用默认值 8 时，3 个符合条件的 Worker 最多同时处理 24 个请求。Monitor 接受并忽略旧参数 `--keepalive-total-concurrency` 和 JSON 字段 `keepalive_total_concurrency`。

随机长度和预算下界向下取整，最小为 1。

### 注册清理

- `--auto-unregister` 默认关闭。开启后，如果某个已注册模型与 `GET /v1/models` 返回的第一个模型 ID 不符，监控服务可能立即注销整台 Worker 主机及其全部 DP rank。这项检查会跳过宽限期和最终探测。
- `--unregister-unavailable-after` 设置不可用宽限期。所有 rank 持续不健康且空闲超过宽限期，并且复查判定主机不可用时，Monitor 注销注册记录。直接传入 URL 时默认 `1800` 秒，使用 JSON 配置时默认 `0` 秒（关闭）。
- 最终探测会请求 `GET /v1/models`。连接失败、连接或读取超时、远端协议异常会被判定为不可用。仅收到 `401` 或 `503` 等 HTTP 响应不会触发注销。Worker 恢复、重新注册或注册表采集失败时，重新计算宽限期。

本地启动 SGLang Router 需要提供 `RouterArgs` 的兼容 `sglang_router`。运行 `bash scripts/router.sh`，API 默认端口为 `2730`，指标端口为 `29000`。
