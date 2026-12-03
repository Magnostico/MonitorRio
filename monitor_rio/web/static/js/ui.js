/**
 * Controlador de UI: abas, sidebar, busca global, incidentes, chuva, notícias,
 * barra de saúde e modais (Configurações e QR Code Waze).
 */

import { api, esc, normalizar, showToast } from "./api.js";

export class UIController {
  constructor(mapCtrl, cameraExplorer, callbacks = {}) {
    this.mapCtrl = mapCtrl;
    this.cameraExplorer = cameraExplorer;
    this.callbacks = callbacks;

    this.bairros = [];
    this.incidents = [];
    this.incidentFilter = "all";
    this.currentQrUrl = "";

    // DOM principais
    this.sidebar = document.getElementById("sidebar");
    this.sidebarToggle = document.getElementById("sidebar-toggle");
    this.paneMapa = document.getElementById("pane-mapa");
    this.paneWaze = document.getElementById("pane-waze");
    this.mapLegend = document.getElementById("map-legend");
    this.wazeFrame = document.getElementById("waze-full");
    this.tabMapa = document.getElementById("tab-mapa");
    this.tabWaze = document.getElementById("tab-waze");
    this.btnToggleCams = document.getElementById("btn-toggle-cams");
    this.btnToggleRain = document.getElementById("btn-toggle-rain");

    this.searchInput = document.getElementById("global-search");
    this.searchList = document.getElementById("global-search-list");
    this.healthBar = document.getElementById("health-bar");

    this._bindEvents();
  }

  setBairros(bairros) {
    this.bairros = bairros || [];
  }

  _bindEvents() {
    // Abas Mapa / Waze
    this.tabMapa.addEventListener("click", () => this.openMapTab());
    this.tabWaze.addEventListener("click", () => {
      const { lat, lon, zoom } = this.mapCtrl.getCenterAndZoom();
      this.openWazeAt(lat, lon, zoom);
    });

    // Botão Rota Waze na barra superior
    document.getElementById("btn-open-route")?.addEventListener("click", () => {
      this.openSidebarPane("pane-route");
      document.getElementById("route-origin")?.focus();
    });

    // Toggles de camadas rápidas
    this.btnToggleCams.addEventListener("click", () => {
      this.mapCtrl.setCamerasVisible(!this.mapCtrl.camerasVisiveis);
    });
    this.btnToggleRain.addEventListener("click", () => {
      this.mapCtrl.setAlertaRioVisible(!this.mapCtrl.alertaRioVisivel);
    });

    // Sidebar collapse
    this.sidebarToggle.addEventListener("click", () => {
      const collapsed = this.sidebar.classList.toggle("collapsed");
      this.sidebarToggle.textContent = collapsed ? "▶" : "◀";
      this.mapCtrl.invalidateSize();
    });

    // Sidebar tabs
    document.querySelectorAll(".stab").forEach((btn) => {
      btn.addEventListener("click", () => this.openSidebarPane(btn.dataset.pane));
    });

    // Incident category chips
    document.querySelectorAll("#inc-filter-chips .chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        document.querySelectorAll("#inc-filter-chips .chip").forEach((c) => c.classList.remove("active"));
        chip.classList.add("active");
        this.incidentFilter = chip.dataset.cat || "all";
        this.renderIncidentsList();
      });
    });

    // Busca Global (Bairros + Câmeras + Nominatim)
    this.searchInput.addEventListener("input", () => this._updateGlobalSuggestions());
    this.searchInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        this._executeGlobalSearch();
      } else if (e.key === "Escape") {
        this.searchList.classList.remove("open");
      }
    });
    document.getElementById("btn-global-search")?.addEventListener("click", () => this._executeGlobalSearch());
    document.addEventListener("click", (e) => {
      if (!e.target.closest("#global-search-wrap")) this.searchList.classList.remove("open");
    });

    // Modais
    this._bindSettingsModal();
    this._bindQrModal();
  }

  openSidebarPane(paneId) {
    if (this.sidebar.classList.contains("collapsed")) {
      this.sidebar.classList.remove("collapsed");
      this.sidebarToggle.textContent = "◀";
      this.mapCtrl.invalidateSize();
    }
    document.querySelectorAll(".stab").forEach((b) => {
      b.classList.toggle("active", b.dataset.pane === paneId);
    });
    document.querySelectorAll(".panel-pane").forEach((p) => {
      p.classList.toggle("active", p.id === paneId);
    });
  }

  openMapTab() {
    this.tabMapa.classList.add("active");
    this.tabMapa.classList.remove("btn-ghost");
    this.tabWaze.classList.remove("active");
    this.tabWaze.classList.add("btn-ghost");
    this.paneMapa.style.display = "block";
    this.mapLegend.style.display = "";
    this.paneWaze.style.display = "none";
    this.mapCtrl.invalidateSize();
  }

  openWazeAt(lat, lon, zoom = 14) {
    const url = `https://embed.waze.com/pt-BR/iframe?zoom=${zoom}&lat=${Number(lat).toFixed(5)}&lon=${Number(lon).toFixed(5)}&pin=1&ct=livemap`;
    this.openWazeUrl(url);
  }

  openWazeUrl(url) {
    this.wazeFrame.src = url;
    this.tabWaze.classList.add("active");
    this.tabWaze.classList.remove("btn-ghost");
    this.tabMapa.classList.remove("active");
    this.tabMapa.classList.add("btn-ghost");
    this.paneMapa.style.display = "none";
    this.mapLegend.style.display = "none";
    this.paneWaze.style.display = "flex";
  }

  setWazeFrameUrl(url) {
    this.wazeFrame.src = url;
  }

  syncCameraToggleButton(visible) {
    this.btnToggleCams.classList.toggle("btn-cam-on", visible);
  }

  syncRainToggleButton(visible) {
    this.btnToggleRain.classList.toggle("btn-rain-on", visible);
  }

  _updateGlobalSuggestions() {
    const raw = this.searchInput.value.trim();
    const q = normalizar(raw);
    if (!q) {
      this.searchList.classList.remove("open");
      return;
    }

    const bairrosHit = this.bairros.filter((b) => normalizar(b.nome).includes(q)).slice(0, 6);
    const camsHit = this.cameraExplorer.searchQuick(raw, 4);

    let html = "";
    if (bairrosHit.length) {
      html += `<div class="dropdown-section">Bairros e Pontos do Rio</div>`;
      html += bairrosHit
        .map(
          (b) => `
          <div class="dropdown-item" data-type="loc" data-nome="${esc(b.nome)}" data-lat="${b.lat}" data-lon="${b.lon}">
            <span>📍 ${esc(b.nome)}</span>
            <span class="dropdown-sub">Ir ao mapa</span>
          </div>`
        )
        .join("");
    }

    if (camsHit.length) {
      html += `<div class="dropdown-section">Câmeras COR (${camsHit.length}+)</div>`;
      html += camsHit
        .map(
          (c) => `
          <div class="dropdown-item" data-type="cam" data-id="${esc(c.id)}">
            <span>🎥 ${esc(c.nome)}</span>
            <span class="dropdown-sub">#${esc(c.id)}</span>
          </div>`
        )
        .join("");
    }

    html += `
      <div class="dropdown-item" data-type="remote">
        <span>🔎 Buscar rua ou endereço "<b>${esc(raw)}</b>"</span>
        <span class="dropdown-sub">Enter</span>
      </div>`;

    this.searchList.innerHTML = html;
    this.searchList.classList.add("open");

    this.searchList.querySelectorAll(".dropdown-item").forEach((el) => {
      el.addEventListener("click", () => {
        this.searchList.classList.remove("open");
        const type = el.dataset.type;
        if (type === "loc") {
          this.searchInput.value = el.dataset.nome;
          this.openMapTab();
          this.mapCtrl.flyToLocation(el.dataset.nome, Number(el.dataset.lat), Number(el.dataset.lon), 14);
        } else if (type === "cam") {
          this.openMapTab();
          this.mapCtrl.focusCamera(el.dataset.id);
        } else {
          this._executeGlobalSearch();
        }
      });
    });
  }

  async _executeGlobalSearch() {
    const raw = this.searchInput.value.trim();
    if (!raw) return;
    this.searchList.classList.remove("open");

    const q = normalizar(raw);
    const exato =
      this.bairros.find((b) => normalizar(b.nome) === q) ||
      this.bairros.find((b) => normalizar(b.nome).includes(q));
    if (exato) {
      this.searchInput.value = exato.nome;
      this.openMapTab();
      this.mapCtrl.flyToLocation(exato.nome, exato.lat, exato.lon, 14);
      return;
    }

    // Se for número puro de câmera, foca direto na câmera!
    if (/^\d{1,6}$/.test(raw)) {
      const padded = raw.padStart(6, "0");
      if (this.mapCtrl.cameraMarkersById.has(padded)) {
        this.openMapTab();
        this.mapCtrl.focusCamera(padded);
        return;
      }
    }

    try {
      const res = await api.search(raw, true);
      if (res.locais?.length) {
        const hit = res.locais[0];
        this.openMapTab();
        this.mapCtrl.flyToLocation(hit.nome, hit.lat, hit.lon, 15);
        showToast(`Local encontrado: ${hit.nome}`, "success");
      } else if (res.cameras?.length) {
        this.openMapTab();
        this.mapCtrl.focusCamera(res.cameras[0].id);
        showToast(`Câmera encontrada: ${res.cameras[0].nome}`, "success");
      } else {
        showToast(`Nenhum local ou câmera encontrado para "${raw}".`, "warning");
      }
    } catch (err) {
      showToast(`Erro na busca: ${err.message}`, "error");
    }
  }

  setIncidents(incidentMarkers) {
    this.incidents = incidentMarkers || [];
    document.getElementById("stab-inc-n").textContent = String(this.incidents.length);
    document.getElementById("inc-total-label").textContent = `${this.incidents.length} ativas`;
    this.renderIncidentsList();
  }

  renderIncidentsList() {
    const listEl = document.getElementById("incidents-list");
    if (!listEl) return;

    let items = this.incidents;
    if (this.incidentFilter !== "all") {
      const cats = new Set(this.incidentFilter.split(",").map(Number));
      items = items.filter((i) => cats.has(i.cat_id));
    }

    if (!items.length) {
      listEl.innerHTML = `<div class="empty-state">Nenhuma ocorrência ativa para este filtro no momento.</div>`;
      return;
    }

    listEl.innerHTML = items
      .slice(0, 80)
      .map((item, idx) => {
        const atraso = item.atraso_min > 0 ? `+${item.atraso_min} min` : "";
        return `
          <div class="item-card" data-inc-idx="${idx}" style="border-left-color:${item.cor};">
            <div class="item-card-meta" style="color:${item.cor};">
              <span>${item.emoji} ${esc(item.tipo.toUpperCase())}</span>
              <span>${esc(atraso)}</span>
            </div>
            <div class="item-card-title">${esc(item.trecho)}</div>
            <div class="item-card-sub">${esc(item.desc)}</div>
          </div>`;
      })
      .join("");

    listEl.querySelectorAll("[data-inc-idx]").forEach((card) => {
      card.addEventListener("click", () => {
        const ev = items[Number(card.dataset.incIdx)];
        if (ev) {
          this.openMapTab();
          this.mapCtrl.map.setView([ev.lat, ev.lon], 15, { animate: true });
          ev.marker?.openPopup();
        }
      });
    });
  }

  renderWeatherSidebar(alertaRio, climaBairros) {
    const arList = document.getElementById("alerta-rio-list");
    const rainLabel = document.getElementById("rain-summary-label");
    const comChuva = (alertaRio || []).filter((e) => e.m15 > 0 || e.h01 > 0).length;

    if (rainLabel) {
      rainLabel.textContent = comChuva > 0 ? `⚠️ ${comChuva} com chuva agora` : `${(alertaRio || []).length} estações • Tempo seco`;
    }

    if (arList) {
      if (!alertaRio?.length) {
        arList.innerHTML = `<div class="empty-state">Dados dos pluviômetros Alerta Rio indisponíveis no momento.</div>`;
      } else {
        arList.innerHTML = alertaRio
          .slice(0, 15)
          .map(
            (e) => `
            <div class="item-card" style="border-left-color:${e.cor};" data-rain-pt="${e.lat},${e.lon}">
              <div class="item-card-meta">
                <span>${esc(e.nome)}</span>
                <span style="color:${e.cor};">${esc(e.nivel_txt)}</span>
              </div>
              <div class="item-card-sub">
                15m: <b>${e.m15} mm</b> • 1h: <b>${e.h01} mm</b> • 24h: <b>${e.h24} mm</b>
                ${e.hora ? `• ${esc(e.hora)}` : ""}
              </div>
            </div>`
          )
          .join("");

        arList.querySelectorAll("[data-rain-pt]").forEach((el) => {
          el.addEventListener("click", () => {
            const [lat, lon] = el.dataset.rainPt.split(",").map(Number);
            this.openMapTab();
            this.mapCtrl.setAlertaRioVisible(true);
            this.mapCtrl.map.setView([lat, lon], 14, { animate: true });
          });
        });
      }
    }

    const climaList = document.getElementById("clima-bairros-list");
    if (climaList) {
      climaList.innerHTML = (climaBairros || [])
        .map(
          (c) => `
          <div class="item-card" style="border-left-color:${c.chuva > 0 ? "#0284c7" : "#38bdf8"};" data-clima-pt="${c.lat},${c.lon}">
            <div class="item-card-meta">
              <span>${c.emoji} ${esc(c.bairro)}</span>
              <span><b>${c.temp}°C</b></span>
            </div>
            <div class="item-card-sub">
              ${esc(c.condicao)} • Umidade ${c.umidade}% • Vento ${c.vento} km/h
              ${c.chuva > 0 ? `• <b>${c.chuva} mm</b>` : ""}
            </div>
          </div>`
        )
        .join("");

      climaList.querySelectorAll("[data-clima-pt]").forEach((el) => {
        el.addEventListener("click", () => {
          const [lat, lon] = el.dataset.climaPt.split(",").map(Number);
          this.openMapTab();
          this.mapCtrl.map.setView([lat, lon], 13, { animate: true });
        });
      });
    }
  }

  renderNews(noticias) {
    const el = document.getElementById("news-list");
    if (!el) return;
    if (!noticias?.length) {
      el.innerHTML = `<div class="empty-state">Sem notícias do G1 Rio neste momento.</div>`;
      return;
    }
    el.innerHTML = noticias
      .map(
        (n) => `
        <a class="item-card" style="border-left-color:#dc2626;" href="${esc(n.link)}" target="_blank" rel="noopener">
          <div class="item-card-meta" style="color:#f87171;">
            <span>G1 RIO</span>
            <span>${esc(n.data)}</span>
          </div>
          <div class="item-card-title">${esc(n.titulo)}</div>
        </a>`
      )
      .join("");
  }

  renderHealthPills(saude) {
    if (!this.healthBar) return;
    this.healthBar.innerHTML = (saude || [])
      .map((s) => {
        const ico =
          s.nivel === "ok" ? "🟢" : s.nivel === "aviso" ? "🟡" : s.nivel === "off" ? "⚪" : "🔴";
        const latencia = s.ms > 0 ? ` • ${s.ms} ms` : "";
        return `<span class="pill pill-${esc(s.nivel)}">${ico} ${esc(s.servico)}: <b>${esc(s.itens)}</b> (${esc(s.status)}${latencia})</span>`;
      })
      .join("");
  }

  _bindSettingsModal() {
    const modal = document.getElementById("modal-settings");
    const slider = document.getElementById("cfg-interval");
    const sliderVal = document.getElementById("cfg-interval-val");
    const tomtomInput = document.getElementById("cfg-tomtom");
    const tomtomHint = document.getElementById("cfg-tomtom-hint");
    const showCamsCb = document.getElementById("cfg-show-cams");
    const persistCb = document.getElementById("cfg-persist-env");

    slider.addEventListener("input", () => {
      sliderVal.textContent = `${slider.value}s`;
    });

    const closeModal = () => modal.classList.remove("open");

    document.getElementById("btn-settings")?.addEventListener("click", () => {
      const cfg = this.callbacks.getConfig?.() || {};
      slider.value = cfg.refresh_interval_seconds || 45;
      sliderVal.textContent = `${slider.value}s`;
      showCamsCb.checked = cfg.show_cameras_on_start !== false;
      tomtomInput.value = "";
      tomtomHint.textContent = cfg.has_tomtom_key
        ? `Chave atual configurada: ${cfg.tomtom_key_masked}`
        : "Nenhuma chave TomTom configurada (rotas usarão fallback OSRM).";
      modal.classList.add("open");
    });

    document.getElementById("btn-close-settings")?.addEventListener("click", closeModal);
    document.getElementById("btn-cancel-settings")?.addEventListener("click", closeModal);
    modal.addEventListener("click", (e) => {
      if (e.target === modal) closeModal();
    });

    document.getElementById("btn-save-settings")?.addEventListener("click", async () => {
      const payload = {
        refresh_interval_seconds: Number(slider.value),
        show_cameras_on_start: Boolean(showCamsCb.checked),
        persist_env: Boolean(persistCb.checked),
      };
      if (tomtomInput.value.trim()) {
        payload.tomtom_api_key = tomtomInput.value.trim();
      }
      try {
        const res = await api.updateConfig(payload);
        this.callbacks.onConfigSaved?.(res.config);
        closeModal();
        showToast("Configurações salvas e aplicadas!", "success");
      } catch (err) {
        showToast(`Erro ao salvar configurações: ${err.message}`, "error");
      }
    });
  }

  _bindQrModal() {
    const modal = document.getElementById("modal-qr");
    const closeModal = () => modal.classList.remove("open");

    document.getElementById("btn-close-qr")?.addEventListener("click", closeModal);
    modal.addEventListener("click", (e) => {
      if (e.target === modal) closeModal();
    });

    document.getElementById("btn-copy-waze-link")?.addEventListener("click", async () => {
      if (!this.currentQrUrl) return;
      try {
        await navigator.clipboard.writeText(this.currentQrUrl);
        showToast("Link da rota Waze copiado!", "success");
      } catch {
        showToast("Não foi possível copiar automaticamente.", "warning");
      }
    });
  }

  showQrModal(url, caption = "") {
    this.currentQrUrl = url;
    const modal = document.getElementById("modal-qr");
    const box = document.getElementById("qr-container");
    const cap = document.getElementById("qr-caption");
    const linkOpen = document.getElementById("link-qr-open");

    linkOpen.href = url;
    if (caption) cap.textContent = caption;

    if (typeof window.qrcode === "function") {
      const qr = window.qrcode(0, "M");
      qr.addData(url);
      qr.make();
      box.innerHTML = qr.createSvgTag({ cellSize: 5, margin: 2, scalable: true });
    } else {
      box.innerHTML = `<div style="color:#0f172a; font-size:12px; padding:12px;">QR offline — use os botões abaixo para copiar ou abrir o link do Waze.</div>`;
    }

    modal.classList.add("open");
  }
}
