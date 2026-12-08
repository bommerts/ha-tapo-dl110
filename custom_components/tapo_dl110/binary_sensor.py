"""Binary sensor platform for Tapo DL110 Lock."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import TapoDL110ConfigEntry
from .coordinator import TapoDL110Coordinator
from .entity import TapoDL110Entity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TapoDL110ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Tapo DL110 binary sensors."""
    async_add_entities([TapoDL110LowBatterySensor(entry.runtime_data, entry)])


class TapoDL110LowBatterySensor(TapoDL110Entity, BinarySensorEntity):
    """Low battery indicator for the Tapo DL110 lock."""

    _attr_name = "Low battery"
    _attr_device_class = BinarySensorDeviceClass.BATTERY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self,
        coordinator: TapoDL110Coordinator,
        entry: TapoDL110ConfigEntry,
    ) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{self._device_id}_low_battery"

    @property
    def is_on(self) -> bool | None:
        if self.coordinator.data is None:
            return None
        return self.coordinator.data.at_low_battery
