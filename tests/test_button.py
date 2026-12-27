"""Tests for Eletropostos refresh button entity."""

from __future__ import annotations

from unittest.mock import AsyncMock

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from custom_components.eletropostos.button import async_setup_entry
from custom_components.eletropostos.const import DOMAIN
from custom_components.eletropostos.coordinator import EletropostosCoordinator


async def test_refresh_button_triggers_coordinator_manual_refresh() -> None:
    hass = HomeAssistant()
    entry = ConfigEntry(entry_id="entry_btn", title="Meu Carro", data={})
    coordinator = EletropostosCoordinator(hass, entry, None)  # type: ignore[arg-type]
    coordinator.async_manual_refresh = AsyncMock(return_value=True)  # type: ignore[method-assign]
    hass.data.setdefault(DOMAIN, {}).setdefault("entries", {})[entry.entry_id] = coordinator

    added: list = []
    await async_setup_entry(hass, entry, added.extend)

    assert len(added) == 1
    button = added[0]
    assert button.has_entity_name is True
    assert button.translation_key == "refresh"
    assert button.device_info.identifiers == {(DOMAIN, "entry_btn")}

    await button.async_press()
    coordinator.async_manual_refresh.assert_awaited_once()
