"""配置加载：config.yaml（设备表/主题表） + secrets.env（凭据），应用与配置分离。"""
from __future__ import annotations

import os
import yaml

DEFAULTS = {
    "mqtt": {"host": "127.0.0.1", "port": 1883, "base_topic": "zhsh",
             "discovery_prefix": "homeassistant"},
    "gateway": {"host": "192.168.1.100", "poll_interval": 8},
    "tuya": {"poll_interval": 20},
    "bemfa": {"server": "mqtt.bemfa.com", "port": 9501, "topics": []},
    "web": {"port": 8080},
}


def _read_secrets(path: str) -> dict:
    """极简 KEY=VALUE 解析（支持 # 注释、引号）。"""
    out = {}
    if not os.path.isfile(path):
        return out
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            v = v.strip().strip('"').strip("'")
            out[k.strip()] = v
    return out


def load(config_dir: str) -> dict:
    """返回合并后的运行配置。

    config_dir/
      config.yaml   —— 设备表 / 巴法云主题表 / 网络地址（无凭据，可进 git）
      secrets.env   —— GW_USER / GW_PASS / GW_DEV / GW_LOCAL_KEY / BEMFA_UID / MQTT_HOST ...
    环境变量优先级高于 secrets.env。
    """
    cfg_path = os.path.join(config_dir, "config.yaml")
    with open(cfg_path, encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}

    secrets = _read_secrets(os.path.join(config_dir, "secrets.env"))
    for k, v in os.environ.items():
        if v:
            secrets[k] = v

    cfg.setdefault("mqtt", {})
    cfg.setdefault("gateway", {})
    cfg.setdefault("tuya", {})
    cfg.setdefault("bemfa", {})
    cfg.setdefault("web", {})
    for sec, defaults in DEFAULTS.items():
        for k, v in defaults.items():
            cfg[sec].setdefault(k, v)

    # 环境变量覆盖
    cfg["mqtt"]["host"] = secrets.get("MQTT_HOST") or cfg["mqtt"]["host"]
    if secrets.get("MQTT_PORT"):
        cfg["mqtt"]["port"] = int(secrets["MQTT_PORT"])
    if secrets.get("MQTT_USER"):
        cfg["mqtt"]["user"] = secrets["MQTT_USER"]
    if secrets.get("MQTT_PASS"):
        cfg["mqtt"]["password"] = secrets["MQTT_PASS"]
    cfg["gateway"]["host"] = secrets.get("GW_HOST") or cfg["gateway"]["host"]

    # 凭据（仅放内存 / secrets.env）
    secrets_used = {
        "gw_user": secrets.get("GW_USER", "admin"),
        "gw_pass": secrets.get("GW_PASS", ""),
        "gw_dev": secrets.get("GW_DEV", ""),
        "gw_local_key": secrets.get("GW_LOCAL_KEY", ""),
        "bemfa_uid": secrets.get("BEMFA_UID", ""),
    }
    cfg["_secrets"] = secrets_used

    # 设备表归一化
    devices = []
    for d in cfg.get("devices", []) or []:
        dev = dict(d)
        dev.setdefault("type", "light")
        dev["aid"] = str(dev["aid"])
        dev["name"] = str(dev.get("name", dev["aid"]))
        if "knx" in dev:
            dev["transport"] = "knx"
            dev["knx"] = {str(k): {"addr": str(v["addr"]), "type": int(v["type"])}
                          for k, v in dev["knx"].items()}
            dev.setdefault("state_dp", "1")
            dev["module"] = str(dev.get("module", ""))
        else:
            dev["transport"] = "tuya"
            if dev.get("cid") and dev.get("dp") is not None:
                dev["dp"] = str(dev["dp"])
                dev.setdefault("state_dp", dev["dp"])
            elif dev.get("cid"):
                dev["dp"] = str(dev.get("state_dp", "1"))
                dev["state_dp"] = dev["dp"]
        if dev.get("temp_dp") is not None:
            dev["temp_dp"] = str(dev["temp_dp"])
        devices.append(dev)
    cfg["devices"] = devices

    # 巴法云主题表归一化
    topics = []
    for t in cfg["bemfa"].get("topics", []) or []:
        tt = dict(t)
        tt["topic"] = str(tt["topic"])
        tt["device"] = str(tt["device"])
        tt.setdefault("kind", "light")
        topics.append(tt)
    cfg["bemfa"]["topics"] = topics
    cfg["bemfa"]["uid"] = secrets_used["bemfa_uid"]
    return cfg
