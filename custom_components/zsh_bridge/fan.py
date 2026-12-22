"""Fan platform: freshair → FanEntity (preset_mode low/medium/high)."""
from __future__ import annotations

from homeassistant.components.fan import FanEntity, FanEntityFeature
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import FAN_DP_TO_MODE, FAN_MODE_TO_DP, FRESH_AIR_SPEED_DP
from .coordinator import truthy
from .entity import ZshEntity

FAN_PRESET_MODES = ["low", "medium", "high"]


async def async_setup_entry(hass, entry, async_add_entities: AddEntitiesCallback) -> None:
    runtime = entry.runtime_data
    entities = []
    for dev in runtime.devices:
        if dev.get("type") != "freshair":
            continue
        coordinator = runtime.coordinator_for_device(dev)
        if coordinator is None:
            continue
        entities.append(ZshFanEntity(coordinator, entry, dev))
    async_add_entities(entities)


class ZshFanEntity(ZshEntity, FanEntity):
    _attr_preset_modes = list(FAN_PRESET_MODES)
    _attr_supported_features = (
        FanEntityFeature.TURN_ON
        | FanEntityFeature.TURN_OFF
        | FanEntityFeature.PRESET_MODE
    )

    def __init__(self, coordinator, entry, device: dict) -> None:
        super().__init__(coordinator, entry, device)
        self._state_dp = str(device.get("state_dp") or "39")
        self._speed_dp = FRESH_AIR_SPEED_DP

    @property
    def is_on(self):
        raw = self._state.get(self._state_dp)
        if raw is None:
            return None
        return truthy(raw)

    @property
    def preset_mode(self):
        try:
            value = int(float(self._state.get(self._speed_dp)))
        except (TypeError, ValueError):
            return None
        return FAN_DP_TO_MODE.get(value)

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        value = FAN_MODE_TO_DP.get(str(preset_mode))
        if value is None:
            raise ServiceValidationError(f"不支持的风档：{preset_mode}")
        await self.async_execute(self._speed_dp, value)

    async def async_turn_on(
        self,
        percentage: int | None = None,
        preset_mode: str | None = None,
        **kwargs,
    ) -> None:
        """HA 2026.8.3 calls fan turn_on with (percentage, preset_mode, **kwargs).

        This fan has no SET_SPEED capability, so ``percentage`` is ignored.
        A ``preset_mode`` (validated by HA or below) is applied before turning on.
        """
        if preset_mode is not None:
            await self.async_set_preset_mode(preset_mode)
        await self.async_execute(self._state_dp, True)

    async def async_turn_off(self, **kwargs) -> None:
        await self.async_execute(self._state_dp, False)
