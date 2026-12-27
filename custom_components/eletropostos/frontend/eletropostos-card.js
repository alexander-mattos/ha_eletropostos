import {
  filterAndSortStations,
  formatConnectorLabel,
  formatDistance,
  formatPower,
  formatRelativeTime,
  resolveCardBodyState,
  resolveLocale,
  shouldRerenderEditor,
  t,
  toggleFilter,
} from "./eletropostos-card-core.js?v=1.0.2";

const CARD_VERSION = "1.0.2";
const LEAFLET_JS_URL = `/eletropostos_assets/vendor/leaflet.js?v=${CARD_VERSION}`;
const LEAFLET_CSS_URL = `/eletropostos_assets/vendor/leaflet.css?v=${CARD_VERSION}`;

const QUICK_FILTERS = [
  "all",
  "fast_dc",
  "ccs2",
  "type2",
  "chademo",
  "gbt",
  "operational",
  "free",
];

let leafletLoadPromise = null;

function ensureLeafletLoaded() {
  if (window.L) {
    return Promise.resolve(window.L);
  }
  if (!leafletLoadPromise) {
    leafletLoadPromise = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = LEAFLET_JS_URL;
      script.async = true;
      script.onload = () => {
        if (window.L) {
          resolve(window.L);
        } else {
          leafletLoadPromise = null;
          reject(new Error("Leaflet global L unavailable after script load"));
        }
      };
      script.onerror = () => {
        leafletLoadPromise = null;
        reject(new Error("Failed to load local Leaflet bundle"));
      };
      document.head.appendChild(script);
    });
  }
  return leafletLoadPromise;
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function safeExternalUrl(url) {
  if (typeof url !== "string") {
    return "#";
  }
  if (url.startsWith("https://") || url.startsWith("http://")) {
    return url;
  }
  return "#";
}

class EletropostosCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
    this._hass = null;
    this._data = null;
    this._loading = false;
    this._refreshing = false;
    this._error = null;
    this._activeFilters = new Set();
    this._sortBy = "distance";
    this._viewMode = "list";
    this._expanded = false;
    this._lastEntitySignature = null;
    this._shellBuilt = false;
    this._leafletCssPromise = null;
    this._map = null;
    this._mapLayerGroup = null;
    this._mapFittedRefKey = null;
    this._mapInitInProgress = false;
    this._fetchSeq = 0;
  }

  static getConfigElement() {
    return document.createElement("eletropostos-card-editor");
  }

  static getStubConfig(hass) {
    let entity = "";
    if (hass && hass.states) {
      const match = Object.keys(hass.states).find(
        (eid) =>
          eid.startsWith("sensor.") &&
          hass.states[eid]?.attributes?.entry_id &&
          Array.isArray(hass.states[eid]?.attributes?.top_3)
      );
      if (match) {
        entity = match;
      }
    }
    return {
      entity,
      title: "",
      initial_limit: 5,
      default_view: "list",
    };
  }

  setConfig(config) {
    this._config = {
      entity: config?.entity || "",
      entry_id: config?.entry_id || "",
      title: config?.title || "",
      initial_limit: Math.max(1, Number(config?.initial_limit) || 5),
      default_view: config?.default_view === "map" ? "map" : "list",
    };
    this._viewMode = this._config.default_view;
    this._lastEntitySignature = null;
    if (this._hass) {
      this._fetchStations();
    } else {
      this._render();
    }
  }

  set hass(hass) {
    const prevLang = this._hass?.language;
    this._hass = hass;
    const sig = this._computeEntitySignature(hass);
    if (sig !== this._lastEntitySignature) {
      this._lastEntitySignature = sig;
      this._fetchStations();
    } else if (prevLang !== hass?.language) {
      this._render();
    }
  }

  disconnectedCallback() {
    this._destroyMap();
  }

  getCardSize() {
    return this._viewMode === "map" ? 7 : 6;
  }

  _locale() {
    return resolveLocale(this._hass?.language);
  }

  _computeEntitySignature(hass) {
    if (!hass || !hass.states) {
      return null;
    }
    const entityId = this._config.entity;
    if (entityId && hass.states[entityId]) {
      const st = hass.states[entityId];
      return `${entityId}|${st.state}|${st.attributes?.last_updated || ""}|${st.attributes?.is_stale}`;
    }
    const matching = Object.keys(hass.states)
      .filter(
        (eid) =>
          eid.startsWith("sensor.") &&
          hass.states[eid]?.attributes?.entry_id &&
          Array.isArray(hass.states[eid]?.attributes?.top_3)
      )
      .sort()
      .map((eid) => {
        const st = hass.states[eid];
        return `${eid}:${st.state}:${st.attributes?.last_updated || ""}:${st.attributes?.is_stale}`;
      })
      .join(";");
    return matching || "default";
  }

  async _fetchStations() {
    if (!this._hass || typeof this._hass.callWS !== "function") {
      return;
    }
    const seq = ++this._fetchSeq;
    this._loading = !this._data;
    this._error = null;
    this._render();

    const msg = { type: "eletropostos/get_stations" };
    if (this._config.entry_id) {
      msg.entry_id = this._config.entry_id;
    } else if (this._config.entity) {
      msg.entity_id = this._config.entity;
    }

    try {
      const result = await this._hass.callWS(msg);
      if (seq !== this._fetchSeq) {
        return;
      }
      this._data = result;
      this._error = null;
    } catch (err) {
      if (seq !== this._fetchSeq) {
        return;
      }
      this._error = err?.message || t(this._locale(), "error_loading");
    } finally {
      if (seq === this._fetchSeq) {
        this._loading = false;
        this._render();
      }
    }
  }

  async _handleManualRefresh() {
    if (!this._hass || this._refreshing) {
      return;
    }
    this._refreshing = true;
    this._render();
    try {
      const serviceData = {};
      const entryId = this._data?.entry_id || this._config.entry_id;
      if (entryId) {
        serviceData.entry_id = entryId;
      }
      await this._hass.callService("eletropostos", "refresh", serviceData);
      await this._fetchStations();
    } catch (err) {
      this._error = err?.message || t(this._locale(), "error_loading");
    } finally {
      this._refreshing = false;
      this._render();
    }
  }

  _ensureLeafletCss() {
    if (this._leafletCssPromise) {
      return this._leafletCssPromise;
    }
    this._leafletCssPromise = new Promise((resolve) => {
      const existing = this.shadowRoot.getElementById("ep-leaflet-css");
      if (existing) {
        resolve();
        return;
      }
      const link = document.createElement("link");
      link.id = "ep-leaflet-css";
      link.rel = "stylesheet";
      link.href = LEAFLET_CSS_URL;
      link.onload = () => resolve();
      link.onerror = () => resolve();
      this.shadowRoot.prepend(link);
    });
    return this._leafletCssPromise;
  }

  _destroyMap() {
    if (this._map) {
      try {
        this._map.remove();
      } catch (_err) {
        // Ignore cleanup errors when DOM already detached
      }
      this._map = null;
      this._mapLayerGroup = null;
      this._mapFittedRefKey = null;
    }
  }

  _ensureShell() {
    if (this._shellBuilt) {
      return;
    }
    this.shadowRoot.innerHTML = `
      <style>
        :host {
          display: block;
          font-family: var(--paper-font-body1_-_font-family, Roboto, sans-serif);
        }
        ha-card {
          background: var(--ha-card-background, var(--card-background-color, #fff));
          color: var(--primary-text-color, #212121);
          border-radius: var(--ha-card-border-radius, 12px);
          overflow: hidden;
        }
        .ep-wrap { padding: 14px 16px 16px; }
        .ep-header {
          display: flex;
          align-items: flex-start;
          justify-content: space-between;
          gap: 10px;
          margin-bottom: 10px;
        }
        .ep-title { font-size: 1.15rem; font-weight: 600; line-height: 1.3; }
        .ep-subtitle {
          font-size: 0.82rem;
          color: var(--secondary-text-color, #666);
          margin-top: 2px;
        }
        .ep-header-actions { display: flex; gap: 6px; flex-shrink: 0; }
        .ep-btn {
          border: 1px solid var(--divider-color, rgba(127,127,127,0.3));
          background: transparent;
          color: var(--primary-text-color, inherit);
          border-radius: 8px;
          padding: 5px 10px;
          font-size: 0.8rem;
          font-weight: 500;
          cursor: pointer;
        }
        .ep-btn:hover { background: rgba(127, 127, 127, 0.12); }
        .ep-btn:disabled { opacity: 0.55; cursor: default; }
        .ep-banner {
          font-size: 0.8rem;
          padding: 7px 10px;
          border-radius: 8px;
          margin-bottom: 8px;
        }
        .ep-banner-info { background: rgba(3, 169, 244, 0.12); color: var(--primary-text-color); }
        .ep-banner-warn { background: rgba(255, 152, 0, 0.16); color: var(--primary-text-color); }
        .ep-banner-err { background: rgba(244, 67, 54, 0.16); color: var(--primary-text-color); }
        .ep-toolbar {
          display: flex;
          flex-wrap: wrap;
          align-items: center;
          justify-content: space-between;
          gap: 8px;
          margin-bottom: 12px;
        }
        .ep-chips { display: flex; flex-wrap: wrap; gap: 6px; }
        .ep-chip {
          border: 1px solid var(--divider-color, rgba(127,127,127,0.35));
          background: transparent;
          color: var(--primary-text-color, inherit);
          border-radius: 999px;
          padding: 4px 10px;
          font-size: 0.78rem;
          cursor: pointer;
          transition: background 0.15s ease, border-color 0.15s ease;
        }
        .ep-chip.active {
          background: var(--primary-color, #03a9f4);
          border-color: var(--primary-color, #03a9f4);
          color: #fff;
          font-weight: 600;
        }
        .ep-sort {
          display: flex;
          align-items: center;
          gap: 6px;
          font-size: 0.78rem;
          color: var(--secondary-text-color, #666);
        }
        .ep-sort select {
          background: var(--card-background-color, transparent);
          color: var(--primary-text-color, inherit);
          border: 1px solid var(--divider-color, rgba(127,127,127,0.35));
          border-radius: 6px;
          padding: 3px 6px;
          font-size: 0.78rem;
        }
        .ep-list { display: flex; flex-direction: column; gap: 10px; }
        .ep-station {
          border: 1px solid var(--divider-color, rgba(127,127,127,0.22));
          border-radius: 10px;
          padding: 10px 12px;
          background: rgba(127, 127, 127, 0.04);
        }
        .ep-station-top {
          display: flex;
          justify-content: space-between;
          align-items: baseline;
          gap: 8px;
        }
        .ep-station-title-row { display: flex; align-items: center; gap: 7px; min-width: 0; }
        .ep-dot { width: 9px; height: 9px; border-radius: 50%; flex-shrink: 0; }
        .ep-dot-ok { background: #2e7d32; }
        .ep-dot-off { background: #c62828; }
        .ep-dot-unk { background: #9e9e9e; }
        .ep-station-title { font-weight: 600; font-size: 0.94rem; }
        .ep-distance {
          font-weight: 700;
          font-size: 0.92rem;
          color: var(--primary-color, #03a9f4);
          white-space: nowrap;
        }
        .ep-station-sub {
          font-size: 0.8rem;
          color: var(--secondary-text-color, #666);
          margin: 3px 0 7px 16px;
        }
        .ep-station-meta {
          display: flex;
          flex-wrap: wrap;
          align-items: center;
          justify-content: space-between;
          gap: 6px;
          margin-left: 16px;
          margin-bottom: 8px;
        }
        .ep-pills { display: flex; flex-wrap: wrap; gap: 5px; }
        .ep-badge, .ep-pill { font-size: 0.74rem; padding: 2px 7px; border-radius: 6px; }
        .ep-badge-dc { background: rgba(46, 125, 50, 0.16); color: #2e7d32; font-weight: 600; }
        .ep-badge-ac { background: rgba(25, 118, 210, 0.14); color: #1976d2; font-weight: 600; }
        .ep-pill { background: rgba(127, 127, 127, 0.14); color: var(--primary-text-color, inherit); }
        .ep-cost, .ep-status-text { font-size: 0.76rem; color: var(--secondary-text-color, #666); }
        .ep-cost-free { color: #2e7d32; font-weight: 600; }
        .ep-station-actions { display: flex; gap: 8px; margin-left: 16px; }
        .ep-route-btn {
          text-decoration: none;
          font-size: 0.78rem;
          font-weight: 500;
          padding: 4px 10px;
          border-radius: 7px;
          border: 1px solid var(--divider-color, rgba(127,127,127,0.32));
          color: var(--primary-text-color, inherit);
        }
        .ep-route-btn:hover { background: rgba(127, 127, 127, 0.12); }
        .ep-more-btn {
          width: 100%;
          margin-top: 10px;
          padding: 8px;
          border-radius: 8px;
          border: 1px dashed var(--divider-color, rgba(127,127,127,0.35));
          background: transparent;
          color: var(--primary-color, #03a9f4);
          font-weight: 600;
          cursor: pointer;
        }
        .ep-empty {
          text-align: center;
          padding: 20px 10px;
          color: var(--secondary-text-color, #666);
          font-size: 0.9rem;
        }
        .ep-link-btn {
          margin-top: 8px;
          border: none;
          background: transparent;
          color: var(--primary-color, #03a9f4);
          font-weight: 600;
          cursor: pointer;
          text-decoration: underline;
        }
        .ep-map {
          width: 100%;
          height: 360px;
          border-radius: 10px;
          overflow: hidden;
          border: 1px solid var(--divider-color, rgba(127,127,127,0.25));
        }
        .ep-hidden { display: none !important; }
        .ep-pin {
          width: 14px;
          height: 14px;
          border-radius: 50%;
          border: 2px solid #fff;
          box-shadow: 0 1px 4px rgba(0, 0, 0, 0.4);
        }
        .ep-pin-ref { background: #1976d2; width: 16px; height: 16px; }
        .ep-pin-dc { background: #2e7d32; }
        .ep-pin-ac { background: #f57c00; }
        .ep-pin-off { background: #757575; }
        .ep-popup { font-size: 0.82rem; color: #212121; }
        .ep-popup-title { font-weight: 700; margin-bottom: 2px; }
        .ep-popup-sub { color: #555; margin-bottom: 4px; }
        .ep-popup-conn { margin-bottom: 6px; }
        .ep-popup-actions { display: flex; gap: 10px; }
        .ep-popup-actions a { color: #1976d2; font-weight: 600; text-decoration: none; }
      </style>
      <ha-card>
        <div class="ep-wrap">
          <div class="ep-header">
            <div>
              <div class="ep-title" id="ep-title"></div>
              <div class="ep-subtitle" id="ep-subtitle"></div>
            </div>
            <div class="ep-header-actions">
              <button type="button" class="ep-btn" id="ep-toggle-view"></button>
              <button type="button" class="ep-btn" id="ep-refresh"></button>
            </div>
          </div>
          <div id="ep-banners"></div>
          <div class="ep-toolbar" id="ep-toolbar">
            <div class="ep-chips" id="ep-chips"></div>
            <label class="ep-sort">
              <span id="ep-sort-label"></span>
              <select id="ep-sort-select">
                <option value="distance" id="ep-opt-distance"></option>
                <option value="power" id="ep-opt-power"></option>
              </select>
            </label>
          </div>
          <div id="ep-content"></div>
          <div id="ep-map" class="ep-map ep-hidden"></div>
        </div>
      </ha-card>
    `;

    const root = this.shadowRoot;
    root.getElementById("ep-toggle-view").addEventListener("click", () => {
      this._viewMode = this._viewMode === "map" ? "list" : "map";
      this._render();
    });
    root.getElementById("ep-refresh").addEventListener("click", () => {
      this._handleManualRefresh();
    });
    root.getElementById("ep-sort-select").addEventListener("change", (ev) => {
      this._sortBy = ev.target.value === "power" ? "power" : "distance";
      this._render();
    });
    root.getElementById("ep-chips").addEventListener("click", (ev) => {
      const btn = ev.target.closest(".ep-chip");
      if (!btn) {
        return;
      }
      this._activeFilters = toggleFilter(this._activeFilters, btn.dataset.filter);
      this._expanded = false;
      this._render();
    });
    root.getElementById("ep-content").addEventListener("click", (ev) => {
      if (ev.target.closest("#ep-clear-filters")) {
        this._activeFilters = new Set();
        this._render();
      } else if (ev.target.closest("#ep-toggle-more")) {
        this._expanded = !this._expanded;
        this._render();
      }
    });

    this._shellBuilt = true;
  }

  async _fetchMapTilesToken() {
    if (!this._hass || typeof this._hass.callWS !== "function") {
      return null;
    }
    try {
      const res = await this._hass.callWS({ type: "map_tiles/access_token" });
      return typeof res?.token === "string" && res.token ? res.token : null;
    } catch (_err) {
      return null;
    }
  }

  async _createTileLayer(L) {
    const attribution =
      '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>';
    const token = await this._fetchMapTilesToken();
    if (token) {
      const layer = L.tileLayer("/api/map_tiles/raster/{z}/{x}/{y}.png?token={token}", {
        maxZoom: 20,
        maxNativeZoom: 19,
        token,
        attribution,
      });
      let lastRecovery = 0;
      layer.on("tileerror", async () => {
        const now = Date.now();
        if (now - lastRecovery < 30000) {
          return;
        }
        lastRecovery = now;
        const freshToken = await this._fetchMapTilesToken();
        if (freshToken && freshToken !== layer.options.token) {
          layer.options.token = freshToken;
          layer.redraw();
        }
      });
      return layer;
    }
    return L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      referrerPolicy: "origin",
      attribution,
    });
  }

  async _syncMap(filteredStations) {
    const mapContainer = this.shadowRoot.getElementById("ep-map");
    if (!mapContainer) {
      return;
    }
    const locale = this._locale();
    if (!this._map) {
      if (this._mapInitInProgress) {
        return;
      }
      this._mapInitInProgress = true;
      try {
        const [L] = await Promise.all([ensureLeafletLoaded(), this._ensureLeafletCss()]);
        if (this._viewMode !== "map" || !this.isConnected) {
          return;
        }
        const meta = this._data?.meta || {};
        const refLat = typeof meta.reference_lat === "number" ? meta.reference_lat : -23.5505;
        const refLon = typeof meta.reference_lon === "number" ? meta.reference_lon : -46.6333;

        const tileLayer = await this._createTileLayer(L);
        if (this._viewMode !== "map" || !this.isConnected) {
          return;
        }

        this._map = L.map(mapContainer, { zoomControl: true, scrollWheelZoom: true }).setView(
          [refLat, refLon],
          13
        );
        tileLayer.addTo(this._map);
        this._mapLayerGroup = L.layerGroup().addTo(this._map);
      } catch (_err) {
        mapContainer.innerHTML = `<div class="ep-empty">${escapeHtml(
          t(locale, "map_unavailable")
        )}</div>`;
        return;
      } finally {
        this._mapInitInProgress = false;
      }
    }

    this._updateMapMarkers(filteredStations, locale);
  }

  _updateMapMarkers(filteredStations, locale) {
    if (!this._map || !this._mapLayerGroup || !window.L) {
      return;
    }
    const L = window.L;
    this._mapLayerGroup.clearLayers();

    const meta = this._data?.meta || {};
    const bounds = [];

    if (typeof meta.reference_lat === "number" && typeof meta.reference_lon === "number") {
      const refIcon = L.divIcon({
        className: "ep-pin-wrapper",
        html: '<div class="ep-pin ep-pin-ref"></div>',
        iconSize: [18, 18],
        iconAnchor: [9, 9],
      });
      L.marker([meta.reference_lat, meta.reference_lon], { icon: refIcon })
        .bindPopup(
          `<strong>${escapeHtml(meta.source_label || t(locale, "your_location"))}</strong>`
        )
        .addTo(this._mapLayerGroup);
      bounds.push([meta.reference_lat, meta.reference_lon]);
    }

    for (const st of filteredStations) {
      if (typeof st.latitude !== "number" || typeof st.longitude !== "number") {
        continue;
      }
      const pinClass =
        st.is_operational === false
          ? "ep-pin-off"
          : st.is_fast_dc
          ? "ep-pin-dc"
          : "ep-pin-ac";
      const icon = L.divIcon({
        className: "ep-pin-wrapper",
        html: `<div class="ep-pin ${pinClass}"></div>`,
        iconSize: [16, 16],
        iconAnchor: [8, 8],
      });
      const connectorsHtml = (st.connectors || [])
        .map((c) => escapeHtml(formatConnectorLabel(c, locale)))
        .join("<br>");

      const popupHtml = `
        <div class="ep-popup">
          <div class="ep-popup-title">${escapeHtml(st.title)}</div>
          <div class="ep-popup-sub">${escapeHtml(formatDistance(st.distance_km, locale))}${
        st.operator ? ` · ${escapeHtml(st.operator)}` : ""
      }</div>
          ${connectorsHtml ? `<div class="ep-popup-conn">${connectorsHtml}</div>` : ""}
          <div class="ep-popup-actions">
            <a href="${escapeHtml(safeExternalUrl(st.google_maps_url))}" target="_blank" rel="noopener noreferrer">${escapeHtml(
        t(locale, "google_maps")
      )}</a>
            <a href="${escapeHtml(safeExternalUrl(st.waze_url))}" target="_blank" rel="noopener noreferrer">${escapeHtml(
        t(locale, "waze")
      )}</a>
          </div>
        </div>
      `;
      L.marker([st.latitude, st.longitude], { icon })
        .bindPopup(popupHtml)
        .addTo(this._mapLayerGroup);
      bounds.push([st.latitude, st.longitude]);
    }

    const refKey = `${meta.reference_lat}|${meta.reference_lon}`;
    if (this._mapFittedRefKey !== refKey && bounds.length > 1) {
      this._map.fitBounds(bounds, { padding: [28, 28], maxZoom: 15 });
      this._mapFittedRefKey = refKey;
    }
    this._map.invalidateSize();
  }

  _renderStationItem(station, locale) {
    const statusDotClass =
      station.is_operational === true
        ? "ep-dot-ok"
        : station.is_operational === false
        ? "ep-dot-off"
        : "ep-dot-unk";
    const statusText = t(locale, station.status_code || "unknown");

    const subtitleParts = [];
    if (station.operator) {
      subtitleParts.push(station.operator);
    }
    if (station.address) {
      subtitleParts.push(station.address);
    }

    const powerBadge =
      typeof station.max_power_kw === "number"
        ? `<span class="ep-badge ${station.is_fast_dc ? "ep-badge-dc" : "ep-badge-ac"}">⚡ ${escapeHtml(
            formatPower(station.max_power_kw, locale)
          )} ${station.is_fast_dc ? "DC" : "AC"}</span>`
        : station.is_fast_dc
        ? `<span class="ep-badge ep-badge-dc">⚡ DC</span>`
        : "";

    const connectorPills = (station.connectors || [])
      .map(
        (conn) =>
          `<span class="ep-pill">${escapeHtml(formatConnectorLabel(conn, locale))}</span>`
      )
      .join("");

    const costOrStatus = station.usage_cost
      ? `<span class="ep-cost">${escapeHtml(station.usage_cost)}</span>`
      : station.is_free
      ? `<span class="ep-cost ep-cost-free">${escapeHtml(t(locale, "free"))}</span>`
      : `<span class="ep-status-text">${escapeHtml(statusText)}</span>`;

    return `
      <div class="ep-station">
        <div class="ep-station-top">
          <div class="ep-station-title-row">
            <span class="ep-dot ${statusDotClass}" title="${escapeHtml(statusText)}"></span>
            <span class="ep-station-title">${escapeHtml(station.title)}</span>
          </div>
          <span class="ep-distance">${escapeHtml(formatDistance(station.distance_km, locale))}</span>
        </div>
        ${
          subtitleParts.length > 0
            ? `<div class="ep-station-sub">${escapeHtml(subtitleParts.join(" · "))}</div>`
            : ""
        }
        <div class="ep-station-meta">
          <div class="ep-pills">${powerBadge}${connectorPills}</div>
          ${costOrStatus}
        </div>
        <div class="ep-station-actions">
          <a class="ep-route-btn" href="${escapeHtml(
            safeExternalUrl(station.google_maps_url)
          )}" target="_blank" rel="noopener noreferrer">🗺 ${escapeHtml(
      t(locale, "google_maps")
    )}</a>
          <a class="ep-route-btn" href="${escapeHtml(
            safeExternalUrl(station.waze_url)
          )}" target="_blank" rel="noopener noreferrer">🚗 ${escapeHtml(t(locale, "waze"))}</a>
        </div>
      </div>
    `;
  }

  _render() {
    this._ensureShell();
    const root = this.shadowRoot;
    const locale = this._locale();
    const meta = this._data?.meta || {};
    const allStations = this._data?.stations || [];
    const filteredStations = filterAndSortStations(
      allStations,
      this._activeFilters,
      this._sortBy
    );

    const title = this._config.title || this._data?.title || t(locale, "default_title");
    const countLabel =
      filteredStations.length === 1
        ? t(locale, "found_one")
        : t(locale, "found_many", { count: filteredStations.length });
    const subtitleParts = [];
    if (meta.source_label) {
      subtitleParts.push(`📍 ${meta.source_label}`);
    }
    if (typeof meta.radius_km === "number") {
      subtitleParts.push(t(locale, "radius", { radius: meta.radius_km }));
    }
    if (this._data) {
      subtitleParts.push(countLabel);
    }
    const relTime = formatRelativeTime(meta.last_updated, locale);
    if (relTime) {
      subtitleParts.push(relTime);
    }

    root.getElementById("ep-title").textContent = `⚡ ${title}`;
    root.getElementById("ep-subtitle").textContent = subtitleParts.join(" · ");
    root.getElementById("ep-toggle-view").textContent =
      this._viewMode === "map" ? t(locale, "list_view") : t(locale, "map_view");

    const refreshBtn = root.getElementById("ep-refresh");
    refreshBtn.disabled = this._refreshing;
    refreshBtn.textContent = `${this._refreshing ? "⏳" : "↻"} ${
      this._refreshing ? t(locale, "refreshing") : t(locale, "refresh")
    }`;

    const banners = [];
    if (meta.using_fallback) {
      banners.push(
        `<div class="ep-banner ep-banner-info">ℹ ${escapeHtml(
          t(locale, "fallback_warning")
        )}</div>`
      );
    }
    if (meta.is_stale) {
      banners.push(
        `<div class="ep-banner ep-banner-warn">⚠ ${escapeHtml(
          t(locale, "stale_warning")
        )}</div>`
      );
    }
    if (this._error) {
      banners.push(`<div class="ep-banner ep-banner-err">⚠ ${escapeHtml(this._error)}</div>`);
    }
    root.getElementById("ep-banners").innerHTML = banners.join("");

    root.getElementById("ep-chips").innerHTML = QUICK_FILTERS.map((fid) => {
      const isActive =
        fid === "all" ? this._activeFilters.size === 0 : this._activeFilters.has(fid);
      const prefix = fid === "fast_dc" ? "⚡ " : fid === "operational" ? "✓ " : "";
      return `<button type="button" class="ep-chip ${
        isActive ? "active" : ""
      }" data-filter="${fid}">${prefix}${escapeHtml(t(locale, fid))}</button>`;
    }).join("");

    root.getElementById("ep-sort-label").textContent = t(locale, "sort_label");
    root.getElementById("ep-opt-distance").textContent = t(locale, "sort_distance");
    root.getElementById("ep-opt-power").textContent = t(locale, "sort_power");
    root.getElementById("ep-sort-select").value = this._sortBy;

    const bodyState = resolveCardBodyState({
      loading: this._loading,
      error: this._error,
      hasData: Boolean(this._data),
      allStationsCount: allStations.length,
      filteredStationsCount: filteredStations.length,
      viewMode: this._viewMode,
    });

    const contentEl = root.getElementById("ep-content");
    const mapEl = root.getElementById("ep-map");
    const toolbarEl = root.getElementById("ep-toolbar");
    toolbarEl.classList.toggle("ep-hidden", bodyState === "error");

    if (bodyState === "map") {
      contentEl.innerHTML = "";
      contentEl.classList.add("ep-hidden");
      mapEl.classList.remove("ep-hidden");
      this._syncMap(filteredStations);
      return;
    }

    mapEl.classList.add("ep-hidden");
    contentEl.classList.remove("ep-hidden");

    if (bodyState === "loading") {
      contentEl.innerHTML = `<div class="ep-empty">${escapeHtml(t(locale, "loading"))}</div>`;
    } else if (bodyState === "error") {
      contentEl.innerHTML = "";
    } else if (bodyState === "empty_no_stations") {
      contentEl.innerHTML = `<div class="ep-empty">${escapeHtml(
        t(locale, "empty_no_stations")
      )}</div>`;
    } else if (bodyState === "empty_filtered") {
      contentEl.innerHTML = `
        <div class="ep-empty">
          <div>${escapeHtml(t(locale, "empty_filtered"))}</div>
          <button type="button" class="ep-link-btn" id="ep-clear-filters">${escapeHtml(
            t(locale, "clear_filters")
          )}</button>
        </div>
      `;
    } else {
      const limit = this._expanded ? filteredStations.length : this._config.initial_limit;
      const visible = filteredStations.slice(0, limit);
      const remaining = filteredStations.length - visible.length;
      const listHtml = visible.map((s) => this._renderStationItem(s, locale)).join("");
      const moreBtn =
        remaining > 0
          ? `<button type="button" class="ep-more-btn" id="ep-toggle-more">${escapeHtml(
              t(locale, "show_more", { count: remaining })
            )}</button>`
          : this._expanded && filteredStations.length > this._config.initial_limit
          ? `<button type="button" class="ep-more-btn" id="ep-toggle-more">${escapeHtml(
              t(locale, "show_less")
            )}</button>`
          : "";
      contentEl.innerHTML = `<div class="ep-list">${listHtml}</div>${moreBtn}`;
    }
  }
}

class EletropostosCardEditor extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
    this._hass = null;
    this._lastEditorSnapshot = null;
  }

  setConfig(config) {
    this._config = { ...config };
    this._lastEditorSnapshot = null;
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    const nextSnapshot = this._buildSnapshot(hass);
    if (shouldRerenderEditor(this._lastEditorSnapshot, nextSnapshot)) {
      this._lastEditorSnapshot = nextSnapshot;
      this._render();
    }
  }

  _buildSnapshot(hass) {
    const locale = resolveLocale(hass?.language);
    const entities = Object.keys(hass?.states || {})
      .filter(
        (eid) =>
          eid.startsWith("sensor.") &&
          hass.states[eid]?.attributes?.entry_id &&
          Array.isArray(hass.states[eid]?.attributes?.top_3)
      )
      .sort();
    return { locale, entities };
  }

  _emitChange(patch) {
    this._config = { ...this._config, ...patch };
    this.dispatchEvent(
      new CustomEvent("config-changed", {
        detail: { config: this._config },
        bubbles: true,
        composed: true,
      })
    );
  }

  _render() {
    const snapshot = this._lastEditorSnapshot || this._buildSnapshot(this._hass);
    const { locale, entities } = snapshot;

    const entityOptions = [
      `<option value="">-- Auto --</option>`,
      ...entities.map(
        (eid) =>
          `<option value="${escapeHtml(eid)}" ${
            this._config.entity === eid ? "selected" : ""
          }>${escapeHtml(eid)}</option>`
      ),
    ].join("");

    this.shadowRoot.innerHTML = `
      <style>
        .editor { display: flex; flex-direction: column; gap: 12px; padding: 8px 0; }
        label { display: flex; flex-direction: column; gap: 4px; font-size: 0.85rem; }
        input, select {
          padding: 6px 8px;
          border-radius: 6px;
          border: 1px solid var(--divider-color, #ccc);
          background: var(--card-background-color, transparent);
          color: var(--primary-text-color, inherit);
        }
      </style>
      <div class="editor">
        <label>
          ${escapeHtml(t(locale, "editor_entity"))}
          <select id="ed-entity">${entityOptions}</select>
        </label>
        <label>
          ${escapeHtml(t(locale, "editor_title"))}
          <input id="ed-title" type="text" value="${escapeHtml(this._config.title || "")}">
        </label>
        <label>
          ${escapeHtml(t(locale, "editor_initial_limit"))}
          <input id="ed-limit" type="number" min="1" max="50" value="${escapeHtml(
            this._config.initial_limit || 5
          )}">
        </label>
        <label>
          ${escapeHtml(t(locale, "editor_default_view"))}
          <select id="ed-view">
            <option value="list" ${
              this._config.default_view !== "map" ? "selected" : ""
            }>${escapeHtml(t(locale, "list_view"))}</option>
            <option value="map" ${
              this._config.default_view === "map" ? "selected" : ""
            }>${escapeHtml(t(locale, "map_view"))}</option>
          </select>
        </label>
      </div>
    `;

    this.shadowRoot.getElementById("ed-entity")?.addEventListener("change", (e) => {
      this._emitChange({ entity: e.target.value });
    });
    this.shadowRoot.getElementById("ed-title")?.addEventListener("input", (e) => {
      this._emitChange({ title: e.target.value });
    });
    this.shadowRoot.getElementById("ed-limit")?.addEventListener("change", (e) => {
      this._emitChange({ initial_limit: Math.max(1, Number(e.target.value) || 5) });
    });
    this.shadowRoot.getElementById("ed-view")?.addEventListener("change", (e) => {
      this._emitChange({ default_view: e.target.value });
    });
  }
}

if (!customElements.get("eletropostos-card")) {
  customElements.define("eletropostos-card", EletropostosCard);
}
if (!customElements.get("eletropostos-card-editor")) {
  customElements.define("eletropostos-card-editor", EletropostosCardEditor);
}

window.customCards = window.customCards || [];
if (!window.customCards.some((card) => card.type === "eletropostos-card")) {
  window.customCards.push({
    type: "eletropostos-card",
    name: "Eletropostos Próximos",
    description:
      "Localize eletropostos próximos via Open Charge Map com filtros rápidos, mapa e rotas.",
    preview: true,
  });
}
