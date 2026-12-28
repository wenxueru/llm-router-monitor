function createTrendLayout(chartDefs) {
  const layoutKey = "router-monitor-trends";
  const defaultWidth = 460;
  const minWidth = 270;
  const grid = $("trends");
  let preferredWidth = defaultWidth;
  let columns = 1;

  function initialCharts() {
    const saved = readPreference(layoutKey);
    if (Number.isFinite(saved?.width) && saved.width >= minWidth)
      preferredWidth = saved.width;
    const remaining = new Map(chartDefs.map((def) => [def.id, def]));
    const ordered = [];
    if (Array.isArray(saved?.order)) {
      for (const id of saved.order) {
        if (!remaining.has(id)) continue;
        ordered.push(remaining.get(id));
        remaining.delete(id);
      }
    }
    return ordered.concat([...remaining.values()]);
  }

  function saveLayout() {
    savePreference(layoutKey, JSON.stringify({
      width: preferredWidth,
      order: [...grid.children].map((panel) => panel.dataset.chart),
    }));
  }

  function layoutGrid(width) {
    const gap = parseFloat(getComputedStyle(grid).columnGap);
    const capacity = Math.floor((width + gap) / (minWidth + gap));
    const desired = Math.round((width + gap) / (preferredWidth + gap));
    const next = Math.max(1, Math.min(capacity, desired));
    if (next === columns) return;
    columns = next;
    grid.style.setProperty("--columns", columns);
  }

  function columnWidth(count) {
    const gap = parseFloat(getComputedStyle(grid).columnGap);
    return (grid.clientWidth + gap) / count - gap;
  }

  function resizeGrid(width) {
    const available = grid.clientWidth;
    preferredWidth = Math.max(minWidth, Math.min(available, width));
    layoutGrid(available);
  }

  function movePanel(panel, target) {
    if (!target || target === panel) return;
    const panels = [...grid.children];
    if (panels.indexOf(panel) < panels.indexOf(target)) target.after(panel);
    else target.before(panel);
    saveLayout();
  }

  function bindTrendLayout() {
    const observer = new ResizeObserver(([entry]) => layoutGrid(entry.contentRect.width));
    observer.observe(grid);
    if (grid.clientWidth) layoutGrid(grid.clientWidth);

    grid.addEventListener("keydown", (event) => {
      const handle = event.target.closest("[data-action]");
      if (!handle || grid.dataset.drag) return;
      const panel = handle.closest("[data-chart]");
      const dx = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
      const dy = { ArrowUp: -1, ArrowDown: 1 }[event.key];
      if (handle.dataset.action === "resize") {
        if (!dx) return;
        const next = columns - dx;
        const width = next > 0 ? columnWidth(next) : 0;
        if (width >= minWidth) {
          resizeGrid(width);
          saveLayout();
        }
      } else {
        if (!dx && !dy) return;
        const panels = [...grid.children];
        movePanel(panel, panels[panels.indexOf(panel) + (dx || dy * columns)]);
        handle.focus();
      }
      event.preventDefault();
    });
    grid.addEventListener("dblclick", (event) => {
      if (!event.target.closest(".trend-resize")) return;
      preferredWidth = defaultWidth;
      layoutGrid(grid.clientWidth);
      saveLayout();
    });
    grid.addEventListener("pointerdown", startPanelDrag);
  }

  function startPanelDrag(event) {
    const handle = event.target.closest("[data-action]");
    if (!handle || event.button !== 0 || !event.isPrimary || grid.onpointermove) return;
    const panel = handle.closest("[data-chart]");
    const resize = handle.dataset.action === "resize";
    const start = panel.getBoundingClientRect();
    const bounds = grid.getBoundingClientRect();
    const previousWidth = preferredWidth;
    const previousColumns = columns;
    const hint = $("trend-size");
    const { pointerId, clientX, clientY } = event;
    let target, frame, hintWidth, active = false;
    const scrollStart = scrollY;

    function move(x, y) {
      const dx = Math.max(bounds.left - start.left, Math.min(x - clientX, bounds.right - start.right));
      const offsetY = y - clientY + scrollY - scrollStart;
      const dy = Math.max(bounds.top - start.top, Math.min(offsetY, bounds.bottom - start.bottom));
      panel.style.transform = `translate(${dx}px, ${dy}px)`;
      const next = document.elementFromPoint(x, y)?.closest("[data-chart]");
      if (target !== next) {
        target?.classList.remove("drop-target");
        target = next;
        target?.classList.add("drop-target");
      }
      const top = bounds.top + scrollStart - scrollY;
      const step = y < 44 && top < 0 ? -12
        : y > innerHeight - 44 && top + bounds.height > innerHeight ? 12 : 0;
      if (step)
        frame = requestAnimationFrame(() => {
          scrollBy(0, step);
          move(x, y);
        });
    }

    function cancel(e) {
      if (e.key === "Escape") finish(false);
    }
    handle.setPointerCapture(pointerId);
    document.addEventListener("keydown", cancel);
    grid.onpointermove = (e) => {
      if (e.pointerId !== pointerId) return;
      const dx = e.clientX - clientX, dy = e.clientY - clientY;
      if (!active && (resize ? Math.abs(dx) : Math.hypot(dx, dy)) < 4) return;
      if (!active) {
        active = true;
        grid.dataset.drag = handle.dataset.action;
        if (!resize) panel.classList.add("moving");
      }
      if (resize) {
        const last = columns;
        resizeGrid(start.width + dx);
        if (hint.hidden || columns !== last) {
          const label = columns === 1 ? "1 column · {width} px" : "{count} columns · {width} px";
          hint.textContent = t(label, { count: columns, width: panel.offsetWidth });
          hint.hidden = false;
          hintWidth = hint.offsetWidth;
        }
        hint.style.left = Math.max(4, Math.min(e.clientX, innerWidth - hintWidth - 8)) + "px";
        hint.style.top = Math.max(4, e.clientY - 36) + "px";
      } else {
        cancelAnimationFrame(frame);
        move(e.clientX, e.clientY);
      }
    };

    function finish(commit) {
      grid.onpointermove = grid.onpointerup = grid.onlostpointercapture = grid.onpointercancel = null;
      document.removeEventListener("keydown", cancel);
      if (handle.hasPointerCapture(pointerId)) handle.releasePointerCapture(pointerId);
      if (!active) return;
      cancelAnimationFrame(frame);
      delete grid.dataset.drag;
      if (resize) {
        hint.hidden = true;
        if (commit && previousColumns !== columns) {
          preferredWidth = columnWidth(columns);
          saveLayout();
        } else {
          preferredWidth = previousWidth;
          layoutGrid(grid.clientWidth);
        }
      } else {
        panel.classList.remove("moving");
        panel.style.transform = "";
        target?.classList.remove("drop-target");
        if (commit) movePanel(panel, target);
      }
    }
    grid.onpointerup = grid.onlostpointercapture = grid.onpointercancel = (e) => {
      if (e.pointerId === pointerId) finish(e.type === "pointerup");
    };
  }

  function renderTrendLayout() {
    if (!grid.children.length) {
      grid.innerHTML = initialCharts().map(({ id }) => `
        <section class="panel" data-chart="${id}" id="trend-${id}">
          <div class="trend-heading">
            <h3><button class="trend-move" type="button" data-action="move" id="title-${id}"></button></h3>
            <span class="hint"><strong id="latest-${id}"></strong><span id="note-${id}"></span></span>
          </div>
          <div class="plot" id="plot-${id}"></div>
          <button class="trend-resize" type="button" data-action="resize" id="resize-${id}"></button>
        </section>`).join("");
      bindTrendLayout();
    }
    for (const def of chartDefs) {
      const title = $("title-" + def.id);
      title.textContent = t(def.title);
      title.title = t("Move {title} · drag or use arrow keys", { title: t(def.title) });
      $("note-" + def.id).title = t(def.note);
      const resize = $("resize-" + def.id);
      resize.title = t("Resize all charts · drag or use ← → · double-click to reset");
      resize.setAttribute("aria-label", resize.title);
      $("plot-" + def.id).setAttribute("aria-label", t(def.title));
    }
  }

  return renderTrendLayout;
}
