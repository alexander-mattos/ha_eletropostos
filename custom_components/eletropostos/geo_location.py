"""Ephemeral geo_location platform for plotting EV stations on the native HA Map."""

from __future__ import annotations

from typing import Any

from homeassistant.components.geo_location import GeolocationEvent
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfLength
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import EletropostosCoordinator
from .models import ChargingStation


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up ephemeral geo_location entities when enabled."""
    coordinator: EletropostosCoordinator = hass.data[DOMAIN]["entries"][entry.entry_id]
    if not coordinator.enable_geo_location:
        return

    tracked: dict[int, EletropostosGeolocationEvent] = {}

    @callback
    def _sync_entities() -> None:
        data = coordinator.data
        if data is None:
            return

        stations_by_id = {station.id: station for station in data.stations}
        current_ids = set(stations_by_id.keys())
        tracked_ids = set(tracked.keys())

        # Add newly discovered stations
        new_entities: list[EletropostosGeolocationEvent] = []
        for station_id in sorted(current_ids - tracked_ids):
            entity = EletropostosGeolocationEvent(stations_by_id[station_id])
            tracked[station_id] = entity
            new_entities.append(entity)
        if new_entities:
            async_add_entities(new_entities)

        # Remove stations that left the radius (unless data is stale, which retains stations)
        if not data.is_stale:
            for station_id in list(tracked_ids - current_ids):
                entity = tracked.pop(station_id)
                hass.async_create_task(entity.async_remove(force_remove=True))

        # Update stations still in range
        for station_id in tracked_ids & current_ids:
            entity = tracked[station_id]
            entity.update_station(stations_by_id[station_id])
            entity.async_write_ha_state()

    @callback
    def _cleanup_all() -> None:
        for entity in list(tracked.values()):
            hass.async_create_task(entity.async_remove(force_remove=True))
        tracked.clear()

    entry.async_on_unload(coordinator.async_add_listener(_sync_entities))
    entry.async_on_unload(_cleanup_all)
    _sync_entities()


class EletropostosGeolocationEvent(GeolocationEvent):
    """Ephemeral GeolocationEvent for a single nearby charging station.

    Intentionally leaves unique_id as None so Home Assistant treats it as an
    ephemeral map pin without polluting the persistent Entity Registry.
    """

    _attr_unique_id = None
    _attr_source = DOMAIN
    _attr_unit_of_measurement = UnitOfLength.KILOMETERS

    def __init__(self, station: ChargingStation) -> None:
        self._station = station

    def update_station(self, station: ChargingStation) -> None:
        """Replace backing station snapshot."""
        self._station = station

    @property
    def name(self) -> str:
        return self._station.title

    @property
    def icon(self) -> str:
        return "mdi:ev-station" if self._station.is_fast_dc else "mdi:ev-plug-type2"

    @property
    def distance(self) -> float:
        return round(self._station.distance_km, 1)

    @property
    def latitude(self) -> float:
        return self._station.latitude

    @property
    def longitude(self) -> float:
        return self._station.longitude

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "station_id": self._station.id,
            "operator": self._station.operator,
            "address": self._station.address,
            "max_power_kw": self._station.max_power_kw,
            "connectors_summary": self._station.connectors_summary,
            "is_fast_dc": self._station.is_fast_dc,
            "is_operational": self._station.is_operational,
            "status_code": self._station.status_code,
            "google_maps_url": self._station.google_maps_url,
            "waze_url": self._station.waze_url,
        }
