import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

import {
  resolveLocale,
  t,
  formatDistance,
  formatRelativeTime,
  toggleFilter,
  filterAndSortStations,
  formatConnectorLabel,
  shouldRerenderEditor,
  resolveCardBodyState,
} from "../custom_components/eletropostos/frontend/eletropostos-card-core.js";

const SAMPLE_STATIONS = [
  {
    id: 1,
    title: "Posto CCS2 Rápido Operacional",
    distance_km: 2.4,
    max_power_kw: 120,
    is_fast_dc: true,
    is_operational: true,
    status_code: "operational",
    is_free: false,
    connector_categories: ["ccs2", "type2"],
  },
  {
    id: 2,
    title: "Posto Tipo 2 Lento Grátis",
    distance_km: 0.8,
    max_power_kw: 22,
    is_fast_dc: false,
    is_operational: true,
    status_code: "operational",
    is_free: true,
    connector_categories: ["type2"],
  },
  {
    id: 3,
    title: "Posto CHAdeMO Status Desconhecido",
    distance_km: 1.5,
    max_power_kw: 50,
    is_fast_dc: true,
    is_operational: null,
    status_code: "unknown",
    is_free: false,
    connector_categories: ["chademo", "ccs2"],
  },
  {
    id: 4,
    title: "Posto CCS2 Offline",
    distance_km: 1.1,
    max_power_kw: 150,
    is_fast_dc: true,
    is_operational: false,
    status_code: "non_operational",
    is_free: true,
    connector_categories: ["ccs2"],
  },
  {
    id: 5,
    title: "Posto Sem Potência",
    distance_km: 3.0,
    max_power_kw: null,
    is_fast_dc: false,
    is_operational: true,
    status_code: "operational",
    is_free: false,
    connector_categories: ["type2"],
  },
];

test("resolveLocale and translations", () => {
  assert.equal(resolveLocale("pt-BR"), "pt-BR");
  assert.equal(resolveLocale("pt"), "pt-BR");
  assert.equal(resolveLocale("en"), "en");
  assert.equal(resolveLocale("en-US"), "en");
  assert.equal(resolveLocale(undefined), "en");

  assert.equal(t("pt-BR", "all"), "Todos");
  assert.equal(t("en", "all"), "All");
  assert.match(t("pt-BR", "stale_warning"), /cache/i);
  assert.match(t("en", "stale_warning"), /cached/i);
  assert.match(t("pt-BR", "fallback_warning"), /casa/i);
});

test("formatDistance is locale aware", () => {
  assert.equal(formatDistance(1.4, "pt-BR"), "1,4 km");
  assert.equal(formatDistance(1.4, "en"), "1.4 km");
  assert.equal(formatDistance(12, "pt-BR"), "12,0 km");
});

test("formatRelativeTime formats minutes and hours", () => {
  const now = Date.parse("2026-12-27T15:10:00Z");
  assert.equal(formatRelativeTime("2026-12-27T15:09:40Z", "pt-BR", now), "agora");
  assert.equal(formatRelativeTime("2026-12-27T15:05:00Z", "pt-BR", now), "há 5 min");
  assert.equal(formatRelativeTime("2026-12-27T13:10:00Z", "en", now), "2h ago");
});

test("operational filter excludes false and null (Review Focus #5)", () => {
  const result = filterAndSortStations(
    SAMPLE_STATIONS,
    new Set(["operational"]),
    "distance"
  );
  assert.deepEqual(
    result.map((s) => s.id),
    [2, 1, 5]
  );
});

test("combined connector and fast_dc filters apply logical AND and all resets (Review Focus #5)", () => {
  const combined = filterAndSortStations(
    SAMPLE_STATIONS,
    new Set(["ccs2", "fast_dc"]),
    "distance"
  );
  assert.deepEqual(
    combined.map((s) => s.id),
    [4, 3, 1]
  );

  const cleared = toggleFilter(new Set(["ccs2", "fast_dc", "operational"]), "all");
  assert.equal(cleared.size, 0);

  const toggledOn = toggleFilter(new Set(), "ccs2");
  assert.deepEqual([...toggledOn], ["ccs2"]);
  const toggledOff = toggleFilter(toggledOn, "ccs2");
  assert.equal(toggledOff.size, 0);
});

test("multiple connector chips use OR across connectors and AND with free", () => {
  const multiConn = filterAndSortStations(
    SAMPLE_STATIONS,
    new Set(["chademo", "type2"]),
    "distance"
  );
  assert.deepEqual(
    multiConn.map((s) => s.id),
    [2, 3, 1, 5]
  );

  const freeOnly = filterAndSortStations(
    SAMPLE_STATIONS,
    new Set(["free"]),
    "distance"
  );
  assert.deepEqual(
    freeOnly.map((s) => s.id),
    [2, 4]
  );

  const freeAndOperational = filterAndSortStations(
    SAMPLE_STATIONS,
    new Set(["free", "operational"]),
    "distance"
  );
  assert.deepEqual(
    freeAndOperational.map((s) => s.id),
    [2]
  );
});

test("sort by distance and power puts null power last and tie-breaks by distance", () => {
  const byPower = filterAndSortStations(SAMPLE_STATIONS, new Set(), "power");
  assert.deepEqual(
    byPower.map((s) => s.id),
    [4, 1, 3, 2, 5]
  );

  const byDist = filterAndSortStations(SAMPLE_STATIONS, new Set(), "distance");
  assert.deepEqual(
    byDist.map((s) => s.id),
    [2, 4, 3, 1, 5]
  );
});

test("formatConnectorLabel formats category, quantity, and power", () => {
  assert.equal(
    formatConnectorLabel({ category: "type2", power_kw: 22, quantity: 2, raw_title: "Type 2" }, "pt-BR"),
    "2x Tipo 2 · 22 kW"
  );
  assert.equal(
    formatConnectorLabel({ category: "ccs2", power_kw: 120, quantity: 1, raw_title: "CCS2" }, "en"),
    "1x CCS2 · 120 kW"
  );
  assert.equal(
    formatConnectorLabel({ category: "other", power_kw: null, quantity: 1, raw_title: "Schuko" }, "pt-BR"),
    "1x Schuko"
  );
});

test("shouldRerenderEditor prevents unnecessary re-renders on unrelated hass updates (Important #2)", () => {
  const prev = { locale: "pt-BR", entities: ["sensor.a", "sensor.b"] };
  assert.equal(
    shouldRerenderEditor(prev, { locale: "pt-BR", entities: ["sensor.a", "sensor.b"] }),
    false
  );
  assert.equal(
    shouldRerenderEditor(prev, { locale: "en", entities: ["sensor.a", "sensor.b"] }),
    true
  );
  assert.equal(
    shouldRerenderEditor(prev, { locale: "pt-BR", entities: ["sensor.a", "sensor.c"] }),
    true
  );
  assert.equal(shouldRerenderEditor(null, prev), true);
});

test("resolveCardBodyState handles error without misleading empty_filtered or fallback map (Important #4)", () => {
  assert.equal(
    resolveCardBodyState({
      loading: false,
      error: "ambiguous_entry",
      hasData: false,
      allStationsCount: 0,
      filteredStationsCount: 0,
      viewMode: "list",
    }),
    "error"
  );
  assert.equal(
    resolveCardBodyState({
      loading: false,
      error: "ambiguous_entry",
      hasData: false,
      allStationsCount: 0,
      filteredStationsCount: 0,
      viewMode: "map",
    }),
    "error"
  );
  assert.equal(
    resolveCardBodyState({
      loading: false,
      error: null,
      hasData: true,
      allStationsCount: 3,
      filteredStationsCount: 0,
      viewMode: "list",
    }),
    "empty_filtered"
  );
  assert.equal(
    resolveCardBodyState({
      loading: false,
      error: null,
      hasData: true,
      allStationsCount: 0,
      filteredStationsCount: 0,
      viewMode: "list",
    }),
    "empty_no_stations"
  );
  assert.equal(
    resolveCardBodyState({
      loading: false,
      error: null,
      hasData: true,
      allStationsCount: 2,
      filteredStationsCount: 2,
      viewMode: "map",
    }),
    "map"
  );
});

test("eletropostos-card.js versions relative core import and keeps map shell persistent (Important #5 & #6)", () => {
  const cardPath = path.resolve(
    "custom_components/eletropostos/frontend/eletropostos-card.js"
  );
  const manifestPath = path.resolve(
    "custom_components/eletropostos/manifest.json"
  );
  const cardSrc = fs.readFileSync(cardPath, "utf8");
  const manifest = JSON.parse(fs.readFileSync(manifestPath, "utf8"));

  assert.match(
    cardSrc,
    new RegExp(`from\\s+["']\\./eletropostos-card-core\\.js\\?v=${manifest.version.replaceAll(".", "\\.")}["']`)
  );
  // Ensure persistent shell / incremental marker updates instead of recreating map on every render
  assert.match(cardSrc, /_ensureShell/);
  assert.match(cardSrc, /_updateMapMarkers/);
  // Ensure OSM tiles comply with Tile Usage Policy (HA map_tiles proxy + referrerPolicy fallback)
  assert.match(cardSrc, /map_tiles\/access_token/);
  assert.match(cardSrc, /\/api\/map_tiles\/raster\/\{z\}\/\{x\}\/\{y\}\.png\?token=\{token\}/);
  assert.match(cardSrc, /referrerPolicy:\s*"origin"/);
  assert.doesNotMatch(cardSrc, /\{s\}\.tile\.openstreetmap\.org/);
});
