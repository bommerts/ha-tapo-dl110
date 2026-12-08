"""Tapo DL110 Lock integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.httpx_client import get_async_client

from .client import TapoDL110Client
from .const import (
    CONF_APP_SERVER_URL,
    CONF_DEVICE_ID,
    CONF_LOCK_NAME,
    CONF_MAC,
    CONF_SCAN_INTERVAL,
    CONF_TERMINAL_UUID,
    DEFAULT_APP_SERVER_URL,
    DEFAULT_SCAN_INTERVAL,
)
from .coordinator import TapoDL110Coordinator

PLATFORMS: list[Platform] = [
    Platform.LOCK,
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
]

type TapoDL110ConfigEntry = ConfigEntry[TapoDL110Coordinator]


async def async_setup_entry(hass: HomeAssistant, entry: TapoDL110ConfigEntry) -> bool:
    """Set up Tapo DL110 Lock from a config entry."""
    host = entry.options.get(CONF_HOST, entry.data[CONF_HOST])
    scan_interval = int(
        entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
    )

    client = TapoDL110Client(
        host=host,
        username=entry.data[CONF_USERNAME],
        password=entry.data[CONF_PASSWORD],
        device_id=entry.data[CONF_DEVICE_ID],
        http_client=get_async_client(hass, verify_ssl=True),
        http_client_no_verify=get_async_client(hass, verify_ssl=False),
        app_server_url=entry.data.get(CONF_APP_SERVER_URL, DEFAULT_APP_SERVER_URL),
        terminal_uuid=entry.data.get(CONF_TERMINAL_UUID),
        mac=entry.data.get(CONF_MAC),
    )

    coordinator = TapoDL110Coordinator(
        hass=hass,
        client=client,
        name=entry.data.get(CONF_LOCK_NAME, entry.title),
        scan_interval=scan_interval,
    )
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = coordinator
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: TapoDL110ConfigEntry) -> bool:
    """Unload a Tapo DL110 Lock config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_reload_entry(
    hass: HomeAssistant, entry: TapoDL110ConfigEntry
) -> None:
    """Reload entry when options change."""
    await hass.config_entries.async_reload(entry.entry_id)
