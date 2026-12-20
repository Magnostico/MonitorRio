/**
 * Componente reutilizável de Autocomplete de Endereços estilo Google Maps:
 * - Rua + Número + CEP + Estabelecimentos (POIs) + Bairros em tempo real
 * - Debounce + AbortController (sem race condition)
 * - Navegação completa por teclado (↑ ↓ Enter Esc)
 * - Histórico recente em localStorage
 */

import { api, esc, highlightMatch, normalizar } from "./api.js?v=9.2.1";

const RECENT_STORAGE_KEY = "monitor_rio_recent_places_v1";

function loadRecentPlaces() {
  try {
    const raw = JSON.parse(localStorage.getItem(RECENT_STORAGE_KEY) || "[]");
    return Array.isArray(raw) ? raw : [];
  } catch {
    return [];
  }
}

export function saveRecentPlace(place) {
  if (!place?.nome || place.lat == null || place.lon == null) return;
  try {
    const list = loadRecentPlaces().filter((p) => normalizar(p.nome) !== normalizar(place.nome));
    list.unshift({
      nome: place.nome,
      detalhe: place.detalhe || "Rio de Janeiro, RJ",
      tipo: place.tipo || "bairro",
      icone: place.icone || "📍",
      zoom: place.zoom || 16,
      lat: place.lat,
      lon: place.lon,
    });
    localStorage.setItem(RECENT_STORAGE_KEY, JSON.stringify(list.slice(0, 6)));
  } catch {
    /* ignore */
  }
}

export class AddressAutocomplete {
  constructor({
    inputEl,
    dropdownEl,
    wrapEl,
    clearBtnEl = null,
    getLocalBairros = () => [],
    onSelect,
    onInputCleared = null,
    limit = 7,
  }) {
    this.inputEl = inputEl;
    this.dropdownEl = dropdownEl;
    this.wrapEl = wrapEl;
    this.clearBtnEl = clearBtnEl;
    this.getLocalBairros = getLocalBairros;
    this.onSelect = onSelect;
    this.onInputCleared = onInputCleared;
    this.limit = limit;

    this.items = [];
    this.activeIdx = -1;
    this.debounceTimer = null;
    this.abortCtrl = null;
    this.isFetching = false;

    this._bindEvents();
  }

  _bindEvents() {
    // Desbloqueia readonly somente na interação real — impede Chrome Autofill / LastPass
    const unlockReadonly = () => {
      if (this.inputEl.hasAttribute("readonly")) {
        this.inputEl.removeAttribute("readonly");
      }
    };
    this.inputEl.addEventListener("pointerdown", unlockReadonly);
    this.inputEl.addEventListener("keydown", unlockReadonly);
    this.inputEl.addEventListener("focus", () => {
      unlockReadonly();
      const q = this.inputEl.value.trim();
      if (q && this.items.length) {
        this.dropdownEl.classList.add("open");
      }
    });

    this.inputEl.addEventListener("input", () => {
      this._syncClearButton();
      const raw = this.inputEl.value.trim();
      if (!raw) {
        this._cancelPending();
        this.onInputCleared?.();
        this.close();
        return;
      }
      this._onQueryChanged(raw);
    });

    this.inputEl.addEventListener("keydown", async (e) => {
      if (e.key === "ArrowDown") {
        if (!this.items.length) return;
        e.preventDefault();
        this.dropdownEl.classList.add("open");
        this.activeIdx = (this.activeIdx + 1) % this.items.length;
        this._highlightActiveRow();
      } else if (e.key === "ArrowUp") {
        if (!this.items.length) return;
        e.preventDefault();
        this.dropdownEl.classList.add("open");
        this.activeIdx = this.activeIdx <= 0 ? this.items.length - 1 : this.activeIdx - 1;
        this._highlightActiveRow();
      } else if (e.key === "Enter") {
        e.preventDefault();
        if (this.activeIdx >= 0 && this.items[this.activeIdx]) {
          this._choose(this.items[this.activeIdx]);
        } else {
          await this.searchAndSelectFirst();
        }
      } else if (e.key === "Escape") {
        this.close();
      }
    });

    this.clearBtnEl?.addEventListener("click", (e) => {
      e.preventDefault();
      this.inputEl.value = "";
      this._syncClearButton();
      this.onInputCleared?.();
      this.close();
      this.inputEl.focus();
    });

    document.addEventListener("click", (e) => {
      if (this.wrapEl && !this.wrapEl.contains(e.target)) {
        this.close();
      }
    });

    this._syncClearButton();
  }

  _syncClearButton() {
    if (!this.clearBtnEl) return;
    this.clearBtnEl.style.display = this.inputEl.value.trim() ? "flex" : "none";
  }

  _cancelPending() {
    clearTimeout(this.debounceTimer);
    if (this.abortCtrl) {
      this.abortCtrl.abort();
      this.abortCtrl = null;
    }
    this.isFetching = false;
  }

  close() {
    this.dropdownEl.classList.remove("open");
    this.activeIdx = -1;
  }

  _showRecent() {
    const recents = loadRecentPlaces();
    if (!recents.length) {
      this.close();
      return;
    }
    this.items = recents.map((r) => ({ ...r, _recent: true }));
    this.activeIdx = -1;
    this._renderDropdown("", "Buscas recentes");
  }

  _getLocalMatches(raw) {
    const q = normalizar(raw);
    const bairros = this.getLocalBairros() || [];
    return bairros
      .filter((b) => normalizar(b.nome).includes(q))
      .slice(0, 4)
      .map((b) => ({
        nome: b.nome,
        detalhe: "Rio de Janeiro, RJ",
        categoria: "Bairro",
        tipo: "bairro",
        icone: "📍",
        zoom: 14,
        lat: b.lat,
        lon: b.lon,
        origem: "local",
      }));
  }

  _onQueryChanged(raw) {
    this._cancelPending();

    // 1. Mostra correspondências locais instantâneas (0ms) enquanto consulta a API
    const localHits = this._getLocalMatches(raw);
    this.items = localHits;
    this.activeIdx = localHits.length ? 0 : -1;

    if (raw.length < 3) {
      if (localHits.length) {
        this._renderDropdown(raw, "Bairros e pontos do Rio");
      } else {
        this.dropdownEl.innerHTML = `<div class="dropdown-status">Digite pelo menos 3 letras (rua, número, CEP ou local)...</div>`;
        this.dropdownEl.classList.add("open");
      }
      return;
    }

    this.isFetching = true;
    this._renderDropdown(raw, localHits.length ? "Sugestões rápidas • buscando endereços..." : "Buscando endereços no Rio...");

    // 2. Consulta TomTom Fuzzy Search v2 (via backend) com debounce de 260ms
    this.debounceTimer = setTimeout(async () => {
      this.abortCtrl = new AbortController();
      try {
        const res = await api.search(raw, this.limit, this.abortCtrl.signal);
        this.isFetching = false;
        const remote = res.locais || [];
        if (remote.length) {
          this.items = remote;
          this.activeIdx = 0;
          this._renderDropdown(raw, "Endereços e locais no Rio");
        } else if (localHits.length) {
          this.items = localHits;
          this.activeIdx = 0;
          this._renderDropdown(raw, "Bairros do Rio");
        } else {
          this.items = [];
          this.activeIdx = -1;
          this.dropdownEl.innerHTML = `<div class="dropdown-status">Nenhum endereço encontrado para "<b>${esc(raw)}</b>" no Rio.</div>`;
          this.dropdownEl.classList.add("open");
        }
      } catch (err) {
        if (err.name === "AbortError") return;
        this.isFetching = false;
        if (localHits.length) {
          this._renderDropdown(raw, "Bairros do Rio");
        }
      }
    }, 260);
  }

  _renderDropdown(query, sectionLabel) {
    if (!this.items.length) {
      if (this.isFetching) {
        this.dropdownEl.innerHTML = `<div class="dropdown-status">🔎 ${esc(sectionLabel)}</div>`;
        this.dropdownEl.classList.add("open");
      } else {
        this.close();
      }
      return;
    }

    let html = `<div class="dropdown-section">${esc(sectionLabel)}</div>`;
    html += this.items
      .map((item, idx) => {
        const ico = item._recent ? "🕒" : item.icone || "📍";
        const activeCls = idx === this.activeIdx ? " is-active" : "";
        const titleHtml = query ? highlightMatch(item.nome, query) : esc(item.nome);
        const subHtml = esc(item.detalhe || "Rio de Janeiro, RJ");
        const badge = item.tipo === "endereco"
          ? `<span class="addr-tag exact">Nº</span>`
          : item.tipo === "poi"
            ? `<span class="addr-tag poi">Local</span>`
            : "";

        return `
          <div class="dropdown-item addr-row${activeCls}" data-ac-idx="${idx}">
            <span class="addr-ico">${ico}</span>
            <div class="addr-main">
              <div class="addr-title">${titleHtml}</div>
              <div class="addr-sub">${subHtml}</div>
            </div>
            ${badge}
          </div>`;
      })
      .join("");

    this.dropdownEl.innerHTML = html;
    this.dropdownEl.classList.add("open");

    this.dropdownEl.querySelectorAll("[data-ac-idx]").forEach((el) => {
      el.addEventListener("mousedown", (e) => {
        // mousedown evita conflito com blur antes do click
        e.preventDefault();
        const chosen = this.items[Number(el.dataset.acIdx)];
        if (chosen) this._choose(chosen);
      });
    });
  }

  _highlightActiveRow() {
    const rows = this.dropdownEl.querySelectorAll("[data-ac-idx]");
    rows.forEach((row, idx) => {
      const active = idx === this.activeIdx;
      row.classList.toggle("is-active", active);
      if (active) row.scrollIntoView({ block: "nearest" });
    });
  }

  _choose(item) {
    this._cancelPending();
    this.inputEl.value = item.nome;
    this._syncClearButton();
    this.close();
    saveRecentPlace(item);
    this.onSelect?.(item);
  }

  async searchAndSelectFirst() {
    const raw = this.inputEl.value.trim();
    if (!raw) return null;

    this._cancelPending();
    try {
      const res = await api.search(raw, this.limit);
      const hit = res.locais?.[0] || this._getLocalMatches(raw)[0] || null;
      if (hit) {
        this._choose(hit);
        return hit;
      }
    } catch {
      const fallback = this._getLocalMatches(raw)[0] || null;
      if (fallback) {
        this._choose(fallback);
        return fallback;
      }
    }
    return null;
  }
}
