"""Location-aware DataUpdateCoordinator for Eletropostos Próximos."""

from __future__ import annotations

from datetime import timedelta
import logging
import time
from typing import Any, Callable

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    ATTR_FRIENDLY_NAME,
    ATTR_LATITUDE,
    ATTR_LONGITUDE,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.event import async_call_later, async_track_state_change_event
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    OpenChargeMapAuthError,
    OpenChargeMapClient,
    OpenChargeMapConnectionError,
    OpenChargeMapRateLimitError,
)
from .const import (
    CONF_ENABLE_GEO_LOCATION,
    CONF_LATITUDE,
    CONF_LOCATION_MODE,
    CONF_LONGITUDE,
    CONF_MAX_RESULTS,
    CONF_MIN_DISTANCE_M,
    CONF_RADIUS_KM,
    CONF_SCAN_INTERVAL_MIN,
    CONF_TRACKER_ENTITY,
    COOLDOWN_SECONDS,
    DEFAULT_ENABLE_GEO_LOCATION,
    DEFAULT_LOCATION_MODE,
    DEFAULT_MAX_RESULTS,
    DEFAULT_MIN_DISTANCE_M,
    DEFAULT_RADIUS_KM,
    DEFAULT_SCAN_INTERVAL_MIN,
    DOMAIN,
    LOCATION_MODE_ENTITY,
    LOCATION_MODE_HOME,
    LOCATION_MODE_MANUAL,
    MANUAL_REFRESH_COOLDOWN_SECONDS,
)
from .models import CoordinatorData, haversine_km

_LOGGER = logging.getLogger(__name__)


class EletropostosCoordinator(DataUpdateCoordinator[CoordinatorData]):
    """Coordinator managing Open Charge Map queries and tracker movement debounce."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: OpenChargeMapClient,
        *,
        time_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self._entry = entry
        self._client = client
        self._time_fn = time_fn
        self._unsub_tracker: Callable[[], None] | None = None
        self._cancel_trailing: Callable[[], None] | None = None
        self._last_query_monotonic: float | None = None
        self._last_manual_monotonic: float | None = None
        self._last_query_coords: tuple[float, float] | None = None

        scan_minutes = self._get_option(CONF_SCAN_INTERVAL_MIN, DEFAULT_SCAN_INTERVAL_MIN)
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{entry.entry_id}",
            update_interval=timedelta(minutes=int(scan_minutes)),
            config_entry=entry,
        )

    def _get_option(self, key: str, default: Any = None) -> Any:
        if key in self._entry.options:
            return self._entry.options[key]
        return self._entry.data.get(key, default)

    @property
    def location_mode(self) -> str:
        return str(self._get_option(CONF_LOCATION_MODE, DEFAULT_LOCATION_MODE))

    @property
    def tracker_entity(self) -> str | None:
        val = self._get_option(CONF_TRACKER_ENTITY)
        return str(val) if val else None

    @property
    def radius_km(self) -> float:
        return float(self._get_option(CONF_RADIUS_KM, DEFAULT_RADIUS_KM))

    @property
    def max_results(self) -> int:
        return int(self._get_option(CONF_MAX_RESULTS, DEFAULT_MAX_RESULTS))

    @property
    def min_distance_m(self) -> float:
        return float(self._get_option(CONF_MIN_DISTANCE_M, DEFAULT_MIN_DISTANCE_M))

    @property
    def enable_geo_location(self) -> bool:
        return bool(self._get_option(CONF_ENABLE_GEO_LOCATION, DEFAULT_ENABLE_GEO_LOCATION))

    def async_start_tracking(self) -> None:
        """Start listening to configured device_tracker/person state changes."""
        self.async_stop_tracking()
        if self.location_mode != LOCATION_MODE_ENTITY or not self.tracker_entity:
            return
        self._unsub_tracker = async_track_state_change_event(
            self.hass,
            [self.tracker_entity],
            self._handle_tracker_state_change,
        )

    def async_stop_tracking(self) -> None:
        """Stop tracker listener and cancel any pending trailing refresh timer."""
        if self._unsub_tracker is not None:
            self._unsub_tracker()
            self._unsub_tracker = None
        if self._cancel_trailing is not None:
            self._cancel_trailing()
            self._cancel_trailing = None

    @callback
    def _handle_tracker_state_change(self, event: Event) -> None:
        new_state = event.data.get("new_state")
        if new_state is None or new_state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return
        lat = _extract_coord(new_state.attributes.get(ATTR_LATITUDE))
        lon = _extract_coord(new_state.attributes.get(ATTR_LONGITUDE))
        if lat is None or lon is None:
            return

        if self._last_query_coords is not None:
            moved_m = haversine_km(
                self._last_query_coords[0], self._last_query_coords[1], lat, lon
            ) * 1000.0
            if moved_m < self.min_distance_m:
                return

        now = self._time_fn()
        if self._last_query_monotonic is not None:
            elapsed = now - self._last_query_monotonic
            if elapsed < COOLDOWN_SECONDS:
                if self._cancel_trailing is None:
                    remaining = max(0.1, COOLDOWN_SECONDS - elapsed)
                    self._cancel_trailing = async_call_later(
                        self.hass,
                        remaining,
                        self._handle_trailing_refresh,
                    )
                return

        self._cancel_pending_trailing()
        self.hass.async_create_task(self.async_request_refresh())

    @callback
    def _handle_trailing_refresh(self, _now: Any) -> None:
        self._cancel_trailing = None
        self.hass.async_create_task(self.async_request_refresh())

    def _cancel_pending_trailing(self) -> None:
        if self._cancel_trailing is not None:
            self._cancel_trailing()
            self._cancel_trailing = None

    async def async_manual_refresh(self) -> bool:
        """Trigger an immediate refresh respecting the 10-second protection guard."""
        now = self._time_fn()
        if (
            self._last_manual_monotonic is not None
            and (now - self._last_manual_monotonic) < MANUAL_REFRESH_COOLDOWN_SECONDS
        ):
            return False
        self._last_manual_monotonic = now
        self._cancel_pending_trailing()
        await self.async_refresh()
        return True

    def _resolve_home_coords(self) -> tuple[float, float, str] | None:
        zone_home = self.hass.states.get("zone.home")
        if zone_home is not None:
            lat = _extract_coord(zone_home.attributes.get(ATTR_LATITUDE))
            lon = _extract_coord(zone_home.attributes.get(ATTR_LONGITUDE))
            if lat is not None and lon is not None:
                label = str(zone_home.attributes.get(ATTR_FRIENDLY_NAME) or "Home")
                return lat, lon, label

        cfg_lat = _extract_coord(getattr(self.hass.config, "latitude", None))
        cfg_lon = _extract_coord(getattr(self.hass.config, "longitude", None))
        if cfg_lat is not None and cfg_lon is not None:
            label = str(getattr(self.hass.config, "location_name", None) or "Home")
            return cfg_lat, cfg_lon, label
        return None

    def _resolve_reference_location(self) -> tuple[float, float, str, str | None, bool]:
        """Return (lat, lon, source_label, source_entity, using_fallback)."""
        mode = self.location_mode

        if mode == LOCATION_MODE_MANUAL:
            lat = _extract_coord(self._get_option(CONF_LATITUDE))
            lon = _extract_coord(self._get_option(CONF_LONGITUDE))
            if lat is None or lon is None:
                raise UpdateFailed("Manual coordinates are not configured or invalid")
            return lat, lon, f"{lat:.4f}, {lon:.4f}", None, False

        if mode == LOCATION_MODE_HOME:
            home = self._resolve_home_coords()
            if home is None:
                raise UpdateFailed("Home location coordinates are not available")
            return home[0], home[1], home[2], "zone.home", False

        # LOCATION_MODE_ENTITY (with fallback to zone.home)
        entity_id = self.tracker_entity
        if entity_id:
            state = self.hass.states.get(entity_id)
            if state is not None and state.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN):
                lat = _extract_coord(state.attributes.get(ATTR_LATITUDE))
                lon = _extract_coord(state.attributes.get(ATTR_LONGITUDE))
                if lat is not None and lon is not None:
                    label = str(state.attributes.get(ATTR_FRIENDLY_NAME) or entity_id)
                    return lat, lon, label, entity_id, False

        home = self._resolve_home_coords()
        if home is not None:
            return home[0], home[1], home[2], entity_id, True

        raise UpdateFailed(
            f"Tracker entity '{entity_id}' has no coordinates and no home fallback is available"
        )

    async def _async_update_data(self) -> CoordinatorData:
        """Fetch nearby EV stations around the resolved reference coordinates."""
        try:
            lat, lon, source_label, source_entity, using_fallback = (
                self._resolve_reference_location()
            )
        except UpdateFailed as err:
            if self.data is not None:
                _LOGGER.warning("Failed to resolve location, keeping cached stations: %s", err)
                return self.data.with_stale_error(str(err))
            raise

        try:
            stations = await self._client.async_get_nearby_stations(
                latitude=lat,
                longitude=lon,
                radius_km=self.radius_km,
                max_results=self.max_results,
            )
        except OpenChargeMapAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except (OpenChargeMapConnectionError, OpenChargeMapRateLimitError) as err:
            if self.data is not None:
                _LOGGER.warning(
                    "Transient Open Charge Map error, keeping cached stations: %s", err
                )
                return self.data.with_stale_error(str(err))
            raise UpdateFailed(str(err)) from err

        self._last_query_monotonic = self._time_fn()
        self._last_query_coords = (lat, lon)

        return CoordinatorData(
            stations=stations,
            reference_lat=lat,
            reference_lon=lon,
            source_label=source_label,
            source_entity=source_entity,
            location_mode=self.location_mode,
            using_fallback=using_fallback,
            radius_km=self.radius_km,
            last_updated=dt_util.utcnow().isoformat(),
            is_stale=False,
            last_error=None,
        )


def _extract_coord(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
