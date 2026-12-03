/**
 * Explorador das 7.300+ câmeras da Prefeitura/COR, filtros e gestão de favoritas.
 */

import { esc, normalizar, showToast } from "./api.js";

const FAV_STORAGE_KEY = "monitor_rio_fav_cameras_v1";

export class CameraExplorer {
  constructor(mapCtrl, callbacks = {}) {
    this.mapCtrl = mapCtrl;
    this.callbacks = callbacks;
    this.cameras = [];
    this.meta = {};
    this.filter = "todas"; // todas | online | favoritas | fixa | movel
    this.query = "";
    this.favoriteIds = this._loadFavorites();

    this.searchInput = document.getElementById("cam-search-input");
    this.listEl = document.getElementById("cameras-list");
    this.metaBox = document.getElementById("cams-meta-box");
    this.countBadge = document.getElementById("cams-count-badge");

    this._bindEvents();
  }

  _loadFavorites() {
    try {
      const saved = JSON.parse(localStorage.getItem(FAV_STORAGE_KEY) || "[]");
      return new Set(Array.isArray(saved) ? saved : []);
    } catch {
      return new Set();
    }
  }

  _saveFavorites() {
    try {
      localStorage.setItem(FAV_STORAGE_KEY, JSON.stringify([...this.favoriteIds]));
    } catch {
      /* ignore */
    }
  }

  _bindEvents() {
    let debounce = null;
    this.searchInput?.addEventListener("input", () => {
      clearTimeout(debounce);
      debounce = setTimeout(() => {
        this.query = this.searchInput.value || "";
        this.renderList();
      }, 150);
    });

    document.querySelectorAll("#cam-filter-chips .chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        document.querySelectorAll("#cam-filter-chips .chip").forEach((c) => c.classList.remove("active"));
        chip.classList.add("active");
        this.filter = chip.dataset.filter || "todas";
        this.renderList();
      });
    });

    document.getElementById("btn-reload-cams")?.addEventListener("click", () => {
      this.callbacks.onForceReload?.();
    });
  }

  setCameras(cameras, meta = {}) {
    this.cameras = cameras || [];
    this.meta = meta || {};

    if (this.countBadge) {
      this.countBadge.textContent = this.cameras.length.toLocaleString("pt-BR");
    }

    const onlineCount = this.meta.online_verificadas || this.cameras.filter((c) => c.status === "online").length;
    if (this.metaBox) {
      this.metaBox.innerHTML =
        `<b>${this.cameras.length.toLocaleString("pt-BR")} câmeras</b> da Prefeitura/COR carregadas ` +
        `(<b>${onlineCount}</b> verificadas online recentemente). ` +
        `Todas estão disponíveis no mapa — dê zoom ou pesquise pelo nome da rua ou código.`;
    }

    this.mapCtrl.renderCameras(this.cameras, this.favoriteIds);
    this.renderList();
  }

  toggleFavorite(camId) {
    if (this.favoriteIds.has(camId)) {
      this.favoriteIds.delete(camId);
      showToast(`Câmera #${camId} removida das favoritas.`, "info");
    } else {
      this.favoriteIds.add(camId);
      showToast(`Câmera #${camId} salva nas favoritas ⭐`, "success");
    }
    this._saveFavorites();
    this.mapCtrl.refreshCameraMarkerStyle(camId, this.favoriteIds);
    this.renderList();
  }

  searchQuick(term, limit = 5) {
    const q = normalizar(term);
    const digits = (term || "").replace(/\D+/g, "");
    if (!q && !digits) return [];

    const out = [];
    for (const c of this.cameras) {
      const hitName = q && normalizar(c.nome).includes(q);
      const hitId = digits && (c.id.includes(digits) || (c.camera_id && c.camera_id.includes(digits)));
      if (hitName || hitId) {
        out.push(c);
        if (out.length >= limit) break;
      }
    }
    return out;
  }

  renderList() {
    if (!this.listEl) return;
    if (!this.cameras.length) {
      this.listEl.innerHTML = `<div class="empty-state">Nenhuma câmera carregada ainda.</div>`;
      return;
    }

    const q = normalizar(this.query);
    const digits = (this.query || "").replace(/\D+/g, "");

    const filtered = [];
    for (const c of this.cameras) {
      if (this.filter === "online" && c.status !== "online") continue;
      if (this.filter === "favoritas" && !this.favoriteIds.has(c.id)) continue;
      if (this.filter === "fixa" && c.tipo !== "fixa") continue;
      if (this.filter === "movel" && c.tipo !== "movel") continue;

      if (q || digits) {
        const hitName = q && normalizar(c.nome).includes(q);
        const hitId = digits && (c.id.includes(digits) || (c.camera_id && c.camera_id.includes(digits)));
        if (!hitName && !hitId) continue;
      }
      filtered.push(c);
    }

    // Ordena favoritas e online primeiro
    filtered.sort((a, b) => {
      const fa = this.favoriteIds.has(a.id) ? 0 : 1;
      const fb = this.favoriteIds.has(b.id) ? 0 : 1;
      if (fa !== fb) return fa - fb;
      const oa = a.status === "online" ? 0 : 1;
      const ob = b.status === "online" ? 0 : 1;
      if (oa !== ob) return oa - ob;
      return a.id.localeCompare(b.id);
    });

    if (!filtered.length) {
      const msg =
        this.filter === "favoritas"
          ? "Você ainda não favoritou nenhuma câmera. Clique em ☆ em qualquer câmera para salvá-la aqui."
          : "Nenhuma câmera corresponde ao filtro atual.";
      this.listEl.innerHTML = `<div class="empty-state">${msg}</div>`;
      return;
    }

    const maxShow = 100;
    const slice = filtered.slice(0, maxShow);
    const headerNote =
      filtered.length > maxShow
        ? `<div style="font-size:11px; color:var(--text-muted); margin-bottom:4px;">Mostrando ${maxShow} de ${filtered.length.toLocaleString("pt-BR")} câmeras — refine na busca acima.</div>`
        : `<div style="font-size:11px; color:var(--text-muted); margin-bottom:4px;">${filtered.length.toLocaleString("pt-BR")} câmera(s) encontrada(s)</div>`;

    this.listEl.innerHTML =
      headerNote +
      slice
        .map((c) => {
          const isFav = this.favoriteIds.has(c.id);
          const statusTxt =
            c.status === "online" ? "● Online" : c.status === "offline" ? "● Rechecar" : "● COR";
          const borderColor = isFav ? "#facc15" : c.status === "online" ? "#22c55e" : "#38bdf8";
          return `
            <div class="item-card" style="border-left-color:${borderColor};" data-cam-id="${esc(c.id)}">
              <div class="item-card-meta">
                <span style="color:#93c5fd;">🎥 #${esc(c.id)}</span>
                <span class="cam-status ${esc(c.status)}">${statusTxt}</span>
              </div>
              <div class="item-card-title">${esc(c.nome)}</div>
              <div class="item-actions">
                <button class="btn btn-sm" data-cam-fly="${esc(c.id)}">📍 Mapa</button>
                <a class="btn btn-sm btn-cam-on" href="${esc(c.url)}" target="_blank" rel="noopener" onclick="event.stopPropagation()">▶ Ao vivo ↗</a>
                <button class="btn btn-sm" data-cam-fav="${esc(c.id)}" title="Favoritar">${isFav ? "⭐" : "☆"}</button>
              </div>
            </div>`;
        })
        .join("");

    this.listEl.querySelectorAll("[data-cam-id]").forEach((card) => {
      card.addEventListener("click", () => {
        this.callbacks.onOpenMapTab?.();
        this.mapCtrl.focusCamera(card.dataset.camId);
      });
    });

    this.listEl.querySelectorAll("[data-cam-fly]").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        this.callbacks.onOpenMapTab?.();
        this.mapCtrl.focusCamera(btn.dataset.camFly);
      });
    });

    this.listEl.querySelectorAll("[data-cam-fav]").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        this.toggleFavorite(btn.dataset.camFav);
      });
    });
  }
}
