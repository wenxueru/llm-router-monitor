function createModelLegend(redraw, highlight) {
  const colors = ["--blue", "--green", "--purple", "--orange", "--cyan", "--red", "--lime", "--amber"];
  // Keep each Router's dash pattern when another source leaves the time window.
  const patterns = [null, [6, 3], [2, 3], [7, 3, 2, 3], [10, 4], [5, 2, 2, 2, 2, 2], [3, 2], [9, 2, 4, 2]];
  const defaults = new Map();
  const storageKey = "router-monitor-model-colors";
  const overrides = new Map(
    Object.entries(readPreference(storageKey) ?? {})
      .filter(([, value]) => typeof value === "string" && /^#[a-f0-9]{6}$/i.test(value)),
  );
  const hidden = new Set();
  const legend = $("trend-legend");
  let previous = "";

  function saveColors() {
    savePreference(storageKey, JSON.stringify(Object.fromEntries(overrides)));
    redraw();
  }

  function render(sources, style) {
    const models = new Set(sources.map(({ model }) => model));
    $("reset-colors").hidden = ![...models].some((model) => overrides.has(model));
    $("reset-colors").onclick = () => {
      for (const model of models) overrides.delete(model);
      saveColors();
    };
    const entries = sources.map((item, index) => {
      const { model, router, name } = item;
      if (!defaults.has(model))
        defaults.set(model, { color: colors[defaults.size % colors.length], routers: new Map() });
      const { color, routers } = defaults.get(model);
      if (!routers.has(router)) routers.set(router, patterns[routers.size % patterns.length]);
      const dash = routers.get(router);
      item.visible = !hidden.has(item.id);
      item.type = dash ?? "solid";
      item.color = overrides.get(model) ?? style.getPropertyValue(color).trim();
      const label = escapeHTML(t("Choose color for {model}", { model: modelName(model) }));
      const toggle = escapeHTML(t("Toggle {name}", { name }));
      return `<div class="trend-key">
        <input type="color" data-color-index="${index}" value="${item.color}" aria-label="${label}" title="${label}">
        <button type="button" data-series-index="${index}" aria-pressed="true" aria-label="${toggle}" title="${escapeHTML(name)}">
          <span>${escapeHTML(item.routerOnly ? router : modelName(model))}</span>
          ${CONFIG.multiple && !item.routerOnly ? `<small><svg width="26" height="6" aria-hidden="true"><path d="M0 3H26" stroke="${item.color}" stroke-width="2" stroke-dasharray="${dash?.join(" ") ?? "none"}"/></svg>${escapeHTML(router)}</small>` : ""}
        </button>
      </div>`;
    }).join("");
    // Leave focus and the browser's color picker intact during live updates.
    if (entries !== previous) {
      highlight(null);
      previous = entries;
      legend.hidden = !entries;
      legend.innerHTML = entries;
      document.querySelectorAll("[data-color-index]").forEach((input) => {
        const { model } = sources[input.dataset.colorIndex];
        input.onchange = () => {
          overrides.set(model, input.value);
          saveColors();
        };
      });
      document.querySelectorAll("[data-series-index]").forEach((button) => {
        const { id } = sources[button.dataset.seriesIndex];
        button.setAttribute("aria-pressed", !hidden.has(id));
        button.onmouseenter = button.onfocus = () => highlight(hidden.has(id) ? null : id);
        button.onmouseleave = button.onblur = () => highlight(null);
        button.onclick = () => {
          highlight(null);
          if (!hidden.delete(id)) hidden.add(id);
          button.setAttribute("aria-pressed", !hidden.has(id));
          redraw();
        };
      });
    }
  }

  return render;
}
