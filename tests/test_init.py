"""Tests for integration setup, unload, static assets, and refresh service."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from custom_components.eletropostos import (
    async_setup,
    async_setup_entry,
    async_unload_entry,
)
from custom_components.eletropostos.const import (
    CARD_JS_URL,
    CONF_API_KEY,
    CONF_LOCATION_MODE,
    DOMAIN,
    LOCATION_MODE_HOME,
    PLATFORMS,
    SERVICE_REFRESH,
    STATIC_URL_PATH,
    VERSION,
    WS_GET_STATIONS,
)


async def test_setup_registers_static_path_ws_and_service() -> None:
    hass = HomeAssistant()
    assert await async_setup(hass, {}) is True
    assert any(p.url_path == STATIC_URL_PATH for p in hass.http.static_paths)
    assert WS_GET_STATIONS in hass._ws_commands
    assert hass.services.has_service(DOMAIN, SERVICE_REFRESH)


async def test_setup_and_unload_entry_manages_extra_js_url_with_multiple_entries() -> None:
    """Review Focus #4: keep extra_js_url registered until the last entry unloads."""
    hass = HomeAssistant()
    await async_setup(hass, {})
    hass.states.async_set("zone.home", "0", {"latitude": -23.55, "longitude": -46.63})

    entry1 = ConfigEntry(
        entry_id="e1",
        title="Carro 1",
        data={CONF_API_KEY: "k1", CONF_LOCATION_MODE: LOCATION_MODE_HOME},
    )
    entry2 = ConfigEntry(
        entry_id="e2",
        title="Carro 2",
        data={CONF_API_KEY: "k2", CONF_LOCATION_MODE: LOCATION_MODE_HOME},
    )
    expected_url = f"{CARD_JS_URL}?v={VERSION}"

    with patch(
        "custom_components.eletropostos.OpenChargeMapClient.async_get_nearby_stations",
        new=AsyncMock(return_value=[]),
    ):
        assert await async_setup_entry(hass, entry1) is True
        assert expected_url in hass._extra_js_urls
        assert ("e1", PLATFORMS) in hass.config_entries.forwarded

        assert await async_setup_entry(hass, entry2) is True
        assert hass._extra_js_urls.count(expected_url) == 1

    # Unload entry 1 -> entry 2 is still active, so JS URL stays registered
    assert await async_unload_entry(hass, entry1) is True
    assert expected_url in hass._extra_js_urls

    # Unload entry 2 (last entry) -> JS URL is now removed
    assert await async_unload_entry(hass, entry2) is True
    assert expected_url not in hass._extra_js_urls


async def test_refresh_service_targets_specific_or_all_entries() -> None:
    hass = HomeAssistant()
    await async_setup(hass, {})
    hass.states.async_set("zone.home", "0", {"latitude": -23.55, "longitude": -46.63})

    entry1 = ConfigEntry(
        entry_id="e1",
        title="Carro 1",
        data={CONF_API_KEY: "k1", CONF_LOCATION_MODE: LOCATION_MODE_HOME},
    )
    entry2 = ConfigEntry(
        entry_id="e2",
        title="Carro 2",
        data={CONF_API_KEY: "k2", CONF_LOCATION_MODE: LOCATION_MODE_HOME},
    )

    with patch(
        "custom_components.eletropostos.OpenChargeMapClient.async_get_nearby_stations",
        new=AsyncMock(return_value=[]),
    ):
        await async_setup_entry(hass, entry1)
        await async_setup_entry(hass, entry2)

    c1 = hass.data[DOMAIN]["entries"]["e1"]
    c2 = hass.data[DOMAIN]["entries"]["e2"]
    c1.async_manual_refresh = AsyncMock(return_value=True)
    c2.async_manual_refresh = AsyncMock(return_value=True)

    # Target single entry
    await hass.services.async_call(DOMAIN, SERVICE_REFRESH, {"entry_id": "e1"})
    c1.async_manual_refresh.assert_awaited_once()
    c2.async_manual_refresh.assert_not_awaited()

    # Target all entries
    await hass.services.async_call(DOMAIN, SERVICE_REFRESH, {})
    assert c1.async_manual_refresh.await_count == 2
    assert c2.async_manual_refresh.await_count == 1
