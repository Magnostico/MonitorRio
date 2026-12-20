/**
 * Controlador de UI v9.2: busca global estilo Google Maps (AddressAutocomplete),
 * KPIs executivos, corredores expressos, incidentes, chuva, notícias, saúde e atalhos.
 */

import { api, copyToClipboard, esc, normalizar, renderQrSvg, showToast } from "./api.js?v=9.2.1";
import { AddressAutocomplete } from "./autocomplete.js?v=9.2.1";

export class UIController {
  constructor(mapCtrl, callbacks = {}) {
    this.mapCtrl = mapCtrl;
    this.callbacks = callbacks;

    this.bairros = [];
    this.incidents = [];
    this.incidentFilter = "all";
    this.incidentSearch = "";
    this.currentQrUrl = "";

    this.sidebar = document.getElementById("sidebar");
    this.sidebarToggle = document.getElementById("sidebar-toggle");
    this.paneMapa = document.getElementById("pane-mapa");
    this.paneWaze = document.getElementById("pane-waze");
    this.mapLegend = document.getElementById("map-legend");
    this.kpiStrip = document.getElementById("kpi-strip");
    this.styleSwitcher = document.getElementById("map-style-bar");
    this.wazeFrame = document.getElementById("waze-full");
    this.tabMapa = document.getElementById("tab-mapa");
    this.tabWaze = document.getElementById("tab-waze");
    this.btnToggleRain = document.getElementById("btn-toggle-rain");

    this.searchInput = document.getElementById("global-search");
    this.searchList = document.getElementById("global-search-list");
    this.healthBar = document.getElementById("health-bar");

    // Autocomplete estilo Google Maps na busca global
    this.globalAC = new AddressAutocomplete({
      inputEl: this.searchInput,
      dropdownEl: this.searchList,
      wrapEl: document.getElementById("global-search-wrap"),
      clearBtnEl: document.getElementById("btn-clear-global-search"),
      getLocalBairros: () => this.bairros,
      onSelect: (item) => {
        this.openMapTab();
        this.mapCtrl.flyToLocation(item.nome, item.lat, item.lon, item.zoom || 17, item.detalhe || "");
      },
    });

    this._bindEvents();
  }

  setBairros(bairros) {
    this.bairros = bairros || [];
  }

  _bindEvents() {
    this.tabMapa.addEventListener("click", () => this.openMapTab());
    this.tabWaze.addEventListener("click", () => {
      const { lat, lon, zoom } = this.mapCtrl.getCenterAndZoom();
      this.openWazeAt(lat, lon, zoom);
    });

    document.getElementById("btn-open-route")?.addEventListener("click", () => {
      this.openSidebarPane("pane-route");
      document.getElementById("route-origin")?.focus();
    });

    document.getElementById("kpi-fluidity")?.addEventListener("click", () => this.openSidebarPane("pane-corridors"));
    document.getElementById("kpi-incidents")?.addEventListener("click", () => this.openSidebarPane("pane-incidents"));
    document.getElementById("kpi-weather")?.addEventListener("click", () => this.openSidebarPane("pane-weather"));

    this.btnToggleRain.addEventListener("click", () => {
      this.mapCtrl.setAlertaRioVisible(!this.mapCtrl.alertaRioVisivel);
    });

    this.sidebarToggle.addEventListener("click", () => this.toggleSidebar());

    document.querySelectorAll(".stab").forEach((btn) => {
      btn.addEventListener("click", () => this.openSidebarPane(btn.dataset.pane));
    });

    document.querySelectorAll("#inc-filter-chips .chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        document.querySelectorAll("#inc-filter-chips .chip").forEach((c) => c.classList.remove("active"));
        chip.classList.add("active");
        this.incidentFilter = chip.dataset.cat || "all";
        this.renderIncidentsList();
      });
    });

    document.getElementById("inc-search-input")?.addEventListener("input", (e) => {
      this.incidentSearch = e.target.value || "";
      this.renderIncidentsList();
    });

    document.getElementById("btn-global-search")?.addEventListener("click", async () => {
      const hit = await this.globalAC.searchAndSelectFirst();
      if (!hit && this.searchInput.value.trim()) {
        showToast(`Nenhum endereço encontrado para "${this.searchInput.value.trim()}" no Rio.`, "warning");
      }
    });

    document.addEventListener("keydown", (e) => {
      const tag = (e.target?.tagName || "").toLowerCase();
      const typing = tag === "input" || tag === "textarea" || tag === "select";

      if (e.key === "Escape") {
        document.querySelectorAll(".modal-backdrop.open").forEach((m) => m.classList.remove("open"));
        return;
      }
      if (typing || e.ctrlKey || e.metaKey || e.altKey) return;

      if (e.key === "/") {
        e.preventDefault();
        this.searchInput.focus();
        this.searchInput.select();
      } else if (e.key.toLowerCase() === "r") {
        e.preventDefault();
        this.openSidebarPane("pane-route");
        document.getElementById("route-origin")?.focus();
      } else if (e.key.toLowerCase() === "f") {
        e.preventDefault();
        this.callbacks.onForceRefresh?.();
      } else if (e.key.toLowerCase() === "b") {
        e.preventDefault();
        this.toggleSidebar();
      }
    });

    this._bindSettingsModal();
    this._bindQrModal();
  }

  toggleSidebar() {
    const collapsed = this.sidebar.classList.toggle("collapsed");
    this.sidebarToggle.textContent = collapsed ? "▶" : "◀";
    this.mapCtrl.invalidateSize();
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
    this.kpiStrip.style.display = "";
    if (this.styleSwitcher) this.styleSwitcher.style.display = "";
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
    this.kpiStrip.style.display = "none";
    if (this.styleSwitcher) this.styleSwitcher.style.display = "none";
    this.paneWaze.style.display = "flex";
  }

  setWazeFrameUrl(url) {
    this.wazeFrame.src = url;
  }

  syncRainToggleButton(visible) {
    this.btnToggleRain.classList.toggle("btn-rain-on", visible);
  }

  renderExecutiveKpis(resumo) {
    if (!resumo) return;

    const flEl = document.getElementById("kpi-fluidity-val");
    if (flEl) {
      if (resumo.indice_fluidez != null) {
        const idx = resumo.indice_fluidez;
        const cor = idx >= 75 ? "#4ade80" : idx >= 50 ? "#fbbf24" : "#f87171";
        flEl.innerHTML = `<span style="color:${cor};">${idx}%</span>`;
      } else {
        flEl.textContent = "N/D";
      }
    }

    const incEl = document.getElementById("kpi-incidents-val");
    if (incEl) {
      const graves = resumo.incidentes_graves || 0;
      incEl.innerHTML =
        graves > 0
          ? `<span style="color:#f87171;">${graves} graves</span> / ${resumo.total_incidentes}`
          : `${resumo.total_incidentes} ativos`;
    }

    const wEl = document.getElementById("kpi-weather-val");
    const wIco = document.getElementById("kpi-weather-ico");
    if (wEl && resumo.clima_centro) {
      if (wIco) wIco.textContent = resumo.clima_centro.emoji || "⛅";
      const chuvaTxt =
        resumo.estacoes_com_chuva > 0
          ? ` • <span style="color:#38bdf8;">${resumo.estacoes_com_chuva} chuva</span>`
          : " • Seco";
      wEl.innerHTML = `${Math.round(resumo.clima_centro.temp)}°C${chuvaTxt}`;
    }
  }

  renderCorridors(corredores, indiceFluidez) {
    const listEl = document.getElementById("corridors-list");
    const badgeEl = document.getElementById("corridors-index-badge");
    if (badgeEl) {
      if (indiceFluidez != null) {
        badgeEl.textContent = `Fluidez ${indiceFluidez}%`;
        badgeEl.style.color = indiceFluidez >= 75 ? "#86efac" : indiceFluidez >= 50 ? "#fde047" : "#fca5a5";
      } else {
        badgeEl.textContent = "Sem chave";
      }
    }
    if (!listEl) return;

    if (!corredores?.length) {
      listEl.innerHTML = `<div class="empty-state">Configure uma chave TomTom em ⚙️ Configurações para monitorar a velocidade em tempo real dos 8 corredores expressos do Rio.</div>`;
      return;
    }

    listEl.innerHTML = corredores
      .map((c) => {
        const velHtml = c.disponivel
          ? `<span class="mono" style="color:#fff; font-weight:700;">${c.vel_atual} km/h</span> <span style="color:var(--text-dim);">/ ${c.vel_livre} km/h</span>`
          : `<span style="color:var(--text-dim);">Indisponível</span>`;
        const pct = c.disponivel ? c.fluidez_pct : 0;
        const atraso = c.atraso_min > 0 ? ` • <b style="color:#fca5a5;">+${c.atraso_min} min</b>` : "";

        return `
          <div class="item-card" style="border-left-color:${c.cor};" data-corr-lat="${c.lat}" data-corr-lon="${c.lon}">
            <div class="item-card-meta">
              <span style="color:${c.cor};">${esc(c.nivel_txt.toUpperCase())}</span>
              <span class="mono" style="color:${c.cor};">${c.disponivel ? `${pct}%` : "--"}</span>
            </div>
            <div class="item-card-title">${esc(c.nome)}</div>
            <div class="item-card-sub">
              ${esc(c.trecho)} (${esc(c.regiao)})<br />
              ${velHtml}${atraso}
            </div>
            <div class="fluid-bar-track">
              <div class="fluid-bar-fill" style="width:${pct}%; background:${c.cor};"></div>
            </div>
          </div>`;
      })
      .join("");

    listEl.querySelectorAll("[data-corr-lat]").forEach((card) => {
      card.addEventListener("click", () => {
        const lat = Number(card.dataset.corrLat);
        const lon = Number(card.dataset.corrLon);
        this.openMapTab();
        this.mapCtrl.inspectPoint(lat, lon);
      });
    });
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
    const q = normalizar(this.incidentSearch);
    if (q) {
      items = items.filter(
        (i) => normalizar(i.trecho).includes(q) || normalizar(i.desc).includes(q) || normalizar(i.tipo).includes(q)
      );
    }

    if (!items.length) {
      listEl.innerHTML = `<div class="empty-state">Nenhuma ocorrência ativa para este filtro.</div>`;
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
              <span class="mono">${esc(atraso)}</span>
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
          this.mapCtrl.map.flyTo([ev.lat, ev.lon], 16, { animate: true, duration: 0.6 });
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
      rainLabel.textContent =
        comChuva > 0 ? `⚠️ ${comChuva} com chuva agora` : `${(alertaRio || []).length} estações • Seco`;
    }

    if (arList) {
      if (!alertaRio?.length) {
        arList.innerHTML = `<div class="empty-state">Pluviômetros Alerta Rio indisponíveis no momento.</div>`;
      } else {
        arList.innerHTML = alertaRio
          .slice(0, 16)
          .map(
            (e) => `
            <div class="item-card" style="border-left-color:${e.cor};" data-rain-pt="${e.lat},${e.lon}">
              <div class="item-card-meta">
                <span>${esc(e.nome)}</span>
                <span style="color:${e.cor};">${esc(e.nivel_txt)}</span>
              </div>
              <div class="item-card-sub mono">
                15m: <b>${e.m15}mm</b> • 1h: <b>${e.h01}mm</b> • 24h: <b>${e.h24}mm</b>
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
            this.mapCtrl.map.flyTo([lat, lon], 14.5, { animate: true, duration: 0.6 });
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
              <span class="mono"><b>${c.temp}°C</b></span>
            </div>
            <div class="item-card-sub">
              ${esc(c.condicao)} • Sensação ${c.sensacao ?? c.temp}°C • Umidade ${c.umidade}%
              ${c.prob_chuva_3h > 0 ? `<br />🌧️ Chance de chuva (3h): <b>${c.prob_chuva_3h}%</b>` : ""}
            </div>
          </div>`
        )
        .join("");

      climaList.querySelectorAll("[data-clima-pt]").forEach((el) => {
        el.addEventListener("click", () => {
          const [lat, lon] = el.dataset.climaPt.split(",").map(Number);
          this.openMapTab();
          this.mapCtrl.map.flyTo([lat, lon], 13.5, { animate: true, duration: 0.6 });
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
    const persistCb = document.getElementById("cfg-persist-env");

    slider.addEventListener("input", () => {
      sliderVal.textContent = `${slider.value}s`;
    });

    const closeModal = () => modal.classList.remove("open");

    document.getElementById("btn-settings")?.addEventListener("click", () => {
      const cfg = this.callbacks.getConfig?.() || {};
      slider.value = cfg.refresh_interval_seconds || 45;
      sliderVal.textContent = `${slider.value}s`;
      tomtomInput.value = "";
      tomtomHint.textContent = cfg.has_tomtom_key
        ? `Chave atual configurada: ${cfg.tomtom_key_masked}`
        : "Nenhuma chave TomTom configurada (busca usará Nominatim e rotas usarão OSRM).";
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

    document.getElementById("btn-copy-waze-link")?.addEventListener("click", () => {
      if (this.currentQrUrl) copyToClipboard(this.currentQrUrl, "Link da rota Waze copiado!");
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
    renderQrSvg(box, url, 5);
    modal.classList.add("open");
  }
}
