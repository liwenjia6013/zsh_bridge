"""智好生活桥 — Home Assistant custom integration (HACS).

Local-only KNX HTTP gateway + Tuya LAN v3.5 (6668).
"""
from __future__ import annotations

import logging
from collections import Counter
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
    INTEGRATION_VERSION,
    MANUFACTURER,
    PLATFORMS,
    SWITCH_MODEL,
    TUYA_TIMEOUT,
    TYPE_PLATFORM,
    device_identifier,
    device_transport,
    gateway_hub_identifier,
    merged_options,
    switch_device_name,
    switch_identifier,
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


def _light_groups(devices: list[dict]) -> dict[str, list[dict]]:
    """Group configured light channels by cid (never by aid prefix)."""
    groups: dict[str, list[dict]] = {}
    for dev in devices or []:
        if dev.get("type") != "light":
            continue
        cid = str(dev.get("cid") or "").strip()
        if not cid:
            continue
        groups.setdefault(cid, []).append(dev)
    return groups


def _dp_sort_key(dev: dict) -> int:
    raw = str(dev.get("state_dp") or dev.get("dp") or "")
    try:
        return int(raw)
    except (TypeError, ValueError):
        return 10**6


def _sync_device_groups_inner(hass, entry: ConfigEntry, devices: list[dict]) -> None:
    """Idempotent: merge per-aid light devices into one switch device per cid.

    docs/design-device-grouping.md: 34 light devices + hub → 10 switch groups,
    no hub / via_device. Only registry device_id links move; entity unique_id /
    entity_id / name / area / labels are untouched.
    """
    device_registry = dr.async_get(hass)
    entity_registry = er.async_get(hass)
    groups = _light_groups(devices)

    # --- 0) compute candidates from the old per-aid light devices ----------
    candidates: dict[str, dict] = {}
    old_light_ids: set[str] = set()
    for cid, members in groups.items():
        pairs: list[tuple[dict, dr.DeviceEntry]] = []
        for dev in members:
            aid = str(dev.get("aid") or "")
            old = device_registry.async_get_device(
                identifiers={device_identifier(entry.entry_id, aid)}
            )
            if old is None:
                continue
            pairs.append((dev, old))
            old_light_ids.add(old.id)

        areas = [
            (old.area_id, _dp_sort_key(dev))
            for dev, old in pairs
            if old.area_id
        ]
        area_choice = None
        area_conflict = False
        if areas:
            counts = Counter(area for area, _ in areas)
            top = max(counts.values())
            area_conflict = len(counts) > 1
            area_choice = min(
                (dp, area) for area, dp in areas if counts[area] == top
            )[1]

        names = {old.name_by_user for _, old in pairs if old.name_by_user}
        name_choice = next(iter(names)) if len(names) == 1 else None
        name_conflict = len(names) > 1

        labels: set[str] = set()
        for _, old in pairs:
            labels |= set(old.labels or ())

        candidates[cid] = {
            "area": area_choice,
            "area_conflict": area_conflict,
            "area_values": sorted({area for area, _ in areas}),
            "name": name_choice,
            "name_conflict": name_conflict,
            "labels": labels,
        }

    hub_before = device_registry.async_get_device(
        identifiers={gateway_hub_identifier(entry.entry_id)}
    )

    # --- 1) create (or get) the 10 switch group devices -------------------
    group_entries: dict[str, dr.DeviceEntry] = {}
    for cid, members in groups.items():
        group = device_registry.async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={switch_identifier(entry.entry_id, cid)},
            name=switch_device_name(cid, len(members)),
            manufacturer=MANUFACTURER,
            model=SWITCH_MODEL,
            sw_version=INTEGRATION_VERSION,
        )
        group_entries[cid] = group
        cand = candidates[cid]

        # §2.4: only fill when the group field is still empty; never override
        # a value the user set later.
        if group.area_id is None and cand["area"]:
            device_registry.async_update_device(group.id, area_id=cand["area"])
            if cand["area_conflict"]:
                _LOGGER.warning(
                    "cid %s 的旧灯设备区域不一致：%s（取 %s）",
                    cid,
                    cand["area_values"],
                    cand["area"],
                )
        if group.name_by_user is None:
            if cand["name"]:
                device_registry.async_update_device(
                    group.id, name_by_user=cand["name"]
                )
            elif cand["name_conflict"]:
                _LOGGER.warning(
                    "cid %s 的 name_by_user 有多个不同值，保留默认名", cid
                )
        merged_labels = set(group.labels or ()) | cand["labels"]
        if merged_labels != set(group.labels or ()):
            device_registry.async_update_device(group.id, labels=merged_labels)

    # --- 2) move light entities to the group, then remove empty old device -
    moved_entities = 0
    removed_old_devices = 0
    for cid, members in groups.items():
        group_id = group_entries[cid].id
        for dev in members:
            aid = str(dev.get("aid") or "")
            old = device_registry.async_get_device(
                identifiers={device_identifier(entry.entry_id, aid)}
            )
            if old is None or old.id == group_id:
                continue
            for ent in er.async_entries_for_device(
                entity_registry, old.id, include_disabled_entities=True
            ):
                if ent.platform != DOMAIN or ent.config_entry_id != entry.entry_id:
                    continue
                entity_registry.async_update_entity(
                    ent.entity_id, device_id=group_id
                )
                moved_entities += 1
            # hard gate: never delete a device that still has any entity
            remaining = er.async_entries_for_device(
                entity_registry, old.id, include_disabled_entities=True
            )
            if not remaining:
                device_registry.async_remove_device(old.id)
                removed_old_devices += 1

    # --- 3) clear via_device_id everywhere BEFORE deleting the hub --------
    via_cleared = 0
    for dev in list(
        dr.async_entries_for_config_entry(device_registry, entry.entry_id)
    ):
        if dev.via_device_id is not None:
            device_registry.async_update_device(dev.id, via_device_id=None)
            via_cleared += 1

    # --- 4) remove the legacy gateway hub (only when it has no entity) -----
    hub_removed = False
    if hub_before is not None:
        hub_now = device_registry.async_get_device(
            identifiers={gateway_hub_identifier(entry.entry_id)}
        )
        if hub_now is not None and not er.async_entries_for_device(
            entity_registry, hub_now.id, include_disabled_entities=True
        ):
            device_registry.async_remove_device(hub_now.id)
            hub_removed = True
            hub_before = hub_now

    # --- 5) legacy cleanup: only zsh-only, entity-less, non-expected --------
    expected: set[tuple[str, str]] = set()
    for cid in groups:
        expected.add(switch_identifier(entry.entry_id, cid))
    for dev in devices or []:
        cid = str(dev.get("cid") or "").strip()
        if dev.get("type") == "light" and cid:
            continue  # covered by the group identifier above
        expected.add(device_identifier(entry.entry_id, str(dev.get("aid") or "")))

    legacy_removed = 0
    for dev in list(
        dr.async_entries_for_config_entry(device_registry, entry.entry_id)
    ):
        if not dev.identifiers or dev.identifiers & expected:
            continue
        if not all(domain == DOMAIN for domain, _ in dev.identifiers):
            continue  # shared with another integration → leave it alone
        if er.async_entries_for_device(
            entity_registry, dev.id, include_disabled_entities=True
        ):
            continue
        device_registry.async_remove_device(dev.id)
        legacy_removed += 1

    # --- 6) one INFO line only when the migration actually changed something
    if old_light_ids or hub_removed or via_cleared or moved_entities:
        final_count = len(
            dr.async_entries_for_config_entry(device_registry, entry.entry_id)
        )
        _LOGGER.info(
            "设备按物理模块合并：%d 个灯设备 → %d 个复合开关设备，%s，共 %d 个设备。",
            len(old_light_ids),
            len(groups),
            "移除 hub" if hub_removed else "无 hub",
            final_count,
        )


def _sync_device_groups(hass, entry: ConfigEntry, devices: list[dict]) -> None:
    """Run the grouping migration; a failure must never fail setup."""
    try:
        _sync_device_groups_inner(hass, entry, devices)
    except Exception:  # noqa: BLE001
        _LOGGER.exception("设备合并迁移失败；保留旧设备，下次重载重试")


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

    entry.runtime_data = runtime
    # 设备与网关一致：按 cid 合并 34 灯设备 → 10 复合开关设备；删旧 hub。
    # 幂等、仅动 device/entity registry，失败只 log 不阻断 setup。
    _sync_device_groups(hass, entry, devices)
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
