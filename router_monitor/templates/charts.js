function createTrends() {
  const colors = ["--blue", "--green", "--purple", "--amber", "--cyan", "--red"];
  const modelColors = new Map();
  const chartDefs = [
    { id: "throughput", title: "Generation throughput", note: "token/s · 10 s mean", key: "tps" },
    { id: "running", title: "Running requests", note: "Requests", key: "running", integer: true },
    { id: "queue", title: "Queued requests", note: "Requests", key: "waiting", integer: true },
    { id: "ttft", title: "Time to first token", note: "ms · window mean", key: "ttft_mean_ms", latency: true },
    { id: "itl", title: "Inter-token latency", note: "ms · window mean", key: "itl_ms", latency: true },
    { id: "prefill", title: "Queued prefill work", note: "Uncached tokens", key: "prefill_tokens", integer: true },
    { id: "retract", title: "Retraction rate", note: "Events/s", key: "retract_rate" },
    { id: "abort", title: "Abort rate", note: "Events/s", key: "abort_rate" },
    { id: "kv", title: "KV usage", note: "% · worst DP", key: "kv_pct" },
    { id: "swa", title: "SWA usage", note: "% · worst DP", key: "swa_pct" },
    { id: "health", title: "Unhealthy workers", note: "Workers", key: "unhealthy_workers", integer: true },
    { id: "success", title: "Request success rate", note: "% · worst rank", key: "success_pct" },
    { id: "health-unknown", title: "Engine health unknown", note: "Workers", key: "health_missing_workers", integer: true },
    { id: "cache", title: "Token-weighted cache hit", note: "60 s token-weighted", unit: "%", key: "hit_pct" },
    { id: "batch-cache", title: "Batch cache hit", note: "% · worst DP", key: "batch_hit_min_pct" },
  ];
  const renderLayout = createTrendLayout(chartDefs);

  function colorFor(model) {
    if (!modelColors.has(model))
      modelColors.set(
        model,
        colors[modelColors.size % colors.length],
      );
    return modelColors.get(model);
  }

  function chartBase(palette) {
    return {
      animation: false,
      backgroundColor: "transparent",
      darkMode: document.documentElement.dataset.theme === "dark",
      textStyle: {
        fontFamily: "system-ui, sans-serif",
        color: palette["--text"],
        fontSize: 10,
      },
      tooltip: {
        confine: true,
        backgroundColor: palette["--panel"],
        borderColor: palette["--line"],
        textStyle: { color: palette["--text"], fontSize: 11 },
        extraCssText: "max-height:240px;overflow:auto;border-radius:8px;",
      },
    };
  }
  const charts = new Map();
  const observer = new ResizeObserver((entries) => {
    for (const { target } of entries) charts.get(target).resize();
  });

  function zoom(start = 0, end = 100, source = null) {
    for (const chart of charts.values()) {
      if (chart === source) continue;
      chart.dispatchAction({ type: "dataZoom", start, end }, { silent: true });
    }
  }

  function updatePlot(id, option) {
    const element = $(id);
    let chart = charts.get(element);
    if (!chart) {
      chart = echarts.init(element, null, { renderer: "svg" });
      charts.set(element, chart);
      observer.observe(element);
      chart.on("datazoom", () => {
        const { start, end } = chart.getOption().dataZoom[0];
        zoom(start, end, chart);
      });
    }
    // Labels change with the language. Keep selections keyed by series identity.
    const previous = chart.getOption() ?? {};
    // ECharts leaves null slots when replaceMerge removes a model.
    const names = new Map();
    for (const series of previous.series ?? []) {
      if (series) names.set(series.id, series.name);
    }
    const selected = previous.legend?.[0]?.selected || {};
    option.legend.selected = Object.fromEntries(
      option.series.map((series) => [
        series.name,
        selected[names.get(series.id)] ?? true,
      ]),
    );
    chart.setOption(option, { replaceMerge: ["series"] });
  }

  function emptyTitle(text, visible, palette) {
    return {
      show: visible,
      text,
      left: "center",
      top: "middle",
      textStyle: {
        color: palette["--muted"],
        fontSize: 12,
        fontWeight: "normal",
      },
    };
  }

  function timeLabel(seconds) {
    return new Date(seconds * 1000).toLocaleTimeString(
      preferences.language === "zh-CN" ? "zh-CN" : "en-GB",
      { hour12: false },
    );
  }

  function slicedHistory() {
    if (!state.history.length) return [];
    const end = state.history[state.history.length - 1].at;
    return state.history.filter(
      (p) => p.at >= end - preferences.window * 60,
    );
  }

  function chartSeries(def, samples, names) {
    return names
      .map((name) => ({
        id: name,
        name: modelName(name),
        color: colorFor(name),
        ...lineData(samples, name, def),
      }))
      .filter((series) => series.observations > 0);
  }

  function lineData(samples, model, def) {
    const data = [],
      gaps = [];
    let lastObserved = null;
    let observations = 0;
    for (let index = 0; index < samples.length; index++) {
      const at = samples[index].at * 1000;
      if (index > 0) {
        const previous = samples[index - 1].at * 1000;
        if (
          at - previous >
          Math.max(CONFIG.collectionSeconds * 3, 10) * 1000
        ) {
          data.push([previous + 1, null]);
          lastObserved = null;
        }
      }
      const observedModel = samples[index].by_model?.[model];
      const value = observedModel?.[def.key];
      const point = [at, Number.isFinite(value) ? value : null];
      data.push(point);
      if (point[1] !== null) observations++;
      if (!observedModel || observedModel.metrics_workers === 0) {
        lastObserved = null;
        continue;
      }
      if (point[1] === null) continue;
      if (
        lastObserved &&
        index > lastObserved.index + 1 &&
        (def.latency || at - lastObserved.point[0] <= 30000)
      ) {
        gaps.push([{ coord: lastObserved.point }, { coord: point }]);
      }
      lastObserved = { index, point };
    }
    return { data, gaps, observations };
  }

  function valueAxisBounds(def) {
    const padding = ({ min, max }) =>
      (max - min || Math.abs(max) || 1) * 0.1;
    return {
      min: (range) => {
        const value = Math.max(0, range.min - padding(range));
        return def.integer ? Math.floor(value) : value;
      },
      max: (range) => {
        const value = Math.max(1, range.max + padding(range));
        if (def.key.endsWith("_pct")) return Math.min(100, value);
        return def.integer ? Math.ceil(value) : value;
      },
      minInterval: def.integer ? 1 : 0,
    };
  }

  function chartUnit(def, series) {
    const peak = series.reduce(
      (maximum, item) =>
        item.data.reduce(
          (value, [, sample]) => Math.max(value, sample ?? 0),
          maximum,
        ),
      0,
    );
    const base = t(def.unit ?? def.note.split(" · ")[0]);
    const scales = def.latency
      ? [
          [3600000, "h"],
          [60000, "min"],
          [1000, "s"],
        ]
      : def.key.endsWith("_pct")
        ? []
        : [
            [1e9, "B"],
            [1e6, "M"],
            [1e3, "K"],
          ];
    const [divisor, suffix] = scales.find(([size]) => peak >= size) ?? [
      1,
      "",
    ];
    const format = (value) =>
      number(value == null ? null : value / divisor, 2);
    return {
      axisFormat: (value) =>
        format(value) + (!def.latency && value !== 0 ? suffix : ""),
      label:
        def.latency && suffix
          ? suffix
          : [suffix, base].filter(Boolean).join(" "),
      format,
    };
  }

  function renderChart(def, samples, names, palette) {
    const series = chartSeries(def, samples, names);
    const unit = chartUnit(def, series);
    const latestValue = (name) =>
      unit.format(series.find((item) => item.name === name)?.data.at(-1)?.[1]);
    $("note-" + def.id).textContent = unit.label;
    const hasData = series.length > 0;
    const base = chartBase(palette);
    const end =
      (state.history.at(-1)?.at ??
        state.snapshot?.collected_at ??
        Date.now() / 1000) * 1000;
    updatePlot("plot-" + def.id, {
      ...base,
      aria: {
        enabled: true,
        description: t("{title} trend", { title: t(def.title) }),
      },
      title: emptyTitle(t("No data"), !hasData, palette),
      legend: {
        type: "scroll",
        show: hasData,
        left: 0,
        right: 0,
        top: 0,
        itemWidth: 12,
        itemHeight: 7,
        icon: "roundRect",
        textStyle: { color: palette["--muted"], fontSize: 10 },
        pageTextStyle: { color: palette["--muted"] },
        pageIconColor: palette["--blue"],
        pageIconInactiveColor: palette["--line"],
        formatter: (name) => {
          const label = echarts.format.truncateText(name, 156, "10px system-ui", "…");
          return label + "  " + latestValue(name);
        },
        tooltip: {
          show: true,
          formatter: ({ name }) =>
            `${escapeHTML(name)}<br>${t("Latest sample")}: ${latestValue(name)} ${escapeHTML(unit.label)}`,
        },
      },
      grid: {
        top: 36,
        left: 5,
        right: 12,
        bottom: 45,
        containLabel: true,
      },
      xAxis: {
        type: "time",
        min: Math.max(
          end - preferences.window * 60_000,
          (state.history[0]?.at ?? end / 1000) * 1000,
        ),
        max: end,
        show: hasData,
        splitNumber: 3,
        axisLine: { lineStyle: { color: palette["--line"] } },
        axisTick: { show: false },
        axisLabel: {
          color: palette["--muted"],
          fontSize: 10,
          hideOverlap: true,
          formatter: (value) => timeLabel(value / 1000),
        },
      },
      yAxis: {
        type: "value",
        show: hasData,
        scale: true,
        ...valueAxisBounds(def),
        splitNumber: 3,
        axisLabel: {
          color: palette["--muted"],
          fontSize: 10,
          formatter: unit.axisFormat,
        },
        splitLine: {
          lineStyle: { color: palette["--line"] },
        },
      },
      tooltip: {
        ...base.tooltip,
        show: hasData,
        trigger: "axis",
        axisPointer: {
          type: "line",
          snap: true,
          lineStyle: { color: palette["--muted"], type: "dashed" },
        },
        formatter: (params) =>
          "<b>" +
          escapeHTML(timeLabel(params[0]?.axisValue / 1000)) +
          "</b><br>" +
          params
            .map(
              (param) =>
                '<span style="color:' +
                param.color +
                '">●</span> ' +
                escapeHTML(param.seriesName) +
                ": <b>" +
                unit.format(param.value[1]) +
                "</b>",
            )
            .join("<br>") +
          "<br><span>" +
          escapeHTML(unit.label) +
          "</span>",
      },
      dataZoom: [
        {
          id: "time-inside",
          type: "inside",
          disabled: !hasData,
          filterMode: "none",
          zoomOnMouseWheel: "ctrl",
          moveOnMouseWheel: false,
        },
        {
          id: "time-slider",
          type: "slider",
          show: hasData,
          filterMode: "none",
          bottom: 0,
          height: 14,
          showDetail: false,
          brushSelect: false,
          borderColor: palette["--line"],
          backgroundColor: palette["--inset"],
          fillerColor: palette["--line"],
          handleStyle: { color: palette["--blue"] },
          dataBackground: {
            lineStyle: { color: palette["--muted"] },
            areaStyle: { color: palette["--line"] },
          },
          selectedDataBackground: {
            lineStyle: { color: palette["--blue"] },
            areaStyle: { color: palette["--blue"] },
          },
        },
      ],
      series: series.map((item) => {
        const color = palette[item.color];
        return {
          id: item.id,
          name: item.name,
          type: "line",
          showSymbol: item.observations === 1,
          symbol: "circle",
          symbolSize: 4,
          lineStyle: { width: 1.5, opacity: 0.85 },
          connectNulls: false,
          smooth: false,
          clip: true,
          sampling: "lttb",
          emphasis: { focus: "series" },
          itemStyle: { color },
          data: item.data,
          markLine: {
            silent: true,
            animation: false,
            symbol: ["none", "none"],
            label: { show: false },
            tooltip: { show: false },
            lineStyle: {
              color,
              type: def.latency ? "solid" : "dashed",
              width: 2,
              opacity: def.latency ? 1 : 0.65,
            },
            data: item.gaps,
          },
        };
      }),
    });
  }

  function renderCharts() {
    const samples = slicedHistory();
    const names = [
      ...new Set(
        samples.flatMap((point) => Object.keys(point.by_model || {})),
      ),
    ].sort();
    const style = getComputedStyle(document.documentElement);
    const palette = Object.fromEntries(
      [
        "--text",
        "--muted",
        "--panel",
        "--line",
        "--inset",
        ...colors,
      ].map((name) => [name, style.getPropertyValue(name).trim()]),
    );
    for (const def of chartDefs)
      renderChart(def, samples, names, palette);
    $("history-count").textContent = t("{count} samples", {
      count: number(samples.length),
    });
    $("history-note").textContent = t("Last {minutes} min", {
      minutes: preferences.window,
    });
  }
  return {
    renderLayout,
    render: renderCharts,
    resetZoom: () => zoom(),
  };
}
