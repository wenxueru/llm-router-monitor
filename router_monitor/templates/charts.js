function createTrends() {
  const renderLegend = createModelLegend(renderCharts, highlight);
  const chartDefs = [
    { id: "throughput", title: "Generation throughput", note: "token/s · 10 s mean", key: "tps" },
    { id: "running", title: "Running requests", note: "Requests", key: "running", integer: true },
    { id: "queue", title: "Queued requests", note: "Requests", key: "waiting", integer: true },
    { id: "ttft", title: "Time to first token", note: "ms · window mean", key: "ttft_mean_ms", latency: true },
    { id: "itl", title: "Inter-token latency", note: "ms · window mean", key: "itl_ms", latency: true },
    { id: "prefill", title: "Queued prefill work", note: "Uncached tokens", key: "prefill_tokens", integer: true },
    { id: "retract", title: "Retraction rate", note: "Events/s", key: "retract_rate" },
    { id: "kv", title: "KV usage", note: "% · worst DP", key: "kv_pct" },
    { id: "swa", title: "SWA usage", note: "% · worst DP", key: "swa_pct" },
    { id: "health", title: "Unhealthy workers", note: "Workers", key: "unhealthy_workers", integer: true },
    { id: "success", title: "Request success rate", note: "% · worst rank", key: "success_pct" },
    { id: "health-unknown", title: "Engine health unknown", note: "Workers", key: "health_missing_workers", integer: true },
    { id: "cache", title: "Token-weighted cache hit", note: "60 s token-weighted", unit: "%", key: "hit_pct" },
    { id: "batch-cache", title: "Batch cache hit", note: "% · worst DP", key: "batch_hit_min_pct" },
  ];
  const renderLayout = createTrendLayout(chartDefs);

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
        className: "trend-tooltip",
        transitionDuration: 0,
        displayTransition: false,
        padding: [7, 10],
        backgroundColor: palette["--panel"],
        borderColor: palette["--line"],
        textStyle: { color: palette["--text"], fontSize: 12 },
        extraCssText: "max-height:70vh;overflow:auto;border-radius:10px;box-shadow:0 6px 22px #0b16251a;",
      },
    };
  }
  const charts = new Map();
  let hoveredChart;
  const cursors = new Map();
  let cursorTime = null;
  function syncCursor(time) {
    if (cursorTime === time) return;
    cursorTime = time;
    for (const draw of cursors.values()) draw(time);
  }
  const plottedIds = new WeakMap();
  const observer = new ResizeObserver((entries) => {
    syncCursor(null);
    for (const { target, contentRect } of entries)
      if (contentRect.width) charts.get(target).resize();
  });

  let highlighted = null;
  function highlight(id) {
    if (id === highlighted) return;
    for (const chart of charts.values()) {
      const ids = plottedIds.get(chart);
      if (ids.includes(highlighted))
        chart.dispatchAction({ type: "downplay", seriesId: highlighted });
      if (ids.includes(id)) chart.dispatchAction({ type: "highlight", seriesId: id });
    }
    highlighted = id;
  }

  let zoomRange = { start: 0, end: 100 };
  function zoom(start = 0, end = 100, source = null) {
    syncCursor(null);
    zoomRange = { start, end };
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
      // Fast moves across adjacent SVGs can skip ECharts' globalout event.
      element.onmouseenter = () => {
        if (hoveredChart && hoveredChart !== chart) hoveredChart.dispatchAction({ type: "hideTip" });
        hoveredChart = chart;
      };
      element.onmouseleave = () => {
        if (hoveredChart !== chart) return;
        hoveredChart = null;
        syncCursor(null);
      };
      element.ondblclick = () => zoom();
      chart.on("updateAxisPointer", ({ axesInfo }) => {
        if (hoveredChart !== chart) return;
        syncCursor(axesInfo?.find(axis => axis.axisDim === "x")?.value ?? null);
      });
      // A newly reported metric joins the current zoom window.
      Object.assign(option.dataZoom[0], zoomRange);
      chart.on("datazoom", (event) => {
        const { start, end } = event.batch?.[0] ?? event;
        zoom(start, end, chart);
      });
    }
    // ECharts can replay a pending axis tooltip after replaceMerge. Discard
    // its old series indices only when the visible curves actually change.
    const ids = option.series.map((series) => series.id);
    const previous = plottedIds.get(chart);
    if (previous && (previous.length !== ids.length || ids.some((id, i) => id !== previous[i])))
      chart.dispatchAction({ type: "hideTip" }, { silent: true });
    plottedIds.set(chart, ids);
    chart.setOption(option, { replaceMerge: ["series"] });
    if (ids.includes(highlighted)) chart.dispatchAction({ type: "highlight", seriesId: highlighted });
  }

  function emptyTitle(text, color) {
    return {
      show: Boolean(text),
      text,
      left: "center",
      top: "middle",
      padding: [6, 10],
      borderRadius: 6,
      backgroundColor: echarts.color.modifyAlpha(color, 0.07),
      textStyle: { color, fontSize: 12, fontWeight: 500 },
    };
  }

  const clock = new Intl.DateTimeFormat("en-GB", { timeStyle: "medium", hour12: false });

  function tooltipPosition(plot) {
    return ([, y], params, dom, rect, { contentSize: [width, height] }) => {
      const box = plot.getBoundingClientRect();
      const viewport = document.documentElement;
      const gap = 10;
      const maxX = viewport.clientWidth - width - gap;
      const maxY = viewport.clientHeight - height - gap;
      // Prefer a neighboring column. On narrow screens use the row above or below.
      let left = box.left + (box.width - width) / 2;
      let top = box.top + y - height / 2;
      if (box.right + 22 <= maxX) left = box.right + 22;
      else if (box.left - width - 22 >= gap) left = box.left - width - 22;
      else if (box.bottom + 18 <= maxY) top = box.bottom + 18;
      else if (box.top - height - 44 >= gap) top = box.top - height - 44;
      else top = box.top + y + (y < box.height / 2 ? gap : -height - gap);
      return [
        Math.max(gap, Math.min(left, maxX)) - box.left,
        Math.max(gap, Math.min(top, maxY)) - box.top,
      ];
    };
  }

  function trendWindow() {
    const histories = state.fleet.map(({ name, interval }) => ({
      router: name, interval, samples: state.histories.get(name)?.samples ?? [],
    }));
    const end = Math.max(...histories.map(({ samples }) => samples.at(-1)?.at ?? 0)) ||
      state.snapshot?.collected_at || Date.now() / 1000;
    const cutoff = end - preferences.window * 60;
    const sources = [];
    const variants = new Map();
    let start = end;
    let count = 0;
    for (const history of histories) {
      const { router, interval } = history;
      const samples = history.samples.filter((point) => point.at >= cutoff);
      if (!samples.length) continue;
      count += samples.length;
      start = Math.min(start, samples[0].at);
      const models = new Set(samples.flatMap((point) => Object.keys(point.by_model ?? {})));
      for (const model of [...models].sort()) {
        variants.set(model, (variants.get(model) ?? 0) + 1);
        sources.push({
          id: CONFIG.multiple ? JSON.stringify([router, model]) : model,
          name: CONFIG.multiple ? modelName(model) + " · " + router : modelName(model),
          model, router, interval, samples, onlyModel: models.size === 1,
        });
      }
    }
    for (const source of sources) {
      const label = modelName(source.model);
      const shared = variants.get(source.model) > 1;
      source.routerOnly = CONFIG.multiple && source.onlyModel && !shared;
      source.tooltip = source.routerOnly ? source.router : shared ? source.router + " · " + label : label;
    }
    return { sources, start: start * 1000, end: end * 1000, count };
  }

  function lineData({ samples, model, interval }, def) {
    const data = [],
      gaps = [];
    let lastObserved = null;
    let connected = false, peak = 0, low = Infinity;
    for (let index = 0; index < samples.length; index++) {
      const at = samples[index].at * 1000;
      if (index > 0) {
        const previous = samples[index - 1].at * 1000;
        if (isStale((at - previous) / 1000, interval)) {
          // Keep the break outside either sample's cursor tolerance.
          data.push([(previous + at) / 2, null]);
          lastObserved = null;
        }
      }
      const observedModel = samples[index].by_model?.[model];
      const value = observedModel?.[def.key];
      const point = [at, Number.isFinite(value) ? value : null];
      if (point[1] !== null && data.at(-1)?.[1] != null) connected = true;
      data.push(point);
      if (point[1] !== null) {
        peak = Math.max(peak, value);
        low = Math.min(low, value);
      }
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
    // A line cannot draw a one-point segment between two outages.
    const isolated = !connected && !gaps.length;
    const dots = [];
    if (!isolated) {
      const linked = new Set(gaps.flatMap(pair => pair.map(end => end.coord)));
      for (let i = 0; i < data.length; i++) {
        if (data[i][1] != null && data[i - 1]?.[1] == null && data[i + 1]?.[1] == null && !linked.has(data[i]))
          dots.push({ coord: data[i] });
      }
    }
    return { data, gaps, isolated, dots, peak, low };
  }

  // Work in display units so tick marks fall on useful values in seconds or minutes.
  function tickSize(low, peak, divisor, integer) {
    const target = (peak - low || peak || 1) / divisor / 4;
    const magnitude = 10 ** Math.floor(Math.log10(target));
    const ratio = target / magnitude;
    const step = ratio < 1.5 ? 1 : ratio < 3 ? 2 : ratio < 7 ? 5 : 10;
    return Math.max(integer ? 1 : 0, step * magnitude * divisor);
  }

  const latencyUnits = [[3600000, "h"], [60000, "min"], [1000, "s"], [1, "ms"]];

  function chartUnit(def, series) {
    const peak = series.reduce((max, item) => Math.max(max, item.peak), 0);
    const base = t(def.unit ?? def.note.split(" · ")[0]);
    const scales = def.latency
      ? latencyUnits
      : def.key.endsWith("_pct")
        ? []
        : [
            [1e9, "B"],
            [1e6, "M"],
            [1e3, "K"],
          ];
    const [divisor, suffix] = scales.find(([size]) => peak >= size) ?? [1, ""];
    const label = def.latency ? suffix || base : [suffix, base].filter(Boolean).join(" ");
    const low = Math.min(peak, ...series.map(item => item.low));
    const interval = tickSize(low, peak, divisor, def.integer);
    // A local legend changes the visible range without rebuilding this option.
    const adaptive = !CONFIG.multiple && series.length > 1;
    const step = ({ min, max }) => adaptive ? tickSize(min, max, divisor, def.integer) : interval;
    const padding = ({ min, max }) => (max - min || max || 1) * 0.04;
    const precision = adaptive
      ? Math.min(interval, ...series.map(item => tickSize(item.low, item.peak, divisor, def.integer)))
      : interval;
    const digits = Math.min(12, Math.ceil(Math.log10(divisor / precision)));
    const format = (value) => {
      if (!Number.isFinite(value)) return "—";
      const scaled = value / divisor;
      if (scaled > 0 && scaled < 0.001)
        return scaled.toExponential(Math.max(1, digits + Math.floor(Math.log10(scaled))));
      return number(scaled, Math.max(digits, scaled < 0.1 ? 3 : 2));
    };
    return {
      bounds: {
        min: (range) => {
          const unit = step(range);
          return Math.max(0, Math.floor((range.min - padding(range)) / unit) * unit);
        },
        max: (range) => {
          const unit = step(range);
          const value = range.max ? Math.ceil((range.max + padding(range)) / unit) * unit : 1;
          return def.key.endsWith("_pct") ? Math.min(100, value) : value;
        },
        minInterval: def.integer ? 1 : 0,
        interval: adaptive ? null : interval,
      },
      axisFormat: (value) =>
        format(value) + (value && divisor > 1 ? suffix : ""),
      // A spike can put the axis in minutes while the latest latency is in ms.
      readout: (value) => {
        if (def.latency && divisor > 1 && Number.isFinite(value) && value < divisor) {
          const [scale, unit] = latencyUnits.find(([size]) => value >= size) ?? [1, "ms"];
          return [number(value / scale, 2), unit];
        }
        return [format(value), label];
      },
      label,
      format,
    };
  }

  // ECharts normally shows only series with an exact timestamp match. Routers
  // collect independently, so compare each with its nearest sample at the cursor.
  function nearestValue({ samples, model, interval }, key, time) {
    // Search observations only. The nulls added to break a line aren't samples.
    let low = 0, high = samples.length;
    while (low < high) {
      const mid = (low + high) >>> 1;
      if (samples[mid].at < time) low = mid + 1;
      else high = mid;
    }
    const before = samples[low - 1], after = samples[low];
    const point = !after || (before && time - before.at < after.at - time) ? before : after;
    return Math.abs(point.at - time) <= interval ? point.by_model?.[model]?.[key] : null;
  }

  function renderChart(def, sources, { start, end }, palette) {
    const series = sources.filter(item => item.visible)
      .map(source => ({ ...source, ...lineData(source, def) }))
      .filter(item => Number.isFinite(item.low));
    const plot = $("plot-" + def.id);
    const unit = chartUnit(def, series);
    const byModel = CONFIG.multiple ? null : new Map(series.map(item => [item.model, item]));
    const latestValue = (name) => unit.format(byModel?.get(name)?.data.at(-1)?.[1]);
    const hasData = series.length > 0;
    const hiddenData = !hasData && sources.some(source => !source.visible &&
      source.samples.some(point => Number.isFinite(point.by_model?.[source.model]?.[def.key])));
    const empty = hasData ? "" : t(hiddenData ? "All series hidden" : "No data in this time range");
    const scrollTip = series.length > 12 || series.length * 22 + 44 > document.documentElement.clientHeight * 0.7;
    // Missing metrics must not reset the local legend's selection.
    const localLegend = !CONFIG.multiple && sources.length > 1;
    const latest = $("latest-" + def.id), note = $("note-" + def.id);
    const single = !localLegend && series.length === 1 ? series[0] : null;
    const readout = (value) => {
      const [text, label] = single ? unit.readout(value) : ["", unit.label];
      if (latest.textContent !== text) latest.textContent = text;
      if (note.textContent !== label) note.textContent = label;
    };
    // Draw lightweight guides across panels, leaving the tooltip on the source
    // plot. Each grid has its own pixel offset because tick labels vary in width.
    const top = localLegend ? 36 : 12;
    const draw = (time) => {
      const active = hasData && Number.isFinite(time) && time >= start && time <= end;
      const value = active && single ? nearestValue(single, def.key, time / 1000) : single?.data.at(-1)?.[1];
      readout(value);
      if (!active) {
        delete plot.dataset.cursor;
        return;
      }
      const chart = charts.get(plot);
      plot.dataset.cursor = Number.isFinite(value) ? "point" : "line";
      plot.style.setProperty("--cursor-x", chart.convertToPixel({ xAxisIndex: 0 }, time) + "px");
      plot.style.setProperty("--cursor-top", top + "px");
      if (Number.isFinite(value)) {
        plot.style.setProperty("--cursor-y", chart.convertToPixel({ yAxisIndex: 0 }, value) + "px");
        plot.style.setProperty("--cursor-color", single.color);
      }
    };
    const tickLabel = { color: palette["--muted"], fontSize: 11.5, hideOverlap: true, margin: 8 };
    const base = chartBase(palette);
    updatePlot("plot-" + def.id, {
      ...base,
      aria: {
        enabled: true,
        description: [t("{title} trend", { title: t(def.title) }), empty].filter(Boolean).join(" · "),
      },
      title: emptyTitle(empty, hiddenData ? palette["--muted"] : palette["--amber"]),
      legend: {
        type: "scroll",
        show: hasData && localLegend,
        // ECharts keeps selections by name across polls. Release a local
        // selection when its legend disappears and the last model stands alone.
        selected: !CONFIG.multiple && single ? { [single.model]: true } : {},
        left: 0,
        right: 0,
        top: 0,
        itemWidth: 24,
        itemHeight: 3,
        // Keep the series dash pattern, without the marker in the middle.
        itemStyle: { opacity: 0 },
        textStyle: { color: palette["--muted"], fontSize: 11 },
        pageTextStyle: { color: palette["--muted"] },
        pageIconColor: palette["--blue"],
        pageIconInactiveColor: palette["--line"],
        formatter: (name) => {
          const label = echarts.format.truncateText(modelName(name), 156, "11px system-ui", "…");
          return label + "  " + latestValue(name);
        },
        tooltip: {
          show: true,
          formatter: ({ name }) =>
            `${escapeHTML(modelName(name))}<br>${t("Latest sample")}: ${latestValue(name)} ${escapeHTML(unit.label)}`,
        },
      },
      grid: {
        top,
        left: 2,
        right: 15,
        bottom: 24,
        containLabel: true,
      },
      xAxis: {
        type: "time",
        min: start,
        max: end,
        show: hasData,
        splitNumber: 4,
        splitLine: { show: hasData, lineStyle: { color: palette["--line"], opacity: 0.45 } },
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: {
          ...tickLabel,
          formatter: (value) => {
            const label = clock.format(value);
            const visibleMs = (end - start) * (zoomRange.end - zoomRange.start) / 100;
            return visibleMs >= 5 * 60000 && value % 60000 === 0 ? label.slice(0, 5) : label;
          },
        },
      },
      yAxis: {
        type: "value",
        show: hasData,
        scale: true,
        ...unit.bounds,
        splitNumber: 5,
        axisLabel: { ...tickLabel, formatter: unit.axisFormat },
        splitLine: { show: hasData, lineStyle: { color: palette["--line"], type: [3, 3] } },
      },
      tooltip: {
        ...base.tooltip,
        show: hasData,
        trigger: "axis",
        position: tooltipPosition(plot),
        enterable: scrollTip,
        hideDelay: scrollTip ? 160 : 0,
        axisPointer: {
          type: "line",
          snap: true,
          lineStyle: { opacity: 0 },
        },
        formatter: (params) => {
          const time = params[0]?.axisValue;
          if (!Number.isFinite(time)) return "";
          const rows = CONFIG.multiple
            ? series.map((item) => ({
                label: item.tooltip, color: item.color, type: item.type, value: nearestValue(item, def.key, time / 1000),
              }))
            : params.map((param) => ({
                label: modelName(param.seriesName), color: param.color,
                type: byModel.get(param.seriesName)?.type, value: param.value[1],
              }));
          rows.sort((a, b) => (b.value ?? -Infinity) - (a.value ?? -Infinity));
          const readout = rows.length === 1 ? unit.readout(rows[0].value) : null;
          return `<div class="trend-tip-heading"><b>${clock.format(time)}</b>${escapeHTML(readout?.[1] ?? unit.label)}</div>` +
            rows.map(({ label, color, type, value }) => {
              const text = readout?.[0] ?? unit.format(value);
              return `<div class="trend-tip">${lineSample(color, type)}<span>${escapeHTML(label)}</span><b>${text}</b></div>`;
            }).join("");
        },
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
          showDataShadow: false,
          filterMode: "none",
          bottom: 5,
          height: 4,
          showDetail: false,
          brushSelect: false,
          borderColor: "transparent",
          backgroundColor: palette["--inset"],
          fillerColor: echarts.color.modifyAlpha(palette["--muted"], 0.19),
          handleIcon: "path://M0 2Q0 0 2 0Q4 0 4 2V11Q4 13 2 13Q0 13 0 11Z",
          handleSize: 11,
          handleStyle: { color: palette["--muted"], opacity: 0.65, borderWidth: 0 },
          emphasis: { handleStyle: { opacity: 1 } },
        },
      ],
      series: series.map((item) => {
        const { color } = item;
        return {
          id: item.id,
          name: CONFIG.multiple ? item.name : item.model,
          type: "line",
          showSymbol: item.isolated,
          symbol: "circle",
          symbolSize: 6,
          lineStyle: { width: 1.8, opacity: 0.95, type: item.type, join: "round", cap: "round" },
          areaStyle: series.length === 1 ? {
            color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
              { offset: 0, color: echarts.color.modifyAlpha(color, 0.09) },
              { offset: 1, color: echarts.color.modifyAlpha(color, 0.01) },
            ]),
          } : null,
          connectNulls: false,
          smooth: false,
          clip: true,
          // Bucket sampling can discard a peak next to a missing observation.
          sampling: "none",
          emphasis: { focus: "series", lineStyle: { width: 2.8, opacity: 1 } },
          blur: { lineStyle: { opacity: 0.14 } },
          itemStyle: { color, borderColor: palette["--panel"], borderWidth: 1 },
          data: item.data,
          markPoint: {
            silent: true,
            symbol: "circle",
            symbolSize: 6,
            label: { show: false },
            data: item.dots,
          },
          markLine: {
            silent: true,
            animation: false,
            symbol: ["none", "none"],
            label: { show: false },
            tooltip: { show: false },
            lineStyle: {
              color,
              type: def.latency ? item.type : "dashed",
              width: 1.8,
              opacity: def.latency ? 1 : 0.65,
            },
            data: item.gaps,
          },
        };
      }),
    });
    cursors.set(plot, draw);
    draw(cursorTime);
  }

  function renderCharts(changed = true) {
    const warning = $("history-warning");
    warning.hidden = !state.historyFailures.length;
    if (!warning.hidden)
      warning.textContent = CONFIG.multiple
        ? t("History unavailable for {names}", { names: state.historyFailures.join(", ") })
        : t("History unavailable");
    // The initial language pass runs before the first history request.
    if (!changed || (!state.fleet.length && !charts.size)) return;
    const range = trendWindow();
    const style = getComputedStyle(document.documentElement);
    renderLegend(range.sources);
    const palette = Object.fromEntries(
      ["--text", "--muted", "--panel", "--line", "--inset", "--blue", "--amber"]
        .map((name) => [name, style.getPropertyValue(name).trim()]),
    );
    for (const def of chartDefs)
      renderChart(def, range.sources, range, palette);
    const minutes = preferences.window;
    $("history-note").title = t("{count} samples", { count: number(range.count) });
    $("history-note").textContent = minutes % 60 === 0
      ? t("Last {hours} h", { hours: minutes / 60 })
      : t("Last {minutes} min", { minutes });
  }
  return {
    renderLayout,
    render: renderCharts,
    resetZoom: () => zoom(),
  };
}
