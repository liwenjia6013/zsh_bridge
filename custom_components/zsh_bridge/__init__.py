"""智好生活桥 — Home Assistant custom integration (HACS).

Local-only KNX HTTP gateway + Tuya LAN v3.5 (6668).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .const import (
    CONF_DEVICES,
    CONF_GATEWAY_POLL_INTERVAL,
    CONF_GW_DEV,
    CONF_HOST,
    CONF_LOCAL_KEY,
    CONF_PASSWORD,
    CONF_TUYA_POLL_INTERVAL,
    CONF_USERNAME,
    DOMAIN,
    GATEWAY_TIMEOUT,
    HUB_MODEL,
    INTEGRATION_VERSION,
    MANUFACTURER,
    PLATFORMS,
    TUYA_TIMEOUT,
    TYPE_PLATFORM,
    device_transport,
    gateway_hub_identifier,
    merged_options,
    tuya_credentials,
)
from .coordinator import KnxCoordinator, TuyaCoordinator, ZshCoordinator
from .gateway import Gateway
from .tuya_local import TuyaLocal

_LOGGER = logging.getLogger(__name__)


@dataclass
class ZshBridgeRuntime:
    """Everything tied to one config entry's lifetime."""

    entry: ConfigEntry
    gateway: Gateway
    tuya: TuyaLocal | None
    knx: KnxCoordinator | None
    tuya_coord: TuyaCoordinator | None
    devices: list[dict]
    #: per-entry scan concurrency guard (docs/design-discovery.md §4.8)
    scan_in_progress: bool = False

    def device_for(self, aid: str) -> dict | None:
        for dev in self.devices:
            if dev.get("aid") == aid:
                return dev
        return None

    def coordinator_for_device(self, dev: dict) -> ZshCoordinator | None:
        return self.knx if device_transport(dev) == "knx" else self.tuya_coord

    async def async_execute(self, aid: str, dp: str, value) -> bool:
        """Execute a DP command through the correct transport coordinator."""
        dev = self.device_for(aid)
        if dev is None:
            _LOGGER.warning("未知设备 aid=%s", aid)
            return False
        coordinator = self.coordinator_for_device(dev)
        if coordinator is None:
            _LOGGER.warning("设备 %s 的传输 coordinator 不存在", aid)
            return False
        return await coordinator.async_execute(aid, dp, value)


async def _async_cleanup(hass: HomeAssistant, runtime: ZshBridgeRuntime) -> None:
    """Stop coordinators and close the HTTP session."""
    for coordinator in (runtime.knx, runtime.tuya_coord):
        if coordinator is not None:
            try:
                await coordinator.async_shutdown()
            except Exception:  # noqa: BLE001
                _LOGGER.exception("关闭 coordinator 时出错")
    try:
        await hass.async_add_executor_job(runtime.gateway.session.close)
    except Exception:  # noqa: BLE001
        _LOGGER.debug("关闭 gateway session 失败", exc_info=True)


def _prune_stale_entities(hass: HomeAssistant, entry: ConfigEntry, devices: list[dict]) -> None:
    """Remove entity-registry entries for devices that no longer exist / changed platform."""
    registry = er.async_get(hass)
    expected = {
        (TYPE_PLATFORM.get(d.get("type", "light"), "light"), f"{entry.entry_id}_{d.get('aid')}")
        for d in devices
        if d.get("type") in TYPE_PLATFORM
    }
    for ent in er.async_entries_for_config_entry(registry, entry.entry_id):
        if ent.platform != DOMAIN:
            continue
        if (ent.domain, ent.unique_id) not in expected:
            registry.async_remove(ent.entity_id)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    data = entry.data
    options = merged_options(entry)
    devices = list(options.get(CONF_DEVICES) or [])

    host = str(data.get(CONF_HOST) or "").strip()
    gateway = Gateway(
        host,
        str(data.get(CONF_USERNAME) or ""),
        str(data.get(CONF_PASSWORD) or ""),
        timeout=GATEWAY_TIMEOUT,
    )
    gw_dev, local_key = tuya_credentials(data)
    tuya = (
        TuyaLocal(gw_dev, host, local_key, timeout=TUYA_TIMEOUT)
        if gw_dev and local_key
        else None
    )

    knx_devices = [d for d in devices if device_transport(d) == "knx"]
    tuya_devices = [d for d in devices if device_transport(d) == "tuya"]

    knx_coordinator: KnxCoordinator | None = None
    if knx_devices:
        knx_coordinator = KnxCoordinator(
            hass,
            _LOGGER,
            config_entry=entry,
            gateway=gateway,
            devices=knx_devices,
            update_interval=timedelta(
                seconds=int(options.get(CONF_GATEWAY_POLL_INTERVAL, 8))
            ),
        )

    tuya_coordinator: TuyaCoordinator | None = None
    if tuya_devices:
        if tuya is not None:
            tuya_coordinator = TuyaCoordinator(
                hass,
                _LOGGER,
                config_entry=entry,
                tuya=tuya,
                devices=tuya_devices,
                update_interval=timedelta(
                    seconds=int(options.get(CONF_TUYA_POLL_INTERVAL, 20))
                ),
            )
        else:
            _LOGGER.warning(
                "设备表含 Zigbee 设备，但未配置 GW_DEV / GW_LOCAL_KEY；"
                "关闭了 Tuya 传输，这些设备不会生成实体"
            )

    runtime = ZshBridgeRuntime(
        entry=entry,
        gateway=gateway,
        tuya=tuya,
        knx=knx_coordinator,
        tuya_coord=tuya_coordinator,
        devices=devices,
    )

    # 网关 hub 设备（via_device 的落点）
    device_registry = dr.async_get(hass)
    device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={gateway_hub_identifier(entry.entry_id)},
        name=f"智好生活桥（{host}）",
        manufacturer=MANUFACTURER,
        model=HUB_MODEL,
        sw_version=INTEGRATION_VERSION,
    )

    entry.runtime_data = runtime
    _prune_stale_entities(hass, entry, devices)

    try:
        # 首轮刷新：UpdateFailed → ConfigEntryNotReady（HA 自动重试）；
        # ConfigEntryAuthFailed → reauth 流程。
        if knx_coordinator is not None:
            await knx_coordinator.async_config_entry_first_refresh()
        if tuya_coordinator is not None:
            await tuya_coordinator.async_config_entry_first_refresh()
    except Exception:
        await _async_cleanup(hass, runtime)
        raise

    try:
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except Exception:
        await _async_cleanup(hass, runtime)
        raise

    _LOGGER.info(
        "zsh_bridge 已加载：%d 台设备（%d KNX / %d Zigbee）；knx=%s tuya=%s",
        len(devices),
        len(knx_devices),
        len(tuya_devices),
        knx_coordinator is not None,
        tuya_coordinator is not None,
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if not unload_ok:
        return False
    runtime: ZshBridgeRuntime | None = getattr(entry, "runtime_data", None)
    if runtime is not None:
        await _async_cleanup(hass, runtime)
        entry.runtime_data = None
    return True
