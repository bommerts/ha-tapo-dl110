"""Sensor platform for Tapo DL110 Lock."""

from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, SIGNAL_STRENGTH_DECIBELS_MILLIWATT, EntityCategory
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
    """Set up Tapo DL110 sensors."""
    coordinator = entry.runtime_data
    async_add_entities(
        [
            TapoDL110BatterySensor(coordinator, entry),
            TapoDL110SignalSensor(coordinator, entry),
        ]
    )


class TapoDL110BatterySensor(TapoDL110Entity, SensorEntity):
    """Battery level sensor for the Tapo DL110 lock."""

    _attr_name = "Battery"
    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self,
        coordinator: TapoDL110Coordinator,
        entry: TapoDL110ConfigEntry,
    ) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{self._device_id}_battery"

    @property
    def native_value(self) -> int | None:
        if self.coordinator.data is None:
            return None
        return self.coordinator.data.battery_percentage


class TapoDL110SignalSensor(TapoDL110Entity, SensorEntity):
    """Wi-Fi signal strength (RSSI) sensor for the Tapo DL110 lock."""

    _attr_name = "Wi-Fi signal"
    _attr_device_class = SensorDeviceClass.SIGNAL_STRENGTH
    _attr_native_unit_of_measurement = SIGNAL_STRENGTH_DECIBELS_MILLIWATT
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self,
        coordinator: TapoDL110Coordinator,
        entry: TapoDL110ConfigEntry,
    ) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{self._device_id}_rssi"

    @property
    def native_value(self) -> int | None:
        if self.coordinator.data is None:
            return None
        return self.coordinator.data.rssi
