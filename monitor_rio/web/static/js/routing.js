/**
 * Planejador de Rotas v9.2 com Autocomplete de Endereços estilo Google Maps,
 * Trânsito Ao Vivo, Integração Waze e Rotas Favoritas Salvas.
 */

import { api, esc, showToast } from "./api.js?v=9.2.1";
import { AddressAutocomplete } from "./autocomplete.js?v=9.2.1";

const SAVED_ROUTES_KEY = "monitor_rio_saved_routes_v1";

export class RoutePlanner {
  constructor(mapCtrl, callbacks = {}) {
    this.mapCtrl = mapCtrl;
    this.callbacks = callbacks;
    this.bairros = [];

    this.origin = null;
    this.dest = null;
    this.currentPayload = null;
    this.selectedRouteIdx = 0;
    this.activeDetailTab = "alerts";
    this.savedRoutes = this._loadSavedRoutes();

    this.originInput = document.getElementById("route-origin");
    this.destInput = document.getElementById("route-dest");
    this.originDropdown = document.getElementById("origin-dropdown");
    this.destDropdown = document.getElementById("dest-dropdown");
    this.avoidTollsCb = document.getElementById("route-avoid-tolls");
    this.routeTypeSel = document.getElementById("route-type");
    this.resultsEl = document.getElementById("route-results");
    this.savedBox = document.getElementById("saved-routes-box");
    this.pickBanner = document.getElementById("pick-banner");
    this.pickBannerText = document.getElementById("pick-banner-text");

    this.wazeBanner = document.getElementById("waze-route-banner");
    this.wazeBannerSummary = document.getElementById("waze-banner-summary");
    this.wazeBannerDirLink = document.getElementById("link-waze-banner-dir");

    this.originAC = new AddressAutocomplete({
      inputEl: this.originInput,
      dropdownEl: this.originDropdown,
      wrapEl: document.getElementById("origin-wrap"),
      getLocalBairros: () => this.bairros,
      onInputCleared: () => { this.origin = null; },
      onSelect: (item) => {
        this.setPoint("origin", item, Boolean(this.dest));
      },
    });

    this.destAC = new AddressAutocomplete({
      inputEl: this.destInput,
      dropdownEl: this.destDropdown,
      wrapEl: document.getElementById("dest-wrap"),
      getLocalBairros: () => this.bairros,
      onInputCleared: () => { this.dest = null; },
      onSelect: (item) => {
        this.setPoint("dest", item, Boolean(this.origin));
      },
    });

    this._bindEvents();
    this._renderSavedRoutes();
  }

  _loadSavedRoutes() {
    try {
      const data = JSON.parse(localStorage.getItem(SAVED_ROUTES_KEY) || "[]");
      return Array.isArray(data) ? data : [];
    } catch {
      return [];
    }
  }

  _persistSavedRoutes() {
    try {
      localStorage.setItem(SAVED_ROUTES_KEY, JSON.stringify(this.savedRoutes.slice(0, 8)));
    } catch {
      /* ignore */
    }
  }

  setBairros(bairros) {
    this.bairros = bairros || [];
  }

  _bindEvents() {
    this.originInput.addEventListener("input", () => { this.origin = null; });
    this.destInput.addEventListener("input", () => { this.dest = null; });

    document.getElementById("btn-calc-route")?.addEventListener("click", () => this.calculate());
    document.getElementById("btn-save-route")?.addEventListener("click", () => this.saveCurrentRoute());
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
      if (e.key === "Escape") this.cancelPick();
    });
  }

  saveCurrentRoute() {
    if (!this.origin || !this.dest) {
      showToast("Defina Origem e Destino antes de salvar a rota.", "warning");
      return;
    }
    const id = `${this.origin.nome}->${this.dest.nome}`;
    this.savedRoutes = this.savedRoutes.filter((r) => r.id !== id);
    this.savedRoutes.unshift({
      id,
      origin: this.origin,
      dest: this.dest,
      avoidTolls: Boolean(this.avoidTollsCb.checked),
      routeType: this.routeTypeSel.value || "fastest",
    });
    this._persistSavedRoutes();
    this._renderSavedRoutes();
    showToast(`Rota "${this.origin.nome} → ${this.dest.nome}" salva! ⭐`, "success");
  }

  _renderSavedRoutes() {
    if (!this.savedBox) return;
    if (!this.savedRoutes.length) {
      this.savedBox.innerHTML = "";
      return;
    }

    this.savedBox.innerHTML =
      `<div style="font-size:11px; font-weight:700; color:var(--text-muted); margin-bottom:5px;">⭐ Rotas Salvas (1 clique)</div>` +
      this.savedRoutes
        .map(
          (r, idx) => `
          <div class="saved-route-pill" data-saved-idx="${idx}">
            <span style="overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">
              🧭 <b>${esc(r.origin.nome)}</b> → <b>${esc(r.dest.nome)}</b>
            </span>
            <button class="btn btn-sm btn-ghost" data-del-saved="${idx}" title="Remover">✕</button>
          </div>`
        )
        .join("");

    this.savedBox.querySelectorAll("[data-saved-idx]").forEach((row) => {
      row.addEventListener("click", () => {
        const r = this.savedRoutes[Number(row.dataset.savedIdx)];
        if (!r) return;
        this.origin = r.origin;
        this.dest = r.dest;
        this.originInput.value = r.origin.nome;
        this.destInput.value = r.dest.nome;
        this.avoidTollsCb.checked = Boolean(r.avoidTolls);
        this.routeTypeSel.value = r.routeType || "fastest";
        this.calculate();
      });
    });

    this.savedBox.querySelectorAll("[data-del-saved]").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        this.savedRoutes.splice(Number(btn.dataset.delSaved), 1);
        this._persistSavedRoutes();
        this._renderSavedRoutes();
      });
    });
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
    if (autoCalc && this.origin && this.dest) this.calculate();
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
      const info = await api.inspect(lat, lon, 16);
      const nome =
        info.via && info.via !== "Via não identificada"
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
    if (this.origin && this.dest) this.calculate();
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
        Digite <b>rua com número, CEP, shopping ou bairro</b> em Origem e Destino — ou clique em qualquer via do mapa — para traçar rotas com trânsito ao vivo e abrir direto no <b>Waze</b>.
      </div>`;
  }

  async calculate() {
    if (!this.origin && this.originInput.value.trim()) {
      this.origin = await this.originAC.searchAndSelectFirst();
    }
    if (!this.dest && this.destInput.value.trim()) {
      this.dest = await this.destAC.searchAndSelectFirst();
    }
    if (!this.origin || !this.dest) {
      showToast("Informe Origem e Destino válidos no Rio de Janeiro.", "warning");
      return;
    }

    this.resultsEl.innerHTML = `<div class="empty-state">🧭 Calculando rotas com trânsito em tempo real...</div>`;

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
          <a class="btn btn-sm" href="${esc(links.waze_app_url)}" target="_blank" rel="noopener">
            📱 App Waze
          </a>
          <button class="btn btn-sm" id="btn-route-waze-embed">
            🗺️ Ver Waze Aqui
          </button>
          <button class="btn btn-sm" id="btn-route-waze-qr">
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

    const avisoHtml = p.aviso ? `<div class="hint-box warn">${esc(p.aviso)}</div>` : "";

    const altsHtml = p.rotas
      .map((rt, idx) => {
        const delayCls = rt.atraso_min > 0 ? "route-delay-badge" : "route-delay-badge ok";
        const delayTxt = rt.atraso_min > 0 ? `+${rt.atraso_min} min trânsito` : "Fluxo normal";
        return `
          <div class="route-alt-card ${idx === this.selectedRouteIdx ? "selected" : ""}" data-alt-idx="${idx}">
            <div class="route-kpi-row">
              <div>
                <span class="route-time">${rt.tempo_min} min</span>
                <span class="mono" style="color:var(--text-muted); font-size:12px; margin-left:6px;">${rt.distancia_km} km</span>
              </div>
              <span class="${delayCls}">${delayTxt}</span>
            </div>
            <div style="display:flex; justify-content:space-between; font-size:11px; color:var(--text-muted); margin-top:4px;">
              <span>${esc(rt.rotulo)} • Chegada ~<b class="mono">${esc(rt.chegada_estimada)}</b></span>
              <span>⚠️ ${rt.incidentes_rota.length} alerta(s)</span>
            </div>
          </div>
        `;
      })
      .join("");

    let detailBody = "";
    if (this.activeDetailTab === "alerts") {
      if (!ativa.incidentes_rota.length) {
        detailBody = `<div class="empty-state">✅ Nenhum acidente ou interdição detectado ao longo desta rota.</div>`;
      } else {
        detailBody =
          `<div class="card-stack">` +
          ativa.incidentes_rota
            .map(
              (inc) => `
              <div class="item-card" style="border-left-color:${inc.cor};" data-fly-pt="${inc.lat},${inc.lon}">
                <div class="item-card-meta" style="color:${inc.cor};">
                  <span>${inc.emoji} ${esc(inc.tipo.toUpperCase())}</span>
                  <span>${inc.atraso_min > 0 ? `+${inc.atraso_min} min` : `${inc.dist_rota_m} m`}</span>
                </div>
                <div class="item-card-title">${esc(inc.trecho)}</div>
                <div class="item-card-sub">${esc(inc.desc)}</div>
              </div>`
            )
            .join("") +
          `</div>`;
      }
    } else {
      if (!ativa.instrucoes?.length) {
        detailBody = `<div class="empty-state">Instruções passo a passo indisponíveis para esta fonte de rota.</div>`;
      } else {
        detailBody =
          `<div style="background:var(--bg-elevated); border:1px solid var(--border); border-radius:8px; overflow:hidden;">` +
          ativa.instrucoes
            .map(
              (st, idx) => `
              <div class="step-row" data-step-pt="${st.lat ?? ""},${st.lon ?? ""}">
                <span class="step-num">${idx + 1}</span>
                <div>
                  <div style="color:var(--text-main); line-height:1.35;">${esc(st.texto)}</div>
                  <div class="mono" style="color:var(--text-dim); font-size:10.5px;">${(st.dist_acum_m / 1000).toFixed(1)} km</div>
                </div>
              </div>`
            )
            .join("") +
          `</div>`;
      }
    }

    this.resultsEl.innerHTML = `
      ${avisoHtml}
      ${this._renderWazeActionsHtml(p.links)}
      <div style="margin-bottom:8px;">${altsHtml}</div>
      <div class="route-subtabs">
        <button class="chip ${this.activeDetailTab === "alerts" ? "active" : ""}" data-rtab="alerts">⚠️ Alertas (${ativa.incidentes_rota.length})</button>
        <button class="chip ${this.activeDetailTab === "steps" ? "active" : ""}" data-rtab="steps">↪️ Passo a passo (${ativa.instrucoes?.length || 0})</button>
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

    this.resultsEl.querySelectorAll("[data-fly-pt], [data-step-pt]").forEach((el) => {
      el.addEventListener("click", () => {
        const raw = el.dataset.flyPt || el.dataset.stepPt || "";
        const [latStr, lonStr] = raw.split(",");
        const lat = Number(latStr);
        const lon = Number(lonStr);
        if (!Number.isNaN(lat) && !Number.isNaN(lon) && lat !== 0) {
          this.callbacks.onOpenMapTab?.();
          this.mapCtrl.map.flyTo([lat, lon], 16.5, { animate: true, duration: 0.6 });
        }
      });
    });
  }
}
