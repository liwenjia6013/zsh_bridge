"""Common entity plumbing: DeviceInfo, unique_id, state helpers, commands."""
from __future__ import annotations

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    DOMAIN,
    INTEGRATION_VERSION,
    MANUFACTURER,
    TYPE_LABELS,
    device_identifier,
    gateway_hub_identifier,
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
        self._attr_device_info = DeviceInfo(
            identifiers={device_identifier(entry.entry_id, self._aid)},
            name=device.get("name") or self._aid,
            manufacturer=MANUFACTURER,
            model=TYPE_LABELS.get(device.get("type", ""), device.get("type", "")),
            via_device=gateway_hub_identifier(entry.entry_id),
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
