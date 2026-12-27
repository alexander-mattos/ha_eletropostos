/**
 * Pure filtering, sorting, and localization logic for custom:eletropostos-card.
 */

export const CONNECTOR_FILTERS = new Set(["ccs2", "type2", "chademo", "gbt"]);

const TRANSLATIONS = {
  "pt-BR": {
    default_title: "Eletropostos Próximos",
    list_view: "Lista",
    map_view: "Mapa",
    refresh: "Atualizar",
    refreshing: "Atualizando...",
    radius: "Raio {radius} km",
    found_one: "1 encontrado",
    found_many: "{count} encontrados",
    all: "Todos",
    fast_dc: "Rápido DC",
    ccs2: "CCS2",
    type2: "Tipo 2",
    chademo: "CHAdeMO",
    gbt: "GB/T",
    type1: "Tipo 1",
    other: "Outro",
    operational: "Operacional",
    non_operational: "Indisponível",
    unknown: "Status desconhecido",
    free: "Grátis",
    sort_label: "Ordenar:",
    sort_distance: "Distância",
    sort_power: "Potência",
    show_more: "Mostrar mais ({count} restantes)",
    show_less: "Mostrar menos",
    clear_filters: "Limpar filtros",
    empty_no_stations: "Nenhum eletroposto encontrado neste raio.",
    empty_filtered: "Nenhum eletroposto corresponde aos filtros selecionados.",
    loading: "Carregando eletropostos...",
    error_loading: "Não foi possível carregar os eletropostos.",
    stale_warning: "Exibindo dados em cache — falha temporária ao atualizar.",
    fallback_warning: "Localização do rastreador indisponível — usando Casa como referência.",
    google_maps: "Google Maps",
    waze: "Waze",
    your_location: "Localização de referência",
    map_unavailable: "Não foi possível carregar o mapa interativo.",
    just_now: "agora",
    minutes_ago: "há {n} min",
    hours_ago: "há {n}h",
    days_ago: "há {n}d",
    editor_entity: "Entidade do sensor (opcional se houver só 1 instância)",
    editor_title: "Título do cartão",
    editor_initial_limit: "Itens iniciais na lista",
    editor_default_view: "Visualização padrão",
  },
  en: {
    default_title: "Nearby EV Chargers",
    list_view: "List",
    map_view: "Map",
    refresh: "Refresh",
    refreshing: "Refreshing...",
    radius: "{radius} km radius",
    found_one: "1 found",
    found_many: "{count} found",
    all: "All",
    fast_dc: "Fast DC",
    ccs2: "CCS2",
    type2: "Type 2",
    chademo: "CHAdeMO",
    gbt: "GB/T",
    type1: "Type 1",
    other: "Other",
    operational: "Operational",
    non_operational: "Out of service",
    unknown: "Status unknown",
    free: "Free",
    sort_label: "Sort:",
    sort_distance: "Distance",
    sort_power: "Power",
    show_more: "Show more ({count} remaining)",
    show_less: "Show less",
    clear_filters: "Clear filters",
    empty_no_stations: "No charging stations found within this radius.",
    empty_filtered: "No charging stations match the selected filters.",
    loading: "Loading charging stations...",
    error_loading: "Could not load charging stations.",
    stale_warning: "Showing cached data — temporary refresh failure.",
    fallback_warning: "Tracker location unavailable — using Home as fallback.",
    google_maps: "Google Maps",
    waze: "Waze",
    your_location: "Reference location",
    map_unavailable: "Could not load interactive map.",
    just_now: "just now",
    minutes_ago: "{n} min ago",
    hours_ago: "{n}h ago",
    days_ago: "{n}d ago",
    editor_entity: "Sensor entity (optional if only 1 instance exists)",
    editor_title: "Card title",
    editor_initial_limit: "Initial list items",
    editor_default_view: "Default view",
  },
};

export function resolveLocale(language) {
  if (typeof language === "string" && language.toLowerCase().startsWith("pt")) {
    return "pt-BR";
  }
  return "en";
}

export function t(locale, key, vars = {}) {
  const dict = TRANSLATIONS[locale] || TRANSLATIONS.en;
  let text = dict[key] ?? TRANSLATIONS.en[key] ?? key;
  for (const [k, v] of Object.entries(vars)) {
    text = text.replaceAll(`{${k}}`, String(v));
  }
  return text;
}

export function formatDistance(km, locale) {
  if (typeof km !== "number" || Number.isNaN(km)) {
    return "";
  }
  const formatter = new Intl.NumberFormat(locale, {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  });
  return `${formatter.format(km)} km`;
}

export function formatPower(kw, locale) {
  if (typeof kw !== "number" || Number.isNaN(kw)) {
    return "";
  }
  const hasFraction = !Number.isInteger(kw);
  const formatter = new Intl.NumberFormat(locale, {
    minimumFractionDigits: hasFraction ? 1 : 0,
    maximumFractionDigits: 1,
  });
  return `${formatter.format(kw)} kW`;
}

export function formatRelativeTime(isoTimestamp, locale, nowMs = Date.now()) {
  if (!isoTimestamp) {
    return "";
  }
  const parsed = Date.parse(isoTimestamp);
  if (Number.isNaN(parsed)) {
    return "";
  }
  const diffSec = Math.max(0, Math.floor((nowMs - parsed) / 1000));
  if (diffSec < 60) {
    return t(locale, "just_now");
  }
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60) {
    return t(locale, "minutes_ago", { n: diffMin });
  }
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) {
    return t(locale, "hours_ago", { n: diffHr });
  }
  const diffDays = Math.floor(diffHr / 24);
  return t(locale, "days_ago", { n: diffDays });
}

export function toggleFilter(activeFilters, filterId) {
  if (filterId === "all") {
    return new Set();
  }
  const next = new Set(activeFilters);
  if (next.has(filterId)) {
    next.delete(filterId);
  } else {
    next.add(filterId);
  }
  return next;
}

export function filterAndSortStations(stations, activeFilters, sortBy = "distance") {
  const filters = activeFilters instanceof Set ? activeFilters : new Set(activeFilters || []);
  const selectedConnectors = [...filters].filter((f) => CONNECTOR_FILTERS.has(f));
  const wantFastDc = filters.has("fast_dc");
  const wantOperational = filters.has("operational");
  const wantFree = filters.has("free");

  const filtered = (stations || []).filter((station) => {
    if (wantFastDc && station.is_fast_dc !== true) {
      return false;
    }
    if (wantOperational && station.is_operational !== true) {
      return false;
    }
    if (wantFree && station.is_free !== true) {
      return false;
    }
    if (selectedConnectors.length > 0) {
      const cats = Array.isArray(station.connector_categories)
        ? station.connector_categories
        : [];
      const matchesAny = selectedConnectors.some((c) => cats.includes(c));
      if (!matchesAny) {
        return false;
      }
    }
    return true;
  });

  return filtered.sort((a, b) => {
    if (sortBy === "power") {
      const pa = typeof a.max_power_kw === "number" ? a.max_power_kw : -1;
      const pb = typeof b.max_power_kw === "number" ? b.max_power_kw : -1;
      if (pb !== pa) {
        return pb - pa;
      }
    }
    const da = typeof a.distance_km === "number" ? a.distance_km : Number.POSITIVE_INFINITY;
    const db = typeof b.distance_km === "number" ? b.distance_km : Number.POSITIVE_INFINITY;
    if (da !== db) {
      return da - db;
    }
    return (a.id ?? 0) - (b.id ?? 0);
  });
}

export function formatConnectorLabel(connector, locale) {
  const qty = connector.quantity || 1;
  const cat = connector.category || "other";
  const baseLabel =
    cat !== "other" ? t(locale, cat) : connector.raw_title || t(locale, "other");
  const powerPart =
    typeof connector.power_kw === "number"
      ? ` · ${formatPower(connector.power_kw, locale)}`
      : "";
  return `${qty}x ${baseLabel}${powerPart}`;
}

export function shouldRerenderEditor(prevSnapshot, nextSnapshot) {
  if (!prevSnapshot || !nextSnapshot) {
    return true;
  }
  if (prevSnapshot.locale !== nextSnapshot.locale) {
    return true;
  }
  const prevEnts = prevSnapshot.entities || [];
  const nextEnts = nextSnapshot.entities || [];
  if (prevEnts.length !== nextEnts.length) {
    return true;
  }
  for (let i = 0; i < prevEnts.length; i += 1) {
    if (prevEnts[i] !== nextEnts[i]) {
      return true;
    }
  }
  return false;
}

export function resolveCardBodyState({
  loading,
  error,
  hasData,
  allStationsCount,
  filteredStationsCount,
  viewMode,
}) {
  if (loading) {
    return "loading";
  }
  if (error && !hasData) {
    return "error";
  }
  if (viewMode === "map") {
    return "map";
  }
  if (allStationsCount === 0) {
    return "empty_no_stations";
  }
  if (filteredStationsCount === 0) {
    return "empty_filtered";
  }
  return "list";
}
