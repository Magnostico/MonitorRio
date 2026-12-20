/**
 * Cliente HTTP e utilitários compartilhados do Monitor Trânsito Rio v9.2.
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

export function highlightMatch(text, query) {
  const safeText = esc(text);
  const tokens = String(query || "")
    .trim()
    .split(/\s+/)
    .filter((t) => t.length >= 2);
  if (!tokens.length) return safeText;

  const escaped = tokens.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const rx = new RegExp(`(${escaped.join("|")})`, "gi");
  return safeText.replace(rx, "<mark>$1</mark>");
}

export function renderQrSvg(containerEl, text, cellSize = 5) {
  if (!containerEl) return;
  if (typeof window.qrcode === "function") {
    const qr = window.qrcode(0, "M");
    qr.addData(text);
    qr.make();
    containerEl.innerHTML = qr.createSvgTag({ cellSize, margin: 2, scalable: true });
  } else {
    containerEl.innerHTML = `<div style="color:#0f172a; font-size:11px; padding:8px;">QR offline</div>`;
  }
}

export async function copyToClipboard(text, successMsg = "Copiado!") {
  try {
    await navigator.clipboard.writeText(text);
    showToast(successMsg, "success");
    return true;
  } catch {
    showToast("Não foi possível copiar automaticamente.", "warning");
    return false;
  }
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
  dashboard: (force = false) => fetchJson(`/api/dashboard?force=${force ? "true" : "false"}`),
  inspect: (lat, lon, zoom) =>
    fetchJson(`/api/inspect?lat=${encodeURIComponent(lat)}&lon=${encodeURIComponent(lon)}&zoom=${encodeURIComponent(zoom)}`),
  search: (q, limit = 7, signal = undefined) =>
    fetchJson(`/api/search?q=${encodeURIComponent(q)}&limit=${encodeURIComponent(limit)}`, { signal }),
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
