"""Tests for Eletropostos sensor entities."""

from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from custom_components.eletropostos.const import DOMAIN
from custom_components.eletropostos.coordinator import EletropostosCoordinator
from custom_components.eletropostos.models import ChargingStation, Connector, CoordinatorData
from custom_components.eletropostos.sensor import async_setup_entry


def _make_station(
    station_id: int, dist: float, *, is_fast_dc: bool, power: float, op: bool | None = True
) -> ChargingStation:
    return ChargingStation(
        id=station_id,
        title=f"Posto {station_id}",
        operator="Tupinambá",
        address=f"Rua {station_id}",
        access_comments=None,
        latitude=-23.55 - station_id * 0.001,
        longitude=-46.63,
        distance_km=dist,
        is_operational=op,
        status_code="operational" if op else "unknown",
        status_title="Operational" if op else None,
        usage_cost="R$ 2,00/kWh",
        is_free=False,
        is_membership_required=False,
        max_power_kw=power,
        is_fast_dc=is_fast_dc,
        total_points=2,
        connectors=[
            Connector(
                category="ccs2" if is_fast_dc else "type2",
                raw_title="CCS2" if is_fast_dc else "Type 2",
                power_kw=power,
                current_type="DC" if is_fast_dc else "AC",
                quantity=2,
                is_operational=op,
            )
        ],
        connector_categories=["ccs2" if is_fast_dc else "type2"],
        google_maps_url=f"https://maps.example/{station_id}",
        waze_url=f"https://waze.example/{station_id}",
    )


def _make_coordinator_with_data(stations: list[ChargingStation]) -> tuple[HomeAssistant, ConfigEntry, EletropostosCoordinator]:
    hass = HomeAssistant()
    entry = ConfigEntry(entry_id="entry_abc", title="Meu Carro", data={})
    coordinator = EletropostosCoordinator(hass, entry, None)  # type: ignore[arg-type]
    coordinator.data = CoordinatorData(
        stations=stations,
        reference_lat=-23.5505,
        reference_lon=-46.6333,
        source_label="Meu Carro",
        source_entity="device_tracker.meu_carro",
        location_mode="entity",
        using_fallback=False,
        radius_km=15.0,
        last_updated="2026-12-27T15:00:00+00:00",
        is_stale=False,
        last_error=None,
    )
    hass.data.setdefault(DOMAIN, {}).setdefault("entries", {})[entry.entry_id] = coordinator
    return hass, entry, coordinator


async def test_nearby_sensor_value_and_lean_attributes() -> None:
    stations = [
        _make_station(1, 0.84, is_fast_dc=False, power=22.0),
        _make_station(2, 1.52, is_fast_dc=True, power=120.0),
        _make_station(3, 2.30, is_fast_dc=False, power=7.4, op=None),
        _make_station(4, 3.10, is_fast_dc=True, power=60.0),
    ]
    hass, entry, _ = _make_coordinator_with_data(stations)
    added: list = []
    await async_setup_entry(hass, entry, added.extend)

    nearby = next(e for e in added if e.translation_key == "nearby")
    assert nearby.native_value == 4
    attrs = nearby.extra_state_attributes
    assert attrs["entry_id"] == "entry_abc"
    assert attrs["operational_count"] == 3
    assert attrs["fast_dc_count"] == 2
    assert attrs["is_stale"] is False
    assert attrs["last_error"] is None
    assert len(attrs["top_3"]) == 3
    assert "stations" not in attrs


async def test_nearest_and_nearest_fast_sensors() -> None:
    stations = [
        _make_station(1, 0.84, is_fast_dc=False, power=22.0),
        _make_station(2, 1.56, is_fast_dc=True, power=120.0),
    ]
    hass, entry, coordinator = _make_coordinator_with_data(stations)
    added: list = []
    await async_setup_entry(hass, entry, added.extend)

    nearest = next(e for e in added if e.translation_key == "nearest")
    assert nearest.device_class == SensorDeviceClass.DISTANCE
    assert nearest.native_unit_of_measurement == "km"
    assert nearest.native_value == 0.8
    assert nearest.extra_state_attributes["station_id"] == 1
    assert nearest.extra_state_attributes["google_maps_url"] == "https://maps.example/1"
    assert nearest.extra_state_attributes["waze_url"] == "https://waze.example/1"

    nearest_fast = next(e for e in added if e.translation_key == "nearest_fast")
    assert nearest_fast.native_value == 1.6
    assert nearest_fast.extra_state_attributes["station_id"] == 2
    assert nearest_fast.extra_state_attributes["max_power_kw"] == 120.0

    # When no fast DC stations exist, nearest_fast returns None
    coordinator.data = CoordinatorData(
        stations=[_make_station(1, 0.84, is_fast_dc=False, power=22.0)],
        reference_lat=-23.55,
        reference_lon=-46.63,
        source_label="Meu Carro",
        source_entity="device_tracker.meu_carro",
        location_mode="entity",
        using_fallback=False,
        radius_km=15.0,
        last_updated="2026-12-27T15:01:00+00:00",
    )
    assert nearest_fast.native_value is None
    assert nearest_fast.extra_state_attributes == {}


async def test_sensors_share_device_info_and_use_has_entity_name() -> None:
    hass, entry, _ = _make_coordinator_with_data([_make_station(1, 1.0, is_fast_dc=True, power=60.0)])
    added: list = []
    await async_setup_entry(hass, entry, added.extend)

    assert len(added) == 3
    for entity in added:
        assert entity.has_entity_name is True
        assert entity.device_info.identifiers == {(DOMAIN, "entry_abc")}
