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
        # per-device 开合反向（docs/design-curtain-invert.md）；缺省 False = 旧行为
        self._invert = bool(device.get("invert"))
        # 最近一次确定的 open/closed 判定；"stop" 保持这个值（设计 §6.3）。
        self._last_is_closed: bool | None = None

    @property
    def is_closed(self):
        raw = self._state.get(self._state_dp)
        if raw is None:
            return None
        if isinstance(raw, bool):
            closed = not raw
        else:
            s = str(raw).strip().lower()
            if s in ("open", "true", "1"):
                closed = False
            elif s in ("close", "closed", "false", "0"):
                closed = True
            elif s == "stop":
                # stop 返回上次（已按 invert 算过的）判定；从未见过 open/close 时 unknown。
                return self._last_is_closed
            else:
                return None
        if self._invert:
            closed = not closed
        self._last_is_closed = closed
        return closed

    async def async_open_cover(self, **kwargs) -> None:
        # invert：open_cover 发 close，close_cover 发 open；stop 不变
        await self.async_execute(self._state_dp, "close" if self._invert else "open")

    async def async_close_cover(self, **kwargs) -> None:
        await self.async_execute(self._state_dp, "open" if self._invert else "close")

    async def async_stop_cover(self, **kwargs) -> None:
        await self.async_execute(self._state_dp, "stop")
