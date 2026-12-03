/**
 * Orquestrador principal do Monitor Trânsito Rio.
 */

import { api, showToast } from "./api.js";
import { CameraExplorer } from "./cameras.js";
import { RioMapController } from "./map.js";
import { RoutePlanner } from "./routing.js";
import { UIController } from "./ui.js";

class MonitorApp {
  constructor() {
    this.config = {
      refresh_interval_seconds: 45,
      show_cameras_on_start: true,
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

    // Instancia módulos com callbacks desacoplados
    this.mapCtrl = new RioMapController("pane-mapa", {
      onCamerasVisibilityChange: (v) => this.ui?.syncCameraToggleButton(v),
      onRainVisibilityChange: (v) => this.ui?.syncRainToggleButton(v),
      onToggleFavoriteCamera: (id) => this.cameras?.toggleFavorite(id),
      onOpenWazeAt: (lat, lon, zoom) => this.ui?.openWazeAt(lat, lon, zoom),
      onSetRoutePoint: (kind, pt) => this.routes?.setPoint(kind, pt, true),
      onMapPointPicked: (kind, lat, lon) => this.routes?.handleMapPicked(kind, lat, lon),
      onSelectRouteAlternative: (idx) => this.routes?.selectAlternative(idx),
    });

    this.cameras = new CameraExplorer(this.mapCtrl, {
      onOpenMapTab: () => this.ui.openMapTab(),
      onForceReload: () => this.loadCameras(true),
    });

    this.ui = new UIController(this.mapCtrl, this.cameras, {
      getConfig: () => this.config,
      onConfigSaved: (newCfg) => {
        this.config = newCfg;
        this.countdown = newCfg.refresh_interval_seconds || 45;
        this.refreshDashboard();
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
      this.refreshDashboard();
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
      this.mapCtrl.setCamerasVisible(this.config.show_cameras_on_start !== false);

      // Carrega painel e base completa de 7.300+ câmeras em paralelo
      await Promise.all([this.refreshDashboard(), this.loadCameras(false)]);
      this._startTimer();
    } catch (err) {
      this.statusText.textContent = `Erro ao iniciar: ${err.message}`;
      showToast(`Erro na inicialização: ${err.message}`, "error");
    }
  }

  async loadCameras(forceRefresh = false) {
    try {
      if (forceRefresh) {
        showToast("Recarregando base completa de câmeras COR...", "info");
      }
      const data = await api.cameras(forceRefresh);
      this.cameras.setCameras(data.cameras || [], data.meta || {});
      if (forceRefresh) {
        showToast(`Base atualizada: ${(data.cameras || []).length.toLocaleString("pt-BR")} câmeras carregadas!`, "success");
      }
    } catch (err) {
      showToast(`Erro ao carregar câmeras COR: ${err.message}`, "error");
    }
  }

  async refreshDashboard() {
    if (this.loading) return;
    this.loading = true;
    this.liveDot?.classList.add("loading");

    try {
      const d = await api.dashboard();

      this.mapCtrl.renderClima(d.clima);
      this.mapCtrl.renderAlertaRio(d.alerta_rio);
      this.mapCtrl.renderRadar(d.radar);
      const markers = this.mapCtrl.renderIncidentes(d.incidentes);
      this.mapCtrl.renderCorVigilia(d.cor);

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
        this.refreshDashboard();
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
