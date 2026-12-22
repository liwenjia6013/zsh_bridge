"""Cover platform: curtain (open / close / stop, no position)."""
from __future__ import annotations

from homeassistant.components.cover import (
    CoverDeviceClass,
    CoverEntity,
    CoverEntityFeature,
)
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import ZshEntity

_COVER_FEATURES = (
    CoverEntityFeature.OPEN | CoverEntityFeature.CLOSE | CoverEntityFeature.STOP
)


async def async_setup_entry(hass, entry, async_add_entities: AddEntitiesCallback) -> None:
    runtime = entry.runtime_data
    entities = []
    for dev in runtime.devices:
        if dev.get("type") != "curtain":
            continue
        coordinator = runtime.coordinator_for_device(dev)
        if coordinator is None:
            continue
        entities.append(ZshCoverEntity(coordinator, entry, dev))
    async_add_entities(entities)


class ZshCoverEntity(ZshEntity, CoverEntity):
    _attr_device_class = CoverDeviceClass.CURTAIN
    _attr_supported_features = _COVER_FEATURES

    def __init__(self, coordinator, entry, device: dict) -> None:
        super().__init__(coordinator, entry, device)
        self._state_dp = str(device.get("state_dp") or device.get("dp") or "1")
        # 最近一次确定的 open/closed 判定；"stop" 保持这个值（设计 §6.3）。
        self._last_is_closed: bool | None = None

    @property
    def is_closed(self):
        raw = self._state.get(self._state_dp)
        if raw is None:
            return None
        if isinstance(raw, bool):
            self._last_is_closed = not raw
            return self._last_is_closed
        s = str(raw).strip().lower()
        if s in ("open", "true", "1"):
            self._last_is_closed = False
            return False
        if s in ("close", "closed", "false", "0"):
            self._last_is_closed = True
            return True
        if s == "stop":
            # stop 后保持最近一次状态；从未见过 open/close 时仍为 unknown。
            return self._last_is_closed
        return None

    async def async_open_cover(self, **kwargs) -> None:
        await self.async_execute(self._state_dp, "open")

    async def async_close_cover(self, **kwargs) -> None:
        await self.async_execute(self._state_dp, "close")

    async def async_stop_cover(self, **kwargs) -> None:
        await self.async_execute(self._state_dp, "stop")
