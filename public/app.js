const defaults = {
  families: 3,
  variants: 3,
  replicas: 4,
  conflictPct: 67,
};

const state = { simulation: null, telemetry: null, signal: "trace" };
const controls = Object.keys(defaults).map((id) => document.getElementById(id));
const errorBanner = document.getElementById("error-banner");

function text(id, value) {
  document.getElementById(id).textContent = value;
}

function queryString() {
  const params = new URLSearchParams();
  controls.forEach((control) => params.set(control.id, control.value));
  return params.toString();
}

function updateOutputs() {
  controls.forEach((control) => {
    const suffix = control.id === "conflictPct" ? "%" : "";
    text(`${control.id}-value`, `${control.value}${suffix}`);
  });
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function renderCollisionGroups(groups) {
  const target = document.getElementById("collision-groups");
  target.innerHTML = groups
    .map((group) => {
      const names = group.originalNames
        .map((name) => `<code>${escapeHtml(name)}</code>`)
        .join("");
      const metadata = group.instruments
        .map(
          (instrument, index) =>
            `<span>${escapeHtml(instrument)} · ${escapeHtml(group.units[index])}</span>`,
        )
        .join("");
      const label = group.metadataConflict ? "metadata conflict" : "quiet collision";
      const tagClass = group.metadataConflict ? "" : " quiet";
      return `
        <article class="collision-row">
          <div class="family-name">${escapeHtml(group.title)}</div>
          <div class="source-names">${names}</div>
          <div class="collapse-arrow" aria-hidden="true">→</div>
          <div class="export-name">
            <code>${escapeHtml(group.underscoreName)}</code>
            <span class="conflict-tag${tagClass}">${label}</span>
          </div>
          <div class="metadata-line">${metadata}</div>
        </article>
      `;
    })
    .join("");
}

function renderSimulation(simulation) {
  const summary = simulation.summary;
  text("hero-source", summary.originalMetricNames);
  text("hero-exported", summary.underscoreMetricNames);
  text("hero-loss", `${summary.identityLossPct}%`);
  text("source-series", summary.sourceSeries);
  text("dropped-series", summary.droppedSeries);
  text("fan-in", summary.fanInRatio);
  text("conflicting-families", summary.conflictingFamilies);
  text("underscore-names", summary.underscoreMetricNames);
  text("utf8-names", summary.utf8MetricNames);
  renderCollisionGroups(simulation.collisionGroups);
}

function evidenceFor(signal) {
  const telemetry = state.telemetry;
  if (!telemetry || !state.simulation) return {};
  const firstGroup = state.simulation.collisionGroups[0];
  if (signal === "log") {
    return {
      severity: firstGroup.metadataConflict ? "ERROR" : "WARN",
      body: "metric metadata conflict after name escaping",
      trace_id: telemetry.traceId,
      "metric.exported_name": firstGroup.underscoreName,
      "metric.original_names": firstGroup.originalNames,
      "metric.series.dropped": firstGroup.droppedSeries,
    };
  }
  if (signal === "metric") {
    const metrics = telemetry.resourceMetrics[0].scopeMetrics[0].metrics;
    return {
      name: "telemetry.metric.identity_loss",
      value: state.simulation.summary.identityLossPct,
      unit: "%",
      correlated_metrics: metrics.map((metric) => metric.name),
      strategy: "underscores",
    };
  }
  return {
    span: "prometheus.escape metric family",
    event: "metric.name.collision",
    trace_id: telemetry.traceId,
    "metric.exported_name": firstGroup.underscoreName,
    "metric.original_names": firstGroup.originalNames,
    instruments: firstGroup.instruments,
    units: firstGroup.units,
  };
}

function renderEvidence() {
  const code = document.querySelector("#evidence code");
  code.textContent = JSON.stringify(evidenceFor(state.signal), null, 2);
}

async function load() {
  updateOutputs();
  errorBanner.hidden = true;
  try {
    const query = queryString();
    const [simulationResponse, telemetryResponse] = await Promise.all([
      fetch(`/api/simulate?${query}`),
      fetch(`/api/telemetry?${query}`),
    ]);
    if (!simulationResponse.ok || !telemetryResponse.ok) {
      throw new Error("The XQuery model did not return a successful response.");
    }
    state.simulation = await simulationResponse.json();
    state.telemetry = await telemetryResponse.json();
    renderSimulation(state.simulation);
    renderEvidence();
  } catch (error) {
    errorBanner.textContent = error.message;
    errorBanner.hidden = false;
  }
}

let debounce;
controls.forEach((control) => {
  control.addEventListener("input", () => {
    updateOutputs();
    clearTimeout(debounce);
    debounce = setTimeout(load, 120);
  });
});

document.getElementById("reset").addEventListener("click", () => {
  controls.forEach((control) => {
    control.value = defaults[control.id];
  });
  load();
});

document.querySelectorAll(".signal-tab").forEach((button) => {
  button.addEventListener("click", () => {
    document.querySelectorAll(".signal-tab").forEach((item) => {
      item.classList.toggle("active", item === button);
    });
    state.signal = button.dataset.signal;
    renderEvidence();
  });
});

load();
