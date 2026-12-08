"""Async DLKLAP client for TP-Link Tapo DL110 smart deadbolt locks."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import os
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

import httpx
from cryptography.hazmat.primitives import padding as sym_padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from .const import (
    DEFAULT_APP_SERVER_URL,
    LOCK_STATUS_LOCKED,
    LOCK_STATUS_UNLOCKED,
)

_LOGGER = logging.getLogger(__name__)

CLOUD_LOGIN_URL = "https://wap.tplinkcloud.com/"
LOCAL_CONNECT_TIMEOUT = 10.0
LOCAL_READ_TIMEOUT = 15.0
CLOUD_TIMEOUT = 15.0


class TapoDL110Error(Exception):
    """Base error for Tapo DL110 communication."""


class TapoDL110AuthError(TapoDL110Error):
    """Raised when TP-Link cloud authentication fails."""


class TapoDL110ConnectionError(TapoDL110Error):
    """Raised when the lock cannot be reached over the local network."""


@dataclass(slots=True)
class TapoCloudLock:
    """Metadata for a Tapo DL-series lock discovered on a TP-Link account."""

    device_id: str
    name: str
    model: str
    mac: str
    fw_ver: str
    hw_ver: str
    app_server_url: str


@dataclass(slots=True)
class TapoLockInfo:
    """Current state reported by a Tapo DL110 lock."""

    lock_status: int
    battery_percentage: int | None
    at_low_battery: bool | None
    rssi: int | None
    signal_level: int | None
    fw_ver: str | None
    hw_ver: str | None
    model: str
    mac: str | None
    ip: str | None
    nickname: str | None

    @property
    def is_locked(self) -> bool:
        """Return True when the deadbolt is extended (locked)."""
        return self.lock_status == LOCK_STATUS_LOCKED


def _sha256(*parts: bytes) -> bytes:
    digest = hashlib.sha256()
    for part in parts:
        digest.update(part)
    return digest.digest()


def _aes_cbc_encrypt(key: bytes, iv: bytes, plaintext: bytes) -> bytes:
    padder = sym_padding.PKCS7(128).padder()
    padded = padder.update(plaintext) + padder.finalize()
    encryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
    return encryptor.update(padded) + encryptor.finalize()


def _aes_cbc_decrypt(key: bytes, iv: bytes, ciphertext: bytes) -> bytes:
    decryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()
    padded = decryptor.update(ciphertext) + decryptor.finalize()
    unpadder = sym_padding.PKCS7(128).unpadder()
    return unpadder.update(padded) + unpadder.finalize()


def _decode_nickname(raw: str | None) -> str:
    """Decode base64 Tapo nicknames, falling back to the raw string."""
    if not raw:
        return "Tapo Lock"
    try:
        decoded = base64.b64decode(raw, validate=True).decode("utf-8").strip()
        if decoded:
            return decoded
    except Exception:  # noqa: BLE001
        pass
    return raw.strip() or "Tapo Lock"


def _format_mac(mac: str | None) -> str:
    """Normalize a MAC address to colon-separated lowercase."""
    if not mac:
        return ""
    cleaned = mac.replace(":", "").replace("-", "").strip().lower()
    if len(cleaned) != 12:
        return mac.strip().lower()
    return ":".join(cleaned[i : i + 2] for i in range(0, 12, 2))


def _nbu_headers(token: str, terminal_uuid: str) -> dict[str, str]:
    return {
        "Authorization": f"ut|{token}",
        "app-cid": f"app:Tapo_Android:{terminal_uuid}",
        "App-Type": "Tapo_Android",
        "x-app-name": "Tapo_Android",
        "UUID": terminal_uuid,
        "Terminal-Id": terminal_uuid,
        "x-term-id": terminal_uuid,
        "Platform": "ANDROID",
        "X-App-Os": "android",
        "Content-Type": "application/json",
    }


async def async_cloud_login(
    http_client: httpx.AsyncClient,
    username: str,
    password: str,
    terminal_uuid: str,
) -> tuple[str, str]:
    """Authenticate with TP-Link cloud and return (token, account_id)."""
    payload = {
        "method": "login",
        "params": {
            "appType": "Tapo_Android",
            "cloudUserName": username,
            "cloudPassword": password,
            "terminalUUID": terminal_uuid,
            "refreshTokenNeeded": False,
        },
    }
    try:
        resp = await http_client.post(
            CLOUD_LOGIN_URL,
            json=payload,
            timeout=CLOUD_TIMEOUT,
        )
    except httpx.HTTPError as err:
        raise TapoDL110ConnectionError(f"TP-Link cloud login request failed: {err}") from err

    if resp.status_code != 200:
        raise TapoDL110AuthError(f"TP-Link cloud login returned HTTP {resp.status_code}")

    data = resp.json()
    error_code = data.get("error_code", -1)
    if error_code != 0:
        msg = data.get("msg", "Unknown login error")
        raise TapoDL110AuthError(f"TP-Link cloud login failed ({error_code}): {msg}")

    result = data.get("result") or {}
    token = result.get("token")
    account_id = result.get("accountId")
    if not token or not account_id:
        raise TapoDL110AuthError("TP-Link cloud login response missing token or accountId")
    return str(token), str(account_id)


async def async_discover_cloud_locks(
    http_client: httpx.AsyncClient,
    http_client_no_verify: httpx.AsyncClient,
    username: str,
    password: str,
    terminal_uuid: str | None = None,
) -> tuple[str, list[TapoCloudLock]]:
    """Log into TP-Link cloud and return (terminal_uuid, discovered DL-series locks)."""
    term = terminal_uuid or str(uuid4()).upper()
    token, _ = await async_cloud_login(http_client, username, password, term)

    locks: list[TapoCloudLock] = []

    # Try Tapo NBU things endpoint first because it includes the regional appServerUrl.
    try:
        resp = await http_client_no_verify.get(
            f"{DEFAULT_APP_SERVER_URL}/v1/things?page=0&pageSize=100",
            headers=_nbu_headers(token, term),
            timeout=CLOUD_TIMEOUT,
        )
        if resp.status_code == 200:
            items = resp.json().get("data") or []
            for item in items:
                model = str(item.get("model") or "")
                dev_type = str(item.get("deviceType") or "")
                if "LOCK" in dev_type.upper() or model.upper().startswith("DL"):
                    locks.append(
                        TapoCloudLock(
                            device_id=str(item.get("thingName") or ""),
                            name=_decode_nickname(item.get("nickname")),
                            model=model or "DL110",
                            mac=_format_mac(item.get("mac")),
                            fw_ver=str(item.get("fwVer") or ""),
                            hw_ver=str(item.get("hwVer") or ""),
                            app_server_url=str(
                                item.get("appServerUrl") or DEFAULT_APP_SERVER_URL
                            ).rstrip("/"),
                        )
                    )
    except httpx.HTTPError as err:
        _LOGGER.debug("Tapo NBU things lookup failed, falling back to getDeviceList: %s", err)

    if locks:
        return term, locks

    # Fallback to classic TP-Link cloud getDeviceList.
    try:
        resp = await http_client.post(
            f"{CLOUD_LOGIN_URL}?token={token}",
            json={"method": "getDeviceList"},
            timeout=CLOUD_TIMEOUT,
        )
    except httpx.HTTPError as err:
        raise TapoDL110ConnectionError(f"TP-Link device list request failed: {err}") from err

    if resp.status_code != 200:
        raise TapoDL110Error(f"getDeviceList returned HTTP {resp.status_code}")

    payload = resp.json()
    if payload.get("error_code") != 0:
        raise TapoDL110Error(f"getDeviceList failed: {payload}")

    for item in payload.get("result", {}).get("deviceList", []):
        model = str(item.get("deviceModel") or "")
        dev_type = str(item.get("deviceType") or "")
        if "LOCK" in dev_type.upper() or model.upper().startswith("DL"):
            locks.append(
                TapoCloudLock(
                    device_id=str(item.get("deviceId") or ""),
                    name=_decode_nickname(item.get("alias")),
                    model=model or "DL110",
                    mac=_format_mac(item.get("deviceMac")),
                    fw_ver=str(item.get("fwVer") or ""),
                    hw_ver=str(item.get("hwVer") or ""),
                    app_server_url=DEFAULT_APP_SERVER_URL,
                )
            )

    return term, locks


class _DlklapSession:
    """Active encrypted DLKLAP session with a single lock."""

    def __init__(
        self,
        host: str,
        lsk: bytes,
        ldk: bytes,
        ivb: bytes,
        seq: int,
        cookie: str,
        http_client: httpx.AsyncClient,
    ) -> None:
        self._host = host
        self._lsk = lsk
        self._ldk = ldk
        self._ivb = ivb
        self._seq = seq
        self._cookie = cookie
        self._http = http_client

    async def call(self, requests: list[dict[str, Any]]) -> dict[str, Any]:
        """Send an encrypted multipleRequest payload and return the decoded JSON."""
        self._seq += 1
        seq_bytes = self._seq.to_bytes(4, "big", signed=False)
        iv = self._ivb + seq_bytes

        plaintext = json.dumps(
            {"method": "multipleRequest", "params": {"requests": requests}}
        ).encode("utf-8")
        ciphertext = _aes_cbc_encrypt(self._lsk, iv, plaintext)
        mac = _sha256(self._ldk, seq_bytes, ciphertext)

        base = f"http://{self._host}:80"
        resp = await self._http.post(
            f"{base}/app/request?seq={self._seq}",
            headers={
                "Referer": f"{base}/",
                "Accept": "application/json",
                "requestByApp": "true",
                "Content-Type": "text/plain",
                "Cookie": self._cookie,
            },
            content=mac + ciphertext,
            timeout=httpx.Timeout(
                connect=LOCAL_CONNECT_TIMEOUT,
                read=LOCAL_READ_TIMEOUT,
                write=LOCAL_CONNECT_TIMEOUT,
                pool=LOCAL_CONNECT_TIMEOUT,
            ),
        )
        if resp.status_code != 200:
            raise TapoDL110Error(
                f"DLKLAP /app/request returned HTTP {resp.status_code} (seq={self._seq})"
            )
        if len(resp.content) <= 32:
            raise TapoDL110Error("DLKLAP response shorter than 32-byte MAC")

        decrypted = _aes_cbc_decrypt(self._lsk, iv, resp.content[32:])
        return json.loads(decrypted.decode("utf-8"))


class TapoDL110Client:
    """High-level async client for one Tapo DL110 lock."""

    def __init__(
        self,
        host: str,
        username: str,
        password: str,
        device_id: str,
        http_client: httpx.AsyncClient,
        http_client_no_verify: httpx.AsyncClient,
        app_server_url: str = DEFAULT_APP_SERVER_URL,
        terminal_uuid: str | None = None,
        mac: str | None = None,
    ) -> None:
        self.host = host
        self._username = username
        self._password = password
        self.device_id = device_id
        self._http = http_client
        self._http_no_verify = http_client_no_verify
        self._app_server_url = (app_server_url or DEFAULT_APP_SERVER_URL).rstrip("/")
        self.terminal_uuid = terminal_uuid or str(uuid4()).upper()
        self.mac = _format_mac(mac) if mac else None

        self._token: str | None = None
        self._account_id: str | None = None
        self._session: _DlklapSession | None = None
        self._io_lock = asyncio.Lock()

    async def _try_prime_arp(self) -> None:
        """Seed Linux neighbor cache if broadcast ARP missed a sleeping Wi-Fi lock."""
        if not self.mac:
            return
        try:
            route_proc = await asyncio.create_subprocess_exec(
                "ip",
                "route",
                "get",
                self.host,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            route_out, _ = await asyncio.wait_for(route_proc.communicate(), timeout=3.0)
            tokens = route_out.decode("utf-8", errors="ignore").split()
            if "dev" not in tokens:
                return
            iface = tokens[tokens.index("dev") + 1]
            neigh_proc = await asyncio.create_subprocess_exec(
                "ip",
                "neigh",
                "replace",
                self.host,
                "lladdr",
                self.mac,
                "dev",
                iface,
                "nud",
                "reachable",
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await asyncio.wait_for(neigh_proc.communicate(), timeout=3.0)
        except Exception:  # noqa: BLE001
            return

    async def _ensure_cloud_auth(self, force: bool = False) -> None:
        if self._token and self._account_id and not force:
            return
        self._token, self._account_id = await async_cloud_login(
            self._http,
            self._username,
            self._password,
            self.terminal_uuid,
        )

    async def _handshake(self) -> _DlklapSession:
        """Perform DLKLAP handshake0 -> control-key -> handshake1 -> handshake2."""
        await self._ensure_cloud_auth()
        assert self._token is not None
        assert self._account_id is not None

        base = f"http://{self.host}:80"
        local_headers = {"Content-Type": "text/plain", "Referer": f"{base}/"}
        local_timeout = httpx.Timeout(
            connect=LOCAL_CONNECT_TIMEOUT,
            read=LOCAL_READ_TIMEOUT,
            write=LOCAL_CONNECT_TIMEOUT,
            pool=LOCAL_CONNECT_TIMEOUT,
        )

        control_key: str | None = None
        for auth_attempt in range(2):
            random4 = os.urandom(4)
            digest = _sha256((random4.hex() + self._account_id).upper().encode("ascii"))
            hs0_body = digest[:32] + b"\x00"

            r0 = await self._http.post(
                f"{base}/app/handshake0",
                headers=local_headers,
                content=hs0_body,
                timeout=local_timeout,
            )
            if r0.status_code != 200:
                raise TapoDL110Error(f"handshake0 returned HTTP {r0.status_code}")
            secret = r0.text.strip()
            if not secret:
                raise TapoDL110Error("handshake0 returned empty secret")

            # TP-Link's iot.i.tplinknbu.com host uses TP-Link's private CA,
            # so SSL verification is disabled strictly for this endpoint.
            rck = await self._http_no_verify.post(
                f"{self._app_server_url}/v1/things/{self.device_id}/control-key",
                headers=_nbu_headers(self._token, self.terminal_uuid),
                json={"secret": secret, "random": random4.hex().upper()},
                timeout=CLOUD_TIMEOUT,
            )
            if rck.status_code == 401 and auth_attempt == 0:
                await self._ensure_cloud_auth(force=True)
                continue
            if rck.status_code != 200:
                raise TapoDL110Error(f"control-key returned HTTP {rck.status_code}")

            ck_json = rck.json()
            ck_code = int(
                ck_json.get("code")
                or ck_json.get("error_code")
                or (ck_json.get("result") or {}).get("code")
                or 0
            )
            ck_obj = ck_json.get("result") or ck_json.get("data") or ck_json
            control_key = ck_obj.get("controlKey") or ck_obj.get("control_key")
            if control_key:
                break
            if ck_code == 10000 and auth_attempt == 0:
                await self._ensure_cloud_auth(force=True)
                continue
            raise TapoDL110Error(f"control-key missing in response: {ck_json}")

        if not control_key:
            raise TapoDL110Error("Failed to obtain DLKLAP control key")

        ck_bytes = control_key.upper().encode("ascii")
        lmk = _sha256(ck_bytes)
        local_random = os.urandom(16)
        hs1_body = local_random + _sha256(local_random + ck_bytes)

        r1 = await self._http.post(
            f"{base}/app/handshake1",
            headers=local_headers,
            content=hs1_body,
            timeout=local_timeout,
        )
        if r1.status_code != 200 or len(r1.content) < 48:
            raise TapoDL110Error(
                f"handshake1 failed: HTTP {r1.status_code}, len={len(r1.content)}"
            )

        cookie = ""
        for cookie_header in r1.headers.get_list("set-cookie"):
            for part in cookie_header.split(";"):
                stripped = part.strip()
                if stripped.startswith("TP_SESSIONID="):
                    cookie = stripped
                    break
            if cookie:
                break
        if not cookie:
            raise TapoDL110Error("handshake1 response missing TP_SESSIONID cookie")

        remote_random = r1.content[:16]
        server_proof = r1.content[16:48]
        if _sha256(local_random + remote_random + lmk) != server_proof:
            raise TapoDL110Error("handshake1 server proof verification failed")

        r2 = await self._http.post(
            f"{base}/app/handshake2",
            headers={**local_headers, "Cookie": cookie},
            content=_sha256(remote_random + local_random + lmk),
            timeout=local_timeout,
        )
        if r2.status_code != 200:
            raise TapoDL110Error(f"handshake2 returned HTTP {r2.status_code}")

        def _kdf(tag: str) -> bytes:
            return _sha256(tag.encode("ascii") + local_random + remote_random + lmk)

        lsk = _kdf("lsk")[:16]
        ldk = _kdf("ldk")[:28]
        iv_full = _kdf("iv")
        ivb = iv_full[:12]
        seq0 = int.from_bytes(iv_full[28:32], "big") & 0x7FFFFFFF

        return _DlklapSession(
            host=self.host,
            lsk=lsk,
            ldk=ldk,
            ivb=ivb,
            seq=seq0,
            cookie=cookie,
            http_client=self._http,
        )

    async def _run_with_session(self, action):
        """Serialize calls and retry transient battery-sleep disconnects."""
        async with self._io_lock:
            last_err: Exception | None = None
            retry_delays = (1.5, 2.5, 0.0)
            for attempt, delay in enumerate(retry_delays, start=1):
                try:
                    if self._session is None:
                        self._session = await self._handshake()
                    return await action(self._session)
                except TapoDL110AuthError:
                    self._session = None
                    self._token = None
                    raise
                except (httpx.HTTPError, OSError, TapoDL110Error) as err:
                    last_err = err
                    self._session = None
                    if isinstance(err, (httpx.ConnectError, httpx.ConnectTimeout, OSError)):
                        await self._try_prime_arp()
                    if any(
                        tok in str(err).lower()
                        for tok in ("token", "10000", "401", "control-key")
                    ):
                        self._token = None
                    _LOGGER.debug(
                        "Tapo DL110 (%s) attempt %d/%d failed: %s",
                        self.host,
                        attempt,
                        len(retry_delays),
                        err,
                    )
                    if delay > 0:
                        await asyncio.sleep(delay)

            if isinstance(last_err, (httpx.HTTPError, OSError)):
                raise TapoDL110ConnectionError(
                    f"Could not reach Tapo DL110 at {self.host}: {last_err}"
                ) from last_err
            raise TapoDL110Error(
                f"Tapo DL110 request failed after retries: {last_err}"
            ) from last_err

    @staticmethod
    def _parse_device_info(resp: dict[str, Any]) -> TapoLockInfo:
        responses = resp.get("result", {}).get("responses")
        if not isinstance(responses, list) or not responses:
            raise TapoDL110Error(f"Unexpected getDeviceInfo payload: {resp}")
        first = responses[0]
        if first.get("error_code", 0) != 0:
            raise TapoDL110Error(f"getDeviceInfo error: {first}")
        info = first.get("result") or {}
        if "lock_status" not in info:
            raise TapoDL110Error(f"lock_status missing in getDeviceInfo: {info}")
        return TapoLockInfo(
            lock_status=int(info["lock_status"]),
            battery_percentage=(
                int(info["battery_percentage"])
                if info.get("battery_percentage") is not None
                else None
            ),
            at_low_battery=(
                bool(info["at_low_battery"])
                if info.get("at_low_battery") is not None
                else None
            ),
            rssi=int(info["rssi"]) if info.get("rssi") is not None else None,
            signal_level=(
                int(info["signal_level"])
                if info.get("signal_level") is not None
                else None
            ),
            fw_ver=info.get("fw_ver"),
            hw_ver=info.get("hw_ver"),
            model=str(info.get("model") or "DL110"),
            mac=_format_mac(info.get("mac")) or None,
            ip=info.get("ip"),
            nickname=_decode_nickname(info.get("nickname")),
        )

    async def async_get_status(self) -> TapoLockInfo:
        """Fetch current lock status and battery info."""

        async def _op(session: _DlklapSession) -> TapoLockInfo:
            resp = await session.call([{"method": "getDeviceInfo"}])
            return self._parse_device_info(resp)

        return await self._run_with_session(_op)

    async def async_set_locked(self, locked: bool) -> TapoLockInfo:
        """Lock or unlock the deadbolt and verify the final physical state."""
        target = LOCK_STATUS_LOCKED if locked else LOCK_STATUS_UNLOCKED

        async def _op(session: _DlklapSession) -> TapoLockInfo:
            resp = await session.call(
                [
                    {
                        "method": "setLockStatus",
                        "params": {
                            "lock_status": target,
                            "sa_user_id": "local_1",
                        },
                    }
                ]
            )
            responses = resp.get("result", {}).get("responses") or [{}]
            first = responses[0]
            if first.get("error_code") != 0:
                raise TapoDL110Error(f"setLockStatus failed: {resp}")

            # Wait briefly for the motor to finish moving, then confirm state.
            latest: TapoLockInfo | None = None
            for _ in range(6):
                await asyncio.sleep(0.6)
                verify = await session.call([{"method": "getDeviceInfo"}])
                latest = self._parse_device_info(verify)
                if latest.lock_status == target:
                    return latest

            if latest is not None:
                return latest
            raise TapoDL110Error("Failed to read lock status after setLockStatus")

        return await self._run_with_session(_op)
