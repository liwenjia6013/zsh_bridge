"""巴法云 MQTT（小爱/米家入口）——mqtt.bemfa.com:9501, clientId=uid。"""
from __future__ import annotations

import logging
import threading

import paho.mqtt.client as mqtt

log = logging.getLogger("bemfa")


class Bemfa:
    def __init__(self, cfg: dict, core):
        self.cfg = cfg
        self.core = core
        b = cfg["bemfa"]
        self.uid = b.get("uid") or ""
        self.server = b.get("server", "mqtt.bemfa.com")
        self.port = int(b.get("port", 9501))
        self.topics = b.get("topics", [])
        self.enabled = bool(self.uid and self.topics)
        self.connected = threading.Event()
        self._last_raw: dict[str, str] = {}
        self._client = None

    def start(self):
        if not self.enabled:
            log.info("巴法云未启用（BEMFA_UID 为空或主题表为空）")
            return
        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=self.uid)
        c.username_pw_set(self.uid, "")
        c.on_connect = self._on_connect
        c.on_message = self._on_message
        c.on_disconnect = self._on_disconnect
        c.connect_async(self.server, self.port, keepalive=60)
        c.loop_start()
        self._client = c

    def stop(self):
        if self._client:
            self._client.loop_stop()
            self._client.disconnect()

    def _on_disconnect(self, *a):
        self.connected.clear()
        log.warning("巴法云断开")

    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        if reason_code != 0:
            log.warning("巴法云连接失败 %s", reason_code)
            return
        self.connected.set()
        for t in self.topics:
            client.subscribe(t["topic"], qos=1)
        log.info("巴法云已连接，订阅 %d 主题", len(self.topics))

    def _on_message(self, client, userdata, msg):
        raw = msg.payload.decode("utf-8", "replace").strip()
        topic = msg.topic
        prev = self._last_raw.get(topic)
        if prev == raw:
            return  # 回显去重
        self._last_raw[topic] = raw
        for t in self.topics:
            if t["topic"] != topic:
                continue
            aid = t["device"]
            kind = t.get("kind", "light")
            dp = str(t.get("dp", "1"))
            if kind == "ac":
                if raw == "on":
                    self.core.execute(aid, "1", "true")
                elif raw == "off":
                    self.core.execute(aid, "1", "false")
                elif raw.startswith("on#"):
                    try:
                        temp = int(raw[3:])
                    except ValueError:
                        return
                    if 5 <= temp <= 35:
                        self.core.execute(aid, "2", str(temp))
            elif kind == "curtain":
                if raw == "on":
                    self.core.execute(aid, dp, "open")
                elif raw == "off":
                    self.core.execute(aid, dp, "close")
            else:  # light / switch / socket
                if raw in ("on", "off"):
                    self.core.execute(aid, dp, "true" if raw == "on" else "false")

    def sync_state(self, aid: str, dp: str, val) -> None:
        """设备状态变化 → 回写主题（on/off），供巴法云控制台/米家显示。"""
        if not self._client or not self.connected.is_set():
            return
        is_on = val is True or (val not in (False, None, "stop") and
                                (str(val).lower() in ("true", "open", "on") or
                                 (isinstance(val, (int, float)) and val > 0)))
        raw = "on" if is_on else "off"
        for t in self.topics:
            if t.get("kind") == "scene":
                continue
            if t["device"] != aid or str(t.get("dp", "1")) != str(dp):
                continue
            if self._last_raw.get(t["topic"]) == raw:
                continue
            self._last_raw[t["topic"]] = raw
            self._client.publish(t["topic"], raw, qos=1, retain=False)
            log.info("bemfa sync %s = %s", t["topic"], raw)
