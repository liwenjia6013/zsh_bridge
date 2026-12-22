"""DataUpdateCoordinator implementations for KNX (HTTP) and Tuya (LAN 6668).

Requests rhythm is identical to the old bridge:

* one KNX module per ``gateway_poll_interval`` (default 8s), rotating;
* one ``status_many(cids)`` per ``tuya_poll_interval`` (default 20s).

All blocking I/O runs in the executor, serialised by one ``asyncio.Lock`` per
transport (this also protects the non-thread-safe ``requests.Session``).
"""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigEntryAuthFailed
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    NUMERIC_DPS,
    TRANSPORT_KNX,
    TRANSPORT_TUYA,
    device_transport,
)
from .gateway import Gateway, GatewayAuthError, GatewayConnectionError

_LOGGER = logging.getLogger(__name__)

_MISSING = object()


# ---------------------------------------------------------------------------
# State normalisation helpers (old core semantics)
# ---------------------------------------------------------------------------
def truthy(value) -> bool:
    """Old core ``_truthy``: strings true/on/open/1/... and numbers > 0."""
    if isinstance(value, bool):
        return value
    s = str(value).strip().lower()
    if s in ("true", "on", "open", "1"):
        return True
    if s in ("false", "off", "close", "0"):
        return False
    try:
        return float(s) > 0
    except ValueError:
        return False


def is_numeric_dp(dev: dict, dp: str) -> bool:
    dp = str(dp)
    if dp in NUMERIC_DPS:
        return True
    return dp == "24" and dev.get("type") == "thermostat"


def normalize_knx_value(dtype, raw):
    """KNX dp value by mapping type: 0 -> bool, 1/2 -> int if possible."""
    try:
        dtype = int(dtype)
    except (TypeError, ValueError):
        dtype = 2
    if dtype == 0:
        return truthy(raw)
    try:
        return int(float(raw))
    except (TypeError, ValueError):
        return raw


def normalize_tuya_value(dev: dict, dp: str, raw):
    """Tuya dp value: curtain strings, numeric dps int, otherwise bool."""
    dp = str(dp)
    if dev.get("type") == "curtain" and dp == str(dev.get("state_dp", "1")):
        s = str(raw).strip().lower()
        if s in ("open", "true", "1"):
            return True
        if s in ("close", "false", "0"):
            return False
        return s if s else None
    if is_numeric_dp(dev, dp):
        try:
            return int(float(raw))
        except (TypeError, ValueError):
            return raw
    if isinstance(raw, (bool, int, str)):
        return truthy(raw)
    return raw


# ---------------------------------------------------------------------------
# Base coordinator
# ---------------------------------------------------------------------------
class ZshCoordinator(DataUpdateCoordinator[dict[str, dict[str, Any]]]):
    """Shared base: executor calls, locks, state dict, command execution."""

    transport: str = ""

    def __init__(
        self,
        hass: HomeAssistant,
        logger: logging.Logger,
        *,
        config_entry: ConfigEntry,
        name: str,
        update_interval: timedelta,
        devices: list[dict],
    ) -> None:
        super().__init__(
            hass,
            logger,
            config_entry=config_entry,
            name=name,
            update_interval=update_interval,
        )
        self.devices: list[dict] = [d for d in devices if device_transport(d) == self.transport]
        self.devices_by_aid: dict[str, dict] = {d["aid"]: d for d in self.devices}
        self._state: dict[str, dict[str, Any]] = {d["aid"]: {} for d in self.devices}
        self._io_lock = asyncio.Lock()
        self.data = self._state

    # -- state helpers ---------------------------------------------------
    def device_state(self, aid: str) -> dict:
        return self._state.get(aid, {})

    def _set_state(self, aid: str, dp: str, val) -> bool:
        if val is None:
            return False
        st = self._state.setdefault(aid, {})
        old = st.get(dp, _MISSING)
        if old is not _MISSING and old == val:
            return False
        st[dp] = val
        return True

    # -- executor helper -------------------------------------------------
    async def _run(self, func, *args):
        """Run blocking I/O in executor, serialised with the transport lock."""
        async with self._io_lock:
            return await self.hass.async_add_executor_job(func, *args)

    # -- commands --------------------------------------------------------
    async def async_execute(self, aid: str, dp: str, value) -> bool:
        """Execute a control command (call from event loop)."""
        raise NotImplementedError

    async def async_shutdown(self) -> None:
        await super().async_shutdown()


# ---------------------------------------------------------------------------
# KNX coordinator
# ---------------------------------------------------------------------------
class KnxCoordinator(ZshCoordinator):
    transport = TRANSPORT_KNX

    def __init__(
        self,
        hass: HomeAssistant,
        logger: logging.Logger,
        *,
        config_entry: ConfigEntry,
        gateway: Gateway,
        devices: list[dict],
        update_interval: timedelta,
    ) -> None:
        super().__init__(
            hass,
            logger,
            config_entry=config_entry,
            name="zsh_bridge KNX",
            update_interval=update_interval,
            devices=devices,
        )
        self.gateway = gateway
        modules: list[str] = []
        for dev in self.devices:
            module = str(dev.get("module") or "").strip()
            if module and module not in modules:
                modules.append(module)
        self._modules = modules
        self._poll_index = 0

    @property
    def modules(self) -> list[str]:
        return list(self._modules)

    async def _async_update_data(self) -> dict[str, dict[str, Any]]:
        if not self._modules:
            return self._state
        module = self._modules[self._poll_index]
        self._poll_index = (self._poll_index + 1) % len(self._modules)
        try:
            data = await self._run(self.gateway.query_knx, module)
        except GatewayAuthError as err:
            raise ConfigEntryAuthFailed("网关登录被拒，请重新验证网关密码。") from err
        except GatewayConnectionError as err:
            raise UpdateFailed(f"连接网关失败：{err}") from err
        if data is None:
            raise UpdateFailed(f"queryKnx 无响应（module {module}）")

        for dev in self.devices:
            if str(dev.get("module") or "") != module:
                continue
            knx = dev.get("knx") or {}
            for dp_raw, raw in data.items():
                if raw is None:
                    continue
                dp = str(dp_raw)
                spec = knx.get(dp)
                if not isinstance(spec, dict):
                    continue
                val = normalize_knx_value(spec.get("type"), raw)
                self._set_state(dev["aid"], dp, val)
        return self._state

    async def async_execute(self, aid: str, dp: str, value) -> bool:
        dev = self.devices_by_aid.get(aid)
        if dev is None:
            return False
        spec = (dev.get("knx") or {}).get(str(dp))
        if not isinstance(spec, dict):
            return False
        dtype = int(spec.get("type", 0))
        if dtype == 0:
            v = 1 if truthy(value) else 0
            norm = bool(v)
        else:
            try:
                v = int(float(value))
            except (TypeError, ValueError):
                return False
            norm = v
        try:
            ok = await self._run(
                self.gateway.control_knx, spec.get("addr", ""), dtype, v
            )
        except GatewayAuthError as err:
            self.config_entry.async_start_reauth_if_available(self.hass)
            raise HomeAssistantError("网关登录凭据已失效，请重新验证网关密码。") from err
        except GatewayConnectionError as err:
            _LOGGER.warning("controlKnx connection error: %s", err)
            ok = False
        if ok:
            changed = self._set_state(aid, str(dp), norm)
            if changed:
                self.async_update_listeners()
        return bool(ok)


# ---------------------------------------------------------------------------
# Tuya coordinator
# ---------------------------------------------------------------------------
class TuyaCoordinator(ZshCoordinator):
    transport = TRANSPORT_TUYA

    def __init__(
        self,
        hass: HomeAssistant,
        logger: logging.Logger,
        *,
        config_entry: ConfigEntry,
        tuya,
        devices: list[dict],
        update_interval: timedelta,
    ) -> None:
        super().__init__(
            hass,
            logger,
            config_entry=config_entry,
            name="zsh_bridge Tuya",
            update_interval=update_interval,
            devices=devices,
        )
        self.tuya = tuya
        self._cids = sorted({d["cid"] for d in self.devices if d.get("cid")})

    @property
    def cids(self) -> list[str]:
        return list(self._cids)

    async def _async_update_data(self) -> dict[str, dict[str, Any]]:
        if not self._cids:
            return self._state
        if self.tuya is None:
            raise UpdateFailed("未配置 Zigbee 网关凭据（GW_DEV / GW_LOCAL_KEY）")
        res = await self._run(self.tuya.status_many, self._cids)
        if not res:
            raise UpdateFailed("status_many 无响应")
        for dev in self.devices:
            dps = res.get(dev.get("cid"))
            if not isinstance(dps, dict):
                continue
            for dp_raw, raw in dps.items():
                if raw is None:
                    continue
                dp = str(dp_raw)
                val = normalize_tuya_value(dev, dp, raw)
                self._set_state(dev["aid"], dp, val)
        return self._state

    async def async_execute(self, aid: str, dp: str, value) -> bool:
        dev = self.devices_by_aid.get(aid)
        if dev is None or self.tuya is None:
            return False
        cid = dev.get("cid")
        if not cid:
            return False
        dp = str(dp)
        if dev.get("type") == "curtain" and dp == str(dev.get("state_dp", "1")):
            s = str(value).strip().lower()
            if s in ("open", "true", "on", "1"):
                tv, norm = "open", True
            elif s in ("close", "false", "off", "0"):
                tv, norm = "close", False
            elif s == "stop":
                tv, norm = "stop", "stop"
            else:
                return False
        elif is_numeric_dp(dev, dp):
            try:
                tv = int(float(value))
            except (TypeError, ValueError):
                return False
            norm = tv
        else:
            tv = truthy(value)
            norm = tv
        try:
            ok = await self._run(self.tuya.set_dp, cid, dp, tv)
        except Exception as err:  # noqa: BLE001 - tinytuya can raise anything
            _LOGGER.warning("tuya set_dp error: %s", err)
            ok = False
        if ok:
            changed = self._set_state(aid, dp, norm)
            if changed:
                self.async_update_listeners()
        return bool(ok)
