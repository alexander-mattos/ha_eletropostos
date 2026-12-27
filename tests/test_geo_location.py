"""Tests for ephemeral Eletropostos geo_location entities."""

from __future__ import annotations

import pytest
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from custom_components.eletropostos.const import CONF_ENABLE_GEO_LOCATION, DOMAIN
from custom_components.eletropostos.coordinator import EletropostosCoordinator
from custom_components.eletropostos.geo_location import async_setup_entry
from custom_components.eletropostos.models import ChargingStation, CoordinatorData


def _station(station_id: int, dist: float) -> ChargingStation:
    return ChargingStation(
        id=station_id,
        title=f"Eletroposto {station_id}",
        operator="Shell",
        address="Av. Central",
        access_comments=None,
        latitude=-23.55 - station_id * 0.001,
        longitude=-46.63,
        distance_km=dist,
        is_operational=True,
        status_code="operational",
        status_title="Operational",
        usage_cost=None,
        is_free=False,
        is_membership_required=False,
        max_power_kw=120.0,
        is_fast_dc=True,
        total_points=2,
        google_maps_url=f"https://maps.example/{station_id}",
        waze_url=f"https://waze.example/{station_id}",
    )


def _data(stations: list[ChargingStation], *, is_stale: bool = False) -> CoordinatorData:
    return CoordinatorData(
        stations=stations,
        reference_lat=-23.55,
        reference_lon=-46.63,
        source_label="Carro",
        source_entity="device_tracker.carro",
        location_mode="entity",
        using_fallback=False,
        radius_km=15.0,
        last_updated="2026-12-27T15:00:00+00:00",
        is_stale=is_stale,
    )


async def test_geo_location_adds_updates_and_force_removes_stale_stations() -> None:
    hass = HomeAssistant()
    entry = ConfigEntry(
        entry_id="e_geo", title="Carro", data={CONF_ENABLE_GEO_LOCATION: True}
    )
    coordinator = EletropostosCoordinator(hass, entry, None)  # type: ignore[arg-type]
    coordinator.data = _data([_station(10, 1.2), _station(20, 2.5)])
    hass.data.setdefault(DOMAIN, {}).setdefault("entries", {})[entry.entry_id] = coordinator

    added: list = []
    await async_setup_entry(hass, entry, added.extend)

    assert len(added) == 2
    by_name = {e.name: e for e in added}
    e10 = by_name["Eletroposto 10"]
    assert e10.unique_id is None
    assert e10.source == DOMAIN
    assert e10.distance == 1.2
    assert e10.latitude == pytest.approx(-23.56)

    # Update: station 10 leaves range, station 20 stays, station 30 enters
    coordinator.data = _data([_station(20, 1.8), _station(30, 0.9)])
    coordinator.async_update_listeners()
    await hass.async_block_till_done()

    assert e10._removed_with_force is True
    assert len(added) == 3
    e20 = by_name["Eletroposto 20"]
    assert e20.distance == 1.8
    assert e20._state_written_count >= 1
    assert any(e.name == "Eletroposto 30" for e in added)


async def test_geo_location_retains_entities_when_data_is_stale() -> None:
    hass = HomeAssistant()
    entry = ConfigEntry(
        entry_id="e_geo_stale", title="Carro", data={CONF_ENABLE_GEO_LOCATION: True}
    )
    coordinator = EletropostosCoordinator(hass, entry, None)  # type: ignore[arg-type]
    coordinator.data = _data([_station(10, 1.2)])
    hass.data.setdefault(DOMAIN, {}).setdefault("entries", {})[entry.entry_id] = coordinator

    added: list = []
    await async_setup_entry(hass, entry, added.extend)
    assert len(added) == 1

    coordinator.data = coordinator.data.with_stale_error("timeout")
    coordinator.async_update_listeners()
    await hass.async_block_till_done()

    assert added[0]._removed_with_force is None


async def test_geo_location_disabled_creates_no_entities() -> None:
    hass = HomeAssistant()
    entry = ConfigEntry(
        entry_id="e_geo_off", title="Carro", data={CONF_ENABLE_GEO_LOCATION: False}
    )
    coordinator = EletropostosCoordinator(hass, entry, None)  # type: ignore[arg-type]
    coordinator.data = _data([_station(10, 1.2)])
    hass.data.setdefault(DOMAIN, {}).setdefault("entries", {})[entry.entry_id] = coordinator

    added: list = []
    await async_setup_entry(hass, entry, added.extend)
    assert added == []
