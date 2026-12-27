"""Light platform: on/off only (ColorMode.ONOFF)."""
from __future__ import annotations

from homeassistant.components.light import ColorMode, LightEntity
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import truthy
from .entity import ZshEntity


async def async_setup_entry(hass, entry, async_add_entities: AddEntitiesCallback) -> None:
    runtime = entry.runtime_data
    entities = []
    for dev in runtime.devices:
        if dev.get("type") != "light":
            continue
        coordinator = runtime.coordinator_for_device(dev)
        if coordinator is None:
            continue
        entities.append(ZshLightEntity(coordinator, entry, dev))
    async_add_entities(entities)


class ZshLightEntity(ZshEntity, LightEntity):
    _attr_supported_color_modes = {ColorMode.ONOFF}
    _attr_color_mode = ColorMode.ONOFF

    def __init__(self, coordinator, entry, device: dict) -> None:
        super().__init__(coordinator, entry, device)
        self._state_dp = str(device.get("state_dp") or device.get("dp") or "1")
        # grouped switch device has several light entities → unique default suffix.
        # entity_registry.name (user renames) still wins over _attr_name.
        self._attr_name = f"dp{self._state_dp}"

    @property
    def is_on(self):
        raw = self._state.get(self._state_dp)
        if raw is None:
            return None
        return truthy(raw)

    async def async_turn_on(self, **kwargs) -> None:
        await self.async_execute(self._state_dp, True)

    async def async_turn_off(self, **kwargs) -> None:
        await self.async_execute(self._state_dp, False)
