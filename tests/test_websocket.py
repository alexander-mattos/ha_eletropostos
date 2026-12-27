"""Tests for Eletropostos WebSocket API (eletropostos/get_stations)."""

from __future__ import annotations

from homeassistant.components.websocket_api import ActiveConnection
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from custom_components.eletropostos.const import DOMAIN, WS_GET_STATIONS
from custom_components.eletropostos.coordinator import EletropostosCoordinator
from custom_components.eletropostos.models import ChargingStation, Connector, CoordinatorData
from custom_components.eletropostos.websocket_api import (
    async_register_websocket_commands,
    websocket_get_stations,
)


def _setup_entry(hass: HomeAssistant, entry_id: str, title: str) -> EletropostosCoordinator:
    entry = ConfigEntry(entry_id=entry_id, title=title, data={})
    coordinator = EletropostosCoordinator(hass, entry, None)  # type: ignore[arg-type]
    coordinator.data = CoordinatorData(
        stations=[
            ChargingStation(
                id=501,
                title="Shopping Exemplo",
                operator="Tupinambá",
                address="Av. Paulista, 1000",
                access_comments=None,
                latitude=-23.5614,
                longitude=-46.6559,
                distance_km=1.42,
                is_operational=True,
                status_code="operational",
                status_title="Operational",
                usage_cost="R$ 2,40/kWh",
                is_free=False,
                is_membership_required=False,
                max_power_kw=120.0,
                is_fast_dc=True,
                total_points=2,
                connectors=[
                    Connector("ccs2", "CCS (Type 2)", 120.0, "DC", 2, True),
                ],
                connector_categories=["ccs2"],
                google_maps_url="https://maps.example/501",
                waze_url="https://waze.example/501",
            )
        ],
        reference_lat=-23.5505,
        reference_lon=-46.6333,
        source_label=title,
        source_entity="device_tracker.carro",
        location_mode="entity",
        using_fallback=False,
        radius_km=15.0,
        last_updated="2026-12-27T15:00:00+00:00",
        is_stale=False,
        last_error=None,
    )
    hass.data.setdefault(DOMAIN, {}).setdefault("entries", {})[entry_id] = coordinator
    return coordinator


async def test_ws_get_stations_by_entry_id_and_entity_id() -> None:
    hass = HomeAssistant()
    async_register_websocket_commands(hass)
    assert WS_GET_STATIONS in hass._ws_commands

    _setup_entry(hass, "entry_1", "Meu Carro")
    hass.states.async_set(
        "sensor.meu_carro_nearby", "1", {"entry_id": "entry_1"}
    )

    # 1) Explicit entry_id
    conn1 = ActiveConnection()
    await websocket_get_stations(hass, conn1, {"id": 1, "type": WS_GET_STATIONS, "entry_id": "entry_1"})
    assert len(conn1.results) == 1
    msg_id, payload = conn1.results[0]
    assert msg_id == 1
    assert payload["entry_id"] == "entry_1"
    assert payload["title"] == "Meu Carro"
    assert payload["meta"]["total_count"] == 1
    assert payload["meta"]["is_stale"] is False
    assert payload["meta"]["last_error"] is None
    assert payload["meta"]["using_fallback"] is False
    assert payload["stations"][0]["id"] == 501
    assert payload["stations"][0]["status_code"] == "operational"
    assert payload["stations"][0]["connectors"][0]["category"] == "ccs2"

    # 2) Resolved via entity_id
    conn2 = ActiveConnection()
    await websocket_get_stations(
        hass, conn2, {"id": 2, "type": WS_GET_STATIONS, "entity_id": "sensor.meu_carro_nearby"}
    )
    assert conn2.results[0][1]["entry_id"] == "entry_1"

    # 3) Single entry auto-resolved when neither entry_id nor entity_id is given
    conn3 = ActiveConnection()
    await websocket_get_stations(hass, conn3, {"id": 3, "type": WS_GET_STATIONS})
    assert conn3.results[0][1]["entry_id"] == "entry_1"


async def test_ws_get_stations_ambiguous_multiple_entries_returns_error() -> None:
    """Review Focus #4: 2+ entries without selector must return explicit error."""
    hass = HomeAssistant()
    _setup_entry(hass, "entry_1", "Carro 1")
    _setup_entry(hass, "entry_2", "Carro 2")

    conn = ActiveConnection()
    await websocket_get_stations(hass, conn, {"id": 10, "type": WS_GET_STATIONS})
    assert conn.results == []
    assert len(conn.errors) == 1
    assert conn.errors[0][1] == "ambiguous_entry"


async def test_ws_get_stations_unknown_entry_returns_not_found() -> None:
    hass = HomeAssistant()
    _setup_entry(hass, "entry_1", "Carro 1")

    conn = ActiveConnection()
    await websocket_get_stations(
        hass, conn, {"id": 11, "type": WS_GET_STATIONS, "entry_id": "does_not_exist"}
    )
    assert conn.results == []
    assert conn.errors[0][1] == "not_found"


async def test_ws_get_stations_invalid_explicit_entity_id_returns_not_found() -> None:
    """Important #7: explicit invalid entity_id must return not_found, not fall through."""
    hass = HomeAssistant()
    _setup_entry(hass, "entry_1", "Carro 1")
    hass.states.async_set("sensor.unrelated", "10", {})

    conn1 = ActiveConnection()
    await websocket_get_stations(
        hass, conn1, {"id": 12, "type": WS_GET_STATIONS, "entity_id": "sensor.nonexistent"}
    )
    assert conn1.results == []
    assert conn1.errors[0][1] == "not_found"

    conn2 = ActiveConnection()
    await websocket_get_stations(
        hass, conn2, {"id": 13, "type": WS_GET_STATIONS, "entity_id": "sensor.unrelated"}
    )
    assert conn2.results == []
    assert conn2.errors[0][1] == "not_found"
