"""Tests for EletropostosCoordinator location tracking, debounce, and resilience."""

from __future__ import annotations

from typing import Any

import pytest
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant, State
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import UpdateFailed

from custom_components.eletropostos.api import (
    OpenChargeMapAuthError,
    OpenChargeMapConnectionError,
    OpenChargeMapRateLimitError,
)
from custom_components.eletropostos.const import (
    CONF_API_KEY,
    CONF_ENABLE_GEO_LOCATION,
    CONF_LATITUDE,
    CONF_LOCATION_MODE,
    CONF_LONGITUDE,
    CONF_MAX_RESULTS,
    CONF_MIN_DISTANCE_M,
    CONF_RADIUS_KM,
    CONF_SCAN_INTERVAL_MIN,
    CONF_TRACKER_ENTITY,
    LOCATION_MODE_ENTITY,
    LOCATION_MODE_HOME,
    LOCATION_MODE_MANUAL,
)
from custom_components.eletropostos.coordinator import EletropostosCoordinator
from custom_components.eletropostos.models import ChargingStation


def _station(station_id: int, dist: float = 1.0) -> ChargingStation:
    return ChargingStation(
        id=station_id,
        title=f"Station {station_id}",
        operator="Op",
        address="Rua A",
        access_comments=None,
        latitude=-23.55,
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
        google_maps_url="https://maps.example",
        waze_url="https://waze.example",
    )


class FakeClient:
    def __init__(self, stations: list[ChargingStation] | None = None, error: Exception | None = None) -> None:
        self.stations = stations if stations is not None else [_station(1)]
        self.error = error
        self.calls: list[tuple[float, float, float, int]] = []

    async def async_get_nearby_stations(
        self, latitude: float, longitude: float, radius_km: float, max_results: int
    ) -> list[ChargingStation]:
        self.calls.append((latitude, longitude, radius_km, max_results))
        if self.error is not None:
            raise self.error
        return list(self.stations)


class FakeClock:
    def __init__(self, initial: float = 1000.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now


def _make_entry(**overrides: Any) -> ConfigEntry:
    data = {
        CONF_API_KEY: "test-key",
        CONF_LOCATION_MODE: LOCATION_MODE_ENTITY,
        CONF_TRACKER_ENTITY: "device_tracker.meu_carro",
        CONF_RADIUS_KM: 15,
        CONF_MAX_RESULTS: 25,
        CONF_MIN_DISTANCE_M: 500,
        CONF_SCAN_INTERVAL_MIN: 30,
        CONF_ENABLE_GEO_LOCATION: True,
    }
    data.update(overrides)
    return ConfigEntry(entry_id="entry_1", title="Eletropostos", data=data)


async def test_entity_mode_resolves_tracker_coords() -> None:
    hass = HomeAssistant()
    hass.states.async_set(
        "device_tracker.meu_carro",
        "not_home",
        {"latitude": -23.5614, "longitude": -46.6559, "friendly_name": "Meu Carro"},
    )
    client = FakeClient()
    coordinator = EletropostosCoordinator(hass, _make_entry(), client)  # type: ignore[arg-type]

    data = await coordinator._async_update_data()

    assert len(client.calls) == 1
    assert client.calls[0][:2] == (-23.5614, -46.6559)
    assert data.using_fallback is False
    assert data.source_label == "Meu Carro"
    assert data.is_stale is False
    assert data.last_error is None
    assert len(data.stations) == 1


async def test_entity_mode_fallback_to_zone_home() -> None:
    hass = HomeAssistant()
    hass.states.async_set("device_tracker.meu_carro", "unavailable", {})
    hass.states.async_set(
        "zone.home",
        "0",
        {"latitude": -23.5505, "longitude": -46.6333, "friendly_name": "Casa"},
    )
    client = FakeClient()
    coordinator = EletropostosCoordinator(hass, _make_entry(), client)  # type: ignore[arg-type]

    data = await coordinator._async_update_data()

    assert client.calls[0][:2] == (-23.5505, -46.6333)
    assert data.using_fallback is True
    assert data.source_label == "Casa"


async def test_home_and_manual_modes() -> None:
    hass = HomeAssistant()
    hass.states.async_set(
        "zone.home", "0", {"latitude": -22.90, "longitude": -43.17, "friendly_name": "Rio Home"}
    )
    client_home = FakeClient()
    coord_home = EletropostosCoordinator(
        hass, _make_entry(**{CONF_LOCATION_MODE: LOCATION_MODE_HOME}), client_home  # type: ignore[arg-type]
    )
    data_home = await coord_home._async_update_data()
    assert data_home.reference_lat == -22.90
    assert data_home.using_fallback is False

    client_manual = FakeClient()
    coord_manual = EletropostosCoordinator(
        hass,
        _make_entry(
            **{
                CONF_LOCATION_MODE: LOCATION_MODE_MANUAL,
                CONF_LATITUDE: -25.4284,
                CONF_LONGITUDE: -49.2733,
            }
        ),
        client_manual,  # type: ignore[arg-type]
    )
    data_manual = await coord_manual._async_update_data()
    assert (data_manual.reference_lat, data_manual.reference_lon) == (-25.4284, -49.2733)
    assert data_manual.using_fallback is False


async def test_tracker_move_below_min_distance_does_not_refresh() -> None:
    hass = HomeAssistant()
    hass.states.async_set(
        "device_tracker.meu_carro",
        "not_home",
        {"latitude": -23.5505, "longitude": -46.6333, "friendly_name": "Meu Carro"},
    )
    clock = FakeClock(1000.0)
    client = FakeClient()
    coordinator = EletropostosCoordinator(
        hass, _make_entry(), client, time_fn=clock  # type: ignore[arg-type]
    )
    await coordinator.async_refresh()
    coordinator.async_start_tracking()

    clock.now += 120.0
    # ~150m north (< 500m threshold)
    new_state = State(
        "device_tracker.meu_carro",
        "not_home",
        {"latitude": -23.5491, "longitude": -46.6333, "friendly_name": "Meu Carro"},
    )
    hass.states.async_set(new_state.entity_id, new_state.state, new_state.attributes)
    for listener in list(hass._state_listeners["device_tracker.meu_carro"]):
        listener(Event("state_changed", {"new_state": new_state}))
    await hass.async_block_till_done()

    assert len(client.calls) == 1
    assert hass._scheduled_callbacks == []
    coordinator.async_stop_tracking()


async def test_tracker_move_above_min_distance_refreshes_after_cooldown() -> None:
    hass = HomeAssistant()
    hass.states.async_set(
        "device_tracker.meu_carro",
        "not_home",
        {"latitude": -23.5505, "longitude": -46.6333, "friendly_name": "Meu Carro"},
    )
    clock = FakeClock(1000.0)
    client = FakeClient()
    coordinator = EletropostosCoordinator(
        hass, _make_entry(), client, time_fn=clock  # type: ignore[arg-type]
    )
    await coordinator.async_refresh()
    coordinator.async_start_tracking()

    clock.now += 65.0
    # ~1.1km north (> 500m threshold)
    new_state = State(
        "device_tracker.meu_carro",
        "not_home",
        {"latitude": -23.5405, "longitude": -46.6333, "friendly_name": "Meu Carro"},
    )
    hass.states.async_set(new_state.entity_id, new_state.state, new_state.attributes)
    for listener in list(hass._state_listeners["device_tracker.meu_carro"]):
        listener(Event("state_changed", {"new_state": new_state}))
    await hass.async_block_till_done()

    assert len(client.calls) == 2
    assert client.calls[-1][:2] == (-23.5405, -46.6333)
    coordinator.async_stop_tracking()


async def test_rapid_highway_moves_trigger_single_trailing_refresh() -> None:
    """Review Focus #3: rapid moves inside 60s cooldown fire one trailing refresh with latest coords."""
    hass = HomeAssistant()
    hass.states.async_set(
        "device_tracker.meu_carro",
        "not_home",
        {"latitude": -23.5505, "longitude": -46.6333, "friendly_name": "Meu Carro"},
    )
    clock = FakeClock(1000.0)
    client = FakeClient()
    coordinator = EletropostosCoordinator(
        hass, _make_entry(), client, time_fn=clock  # type: ignore[arg-type]
    )
    await coordinator.async_refresh()
    coordinator.async_start_tracking()

    # Move 1 km at t=10s (inside 60s cooldown)
    clock.now = 1010.0
    state_1 = State(
        "device_tracker.meu_carro",
        "not_home",
        {"latitude": -23.5415, "longitude": -46.6333, "friendly_name": "Meu Carro"},
    )
    hass.states.async_set(state_1.entity_id, state_1.state, state_1.attributes)
    for listener in list(hass._state_listeners["device_tracker.meu_carro"]):
        listener(Event("state_changed", {"new_state": state_1}))
    await hass.async_block_till_done()

    # Move another 1 km at t=25s (still inside 60s cooldown)
    clock.now = 1025.0
    state_2 = State(
        "device_tracker.meu_carro",
        "not_home",
        {"latitude": -23.5325, "longitude": -46.6333, "friendly_name": "Meu Carro"},
    )
    hass.states.async_set(state_2.entity_id, state_2.state, state_2.attributes)
    for listener in list(hass._state_listeners["device_tracker.meu_carro"]):
        listener(Event("state_changed", {"new_state": state_2}))
    await hass.async_block_till_done()

    # No extra API call yet, exactly ONE trailing callback scheduled (~50s remaining from t=10s)
    assert len(client.calls) == 1
    assert len(hass._scheduled_callbacks) == 1
    delay, trailing_cb = hass._scheduled_callbacks[0]
    assert 49.0 <= delay <= 51.0

    # Fire trailing callback at cooldown expiry (t=1060s)
    clock.now = 1060.0
    trailing_cb(None)
    await hass.async_block_till_done()

    assert len(client.calls) == 2
    # Must query using latest t=25s coordinates
    assert client.calls[-1][:2] == (-23.5325, -46.6333)
    coordinator.async_stop_tracking()


@pytest.mark.parametrize(
    "error",
    [
        OpenChargeMapConnectionError("timeout"),
        OpenChargeMapRateLimitError("429", retry_after=30),
    ],
)
async def test_transient_api_error_retains_last_valid_data_as_stale(error: Exception) -> None:
    hass = HomeAssistant()
    hass.states.async_set(
        "device_tracker.meu_carro",
        "not_home",
        {"latitude": -23.5505, "longitude": -46.6333, "friendly_name": "Meu Carro"},
    )
    client = FakeClient(stations=[_station(42)])
    coordinator = EletropostosCoordinator(hass, _make_entry(), client)  # type: ignore[arg-type]
    await coordinator.async_refresh()
    assert coordinator.data is not None
    assert coordinator.data.is_stale is False

    # Next refresh hits transient error -> keeps station 42, marks stale
    client.error = error
    await coordinator.async_refresh()
    assert coordinator.last_update_success is True
    assert coordinator.data is not None
    assert coordinator.data.is_stale is True
    assert coordinator.data.last_error is not None
    assert [s.id for s in coordinator.data.stations] == [42]

    # Recovery clears stale flag
    client.error = None
    await coordinator.async_refresh()
    assert coordinator.data.is_stale is False
    assert coordinator.data.last_error is None


async def test_initial_api_error_raises_update_failed() -> None:
    hass = HomeAssistant()
    hass.states.async_set(
        "device_tracker.meu_carro",
        "not_home",
        {"latitude": -23.5505, "longitude": -46.6333, "friendly_name": "Meu Carro"},
    )
    client = FakeClient(error=OpenChargeMapConnectionError("down"))
    coordinator = EletropostosCoordinator(hass, _make_entry(), client)  # type: ignore[arg-type]

    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()


async def test_auth_error_always_raises_config_entry_auth_failed() -> None:
    hass = HomeAssistant()
    hass.states.async_set(
        "device_tracker.meu_carro",
        "not_home",
        {"latitude": -23.5505, "longitude": -46.6333, "friendly_name": "Meu Carro"},
    )
    client = FakeClient(stations=[_station(1)])
    coordinator = EletropostosCoordinator(hass, _make_entry(), client)  # type: ignore[arg-type]
    await coordinator.async_refresh()

    client.error = OpenChargeMapAuthError("invalid key")
    with pytest.raises(ConfigEntryAuthFailed):
        await coordinator.async_refresh()


async def test_manual_refresh_rate_limit_10s() -> None:
    hass = HomeAssistant()
    hass.states.async_set(
        "device_tracker.meu_carro",
        "not_home",
        {"latitude": -23.5505, "longitude": -46.6333, "friendly_name": "Meu Carro"},
    )
    clock = FakeClock(1000.0)
    client = FakeClient()
    coordinator = EletropostosCoordinator(
        hass, _make_entry(), client, time_fn=clock  # type: ignore[arg-type]
    )

    assert await coordinator.async_manual_refresh() is True
    assert len(client.calls) == 1

    clock.now += 5.0
    assert await coordinator.async_manual_refresh() is False
    assert len(client.calls) == 1

    clock.now += 6.0
    assert await coordinator.async_manual_refresh() is True
    assert len(client.calls) == 2
