/**
 * Orquestrador principal do Monitor Trânsito Rio v9.2.
 */

import { api, showToast } from "./api.js?v=9.2.1";
import { RioMapController } from "./map.js?v=9.2.1";
import { RoutePlanner } from "./routing.js?v=9.2.1";
import { UIController } from "./ui.js?v=9.2.1";

class MonitorApp {
  constructor() {
    this.config = {
      refresh_interval_seconds: 45,
      has_tomtom_key: false,
      tomtom_key_masked: "",
    };
    this.countdown = 45;
    this.paused = false;
    this.loading = false;
    this.timerId = null;

    this.statusText = document.getElementById("status-text");
    this.liveDot = document.getElementById("live-dot");
    this.timerLabel = document.getElementById("timer-label");
    this.btnPause = document.getElementById("btn-pause");
    this.btnRefresh = document.getElementById("btn-refresh");

    this.mapCtrl = new RioMapController("pane-mapa", {
      onRainVisibilityChange: (v) => this.ui?.syncRainToggleButton(v),
      onOpenWazeAt: (lat, lon, zoom) => this.ui?.openWazeAt(lat, lon, zoom),
      onSetRoutePoint: (kind, pt) => this.routes?.setPoint(kind, pt, true),
      onMapPointPicked: (kind, lat, lon) => this.routes?.handleMapPicked(kind, lat, lon),
      onSelectRouteAlternative: (idx) => this.routes?.selectAlternative(idx),
    });

    this.ui = new UIController(this.mapCtrl, {
      getConfig: () => this.config,
      onForceRefresh: () => {
        this.countdown = this.config.refresh_interval_seconds || 45;
        this.refreshDashboard(true);
      },
      onConfigSaved: (newCfg) => {
        this.config = newCfg;
        this.countdown = newCfg.refresh_interval_seconds || 45;
        this.refreshDashboard(true);
      },
    });

    this.routes = new RoutePlanner(this.mapCtrl, {
      onOpenMapTab: () => this.ui.openMapTab(),
      onOpenRoutePane: () => this.ui.openSidebarPane("pane-route"),
      onOpenWazeUrl: (url) => this.ui.openWazeUrl(url),
      onSetWazeUrl: (url) => this.ui.setWazeFrameUrl(url),
      onShowQrModal: (url, cap) => this.ui.showQrModal(url, cap),
    });

    this._bindGlobalControls();
  }

  _bindGlobalControls() {
    this.btnRefresh?.addEventListener("click", () => {
      this.countdown = this.config.refresh_interval_seconds || 45;
      this.refreshDashboard(true);
    });

    this.btnPause?.addEventListener("click", () => {
      this.paused = !this.paused;
      this.btnPause.textContent = this.paused ? "▶️" : "⏸️";
      this.btnPause.title = this.paused
        ? "Retomar atualização automática"
        : "Pausar atualização automática";
      this.timerLabel.textContent = this.paused
        ? "Auto-refresh pausado"
        : `Atualiza em ${this.countdown}s`;
      showToast(this.paused ? "Atualização automática pausada." : "Atualização automática retomada.", "info");
    });
  }

  async init() {
    try {
      const boot = await api.bootstrap();
      this.config = boot.config || this.config;
      this.countdown = this.config.refresh_interval_seconds || 45;

      this.ui.setBairros(boot.bairros || []);
      this.routes.setBairros(boot.bairros || []);

      await this.refreshDashboard(false);
      this._startTimer();
    } catch (err) {
      this.statusText.textContent = `Erro ao iniciar: ${err.message}`;
      showToast(`Erro na inicialização: ${err.message}`, "error");
    }
  }

  async refreshDashboard(force = false) {
    if (this.loading) return;
    this.loading = true;
    this.liveDot?.classList.add("loading");

    try {
      const d = await api.dashboard(force);

      this.mapCtrl.renderClima(d.clima);
      this.mapCtrl.renderAlertaRio(d.alerta_rio);
      this.mapCtrl.renderRadar(d.radar);
      const markers = this.mapCtrl.renderIncidentes(d.incidentes);
      this.mapCtrl.renderCorVigilia(d.cor);

      this.ui.renderExecutiveKpis(d.resumo);
      this.ui.renderCorridors(d.corredores, d.resumo?.indice_fluidez);
      this.ui.setIncidents(markers);
      this.ui.renderWeatherSidebar(d.alerta_rio, d.clima);
      this.ui.renderNews(d.noticias);
      this.ui.renderHealthPills(d.saude);

      this.statusText.textContent = `Ao vivo • Atualizado às ${d.atualizado_em}`;
    } catch (err) {
      this.statusText.textContent = `Falha na atualização: ${err.message}`;
      showToast(`Erro ao atualizar painel: ${err.message}`, "error");
    } finally {
      this.loading = false;
      this.liveDot?.classList.remove("loading");
      this.countdown = this.config.refresh_interval_seconds || 45;
    }
  }

  _startTimer() {
    if (this.timerId) clearInterval(this.timerId);
    this.timerId = setInterval(() => {
      if (this.loading || this.paused) return;
      this.countdown -= 1;
      if (this.countdown <= 0) {
        this.refreshDashboard(false);
      } else {
        this.timerLabel.textContent = `Atualiza em ${this.countdown}s`;
      }
    }, 1000);
  }
}

document.addEventListener("DOMContentLoaded", () => {
  const app = new MonitorApp();
  app.init();
});
