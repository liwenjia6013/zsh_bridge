"""Home Assistant MQTT 发现 + 命令/状态（与 ESP32 固件同一套 zhsh/<aid>/* 约定）。"""
from __future__ import annotations

import json
import logging
import threading

import paho.mqtt.client as mqtt

log = logging.getLogger("ha_mqtt")


class HaMqtt:
    def __init__(self, cfg: dict, core):
        self.cfg = cfg
        self.core = core
        self.base = cfg["mqtt"]["base_topic"]
        self.prefix = cfg["mqtt"]["discovery_prefix"]
        self.mqtt_host = cfg["mqtt"]["host"]
        self.mqtt_port = int(cfg["mqtt"]["port"])
        self.user = cfg["mqtt"].get("user")
        self.password = cfg["mqtt"].get("password")
        self.connected = threading.Event()
        self.discovery_ts = 0
        self.discovery_count = 0
        self._client = None

    # ---------- MQTT ----------
    def start(self):
        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="zsh_bridge")
        if self.user:
            c.username_pw_set(self.user, self.password or "")
        c.on_connect = self._on_connect
        c.on_message = self._on_message
        c.on_disconnect = self._on_disconnect
        c.connect_async(self.mqtt_host, self.mqtt_port, keepalive=30)
        c.loop_start()
        self._client = c

    def stop(self):
        if self._client:
            self._client.loop_stop()
            self._client.disconnect()

    def _on_disconnect(self, *a):
        self.connected.clear()
        log.warning("MQTT 断开")

    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        if reason_code != 0:
            log.warning("MQTT 连接失败 %s", reason_code)
            return
        log.info("MQTT connected (%s:%s)", self.mqtt_host, self.mqtt_port)
        self.connected.set()
        for aid in self.core.devices:
            client.subscribe(f"{self.base}/{aid}/set", qos=1)
            client.subscribe(f"{self.base}/{aid}/temp_set", qos=1)
        self.publish_discovery()
        self.core.mark_all_online()

    # ---------- 命令 ----------
    def _on_message(self, client, userdata, msg):
        topic = msg.topic
        prefix = self.base + "/"
        if not topic.startswith(prefix):
            return
        rest = topic[len(prefix):]
        if "/" not in rest:
            return
        aid, suffix = rest.split("/", 1)
        dev = self.core.devices.get(aid)
        if not dev:
            return
        raw = msg.payload.decode("utf-8", "replace").strip()
        try:
            doc = json.loads(raw)
        except Exception:  # noqa: BLE001
            doc = None
        if suffix == "temp_set":
            try:
                temp = int(doc) if isinstance(doc, (int, float)) else int(float(raw))
            except (TypeError, ValueError):
                return
            lo, hi = int(dev.get("temp_min", 5)), int(dev.get("temp_max", 35))
            if not (lo <= temp <= hi):
                log.warning("temp %d 超范围(%d-%d)", temp, lo, hi)
                return
            tdp = dev.get("temp_dp") or "2"
            self.core.execute(aid, str(tdp), str(temp))
            return
        if suffix == "set":
            if isinstance(doc, dict) and "dp" in doc:
                dp = str(doc["dp"])
                v = doc.get("value")
                if isinstance(v, bool):
                    v = "true" if v else "false"
                elif isinstance(v, (int, float)):
                    v = str(int(v)) if float(v).is_integer() else str(v)
                self.core.execute(aid, dp, str(v))
            elif isinstance(doc, bool):
                self.core.execute(aid, dev["state_dp"], "true" if doc else "false")
            else:
                self.core.execute(aid, dev["state_dp"], raw)

    # ---------- 发现/发布 ----------
    def _device_json(self, dev: dict) -> dict:
        return {
            "identifiers": [f"zhsh_{dev['aid']}"],
            "name": dev["name"],
            "manufacturer": "deepsmart(KNX via 智好生活)",
            "model": dev["type"],
            "via_device": "ha_bridge",
        }

    def _avail(self, aid: str) -> dict:
        return {
            "availability_topic": f"{self.base}/{aid}/availability",
            "payload_available": "online",
            "payload_not_available": "offline",
        }

    def publish_discovery(self):
        c = self._client
        if not c:
            return
        base, prefix = self.base, self.prefix
        for dev in self.core.devices.values():
            aid, name, typ = dev["aid"], dev["name"], dev["type"]
            eid = f"zhsh_{aid}"
            devj = self._device_json(dev)
            avail = self._avail(aid)
            state_dp = dev.get("state_dp", "1")
            sw = {
                "name": name,
                "unique_id": eid,
                "command_topic": f"{base}/{aid}/set",
                "state_topic": f"{base}/{aid}/state",
                "payload_on": "true",
                "payload_off": "false",
                "state_on": "true",
                "state_off": "false",
                "value_template": "{{ value_json['" + state_dp + "'] | lower }}",
                **avail,
                "device": devj,
            }
            c.publish(f"{prefix}/switch/{eid}/config", json.dumps(sw, ensure_ascii=False),
                      qos=1, retain=True)
            c.publish(f"{base}/{aid}/availability", "online", qos=1, retain=True)
            temp_hi = int(dev.get("temp_max", 0) if dev.get("temp_dp") else 0)
            if temp_hi > 0:
                num = {
                    "name": name + " 温度设定",
                    "unique_id": eid + "_temp",
                    "command_topic": f"{base}/{aid}/temp_set",
                    "state_topic": f"{base}/{aid}/temp_state",
                    "value_template": "{{ value_json['" + str(dev.get("temp_dp")) + "'] }}",
                    "min": int(dev.get("temp_min", 5)),
                    "max": temp_hi,
                    "step": 1,
                    "unit_of_measurement": "℃",
                    **avail,
                    "device": devj,
                }
                c.publish(f"{prefix}/number/{eid}_temp/config",
                          json.dumps(num, ensure_ascii=False), qos=1, retain=True)
            if typ == "thermostat":
                cur = {
                    "name": name + " 当前温度",
                    "unique_id": eid + "_cur",
                    "state_topic": f"{base}/{aid}/temp_current",
                    "value_template": "{{ value_json['24'] }}",
                    "unit_of_measurement": "℃",
                    "device": devj,
                }
                c.publish(f"{prefix}/sensor/{eid}_cur/config",
                          json.dumps(cur, ensure_ascii=False), qos=1, retain=True)
                valve = {
                    "name": name + " 阀门",
                    "unique_id": eid + "_valve",
                    "state_topic": f"{base}/{aid}/valve",
                    "value_template": "{{ value_json['36'] }}",
                    "device": devj,
                }
                c.publish(f"{prefix}/sensor/{eid}_valve/config",
                          json.dumps(valve, ensure_ascii=False), qos=1, retain=True)
        log.info("HA discovery published (%d 台)", len(self.core.devices))
        import time as _t
        self.discovery_ts = _t.time()
        self.discovery_count = len(self.core.devices)

    def publish_state(self, aid: str, state: dict):
        c = self._client
        if not c or not self.connected.is_set():
            return
        c.publish(f"{self.base}/{aid}/state",
                  json.dumps(state, ensure_ascii=False), qos=1, retain=True)

    def publish_temp(self, aid: str, suffix: str, dp: str, val):
        c = self._client
        if not c or not self.connected.is_set():
            return
        c.publish(f"{self.base}/{aid}/{suffix}",
                  json.dumps({dp: val}, ensure_ascii=False), qos=1, retain=True)

    def publish_availability(self, aid: str, online: bool):
        c = self._client
        if not c or not self.connected.is_set():
            return
        c.publish(f"{self.base}/{aid}/availability", "online" if online else "offline",
                  qos=1, retain=True)
