"""Constants for the zsh_bridge integration."""
from __future__ import annotations

from homeassistant.const import Platform

DOMAIN = "zsh_bridge"
INTEGRATION_VERSION = "1.0.0"

PLATFORMS: list[Platform] = [
    Platform.CLIMATE,
    Platform.FAN,
    Platform.LIGHT,
    Platform.COVER,
]

# ---------------------------------------------------------------------------
# entry.data  (凭据，只在 config flow / reconfigure / reauth 里录入)
# ---------------------------------------------------------------------------
CONF_HOST = "host"
CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONF_GW_DEV = "gw_dev"
CONF_LOCAL_KEY = "local_key"

DATA_KEYS = (
    CONF_HOST,
    CONF_USERNAME,
    CONF_PASSWORD,
    CONF_GW_DEV,
    CONF_LOCAL_KEY,
)

# ---------------------------------------------------------------------------
# entry.options (参数、设备表；不含任何凭据)
# ---------------------------------------------------------------------------
CONF_GATEWAY_POLL_INTERVAL = "gateway_poll_interval"
CONF_TUYA_POLL_INTERVAL = "tuya_poll_interval"
CONF_DEVICES = "devices"

DEFAULT_GATEWAY_POLL_INTERVAL = 8
DEFAULT_TUYA_POLL_INTERVAL = 20

OPTION_DEFAULTS: dict = {
    CONF_GATEWAY_POLL_INTERVAL: DEFAULT_GATEWAY_POLL_INTERVAL,
    CONF_TUYA_POLL_INTERVAL: DEFAULT_TUYA_POLL_INTERVAL,
    CONF_DEVICES: [],
}

OPTION_KEYS = tuple(OPTION_DEFAULTS)

# ---------------------------------------------------------------------------
# 设备元数据
# ---------------------------------------------------------------------------
TRANSPORT_KNX = "knx"
TRANSPORT_TUYA = "tuya"

DEVICE_TYPES = ("ac", "thermostat", "freshair", "light", "curtain")
TYPE_LABELS = {
    "ac": "空调",
    "thermostat": "地暖",
    "freshair": "新风",
    "light": "灯",
    "curtain": "窗帘",
}
TYPE_PLATFORM = {
    "ac": "climate",
    "thermostat": "climate",
    "freshair": "fan",
    "light": "light",
    "curtain": "cover",
}

# 旧 core 的 DP 语义（Tuya 没有 knx[dp].type 可参考）。
NUMERIC_DPS = {"2", "32", "4", "5", "102"}
FRESH_AIR_SPEED_DP = "102"

AC_HVAC_MODE_TO_DP = {
    "auto": 2,
    "cool": 3,
    "dry": 0,
    "heat": 1,
    "fan_only": 9,
}
AC_DP_TO_HVAC_MODE = {v: k for k, v in AC_HVAC_MODE_TO_DP.items()}

FAN_MODE_TO_DP = {"low": 1, "medium": 3, "high": 5}
FAN_DP_TO_MODE = {v: k for k, v in FAN_MODE_TO_DP.items()}

HUB_MODEL = "中枢网关 HC5（KNX HTTP + Tuya 6668）"
SWITCH_MODEL = "复合开关"
MANUFACTURER = "智好生活"

# 网关 HTTP 请求超时（秒）
GATEWAY_TIMEOUT = 6.0
TUYA_TIMEOUT = 4.0


def gateway_hub_identifier(entry_id: str) -> tuple[str, str]:
    """Device registry identifier of the per-entry gateway hub."""
    return (DOMAIN, f"{entry_id}_gateway")


def device_identifier(entry_id: str, aid: str) -> tuple[str, str]:
    """Device registry identifier of one device (aid)."""
    return (DOMAIN, f"{entry_id}_{aid}")


def switch_identifier(entry_id: str, cid: str) -> tuple[str, str]:
    """Device registry identifier of one physical multi-channel switch (cid)."""
    return (DOMAIN, f"{entry_id}::switch::{cid}")


def switch_device_name(cid: str, n_channels: int) -> str:
    """Chinese name of a grouped switch device from its configured channel count."""
    cn = {4: "四", 3: "三", 2: "二"}.get(int(n_channels or 0))
    return f"{cn}路复合开关 {cid}" if cn else f"复合开关 {cid}"


def light_channel_count(devices, cid: str) -> int:
    """Number of configured light channels sharing one cid."""
    return sum(
        1
        for dev in devices or []
        if dev.get("type") == "light"
        and str(dev.get("cid") or "").strip() == str(cid)
    )


def device_transport(dev: dict) -> str:
    """Derive transport from the device shape (old config semantics)."""
    return TRANSPORT_KNX if "knx" in dev else TRANSPORT_TUYA


def merged_options(entry) -> dict:
    """Return the full options dict with defaults filled in (shallow copy)."""
    options = entry.options if entry is not None else {}
    return {**OPTION_DEFAULTS, **dict(options or {})}


def tuya_credentials(entry_data: dict) -> tuple[str, str]:
    """GW_DEV / GW_LOCAL_KEY, or ("", "") when Tuya is not configured."""
    return (
        str(entry_data.get(CONF_GW_DEV) or "").strip(),
        str(entry_data.get(CONF_LOCAL_KEY) or "").strip(),
    )
