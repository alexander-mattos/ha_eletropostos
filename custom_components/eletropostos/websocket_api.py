"""WebSocket API for Eletropostos Próximos Lovelace card."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant

from .const import DOMAIN, WS_GET_STATIONS
from .coordinator import EletropostosCoordinator


def async_register_websocket_commands(hass: HomeAssistant) -> None:
    """Register WebSocket commands for the Eletropostos integration."""
    websocket_api.async_register_command(hass, websocket_get_stations)


def _resolve_coordinator(
    hass: HomeAssistant, entry_id: str | None, entity_id: str | None
) -> tuple[str | None, EletropostosCoordinator | None, tuple[str, str] | None]:
    entries: dict[str, EletropostosCoordinator] = hass.data.get(DOMAIN, {}).get("entries", {})

    if not entries:
        return None, None, ("not_found", "No Eletropostos integration entries are loaded")

    resolved_entry_id = entry_id
    if not resolved_entry_id and entity_id:
        state = hass.states.get(entity_id)
        if state is not None:
            attr_entry_id = state.attributes.get("entry_id")
            if isinstance(attr_entry_id, str) and attr_entry_id:
                resolved_entry_id = attr_entry_id
        if not resolved_entry_id:
            return (
                None,
                None,
                ("not_found", f"Could not resolve entry_id from entity_id: {entity_id}"),
            )

    if resolved_entry_id:
        coordinator = entries.get(resolved_entry_id)
        if coordinator is None:
            return None, None, ("not_found", f"Unknown entry_id: {resolved_entry_id}")
        return resolved_entry_id, coordinator, None

    if len(entries) == 1:
        only_id, only_coord = next(iter(entries.items()))
        return only_id, only_coord, None

    return (
        None,
        None,
        (
            "ambiguous_entry",
            "Multiple Eletropostos entries are active; specify entry_id or entity_id",
        ),
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_GET_STATIONS,
        vol.Optional("entry_id"): str,
        vol.Optional("entity_id"): str,
    }
)
@websocket_api.async_response
async def websocket_get_stations(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return full normalized station payload for the custom Lovelace card."""
    entry_id, coordinator, error = _resolve_coordinator(
        hass, msg.get("entry_id"), msg.get("entity_id")
    )
    if error is not None or coordinator is None or entry_id is None:
        code, text = error or ("not_found", "Entry not found")
        connection.send_error(msg["id"], code, text)
        return

    data = coordinator.data
    title = coordinator.config_entry.title if coordinator.config_entry else "Eletropostos"
    if data is None:
        connection.send_result(
            msg["id"],
            {
                "entry_id": entry_id,
                "title": title,
                "meta": {
                    "reference_lat": None,
                    "reference_lon": None,
                    "source_label": None,
                    "using_fallback": False,
                    "is_stale": False,
                    "last_error": None,
                    "radius_km": coordinator.radius_km,
                    "last_updated": None,
                    "total_count": 0,
                },
                "stations": [],
            },
        )
        return

    connection.send_result(
        msg["id"],
        {
            "entry_id": entry_id,
            "title": title,
            "meta": {
                "reference_lat": data.reference_lat,
                "reference_lon": data.reference_lon,
                "source_label": data.source_label,
                "using_fallback": data.using_fallback,
                "is_stale": data.is_stale,
                "last_error": data.last_error,
                "radius_km": data.radius_km,
                "last_updated": data.last_updated,
                "total_count": len(data.stations),
            },
            "stations": [station.to_dict() for station in data.stations],
        },
    )
