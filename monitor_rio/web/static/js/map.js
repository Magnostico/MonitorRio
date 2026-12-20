/**
 * Gerenciador do mapa Leaflet v9.2:
 * - Renderização HD Retina 2x (512x512 em tileSize 256)
 * - Google HD, Modo Noturno HD + Fluxo TomTom HD, Satélite HD, TomTom Dia HD e Carto HD
 * - Zoom suave (zoomSnap 0.25), Canvas vetorial, pré-carregamento (keepBuffer 4)
 * - Seletor rápido de estilo + Radar de chuvas animado + Rotas + Inspeção de via
 */

import { api, esc } from "./api.js?v=9.2.1";

const MAP_STYLE_STORAGE_KEY = "monitor_rio_map_style_v1";

export class RioMapController {
  constructor(containerId, callbacks = {}) {
    this.callbacks = callbacks;
    this.incidentMarkers = [];
    this.alertaRioVisivel = false;
    this.pickMode = null;

    // Estado da animação do Radar de Chuva
    this.radarFrames = [];
    this.radarTileLayers = [];
    this.radarIndex = 0;
    this.radarPlaying = false;
    this.radarTimerId = null;
    this.radarLastKey = "";

    // =========================================================================
    // Camadas Base HD Retina 2x (512x512 renderizados em 256px CSS = ultra-nítido)
    // =========================================================================
    const hdOpts = {
      tileSize: 256,
      maxZoom: 20,
      keepBuffer: 4,
      updateWhenIdle: false,
      crossOrigin: true,
    };

    this.googleTransitoHD = L.tileLayer(
      "https://{s}.google.com/vt/lyrs=m,traffic&hl=pt-BR&scale=2&x={x}&y={y}&z={z}",
      { ...hdOpts, subdomains: ["mt0", "mt1", "mt2", "mt3"], attribution: "Google Trânsito HD (PT-BR)" }
    );

    this.sateliteTransitoHD = L.tileLayer(
      "https://{s}.google.com/vt/lyrs=y,traffic&hl=pt-BR&scale=2&x={x}&y={y}&z={z}",
      { ...hdOpts, subdomains: ["mt0", "mt1", "mt2", "mt3"], attribution: "Google Satélite + Trânsito HD" }
    );

    // TomTom Noite HD (512px) + Fluxo de Trânsito HD via proxy local seguro
    this.tomtomNoiteHD = L.layerGroup([
      L.tileLayer("/api/tiles/tomtom/night/{z}/{x}/{y}.png", {
        ...hdOpts,
        maxZoom: 19,
        attribution: "TomTom Night HD",
      }),
      L.tileLayer("/api/tiles/tomtom/flow_night/{z}/{x}/{y}.png", {
        ...hdOpts,
        maxZoom: 19,
        opacity: 0.92,
      }),
    ]);

    // TomTom Dia HD (512px) + Fluxo de Trânsito HD via proxy local seguro
    this.tomtomDiaHD = L.layerGroup([
      L.tileLayer("/api/tiles/tomtom/main/{z}/{x}/{y}.png", {
        ...hdOpts,
        maxZoom: 19,
        attribution: "TomTom Map HD",
      }),
      L.tileLayer("/api/tiles/tomtom/flow_day/{z}/{x}/{y}.png", {
        ...hdOpts,
        maxZoom: 19,
        opacity: 0.88,
      }),
    ]);

    // Carto Voyager Retina 2x (limpo, sem trânsito)
    this.cartoLimpoHD = L.tileLayer(
      "https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}@2x.png",
      { ...hdOpts, maxZoom: 19, attribution: "Carto Voyager HD" }
    );

    this.baseStyles = {
      google_hd: this.googleTransitoHD,
      night_hd: this.tomtomNoiteHD,
      sat_hd: this.sateliteTransitoHD,
      tomtom_hd: this.tomtomDiaHD,
      carto_hd: this.cartoLimpoHD,
    };

    const savedStyle = this._loadSavedStyle();
    this.activeStyleKey = this.baseStyles[savedStyle] ? savedStyle : "google_hd";

    // Camadas Sobrepostas
    this.layerIncidentes = L.layerGroup();
    this.layerClima = L.layerGroup();
    this.layerAlertaRio = L.layerGroup();
    this.layerRadar = L.layerGroup();
    this.layerCOR = L.layerGroup();
    this.layerDestaque = L.layerGroup();
    this.layerBusca = L.layerGroup();
    this.layerRota = L.layerGroup();

    this.map = L.map(containerId, {
      center: [-22.908, -43.240],
      zoom: 12,
      zoomSnap: 0.25,
      zoomDelta: 0.5,
      wheelPxPerZoomLevel: 100,
      preferCanvas: true,
      fadeAnimation: true,
      zoomAnimation: true,
      markerZoomAnimation: true,
      zoomControl: true,
      layers: [
        this.baseStyles[this.activeStyleKey],
        this.layerIncidentes,
        this.layerClima,
        this.layerRadar,
        this.layerCOR,
        this.layerRota,
        this.layerDestaque,
        this.layerBusca,
      ],
    });

    L.control.layers(
      {
        "🚦 Google Trânsito HD (Retina 2×)": this.googleTransitoHD,
        "🌙 Centro de Operações (Noite HD + Trânsito)": this.tomtomNoiteHD,
        "🛰️ Satélite + Trânsito HD (Retina 2×)": this.sateliteTransitoHD,
        "🗺️ TomTom Dia HD + Trânsito": this.tomtomDiaHD,
        "✨ Ruas Limpas HD (Carto @2x)": this.cartoLimpoHD,
      },
      {
        "🚧 Obras, Acidentes e Bloqueios (TomTom)": this.layerIncidentes,
        "⛅ Clima por Bairro": this.layerClima,
        "🌧️ Pluviômetros Alerta Rio (Oficial)": this.layerAlertaRio,
        "📡 Radar de Nuvens de Chuva": this.layerRadar,
        "🚨 COR Dados Rio (vigília)": this.layerCOR,
        "🧭 Rota Traçada": this.layerRota,
      },
      { collapsed: true }
    ).addTo(this.map);

    this._bindEvents();
    this._bindRadarPlayer();
    this._bindStyleSwitcher();
  }

  _loadSavedStyle() {
    try {
      return localStorage.getItem(MAP_STYLE_STORAGE_KEY) || "google_hd";
    } catch {
      return "google_hd";
    }
  }

  _saveStyle(styleKey) {
    try {
      localStorage.setItem(MAP_STYLE_STORAGE_KEY, styleKey);
    } catch {
      /* ignore */
    }
  }

  setBaseStyle(styleKey) {
    const nextLayer = this.baseStyles[styleKey];
    if (!nextLayer) return;
    Object.values(this.baseStyles).forEach((layer) => {
      if (this.map.hasLayer(layer)) this.map.removeLayer(layer);
    });
    nextLayer.addTo(this.map);
    this.activeStyleKey = styleKey;
    this._saveStyle(styleKey);
    this._syncStyleButtons();
  }

  _syncStyleButtons() {
    document.querySelectorAll("[data-map-style]").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.mapStyle === this.activeStyleKey);
    });
  }

  _bindStyleSwitcher() {
    this._syncStyleButtons();
    document.querySelectorAll("[data-map-style]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this.setBaseStyle(btn.dataset.mapStyle);
      });
    });
  }

  _bindEvents() {
    this.map.on("baselayerchange", (e) => {
      for (const [key, layer] of Object.entries(this.baseStyles)) {
        if (layer === e.layer) {
          this.activeStyleKey = key;
          this._saveStyle(key);
          this._syncStyleButtons();
          break;
        }
      }
    });

    this.map.on("overlayadd", (e) => {
      if (e.layer === this.layerAlertaRio) {
        this.alertaRioVisivel = true;
        this.callbacks.onRainVisibilityChange?.(true);
      }
    });

    this.map.on("overlayremove", (e) => {
      if (e.layer === this.layerAlertaRio) {
        this.alertaRioVisivel = false;
        this.callbacks.onRainVisibilityChange?.(false);
      }
    });

    this.map.on("click", (e) => this._handleMapClick(e));
  }

  _bindRadarPlayer() {
    document.getElementById("btn-radar-play")?.addEventListener("click", () => {
      this.toggleRadarAnimation();
    });
  }

  setAlertaRioVisible(visible) {
    this.alertaRioVisivel = Boolean(visible);
    if (this.alertaRioVisivel) {
      if (!this.map.hasLayer(this.layerAlertaRio)) this.map.addLayer(this.layerAlertaRio);
    } else if (this.map.hasLayer(this.layerAlertaRio)) {
      this.map.removeLayer(this.layerAlertaRio);
    }
    this.callbacks.onRainVisibilityChange?.(this.alertaRioVisivel);
  }

  setPickMode(mode) {
    this.pickMode = mode;
    this.map.getContainer().style.cursor = mode ? "crosshair" : "";
  }

  invalidateSize() {
    setTimeout(() => this.map.invalidateSize(), 120);
  }

  getCenterAndZoom() {
    const c = this.map.getCenter();
    return { lat: c.lat, lon: c.lng, zoom: Math.round(this.map.getZoom()) };
  }

  flyToLocation(nome, lat, lon, zoom = 16, detalhe = "") {
    this.layerBusca.clearLayers();
    this.map.flyTo([lat, lon], zoom, { animate: true, duration: 0.75 });
    const svUrl = `https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=${lat.toFixed(6)},${lon.toFixed(6)}`;

    const targetIcon = L.divIcon({
      className: "",
      html: `<div class="search-pin-wrap"><div class="search-pin-pulse"></div><div class="search-pin-dot"></div></div>`,
      iconSize: [28, 28],
      iconAnchor: [14, 14],
    });

    const marker = L.marker([lat, lon], { icon: targetIcon, zIndexOffset: 600 })
      .bindPopup(
        `<div class="card-via">
          <div class="card-via-head" style="border-bottom-color:#2563eb;">📍 ${esc(nome)}</div>
          ${detalhe ? `<div style="font-size:12px; color:#334155; margin-bottom:4px;">${esc(detalhe)}</div>` : ""}
          <div style="font-size:11px; color:#64748b;">Lat ${lat.toFixed(5)} • Lon ${lon.toFixed(5)}</div>
          <div class="card-btn-row">
            <button class="card-via-btn alt" data-pick-orig="1">🟢 Origem</button>
            <button class="card-via-btn alt" data-pick-dest="1">🔴 Destino</button>
          </div>
          <div class="card-btn-row">
            <a class="card-via-btn alt" href="${svUrl}" target="_blank" rel="noopener">🧭 Street View</a>
            <a class="card-via-btn" style="margin-top:0;" href="https://www.waze.com/ul?ll=${lat.toFixed(6)},${lon.toFixed(6)}&navigate=yes" target="_blank" rel="noopener">🚗 Waze ↗</a>
          </div>
        </div>`
      )
      .addTo(this.layerBusca);

    marker.on("popupopen", () => {
      const popupEl = marker.getPopup()?.getElement();
      if (!popupEl) return;
      popupEl.querySelector("[data-pick-orig]")?.addEventListener("click", () => {
        this.callbacks.onSetRoutePoint?.("origin", { nome, lat, lon, detalhe });
        this.map.closePopup();
      });
      popupEl.querySelector("[data-pick-dest]")?.addEventListener("click", () => {
        this.callbacks.onSetRoutePoint?.("dest", { nome, lat, lon, detalhe });
        this.map.closePopup();
      });
    });

    marker.openPopup();
  }

  renderClima(pontos) {
    this.layerClima.clearLayers();
    for (const c of pontos || []) {
      const chove = c.chuva > 0;
      const texto = chove
        ? `${c.emoji} ${Math.round(c.temp)}°C • ${c.chuva}mm`
        : `${c.emoji} ${Math.round(c.temp)}°C`;
      const icone = L.divIcon({
        className: "",
        html: `<div class="clima-pill ${chove ? "clima-chuva" : ""}">${texto}</div>`,
        iconSize: [0, 0],
      });
      const probTxt = c.prob_chuva_3h > 0 ? `<br>Chance de chuva (3h): <b>${c.prob_chuva_3h}%</b>` : "";
      L.marker([c.lat, c.lon], { icon: icone })
        .bindPopup(
          `<div class="card-via">
            <div class="card-via-head" style="border-bottom-color:#0284c7;">${c.emoji} ${esc(c.bairro)}</div>
            <div>Tempo: <b>${esc(c.condicao)}</b></div>
            <div>Temperatura: <b>${c.temp}°C</b> (sensação ${c.sensacao ?? c.temp}°C)</div>
            <div>Umidade: <b>${c.umidade}%</b> • Vento: <b>${c.vento} km/h</b></div>
            <div>Chuva agora: <b>${c.chuva} mm</b>${probTxt}</div>
          </div>`
        )
        .addTo(this.layerClima);
    }
  }

  renderAlertaRio(estacoes) {
    this.layerAlertaRio.clearLayers();
    for (const e of estacoes || []) {
      const label = e.m15 > 0 ? `🌧️ ${e.m15}mm` : `💧 ${e.h24}mm/24h`;
      const icone = L.divIcon({
        className: "",
        html: `<div class="rain-pin" style="border-color:${e.cor};">${label}</div>`,
        iconSize: [0, 0],
      });
      L.marker([e.lat, e.lon], { icon: icone })
        .bindPopup(
          `<div class="card-via">
            <div class="card-via-head" style="border-bottom-color:${e.cor};">🌧️ Alerta Rio — ${esc(e.nome)}</div>
            <div>Situação: <b style="color:${e.cor};">${esc(e.nivel_txt)}</b></div>
            <div>Últimos 15 min: <b>${e.m15} mm</b> • 1h: <b>${e.h01} mm</b></div>
            <div>Últimas 4h: <b>${e.h04} mm</b> • 24h: <b>${e.h24} mm</b></div>
            <div style="font-size:11px; color:#64748b; margin-top:4px;">Acumulado mês: ${e.mes} mm ${e.hora ? "• Leitura " + esc(e.hora) : ""}</div>
          </div>`
        )
        .addTo(this.layerAlertaRio);
    }
  }

  renderRadar(radar) {
    const playerEl = document.getElementById("radar-player");
    if (!radar || !radar.url) {
      playerEl?.classList.remove("visible");
      return;
    }

    const frames = radar.frames?.length
      ? radar.frames
      : [{ url: radar.url, hora: radar.hora, tipo: "passado" }];
    const key = frames.map((f) => f.url).join("|");
    if (key === this.radarLastKey) return;

    this.stopRadarAnimation();
    this.radarLastKey = key;
    this.radarFrames = frames;
    this.layerRadar.clearLayers();
    this.radarTileLayers = frames.map((f) =>
      L.tileLayer(f.url, {
        opacity: 0,
        maxNativeZoom: 7,
        maxZoom: 20,
        zIndex: 300,
      }).addTo(this.layerRadar)
    );

    this._showRadarFrame(frames.length - 1);
    playerEl?.classList.toggle("visible", frames.length > 1);
  }

  _showRadarFrame(index) {
    if (!this.radarTileLayers.length) return;
    this.radarIndex = ((index % this.radarTileLayers.length) + this.radarTileLayers.length) % this.radarTileLayers.length;
    this.radarTileLayers.forEach((layer, idx) => {
      layer.setOpacity(idx === this.radarIndex ? 0.48 : 0);
    });
    const frame = this.radarFrames[this.radarIndex];
    const timeEl = document.getElementById("radar-time-label");
    const fillEl = document.getElementById("radar-progress-fill");
    if (timeEl && frame) {
      timeEl.textContent = frame.tipo === "previsao" ? `${frame.hora} (prev)` : frame.hora;
    }
    if (fillEl) {
      const pct = this.radarTileLayers.length > 1
        ? ((this.radarIndex + 1) / this.radarTileLayers.length) * 100
        : 100;
      fillEl.style.width = `${pct}%`;
    }
  }

  toggleRadarAnimation() {
    if (this.radarPlaying) {
      this.stopRadarAnimation();
    } else {
      if (this.radarTileLayers.length < 2) return;
      this.radarPlaying = true;
      const btn = document.getElementById("btn-radar-play");
      if (btn) btn.textContent = "⏸️ Radar";
      this._showRadarFrame(0);
      this.radarTimerId = setInterval(() => {
        this._showRadarFrame(this.radarIndex + 1);
      }, 750);
    }
  }

  stopRadarAnimation() {
    this.radarPlaying = false;
    if (this.radarTimerId) {
      clearInterval(this.radarTimerId);
      this.radarTimerId = null;
    }
    const btn = document.getElementById("btn-radar-play");
    if (btn) btn.textContent = "▶️ Radar";
    if (this.radarTileLayers.length) {
      this._showRadarFrame(this.radarTileLayers.length - 1);
    }
  }

  renderIncidentes(incidentes) {
    this.layerIncidentes.clearLayers();
    this.incidentMarkers = [];

    for (const inc of incidentes || []) {
      if (inc.linha && inc.linha.length >= 2) {
        L.polyline(inc.linha, {
          color: inc.cor,
          weight: 5,
          opacity: 0.85,
          dashArray: "6, 6",
        }).addTo(this.layerIncidentes);
      }

      const icone = L.divIcon({
        className: "",
        html: `<div class="inc-pin" style="background:${inc.cor};">${inc.emoji}</div>`,
        iconSize: [27, 27],
        iconAnchor: [13, 13],
      });

      const atrasoTxt =
        inc.atraso_min > 0
          ? `<br>Atraso estimado: <b style="color:#dc2626;">+${inc.atraso_min} min</b>`
          : "";
      const extTxt = inc.ext_m > 0 ? ` (${inc.ext_m} m)` : "";

      const m = L.marker([inc.lat, inc.lon], { icon: icone })
        .bindPopup(
          `<div class="card-via">
            <div class="card-via-head" style="border-bottom-color:${inc.cor};">${inc.emoji} ${esc(inc.tipo)}</div>
            <div><b>${esc(inc.trecho)}</b>${extTxt}</div>
            <div style="margin-top:4px;">${esc(inc.desc)}${atrasoTxt}</div>
          </div>`
        )
        .bindTooltip(`${inc.emoji} ${inc.tipo}: ${inc.trecho}`)
        .addTo(this.layerIncidentes);

      this.incidentMarkers.push({ ...inc, marker: m });
    }
    return this.incidentMarkers;
  }

  renderCorVigilia(ocorrencias) {
    this.layerCOR.clearLayers();
    for (const o of ocorrencias || []) {
      const icone = L.divIcon({
        className: "",
        html: `<div class="inc-pin" style="background:#dc2626;">🚨</div>`,
        iconSize: [27, 27],
        iconAnchor: [13, 13],
      });
      L.marker([o.lat, o.lon], { icon: icone })
        .bindPopup(`<b>🚨 COR: ${esc(o.titulo)}</b><br>${esc(o.bairro)}`)
        .addTo(this.layerCOR);
    }
  }

  renderRoutes(routePayload, selectedIndex = 0, originLabel = "Origem", destLabel = "Destino") {
    this.layerRota.clearLayers();
    if (!routePayload?.rotas?.length) return;

    const rotas = routePayload.rotas;
    rotas.forEach((rt, idx) => {
      if (idx === selectedIndex || !rt.coords?.length) return;
      const altLine = L.polyline(rt.coords, {
        color: "#64748b",
        weight: 5,
        opacity: 0.65,
        dashArray: "8, 8",
      })
        .bindTooltip(`${rt.rotulo}: ${rt.tempo_min} min (${rt.distancia_km} km) — clique p/ selecionar`)
        .addTo(this.layerRota);
      altLine.on("click", (ev) => {
        L.DomEvent.stopPropagation(ev);
        this.callbacks.onSelectRouteAlternative?.(idx);
      });
    });

    const ativa = rotas[selectedIndex] || rotas[0];
    if (ativa?.coords?.length) {
      L.polyline(ativa.coords, { color: "#0b1222", weight: 10, opacity: 0.68 }).addTo(this.layerRota);
      L.polyline(ativa.coords, { color: "#06b6d4", weight: 6, opacity: 0.96 }).addTo(this.layerRota);

      for (const seg of ativa.trechos_transito || []) {
        if (seg.coords?.length >= 2) {
          L.polyline(seg.coords, { color: seg.cor, weight: 7, opacity: 0.96 })
            .bindTooltip(`Trânsito lento neste trecho (+${seg.atraso_min} min)`)
            .addTo(this.layerRota);
        }
      }

      const o = routePayload.origem;
      const d = routePayload.destino;
      const iconA = L.divIcon({
        className: "",
        html: `<div class="route-pin" style="background:#16a34a;">A</div>`,
        iconSize: [28, 28],
        iconAnchor: [14, 14],
      });
      const iconB = L.divIcon({
        className: "",
        html: `<div class="route-pin" style="background:#dc2626;">B</div>`,
        iconSize: [28, 28],
        iconAnchor: [14, 14],
      });

      L.marker([o.lat, o.lon], { icon: iconA }).bindPopup(`<b>🟢 Origem:</b> ${esc(originLabel)}`).addTo(this.layerRota);
      L.marker([d.lat, d.lon], { icon: iconB }).bindPopup(`<b>🔴 Destino:</b> ${esc(destLabel)}`).addTo(this.layerRota);

      this.map.fitBounds(L.latLngBounds(ativa.coords), { padding: [55, 55] });
    }
  }

  clearRoute() {
    this.layerRota.clearLayers();
  }

  async inspectPoint(lat, lon) {
    this.map.flyTo([lat, lon], Math.max(this.map.getZoom(), 15.5), { animate: true, duration: 0.6 });
    await this._handleMapClick({ latlng: L.latLng(lat, lon) });
  }

  async _handleMapClick(e) {
    const lat = e.latlng.lat;
    const lon = e.latlng.lng;

    if (this.pickMode) {
      const target = this.pickMode;
      this.setPickMode(null);
      this.callbacks.onMapPointPicked?.(target, lat, lon);
      return;
    }

    const zoomAtual = Math.round(this.map.getZoom());
    this.layerDestaque.clearLayers();

    const popup = L.popup({ maxWidth: 345 })
      .setLatLng(e.latlng)
      .setContent(`<div class="card-via"><b>🔎 Consultando trânsito real desta via...</b></div>`)
      .openOn(this.map);

    try {
      const info = await api.inspect(lat, lon, zoomAtual);

      const alertaProxHtml = info.incidente_proximo
        ? `<div class="card-via-alert">
             <b>${info.incidente_proximo.emoji} ${esc(info.incidente_proximo.tipo)}</b> (a ${info.incidente_proximo.dist_m} m)<br>
             ${esc(info.incidente_proximo.desc)}
           </div>`
        : "";

      const routePickBtns = `
        <div class="card-btn-row">
          <button class="card-via-btn alt" id="btn-via-orig">🟢 Origem Rota</button>
          <button class="card-via-btn alt" id="btn-via-dest">🔴 Destino Rota</button>
        </div>
        <div class="card-btn-row">
          <a class="card-via-btn alt" href="${esc(info.street_view_url)}" target="_blank" rel="noopener">🧭 Street View</a>
          <button class="card-via-btn" style="margin-top:0;" id="btn-via-waze">⚠️ Ver no Waze</button>
        </div>
      `;

      let html = "";
      if (info.tem_fluxo) {
        if (info.trecho_coords?.length >= 2) {
          L.polyline(info.trecho_coords, { color: info.cor, weight: 7, opacity: 0.82 }).addTo(this.layerDestaque);
        }
        const atrasoTxt =
          info.atraso_min > 0
            ? `<b style="color:#dc2626;">+${info.atraso_min} min de atraso</b>`
            : `<span style="color:#16a34a;">Sem atraso relevante</span>`;

        html = `
          <div class="card-via">
            <div class="card-via-head" style="border-bottom-color:${info.cor};">${esc(info.nivel_txt)} (${info.fluidez_pct ?? 100}%)</div>
            <div><b>${esc(info.via)}</b></div>
            <div style="color:#475569; font-size:12px; margin-bottom:6px;">${esc(info.bairro)} • Rio de Janeiro</div>
            <div>Velocidade média: <b>${info.vel_atual} km/h</b> <span style="color:#64748b;">(normal: ${info.vel_livre} km/h)</span></div>
            <div>Tempo no trecho: <b>${info.tempo_min} min</b> • ${atrasoTxt}</div>
            ${alertaProxHtml}
            ${routePickBtns}
            <div style="font-size:10.5px; color:#64748b; margin-top:5px;">Atualizado às ${esc(info.hora)} • Fonte: TomTom</div>
          </div>
        `;
      } else {
        const aviso = info.erro_fluxo
          ? `Não foi possível ler o fluxo (${esc(info.erro_fluxo)}).`
          : `Clique diretamente em uma rua ou avenida principal para medir a velocidade real.`;

        html = `
          <div class="card-via">
            <div class="card-via-head" style="border-bottom-color:#2563eb;">📍 ${esc(info.via)}</div>
            <div style="color:#475569; font-size:12px; margin-bottom:6px;">${esc(info.bairro)} • Rio de Janeiro</div>
            <div style="font-size:12px; color:#334155;">${aviso}</div>
            ${alertaProxHtml}
            ${routePickBtns}
          </div>
        `;
      }

      popup.setContent(html);

      const rotuloPonto =
        info.via && info.via !== "Via não identificada"
          ? `${info.via} (${info.bairro})`
          : info.bairro;

      document.getElementById("btn-via-waze")?.addEventListener("click", () => {
        this.map.closePopup();
        this.callbacks.onOpenWazeAt?.(lat, lon, 16);
      });
      document.getElementById("btn-via-orig")?.addEventListener("click", () => {
        this.map.closePopup();
        this.callbacks.onSetRoutePoint?.("origin", { nome: rotuloPonto, lat, lon });
      });
      document.getElementById("btn-via-dest")?.addEventListener("click", () => {
        this.map.closePopup();
        this.callbacks.onSetRoutePoint?.("dest", { nome: rotuloPonto, lat, lon });
      });
    } catch (err) {
      popup.setContent(`<div class="card-via">Erro ao consultar via: ${esc(err.message)}</div>`);
    }
  }
}
