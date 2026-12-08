# Tapo DL110 Lock for Home Assistant

Custom Home Assistant integration for **TP-Link Tapo DL110** smart Wi-Fi deadbolt locks (and compatible DL-series locks using TP-Link's `DLKLAP` protocol), with no Samsung SmartThings or cloud polling bridge required.

## Features

- **Native Lock Entity (`lock.<name>`):** Lock and unlock your deadbolt from dashboards, automations, and voice assistants, with physical state verification after every command.
- **Battery & Signal Diagnostics:** Exposes battery percentage (`sensor`), low-battery alert (`binary_sensor`), and Wi-Fi signal strength in dBm (`sensor`).
- **Multi-Lock Support:** Discovers all Tapo DL-series locks on your TP-Link account by `device_id` so you can add multiple doors cleanly.
- **UI Setup & Options Flow:** Configure locks directly in the Home Assistant UI, change local IPs or poll intervals later, and re-authenticate cleanly if your TP-Link password changes.
- **Battery-Friendly Polling:** Defaults to polling every 180 seconds (configurable from 30 to 3600 seconds) with retry logic and a one-miss transient buffer for battery-powered Wi-Fi sleep.
- **Zero Extra Dependencies:** Uses only `httpx` and `cryptography`, which are already bundled in Home Assistant Core.

## How It Works

Tapo DL110 locks communicate locally over HTTP port 80 using TP-Link's encrypted `DLKLAP` protocol (AES-128-CBC + SHA-256 MAC). Starting a new encrypted session fetches a one-time session `controlKey` from TP-Link's cloud API (`handshake0` -> `control-key` -> `handshake1` -> `handshake2`), and all subsequent status polls and lock/unlock commands run directly over your local network.

## Installation

### Option 1: HACS (Recommended)

1. Open **HACS** in Home Assistant.
2. Open the top-right menu (`...`) and select **Custom repositories**.
3. Add `https://github.com/bommerts/ha-tapo-dl110` with category **Integration**.
4. Search for **Tapo DL110 Lock** in HACS and click **Download**.
5. Restart Home Assistant.

### Option 2: Manual Installation

1. Download the latest release or clone this repository.
2. Copy the `custom_components/tapo_dl110` folder into your Home Assistant `/config/custom_components/` directory.
3. Restart Home Assistant.

## Configuration

1. In Home Assistant, go to **Settings -> Devices & Services -> Add Integration**.
2. Search for **Tapo DL110 Lock**.
3. Enter your TP-Link / Tapo account email and password.
4. Pick your lock from the discovered list, enter its local IP address, and choose a poll interval (default: 180 seconds).
5. Repeat to add additional DL110 locks on the same account.

To update a lock's IP address or poll interval later, click **Configure** on the lock under **Settings -> Devices & Services -> Tapo DL110 Lock**.

## Router & Wi-Fi Tips

- **Set DHCP Reservations (Fixed IPs):** Assign each lock a static IP in your router so its local address never changes.
- **Enable Proxy ARP on IoT Wi-Fi (UniFi and similar APs):** Battery-powered Wi-Fi locks spend most of their time in power-save sleep and can miss broadcast ARP requests from Home Assistant (causing `Host is unreachable` errors). Enabling **Proxy ARP** on the lock's Wi-Fi network keeps unicast connections responsive right away, even after a Home Assistant reboot.

## Tested Hardware

- **TP-Link Tapo DL110** (HW 1.0, Firmware `1.0.26 Build 251107 Rel.181526`) on Home Assistant `2026.12.0`.

## License

MIT License. See [LICENSE](LICENSE).
