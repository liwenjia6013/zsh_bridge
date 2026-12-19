"""核心状态机：设备表、状态缓存、命令路由（KNX 网关 HTTP / 涂鸦本地协议）。"""
from __future__ import annotations

import json
import logging
import threading

from .gateway import Gateway
from .tuya_local import TuyaLocal

log = logging.getLogger("core")

# 数值型 dp（温度/模式/风速）；其余按开关布尔处理（与 ESP32 固件语义一致）
NUMERIC_DPS = {"2", "32", "4", "5", "102"}


def _truthy(v) -> bool:
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    if s in ("true", "on", "open", "1"):
        return True
    if s in ("false", "off", "close", "0"):
        return False
    try:
        return float(s) > 0
    except ValueError:
        return False


def is_numeric_dp(dev: dict, dp: str) -> bool:
    if dp in NUMERIC_DPS:
        return True
    if dp == "24" and dev.get("type") == "thermostat":
        return True
    return False


def is_temp_dp(dev: dict, dp: str) -> bool:
    return dp in ("2", "32") or (dp == "24" and dev.get("type") == "thermostat")


class Core:
    def __init__(self, cfg: dict, gateway: Gateway, tuya: TuyaLocal):
        self.cfg = cfg
        self.gw = gateway
        self.tuya = tuya
        self.lock = threading.RLock()
        self.devices: dict[str, dict] = {d["aid"]: d for d in cfg["devices"]}
        self.state: dict[str, dict] = {aid: {} for aid in self.devices}
        # 巴法云主题表默认补 dp
        topics = []
        for t in cfg["bemfa"]["topics"]:
            tt = dict(t)
            dev = self.devices.get(tt["device"])
            if dev is not None:
                tt.setdefault("dp", dev.get("state_dp", "1"))
                tt["dp"] = str(tt["dp"])
                topics.append(tt)
            else:
                log.warning("bemfa 主题 %s 绑定的设备 %s 不存在，忽略", tt["topic"], tt["device"])
        cfg["bemfa"]["topics"] = topics
        self.ha = None      # 由 main 注入
        self.bemfa = None
        self._poll_idx = 0
        self.last_knx_poll = {"ts": 0, "ok": None, "module": None}
        self.last_tuya_poll = {"ts": 0, "ok": None}

    # ---------------- 命令执行 ----------------
    def execute(self, aid: str, dp: str, value) -> bool:
        """执行一条控制命令。value 允许 'true'/'false'/数值字符串/'open'/'close'/'stop'。"""
        dev = self.devices.get(aid)
        if not dev:
            log.warning("execute: 未知设备 %s", aid)
            return False
        ok = False
        if dev["transport"] == "knx":
            m = dev.get("knx", {}).get(str(dp))
            if not m:
                log.warning("execute: %s 没有 dp %s 的 KNX 映射", aid, dp)
                return False
            if int(m["type"]) == 0:
                v = 1 if _truthy(value) else 0
                ok = self.gw.control_knx(m["addr"], 0, v)
                norm = bool(v)
            else:
                v = int(float(value))
                ok = self.gw.control_knx(m["addr"], int(m["type"]), v)
                norm = v
        else:  # tuya local
            cid = dev.get("cid")
            if not cid:
                log.warning("execute: %s 缺少 cid", aid)
                return False
            if dev.get("type") == "curtain" and str(dp) == str(dev.get("state_dp", "1")):
                s = str(value).strip().lower()
                if s in ("open", "true", "on", "1"):
                    tv, norm = "open", True
                elif s in ("close", "false", "off", "0"):
                    tv, norm = "close", False
                elif s == "stop":
                    tv, norm = "stop", "stop"
                else:
                    log.warning("execute: 窗帘值无法识别 %r", value)
                    return False
                ok = self.tuya.set_dp(cid, str(dp), tv)
            elif is_numeric_dp(dev, str(dp)):
                v = int(float(value))
                ok = self.tuya.set_dp(cid, str(dp), v)
                norm = v
            else:
                b = _truthy(value)
                ok = self.tuya.set_dp(cid, str(dp), b)
                norm = b
        if ok:
            self._update(aid, str(dp), norm)
            log.info("[exec] %s dp%s=%s -> OK", aid, dp, value)
        return ok

    # ---------------- 状态更新与发布 ----------------
    def _update(self, aid: str, dp: str, val, publish: bool = True) -> None:
        if val is None:
            return
        with self.lock:
            st = self.state.setdefault(aid, {})
            changed = st.get(dp) != val
            st[dp] = val
            if not publish:
                return
            dev = self.devices.get(aid)
            if dev is None:
                return
            if is_temp_dp(dev, dp):
                topic = "temp_state" if dp in ("2", "32") else "temp_current"
                if self.ha:
                    self.ha.publish_temp(aid, topic, dp, val)
            else:
                if self.ha:
                    self.ha.publish_state(aid, st)
                if changed and self.bemfa:
                    self.bemfa.sync_state(aid, dp, val)

    def state_json(self, aid: str) -> str:
        with self.lock:
            return json.dumps(self.state.get(aid, {}), ensure_ascii=False)

    # ---------------- 轮询 ----------------
    def poll_knx_step(self) -> None:
        mods = [d for d in self.devices.values()
                if d["transport"] == "knx" and d.get("module")]
        if not mods:
            return
        self._poll_idx %= len(mods)
        dev = mods[self._poll_idx]
        self._poll_idx += 1
        data = self.gw.query_knx(dev["module"])
        import time as _t
        self.last_knx_poll = {"ts": _t.time(), "ok": data is not None,
                              "module": dev.get("module")}
        if not data:
            return
        for dp, raw in data.items():
            if raw is None:
                continue
            dp = str(dp)
            if is_numeric_dp(dev, dp):
                try:
                    val = int(float(raw))
                except (TypeError, ValueError):
                    val = raw
            else:
                val = _truthy(raw)
            self._update(dev["aid"], dp, val)

    def poll_tuya(self) -> None:
        cids = sorted({d["cid"] for d in self.devices.values()
                       if d["transport"] == "tuya" and d.get("cid")})
        if not cids:
            return
        res = self.tuya.status_many(cids)
        import time as _t
        self.last_tuya_poll = {"ts": _t.time(), "ok": bool(res)}
        for dev in self.devices.values():
            if dev["transport"] != "tuya":
                continue
            dps = res.get(dev.get("cid"))
            if not dps:
                continue
            dp = str(dev.get("dp", dev.get("state_dp", "1")))
            if dp not in dps:
                continue
            raw = dps[dp]
            if dev.get("type") == "curtain" and dp == str(dev.get("state_dp", "1")):
                s = str(raw).strip().lower()
                val = True if s in ("open", "true", "1") else (False if s in ("close", "false", "0") else s)
            elif is_numeric_dp(dev, dp):
                try:
                    val = int(float(raw))
                except (TypeError, ValueError):
                    val = raw
            else:
                val = _truthy(raw) if isinstance(raw, (bool, int, str)) else raw
            self._update(dev["aid"], dp, val)

    def mark_all_online(self) -> None:
        if self.ha:
            for aid in self.devices:
                self.ha.publish_availability(aid, True)
