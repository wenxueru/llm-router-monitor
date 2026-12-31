# LLM Router Monitor 使用指南

[返回首页](../README.zh-CN.md) · [English](guide.md)

[连接参数](#连接参数) · [多 Router](#多-router) · [支持的 Router](#支持的-router) · [查看面板](#查看面板) · [HTTP 接口](#http-接口) · [Prometheus 持久历史](#prometheus-持久历史) · [SGLang Worker 维护](#sglang-worker-维护)

## 连接参数

先启用推理服务的指标接口，再将服务的基础地址传给 `rmon`。如果指标在独立端口，使用 `--metrics-url` 指定完整地址。

```bash
rmon http://127.0.0.1:2730 --metrics-url http://127.0.0.1:29000/metrics --unregister-unavailable-after 0
```

这个示例关闭了 SGLang 不可用 Worker 的自动注销。不使用 `--router-config` 时，默认宽限期为 30 分钟。使用 JSON 配置时，默认关闭自动注销。详见[注册清理](#注册清理)。

| 参数 | 用途 |
| --- | --- |
| `--router-config 文件` | 命名 Router 的 JSON 配置 |
| `--metrics-url URL` | Prometheus 或 NGINX `stub_status` 地址 |
| `--admin-url URL` | 独立管理接口地址 |
| `--worker URL` | 添加 Worker，可重复传入 |
| `--router-type TYPE` | 手动指定 Router 类型 |
| `--web-port PORT` | 面板端口，默认 `8899`。设为 `0` 时仅显示终端界面，不能同时使用 `--router-config` 或 Prometheus 历史查询 |
| `--interval 秒数` | 采集间隔，默认 `2` 秒 |
| `--history-window 分钟数` | 每次打开页面的初始窗口，默认 `180` 分钟（3 小时） |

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
rmon --router-config routers.local.json --web-port 8899
```

- 每个目标填写 HTTP(S) `endpoint`，用 `api_key` 和 `worker_api_key` 分别配置 Router 和 Worker 的凭据。可选字段还包括 `router_type`、`worker_urls`、`metrics_endpoint`、`admin_url` 和 `interval`。
- 所有目标共享 Web 端口、初始历史窗口和 Prometheus 历史配置。多 Router 模式需要启用 Web 端口。
- 各目标独立采集。可通过 `/?router=gateway` 展开示例中的第二个 Router，并在保活设置中预选它。
- 默认关闭维护操作。按目标配置 `keepalive`、`keepalive_unconditional`、`auto_unregister` 或 `unregister_unavailable_after`。参数见 [SGLang Worker 维护](#sglang-worker-维护)。
- 本仓库只忽略根目录下的 `routers.local.json`。请勿提交包含凭据的配置文件。

## 支持的 Router

开启 Router 指标接口或 exporter 以采集指标。

| Router | 发现方式与指标 |
| --- | --- |
| SGLang | `/workers` 提供注册、rank 健康和负载。推理指标从 Worker 采集 |
| vLLM Production Stack | 从 Router 指标标签发现 Worker |
| 独立 vLLM | 即使设置了 `--metrics-url`，Worker 指标仍从 `<基础地址>/metrics` 采集。若 `/metrics` 需要认证，设置 `ROUTER_API_KEY` 用于发现引擎，设置 `WORKER_API_KEY` 用于采集指标。JSON 配置中对应 `api_key` 和 `worker_api_key`。 |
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

- 配置多个 Router 时，「Worker 集群」默认显示各 Router 的汇总和地址（主机名或 IP 加端口）。点击名称可展开模型和 Worker，支持同时展开多个 Router。点击表头可同时排序 Router 汇总行和各模型下的 Worker。只有一个 Router 时，直接显示模型。
- 页头统计本轮成功上报 Worker 注册表的 Router。请求速率单独汇总未过期的流量数据，包括没有注册表的网关。展开或筛选明细不影响汇总。
- 「刷新延迟」表示页面未及时拿到新快照。「采集超时」表示快照到达页面时就已过期。「采集缺失」表示部分数据未取得。缺测的 Worker 单独计数，只有当前采样确认异常的 Worker 才计入「服务异常」。
- 「状态校验失败」或「正在重试」时，汇总会排除该路由上次采集的 Worker 数据。多 Router 看板可悬停或聚焦状态查看采样时间，单 Router 看板可查看页头时间。
- 「注册表不可用」表示本轮未取得有效的注册表。如果同一部署还有可用的旧样本，多 Router 看板会标出「上次采样」和时间。Worker 汇总最多沿用该样本 30 秒或三个采样周期，取较长者。超时后该行提示过期，汇总排除旧值。历史曲线、Prometheus 导出和保活只使用实际采样。
- 如果有已注册的 Rank 数，健康比例以该数为分母，缺测的 Rank 另行标注。即使 Worker 指标已过期，只要 Router 仍能上报 Rank 健康数和负载，该行就会继续显示这两项实时数据。
- 展开 Router 后，每个模型各占一行，即使只有一个模型也会单独显示。展开或折叠模型即可显示或隐藏其 Worker。
- 按 Router、模型或 Worker 搜索时，表格会自动展开匹配项。存在多个模型或多种 Worker 状态时，搜索框旁会出现筛选按钮。点击已选条件即可移除。清空搜索和筛选后，表格恢复原来的折叠状态。
- 筛选明细不会改变 Router 和模型总计。排队时长和 KV/SWA 取最大值。带虚线下划线的数值只有部分 Worker 上报，悬停可查看上报数量。
- SGLang 的「健康」统计 rank 正常且没有计算慢或卡住的 Worker。鼠标悬停或用键盘聚焦健康数字，可查看 rank 健康数和指标上报情况。
- 拖动图表标题可调整顺序。拖动右下角可统一调整图表宽度，列数随可用空间变化。双击右下角恢复默认宽度。浏览器会记住布局和折叠的模型。
- 「推理趋势」同时展示所有 Router，每个模型在每个 Router 上独立绘制，各图同步缩放，双击绘图区可重置缩放。悬停时，各图的竖线对齐到同一时刻。图中只有一条曲线且没有单独的图例时，右上角显示该时刻的读数，移开鼠标后恢复最新值。没有采样的图表保留原位，标注「当前时段无数据」。零值正常绘制。
- Router 与模型一一对应时，图例只显示 Router 名，悬停可查看模型名。鼠标悬停或用键盘聚焦图例名称时，所有图表会同步高亮对应曲线。点击色块可为模型选色，浏览器会记住设置。「重置颜色」恢复图例中各模型的默认配色。同名模型跨 Router 共用颜色。线型每 8 个 Router 循环一次，曲线重叠时可按 Router 名区分。点击图例中的名称可在所有图表中隐藏或显示对应曲线。
- TTFT 和 ITL 图连接有效观测点。其他图表以虚线连接 30 秒以内的缺测区间。采集中断或模型不可用时，线段在对应区间断开。
- 点击 × 收起当前提示。提示内容变化、异常再次发生或页面刷新时，提示会重新显示。

### 指标与历史

- TTFT 和 ITL 均值按两次采样之间新增的观测次数加权。
- 「前缀缓存」卡片和模型汇总行按 60 秒内的 token 数计算加权命中率。Worker 行优先显示同一口径的命中率。悬停或展开 Worker 可查看各数据并行（DP）rank 的批次命中率。缺少加权值时，标有 **DP** 的数值显示已上报的批次命中率范围。
- Worker 模型查询失败时，面板使用该主机受管注册记录中唯一明确的模型名。名称缺失或冲突时归入「未知模型」，并显示已采集的指标。
- 默认使用内存历史。跨重启查询已抓取的样本需配置 [Prometheus 持久历史](#prometheus-持久历史)。

### VS Code

1. 在能访问 Router 的主机上[启动监控服务](#连接参数)。使用 Remote SSH 时，在「端口」面板转发看板端口。
2. 从 [GitHub Releases](https://github.com/wenxueru/llm-router-monitor/releases) 下载对应版本的 `.vsix` 文件，在本机 VS Code 运行 **Extensions: Install from VSIX...** 并选择该文件。
3. 运行 **LLM Router Monitor: Open Dashboard**，输入本地端口（默认 `8899`）。使用端口转发时，填写「转发地址」里的本地端口。

看板默认跟随编辑器主题。可在「设置 → 显示 → 主题模式」中选择浅色或深色。浏览器单独保存主题偏好。如需自行打包，请参阅[从源码构建扩展](../vscode/README.md#build-from-source)。

### 面板设置

- 实时指标独立于历史曲线刷新。切回页面时，面板立即请求最新快照。
- 在**显示**中调整时间窗口只影响当前页面，已采集的历史数据会保留。页面默认按各 Router 中最短的采集间隔刷新。浏览器会保存手动设置的刷新间隔、语言和主题。
- 在本机或通过端口转发打开面板后，可在**设置 → 保活**调整 SGLang 保活参数。监控多个 Router 时，先选择目标。点击**应用**只更新该 Router 的运行配置。监控服务重启后恢复启动配置。

### 对比两次排队高峰

![两个模型的吞吐量、排队和延迟趋势，使用模拟数据](images/trends.zh-CN.jpg)

两个模型的排队峰值都是 14 个请求。14:05 左右，Nova-32B 有约 1.16 万个未缓存 token 等待预填充，平均首 token 延迟为 1.3 秒。一分钟后，Atlas-8B 达到峰值，等待预填充的未缓存 token 约有 8,300 个，平均首 token 延迟为 1.1 秒。

拖动「排队请求」图下方滑块的两端，放大任一高峰，其他图表会同步缩放。

### 指标缺失时如何排查

| 现象 | 排查方法 |
| --- | --- |
| 状态校验失败或正在重试 | 采集端尚未确认最新数据，Worker 健康状态未知。常规刷新发现某个 Router 进入「正在重试」时，看板会在 1 秒内复查一次。手动设置刷新间隔后不再额外复查。若提示持续出现，请检查部署心跳和采集日志。 |
| 只有部分连接可用 | 查看提示，区分指标接口和注册表故障。在运行 `rmon` 的机器上检查对应地址和凭据。 |
| 能看到代理请求数，但 Worker 列表为空 | 对照上方的自动发现条件。代理不支持发现时，为每个推理引擎传入一次 `--worker`。 |
| 延迟显示为 `—` | 计算 TTFT 和 ITL 需要连续两次有效采样，且观测次数有增加。悬停在「TTFT 均值」卡片上可查看 TTFT 上报情况。模型汇总行中带虚线下划线的数值也可悬停查看上报数量。 |

## HTTP 接口

按名称查询可用 `/data?router=inference` 或 `/history?n=100&router=inference`。省略名称时默认查询第一个 Router。`/metrics` 始终覆盖全部目标。

| 接口 | 内容 |
| --- | --- |
| `/data` | Router 信息、汇总、Worker 明细与分模型指标 |
| `/fleet` | 按配置顺序返回 Router 名称、采集间隔和本轮快照 `snapshot`。缺测时可另附 `previous` 供显示，过期后仅保留原采样时间和样本年龄 |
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
- `--unregister-unavailable-after` 设置不可用宽限期。若所有 rank 在宽限期内持续不健康且负载为零，最终探测也确认主机不可达，监控服务会注销该 Worker。不使用 `--router-config` 时默认 `1800` 秒，使用 JSON 配置时默认 `0` 秒（关闭）。
- 注册表未提供 `load` 时按零负载处理。最终探测会请求 `GET /v1/models`。连接失败、连接或读取超时、远端协议异常会被判定为不可用。仅收到 `401` 或 `503` 等 HTTP 响应不会触发注销。Worker 恢复、重新注册或注册表采集失败时，重新计算宽限期。

本地启动 SGLang Router 需要提供 `RouterArgs` 的兼容 `sglang_router`。运行 `bash scripts/router.sh`，API 默认端口为 `2730`，指标端口为 `29000`。
