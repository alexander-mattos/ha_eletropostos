"""Button platform for Eletropostos Próximos."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import EletropostosCoordinator
from .sensor import build_device_info


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Eletropostos refresh button entity."""
    coordinator: EletropostosCoordinator = hass.data[DOMAIN]["entries"][entry.entry_id]
    async_add_entities([EletropostosRefreshButton(coordinator, entry)])


class EletropostosRefreshButton(CoordinatorEntity[EletropostosCoordinator], ButtonEntity):
    """Button to trigger an immediate charging station refresh."""

    _attr_has_entity_name = True
    _attr_translation_key = "refresh"
    _attr_icon = "mdi:refresh"

    def __init__(self, coordinator: EletropostosCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_refresh"
        self._attr_device_info = build_device_info(entry)

    async def async_press(self) -> None:
        """Handle button press."""
        await self.coordinator.async_manual_refresh()
