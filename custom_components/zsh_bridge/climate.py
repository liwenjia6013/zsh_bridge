"""Climate platform: ac (5) + thermostat (1) → one ClimateEntity per aid."""
from __future__ import annotations

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACMode,
)
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    AC_DP_TO_HVAC_MODE,
    AC_HVAC_MODE_TO_DP,
    FAN_DP_TO_MODE,
    FAN_MODE_TO_DP,
)
from .coordinator import truthy
from .entity import ZshEntity

AC_HVAC_MODES = [
    HVACMode.OFF,
    HVACMode.AUTO,
    HVACMode.COOL,
    HVACMode.DRY,
    HVACMode.HEAT,
    HVACMode.FAN_ONLY,
]
THERMOSTAT_HVAC_MODES = [HVACMode.OFF, HVACMode.HEAT]
FAN_MODES = ["low", "medium", "high"]


async def async_setup_entry(hass, entry, async_add_entities: AddEntitiesCallback) -> None:
    runtime = entry.runtime_data
    entities: list = []
    for dev in runtime.devices:
        if dev.get("type") not in ("ac", "thermostat"):
            continue
        coordinator = runtime.coordinator_for_device(dev)
        if coordinator is None:
            continue
        entities.append(ZshClimateEntity(coordinator, entry, dev))
    async_add_entities(entities)


def _int_or_none(value):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


class ZshClimateEntity(ZshEntity, ClimateEntity):
    """ac / thermostat mapped from the KNX DP state."""

    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_target_temperature_step = 1
    _attr_precision = 1.0

    def __init__(self, coordinator, entry, device: dict) -> None:
        super().__init__(coordinator, entry, device)
        self._is_ac = device.get("type") == "ac"
        self._state_dp = str(device.get("state_dp") or "1")
        self._temp_dp = device.get("temp_dp")
        self._knx = device.get("knx") or {}
        self._attr_hvac_modes = list(AC_HVAC_MODES if self._is_ac else THERMOSTAT_HVAC_MODES)

        features = ClimateEntityFeature.TURN_ON | ClimateEntityFeature.TURN_OFF
        if self._temp_dp is not None:
            features |= ClimateEntityFeature.TARGET_TEMPERATURE
            self._attr_min_temp = device.get("temp_min")
            self._attr_max_temp = device.get("temp_max")
        if self._is_ac and "5" in self._knx:
            features |= ClimateEntityFeature.FAN_MODE
            self._attr_fan_modes = list(FAN_MODES)
        self._attr_supported_features = features

    # ------------------------------------------------------------------
    # state properties
    # ------------------------------------------------------------------
    @property
    def hvac_mode(self) -> HVACMode | None:
        raw = self._state.get(self._state_dp)
        if raw is None:
            return None
        if not truthy(raw):
            return HVACMode.OFF
        if not self._is_ac:
            return HVACMode.HEAT
        mode = AC_DP_TO_HVAC_MODE.get(_int_or_none(self._state.get("4")))
        return HVACMode(mode) if mode else None

    @property
    def target_temperature(self):
        if self._temp_dp is None:
            return None
        val = self._state.get(str(self._temp_dp))
        return float(val) if isinstance(val, (int, float)) else val

    @property
    def current_temperature(self):
        # 无当前温度 DP；不伪造。
        return None

    @property
    def fan_mode(self):
        if not self._is_ac or "5" not in self._knx:
            return None
        val = _int_or_none(self._state.get("5"))
        return FAN_DP_TO_MODE.get(val) if val is not None else None

    # ------------------------------------------------------------------
    # commands
    # ------------------------------------------------------------------
    def _check_temp(self, temperature) -> int:
        if self._temp_dp is None:
            raise ServiceValidationError("该设备没有配置设定温度 DP。")
        try:
            temp = float(temperature)
        except (TypeError, ValueError) as err:
            raise ServiceValidationError("目标温度无效。") from err
        lo = self._device.get("temp_min")
        hi = self._device.get("temp_max")
        if lo is not None and hi is not None and not (lo <= temp <= hi):
            raise ServiceValidationError(f"目标温度需在 {lo}–{hi}°C 之间。")
        return int(round(temp))

    async def async_set_temperature(self, **kwargs) -> None:
        temperature = kwargs.get(ATTR_TEMPERATURE)
        if temperature is None:
            return
        temp = self._check_temp(temperature)
        await self.async_execute(self._temp_dp, temp)

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        if hvac_mode == HVACMode.OFF:
            await self.async_execute(self._state_dp, False)
            return
        if not self._is_ac:
            if hvac_mode != HVACMode.HEAT:
                raise ServiceValidationError(f"不支持的模式：{hvac_mode}")
            if not truthy(self._state.get(self._state_dp)):
                await self.async_execute(self._state_dp, True)
            return
        mode_value = AC_HVAC_MODE_TO_DP.get(str(hvac_mode))
        if mode_value is None:
            raise ServiceValidationError(f"不支持的模式：{hvac_mode}")
        if not truthy(self._state.get(self._state_dp)):
            await self.async_execute(self._state_dp, True)
        if "4" in self._knx:
            await self.async_execute("4", mode_value)

    async def async_set_fan_mode(self, fan_mode: str) -> None:
        if not self._is_ac or "5" not in self._knx:
            raise ServiceValidationError("该设备不支持风档。")
        value = FAN_MODE_TO_DP.get(str(fan_mode))
        if value is None:
            raise ServiceValidationError(f"不支持的风档：{fan_mode}")
        await self.async_execute("5", value)

    async def async_turn_on(self) -> None:
        await self.async_execute(self._state_dp, True)

    async def async_turn_off(self) -> None:
        await self.async_execute(self._state_dp, False)
