/**
 * Gerenciador do mapa Leaflet, camadas de trânsito, 7.300+ câmeras COR,
 * pluviômetros Alerta Rio, radar de nuvens, rotas e inspeção de vias.
 */

import { api, esc, showToast } from "./api.js";

export class RioMapController {
  constructor(containerId, callbacks = {}) {
    this.callbacks = callbacks;
    this.cameraMarkersById = new Map();
    this.incidentMarkers = [];
    this.radarUrlAtual = null;
    this.camerasVisiveis = true;
    this.alertaRioVisivel = false;
    this.pickMode = null; // null | "origin" | "dest"
    this.favoriteIds = new Set();

    // Camadas Base
    this.googleTransito = L.tileLayer(
      "https://mt1.google.com/vt/lyrs=m,traffic&hl=pt-BR&x={x}&y={y}&z={z}",
      { attribution: "Google Trânsito (PT-BR)", maxZoom: 20 }
    );
    this.sateliteTransito = L.tileLayer(
      "https://mt1.google.com/vt/lyrs=y,traffic&hl=pt-BR&x={x}&y={y}&z={z}",
      { attribution: "Google Satélite + Trânsito", maxZoom: 20 }
    );
    this.ruasEsri = L.tileLayer(
      "https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}",
      { attribution: "Esri", maxZoom: 19 }
    );
    this.mapaEscuro = L.tileLayer(
      "https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png",
      { attribution: "CartoDB Dark", maxZoom: 19 }
    );

    // Camadas Sobrepostas
    this.layerIncidentes = L.layerGroup();
    this.layerClima = L.layerGroup();
    this.layerAlertaRio = L.layerGroup();
    this.layerRadar = L.layerGroup();
    this.layerCOR = L.layerGroup();
    this.layerDestaque = L.layerGroup();
    this.layerBusca = L.layerGroup();
    this.layerRota = L.layerGroup();

    // Cluster de alta performance para 7.300+ câmeras do COR
    this.layerCameras = L.markerClusterGroup({
      maxClusterRadius: 55,
      disableClusteringAtZoom: 16,
      spiderfyOnMaxZoom: true,
      showCoverageOnHover: false,
      chunkedLoading: true,
      chunkInterval: 100,
      chunkDelay: 25,
      iconCreateFunction: (cluster) => {
        const count = cluster.getChildCount();
        const size = count >= 200 ? 40 : count >= 50 ? 35 : count >= 15 ? 31 : 27;
        return L.divIcon({
          html: `<div class="cam-cluster" style="width:${size}px;height:${size}px;">${count}</div>`,
          className: "",
          iconSize: [size, size],
        });
      },
    });

    this.map = L.map(containerId, {
      center: [-22.908, -43.240],
      zoom: 12,
      zoomControl: true,
      layers: [
        this.googleTransito,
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
        "🚦 Google Ruas + Trânsito ao Vivo": this.googleTransito,
        "🛰️ Satélite + Trânsito ao Vivo": this.sateliteTransito,
        "🗺️ Ruas Limpas (Esri)": this.ruasEsri,
        "🌙 Modo Escuro (Carto)": this.mapaEscuro,
      },
      {
        "🚧 Obras, Acidentes e Bloqueios (TomTom)": this.layerIncidentes,
        "🎥 Câmeras do COR (7.300+ Agrupadas)": this.layerCameras,
        "⛅ Clima por Bairro": this.layerClima,
        "🌧️ Pluviômetros Alerta Rio (Oficial)": this.layerAlertaRio,
        "📡 Radar de Nuvens de Chuva": this.layerRadar,
        "🚨 COR Dados Rio (vigília)": this.layerCOR,
        "🧭 Rota Traçada": this.layerRota,
      },
      { collapsed: true }
    ).addTo(this.map);

    this._bindEvents();
  }

  _bindEvents() {
    this.map.on("overlayadd", (e) => {
      if (e.layer === this.layerCameras) {
        this.camerasVisiveis = true;
        this.callbacks.onCamerasVisibilityChange?.(true);
      }
      if (e.layer === this.layerAlertaRio) {
        this.alertaRioVisivel = true;
        this.callbacks.onRainVisibilityChange?.(true);
      }
    });

    this.map.on("overlayremove", (e) => {
      if (e.layer === this.layerCameras) {
        this.camerasVisiveis = false;
        this.callbacks.onCamerasVisibilityChange?.(false);
      }
      if (e.layer === this.layerAlertaRio) {
        this.alertaRioVisivel = false;
        this.callbacks.onRainVisibilityChange?.(false);
      }
    });

    this.map.on("click", (e) => this._handleMapClick(e));
  }

  setCamerasVisible(visible) {
    this.camerasVisiveis = Boolean(visible);
    if (this.camerasVisiveis) {
      if (!this.map.hasLayer(this.layerCameras)) this.map.addLayer(this.layerCameras);
    } else if (this.map.hasLayer(this.layerCameras)) {
      this.map.removeLayer(this.layerCameras);
    }
    this.callbacks.onCamerasVisibilityChange?.(this.camerasVisiveis);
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
    const mapEl = this.map.getContainer();
    mapEl.style.cursor = mode ? "crosshair" : "";
  }

  invalidateSize() {
    setTimeout(() => this.map.invalidateSize(), 120);
  }

  getCenterAndZoom() {
    const c = this.map.getCenter();
    return { lat: c.lat, lon: c.lng, zoom: this.map.getZoom() };
  }

  flyToLocation(nome, lat, lon, zoom = 14) {
    this.layerBusca.clearLayers();
    this.map.setView([lat, lon], zoom, { animate: true });
    const marker = L.circleMarker([lat, lon], {
      radius: 9,
      color: "#ffffff",
      weight: 2.5,
      fillColor: "#2563eb",
      fillOpacity: 0.92,
    })
      .bindPopup(
        `<div class="card-via">
          <div class="card-via-head" style="border-bottom-color:#2563eb;">📍 ${esc(nome)}</div>
          <div style="font-size:12px; color:#475569;">Lat ${lat.toFixed(5)} • Lon ${lon.toFixed(5)}</div>
          <div class="card-btn-row">
            <button class="card-via-btn alt" data-pick-orig="1">🟢 Origem</button>
            <button class="card-via-btn alt" data-pick-dest="1">🔴 Destino</button>
          </div>
          <a class="card-via-btn" href="https://www.waze.com/ul?ll=${lat.toFixed(6)},${lon.toFixed(6)}&navigate=yes" target="_blank" rel="noopener">
            🚗 Navegar até aqui no Waze
          </a>
        </div>`
      )
      .addTo(this.layerBusca);

    marker.on("popupopen", () => {
      const popupEl = marker.getPopup()?.getElement();
      if (!popupEl) return;
      popupEl.querySelector("[data-pick-orig]")?.addEventListener("click", () => {
        this.callbacks.onSetRoutePoint?.("origin", { nome, lat, lon });
        this.map.closePopup();
      });
      popupEl.querySelector("[data-pick-dest]")?.addEventListener("click", () => {
        this.callbacks.onSetRoutePoint?.("dest", { nome, lat, lon });
        this.map.closePopup();
      });
    });

    marker.openPopup();
  }

  _buildCameraIcon(cam) {
    const isFav = this.favoriteIds.has(cam.id);
    const cls = isFav ? "cam-pin fav" : cam.status === "online" ? "cam-pin online" : "cam-pin";
    return L.divIcon({
      className: "",
      html: `<div class="${cls}">${isFav ? "⭐" : "🎥"}</div>`,
      iconSize: [23, 23],
      iconAnchor: [11, 11],
    });
  }

  _buildCameraPopupHtml(cam) {
    const isFav = this.favoriteIds.has(cam.id);
    const statusLabel =
      cam.status === "online"
        ? `<span style="color:#15803d; font-weight:700;">● Verificada online</span>`
        : cam.status === "offline"
          ? `<span style="color:#64748b;">● Última checagem offline (tente abrir)</span>`
          : `<span style="color:#0369a1;">● Base oficial Prefeitura/COR</span>`;

    return `
      <div class="card-via">
        <div class="card-via-head" style="border-bottom-color:#16a34a;">🎥 Câmera COR #${esc(cam.id)}</div>
        <div><b>${esc(cam.nome)}</b></div>
        <div style="font-size:11.5px; margin-top:3px;">${statusLabel}</div>
        <div style="font-size:11px; color:#64748b; margin-top:2px;">Lat: ${cam.lat.toFixed(5)} • Lon: ${cam.lon.toFixed(5)}</div>
        <a class="card-cam-btn" href="${esc(cam.url)}" target="_blank" rel="noopener">▶ Abrir vídeo ao vivo (COR Direto)</a>
        <div class="card-btn-row">
          <button class="card-via-btn alt" data-cam-fav="${esc(cam.id)}">${isFav ? "★ Remover Favorita" : "☆ Favoritar"}</button>
          <button class="card-via-btn alt" data-cam-waze="1">⚠️ Ver no Waze</button>
        </div>
      </div>
    `;
  }

  renderCameras(cameras, favoriteIds = new Set()) {
    this.favoriteIds = new Set(favoriteIds);
    this.layerCameras.clearLayers();
    this.cameraMarkersById.clear();

    const iconDefault = L.divIcon({
      className: "",
      html: `<div class="cam-pin">🎥</div>`,
      iconSize: [23, 23],
      iconAnchor: [11, 11],
    });
    const iconOnline = L.divIcon({
      className: "",
      html: `<div class="cam-pin online">🎥</div>`,
      iconSize: [23, 23],
      iconAnchor: [11, 11],
    });
    const iconFav = L.divIcon({
      className: "",
      html: `<div class="cam-pin fav">⭐</div>`,
      iconSize: [23, 23],
      iconAnchor: [11, 11],
    });

    const markers = [];
    for (const c of cameras) {
      const icon = this.favoriteIds.has(c.id)
        ? iconFav
        : c.status === "online"
          ? iconOnline
          : iconDefault;

      const m = L.marker([c.lat, c.lon], { icon })
        .bindTooltip(`🎥 ${c.nome} (#${c.id})`)
        .bindPopup(() => this._buildCameraPopupHtml(c), { maxWidth: 320 });

      m._camData = c;
      m.on("popupopen", () => {
        const popupEl = m.getPopup()?.getElement();
        if (!popupEl) return;
        popupEl.querySelector("[data-cam-fav]")?.addEventListener("click", () => {
          this.callbacks.onToggleFavoriteCamera?.(c.id);
          m.setIcon(this._buildCameraIcon(c));
          m.setPopupContent(this._buildCameraPopupHtml(c));
        });
        popupEl.querySelector("[data-cam-waze]")?.addEventListener("click", () => {
          this.map.closePopup();
          this.callbacks.onOpenWazeAt?.(c.lat, c.lon, 16);
        });
      });

      this.cameraMarkersById.set(c.id, m);
      markers.push(m);
    }

    this.layerCameras.addLayers(markers);
  }

  refreshCameraMarkerStyle(camId, favoriteIds) {
    this.favoriteIds = new Set(favoriteIds);
    const m = this.cameraMarkersById.get(camId);
    if (m && m._camData) {
      m.setIcon(this._buildCameraIcon(m._camData));
    }
  }

  focusCamera(camId) {
    if (!this.camerasVisiveis) {
      this.setCamerasVisible(true);
    }
    const marker = this.cameraMarkersById.get(camId);
    if (!marker) {
      showToast("Câmera não encontrada no mapa.", "warning");
      return;
    }
    this.layerCameras.zoomToShowLayer(marker, () => {
      this.map.setView(marker.getLatLng(), Math.max(this.map.getZoom(), 16), { animate: true });
      marker.openPopup();
    });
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
      L.marker([c.lat, c.lon], { icon: icone })
        .bindPopup(
          `<div class="card-via">
            <div class="card-via-head" style="border-bottom-color:#0284c7;">${c.emoji} ${esc(c.bairro)}</div>
            <div>Tempo: <b>${esc(c.condicao)}</b></div>
            <div>Temperatura: <b>${c.temp}°C</b> • Umidade: <b>${c.umidade}%</b></div>
            <div>Chuva agora: <b>${c.chuva} mm</b> • Vento: <b>${c.vento} km/h</b></div>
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
    if (radar && radar.url && radar.url !== this.radarUrlAtual) {
      this.radarUrlAtual = radar.url;
      this.layerRadar.clearLayers();
      L.tileLayer(radar.url, {
        opacity: 0.45,
        maxNativeZoom: 7,
        maxZoom: 19,
        zIndex: 300,
      }).addTo(this.layerRadar);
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

    // 1. Desenha rotas alternativas primeiro (mais discretas e clicáveis)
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

    // 2. Desenha a rota selecionada com contorno + linha principal + trechos de trânsito
    const ativa = rotas[selectedIndex] || rotas[0];
    if (ativa?.coords?.length) {
      L.polyline(ativa.coords, {
        color: "#0f172a",
        weight: 10,
        opacity: 0.65,
      }).addTo(this.layerRota);

      L.polyline(ativa.coords, {
        color: "#06b6d4",
        weight: 6,
        opacity: 0.95,
      }).addTo(this.layerRota);

      for (const seg of ativa.trechos_transito || []) {
        if (seg.coords?.length >= 2) {
          L.polyline(seg.coords, {
            color: seg.cor,
            weight: 7,
            opacity: 0.95,
          })
            .bindTooltip(`Trânsito lento neste trecho (+${seg.atraso_min} min)`)
            .addTo(this.layerRota);
        }
      }

      // Marcadores A (Origem) e B (Destino)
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

      L.marker([o.lat, o.lon], { icon: iconA })
        .bindPopup(`<b>🟢 Origem:</b> ${esc(originLabel)}`)
        .addTo(this.layerRota);
      L.marker([d.lat, d.lon], { icon: iconB })
        .bindPopup(`<b>🔴 Destino:</b> ${esc(destLabel)}`)
        .addTo(this.layerRota);

      const bounds = L.latLngBounds(ativa.coords);
      this.map.fitBounds(bounds, { padding: [45, 45] });
    }
  }

  clearRoute() {
    this.layerRota.clearLayers();
  }

  async _handleMapClick(e) {
    const lat = e.latlng.lat;
    const lon = e.latlng.lng;

    // Se estamos escolhendo Origem/Destino no mapa
    if (this.pickMode) {
      const target = this.pickMode;
      this.setPickMode(null);
      this.callbacks.onMapPointPicked?.(target, lat, lon);
      return;
    }

    const zoomAtual = this.map.getZoom();
    this.layerDestaque.clearLayers();

    const popup = L.popup({ maxWidth: 340 })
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

      const camProxHtml = info.camera_proxima
        ? `<a class="card-cam-btn" href="${esc(info.camera_proxima.url)}" target="_blank" rel="noopener">
             🎥 Câmera próxima (${info.camera_proxima.dist_m} m): ${esc(info.camera_proxima.nome)}
           </a>`
        : "";

      const routePickBtns = `
        <div class="card-btn-row">
          <button class="card-via-btn alt" id="btn-via-orig">🟢 Origem da Rota</button>
          <button class="card-via-btn alt" id="btn-via-dest">🔴 Destino da Rota</button>
        </div>
      `;

      let html = "";
      if (info.tem_fluxo) {
        if (info.trecho_coords?.length >= 2) {
          L.polyline(info.trecho_coords, {
            color: info.cor,
            weight: 7,
            opacity: 0.8,
          }).addTo(this.layerDestaque);
        }
        const atrasoTxt =
          info.atraso_min > 0
            ? `<b style="color:#dc2626;">+${info.atraso_min} min de atraso</b>`
            : `<span style="color:#16a34a;">Sem atraso relevante</span>`;

        html = `
          <div class="card-via">
            <div class="card-via-head" style="border-bottom-color:${info.cor};">${esc(info.nivel_txt)}</div>
            <div><b>${esc(info.via)}</b></div>
            <div style="color:#475569; font-size:12px; margin-bottom:6px;">${esc(info.bairro)} • Rio de Janeiro</div>
            <div>Velocidade média: <b>${info.vel_atual} km/h</b> <span style="color:#64748b;">(normal: ${info.vel_livre} km/h)</span></div>
            <div>Tempo no trecho: <b>${info.tempo_min} min</b> • ${atrasoTxt}</div>
            ${alertaProxHtml}
            ${camProxHtml}
            ${routePickBtns}
            <div style="font-size:11px; color:#64748b; margin-top:5px;">Atualizado às ${esc(info.hora)} • Fonte: TomTom</div>
            <button class="card-via-btn" id="btn-via-waze">⚠️ Ver também no Waze (PT-BR)</button>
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
            ${camProxHtml}
            ${routePickBtns}
            <button class="card-via-btn" id="btn-via-waze">⚠️ Ver no Waze (PT-BR)</button>
          </div>
        `;
      }

      popup.setContent(html);

      const rotuloPonto = info.via && info.via !== "Via não identificada"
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
