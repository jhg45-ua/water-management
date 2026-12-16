const POLL_MS = 2000;

const dom = {
  connectionBadge: document.getElementById("connection-badge"),
  lastUpdated: document.getElementById("last-updated"),
  btnRefresh: document.getElementById("btn-refresh"),
  alertsBanner: document.getElementById("alerts-banner"),
  commandFeedback: document.getElementById("command-feedback"),
  kpiTotal: document.getElementById("kpi-total"),
  kpiWatering: document.getElementById("kpi-watering"),
  kpiAlerts: document.getElementById("kpi-alerts"),
  kpiErrors: document.getElementById("kpi-errors"),
  stationsBody: document.getElementById("stations-body"),
  operatorsBody: document.getElementById("operators-body"),
  wateringsBody: document.getElementById("waterings-body"),
  auditBody: document.getElementById("audit-body"),
  filterLevel: document.getElementById("filter-level"),
  filterSource: document.getElementById("filter-source"),
  filterLimit: document.getElementById("filter-limit"),
};

// Escapa caracteres HTML para evitar XSS al pintar datos recibidos de la API
function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function badge(text, variant = "muted") {
  return `<span class="badge badge-${variant}">${escapeHtml(text)}</span>`;
}

function statusVariant(status) {
  const map = {
    ACTIVE: "ok",
    WATERING: "info",
    OUT_OF_SERVICE: "warn",
    LEAK: "danger",
    DISCONNECTED: "muted",
  };
  return map[status] || "muted";
}

function keyVariant(keyStatus) {
  const map = { ACTIVE: "ok", REVOKED: "danger", NONE: "muted" };
  return map[keyStatus] || "muted";
}

function levelVariant(level) {
  const map = { ERROR: "danger", SECURITY: "danger", WARNING: "warn", INFO: "info" };
  return map[level] || "muted";
}

function formatNum(value) {
  const num = Number(value);
  return Number.isFinite(num) ? num.toFixed(1) : "0.0";
}

function renderKpis(stations, waterings, events) {
  const alertsCount = stations.filter((s) => s.weather?.alert || s.status === "LEAK").length;
  const errorsCount = events.filter((e) => e.level === "ERROR" || e.level === "SECURITY").length;

  dom.kpiTotal.textContent = String(stations.length);
  dom.kpiWatering.textContent = String(waterings.length);
  dom.kpiAlerts.textContent = String(alertsCount);
  dom.kpiErrors.textContent = String(errorsCount);
}

function renderAlertsBanner(stations, connectionError = null, weatherSvc = null) {
  const notices = [];

  if (weatherSvc && weatherSvc.available === false) {
    notices.push("Imposible acceder al clima. Conexión con OpenWeather no disponible.");
  }

  if (connectionError) {
    notices.push(`Sin conexión con API_Central: ${connectionError}`);
  }

  for (const s of stations) {
    if (s.status === "LEAK") {
      notices.push(`FUGA detectada en ${s.ws_id} (${s.location})`);
    }
    if (s.comm_error) {
      notices.push(`Imposible conectar con ${s.ws_id}. ${s.comm_error}`);
    }
    if (s.weather?.alert) {
      const extra = s.pending_weather_stop ? " — parada pendiente al terminar riego" : "";
      notices.push(
        `Alerta WM_W en ${s.ws_id} (${s.weather.city}): ${s.weather.reason || s.weather.condition}${extra}`
      );
    }
  }

  if (notices.length === 0) {
    dom.alertsBanner.hidden = true;
    dom.alertsBanner.textContent = "";
    return;
  }

  dom.alertsBanner.hidden = false;
  dom.alertsBanner.innerHTML = notices.map((msg) => `<div>• ${escapeHtml(msg)}</div>`).join("");
}

function renderStations(stations) {
  if (stations.length === 0) {
    dom.stationsBody.innerHTML =
      '<tr><td colspan="7" class="empty">No hay estaciones registradas todavía.</td></tr>';
    return;
  }

  dom.stationsBody.innerHTML = stations
    .map((s) => {
      const w = s.weather || {};
      const hasAlert = Boolean(w.alert) || s.status === "LEAK";
      const tempText = w.temp_c !== null && w.temp_c !== undefined ? `${formatNum(w.temp_c)} °C` : "--";
      const condText = w.condition || "Sin datos";

      const weatherBlock = `
        <div><strong>${escapeHtml(w.city || s.location)}</strong> · ${escapeHtml(tempText)}</div>
        <span class="small-meta">${escapeHtml(condText)}</span>
        ${w.alert ? `<div style="margin-top:0.25rem">${badge("ALERTA CLIMA", "danger")}</div>` : ""}
        ${w.reason ? `<span class="small-meta">${escapeHtml(w.reason)}</span>` : ""}
        ${s.pending_weather_stop ? `<div style="margin-top:0.25rem">${badge("Parada tras riego", "warn")}</div>` : ""}
      `;

      const tokenText = s.token_expires_at ? `Token hasta ${new Date(s.token_expires_at).toLocaleString()}` : "Token sin verificar";
      const keyBlock = `
        ${badge(s.key_status || "NONE", keyVariant(s.key_status))}
        <span class="small-meta">${escapeHtml(tokenText)}</span>
        ${s.key_fingerprint ? `<span class="small-meta"><span class="code-pill">${escapeHtml(s.key_fingerprint)}</span></span>` : '<span class="small-meta">Sin huella</span>'}
        ${s.comm_error ? `<div style="margin-top:0.25rem">${badge("ERROR COMUNICACIÓN", "danger")}</div><span class="small-meta">${escapeHtml(s.comm_error)}</span>` : ""}
      `;

      const regBlock = `
        <div>Reg: ${badge(s.registered ? "Sí" : "No", s.registered ? "ok" : "muted")}</div>
        <div style="margin-top:0.25rem">Auth: ${badge(s.authenticated ? "Sí" : "No", s.authenticated ? "ok" : "muted")}</div>
      `;

      const irrigationBlock = `
        <div>Caudal: <strong>${formatNum(s.flow)} L/s</strong> · Vol: ${formatNum(s.volume)} L</div>
        <span class="small-meta">Total: ${formatNum(s.total)} L · Op: ${escapeHtml(s.operator || "-")}</span>
      `;

      const wsAttr = escapeHtml(s.ws_id);
      return `
        <tr class="${hasAlert ? "row-alert" : ""}">
          <td>
            <strong>${wsAttr}</strong>
            <span class="small-meta">${escapeHtml(s.location || "-")}</span>
          </td>
          <td>
            ${badge(s.status, statusVariant(s.status))}
            <span class="small-meta">${escapeHtml(s.last_seen || "-")}</span>
          </td>
          <td>${regBlock}</td>
          <td>${keyBlock}</td>
          <td>${irrigationBlock}</td>
          <td>${weatherBlock}</td>
          <td>
            <div class="actions">
              <button class="btn btn-xs btn-primary" data-ws="${wsAttr}" data-action="start">Regar</button>
              <button class="btn btn-xs btn-warn" data-ws="${wsAttr}" data-action="block">Bloquear</button>
              <button class="btn btn-xs btn-ok" data-ws="${wsAttr}" data-action="activate">Activar</button>
              <button class="btn btn-xs btn-danger" data-ws="${wsAttr}" data-action="revoke_key">Revocar clave</button>
            </div>
          </td>
        </tr>
      `;
    })
    .join("");
}

function renderOperators(operators) {
  if (operators.length === 0) {
    dom.operatorsBody.innerHTML = '<tr><td colspan="3" class="empty">Sin operarios registrados.</td></tr>';
    return;
  }

  dom.operatorsBody.innerHTML = operators
    .map((op) => {
      const activeCell = op.active_ws
        ? badge(`Regando en ${op.active_ws}`, "info")
        : badge("Disponible", "muted");
      return `
        <tr>
          <td><strong>${escapeHtml(op.operator_id)}</strong></td>
          <td>${escapeHtml(op.name || "-")}</td>
          <td>${activeCell}</td>
        </tr>
      `;
    })
    .join("");
}

function renderWaterings(waterings) {
  if (waterings.length === 0) {
    dom.wateringsBody.innerHTML = '<tr><td colspan="5" class="empty">No hay riegos en curso.</td></tr>';
    return;
  }

  dom.wateringsBody.innerHTML = waterings
    .map(
      (w) => `
      <tr>
        <td><strong>${escapeHtml(w.ws_id)}</strong></td>
        <td>${escapeHtml(w.operator_id || "-")}</td>
        <td>${formatNum(w.flow)} L/s</td>
        <td>${formatNum(w.volume)} L</td>
        <td><span class="small-meta">${escapeHtml(w.started_at || "-")}</span></td>
      </tr>
    `
    )
    .join("");
}

function renderAudit(events) {
  if (events.length === 0) {
    dom.auditBody.innerHTML =
      '<tr><td colspan="6" class="empty">Sin eventos para los filtros seleccionados.</td></tr>';
    return;
  }

  dom.auditBody.innerHTML = events
    .map((ev) => {
      const isAlertRow = ev.level === "ERROR" || ev.level === "SECURITY";
      return `
        <tr class="${isAlertRow ? "row-alert" : ""}">
          <td><span class="small-meta">${escapeHtml(ev.timestamp)}</span></td>
          <td>${badge(ev.level || "INFO", levelVariant(ev.level))}</td>
          <td><strong>${escapeHtml(ev.source)}</strong></td>
          <td>
            <div>${escapeHtml(ev.actor)}</div>
            <span class="code-pill">${escapeHtml(ev.ip || "-")}</span>
          </td>
          <td><span class="code-pill">${escapeHtml(ev.action)}</span></td>
          <td>${escapeHtml(ev.details || "-")}</td>
        </tr>
      `;
    })
    .join("");
}

let pollTimer = null;
let feedbackTimer = null;
let isLoading = false;

function showFeedback(message, isError = false) {
  dom.commandFeedback.hidden = false;
  dom.commandFeedback.className = `banner ${isError ? "banner-danger" : "banner-info"}`;
  dom.commandFeedback.textContent = message;

  clearTimeout(feedbackTimer);
  feedbackTimer = setTimeout(() => {
    dom.commandFeedback.hidden = true;
  }, 4500);
}

async function fetchJson(url, options = {}) {
  const response = await fetch(url, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.error || `HTTP ${response.status}`);
  }
  return data;
}

function buildAuditUrl() {
  const params = new URLSearchParams();
  params.set("limit", dom.filterLimit.value || "50");
  if (dom.filterLevel.value) params.set("level", dom.filterLevel.value);
  if (dom.filterSource.value) params.set("source", dom.filterSource.value);
  return `/api/audit?${params.toString()}`;
}

async function refreshAll() {
  if (isLoading) return;
  isLoading = true;

  try {
    const [stationsRes, operatorsRes, wateringsRes, auditRes, weatherSvc] = await Promise.all([
      fetchJson("/api/stations"),
      fetchJson("/api/operators"),
      fetchJson("/api/waterings"),
      fetchJson(buildAuditUrl()),
      fetchJson("/api/weather-status").catch(() => null),
    ]);

    const stations = stationsRes.stations || [];
    const operators = operatorsRes.operators || [];
    const waterings = wateringsRes.waterings || [];
    const events = auditRes.events || [];

    renderKpis(stations, waterings, events);
    renderAlertsBanner(stations, null, weatherSvc);
    renderStations(stations);
    renderOperators(operators);
    renderWaterings(waterings);
    renderAudit(events);

    dom.connectionBadge.className = "badge badge-ok";
    dom.connectionBadge.textContent = "Conectado";
    dom.lastUpdated.textContent = `Última actualización: ${new Date().toLocaleTimeString()}`;
  } catch (err) {
    dom.connectionBadge.className = "badge badge-danger";
    dom.connectionBadge.textContent = "Desconectado";
    renderAlertsBanner([], err.message);
  } finally {
    isLoading = false;
  }
}

async function sendCommand(wsId, action) {
  const payload = { action };

  if (action === "start") {
    const raw = window.prompt(`Duración del riego para ${wsId} (segundos):`, "30");
    if (raw === null) return;
    const duration = Number(raw);
    if (!Number.isInteger(duration) || duration <= 0) {
      showFeedback("La duración debe ser un número entero positivo.", true);
      return;
    }
    payload.duration = duration;
  }

  if (action === "revoke_key") {
    const ok = window.confirm(
      `¿Revocar la clave simétrica de ${wsId}? La estación pasará a OUT_OF_SERVICE hasta re-autenticarse.`
    );
    if (!ok) return;
  }

  try {
    const res = await fetchJson(`/api/stations/${encodeURIComponent(wsId)}/commands`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    showFeedback(`${res.ws_id} [${res.action}]: ${res.message}`, !res.ok);
    await refreshAll();
  } catch (err) {
    showFeedback(`Error ejecutando ${action} en ${wsId}: ${err.message}`, true);
  }
}

function scheduleNextPoll() {
  clearTimeout(pollTimer);
  pollTimer = setTimeout(async () => {
    await refreshAll();
    scheduleNextPoll();
  }, POLL_MS);
}

// Delegación de eventos para los botones de acciones de cada estación
dom.stationsBody.addEventListener("click", (event) => {
  const btn = event.target.closest("button[data-action]");
  if (!btn) return;
  sendCommand(btn.dataset.ws, btn.dataset.action);
});

dom.btnRefresh.addEventListener("click", refreshAll);
dom.filterLevel.addEventListener("change", refreshAll);
dom.filterSource.addEventListener("change", refreshAll);
dom.filterLimit.addEventListener("change", refreshAll);

// Arranque inicial
refreshAll().then(scheduleNextPoll);