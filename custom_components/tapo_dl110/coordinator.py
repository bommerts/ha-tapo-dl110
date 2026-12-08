"""DataUpdateCoordinator for Tapo DL110 Lock."""

from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client import TapoDL110AuthError, TapoDL110Client, TapoDL110Error, TapoLockInfo
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)


class TapoDL110Coordinator(DataUpdateCoordinator[TapoLockInfo]):
    """Coordinate polling for a single Tapo DL110 lock."""

    def __init__(
        self,
        hass: HomeAssistant,
        client: TapoDL110Client,
        name: str,
        scan_interval: int,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{name}",
            update_interval=timedelta(seconds=scan_interval),
        )
        self.client = client
        self._consecutive_failures = 0

    async def _async_update_data(self) -> TapoLockInfo:
        """Fetch latest lock state from the device."""
        try:
            info = await self.client.async_get_status()
            self._consecutive_failures = 0
            return info
        except TapoDL110AuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except TapoDL110Error as err:
            self._consecutive_failures += 1
            # Tolerate a single transient sleep miss if we already have cached state.
            if self.data is not None and self._consecutive_failures == 1:
                _LOGGER.warning(
                    "Transient poll miss for %s (%s); keeping last state until next cycle",
                    self.name,
                    err,
                )
                return self.data
            raise UpdateFailed(str(err)) from err
