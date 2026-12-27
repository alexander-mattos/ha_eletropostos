# Eletropostos Próximos (Home Assistant + Open Charge Map) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a HACS-installable Home Assistant custom integration (`eletropostos`) and auto-registered Lovelace card (`custom:eletropostos-card`) that finds nearby EV charging stations via Open Charge Map API v3 around a tracked `device_tracker`/`person` (with home/manual modes and fallback) and provides instant quick-filter chips, list/map views, and Google Maps/Waze routing.

**Architecture:** Single HACS repository (`custom_components/eletropostos`) combining a location-aware `DataUpdateCoordinator` (distance threshold + 60s trailing cooldown + stale-cache resilience on transient API failures), lean summary `sensor` + `button` entities, ephemeral `geo_location` entities for the native HA Map, a `eletropostos/get_stations` WebSocket endpoint (keeping full station payloads out of the Recorder DB), and a zero-build Web Component card auto-registered via `async_register_static_paths` + `add_extra_js_url` with local Leaflet assets for interactive map mode.

**Tech Stack:** Python 3.11+ (`aiohttp`, Home Assistant `2024.11.0+` APIs), vanilla ES Modules Web Components + local Leaflet `1.9.4`, `pytest` + `pytest-asyncio` (with lightweight HA stubs when HA is not installed locally), `node --test` (Node 24+).

**Spec:** [2026-12-27-ha-eletropostos-design.md](file:///C:/Users/matto/.gemini/antigravity/scratch/ha_eletropostos/docs/superpowers/specs/2026-12-27-ha-eletropostos-design.md)

## Global Constraints

- Repository root: `C:\Users\matto\.gemini\antigravity\scratch\ha_eletropostos` (`custom_components/eletropostos/`).
- Minimum Home Assistant version: `2024.11.0+`; no external Python dependencies beyond HA core (`aiohttp` via `async_get_clientsession`).
- Domain: `eletropostos`; Lovelace card type: `eletropostos-card` (`custom:eletropostos-card`); WebSocket command: `eletropostos/get_stations`; service: `eletropostos.refresh`; static URL base: `/eletropostos_assets`.
- Config defaults and bounds: `radius_km=15` (`1–100`), `max_results=25` (`5–50`), `min_distance_m=500` (`100–5000`), `cooldown_s=60`, `manual_refresh_cooldown_s=10`, `scan_interval_min=30` (`5–360`), `enable_geo_location=True`.
- Entity naming: `has_entity_name = True` + `translation_key` (`nearby`, `nearest`, `nearest_fast`, `refresh`) with `strings.json`, `translations/en.json`, and `translations/pt-BR.json`.
- Ephemeral `geo_location` entities must NOT set a persistent `unique_id` and must be removed with `async_remove(force_remove=True)`.
- WebSocket payload emits language-neutral codes (`status_code`: `"operational" | "non_operational" | "unknown"`, connector `category`: `"ccs2" | "type2" | "chademo" | "gbt" | "type1" | "other"`); `eletropostos-card.js` localizes labels and numbers via `hass.language` (`pt-BR` when language starts with `pt`, else `en`).
- Full station list must never be stored in sensor state attributes (use WebSocket; sensors store only lean metadata + `top_3`).

## Review Focus

1. **Null/malformed OCM payloads** (`Connections: null`, `ConnectionType: null`, `PowerKW: 0`, missing `Latitude`/`Longitude`, missing `AddressInfo.Title`): stations lacking valid coordinates are skipped; all other missing fields default safely without aborting the batch -> pinned in Task 1 (`tests/test_models.py`).
2. **Tricky `UsageCost` strings for `is_free`** (`""`, `None`, `"R$ 2,00/kWh"`, `"Estacionamento grátis, recarga R$ 1,80/kWh"` vs `"Grátis"` / `"Free"` / `"R$ 0,00"`): paid or ambiguous strings must never be marked free -> pinned in Task 1 (`tests/test_models.py`).
3. **Rapid GPS updates during highway driving inside the 60s cooldown** (multiple moves ≥ 500m within 35s then stopping): must NOT fire multiple API calls during cooldown and MUST fire exactly one trailing refresh at cooldown expiry using the latest coordinates -> pinned in Task 3 (`tests/test_coordinator.py`).
4. **Multiple active config entries** (e.g., two cars): unloading one entry must keep `extra_js_url` registered while another entry remains active, and calling `eletropostos/get_stations` without `entry_id`/`entity_id` when 2+ entries exist must return an explicit error -> pinned in Task 6 (`tests/test_init.py`, `tests/test_websocket.py`).
5. **Unknown status (`is_operational: null`) and combined quick filters in the card**: `operational` chip filters strictly `is_operational === true` (excluding both `false` and `null`), combining `ccs2` + `fast_dc` applies logical AND, and `all` clears all active filters -> pinned in Task 7 (`tests/test_card_core.mjs`).

---

### Task 1: Project Scaffolding, Constants, Models & OCM Parser

**Files:**
- Create: `.gitignore`
- Create: `hacs.json`
- Create: `pytest.ini`
- Create: `custom_components/eletropostos/manifest.json`
- Create: `custom_components/eletropostos/const.py`
- Create: `custom_components/eletropostos/models.py`
- Create: `tests/conftest.py`
- Test: `tests/test_models.py`

**Interfaces:**
- Consumes: Python stdlib (`dataclasses`, `math`, `re`, `datetime`).
- Produces:
  - `const.py`: `DOMAIN = "eletropostos"`, `VERSION = "1.0.0"`, `OCM_API_URL = "https://api.openchargemap.io/v3/poi/"`, `STATIC_URL_PATH = "/eletropostos_assets"`, `CARD_JS_URL = "/eletropostos_assets/eletropostos-card.js"`, `WS_GET_STATIONS = "eletropostos/get_stations"`, `SERVICE_REFRESH = "refresh"`, `CONF_*` keys (`CONF_API_KEY`, `CONF_NAME`, `CONF_LOCATION_MODE`, `CONF_TRACKER_ENTITY`, `CONF_LATITUDE`, `CONF_LONGITUDE`, `CONF_RADIUS_KM`, `CONF_MAX_RESULTS`, `CONF_MIN_DISTANCE_M`, `CONF_SCAN_INTERVAL_MIN`, `CONF_ENABLE_GEO_LOCATION`), `LOCATION_MODE_ENTITY = "entity"`, `LOCATION_MODE_HOME = "home"`, `LOCATION_MODE_MANUAL = "manual"`, `DEFAULT_*` constants, `MIN_*`/`MAX_*` bounds, `COOLDOWN_SECONDS = 60`, `MANUAL_REFRESH_COOLDOWN_SECONDS = 10`, `FAST_DC_MIN_KW = 50.0`, `OCM_CONNECTION_CATEGORY_MAP`.
  - `models.py`:
    - `haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float`
    - `classify_connector(connection_type_id: int | None, raw_title: str | None) -> str`
    - `detect_is_free(usage_cost: str | None, usage_type: dict | None) -> bool`
    - `Connector` dataclass (`category`, `raw_title`, `power_kw`, `current_type`, `quantity`, `is_operational`, `to_dict()`)
    - `ChargingStation` dataclass (all fields from Spec §6.3, `connectors_summary` property, `to_dict()`, `to_summary_dict()`)
    - `CoordinatorData` dataclass (`stations`, `reference_lat`, `reference_lon`, `source_label`, `source_entity`, `location_mode`, `using_fallback`, `radius_km`, `last_updated`, `is_stale: bool = False`, `last_error: str | None = None`, `with_stale_error(error: str) -> CoordinatorData`)
    - `parse_ocm_station(raw: dict, ref_lat: float, ref_lon: float) -> ChargingStation | None`
    - `parse_ocm_stations(raw_items: list[dict], ref_lat: float, ref_lon: float) -> list[ChargingStation]`
  - `tests/conftest.py`: installs lightweight `homeassistant` and `voluptuous` stub modules into `sys.modules` ONLY when those packages are not installed, enabling full test execution on Windows without a Linux HA install.

- [ ] **Step 1: Initialize git repo, scaffold metadata & test config**

Initialize `git init` in `C:\Users\matto\.gemini\antigravity\scratch\ha_eletropostos`. Create `.gitignore` (ignoring `__pycache__`, `.pytest_cache`, `*.pyc`, `.venv`), `pytest.ini` (`asyncio_mode = auto`, `pythonpath = .`), `hacs.json` (`name: "Eletropostos Próximos"`, `render_readme: true`, `homeassistant: "2024.11.0"`), and `custom_components/eletropostos/manifest.json` (`domain: "eletropostos"`, `name: "Eletropostos Próximos"`, `version: "1.0.0"`, `config_flow: true`, `dependencies: ["frontend", "http"]`, `iot_class: "cloud_polling"`, `requirements: []`).

- [ ] **Step 2: Write failing tests in `tests/test_models.py`**

Create `tests/test_models.py` testing:
- `test_haversine_km_known_distance`: Paulista Ave `(-23.5614, -46.6559)` to Sé `(-23.5505, -46.6333)` is between `2.5` and `2.7` km; identical coordinates return `0.0`.
- `test_classify_connector_categories`: IDs `33 -> "ccs2"`, `25 -> "type2"`, `1036 -> "type2"`, `2 -> "chademo"`, `1038 -> "gbt"`, `1039 -> "gbt"`, `1040 -> "gbt"`, `None` with title `"GB/T DC" -> "gbt"`, `1 -> "type1"`, `32 -> "type1"`, `999 -> "other"`.
- `test_detect_is_free_conservative`: `"Free"`, `"Grátis"`, `"Gratuito"`, `"R$ 0,00"` -> `True`; `None`, `""`, `"R$ 2,40/kWh"`, `"Estacionamento grátis, recarga R$ 1,80/kWh"`, `"Free 30 min then $0.40/kWh"` -> `False`; `usage_type={"IsPayAtLocation": False, "Title": "Public - Free"}` with `usage_cost=None` -> `True`.
- `test_parse_ocm_station_full_and_connector_grouping`: parses a full POI with 2 duplicate CCS2 120kW connectors + 1 Type 2 22kW connector, verifies grouped quantities (`2` and `1`), `max_power_kw == 120.0`, `is_fast_dc is True`, `status_code == "operational"`, `connector_categories == ["ccs2", "type2"]`, and exact `google_maps_url` / `waze_url`.
- `test_parse_ocm_station_fast_dc_triggers`: verifies `is_fast_dc is True` for each trigger independently (`PowerKW == 50`, `LevelID == 3` with `PowerKW=None`, `CurrentTypeID == 30` with `PowerKW=40`) and `False` for AC 22 kW (`LevelID=2`, `CurrentTypeID=20`).
- `test_parse_ocm_station_handles_nulls_and_skips_missing_coords` *(Review Focus #1)*: POI with `Connections=None`, `OperatorInfo=None`, `StatusType=None`, `AddressInfo={"Latitude": -23.55, "Longitude": -46.63}` succeeds with `title == "OCM #<id>"`, `status_code == "unknown"`, `is_operational is None`, `connectors == []`; POI missing `Latitude` or `Longitude` returns `None`.
- `test_parse_ocm_stations_sorts_by_distance`: returns stations sorted ascending by `distance_km`.

- [ ] **Step 3: Run tests to verify they fail**

Run: `pytest tests/test_models.py -v`
Expected: FAIL with `ModuleNotFoundError` for `custom_components.eletropostos.models`.

- [ ] **Step 4: Implement `const.py`, `models.py`, and `tests/conftest.py`**

Implement `const.py` with all pinned constants and defaults from Global Constraints & Spec §6.2–6.3.
Implement `models.py`:
- `haversine_km`: standard Earth radius `6371.0` km formula.
- `classify_connector`: checks `OCM_CONNECTION_CATEGORY_MAP`, then falls back to case-insensitive `"gb/t"` / `"gb-t"` substring match on `raw_title`, else `"other"`.
- `detect_is_free`: returns `False` if text contains any non-zero monetary/rate token (e.g., currency + non-zero digit, `/kwh`, `/min`, `/h` with non-zero amount, or conditional words like `"depois"`, `"then"`, `"recarga"` paired with a price); returns `True` if text matches standalone free indicators (`free`, `grátis`, `gratis`, `gratuito`, `gratuita`, `0,00`, `0.00`, `r$ 0`, `$0`) or if `usage_cost` is empty and `usage_type` explicitly indicates free (`"free"` in title and `IsPayAtLocation is False`).
- `parse_ocm_station`: defensively extracts fields, skips entries missing numeric lat/lon, groups connectors by `(category, power_kw, current_type)` summing `quantity` (default `1`), computes `total_points` as sum of connector quantities or `NumberOfPoints` (min `0`), builds `google_maps_url` and `waze_url`.
Implement `tests/conftest.py` with minimal, faithful stubs for `homeassistant.*` and `voluptuous` (only activated if real packages are absent).

- [ ] **Step 5: Run tests to verify they pass**

Run: `pytest tests/test_models.py -v`
Expected: All tests in `tests/test_models.py` PASS.

- [ ] **Step 6: Commit**

```bash
git add .gitignore hacs.json pytest.ini docs/ custom_components/eletropostos/manifest.json custom_components/eletropostos/const.py custom_components/eletropostos/models.py tests/conftest.py tests/test_models.py
git commit -m "feat: scaffold project, constants, OCM models, and parser"
```

---

### Task 2: Open Charge Map API v3 Async Client

**Files:**
- Create: `custom_components/eletropostos/api.py`
- Test: `tests/test_api.py`

**Interfaces:**
- Consumes: `const.OCM_API_URL`, `models.ChargingStation`, `models.parse_ocm_stations`.
- Produces:
  - `OpenChargeMapError(Exception)`
  - `OpenChargeMapAuthError(OpenChargeMapError)`
  - `OpenChargeMapRateLimitError(OpenChargeMapError)` (with `retry_after: int | None` attribute)
  - `OpenChargeMapConnectionError(OpenChargeMapError)`
  - `OpenChargeMapClient(session: aiohttp.ClientSession, api_key: str, timeout: float = 20.0)`
    - `async def async_get_nearby_stations(self, latitude: float, longitude: float, radius_km: float, max_results: int) -> list[ChargingStation]`
    - `async def async_validate_api_key(self, latitude: float = -23.5505, longitude: float = -46.6333) -> None`

- [ ] **Step 1: Write failing tests in `tests/test_api.py`**

Create `tests/test_api.py` using mocked `aiohttp.ClientSession` covering:
- `test_get_nearby_stations_sends_expected_params_and_header`: asserts URL is `OCM_API_URL`, header `X-API-Key` equals API key, params include `output="json"`, `compact="false"`, `verbose="false"`, `distanceunit="KM"`, `latitude`, `longitude`, `distance`, `maxresults`, and returns parsed & distance-sorted `list[ChargingStation]`.
- `test_auth_error_401_and_403`: HTTP 401 and 403 raise `OpenChargeMapAuthError`.
- `test_rate_limit_429_parses_retry_after`: HTTP 429 with `Retry-After: 45` raises `OpenChargeMapRateLimitError` with `err.retry_after == 45`.
- `test_server_error_500_and_timeout`: HTTP 503 and `asyncio.TimeoutError` / `aiohttp.ClientError` raise `OpenChargeMapConnectionError`.
- `test_non_list_json_raises_connection_error`: HTTP 200 returning `{}` raises `OpenChargeMapConnectionError`.
- `test_validate_api_key_calls_maxresults_1`: calls API with `maxresults=1` and returns `None` on HTTP 200.

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_api.py -v`
Expected: FAIL with `ModuleNotFoundError` for `custom_components.eletropostos.api`.

- [ ] **Step 3: Implement `custom_components/eletropostos/api.py`**

Implement `OpenChargeMapClient` and the four exception classes using `aiohttp.ClientTimeout(total=self._timeout)` and `X-API-Key` + `User-Agent: ha-eletropostos/<VERSION>` headers. Validate response is a JSON `list` before passing to `parse_ocm_stations`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_api.py -v`
Expected: All tests in `tests/test_api.py` PASS.

- [ ] **Step 5: Commit**

```bash
git add custom_components/eletropostos/api.py tests/test_api.py
git commit -m "feat: add async Open Charge Map v3 API client"
```

---

### Task 3: Location-Aware DataUpdateCoordinator

**Files:**
- Create: `custom_components/eletropostos/coordinator.py`
- Test: `tests/test_coordinator.py`

**Interfaces:**
- Consumes: `const.*`, `models.CoordinatorData`, `models.haversine_km`, `api.OpenChargeMapClient`, `api.OpenChargeMapAuthError`, `api.OpenChargeMapConnectionError`, `api.OpenChargeMapRateLimitError`.
- Produces:
  - `EletropostosCoordinator(DataUpdateCoordinator[CoordinatorData])`:
    - `__init__(self, hass: HomeAssistant, entry: ConfigEntry, client: OpenChargeMapClient)`
    - `def async_start_tracking(self) -> None` (registers `async_track_state_change_event` when `location_mode == "entity"` and registers unload cleanup)
    - `def async_stop_tracking(self) -> None` (unsubscribes state listener and cancels any pending trailing debounce timer)
    - `async def _async_update_data(self) -> CoordinatorData`
    - `async def async_manual_refresh(self) -> bool` (returns `False` if called within `MANUAL_REFRESH_COOLDOWN_SECONDS = 10`, else triggers refresh and returns `True`)
    - Properties: `config_entry`, `location_mode`, `tracker_entity`, `radius_km`, `max_results`, `min_distance_m`, `enable_geo_location` (reading options with fallback to entry data).

- [ ] **Step 1: Write failing tests in `tests/test_coordinator.py`**

Create `tests/test_coordinator.py` testing:
- `test_entity_mode_resolves_tracker_coords`: reads `latitude`/`longitude` and `friendly_name` from `device_tracker.meu_carro`, calls `client.async_get_nearby_stations`, sets `using_fallback=False`, `is_stale=False`, `last_error=None`.
- `test_entity_mode_fallback_to_zone_home`: when `device_tracker` state is `unavailable` or lacks `latitude`/`longitude`, falls back to `zone.home` (or `hass.config.latitude/longitude`) and sets `using_fallback=True`.
- `test_home_and_manual_modes`: `"home"` uses `zone.home`; `"manual"` uses configured `latitude`/`longitude`.
- `test_tracker_move_below_min_distance_does_not_refresh`: moving `200 m` (< `500 m`) does NOT trigger refresh.
- `test_tracker_move_above_min_distance_refreshes_after_cooldown`: moving `800 m` when ≥ 60s elapsed triggers immediate refresh.
- `test_rapid_highway_moves_trigger_single_trailing_refresh` *(Review Focus #3)*: after initial fetch at t=0, moves of 1 km at t=10s and 2 km at t=25s inside the 60s cooldown do NOT call the API immediately; firing the scheduled trailing callback triggers exactly ONE refresh using the latest t=25s coordinates.
- `test_transient_api_error_retains_last_valid_data_as_stale`: after a valid fetch, `OpenChargeMapConnectionError` / `OpenChargeMapRateLimitError` returns previous stations with `is_stale=True` and `last_error` populated (does NOT raise `UpdateFailed`).
- `test_initial_api_error_raises_update_failed`: when `self.data is None`, `OpenChargeMapConnectionError` raises `UpdateFailed`.
- `test_auth_error_always_raises_config_entry_auth_failed`: `OpenChargeMapAuthError` raises `ConfigEntryAuthFailed` even when cached `self.data` exists.
- `test_manual_refresh_rate_limit_10s`: first `async_manual_refresh()` returns `True` and refreshes; immediate second call within 10s returns `False` without calling API; call after 10s succeeds.

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_coordinator.py -v`
Expected: FAIL with `ModuleNotFoundError` for `custom_components.eletropostos.coordinator`.

- [ ] **Step 3: Implement `custom_components/eletropostos/coordinator.py`**

Implement `EletropostosCoordinator` with monotonic clock injection (`time_fn: Callable[[], float] = time.monotonic`) for deterministic cooldown testing, trailing debounce timer via `async_call_later`, clean cancellation in `async_stop_tracking()`, and merged config reading (`{**entry.data, **entry.options}`).

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_coordinator.py -v`
Expected: All tests in `tests/test_coordinator.py` PASS.

- [ ] **Step 5: Commit**

```bash
git add custom_components/eletropostos/coordinator.py tests/test_coordinator.py
git commit -m "feat: add location-aware coordinator with debounce and stale cache"
```

---

### Task 4: ConfigFlow, OptionsFlow, Reauth & Bilingual Translations

**Files:**
- Create: `custom_components/eletropostos/config_flow.py`
- Create: `custom_components/eletropostos/strings.json`
- Create: `custom_components/eletropostos/translations/en.json`
- Create: `custom_components/eletropostos/translations/pt-BR.json`
- Test: `tests/test_config_flow.py`

**Interfaces:**
- Consumes: `const.*`, `api.OpenChargeMapClient`, `api.OpenChargeMapAuthError`, `api.OpenChargeMapConnectionError`.
- Produces:
  - `EletropostosConfigFlow(ConfigFlow, domain=DOMAIN)` with `async_step_user`, `async_step_location`, `async_step_reauth`, `async_step_reauth_confirm`, `async_get_options_flow`.
  - `EletropostosOptionsFlow(OptionsFlow)` with `async_step_init`.
  - Validated `strings.json`, `translations/en.json`, `translations/pt-BR.json` covering config steps, errors (`invalid_auth`, `cannot_connect`, `tracker_required`, `invalid_coordinates`, `unknown`), options, reauth, and entity `translation_key` entries (`nearby`, `nearest`, `nearest_fast`, `refresh`).

- [ ] **Step 1: Write failing tests in `tests/test_config_flow.py`**

Create `tests/test_config_flow.py` testing:
- `test_user_flow_entity_mode_happy_path`: Step 1 validates API key + name -> Step 2 accepts `location_mode="entity"`, `tracker_entity="device_tracker.car"`, bounds -> creates config entry with expected `title` and `data`.
- `test_user_flow_invalid_auth_and_cannot_connect`: `OpenChargeMapAuthError` returns form error `invalid_auth`; `OpenChargeMapConnectionError` returns `cannot_connect`.
- `test_location_step_validates_tracker_and_manual_coords`: `location_mode="entity"` without `tracker_entity` returns `tracker_required`; `location_mode="manual"` with out-of-range lat/lon returns `invalid_coordinates`.
- `test_options_flow_updates_settings_and_validates_changed_key`: updates `radius_km`, `tracker_entity`, `enable_geo_location`; re-validates if `api_key` changed.
- `test_reauth_flow_updates_api_key`: `async_step_reauth` -> `async_step_reauth_confirm` validates new key and updates existing entry.
- `test_translation_files_valid_and_key_aligned`: `strings.json`, `translations/en.json`, and `translations/pt-BR.json` are valid JSON with identical key structures and include all entity keys (`nearby`, `nearest`, `nearest_fast`, `refresh`).

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_config_flow.py -v`
Expected: FAIL with `ModuleNotFoundError` for `custom_components.eletropostos.config_flow`.

- [ ] **Step 3: Implement `config_flow.py` and translation files**

Implement 2-step `EletropostosConfigFlow`, `async_step_reauth`, and `EletropostosOptionsFlow` using HA selectors (`EntitySelector` for `["device_tracker", "person"]`, `SelectSelector` for `location_mode`, `NumberSelector` for radius/max_results/min_distance/scan_interval, `TextSelector(type=PASSWORD)` for `api_key`, `BooleanSelector` for `enable_geo_location`).
Write `strings.json`, `translations/en.json`, and complete natural Portuguese `translations/pt-BR.json`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_config_flow.py -v`
Expected: All tests in `tests/test_config_flow.py` PASS.

- [ ] **Step 5: Commit**

```bash
git add custom_components/eletropostos/config_flow.py custom_components/eletropostos/strings.json custom_components/eletropostos/translations/ tests/test_config_flow.py
git commit -m "feat: add config flow, options flow, reauth, and pt-BR/en translations"
```

---

### Task 5: Home Assistant Entities — Sensors, Button & Ephemeral `geo_location`

**Files:**
- Create: `custom_components/eletropostos/sensor.py`
- Create: `custom_components/eletropostos/button.py`
- Create: `custom_components/eletropostos/geo_location.py`
- Test: `tests/test_sensor.py`
- Test: `tests/test_button.py`
- Test: `tests/test_geo_location.py`

**Interfaces:**
- Consumes: `const.DOMAIN`, `coordinator.EletropostosCoordinator`, `models.ChargingStation`, `models.CoordinatorData`.
- Produces:
  - `sensor.py`: `async_setup_entry`, `EletropostosNearbySensor` (`translation_key="nearby"`), `EletropostosNearestSensor` (`translation_key="nearest"`), `EletropostosNearestFastSensor` (`translation_key="nearest_fast"`).
  - `button.py`: `async_setup_entry`, `EletropostosRefreshButton` (`translation_key="refresh"`).
  - `geo_location.py`: `async_setup_entry`, `EletropostosGeolocationEvent(GeolocationEvent)` (no persistent `unique_id`, `source = DOMAIN`).

- [ ] **Step 1: Write failing tests in `tests/test_sensor.py`, `tests/test_button.py`, and `tests/test_geo_location.py`**

- `tests/test_sensor.py`:
  - `test_nearby_sensor_value_and_lean_attributes`: state is station count; `extra_state_attributes` includes `entry_id`, `location_mode`, `source_entity`, `using_fallback`, `is_stale`, `last_error`, `reference_lat`, `reference_lon`, `radius_km`, `operational_count`, `fast_dc_count`, `last_updated`, `top_3` (max 3 entries, NO full `stations` list).
  - `test_nearest_and_nearest_fast_sensors`: `nearest` returns closest station's `distance_km` (rounded to 1 decimal) with `device_class=DISTANCE`, `native_unit_of_measurement="km"`, and station details + `google_maps_url`/`waze_url`; `nearest_fast` returns closest `is_fast_dc=True` station or `None` when none exist.
  - `test_sensors_share_device_info_and_use_has_entity_name`: all sensors have `has_entity_name is True` and identical `device_info` identifiers `{(DOMAIN, entry_id)}`.
- `tests/test_button.py`:
  - `test_refresh_button_triggers_coordinator_manual_refresh`: pressing `EletropostosRefreshButton` awaits `coordinator.async_manual_refresh()`.
- `tests/test_geo_location.py`:
  - `test_geo_location_adds_updates_and_force_removes_stale_stations`: initial coordinator data creates `GeolocationEvent` entities with `source == "eletropostos"`, `unique_id is None`, `distance`, `latitude`, `longitude`, and extra attributes; subsequent update adding station B and removing station A calls `async_add_entities` for B and `async_remove(force_remove=True)` for A.
  - `test_geo_location_retains_entities_when_data_is_stale`: when `coordinator.data.is_stale is True`, existing stations remain intact (not wiped).
  - `test_geo_location_disabled_creates_no_entities`: when `enable_geo_location=False`, zero entities are added.

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_sensor.py tests/test_button.py tests/test_geo_location.py -v`
Expected: FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Implement `sensor.py`, `button.py`, and `geo_location.py`**

Implement the 3 platforms strictly matching Spec §6.5 and the Interfaces block above. Ensure `geo_location.py` unsubscribes its coordinator listener on unload and removes all tracked ephemeral entities on unload.

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_sensor.py tests/test_button.py tests/test_geo_location.py -v`
Expected: All tests PASS.

- [ ] **Step 5: Commit**

```bash
git add custom_components/eletropostos/sensor.py custom_components/eletropostos/button.py custom_components/eletropostos/geo_location.py tests/test_sensor.py tests/test_button.py tests/test_geo_location.py
git commit -m "feat: add sensor, button, and ephemeral geo_location platforms"
```

---

### Task 6: Integration Entrypoint, Service & WebSocket API

**Files:**
- Create: `custom_components/eletropostos/websocket_api.py`
- Create: `custom_components/eletropostos/services.yaml`
- Create: `custom_components/eletropostos/__init__.py`
- Test: `tests/test_websocket.py`
- Test: `tests/test_init.py`

**Interfaces:**
- Consumes: `const.*`, `api.OpenChargeMapClient`, `coordinator.EletropostosCoordinator`, `sensor.py`, `button.py`, `geo_location.py`.
- Produces:
  - `websocket_api.py`: `async_register_websocket_commands(hass: HomeAssistant) -> None`, `websocket_get_stations(hass, connection, msg)` matching exact Spec §6.6 JSON response (`entry_id`, `title`, `meta`, `stations`).
  - `__init__.py`: `async_setup(hass, config) -> bool`, `async_setup_entry(hass, entry) -> bool`, `async_unload_entry(hass, entry) -> bool`.
  - `services.yaml`: `refresh` service schema with optional `entry_id`.

- [ ] **Step 1: Write failing tests in `tests/test_websocket.py` and `tests/test_init.py`**

- `tests/test_websocket.py`:
  - `test_ws_get_stations_by_entry_id_and_entity_id`: resolves coordinator by `entry_id`, by `entity_id` (reading `entry_id` from entity state attributes), and by default when exactly 1 entry exists; asserts exact `meta` (`reference_lat`, `reference_lon`, `source_label`, `using_fallback`, `is_stale`, `last_error`, `radius_km`, `last_updated`, `total_count`) and `stations` list schema.
  - `test_ws_get_stations_ambiguous_multiple_entries_returns_error` *(Review Focus #4)*: with 2 active entries and neither `entry_id` nor `entity_id` passed, responds with `send_error("ambiguous_entry", ...)`.
  - `test_ws_get_stations_unknown_entry_returns_not_found`: invalid `entry_id` responds with `send_error("not_found", ...)`.
- `tests/test_init.py`:
  - `test_setup_registers_static_path_ws_and_service`: `async_setup` registers static path `/eletropostos_assets`, registers `eletropostos/get_stations`, and registers `eletropostos.refresh`.
  - `test_setup_and_unload_entry_manages_extra_js_url_with_multiple_entries` *(Review Focus #4)*: setting up entry 1 registers `add_extra_js_url(hass, f"{CARD_JS_URL}?v={VERSION}")`; setting up entry 2 keeps it registered; unloading entry 1 does NOT call `remove_extra_js_url`; unloading entry 2 (last entry) DOES call `remove_extra_js_url`.
  - `test_refresh_service_targets_specific_or_all_entries`: calling `eletropostos.refresh` with `entry_id` refreshes only that entry; without `entry_id` refreshes all active entries.

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_websocket.py tests/test_init.py -v`
Expected: FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Implement `websocket_api.py`, `services.yaml`, and `__init__.py`**

Implement `websocket_api.py` using `@websocket_api.websocket_command` and `@websocket_api.async_response`.
Implement `__init__.py`:
- `async_setup`: registers `StaticPathConfig(url_path=STATIC_URL_PATH, path=str(Path(__file__).parent / "frontend"), cache_headers=True)` (handling `RuntimeError` on reload), registers WS command and `eletropostos.refresh` service.
- `async_setup_entry`: creates `OpenChargeMapClient` with `async_get_clientsession(hass)`, creates `EletropostosCoordinator`, awaits `async_config_entry_first_refresh()`, calls `coordinator.async_start_tracking()`, stores coordinator in `hass.data[DOMAIN]["entries"][entry.entry_id]`, forwards setup to `["sensor", "button", "geo_location"]`, registers update listener for options reload, and injects versioned `CARD_JS_URL` via `add_extra_js_url` (tracking active entry IDs so `remove_extra_js_url` runs only when zero entries remain).

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_websocket.py tests/test_init.py -v`
Expected: All tests PASS.

- [ ] **Step 5: Commit**

```bash
git add custom_components/eletropostos/websocket_api.py custom_components/eletropostos/services.yaml custom_components/eletropostos/__init__.py tests/test_websocket.py tests/test_init.py
git commit -m "feat: add integration entrypoint, refresh service, and WebSocket API"
```

---

### Task 7: Custom Lovelace Card (`custom:eletropostos-card`), Local Leaflet & JS Tests

**Files:**
- Create: `custom_components/eletropostos/frontend/eletropostos-card-core.js`
- Create: `custom_components/eletropostos/frontend/eletropostos-card.js`
- Create: `custom_components/eletropostos/frontend/vendor/leaflet.js` (Leaflet 1.9.4 minified)
- Create: `custom_components/eletropostos/frontend/vendor/leaflet.css` (Leaflet 1.9.4 CSS)
- Test: `tests/test_card_core.mjs`

**Interfaces:**
- Consumes: WebSocket command `eletropostos/get_stations`, service `eletropostos.refresh`, HA `hass` object (`hass.language`, `hass.states`, `hass.callWS`, `hass.callService`), static assets under `/eletropostos_assets/vendor/`.
- Produces:
  - `eletropostos-card-core.js` (pure ES module):
    - `resolveLocale(language?: string) -> "pt-BR" | "en"`
    - `t(locale: string, key: string, vars?: Record<string, string | number>) -> string`
    - `formatDistance(km: number, locale: string) -> string`
    - `formatRelativeTime(isoTimestamp: string | null, locale: string, nowMs?: number) -> string`
    - `toggleFilter(activeFilters: Set<string>, filterId: string) -> Set<string>`
    - `filterAndSortStations(stations: Array<object>, activeFilters: Set<string>, sortBy: "distance" | "power") -> Array<object>`
    - `formatConnectorLabel(connector: object, locale: string) -> string`
  - `eletropostos-card.js`:
    - Custom elements `eletropostos-card` and `eletropostos-card-editor`
    - `window.customCards` registration (`type: "eletropostos-card"`, `name: "Eletropostos Próximos"`, `preview: true`)
    - Static `getConfigElement()` and `getStubConfig(hass)`

- [ ] **Step 1: Write failing JS unit tests in `tests/test_card_core.mjs`**

Create `tests/test_card_core.mjs` using Node's built-in `node:test` and `node:assert/strict`:
- `test_resolveLocale_and_translations`: `"pt-BR"` / `"pt"` -> `"pt-BR"`; `"en"` / `"en-US"` / `undefined` -> `"en"`; checks key translations (`all`, `fast_dc`, `operational`, `free`, `stale_warning`, `fallback_warning`).
- `test_formatDistance_locale_aware`: `1.4` formats as `"1,4 km"` in `pt-BR` and `"1.4 km"` in `en`.
- `test_filter_operational_excludes_false_and_null` *(Review Focus #5)*: with `activeFilters = new Set(["operational"])`, station with `is_operational: true` passes, while `is_operational: false` and `is_operational: null` are excluded.
- `test_filter_combined_connector_and_fast_dc_uses_and` *(Review Focus #5)*: combining `ccs2` + `fast_dc` returns only stations that have `"ccs2"` in `connector_categories` AND `is_fast_dc === true`; `toggleFilter(..., "all")` clears all filters.
- `test_filter_multiple_connectors_and_free`: `free` filters `is_free === true`; selecting two connector chips (`ccs2` and `chademo`) matches stations having either selected connector (OR across connector chips, AND with `fast_dc`/`operational`/`free`).
- `test_sort_by_distance_and_power`: `"distance"` sorts ascending by `distance_km`; `"power"` sorts descending by `max_power_kw` (placing `null` last, tie-breaking by `distance_km` ascending).

- [ ] **Step 2: Run JS tests to verify they fail**

Run: `node --test tests/test_card_core.mjs`
Expected: FAIL with `ERR_MODULE_NOT_FOUND`.

- [ ] **Step 3: Bundle local Leaflet 1.9.4 assets into `frontend/vendor/`**

Acquire official Leaflet `1.9.4` minified `leaflet.js` and `leaflet.css` into `custom_components/eletropostos/frontend/vendor/` (using `npm pack leaflet@1.9.4` in scratch and extracting `dist/leaflet.js` + `dist/leaflet.css` + `LICENSE`), ensuring zero external CDN JS/CSS dependencies.

- [ ] **Step 4: Implement `eletropostos-card-core.js` and `eletropostos-card.js`**

Implement `eletropostos-card-core.js` with all exported helpers and full `pt-BR`/`en` dictionary.
Implement `eletropostos-card.js` importing `./eletropostos-card-core.js`:
- Shadow DOM Web Component themed with Home Assistant CSS variables (`--ha-card-background`, `--primary-text-color`, `--secondary-text-color`, `--primary-color`, `--divider-color`, `--card-background-color`).
- Header: title, source/radius/count/relative-time subtitle, Lista/Mapa toggle button, Refresh button calling `eletropostos.refresh` with spinner state.
- Status banners when `meta.using_fallback` or `meta.is_stale` is true.
- Quick filter chip bar (`Todos`, `Rápido DC`, `CCS2`, `Tipo 2`, `CHAdeMO`, `GB/T`, `Operacional`, `Grátis`) + sort toggle (`Distância` / `Potência`).
- List view: station cards with status dot, title, distance, operator + address, power badge, connector pills, usage cost (if present), **Google Maps** & **Waze** buttons (`target="_blank" rel="noopener noreferrer"`), and "Mostrar mais" pagination (default `initial_limit: 5`, configurable).
- Map view: lazy-loads `/eletropostos_assets/vendor/leaflet.js` once and injects `/eletropostos_assets/vendor/leaflet.css` into ShadowRoot; renders OSM tiles, blue reference marker, color-coded DivIcon station markers (green DC fast, amber AC, gray non-operational) with popups containing connectors + Google Maps/Waze links, auto-fitting bounds; gracefully falls back to an inline message if Leaflet/tiles cannot load.
- Visual editor (`eletropostos-card-editor`) allowing selection of `entity` (optional), `title`, `initial_limit`, and `default_view` (`list` | `map`).

- [ ] **Step 5: Run JS tests and syntax check**

Run: `node --test tests/test_card_core.mjs; node --check custom_components/eletropostos/frontend/eletropostos-card.js`
Expected: All JS tests PASS and syntax check exits `0`.

- [ ] **Step 6: Commit**

```bash
git add custom_components/eletropostos/frontend/ tests/test_card_core.mjs
git commit -m "feat: add custom:eletropostos-card with quick filters, local Leaflet map, and i18n"
```

---

### Task 8: Documentation (`README.md`) & Full End-to-End Verification

**Files:**
- Create: `README.md`

**Interfaces:**
- Consumes: All files created in Tasks 1–7.
- Produces: Complete user-facing documentation in Portuguese (matching Doug Smart Home style) and verified green test suite.

- [ ] **Step 1: Write `README.md`**

Include:
- Overview and feature highlights (Open Charge Map API v3, `device_tracker`/hybrid location tracking, quick filters, list + map view, Google Maps & Waze routes, native HA Map `geo_location`).
- Prerequisites (Home Assistant `2024.11.0+`, HACS, free Open Charge Map API key with step-by-step instructions to generate one at `openchargemap.org`).
- Installation via HACS (Custom Repository) and manual installation.
- Configuration guide (Config Flow & Options Flow fields and defaults).
- Dashboard setup: adding `custom:eletropostos-card` via UI or YAML (with configuration options table) + optional native Home Assistant Map Card example (`geo_location_sources: ["eletropostos"]`).
- Entities and services reference (`sensor.*_nearby`, `sensor.*_nearest`, `sensor.*_nearest_fast`, `button.*_refresh`, `geo_location.*`, `eletropostos.refresh`) + example automation.

- [ ] **Step 2: Run full verification suite**

Run:
1. `pytest -v`
2. `node --test tests/test_card_core.mjs`
3. `node --check custom_components/eletropostos/frontend/eletropostos-card.js`
4. Validate all JSON files (`hacs.json`, `manifest.json`, `strings.json`, `translations/en.json`, `translations/pt-BR.json`) via Python `json.load`.
Expected: 100% PASS with zero errors or warnings.

- [ ] **Step 3: Commit**

```bash
git add README.md
git commit -m "docs: add README with HACS installation, OCM API key, and dashboard examples"
```
