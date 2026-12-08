"""Lock platform for Tapo DL110 Lock."""

from __future__ import annotations

from typing import Any

from homeassistant.components.lock import LockEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import TapoDL110ConfigEntry
from .client import TapoDL110Error
from .coordinator import TapoDL110Coordinator
from .entity import TapoDL110Entity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TapoDL110ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Tapo DL110 lock entity."""
    async_add_entities([TapoDL110Lock(entry.runtime_data, entry)])


class TapoDL110Lock(TapoDL110Entity, LockEntity):
    """Representation of a TP-Link Tapo DL110 smart deadbolt."""

    _attr_name = None

    def __init__(
        self,
        coordinator: TapoDL110Coordinator,
        entry: TapoDL110ConfigEntry,
    ) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{self._device_id}_lock"
        self._attr_is_locking = False
        self._attr_is_unlocking = False

    @property
    def is_locked(self) -> bool | None:
        """Return True if the lock is locked."""
        if self.coordinator.data is None:
            return None
        return self.coordinator.data.is_locked

    async def async_lock(self, **kwargs: Any) -> None:
        """Lock the deadbolt."""
        self._attr_is_locking = True
        self._attr_is_unlocking = False
        self.async_write_ha_state()
        try:
            updated = await self.coordinator.client.async_set_locked(True)
            self.coordinator.async_set_updated_data(updated)
        except TapoDL110Error as err:
            raise HomeAssistantError(f"Failed to lock {self.name or self.entity_id}: {err}") from err
        finally:
            self._attr_is_locking = False
            self.async_write_ha_state()

    async def async_unlock(self, **kwargs: Any) -> None:
        """Unlock the deadbolt."""
        self._attr_is_unlocking = True
        self._attr_is_locking = False
        self.async_write_ha_state()
        try:
            updated = await self.coordinator.client.async_set_locked(False)
            self.coordinator.async_set_updated_data(updated)
        except TapoDL110Error as err:
            raise HomeAssistantError(f"Failed to unlock {self.name or self.entity_id}: {err}") from err
        finally:
            self._attr_is_unlocking = False
            self.async_write_ha_state()
