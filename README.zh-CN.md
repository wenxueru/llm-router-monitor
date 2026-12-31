<p align="center">
  <img src="docs/images/logo.svg" alt="" width="56">
</p>
<h1 align="center">LLM Router Monitor</h1>
<p align="center">按 Router、模型和 Worker 对比推理吞吐量、排队请求数和延迟。</p>

<p align="center">
  <a href="https://pypi.org/project/llm-router-monitor/"><img alt="PyPI 版本" src="https://img.shields.io/pypi/v/llm-router-monitor?color=315ee2"></a>
  <a href="pyproject.toml"><img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-315ee2"></a>
  <a href="LICENSE"><img alt="Apache License 2.0" src="https://img.shields.io/badge/license-Apache--2.0-008f79"></a>
</p>
<p align="center">
  <a href="README.md">English</a> ·
  <a href="#快速开始">快速开始</a> ·
  <a href="docs/guide.zh-CN.md">使用指南</a> ·
  <a href="docs/guide.zh-CN.md#vs-code">VS Code</a> ·
  <a href="docs/architecture.zh-CN.md">架构说明</a>
</p>

![展开 East 查看 Atlas-8B 及其 Worker，下方对比两个 Router 最近三小时的推理趋势。](docs/images/dashboard.zh-CN.jpg)

*图中使用模拟数据。4 台 Worker 都健康，但 9 个排队请求全部集中在 **East → Atlas-8B → gpu-02**。*

## 快速开始

使用 Python 3.10 或更高版本，确认推理服务已开启指标接口。以 SGLang 为例，将下面的 URL 换成 Router 的基础地址。

```bash
python -m pip install llm-router-monitor
rmon http://127.0.0.1:2730 --unregister-unavailable-after 0
```

打开 [localhost:8899](http://localhost:8899/)。默认每 2 秒采集一次，趋势图显示最近 3 小时。历史数据保存在内存中，无需部署 Prometheus。

> 看板监听 `0.0.0.0:8899`，请限制访问来源。
>
> 示例已关闭 [SGLang Worker 自动注销](docs/guide.zh-CN.md#注册清理)。省略该参数时，若某台 Worker 的所有 rank 连续 30 分钟不健康、无负载，且最终探测确认无法连接，`rmon` 会将其注销。

| 场景 | 用法 |
| --- | --- |
| 独立 vLLM 引擎 | 运行 `rmon http://127.0.0.1:8000`。若 `/metrics` 需要认证，请[同时配置两个密钥变量](docs/guide.zh-CN.md#支持的-router)。 |
| 只看终端 | 在上述任一 `rmon` 命令末尾加上 `--web-port 0`。 |
| VS Code | 在本机安装[对应版本的 VSIX](https://github.com/wenxueru/llm-router-monitor/releases)，运行 **LLM Router Monitor: Open Dashboard**，输入本机端口或转发后的本地端口。 |

## 多 Router

将服务地址保存到 `routers.local.json`。每个名称对应「Worker 集群」里可展开的一行。

```json
{
  "East": { "endpoint": "http://east.example:2730" },
  "West": { "endpoint": "http://west.example:2730" }
}
```

```bash
rmon --router-config routers.local.json
```

各 Router 共用一个看板，凭据、采集间隔和历史数据相互独立。[JSON 配置](docs/guide.zh-CN.md#多-router)默认关闭 Worker 维护操作。

## 排查推理变慢的原因

- **定位排队的 Worker。** 按「排队」降序排列。展开 Router，对比各模型的排队总数，再查看模型下排队最多的 Worker。
- **对比延迟。** 放大[排队高峰](docs/guide.zh-CN.md#对比两次排队高峰)，移动光标，对照同一时刻的吞吐量、首 token 延迟和 token 生成间隔。
- **检查上报情况。** 将鼠标悬停在「健康」列的数值上，区分 rank 异常和[指标缺失](docs/guide.zh-CN.md#指标缺失时如何排查)。

## 支持的服务

| 服务 | 指标来源 |
| --- | --- |
| SGLang、vLLM、vLLM Production Stack | 推理引擎指标。SGLang 还提供注册信息和 rank 健康状态。 |
| LiteLLM、NVIDIA Dynamo | 按部署查看网关或前端服务指标 |
| Envoy、NGINX Plus、Traefik | 通过管理接口、exporter 或健康检查发现上游服务 |
| NGINX OSS、HAProxy、Kong、Ray Serve | 代理指标。可重复使用 `--worker` 指定多个推理引擎。 |

[接入指南](docs/guide.zh-CN.md#支持的-router) · [HTTP 接口](docs/guide.zh-CN.md#http-接口) · [Prometheus 持久历史](docs/guide.zh-CN.md#prometheus-持久历史) · [本地开发](docs/architecture.zh-CN.md#本地开发) · [反馈问题](https://github.com/wenxueru/llm-router-monitor/issues)

## 许可证

项目采用 [Apache 2.0](LICENSE)。看板内嵌 Apache ECharts（Apache-2.0）、d3 和 ZRender（BSD-3-Clause），以及 tslib（0BSD）。
