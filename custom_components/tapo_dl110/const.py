"""Constants for the Tapo DL110 Lock integration."""

from __future__ import annotations

DOMAIN = "tapo_dl110"

CONF_DEVICE_ID = "device_id"
CONF_LOCK_NAME = "lock_name"
CONF_MAC = "mac"
CONF_APP_SERVER_URL = "app_server_url"
CONF_TERMINAL_UUID = "terminal_uuid"
CONF_SCAN_INTERVAL = "scan_interval"

DEFAULT_APP_SERVER_URL = "https://use1-app-server.iot.i.tplinknbu.com"
DEFAULT_SCAN_INTERVAL = 180
MIN_SCAN_INTERVAL = 30
MAX_SCAN_INTERVAL = 3600

# Verified against live Tapo DL110 hardware: 0 = locked, 1 = unlocked.
LOCK_STATUS_LOCKED = 0
LOCK_STATUS_UNLOCKED = 1
