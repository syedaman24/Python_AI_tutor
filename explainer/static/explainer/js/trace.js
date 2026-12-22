(function () {
  "use strict";
  const dataNode = document.getElementById("trace-data");
  const container = document.querySelector("[data-trace-controls]");
  if (!dataNode || !container) return;

  const steps = JSON.parse(dataNode.textContent) || [];
  const slider = document.getElementById("trace-slider");
  const currentLabel = document.getElementById("trace-step-label");
  const lineLabel = document.getElementById("trace-line-label");
  const functionLabel = document.getElementById("trace-function-label");
  const variables = document.getElementById("trace-variables");
  const stdout = document.getElementById("trace-stdout");
  const svg = document.getElementById("trace-frame-svg");
  const aliasCaption = document.getElementById("alias-caption");
  const prev = document.getElementById("trace-prev");
  const next = document.getElementById("trace-next");
  const play = document.getElementById("trace-play");
  const output = document.getElementById("trace-slider-value");
  const lines = Array.from(document.querySelectorAll(".trace-code-line"));
  let index = 0;
  let timer = null;
  const NS = "http://www.w3.org/2000/svg";

  function el(name, attrs, text) {
    const node = document.createElementNS(NS, name);
    Object.entries(attrs || {}).forEach(([key, value]) => node.setAttribute(key, value));
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function renderVariables(step) {
    variables.replaceChildren();
    const localEntries = Object.entries(step.locals || {});
    const globalEntries = Object.entries(step.globals || {});
    const visible = step.function === "<module>" ? localEntries : localEntries;
    const entries = visible.length ? visible : globalEntries;
    const shared = new Set((step.aliases || []).flat());
    if (!entries.length) {
      const empty = document.createElement("p");
      empty.className = "muted-copy";
      empty.textContent = "No user variables in this frame.";
      variables.append(empty);
      return;
    }
    entries.slice(0, 16).forEach(([name, value]) => {
      const row = document.createElement("div");
      row.className = "variable-row";
      const key = document.createElement("span");
      key.className = "variable-name";
      key.textContent = name;
      const val = document.createElement("span");
      val.className = "variable-value" + (shared.has("local." + name) || shared.has("global." + name) ? " shared" : "");
      val.textContent = value && value.value !== undefined ? value.value : String(value);
      val.title = val.textContent;
      row.append(key, val);
      variables.append(row);
    });
    aliasCaption.textContent = shared.size ? "Linked values point to the same mutable object." : "Shared references appear as linked names.";
  }

  function renderFrames(step) {
    svg.replaceChildren();
    const defs = el("defs");
    const marker = el("marker", { id: "arrowhead", markerWidth: "7", markerHeight: "7", refX: "5", refY: "3.5", orient: "auto" });
    marker.append(el("path", { d: "M0,0 L6,3.5 L0,7", fill: "none", stroke: "#38a394", "stroke-width": "1.2" }));
    defs.append(marker);
    svg.append(defs);
    const locals = step.locals || {};
    const globals = step.globals || {};
    const isGlobal = step.function === "<module>" || step.function === "sandbox";
    const frames = isGlobal ? [{ name: "GLOBAL FRAME", values: locals }] : [
      { name: "GLOBAL FRAME", values: globals },
      { name: (step.function || "FUNCTION") + "()", values: locals },
    ];
    const height = Math.max(100, frames.length * 69 + 7);
    svg.setAttribute("viewBox", "0 0 360 " + height);
    const coordinates = {};
    frames.forEach((frame, frameIndex) => {
      const x = frameIndex ? 185 : 8;
      const y = 6;
      const boxWidth = frameIndex ? 167 : 167;
      const visible = Object.entries(frame.values).filter(([key]) => !key.startsWith("__")).slice(0, 5);
      const boxHeight = 29 + Math.max(1, visible.length) * 15;
      svg.append(el("rect", { x, y, width: boxWidth, height: boxHeight, rx: "5", class: "frame-box" }));
      svg.append(el("text", { x: x + 9, y: y + 13, class: "frame-title" }, frame.name.slice(0, 22)));
      visible.forEach(([key, value], rowIndex) => {
        const rowY = y + 28 + rowIndex * 15;
        const sharedKey = Object.values(step.aliases || {}).some((group) => group.some((label) => label.endsWith("." + key)));
        const text = el("text", { x: x + 9, y: rowY, class: "frame-var" + (sharedKey ? " shared" : "") }, key.slice(0, 11));
        const valueText = value && value.value !== undefined ? value.value : String(value);
        svg.append(text);
        svg.append(el("text", { x: x + 63, y: rowY, class: "frame-value" }, valueText.slice(0, 14)));
        coordinates[key] = { x: x + 40, y: rowY - 3 };
      });
    });
    (step.aliases || []).forEach((group) => {
      const names = group.map((label) => label.split(".").pop());
      const from = coordinates[names[0]];
      const to = coordinates[names[1]];
      if (from && to && (from.x !== to.x || from.y !== to.y)) {
        svg.append(el("path", { d: "M" + from.x + " " + from.y + " C140 " + from.y + ", 150 " + to.y + ", " + to.x + " " + to.y, class: "alias-link" }));
      }
    });
  }

  function showStep(requested) {
    if (!steps.length) {
      currentLabel.textContent = "Step 0 / 0";
      prev.disabled = next.disabled = play.disabled = slider.disabled = true;
      variables.innerHTML = "";
      const empty = document.createElement("p");
      empty.className = "muted-copy";
      empty.textContent = "No trace steps available.";
      variables.append(empty);
      return;
    }
    index = Math.max(0, Math.min(steps.length - 1, requested));
    const step = steps[index];
    currentLabel.textContent = "Step " + (index + 1) + " / " + steps.length;
    lineLabel.textContent = step.line_no || "—";
    functionLabel.textContent = step.function || "global";
    slider.value = String(index + 1);
    output.value = String(index + 1);
    stdout.textContent = step.stdout || step.message || "—";
    prev.disabled = index === 0;
    next.disabled = index >= steps.length - 1;
    lines.forEach((line) => {
      const active = Number(line.dataset.line) === Number(step.line_no);
      line.classList.toggle("active", active);
      if (active) line.scrollIntoView({ block: "nearest", behavior: "smooth" });
    });
    renderVariables(step);
    renderFrames(step);
  }

  slider.max = String(Math.max(1, steps.length));
  prev.addEventListener("click", () => showStep(index - 1));
  next.addEventListener("click", () => showStep(index + 1));
  slider.addEventListener("input", () => showStep(Number(slider.value) - 1));
  lines.forEach((line) => line.addEventListener("click", () => {
    const matching = steps.map((step, stepIndex) => step.line_no === Number(line.dataset.line) ? stepIndex : -1).filter((value) => value >= 0);
    if (matching.length) showStep(matching[matching.length - 1]);
  }));
  play.addEventListener("click", () => {
    if (timer) {
      window.clearInterval(timer);
      timer = null;
      play.innerHTML = "▶ <span>Play</span>";
      play.setAttribute("aria-label", "Play trace");
      return;
    }
    if (index >= steps.length - 1) showStep(0);
    play.innerHTML = "Ⅱ <span>Pause</span>";
    play.setAttribute("aria-label", "Pause trace");
    timer = window.setInterval(() => {
      if (index >= steps.length - 1) {
        window.clearInterval(timer);
        timer = null;
        play.innerHTML = "▶ <span>Play</span>";
        play.setAttribute("aria-label", "Play trace");
      } else showStep(index + 1);
    }, 750);
  });
  if (steps.length) {
    const firstUseful = steps.findIndex((step) =>
      Object.keys(step.locals || {}).length > 0 ||
      Object.keys(step.globals || {}).length > 0 ||
      Boolean(step.stdout)
    );
    showStep(firstUseful >= 0 ? firstUseful : 0);
  } else {
    showStep(0);
  }
})();
