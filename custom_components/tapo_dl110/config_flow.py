"""Config flow for Tapo DL110 Lock."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers.httpx_client import get_async_client

from .client import (
    TapoCloudLock,
    TapoDL110AuthError,
    TapoDL110Client,
    TapoDL110ConnectionError,
    TapoDL110Error,
    async_cloud_login,
    async_discover_cloud_locks,
)
from .const import (
    CONF_APP_SERVER_URL,
    CONF_DEVICE_ID,
    CONF_LOCK_NAME,
    CONF_MAC,
    CONF_SCAN_INTERVAL,
    CONF_TERMINAL_UUID,
    DEFAULT_APP_SERVER_URL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)


class TapoDL110ConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Tapo DL110 Lock."""

    VERSION = 1

    def __init__(self) -> None:
        self._username: str = ""
        self._password: str = ""
        self._terminal_uuid: str = ""
        self._locks: dict[str, TapoCloudLock] = {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Step 1: Authenticate with TP-Link cloud and discover DL110 locks."""
        errors: dict[str, str] = {}

        if user_input is not None:
            username = user_input[CONF_USERNAME].strip()
            password = user_input[CONF_PASSWORD]
            try:
                term, locks = await async_discover_cloud_locks(
                    get_async_client(self.hass, verify_ssl=True),
                    get_async_client(self.hass, verify_ssl=False),
                    username,
                    password,
                )
            except TapoDL110AuthError:
                errors["base"] = "invalid_auth"
            except TapoDL110ConnectionError:
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Unexpected error during Tapo cloud discovery")
                errors["base"] = "unknown"
            else:
                if not locks:
                    errors["base"] = "no_locks_found"
                else:
                    self._username = username
                    self._password = password
                    self._terminal_uuid = term
                    self._locks = {lock.device_id: lock for lock in locks}
                    return await self.async_step_select_lock()

        schema = vol.Schema(
            {
                vol.Required(CONF_USERNAME): str,
                vol.Required(CONF_PASSWORD): str,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_select_lock(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Step 2: Pick a discovered lock and enter its local IP address."""
        errors: dict[str, str] = {}

        if user_input is not None:
            device_id = user_input[CONF_DEVICE_ID]
            host = user_input[CONF_HOST].strip()
            scan_interval = int(
                user_input.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
            )
            lock = self._locks[device_id]

            if device_id in self._async_current_ids():
                return self.async_abort(reason="already_configured")

            client = TapoDL110Client(
                host=host,
                username=self._username,
                password=self._password,
                device_id=device_id,
                http_client=get_async_client(self.hass, verify_ssl=True),
                http_client_no_verify=get_async_client(self.hass, verify_ssl=False),
                app_server_url=lock.app_server_url or DEFAULT_APP_SERVER_URL,
                terminal_uuid=self._terminal_uuid,
                mac=lock.mac,
            )
            try:
                info = await client.async_get_status()
            except TapoDL110AuthError:
                errors["base"] = "invalid_auth"
            except TapoDL110ConnectionError:
                errors["base"] = "cannot_connect"
            except TapoDL110Error:
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Unexpected error verifying Tapo DL110 at %s", host)
                errors["base"] = "unknown"
            else:
                await self.async_set_unique_id(device_id)
                self._abort_if_unique_id_configured()
                title = info.nickname or lock.name
                return self.async_create_entry(
                    title=title,
                    data={
                        CONF_HOST: host,
                        CONF_USERNAME: self._username,
                        CONF_PASSWORD: self._password,
                        CONF_DEVICE_ID: device_id,
                        CONF_LOCK_NAME: title,
                        CONF_MAC: info.mac or lock.mac,
                        CONF_APP_SERVER_URL: lock.app_server_url or DEFAULT_APP_SERVER_URL,
                        CONF_TERMINAL_UUID: self._terminal_uuid,
                    },
                    options={
                        CONF_HOST: host,
                        CONF_SCAN_INTERVAL: scan_interval,
                    },
                )

        lock_options = {
            did: f"{lock.name} ({lock.model}, {lock.mac})"
            for did, lock in self._locks.items()
        }
        schema = vol.Schema(
            {
                vol.Required(CONF_DEVICE_ID): vol.In(lock_options),
                vol.Required(CONF_HOST): str,
                vol.Optional(
                    CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL
                ): vol.All(
                    vol.Coerce(int),
                    vol.Range(min=MIN_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL),
                ),
            }
        )
        return self.async_show_form(
            step_id="select_lock",
            data_schema=schema,
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: dict[str, Any]
    ) -> ConfigFlowResult:
        """Handle reauthentication when TP-Link credentials expire or change."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm updated TP-Link account credentials."""
        errors: dict[str, str] = {}
        reauth_entry = self._get_reauth_entry()

        if user_input is not None:
            username = user_input[CONF_USERNAME].strip()
            password = user_input[CONF_PASSWORD]
            try:
                await async_cloud_login(
                    get_async_client(self.hass, verify_ssl=True),
                    username,
                    password,
                    reauth_entry.data.get(CONF_TERMINAL_UUID, ""),
                )
            except TapoDL110AuthError:
                errors["base"] = "invalid_auth"
            except TapoDL110ConnectionError:
                errors["base"] = "cannot_connect"
            else:
                return self.async_update_reload_and_abort(
                    reauth_entry,
                    data_updates={
                        CONF_USERNAME: username,
                        CONF_PASSWORD: password,
                    },
                )

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_USERNAME, default=reauth_entry.data.get(CONF_USERNAME, "")
                ): str,
                vol.Required(CONF_PASSWORD): str,
            }
        )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=schema,
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow handler."""
        return TapoDL110OptionsFlow()


class TapoDL110OptionsFlow(OptionsFlow):
    """Handle options for an existing Tapo DL110 Lock entry."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Update local IP or polling interval."""
        if user_input is not None:
            return self.async_create_entry(
                title="",
                data={
                    CONF_HOST: user_input[CONF_HOST].strip(),
                    CONF_SCAN_INTERVAL: int(user_input[CONF_SCAN_INTERVAL]),
                },
            )

        current_host = self.config_entry.options.get(
            CONF_HOST, self.config_entry.data[CONF_HOST]
        )
        current_interval = int(
            self.config_entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        )

        schema = vol.Schema(
            {
                vol.Required(CONF_HOST, default=current_host): str,
                vol.Required(CONF_SCAN_INTERVAL, default=current_interval): vol.All(
                    vol.Coerce(int),
                    vol.Range(min=MIN_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL),
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
