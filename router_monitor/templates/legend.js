function lineSample(color, type) {
  const dash = Array.isArray(type) ? type.join(" ") : "none";
  return `<svg width="24" height="12" aria-hidden="true"><path d="M2 6H22" stroke="${color}" stroke-width="2.5" stroke-linecap="round" stroke-dasharray="${dash}"/></svg>`;
}

function createModelLegend(redraw, highlight) {
  const light = ["#3966eb", "#e87b32", "#0d9f87", "#9555db", "#d54d87", "#65882a", "#437a99", "#bc562c"];
  const dark = ["#739cff", "#ffa45f", "#3ed4b6", "#c291ff", "#ff7eb3", "#b6d075", "#7dc0dc", "#f48b98"];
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

  function render(sources) {
    const colors = document.documentElement.dataset.theme === "dark" ? dark : light;
    const models = new Set(sources.map(({ model }) => model));
    $("reset-colors").hidden = ![...models].some((model) => overrides.has(model));
    $("reset-colors").onclick = () => {
      for (const model of models) overrides.delete(model);
      saveColors();
    };
    const entries = sources.map((item, index) => {
      const { model, router, name } = item;
      if (!defaults.has(model))
        defaults.set(model, { slot: defaults.size % colors.length, routers: new Map() });
      const { slot, routers } = defaults.get(model);
      if (!routers.has(router)) routers.set(router, patterns[routers.size % patterns.length]);
      const dash = routers.get(router);
      item.visible = !hidden.has(item.id);
      item.type = dash ?? "solid";
      item.color = overrides.get(model) ?? colors[slot];
      const label = escapeHTML(t("Choose color for {model}", { model: modelName(model) }));
      const toggle = escapeHTML(t("Toggle {name}", { name }));
      return `<div class="trend-key">
        <label title="${label}">
          ${lineSample(item.color, item.type)}
          <input type="color" data-color-index="${index}" value="${item.color}" aria-label="${label}">
        </label>
        <button type="button" data-series-index="${index}" aria-pressed="true" aria-label="${toggle}" title="${escapeHTML(name)}">
          <span>${escapeHTML(item.routerOnly ? router : modelName(model))}</span>
          ${CONFIG.multiple && !item.routerOnly ? `<small>${escapeHTML(router)}</small>` : ""}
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
