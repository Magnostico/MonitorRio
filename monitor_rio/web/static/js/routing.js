/**
 * Planejador de Rotas com Trânsito Ao Vivo + Integração Completa Waze.
 */

import { api, esc, normalizar, showToast } from "./api.js";

export class RoutePlanner {
  constructor(mapCtrl, callbacks = {}) {
    this.mapCtrl = mapCtrl;
    this.callbacks = callbacks;
    this.bairros = [];

    this.origin = null; // { nome, lat, lon }
    this.dest = null;   // { nome, lat, lon }
    this.currentPayload = null;
    this.selectedRouteIdx = 0;
    this.activeDetailTab = "cams"; // "cams" | "alerts" | "steps"

    // DOM
    this.originInput = document.getElementById("route-origin");
    this.destInput = document.getElementById("route-dest");
    this.originDropdown = document.getElementById("origin-dropdown");
    this.destDropdown = document.getElementById("dest-dropdown");
    this.avoidTollsCb = document.getElementById("route-avoid-tolls");
    this.routeTypeSel = document.getElementById("route-type");
    this.resultsEl = document.getElementById("route-results");
    this.pickBanner = document.getElementById("pick-banner");
    this.pickBannerText = document.getElementById("pick-banner-text");

    // Waze Banner
    this.wazeBanner = document.getElementById("waze-route-banner");
    this.wazeBannerSummary = document.getElementById("waze-banner-summary");
    this.wazeBannerDirLink = document.getElementById("link-waze-banner-dir");

    this._bindEvents();
  }

  setBairros(bairros) {
    this.bairros = bairros || [];
  }

  _bindEvents() {
    this._setupAutocomplete("origin", this.originInput, this.originDropdown);
    this._setupAutocomplete("dest", this.destInput, this.destDropdown);

    document.getElementById("btn-calc-route")?.addEventListener("click", () => this.calculate());
    document.getElementById("btn-clear-route")?.addEventListener("click", () => this.clear());
    document.getElementById("btn-swap-route")?.addEventListener("click", () => this.swap());

    document.getElementById("btn-pick-origin")?.addEventListener("click", () => this.startPick("origin"));
    document.getElementById("btn-pick-dest")?.addEventListener("click", () => this.startPick("dest"));
    document.getElementById("btn-cancel-pick")?.addEventListener("click", () => this.cancelPick());

    document.getElementById("btn-gps-origin")?.addEventListener("click", () => this.useMyLocation());

    document.getElementById("btn-waze-focus-origin")?.addEventListener("click", () => {
      if (this.currentPayload?.links?.waze_embed_origin_url) {
        this.callbacks.onSetWazeUrl?.(this.currentPayload.links.waze_embed_origin_url);
      }
    });
    document.getElementById("btn-waze-focus-mid")?.addEventListener("click", () => {
      if (this.currentPayload?.links?.waze_embed_mid_url) {
        this.callbacks.onSetWazeUrl?.(this.currentPayload.links.waze_embed_mid_url);
      }
    });
    document.getElementById("btn-waze-focus-dest")?.addEventListener("click", () => {
      if (this.currentPayload?.links?.waze_embed_dest_url) {
        this.callbacks.onSetWazeUrl?.(this.currentPayload.links.waze_embed_dest_url);
      }
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        this.cancelPick();
        this.originDropdown.classList.remove("open");
        this.destDropdown.classList.remove("open");
      }
    });

    document.addEventListener("click", (e) => {
      if (!e.target.closest("#origin-wrap")) this.originDropdown.classList.remove("open");
      if (!e.target.closest("#dest-wrap")) this.destDropdown.classList.remove("open");
    });
  }

  _setupAutocomplete(kind, inputEl, dropdownEl) {
    inputEl.addEventListener("input", () => {
      if (kind === "origin") this.origin = null;
      else this.dest = null;

      const q = normalizar(inputEl.value);
      if (!q) {
        dropdownEl.classList.remove("open");
        return;
      }

      const matches = this.bairros
        .filter((b) => normalizar(b.nome).includes(q))
        .slice(0, 7);

      let html = matches
        .map(
          (b) => `
          <div class="dropdown-item" data-nome="${esc(b.nome)}" data-lat="${b.lat}" data-lon="${b.lon}">
            <span>📍 ${esc(b.nome)}</span>
            <span class="dropdown-sub">Rio</span>
          </div>`
        )
        .join("");

      html += `
        <div class="dropdown-item" data-remote="1">
          <span>🔎 Buscar endereço "<b>${esc(inputEl.value.trim())}</b>"</span>
          <span class="dropdown-sub">Nominatim</span>
        </div>`;

      dropdownEl.innerHTML = html;
      dropdownEl.classList.add("open");

      dropdownEl.querySelectorAll(".dropdown-item").forEach((el) => {
        el.addEventListener("click", async () => {
          dropdownEl.classList.remove("open");
          if (el.dataset.remote) {
            await this._resolveTextPoint(kind, inputEl.value.trim());
          } else {
            this.setPoint(kind, {
              nome: el.dataset.nome,
              lat: Number(el.dataset.lat),
              lon: Number(el.dataset.lon),
            }, false);
          }
        });
      });
    });

    inputEl.addEventListener("keydown", async (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        dropdownEl.classList.remove("open");
        await this._resolveTextPoint(kind, inputEl.value.trim());
        if (this.origin && this.dest) {
          this.calculate();
        }
      }
    });
  }

  async _resolveTextPoint(kind, text) {
    if (!text) return null;
    const q = normalizar(text);
    const local =
      this.bairros.find((b) => normalizar(b.nome) === q) ||
      this.bairros.find((b) => normalizar(b.nome).includes(q));
    if (local) {
      this.setPoint(kind, { nome: local.nome, lat: local.lat, lon: local.lon }, false);
      return local;
    }

    try {
      const res = await api.search(text, false);
      if (res.locais?.length) {
        const hit = res.locais[0];
        this.setPoint(kind, { nome: hit.nome, lat: hit.lat, lon: hit.lon }, false);
        return hit;
      }
      showToast(`Não encontramos "${text}" no Rio de Janeiro.`, "warning");
    } catch (err) {
      showToast(`Erro na busca de endereço: ${err.message}`, "error");
    }
    return null;
  }

  setPoint(kind, point, autoCalc = true) {
    if (kind === "origin") {
      this.origin = point;
      this.originInput.value = point.nome;
    } else {
      this.dest = point;
      this.destInput.value = point.nome;
    }
    this.callbacks.onOpenRoutePane?.();
    if (autoCalc && this.origin && this.dest) {
      this.calculate();
    }
  }

  startPick(kind) {
    this.callbacks.onOpenMapTab?.();
    this.mapCtrl.setPickMode(kind);
    this.pickBannerText.textContent =
      kind === "origin"
        ? "🟢 Clique no mapa para definir a ORIGEM da rota"
        : "🔴 Clique no mapa para definir o DESTINO da rota";
    this.pickBanner.classList.add("visible");
  }

  cancelPick() {
    this.mapCtrl.setPickMode(null);
    this.pickBanner.classList.remove("visible");
  }

  async handleMapPicked(kind, lat, lon) {
    this.pickBanner.classList.remove("visible");
    const fallbackNome = `${lat.toFixed(4)}, ${lon.toFixed(4)}`;
    this.setPoint(kind, { nome: `Identificando (${fallbackNome})...`, lat, lon }, false);
    try {
      const info = await api.inspect(lat, lon, 15);
      const nome = info.via && info.via !== "Via não identificada"
        ? `${info.via}, ${info.bairro}`
        : info.bairro || fallbackNome;
      this.setPoint(kind, { nome, lat, lon }, true);
    } catch {
      this.setPoint(kind, { nome: fallbackNome, lat, lon }, true);
    }
  }

  useMyLocation() {
    if (!navigator.geolocation) {
      showToast("Geolocalização não suportada neste navegador.", "warning");
      return;
    }
    showToast("Obtendo sua localização atual...", "info");
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const lat = pos.coords.latitude;
        const lon = pos.coords.longitude;
        if (lat < -23.5 || lat > -22.4 || lon < -44.2 || lon > -42.6) {
          showToast("Sua localização parece estar fora do Rio de Janeiro.", "warning");
        }
        this.setPoint("origin", { nome: "📍 Minha localização", lat, lon }, true);
      },
      (err) => showToast(`Não foi possível obter GPS (${err.message}).`, "error"),
      { enableHighAccuracy: true, timeout: 8000 }
    );
  }

  swap() {
    const tmp = this.origin;
    this.origin = this.dest;
    this.dest = tmp;
    this.originInput.value = this.origin?.nome || "";
    this.destInput.value = this.dest?.nome || "";
    if (this.origin && this.dest) {
      this.calculate();
    }
  }

  clear() {
    this.origin = null;
    this.dest = null;
    this.originInput.value = "";
    this.destInput.value = "";
    this.currentPayload = null;
    this.selectedRouteIdx = 0;
    this.mapCtrl.clearRoute();
    this.wazeBanner.classList.remove("visible");
    this.resultsEl.innerHTML = `
      <div class="hint-box">
        Defina <b>Origem</b> e <b>Destino</b> acima — ou clique em qualquer via do mapa — para traçar rotas com trânsito ao vivo e abrir direto no <b>Waze</b>.
      </div>`;
  }

  async calculate() {
    if (!this.origin && this.originInput.value.trim()) {
      await this._resolveTextPoint("origin", this.originInput.value.trim());
    }
    if (!this.dest && this.destInput.value.trim()) {
      await this._resolveTextPoint("dest", this.destInput.value.trim());
    }
    if (!this.origin || !this.dest) {
      showToast("Informe Origem e Destino para calcular a rota.", "warning");
      return;
    }

    this.resultsEl.innerHTML = `<div class="empty-state">🧭 Calculando rotas com trânsito em tempo real e cruzando com câmeras COR...</div>`;

    try {
      const payload = await api.route({
        origin_lat: this.origin.lat,
        origin_lon: this.origin.lon,
        dest_lat: this.dest.lat,
        dest_lon: this.dest.lon,
        avoid_tolls: Boolean(this.avoidTollsCb.checked),
        route_type: this.routeTypeSel.value || "fastest",
      });

      this.currentPayload = payload;
      this.selectedRouteIdx = 0;

      if (!payload.ok) {
        this.resultsEl.innerHTML = `
          <div class="hint-box" style="border-color:#ef4444; color:#fecaca;">
            ${esc(payload.erro || "Erro ao calcular rota.")}
          </div>
          ${this._renderWazeActionsHtml(payload.links)}`;
        this._bindResultButtons();
        return;
      }

      this.callbacks.onOpenMapTab?.();
      this.selectAlternative(0);
      this._updateWazeBanner();
      showToast(`Rota calculada (${payload.rotas.length} opção(ões))!`, "success");
    } catch (err) {
      this.resultsEl.innerHTML = `<div class="empty-state">Erro ao calcular rota: ${esc(err.message)}</div>`;
    }
  }

  selectAlternative(idx) {
    if (!this.currentPayload?.rotas?.length) return;
    this.selectedRouteIdx = Math.max(0, Math.min(idx, this.currentPayload.rotas.length - 1));
    this.mapCtrl.renderRoutes(
      this.currentPayload,
      this.selectedRouteIdx,
      this.origin?.nome || "Origem",
      this.dest?.nome || "Destino"
    );
    this._renderResults();
  }

  _updateWazeBanner() {
    if (!this.currentPayload?.ok) {
      this.wazeBanner.classList.remove("visible");
      return;
    }
    const ativa = this.currentPayload.rotas[this.selectedRouteIdx] || this.currentPayload.rotas[0];
    this.wazeBannerSummary.textContent =
      `${this.origin?.nome || "Origem"} → ${this.dest?.nome || "Destino"}` +
      (ativa ? ` • ${ativa.tempo_min} min (${ativa.distancia_km} km)` : "");
    this.wazeBannerDirLink.href = this.currentPayload.links.waze_directions_url;
    this.wazeBanner.classList.add("visible");
  }

  _renderWazeActionsHtml(links) {
    if (!links) return "";
    return `
      <div class="waze-actions-box">
        <div class="waze-actions-title">
          <span>🚗 Integração Direta Waze</span>
          <span style="font-size:10.5px; color:#94a3b8;">Origem → Destino</span>
        </div>
        <div class="waze-btn-grid">
          <a class="btn btn-waze span-2" href="${esc(links.waze_directions_url)}" target="_blank" rel="noopener">
            🚗 Abrir Rota Completa no Waze ↗
          </a>
          <a class="btn btn-sm" href="${esc(links.waze_app_url)}" target="_blank" rel="noopener" title="Inicia navegação no App Waze">
            📱 App Waze
          </a>
          <button class="btn btn-sm" id="btn-route-waze-embed" title="Abrir trajeto na aba Waze Live aqui no painel">
            🗺️ Ver Waze Aqui
          </button>
          <button class="btn btn-sm" id="btn-route-waze-qr" title="Escanear no celular para abrir no Waze">
            📲 QR Celular
          </button>
          <a class="btn btn-sm" href="${esc(links.google_maps_url)}" target="_blank" rel="noopener">
            🗺️ Google Maps ↗
          </a>
        </div>
      </div>
    `;
  }

  _renderResults() {
    const p = this.currentPayload;
    if (!p?.rotas?.length) return;
    const ativa = p.rotas[this.selectedRouteIdx] || p.rotas[0];

    const avisoHtml = p.aviso
      ? `<div class="hint-box" style="border-color:#f59e0b; color:#fde68a;">${esc(p.aviso)}</div>`
      : "";

    const altsHtml = p.rotas
      .map((rt, idx) => {
        const delayCls = rt.atraso_min > 0 ? "route-delay-badge" : "route-delay-badge ok";
        const delayTxt = rt.atraso_min > 0 ? `+${rt.atraso_min} min trânsito` : "Fluxo normal";
        return `
          <div class="route-alt-card ${idx === this.selectedRouteIdx ? "selected" : ""}" data-alt-idx="${idx}">
            <div class="route-kpi-row">
              <div>
                <span class="route-time">${rt.tempo_min} min</span>
                <span style="color:var(--text-muted); font-size:12px; margin-left:6px;">${rt.distancia_km} km</span>
              </div>
              <span class="${delayCls}">${delayTxt}</span>
            </div>
            <div style="display:flex; justify-content:space-between; font-size:11px; color:var(--text-muted); margin-top:4px;">
              <span>${esc(rt.rotulo)} • Chegada ~<b>${esc(rt.chegada_estimada)}</b></span>
              <span>🎥 ${rt.cameras_rota.length} • ⚠️ ${rt.incidentes_rota.length}</span>
            </div>
          </div>
        `;
      })
      .join("");

    let detailBody = "";
    if (this.activeDetailTab === "cams") {
      if (!ativa.cameras_rota.length) {
        detailBody = `<div class="empty-state">Nenhuma câmera COR detectada a até 180 m deste trajeto.</div>`;
      } else {
        detailBody = `<div class="card-stack">` + ativa.cameras_rota.map((c) => `
          <div class="item-card" style="border-left-color:${c.status === "online" ? "#22c55e" : "#38bdf8"};" data-fly-cam="${esc(c.id)}">
            <div class="item-card-meta">
              <span style="color:#93c5fd;">🎥 #${esc(c.id)}</span>
              <span class="cam-status ${esc(c.status)}">${c.status === "online" ? "● Online" : "● COR"}</span>
            </div>
            <div class="item-card-title">${esc(c.nome)}</div>
            <div class="item-actions">
              <button class="btn btn-sm" data-fly-cam-btn="${esc(c.id)}">📍 Ver no mapa</button>
              <a class="btn btn-sm btn-cam-on" href="${esc(c.url)}" target="_blank" rel="noopener" onclick="event.stopPropagation()">▶ Ao vivo ↗</a>
            </div>
          </div>`).join("") + `</div>`;
      }
    } else if (this.activeDetailTab === "alerts") {
      if (!ativa.incidentes_rota.length) {
        detailBody = `<div class="empty-state">✅ Nenhum acidente ou interdição TomTom detectado ao longo desta rota.</div>`;
      } else {
        detailBody = `<div class="card-stack">` + ativa.incidentes_rota.map((inc) => `
          <div class="item-card" style="border-left-color:${inc.cor};" data-fly-pt="${inc.lat},${inc.lon}">
            <div class="item-card-meta" style="color:${inc.cor};">
              <span>${inc.emoji} ${esc(inc.tipo.toUpperCase())}</span>
              <span>${inc.atraso_min > 0 ? `+${inc.atraso_min} min` : `${inc.dist_rota_m} m`}</span>
            </div>
            <div class="item-card-title">${esc(inc.trecho)}</div>
            <div class="item-card-sub">${esc(inc.desc)}</div>
          </div>`).join("") + `</div>`;
      }
    } else {
      if (!ativa.instrucoes?.length) {
        detailBody = `<div class="empty-state">Instruções passo a passo indisponíveis para esta fonte de rota.</div>`;
      } else {
        detailBody = `<div style="background:var(--bg-elevated); border:1px solid var(--border); border-radius:8px; overflow:hidden;">` +
          ativa.instrucoes.map((st, idx) => `
            <div class="step-row" data-step-pt="${st.lat ?? ""},${st.lon ?? ""}">
              <span class="step-num">${idx + 1}</span>
              <div>
                <div style="color:var(--text-main); line-height:1.35;">${esc(st.texto)}</div>
                <div style="color:var(--text-dim); font-size:10.5px;">${(st.dist_acum_m / 1000).toFixed(1)} km</div>
              </div>
            </div>`).join("") + `</div>`;
      }
    }

    this.resultsEl.innerHTML = `
      ${avisoHtml}
      ${this._renderWazeActionsHtml(p.links)}
      <div style="margin-bottom:8px;">${altsHtml}</div>
      <div class="route-subtabs">
        <button class="chip ${this.activeDetailTab === "cams" ? "active" : ""}" data-rtab="cams">🎥 Câmeras (${ativa.cameras_rota.length})</button>
        <button class="chip ${this.activeDetailTab === "alerts" ? "active" : ""}" data-rtab="alerts">⚠️ Alertas (${ativa.incidentes_rota.length})</button>
        <button class="chip ${this.activeDetailTab === "steps" ? "active" : ""}" data-rtab="steps">↪️ Passos (${ativa.instrucoes?.length || 0})</button>
      </div>
      <div>${detailBody}</div>
    `;

    this._bindResultButtons();
  }

  _bindResultButtons() {
    this.resultsEl.querySelectorAll("[data-alt-idx]").forEach((el) => {
      el.addEventListener("click", () => {
        this.selectAlternative(Number(el.dataset.altIdx));
        this._updateWazeBanner();
      });
    });

    this.resultsEl.querySelectorAll("[data-rtab]").forEach((el) => {
      el.addEventListener("click", () => {
        this.activeDetailTab = el.dataset.rtab;
        this._renderResults();
      });
    });

    document.getElementById("btn-route-waze-embed")?.addEventListener("click", () => {
      if (this.currentPayload?.links?.waze_embed_mid_url) {
        this.callbacks.onOpenWazeUrl?.(this.currentPayload.links.waze_embed_mid_url);
      }
    });

    document.getElementById("btn-route-waze-qr")?.addEventListener("click", () => {
      if (this.currentPayload?.links?.waze_app_url) {
        this.callbacks.onShowQrModal?.(
          this.currentPayload.links.waze_app_url,
          `Navegar até ${this.dest?.nome || "destino"} no app Waze`
        );
      }
    });

    this.resultsEl.querySelectorAll("[data-fly-cam], [data-fly-cam-btn]").forEach((el) => {
      el.addEventListener("click", (e) => {
        e.stopPropagation();
        const id = el.dataset.flyCam || el.dataset.flyCamBtn;
        this.callbacks.onOpenMapTab?.();
        this.mapCtrl.focusCamera(id);
      });
    });

    this.resultsEl.querySelectorAll("[data-fly-pt], [data-step-pt]").forEach((el) => {
      el.addEventListener("click", () => {
        const raw = el.dataset.flyPt || el.dataset.stepPt || "";
        const [latStr, lonStr] = raw.split(",");
        const lat = Number(latStr);
        const lon = Number(lonStr);
        if (!Number.isNaN(lat) && !Number.isNaN(lon) && lat !== 0) {
          this.callbacks.onOpenMapTab?.();
          this.mapCtrl.map.setView([lat, lon], 16, { animate: true });
        }
      });
    });
  }
}
