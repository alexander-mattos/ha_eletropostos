"""The Eletropostos Próximos integration for Home Assistant."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import voluptuous as vol
from homeassistant.components.frontend import add_extra_js_url, remove_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import OpenChargeMapClient
from .const import (
    CARD_JS_URL,
    CONF_API_KEY,
    DOMAIN,
    PLATFORMS,
    SERVICE_REFRESH,
    STATIC_URL_PATH,
    VERSION,
)
from .coordinator import EletropostosCoordinator
from .websocket_api import async_register_websocket_commands

_LOGGER = logging.getLogger(__name__)

_VERSIONED_CARD_URL = f"{CARD_JS_URL}?v={VERSION}"


async def async_setup(hass: HomeAssistant, config: dict[str, Any]) -> bool:
    """Set up global resources (static path, WebSocket API, and refresh service)."""
    domain_data = hass.data.setdefault(
        DOMAIN,
        {
            "entries": {},
            "static_registered": False,
            "ws_registered": False,
            "card_url_registered": False,
        },
    )

    if not domain_data["static_registered"]:
        frontend_path = Path(__file__).parent / "frontend"
        try:
            await hass.http.async_register_static_paths(
                [
                    StaticPathConfig(
                        url_path=STATIC_URL_PATH,
                        path=str(frontend_path),
                        cache_headers=True,
                    )
                ]
            )
        except RuntimeError:
            _LOGGER.debug("Static path %s already registered", STATIC_URL_PATH)
        domain_data["static_registered"] = True

    if not domain_data["ws_registered"]:
        async_register_websocket_commands(hass)
        domain_data["ws_registered"] = True

    if not hass.services.has_service(DOMAIN, SERVICE_REFRESH):

        async def _handle_refresh_service(call: ServiceCall) -> None:
            entries: dict[str, EletropostosCoordinator] = hass.data.get(DOMAIN, {}).get(
                "entries", {}
            )
            target_entry_id = call.data.get("entry_id")
            if target_entry_id:
                coordinator = entries.get(str(target_entry_id))
                if coordinator is not None:
                    await coordinator.async_manual_refresh()
                return
            for coordinator in list(entries.values()):
                await coordinator.async_manual_refresh()

        hass.services.async_register(
            DOMAIN,
            SERVICE_REFRESH,
            _handle_refresh_service,
            schema=vol.Schema({vol.Optional("entry_id"): str}),
        )

    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Eletropostos Próximos from a config entry."""
    await async_setup(hass, {})
    domain_data = hass.data[DOMAIN]

    merged = {**entry.data, **entry.options}
    api_key = str(merged.get(CONF_API_KEY, "")).strip()
    session = async_get_clientsession(hass)
    client = OpenChargeMapClient(session, api_key)

    coordinator = EletropostosCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    coordinator.async_start_tracking()

    domain_data["entries"][entry.entry_id] = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    if not domain_data["card_url_registered"]:
        add_extra_js_url(hass, _VERSIONED_CARD_URL)
        domain_data["card_url_registered"] = True

    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    return True


async def _async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload config entry when options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry and clean up frontend URL when last entry unloads."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if not unload_ok:
        return False

    domain_data = hass.data.get(DOMAIN, {})
    entries: dict[str, EletropostosCoordinator] = domain_data.get("entries", {})
    coordinator = entries.pop(entry.entry_id, None)
    if coordinator is not None:
        coordinator.async_stop_tracking()

    if not entries and domain_data.get("card_url_registered"):
        remove_extra_js_url(hass, _VERSIONED_CARD_URL)
        domain_data["card_url_registered"] = False

    return True
