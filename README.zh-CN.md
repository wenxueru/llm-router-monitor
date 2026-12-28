<p align="center">
  <img src="docs/images/logo.svg" alt="" width="72">
</p>
<h1 align="center">LLM Router Monitor</h1>
<p align="center">实时监控大模型推理的吞吐量、排队和延迟，从 Router 追踪到模型与 Worker。</p>

<p align="center">
  <a href="https://pypi.org/project/llm-router-monitor/"><img alt="PyPI" src="https://img.shields.io/pypi/v/llm-router-monitor?color=3478c8"></a>
  <a href="pyproject.toml"><img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-3478c8"></a>
  <a href="LICENSE"><img alt="Apache License 2.0" src="https://img.shields.io/badge/license-Apache--2.0-16816b"></a>
</p>
<p align="center">
  <a href="README.md">English</a> ·
  <a href="#快速开始">快速开始</a> ·
  <a href="docs/guide.zh-CN.md">使用指南</a> ·
  <a href="docs/architecture.zh-CN.md">架构说明</a>
</p>

![两个模型、四个 Worker 的实时指标，以及同步缩放的吞吐量和排队趋势图，使用模拟数据](docs/images/dashboard.jpg)

## 快速开始

准备 Python 3.10 或更高版本，确认正在运行的 Router 或推理引擎已开启指标接口。将下方地址换成服务的**基础地址**。

```bash
python -m pip install llm-router-monitor
rmon http://127.0.0.1:2730 --unregister-unavailable-after 0
```

打开 [localhost:8899](http://localhost:8899/)。`rmon` 默认每 2 秒采集一次，历史数据保存在内存中，无需部署 Prometheus。

> 面板监听 `0.0.0.0:8899`，请限制访问来源。
>
> 示例已关闭 SGLang Worker 自动注销。直接传入 URL 并省略该参数时，如果某个 Worker 的所有 rank 持续 30 分钟不健康且空闲，并且最终探测失败，监控服务会注销该 Worker。

只看终端时，在命令末尾加上 `--web-port 0`。运行 `rmon --help` 查看全部参数。`rmon` 的完整命令名为 `llm-router-monitor`。

## 排查推理变慢的原因

1. **找到受影响的模型。** 拖动「排队请求」图底部滑块的两端，放大高峰时段，其他图表会同步缩放。对照首 token 延迟（TTFT）、token 生成间隔（ITL）和吞吐量的变化。
2. **对比各个 Worker。** 展开模型，按排队请求数或 KV 缓存占用率排序。筛选明细时，模型总计保持不变。将鼠标悬停在带虚线下划线的数值上，可以看到有多少个 Worker 上报了这项指标。
3. **检查负载分布。** 点击 Worker 地址，查看引擎上报的数据并行（DP）rank 明细，判断请求是否集中在少数 rank 上。

[查看排队高峰示例](docs/guide.zh-CN.md#对比两次排队高峰) · [查阅 HTTP 接口](docs/guide.zh-CN.md#http-接口)

## 支持的 Router

| 部署方式 | 指标来源 |
| --- | --- |
| SGLang | Router 注册信息、rank 健康状态和 Worker 推理指标 |
| vLLM、vLLM Production Stack | 直接采集引擎指标，或从 Router 指标标签发现 Worker |
| LiteLLM、NVIDIA Dynamo | 按部署查看网关或前端服务指标 |
| Envoy、NGINX Plus、Traefik | 通过管理接口、exporter 或健康检查发现上游服务 |
| NGINX OSS、HAProxy、Kong、Ray Serve | 采集代理指标，按引擎重复传入 `--worker` 可补充推理指标 |

指标接口使用独立端口时，通过 `--metrics-url` 指定完整地址。直接传入 URL 时，`ROUTER_API_KEY` 用于访问 Router，`WORKER_API_KEY` 用于访问所有 Worker，包括自动发现的地址。[查看接入示例和自动发现条件](docs/guide.zh-CN.md#支持的-router)

## 多 Router

将以下配置保存为 `routers.local.json`，替换示例中的服务地址。每个键名对应「Worker 集群」中的一行。可同时展开多个 Router，对比模型和 Worker。

```json
{
  "Production": { "endpoint": "http://router.example:2730" },
  "Staging": { "endpoint": "http://staging.example:8000", "interval": 5 }
}
```

```bash
rmon --router-config routers.local.json
```

各 Router 独立采集，分别管理凭据和历史数据，共用一个 Web 端口。JSON 配置默认关闭 Worker 维护操作。[查看多 Router 配置](docs/guide.zh-CN.md#多-router)

## 运维

- **[Prometheus 持久历史](docs/guide.zh-CN.md#prometheus-持久历史)** 通过 `/metrics` 抓取全部 Router 的指标，在监控服务重启后继续查询历史数据。
- **[SGLang Worker 维护](docs/guide.zh-CN.md#sglang-worker-维护)** 为指定模型发送保活请求，或配置注册清理规则。保活会产生推理流量，默认关闭。

## 本地开发

在仓库根目录安装开发依赖并运行检查。前端测试还需要 Node.js。

```bash
python -m pip install -e '.[dev]'
python -m unittest discover -s tests
ruff check .
ruff format --check router_monitor tests
python -m build
```

采集流程和模块职责见[架构说明](docs/architecture.zh-CN.md)。[反馈问题](https://github.com/wenxueru/llm-router-monitor/issues)时，请附上 Router 类型、监控工具版本和最小复现步骤，并移除凭据。

## 许可证

项目采用 [Apache License 2.0](LICENSE)。面板内嵌 Apache ECharts（Apache-2.0）、d3 和 ZRender（BSD-3-Clause），以及 tslib（0BSD）。
