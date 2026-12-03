/**
 * Cliente HTTP e utilitários compartilhados do Monitor Trânsito Rio.
 */

export function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  }[ch]));
}

export function normalizar(txt) {
  return String(txt || "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .trim();
}

export function showToast(message, type = "info") {
  const container = document.getElementById("toast-container");
  if (!container) return;
  const el = document.createElement("div");
  el.className = "toast";
  const borderColors = {
    info: "#38bdf8",
    success: "#22c55e",
    warning: "#f59e0b",
    error: "#ef4444",
  };
  el.style.borderLeftColor = borderColors[type] || borderColors.info;
  el.textContent = message;
  container.appendChild(el);
  setTimeout(() => {
    el.style.opacity = "0";
    el.style.transition = "opacity 0.25s";
    setTimeout(() => el.remove(), 260);
  }, 3400);
}

async function fetchJson(url, options = {}) {
  const resp = await fetch(url, options);
  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`;
    try {
      const err = await resp.json();
      if (err?.detail) detail = err.detail;
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  return resp.json();
}

export const api = {
  bootstrap: () => fetchJson("/api/bootstrap"),
  dashboard: () => fetchJson("/api/dashboard"),
  cameras: (refresh = false) => fetchJson(`/api/cameras?refresh=${refresh ? "true" : "false"}`),
  inspect: (lat, lon, zoom) =>
    fetchJson(`/api/inspect?lat=${encodeURIComponent(lat)}&lon=${encodeURIComponent(lon)}&zoom=${encodeURIComponent(zoom)}`),
  search: (q, includeCameras = true) =>
    fetchJson(`/api/search?q=${encodeURIComponent(q)}&include_cameras=${includeCameras ? "true" : "false"}`),
  route: (payload) =>
    fetchJson("/api/route", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  updateConfig: (payload) =>
    fetchJson("/api/config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
};
