function bindKeepaliveModels() {
  const scope = $("keepalive-model-scope"), picker = $("keepalive-model-picker");
  const list = $("keepalive-models"), empty = $("keepalive-models-empty");
  let choices = [], savedScope;

  function showSelection() {
    picker.hidden = scope.value !== "selected";
  }

  function appendChoice(name, checked) {
    const choice = document.createElement("input");
    choice.type = "checkbox";
    choice.checked = checked;
    const label = document.createElement("label"), text = document.createElement("span");
    text.textContent = text.title = name;
    label.append(choice, text);
    list.append(label);
    return {name, choice, checked};
  }

  scope.onchange = showSelection;
  return {
    fill({models, settings: {keepalive_models: selected}}) {
      const savedModels = new Set(selected);
      list.replaceChildren();
      choices = models.map(name => appendChoice(name, savedModels.has(name)));
      list.hidden = choices.length === 0;
      empty.hidden = choices.length > 0;
      scope.value = savedScope = selected === null ? "all" : "selected";
      showSelection();
    },
    hasDraft() {
      return scope.value !== savedScope || (
        scope.value === "selected" && choices.some(({choice, checked}) => choice.checked !== checked)
      );
    },
    value() {
      if (scope.value === "all") return null;
      return choices.filter(({choice}) => choice.checked).map(({name}) => name);
    },
  };
}

function bindSettings() {
  const dialog = $("settings"), toggle = $("settings-toggle");
  const display = $("show-display-settings"), keepalive = $("show-keepalive-settings");
  const form = $("keepalive-settings"), fields = $("keepalive-fields"), save = $("save-keepalive");
  const models = bindKeepaliveModels();
  const inputs = [...document.querySelectorAll("[data-keepalive]")];
  const adaptiveFields = inputs.filter(input =>
    ["keepalive_traffic_poll_interval", "keepalive_max_interval"].includes(input.dataset.keepalive),
  );
  const endpoint = "/settings/keepalive" + (routerQuery ? "?" + routerQuery : "");
  const modeNotes = {
    off: "Keepalive is off.",
    adaptive: "Warm idle workers and pause for inference traffic.",
    unconditional: "Refill successful requests immediately to maintain concurrency, including during inference traffic.",
  };
  let editable = false, busy = false;
  let savedSettings;

  function setBusy(value) {
    busy = value;
    fields.disabled = save.disabled = busy || !editable;
  }

  function feedback(message, tone = "") {
    const element = $("keepalive-feedback");
    element.textContent = t(message);
    element.dataset.tone = tone;
  }

  function modeNote() {
    const mode = $("keepalive-mode").value;
    const continuous = mode === "unconditional";
    $("keepalive-mode-note").textContent = t(modeNotes[mode]);
    const interval = $("keepalive-interval-label");
    interval.dataset.i18n = continuous ? "Failure retry interval (s)" : "Round interval (s)";
    interval.textContent = t(interval.dataset.i18n);
    $("keepalive-traffic-setting").hidden = $("keepalive-backoff-setting").hidden = continuous;
    for (const input of adaptiveFields) input.disabled = continuous;
  }

  function showPanel(showKeepalive) {
    display.setAttribute("aria-pressed", !showKeepalive);
    keepalive.setAttribute("aria-pressed", showKeepalive);
    $("display-settings").hidden = showKeepalive;
    form.hidden = !showKeepalive;
  }

  function fill(view) {
    savedSettings = view.settings;
    for (const input of inputs) input.value = String(savedSettings[input.dataset.keepalive]);
    for (const option of $("keepalive-mode").options)
      option.disabled = !view.supported && option.value !== "off";
    models.fill(view);
    editable = view.editable;
    modeNote();
  }

  toggle.onclick = () => {
    savedSettings = undefined;
    showPanel(false);
    dialog.showModal();
    toggle.setAttribute("aria-expanded", "true");
  };
  $("settings-close").onclick = () => dialog.close();
  dialog.addEventListener("cancel", event => {
    const hasDraft = savedSettings && (
      models.hasDraft() || inputs.some(input =>
        !input.disabled && input.value !== String(savedSettings[input.dataset.keepalive]),
      )
    );
    if (busy || hasDraft) event.preventDefault();
  });
  dialog.addEventListener("close", () => {
    toggle.setAttribute("aria-expanded", "false");
    toggle.focus();
  });
  display.onclick = () => showPanel(false);
  keepalive.onclick = async () => {
    if (!form.hidden) return;
    showPanel(true);
    if (busy || savedSettings) return;
    editable = false;
    setBusy(true);
    feedback("Loading keepalive settings…");
    try {
      const view = await readJSON(endpoint);
      fill(view);
      if (!view.supported) feedback(view.editable ? "Turn off keepalive for this Router." : "Keepalive is available for SGLang Routers.");
      else if (!view.editable) feedback("Open the local or forwarded dashboard to edit.");
      else feedback("Changes last until Monitor restarts.");
    } catch {
      feedback("Could not load keepalive settings.", "error");
    } finally {
      setBusy(false);
    }
  };
  $("keepalive-mode").onchange = modeNote;
  const advanced = $("keepalive-advanced");
  form.addEventListener("invalid", event => {
    if (advanced.contains(event.target)) advanced.open = true;
  }, true);
  form.onsubmit = async event => {
    event.preventDefault();
    if (!editable || busy) return;
    const settings = {...savedSettings};
    if (models.hasDraft()) settings.keepalive_models = models.value();
    for (const input of inputs) {
      if (!input.disabled) {
        settings[input.dataset.keepalive] = input.getAttribute("type") === "number" ? Number(input.value) : input.value;
      }
    }
    if (settings.keepalive_min_tokens > settings.keepalive_max_tokens) {
      feedback("Minimum tokens must be at most maximum tokens.", "error");
      return;
    }
    setBusy(true);
    feedback("Applying…");
    try {
      fill(await readJSON(endpoint, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(settings),
      }));
      feedback("Saved for this Router.", "success");
    } catch {
      feedback("Could not apply keepalive settings.", "error");
    } finally {
      setBusy(false);
    }
  };
}
