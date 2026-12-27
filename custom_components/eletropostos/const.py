"""Constants for the Eletropostos Próximos integration."""

from __future__ import annotations

DOMAIN = "eletropostos"
VERSION = "1.0.0"

OCM_API_URL = "https://api.openchargemap.io/v3/poi/"
OCM_USER_AGENT = f"ha-eletropostos/{VERSION}"

STATIC_URL_PATH = "/eletropostos_assets"
CARD_JS_URL = f"{STATIC_URL_PATH}/eletropostos-card.js"
WS_GET_STATIONS = f"{DOMAIN}/get_stations"
SERVICE_REFRESH = "refresh"

PLATFORMS: list[str] = ["sensor", "button", "geo_location"]

# Configuration keys
CONF_API_KEY = "api_key"
CONF_NAME = "name"
CONF_LOCATION_MODE = "location_mode"
CONF_TRACKER_ENTITY = "tracker_entity"
CONF_LATITUDE = "latitude"
CONF_LONGITUDE = "longitude"
CONF_RADIUS_KM = "radius_km"
CONF_MAX_RESULTS = "max_results"
CONF_MIN_DISTANCE_M = "min_distance_m"
CONF_SCAN_INTERVAL_MIN = "scan_interval_min"
CONF_ENABLE_GEO_LOCATION = "enable_geo_location"

# Location modes
LOCATION_MODE_ENTITY = "entity"
LOCATION_MODE_HOME = "home"
LOCATION_MODE_MANUAL = "manual"
LOCATION_MODES = [LOCATION_MODE_ENTITY, LOCATION_MODE_HOME, LOCATION_MODE_MANUAL]

# Defaults and bounds
DEFAULT_NAME = "Eletropostos"
DEFAULT_LOCATION_MODE = LOCATION_MODE_ENTITY
DEFAULT_RADIUS_KM = 15
MIN_RADIUS_KM = 1
MAX_RADIUS_KM = 100

DEFAULT_MAX_RESULTS = 25
MIN_MAX_RESULTS = 5
MAX_MAX_RESULTS = 50

DEFAULT_MIN_DISTANCE_M = 500
MIN_MIN_DISTANCE_M = 100
MAX_MIN_DISTANCE_M = 5000

DEFAULT_SCAN_INTERVAL_MIN = 30
MIN_SCAN_INTERVAL_MIN = 5
MAX_SCAN_INTERVAL_MIN = 360

DEFAULT_ENABLE_GEO_LOCATION = True

# Cooldowns & classification thresholds
COOLDOWN_SECONDS = 60
MANUAL_REFRESH_COOLDOWN_SECONDS = 10
FAST_DC_MIN_KW = 50.0
OCM_FAST_LEVEL_ID = 3
OCM_DC_CURRENT_TYPE_ID = 30
OCM_AC_CURRENT_TYPE_IDS = {10, 20}

# Fallback validation coordinates (Sao Paulo) when HA has no home coords configured
FALLBACK_VALIDATION_LAT = -23.5505
FALLBACK_VALIDATION_LON = -46.6333

# Open Charge Map ConnectionTypeID -> normalized category
OCM_CONNECTION_CATEGORY_MAP: dict[int, str] = {
    33: "ccs2",      # CCS (Type 2)
    25: "type2",     # Type 2 (Socket Only)
    1036: "type2",   # Type 2 (Tethered Connector)
    2: "chademo",    # CHAdeMO
    1038: "gbt",     # GB-T AC Socket
    1039: "gbt",     # GB-T AC Tethered
    1040: "gbt",     # GB-T DC
    1: "type1",      # Type 1 (J1772)
    32: "type1",     # CCS (Type 1)
}
