"""Common entity plumbing: DeviceInfo, unique_id, state helpers, commands."""
from __future__ import annotations

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    INTEGRATION_VERSION,
    MANUFACTURER,
    SWITCH_MODEL,
    TYPE_LABELS,
    device_identifier,
    light_channel_count,
    switch_device_name,
    switch_identifier,
)
from .coordinator import ZshCoordinator


class ZshEntity(CoordinatorEntity[ZshCoordinator]):
    """Base for all zsh_bridge main entities (one entity per aid)."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: ZshCoordinator, entry, device: dict) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._device = device
        self._aid = device["aid"]
        self._attr_unique_id = f"{entry.entry_id}_{self._aid}"
        # has_entity_name + name None => entity display name is the device name
        self._attr_name = None
        self._attr_device_info = self._build_device_info(coordinator, entry, device)

    @staticmethod
    def _build_device_info(coordinator, entry, device: dict) -> DeviceInfo:
        """light with cid → one shared physical switch device; else legacy per-aid.

        There is no gateway hub device / via_device any more
        (docs/design-device-grouping.md).
        """
        cid = str(device.get("cid") or "").strip()
        if device.get("type") == "light" and cid:
            devices = list(getattr(coordinator, "devices", None) or [])
            if not devices:
                runtime = getattr(entry, "runtime_data", None)
                devices = list(getattr(runtime, "devices", None) or [device])
            n_channels = light_channel_count(devices, cid) or 1
            return DeviceInfo(
                identifiers={switch_identifier(entry.entry_id, cid)},
                name=switch_device_name(cid, n_channels),
                manufacturer=MANUFACTURER,
                model=SWITCH_MODEL,
                sw_version=INTEGRATION_VERSION,
            )
        return DeviceInfo(
            identifiers={device_identifier(entry.entry_id, device["aid"])},
            name=device.get("name") or device["aid"],
            manufacturer=MANUFACTURER,
            model=TYPE_LABELS.get(device.get("type", ""), device.get("type", "")),
            sw_version=INTEGRATION_VERSION,
        )

    # -- state helpers ---------------------------------------------------
    @property
    def _state(self) -> dict:
        return self.coordinator.device_state(self._aid)

    def state_get(self, dp, default=None):
        if dp is None:
            return default
        return self._state.get(str(dp), default)

    # -- command helper --------------------------------------------------
    async def async_execute(self, dp, value) -> bool:
        ok = await self.coordinator.async_execute(self._aid, str(dp), value)
        if not ok:
            raise HomeAssistantError(
                f"网关未响应：{self._device.get('name', self._aid)} 未能执行，请稍后重试。"
            )
        return True

    def has_dp(self, dp) -> bool:
        if dp is None:
            return False
        if "knx" in self._device:
            return str(dp) in (self._device.get("knx") or {})
        return True
