"""Base entity for Tapo DL110 Lock."""

from __future__ import annotations

from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import TapoDL110ConfigEntry
from .const import CONF_DEVICE_ID, CONF_LOCK_NAME, CONF_MAC, DOMAIN
from .coordinator import TapoDL110Coordinator


class TapoDL110Entity(CoordinatorEntity[TapoDL110Coordinator]):
    """Shared base class for Tapo DL110 entities."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: TapoDL110Coordinator,
        entry: TapoDL110ConfigEntry,
    ) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._device_id = entry.data[CONF_DEVICE_ID]

    @property
    def device_info(self) -> DeviceInfo:
        """Return Home Assistant device registry info for this lock."""
        info = self.coordinator.data
        name = self._entry.data.get(CONF_LOCK_NAME) or self._entry.title
        mac = (info.mac if info and info.mac else None) or self._entry.data.get(CONF_MAC)
        connections = {(CONNECTION_NETWORK_MAC, mac)} if mac else set()
        return DeviceInfo(
            identifiers={(DOMAIN, self._device_id)},
            connections=connections,
            manufacturer="TP-Link Tapo",
            model=info.model if info else "DL110",
            name=name,
            sw_version=info.fw_ver if info else None,
            hw_version=info.hw_ver if info else None,
        )
