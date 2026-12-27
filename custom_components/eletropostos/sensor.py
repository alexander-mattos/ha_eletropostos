"""Sensor platform for Eletropostos Próximos."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfLength
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import EletropostosCoordinator
from .models import ChargingStation


def build_device_info(entry: ConfigEntry) -> DeviceInfo:
    """Build shared DeviceInfo for an Eletropostos config entry."""
    return DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        name=entry.title,
        manufacturer="Open Charge Map",
        model="EV Charging Stations",
        entry_type=DeviceEntryType.SERVICE,
    )


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Eletropostos sensor entities."""
    coordinator: EletropostosCoordinator = hass.data[DOMAIN]["entries"][entry.entry_id]
    async_add_entities(
        [
            EletropostosNearbySensor(coordinator, entry),
            EletropostosNearestSensor(coordinator, entry),
            EletropostosNearestFastSensor(coordinator, entry),
        ]
    )


class _EletropostosBaseSensor(CoordinatorEntity[EletropostosCoordinator], SensorEntity):
    """Base sensor for Eletropostos Próximos."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: EletropostosCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._attr_device_info = build_device_info(entry)


class EletropostosNearbySensor(_EletropostosBaseSensor):
    """Count of nearby EV charging stations with lean summary attributes."""

    _attr_translation_key = "nearby"
    _attr_icon = "mdi:ev-station"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: EletropostosCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_nearby"

    @property
    def native_value(self) -> int | None:
        if self.coordinator.data is None:
            return None
        return len(self.coordinator.data.stations)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data
        if data is None:
            return {"entry_id": self._entry.entry_id}
        operational_count = sum(1 for s in data.stations if s.is_operational is True)
        fast_dc_count = sum(1 for s in data.stations if s.is_fast_dc)
        return {
            "entry_id": self._entry.entry_id,
            "location_mode": data.location_mode,
            "source_entity": data.source_entity,
            "source_label": data.source_label,
            "using_fallback": data.using_fallback,
            "is_stale": data.is_stale,
            "last_error": data.last_error,
            "reference_lat": data.reference_lat,
            "reference_lon": data.reference_lon,
            "radius_km": data.radius_km,
            "operational_count": operational_count,
            "fast_dc_count": fast_dc_count,
            "last_updated": data.last_updated,
            "top_3": [s.to_summary_dict() for s in data.stations[:3]],
        }


def _station_attributes(station: ChargingStation | None) -> dict[str, Any]:
    if station is None:
        return {}
    return {
        "station_id": station.id,
        "name": station.title,
        "operator": station.operator,
        "address": station.address,
        "max_power_kw": station.max_power_kw,
        "is_fast_dc": station.is_fast_dc,
        "connectors_summary": station.connectors_summary,
        "is_operational": station.is_operational,
        "status_code": station.status_code,
        "usage_cost": station.usage_cost,
        "latitude": station.latitude,
        "longitude": station.longitude,
        "google_maps_url": station.google_maps_url,
        "waze_url": station.waze_url,
    }


class EletropostosNearestSensor(_EletropostosBaseSensor):
    """Distance to the nearest EV charging station."""

    _attr_translation_key = "nearest"
    _attr_icon = "mdi:map-marker-distance"
    _attr_device_class = SensorDeviceClass.DISTANCE
    _attr_native_unit_of_measurement = UnitOfLength.KILOMETERS

    def __init__(self, coordinator: EletropostosCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_nearest"

    def _target_station(self) -> ChargingStation | None:
        data = self.coordinator.data
        if data is None or not data.stations:
            return None
        return data.stations[0]

    @property
    def native_value(self) -> float | None:
        station = self._target_station()
        return round(station.distance_km, 1) if station is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return _station_attributes(self._target_station())


class EletropostosNearestFastSensor(EletropostosNearestSensor):
    """Distance to the nearest fast DC EV charging station."""

    _attr_translation_key = "nearest_fast"
    _attr_icon = "mdi:flash"

    def __init__(self, coordinator: EletropostosCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_nearest_fast"

    def _target_station(self) -> ChargingStation | None:
        data = self.coordinator.data
        if data is None:
            return None
        for station in data.stations:
            if station.is_fast_dc:
                return station
        return None
