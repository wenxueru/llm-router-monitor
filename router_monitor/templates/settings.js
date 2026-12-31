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
  const router = $("keepalive-router");
  const modeNotes = {
    off: "Keepalive is off.",
    adaptive: "Warm idle workers and pause for inference traffic.",
    unconditional: "Refill successful requests immediately to maintain concurrency, including during inference traffic.",
  };
  let savedView, pending;

  async function requestSettings(settings) {
    // An unselected <select> must never fall back to the server's first Router.
    if (router && !router.value) {
      resetSettings();
      return;
    }
    const query = routerQuery(router?.value ?? CONFIG.router);
    const endpoint = "/settings/keepalive" + (query ? "?" + query : "");
    const request = readJSON(endpoint, settings && {
      method: "PUT",
      headers: {
        "Content-Type": "application/json",
        "X-Router-URL": encodeURIComponent(savedView.router_url),
      },
      body: JSON.stringify(settings),
    });
    pending = request;
    if (router) router.disabled = !!settings;
    fields.disabled = save.disabled = true;
    feedback(settings ? "Applying…" : "Loading keepalive settings…");
    try {
      const view = await request;
      // A closed dialog can be reopened for another Router before this request settles.
      if (pending !== request) return;
      fill(view);
      fields.hidden = false;
      fields.disabled = save.disabled = !view.editable;
      if (settings) feedback("Saved for this Router.", "success");
      else if (!view.supported) feedback(view.editable ? "Turn off keepalive for this Router." : "Keepalive is available for SGLang Routers.");
      else if (!view.editable) feedback("Open the local or forwarded dashboard to edit.");
      else feedback("Changes last until Monitor restarts.");
    } catch (error) {
      if (pending !== request) return;
      if (error.status === 409) {
        resetSettings();
        feedback("Router address changed. Reopen settings.", "error");
        return;
      }
      fields.disabled = save.disabled = !settings;
      feedback(settings ? "Could not apply keepalive settings." : "Could not load keepalive settings.", "error");
    } finally {
      if (pending === request) {
        pending = undefined;
        if (router) router.disabled = false;
      }
    }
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
    savedView = view;
    for (const input of inputs) input.value = String(savedView.settings[input.dataset.keepalive]);
    for (const option of $("keepalive-mode").options)
      option.disabled = !view.supported && option.value !== "off";
    models.fill(view);
    modeNote();
  }

  function resetSettings() {
    pending = savedView = undefined;
    if (router) router.disabled = false;
    fields.hidden = fields.disabled = save.disabled = true;
  }
  if (router) router.onchange = () => {
    resetSettings();
    return requestSettings();
  };
  keepalive.disabled = !!router;
  toggle.onclick = () => {
    resetSettings();
    showPanel(false);
    dialog.showModal();
    toggle.setAttribute("aria-expanded", "true");
  };
  $("settings-close").onclick = () => dialog.close();
  dialog.addEventListener("cancel", event => {
    const hasDraft = savedView && (
      models.hasDraft() || inputs.some(input =>
        !input.disabled && input.value !== String(savedView.settings[input.dataset.keepalive]),
      )
    );
    if (pending || hasDraft) event.preventDefault();
  });
  dialog.addEventListener("close", () => {
    toggle.setAttribute("aria-expanded", "false");
    toggle.focus();
  });
  display.onclick = () => showPanel(false);
  keepalive.onclick = () => {
    showPanel(true);
    if (!pending && !savedView) return requestSettings();
  };
  $("keepalive-mode").onchange = modeNote;
  const advanced = $("keepalive-advanced");
  form.addEventListener("invalid", event => {
    if (advanced.contains(event.target)) advanced.open = true;
  }, true);
  form.onsubmit = event => {
    event.preventDefault();
    if (!savedView || save.disabled) return;
    const settings = {...savedView.settings};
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
    return requestSettings(settings);
  };

  return function syncKeepaliveRouters(endpoints, replaced) {
    const selected = router.value || CONFIG.router;
    // Keep the select's display button intact when the fleet changes.
    const options = router.options;
    options.length = 0;
    for (const name of endpoints.keys()) options[options.length] = new Option(name, name);
    keepalive.disabled = !endpoints.size;
    router.value = endpoints.has(selected) ? selected : (options[0]?.value ?? "");
    if (replaced.has(selected)) {
      resetSettings();
      showPanel(false);
    }
  };
}
