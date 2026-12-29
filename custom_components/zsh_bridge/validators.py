"""Shared validators for Config Flow / Options Flow / import-export.

Pure-python (no Home Assistant imports) so it can be unit-tested directly.
Problems carry a translation ``key`` plus an optional ``detail`` that the flow
puts into ``description_placeholders``.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

import yaml

from .const import (
    CONF_GATEWAY_POLL_INTERVAL,
    CONF_TUYA_POLL_INTERVAL,
    DEFAULT_GATEWAY_POLL_INTERVAL,
    DEFAULT_TUYA_POLL_INTERVAL,
    DEVICE_TYPES,
)

AID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$")
DP_RE = re.compile(r"^\d+$")
ADDR_RE = re.compile(r"^\d+/\d+/\d+$")
HOST_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")

# zh-Hans message templates. The same texts live in translations/zh-Hans.json
# (used for UI errors); validators only use them to build detail strings.
MESSAGES = {
    "invalid_host": "只填 IP 或主机名，例如 192.168.1.2；不要带 http:// 或端口。",
    "cannot_connect": "无法连接网关。请确认 HA 能访问这个地址，且网关已上电。",
    "invalid_auth": "网关登录失败：用户名或密码不正确。",
    "unknown": "发生了未知错误，请查看 HA 系统日志后再试。",
    "invalid_yaml": "config.yaml 不是有效的 YAML：{detail}。请检查缩进或粘贴是否完整。",
    "invalid_import": "导入内容里没有 devices 列表（或不是列表）。请粘贴完整 config.yaml。",
    "invalid_devices": "设备表校验失败：{detail}。请到旧 config.yaml 修正后重试。",
    "import_file_missing": "没有找到 /config/zsh_bridge_import.yaml，请先把旧 config.yaml 复制到该路径或直接粘贴。",
    "gw_dev_required": "请填写网关设备 ID（GW_DEV）。",
    "local_key_required": "启用 Zigbee 需要 localKey（GW_LOCAL_KEY）。",
    "invalid_interval": "轮询间隔需为 2–3600 的整数。",
    "invalid_aid": "aid 只能包含字母、数字、- 和 _，且不能包含空格（最长 48 位）。",
    "duplicate_aid": "aid 已存在：{detail}。",
    "missing_name": "请填写设备名称。",
    "name_too_long": "设备名称最长 64 个字符。",
    "invalid_type": "设备类型无效，只能是 ac / thermostat / freshair / light / curtain。",
    "knx_map_required": '请至少添加一条 KNX 映射；格式：1: {addr: "12/1/0", type: 0}',
    "invalid_dp": "DP 必须是数字字符串。",
    "duplicate_dp": "DP {detail} 重复。",
    "invalid_knx_addr": "KNX 地址格式应为「段/段/段」，例如 12/1/0。",
    "invalid_knx_type": "type 只能是 0（开关）、1（枚举）或 2（数值）。",
    "state_dp_not_in_knx": "state_dp 必须是 KNX 映射里的 DP 键。",
    "temp_dp_not_in_knx": "temp_dp 必须是 KNX 映射里的 DP 键。",
    "temp_range": "温度范围需满足 0 ≤ 最低 < 最高 ≤ 50。",
    "state_dp_invalid": "state_dp 必须是数字字符串。",
    "temp_dp_invalid": "temp_dp 必须是数字字符串。",
    "missing_cid": "请填写 cid（Zigbee 节点 id）。",
    "missing_module": "请填写 KNX 模块 ID。",
    "device_must_be_object": "设备必须是对象。",
}


def message(key: str, detail: str = "") -> str:
    """Format a zh-Hans message template (used for detail strings)."""
    tmpl = MESSAGES.get(key, key)
    try:
        return tmpl.format(detail=detail)
    except Exception:  # noqa: BLE001
        return tmpl


@dataclass(frozen=True)
class Problem:
    """One validation problem: field name, translation key, optional detail."""

    field: str
    key: str
    detail: str = ""

    @property
    def text(self) -> str:
        return message(self.key, self.detail)


def _as_int(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str) and re.fullmatch(r"[+-]?\d+", value.strip()):
        return int(value.strip())
    return None


def _dp_str(value) -> str:
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def check_host(value) -> tuple[str | None, str | None]:
    """Validate a bare IP / hostname (no scheme, port or path)."""
    if not isinstance(value, str):
        return None, "invalid_host"
    s = value.strip()
    if not s or len(s) > 253 or "://" in s or "/" in s or ":" in s or not HOST_RE.match(s):
        return None, "invalid_host"
    return s, None


def check_interval(value) -> tuple[int | None, str | None]:
    i = _as_int(value)
    if i is None or i < 2 or i > 3600:
        return None, "invalid_interval"
    return i, None


def validate_poll_params(data: dict) -> tuple[dict, list[Problem]]:
    """Validate the 2 writable poll parameters (option keys)."""
    errors: list[Problem] = []
    gw, err = check_interval(data.get(CONF_GATEWAY_POLL_INTERVAL))
    if err:
        errors.append(Problem(CONF_GATEWAY_POLL_INTERVAL, err))
    tuya, err = check_interval(data.get(CONF_TUYA_POLL_INTERVAL))
    if err:
        errors.append(Problem(CONF_TUYA_POLL_INTERVAL, err))
    out = {
        CONF_GATEWAY_POLL_INTERVAL: gw,
        CONF_TUYA_POLL_INTERVAL: tuya,
    }
    if errors:
        return out, errors
    return out, []


# ---------------------------------------------------------------------------
# KNX map helpers
# ---------------------------------------------------------------------------
def _duplicate_knx_key(text: str) -> str | None:
    """Return the first duplicated top-level DP key text (yaml.safe_load merges them)."""
    try:
        node = yaml.compose(text)
    except yaml.YAMLError:
        return None
    if not isinstance(node, yaml.MappingNode):
        return None
    seen: set[str] = set()
    for key_node, _value_node in node.value:
        if not isinstance(key_node, yaml.ScalarNode):
            continue
        key = str(key_node.value).strip()
        if key in seen:
            return key
        seen.add(key)
    return None


def parse_knx_text(text) -> tuple[dict, list[Problem]]:
    """Parse the multiline YAML/JSON text of a KNX map into {dp: {addr,type}}."""
    problems: list[Problem] = []
    if not isinstance(text, str) or not text.strip():
        return {}, [Problem("knx_yaml", "knx_map_required")]
    dup = _duplicate_knx_key(text)
    if dup is not None:
        return {}, [Problem("knx_yaml", "duplicate_dp", dup)]
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        return {}, [Problem("knx_yaml", "knx_map_required", str(exc).splitlines()[0])]
    if raw is None or raw == {}:
        return {}, [Problem("knx_yaml", "knx_map_required")]
    if not isinstance(raw, dict):
        return {}, [Problem("knx_yaml", "knx_map_required")]
    out: dict[str, dict] = {}
    for key, spec in raw.items():
        kk = _dp_str(key)
        if not DP_RE.match(kk):
            problems.append(Problem("knx_yaml", "invalid_dp", kk))
            continue
        if kk in out:
            problems.append(Problem("knx_yaml", "duplicate_dp", kk))
            continue
        if not isinstance(spec, dict):
            problems.append(Problem("knx_yaml", "knx_map_required", kk))
            continue
        addr = str(spec.get("addr") or "").strip()
        if not ADDR_RE.match(addr):
            problems.append(Problem("knx_yaml", "invalid_knx_addr", kk))
        dtype = _as_int(spec.get("type"))
        if dtype not in (0, 1, 2):
            problems.append(Problem("knx_yaml", "invalid_knx_type", kk))
            dtype = 0
        out[kk] = {"addr": addr, "type": dtype}
    return out, problems


def format_knx_map(knx: dict) -> str:
    """Render a KNX map as the canonical multiline text used by the form."""
    lines = []
    for dp in sorted(knx, key=lambda x: (not str(x).isdigit(), str(x))):
        spec = knx[dp]
        lines.append(
            f'"{dp}": {{addr: "{spec.get("addr", "")}", type: {int(spec.get("type", 0))}}}'
        )
    return "\n".join(lines)


def _knx_object_problems(knx, base_field: str) -> tuple[dict, list[Problem]]:
    """Validate a raw knx mapping object coming from config.yaml import."""
    problems: list[Problem] = []
    out: dict[str, dict] = {}
    if not isinstance(knx, dict) or not knx:
        return {}, [Problem(base_field, "knx_map_required")]
    for key, spec in knx.items():
        kk = _dp_str(key)
        if not DP_RE.match(kk):
            problems.append(Problem(base_field, "invalid_dp", kk))
            continue
        if kk in out:
            problems.append(Problem(base_field, "duplicate_dp", kk))
            continue
        if not isinstance(spec, dict):
            problems.append(Problem(base_field, "knx_map_required"))
            continue
        addr = str(spec.get("addr") or "").strip()
        if not ADDR_RE.match(addr):
            problems.append(Problem(base_field, "invalid_knx_addr", kk))
        dtype = _as_int(spec.get("type"))
        if dtype not in (0, 1, 2):
            problems.append(Problem(base_field, "invalid_knx_type", kk))
            dtype = 0
        out[kk] = {"addr": addr, "type": dtype}
    return out, problems


# ---------------------------------------------------------------------------
# Device normalisation
# ---------------------------------------------------------------------------
def _temp_problems(dev: dict, idx: int | None) -> tuple[dict, list[Problem]]:
    """Validate optional temp_dp / temp_min / temp_max. Returns fields to add."""
    problems: list[Problem] = []
    if dev.get("temp_dp") in (None, ""):
        return {}, problems
    td = _dp_str(dev.get("temp_dp"))
    pre = f"devices[{idx}]" if idx is not None else ""
    if not DP_RE.match(td):
        problems.append(Problem(f"{pre}.temp_dp" if pre else "temp_dp", "temp_dp_invalid"))
    mn = _as_int(dev.get("temp_min"))
    mx = _as_int(dev.get("temp_max"))
    if mn is None or mx is None or not (0 <= mn < mx <= 50):
        problems.append(
            Problem(f"{pre}.temp_min" if pre else "temp_min", "temp_range")
        )
    return {"temp_dp": td, "temp_min": mn, "temp_max": mx}, problems


def normalize_device(raw: dict, idx: int | None = None) -> tuple[dict, list[Problem]]:
    """Normalise one device dict (config.yaml / form shape) into stored shape.

    The stored shape never includes the derived ``transport`` key: KNX devices
    have ``knx``; Zigbee devices have ``cid``/``dp``.
    """
    pre = f"devices[{idx}]" if idx is not None else ""
    problems: list[Problem] = []
    if not isinstance(raw, dict):
        return {}, [Problem(pre or "devices", "device_must_be_object")]

    aid = str(raw.get("aid") or "").strip()
    if not AID_RE.match(aid):
        problems.append(Problem(f"{pre}.aid" if pre else "aid", "invalid_aid"))

    name = str(raw.get("name") or "").strip()
    if not name:
        problems.append(Problem(f"{pre}.name" if pre else "name", "missing_name"))
    elif len(name) > 64:
        problems.append(Problem(f"{pre}.name" if pre else "name", "name_too_long"))

    typ = str(raw.get("type") or "light").strip()
    if typ not in DEVICE_TYPES:
        problems.append(Problem(f"{pre}.type" if pre else "type", "invalid_type"))

    tr = raw.get("transport")
    if tr == "knx":
        is_knx = True
    elif tr in ("zigbee", "tuya"):
        is_knx = False
    else:
        is_knx = "knx" in raw

    if is_knx:
        knx, knx_problems = _knx_object_problems(raw.get("knx"), f"{pre}.knx" if pre else "knx")
        problems.extend(knx_problems)
        module = str(raw.get("module") or "").strip()
        if not module:
            problems.append(Problem(f"{pre}.module" if pre else "module", "missing_module"))
        sd_raw = raw.get("state_dp")
        sd = _dp_str(sd_raw) if sd_raw not in (None, "") else "1"
        if not DP_RE.match(sd):
            problems.append(Problem(f"{pre}.state_dp" if pre else "state_dp", "state_dp_invalid"))
        elif knx and sd not in knx:
            problems.append(
                Problem(f"{pre}.state_dp" if pre else "state_dp", "state_dp_not_in_knx")
            )
        tf, tp = _temp_problems(raw, idx)
        problems.extend(tp)
        if tf.get("temp_dp") and knx and tf["temp_dp"] not in knx:
            problems.append(
                Problem(f"{pre}.temp_dp" if pre else "temp_dp", "temp_dp_not_in_knx")
            )
        obj: dict = {
            "aid": aid,
            "name": name,
            "type": typ,
            "module": module,
            "state_dp": sd,
        }
        if tf:
            obj.update(tf)
        obj["knx"] = knx
        if typ == "curtain" and raw.get("invert") is True:
            obj["invert"] = True
        return obj, problems

    cid = str(raw.get("cid") or "").strip()
    if not cid or re.search(r"\s", cid):
        problems.append(Problem(f"{pre}.cid" if pre else "cid", "missing_cid"))
    dp = _dp_str(raw.get("dp"))
    if not DP_RE.match(dp):
        problems.append(Problem(f"{pre}.dp" if pre else "dp", "invalid_dp"))
    sd_raw = raw.get("state_dp")
    sd = _dp_str(sd_raw) if sd_raw not in (None, "") else dp
    if sd and not DP_RE.match(sd):
        problems.append(Problem(f"{pre}.state_dp" if pre else "state_dp", "state_dp_invalid"))
    tf, tp = _temp_problems(raw, idx)
    problems.extend(tp)
    obj = {
        "aid": aid,
        "name": name,
        "type": typ,
        "cid": cid,
        "dp": dp,
        "state_dp": sd,
    }
    if tf:
        obj.update(tf)
    if typ == "curtain" and raw.get("invert") is True:
        obj["invert"] = True
    return obj, problems


def validate_devices(data) -> tuple[list, list[str], list[Problem]]:
    """Validate a devices list (import path). Returns (devices, warnings, problems)."""
    if not isinstance(data, list):
        return [], [], [Problem("devices", "invalid_import")]
    out: list = []
    warnings: list[str] = []
    problems: list[Problem] = []
    seen: dict[str, int] = {}
    cid_counter: dict[str, int] = {}
    for i, raw in enumerate(data):
        dev, probs = normalize_device(raw, i)
        problems.extend(probs)
        aid = dev.get("aid") if dev else None
        if aid:
            if aid in seen:
                problems.append(Problem(f"devices[{i}].aid", "duplicate_aid", aid))
            else:
                seen[aid] = i
        if dev:
            cid = dev.get("cid")
            if cid:
                cid_counter[cid] = cid_counter.get(cid, 0) + 1
            out.append(dev)
    for _cid, n in cid_counter.items():
        if n > 1:
            warnings.append(f"同一 cid 已被 {n} 个 aid 使用，确认是否多回路。")
    return out, warnings, problems


# ---------------------------------------------------------------------------
# Import / export
# ---------------------------------------------------------------------------
class ImportProblem(Exception):
    """Raised when the pasted config.yaml cannot be accepted."""

    def __init__(self, key: str, detail: str = ""):
        super().__init__(detail or key)
        self.key = key
        self.detail = detail


def _ns(raw, *keys):
    cur = raw
    for k in keys:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(k)
    return cur


def parse_import_yaml(text: str) -> dict:
    """Parse a pasted old config.yaml into the pending import structure.

    Returns dict: devices, gateway_poll_interval, tuya_poll_interval, host,
    summary, warnings.

    Raises ImportProblem(key, detail) with key in invalid_yaml / invalid_import /
    invalid_devices.
    """
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        detail = str(exc).splitlines()[0] if str(exc) else "语法错误"
        raise ImportProblem("invalid_yaml", detail) from exc
    if not isinstance(raw, dict) or not isinstance(raw.get("devices"), list):
        raise ImportProblem("invalid_import")

    devices, warnings, probs = validate_devices(raw["devices"])
    if probs:
        raise ImportProblem("invalid_devices", probs[0].text)

    gw_i = _as_int(_ns(raw, "gateway", "poll_interval"))
    tuya_i = _as_int(_ns(raw, "tuya", "poll_interval"))
    problems: list[Problem] = []
    if gw_i is None or gw_i < 2 or gw_i > 3600:
        problems.append(Problem("gateway_poll_interval", "invalid_interval"))
        gw_i = DEFAULT_GATEWAY_POLL_INTERVAL
    if tuya_i is None or tuya_i < 2 or tuya_i > 3600:
        problems.append(Problem("tuya_poll_interval", "invalid_interval"))
        tuya_i = DEFAULT_TUYA_POLL_INTERVAL
    if problems:
        raise ImportProblem("invalid_import", problems[0].text)

    host = str(_ns(raw, "gateway", "host") or "").strip()
    out = {
        "devices": devices,
        "gateway_poll_interval": gw_i,
        "tuya_poll_interval": tuya_i,
        "host": host,
        "summary": build_import_summary(devices, gw_i, tuya_i),
        "warnings": warnings,
    }
    return out


def build_import_summary(devices: list, gw: int, tuya: int) -> str:
    counts: dict[str, int] = {}
    for d in devices:
        counts[d.get("type", "light")] = counts.get(d.get("type", "light"), 0) + 1
    parts = [f"{counts[t]} {t}" for t in DEVICE_TYPES if counts.get(t)]
    return "解析成功：{} 台设备（{}），KNX 轮询 {} 秒、Zigbee 轮询 {} 秒。".format(
        len(devices), " · ".join(parts) if parts else "无", gw, tuya
    )


def export_options_yaml(options: dict) -> str:
    """Current options -> YAML text (no credentials; round-trippable)."""
    doc = {
        "gateway": {
            "poll_interval": options.get(
                CONF_GATEWAY_POLL_INTERVAL, DEFAULT_GATEWAY_POLL_INTERVAL
            )
        },
        "tuya": {
            "poll_interval": options.get(
                CONF_TUYA_POLL_INTERVAL, DEFAULT_TUYA_POLL_INTERVAL
            )
        },
        "devices": options.get("devices", []),
    }
    return yaml.safe_dump(doc, allow_unicode=True, sort_keys=False)


def compare_summary(old: dict, new: dict) -> str:
    """Summary of what an options-level YAML import would change."""
    od = {d.get("aid"): d for d in old.get("devices", []) if isinstance(d, dict)}
    nd = {d.get("aid"): d for d in new.get("devices", []) if isinstance(d, dict)}
    added = len(set(nd) - set(od))
    removed = len(set(od) - set(nd))
    modified = sum(1 for k in set(od) & set(nd) if od[k] != nd[k])
    return (
        f"设备 {len(od)} → {len(nd)}（新增 {added} · 修改 {modified} · 删除 {removed}）；"
        f"轮询 {old.get(CONF_GATEWAY_POLL_INTERVAL, DEFAULT_GATEWAY_POLL_INTERVAL)}s → "
        f"{new.get(CONF_GATEWAY_POLL_INTERVAL, DEFAULT_GATEWAY_POLL_INTERVAL)}s，"
        f"{old.get(CONF_TUYA_POLL_INTERVAL, DEFAULT_TUYA_POLL_INTERVAL)}s → "
        f"{new.get(CONF_TUYA_POLL_INTERVAL, DEFAULT_TUYA_POLL_INTERVAL)}s"
    )


def options_from_import(parsed: dict) -> dict:
    """Turn a parsed import into the full options dict (without credentials)."""
    return {
        CONF_GATEWAY_POLL_INTERVAL: parsed["gateway_poll_interval"],
        CONF_TUYA_POLL_INTERVAL: parsed["tuya_poll_interval"],
        "devices": parsed["devices"],
    }
