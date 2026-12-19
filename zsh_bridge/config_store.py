"""Web 控制台的 config.yaml 读写层。

只处理 config.yaml（不含 secrets.env，也不接受客户端路径）：
  * GET 视图只返回 10 个白名单参数 / devices / topics / rev / shadowed
  * 保存前做字段与跨表校验；失败返回 []errors
  * 同目录临时文件 + fsync + config.yaml.bak + os.replace 原子替换
  * rev = 原文件字节的 sha256；冲突返回 conflict
"""
from __future__ import annotations

import copy
import errno
import hashlib
import os
import re
import stat
import tempfile
import threading
import time

import yaml

from . import config as cfgmod

READONLY_MSG = (
    "config.yaml 当前不可写：请把 docker-compose.yml 的 "
    "./config:/config:ro 改成 :rw 后重建容器。"
)

PARAM_FIELDS = (
    "gateway.host", "gateway.poll_interval", "tuya.poll_interval",
    "web.port", "mqtt.host", "mqtt.port", "mqtt.base_topic",
    "mqtt.discovery_prefix", "bemfa.server", "bemfa.port",
)
PARAM_SET = set(PARAM_FIELDS)

DEVICE_TYPES = ("ac", "thermostat", "freshair", "light", "curtain")
BEMFA_KINDS = ("ac", "light", "switch", "socket", "curtain", "scene")
KIND_CN = {
    "ac": "空调", "light": "灯", "switch": "开关",
    "socket": "插座", "curtain": "窗帘", "scene": "场景",
}
SUFFIX_KIND = {"001": "socket", "002": "light", "005": "ac",
               "006": "switch", "009": "curtain"}

AID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$")
DP_RE = re.compile(r"^\d+$")
ADDR_RE = re.compile(r"^\d+/\d+/\d+$")
PREFIX_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
HOST_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")

HOST_MSG = "主机地址不能包含 http://、端口或路径。"
PORT_MSG = "端口需在 1–65535 之间。"
INTERVAL_MSG = "轮询间隔需为 2–3600 的整数。"
PREFIX_MSG = "只能使用字母、数字、_ . -，且不能为空。"
AID_MSG = "aid 只能包含字母、数字、- 和 _，且不能包含空格（最长 48 位）。"
NAME_MSG = "请填写设备名称。"
CID_MSG = "请填写 cid（Zigbee 节点 id）。"
DP_MSG = "dp 必须是数字字符串，例如 25。"
TEMP_RANGE_MSG = "温度范围需满足 0 ≤ 最低 < 最高 ≤ 50。"
KNX_MAP_MSG = "请至少添加一条 KNX 映射。"
KNX_ADDR_MSG = "KNX 地址格式应为「段/段/段」，例如 12/1/0。"
TOPIC_MSG = "主题不能为空、不能包含空白或 / + #，且不能重复。"
TOPIC_DEVICE_MSG = "绑定的设备不存在，请重新选择。"
TOPIC_DP_MSG = "dp 必须是数字字符串或留空。"

# config.load() 会用这些环境变量覆盖 config.yaml 的对应字段。
SHADOW_ENV = {
    "gateway.host": "GW_HOST",
    "mqtt.host": "MQTT_HOST",
    "mqtt.port": "MQTT_PORT",
}


class ConfigStoreError(Exception):
    """带 HTTP 语义的配置读写错误。"""

    def __init__(self, code: str, msg: str = "", errors=None, status: int = 400):
        super().__init__(msg or code)
        self.code = code
        self.msg = msg
        self.errors = errors or []
        self.status = status

    def payload(self) -> dict:
        out = {"ok": False, "code": self.code}
        if self.msg:
            out["msg"] = self.msg
        if self.errors:
            out["errors"] = self.errors
        return out


def _dig(d, *keys):
    cur = d
    for k in keys:
        if not isinstance(cur, dict) or k not in cur:
            return None
        cur = cur[k]
    return cur


def _as_int(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, str) and re.fullmatch(r"[+-]?\d+", v.strip()):
        return int(v.strip())
    return None


def _dp_str(v) -> str:
    if v is None or isinstance(v, bool):
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def _check_host(v) -> tuple[str | None, str | None]:
    if not isinstance(v, str):
        return None, HOST_MSG
    s = v.strip()
    if not s:
        return None, "请填写主机地址。"
    if len(s) > 253 or "://" in s or "/" in s or ":" in s or not HOST_RE.match(s):
        return None, HOST_MSG
    return s, None


def _check_prefix(v) -> tuple[str | None, str | None]:
    if not isinstance(v, str):
        return None, PREFIX_MSG
    s = v.strip()
    if not s or not PREFIX_RE.match(s):
        return None, PREFIX_MSG
    return s, None


def _param_value(path: str, v):
    """校验单个参数并返回 (规范化值, 错误信息)。"""
    if path in ("gateway.poll_interval", "tuya.poll_interval"):
        i = _as_int(v)
        if i is None or i < 2 or i > 3600:
            return None, INTERVAL_MSG
        return i, None
    if path in ("mqtt.port", "web.port", "bemfa.port"):
        i = _as_int(v)
        if i is None or i < 1 or i > 65535:
            return None, PORT_MSG
        return i, None
    if path in ("mqtt.base_topic", "mqtt.discovery_prefix"):
        return _check_prefix(v)
    return _check_host(v)


def _current_params(raw: dict) -> dict:
    """按文件当前值（缺省用 DEFAULTS）组装嵌套 params。"""
    out = {}
    for path in PARAM_FIELDS:
        sec, key = path.split(".")
        default = _dig(cfgmod.DEFAULTS, sec, key)
        val = _dig(raw, sec, key)
        if val is None:
            val = default
        out.setdefault(sec, {})[key] = copy.deepcopy(val)
    return out


def validate_params(data, raw: dict) -> tuple[dict, list[str]]:
    """校验 params section；返回 ({gateway:{...},...}, warnings)。"""
    if not isinstance(data, dict):
        raise ConfigStoreError("validation", "参数格式无效",
                               [{"field": "params", "msg": "参数必须是对象。"}], 400)

    current = _current_params(raw)
    provided = {}
    errors = []
    for k, v in data.items():
        if isinstance(k, str) and "." in k:
            if k not in PARAM_SET:
                errors.append({"field": str(k), "msg": "不支持修改该字段。"})
            else:
                provided[k] = v
            continue
        if not isinstance(v, dict):
            errors.append({"field": str(k), "msg": "参数分组必须是对象。"})
            continue
        for k2, v2 in v.items():
            path = f"{k}.{k2}"
            if path not in PARAM_SET:
                errors.append({"field": path, "msg": "不支持修改该字段。"})
            else:
                provided[path] = v2

    out = copy.deepcopy(current)
    for path in PARAM_FIELDS:
        if path in provided:
            val, err = _param_value(path, provided[path])
        else:
            val, err = _param_value(path, _dig(current, *path.split(".")))
        if err:
            errors.append({"field": path, "msg": err})
            continue
        sec, key = path.split(".")
        out.setdefault(sec, {})[key] = val

    if errors:
        raise ConfigStoreError("validation", "配置校验失败", errors, 400)

    warnings = []
    old = current
    if (old.get("mqtt", {}).get("base_topic") != out["mqtt"]["base_topic"] or
            old.get("mqtt", {}).get("discovery_prefix") != out["mqtt"]["discovery_prefix"]):
        warnings.append("修改 base_topic / discovery_prefix 会改变 HA 实体 topic 与发现前缀，重启后需重新发现。")
    if old.get("web", {}).get("port") != out["web"]["port"]:
        warnings.append("修改 web.port 后需同步 docker-compose.yml 的 ports 映射。")
    return out, warnings


def _norm_knx_map(raw_knx, prefix: str, errors: list) -> dict:
    """把 knx 对象规范化；收集 errors。返回 {dp: {addr,type}}。"""
    out = {}
    if not isinstance(raw_knx, dict) or not raw_knx:
        errors.append({"field": prefix, "msg": KNX_MAP_MSG})
        return out
    for k, spec in raw_knx.items():
        kk = _dp_str(k)
        if not DP_RE.match(kk):
            errors.append({"field": f"{prefix}.{k}", "msg": "DP 必须是数字字符串。"})
            continue
        if kk in out:
            errors.append({"field": f"{prefix}.{kk}", "msg": f"DP 重复：{kk}。"})
            continue
        if not isinstance(spec, dict):
            errors.append({"field": f"{prefix}.{kk}", "msg": "映射必须是对象。"})
            continue
        addr = str(spec.get("addr") or "").strip()
        if not ADDR_RE.match(addr):
            errors.append({"field": f"{prefix}.{kk}.addr", "msg": KNX_ADDR_MSG})
        t = _as_int(spec.get("type"))
        if t not in (0, 1, 2):
            errors.append({"field": f"{prefix}.{kk}.type",
                           "msg": "type 只能是 0（开关）、1（枚举）或 2（数值）。"})
            t = 0
        out[kk] = {"addr": addr, "type": t}
    return out


def _temp_fields(d: dict, i: int, has_temp: bool, errors: list):
    """返回 (temp_dp, temp_min, temp_max)。has_temp=False 时返回 None。"""
    if not has_temp:
        return None, None, None
    td = _dp_str(d.get("temp_dp"))
    if not DP_RE.match(td):
        errors.append({"field": f"devices[{i}].temp_dp", "msg": "temp_dp 必须是数字字符串。"})
    mn = _as_int(d.get("temp_min"))
    mx = _as_int(d.get("temp_max"))
    if mn is None or mx is None or not (0 <= mn < mx <= 50):
        errors.append({"field": f"devices[{i}].temp_min", "msg": TEMP_RANGE_MSG})
    return td, mn, mx


def validate_devices(data, raw: dict) -> tuple[list, list[str]]:
    """校验 devices section；返回 (规范化 devices, warnings)。"""
    if not isinstance(data, list):
        raise ConfigStoreError("validation", "设备列表格式无效",
                               [{"field": "devices", "msg": "devices 必须是数组。"}], 400)
    old_devices = raw.get("devices") if isinstance(raw.get("devices"), list) else []
    topics = _dig(raw, "bemfa", "topics")
    if not isinstance(topics, list):
        topics = []

    errors: list = []
    warnings: list = []
    out: list = []
    seen_aid: dict = {}

    for i, d in enumerate(data):
        if not isinstance(d, dict):
            errors.append({"field": f"devices[{i}]", "msg": "设备必须是对象。"})
            continue
        pre = f"devices[{i}]"

        aid = str(d.get("aid") or "").strip()
        if not AID_RE.match(aid):
            errors.append({"field": f"{pre}.aid", "msg": AID_MSG})
        elif aid in seen_aid:
            errors.append({"field": f"{pre}.aid", "msg": "aid 不能重复。"})
        else:
            seen_aid[aid] = i

        name = str(d.get("name") or "").strip()
        if not name:
            errors.append({"field": f"{pre}.name", "msg": NAME_MSG})

        typ = str(d.get("type") or "light").strip()
        if typ not in DEVICE_TYPES:
            errors.append({"field": f"{pre}.type",
                           "msg": "设备类型无效，只能是 ac / thermostat / freshair / light / curtain。"})

        tr = d.get("transport")
        if tr == "knx":
            is_knx = True
        elif tr in ("zigbee", "tuya"):
            is_knx = False
        else:
            is_knx = "knx" in d

        if is_knx:
            knx = _norm_knx_map(d.get("knx"), f"{pre}.knx", errors)
            sd_raw = d.get("state_dp")
            sd = _dp_str(sd_raw) if sd_raw not in (None, "") else "1"
            if not DP_RE.match(sd):
                errors.append({"field": f"{pre}.state_dp", "msg": "state_dp 必须是数字字符串。"})
            elif knx and sd not in knx:
                errors.append({"field": f"{pre}.state_dp",
                               "msg": "state_dp 必须是 KNX 映射里的 DP 键。"})

            has_temp = d.get("temp_dp") not in (None, "")
            td, mn, mx = _temp_fields(d, i, has_temp, errors)
            if has_temp and DP_RE.match(td or "") and knx and td not in knx:
                errors.append({"field": f"{pre}.temp_dp",
                               "msg": "temp_dp 必须是 KNX 映射里的 DP 键。"})

            module = str(d.get("module") or "").strip()
            obj = {"aid": aid, "name": name, "type": typ, "module": module,
                   "state_dp": sd}
            if has_temp:
                obj.update({"temp_dp": td, "temp_min": mn, "temp_max": mx})
            obj["knx"] = knx
        else:
            cid = str(d.get("cid") or "").strip()
            if not cid or re.search(r"\s", cid):
                errors.append({"field": f"{pre}.cid", "msg": CID_MSG})

            dp = _dp_str(d.get("dp"))
            if not DP_RE.match(dp):
                errors.append({"field": f"{pre}.dp", "msg": DP_MSG})

            sd_raw = d.get("state_dp")
            sd = _dp_str(sd_raw) if sd_raw not in (None, "") else dp
            if sd and not DP_RE.match(sd):
                errors.append({"field": f"{pre}.state_dp", "msg": "state_dp 必须是数字字符串。"})

            has_temp = d.get("temp_dp") not in (None, "")
            td, mn, mx = _temp_fields(d, i, has_temp, errors)

            obj = {"aid": aid, "name": name, "type": typ, "cid": cid,
                   "dp": dp, "state_dp": sd}
            if has_temp:
                obj.update({"temp_dp": td, "temp_min": mn, "temp_max": mx})

        out.append(obj)

    # 跨表：topics[].device 必须仍存在于新的 devices。
    old_aids = {str(x.get("aid")): i for i, x in enumerate(old_devices)
                if isinstance(x, dict) and x.get("aid") is not None}
    new_aids = {o["aid"] for o in out if AID_RE.match(str(o.get("aid") or ""))}
    for t in topics:
        if not isinstance(t, dict):
            continue
        dev = str(t.get("device") or "")
        if dev and dev not in new_aids:
            if dev in old_aids:
                errors.append({"field": f"devices[{old_aids[dev]}].aid",
                               "msg": f"主题 {t.get('topic', '?')} 还绑定着旧 aid，请先到巴法云主题改绑。"})
            else:
                errors.append({"field": "topics",
                               "msg": f"主题 {t.get('topic', '?')} {TOPIC_DEVICE_MSG}"})

    if errors:
        raise ConfigStoreError("validation", "配置校验失败", errors, 400)

    # warnings（不阻断）
    from collections import Counter
    cid_count = Counter(o.get("cid") for o in out if o.get("cid"))
    for _cid, n in cid_count.items():
        if n > 1:
            warnings.append(f"同一 cid 已被 {n} 个 aid 使用，确认是否多回路。")
    # 改名 warning 用不含 aid 的结构指纹唯一配对：
    #   KNX -> module + knx 映射；Zigbee -> cid + dp。
    # 删除 / 重排不再按下标或顺序 zip 误配；同一指纹出现多次则不报（宁可不报）。
    def _rename_fp(dev):
        if not isinstance(dev, dict):
            return None
        if "knx" in dev:
            knx = dev.get("knx")
            if not isinstance(knx, dict):
                return None
            entries = []
            for k, v in knx.items():
                if not isinstance(v, dict):
                    return None
                entries.append((_dp_str(k), str(v.get("addr") or "").strip(),
                                _as_int(v.get("type"))))
            return ("knx", str(dev.get("module") or "").strip(), tuple(sorted(entries)))
        cid = str(dev.get("cid") or "").strip()
        dp = _dp_str(dev.get("dp"))
        if cid or dp:
            return ("tuya", cid, dp)
        return None

    old_aid_set = set(old_aids)
    new_aid_set = set(new_aids)
    removed = [(str(x.get("aid")), x) for x in old_devices
               if isinstance(x, dict) and x.get("aid") is not None
               and str(x.get("aid")) not in new_aid_set]
    added = [(o["aid"], o) for o in out if o["aid"] not in old_aid_set]

    removed_by_fp: dict = {}
    added_by_fp: dict = {}
    for aid, dev in removed:
        fp = _rename_fp(dev)
        if fp is not None:
            removed_by_fp.setdefault(fp, []).append(aid)
    for aid, dev in added:
        fp = _rename_fp(dev)
        if fp is not None:
            added_by_fp.setdefault(fp, []).append(aid)

    for aid, dev in removed:
        fp = _rename_fp(dev)
        if fp is None:
            continue
        olds = removed_by_fp.get(fp, [])
        news = added_by_fp.get(fp, [])
        if len(olds) == 1 and len(news) == 1 and olds[0] == aid:
            warnings.append(f"aid {aid} → {news[0]}：修改 aid 会改变 HA 实体 topic。")
    return out, warnings


def validate_topics(data, raw: dict) -> tuple[list, list[str]]:
    """校验 bemfa.topics section；返回 (规范化 topics, warnings)。"""
    if not isinstance(data, list):
        raise ConfigStoreError("validation", "主题列表格式无效",
                               [{"field": "topics", "msg": "topics 必须是数组。"}], 400)
    devices = raw.get("devices") if isinstance(raw.get("devices"), list) else []
    aid_set = {str(x.get("aid")) for x in devices if isinstance(x, dict) and x.get("aid") is not None}

    errors: list = []
    warnings: list = []
    out: list = []
    seen: set = set()

    for i, t in enumerate(data):
        if not isinstance(t, dict):
            errors.append({"field": f"topics[{i}]", "msg": "主题必须是对象。"})
            continue
        topic = str(t.get("topic") or "").strip()
        if not topic or re.search(r"[\s/+#]", topic) or topic in seen:
            errors.append({"field": f"topics[{i}].topic", "msg": TOPIC_MSG})
        seen.add(topic)

        dev = str(t.get("device") or "").strip()
        if dev not in aid_set:
            errors.append({"field": f"topics[{i}].device", "msg": TOPIC_DEVICE_MSG})

        kind = str(t.get("kind") or "light").strip()
        if kind not in BEMFA_KINDS:
            errors.append({"field": f"topics[{i}].kind",
                           "msg": "类型无效，只能是 ac / light / switch / socket / curtain / scene。"})

        dp = _dp_str(t.get("dp")) if t.get("dp") not in (None, "") else ""
        if dp and not DP_RE.match(dp):
            errors.append({"field": f"topics[{i}].dp", "msg": TOPIC_DP_MSG})

        obj = {"topic": topic, "device": dev, "kind": kind}
        if dp:
            obj["dp"] = dp
        out.append(obj)

        if len(topic) >= 3:
            last3 = topic[-3:]
            expected = SUFFIX_KIND.get(last3)
            if expected and expected != kind:
                warnings.append(
                    f"后缀 {last3} 表示{KIND_CN.get(expected, expected)}，"
                    f"与当前类型「{kind}」不一致。仍可保存，但会先提示。")

    if errors:
        raise ConfigStoreError("validation", "配置校验失败", errors, 400)
    return out, warnings


class ConfigStore:
    """config.yaml 的线程安全读写器。"""

    def __init__(self, config_dir: str, runtime_cfg: dict | None = None):
        self.config_dir = config_dir
        self.path = os.path.join(config_dir, "config.yaml")
        self.runtime_cfg = runtime_cfg or {}
        self.lock = threading.RLock()
        self._shadowed = None  # 第一次 GET 时确定并固定（重启后重新计算）

    # ---------- 读 ----------
    def _read_bytes(self) -> bytes:
        try:
            with open(self.path, "rb") as f:
                return f.read()
        except OSError as e:
            code = "readonly" if e.errno in (errno.EACCES, errno.EPERM, errno.EROFS) else "io_error"
            raise ConfigStoreError(code, str(e), status=500) from e

    @staticmethod
    def _rev(raw: bytes) -> str:
        return hashlib.sha256(raw).hexdigest()

    def _parse(self, raw: bytes) -> dict:
        try:
            doc = yaml.safe_load(raw)
        except yaml.YAMLError as e:
            raise ConfigStoreError("io_error", f"config.yaml 解析失败：{e}", status=500) from e
        if doc is None:
            return {}
        if not isinstance(doc, dict):
            raise ConfigStoreError("io_error", "config.yaml 顶层必须是对象。", status=500)
        return doc

    def _writable(self) -> bool:
        try:
            if os.path.exists(self.path) and not os.access(self.path, os.W_OK):
                return False
            return os.access(self.config_dir, os.W_OK)
        except OSError:
            return False

    def _compute_shadowed(self, raw: dict) -> dict:
        env_names = set()
        for name in SHADOW_ENV.values():
            if os.environ.get(name):
                env_names.add(name)
        # secrets.env 里的 GW_HOST/MQTT_HOST/MQTT_PORT 也会覆盖；只看键和值是否非空，
        # 不读取、不返回任何凭据值。
        try:
            with open(os.path.join(self.config_dir, "secrets.env"), encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    k, v = line.split("=", 1)
                    v = v.strip().strip('"').strip("'")
                    if v and k.strip() in SHADOW_ENV.values():
                        env_names.add(k.strip())
        except OSError:
            pass

        out = {}
        for path, env_name in SHADOW_ENV.items():
            sec, key = path.split(".")
            raw_v = _dig(raw, sec, key)
            rt_v = _dig(self.runtime_cfg, sec, key)
            differs = rt_v is not None and raw_v is not None and str(rt_v) != str(raw_v)
            if env_name in env_names or differs:
                out[path] = {"env": env_name,
                             "value": rt_v if rt_v is not None else raw_v}
        return out

    def get(self) -> dict:
        with self.lock:
            raw = self._read_bytes()
            doc = self._parse(raw)
            params = _current_params(doc)
            devices = doc.get("devices") if isinstance(doc.get("devices"), list) else []
            topics = _dig(doc, "bemfa", "topics")
            if not isinstance(topics, list):
                topics = []
            if self._shadowed is None:
                self._shadowed = self._compute_shadowed(doc)
            return {
                "ok": True,
                "rev": self._rev(raw),
                "writable": self._writable(),
                "params": params,
                "devices": copy.deepcopy(devices),
                "topics": copy.deepcopy(topics),
                "shadowed": copy.deepcopy(self._shadowed),
            }

    # ---------- 写 ----------
    def _write_atomic(self, old_raw: bytes, new_raw: bytes):
        old_mode = stat.S_IMODE(os.stat(self.path).st_mode)
        backup_path = os.path.join(self.config_dir, "config.yaml.bak")
        tmp = None
        btmp = None
        try:
            fd, tmp = tempfile.mkstemp(prefix=".config.yaml.", suffix=".tmp",
                                       dir=self.config_dir)
            with os.fdopen(fd, "wb") as f:
                f.write(new_raw)
                f.flush()
                os.fsync(f.fileno())
            os.chmod(tmp, old_mode)
            bfd, btmp = tempfile.mkstemp(prefix=".config.yaml.bak.", suffix=".tmp",
                                         dir=self.config_dir)
            with os.fdopen(bfd, "wb") as f:
                f.write(old_raw)
                f.flush()
                os.fsync(f.fileno())
            os.chmod(btmp, old_mode)
            os.replace(btmp, backup_path)
            btmp = None
            os.replace(tmp, self.path)
            tmp = None
            try:
                dfd = os.open(self.config_dir, os.O_RDONLY)
                try:
                    os.fsync(dfd)
                finally:
                    os.close(dfd)
            except OSError:
                pass
        except OSError as e:
            code = "readonly" if e.errno in (errno.EACCES, errno.EPERM, errno.EROFS) else "io_error"
            msg = READONLY_MSG if code == "readonly" else f"写入 config.yaml 失败：{e}"
            raise ConfigStoreError(code, msg, status=500) from e
        finally:
            for p in (tmp, btmp):
                if p:
                    try:
                        os.unlink(p)
                    except OSError:
                        pass

    def save(self, section: str, rev: str, data) -> dict:
        if section not in ("params", "devices", "topics"):
            raise ConfigStoreError("validation", "未知的 section",
                                   [{"field": "section", "msg": "section 必须是 params / devices / topics。"}], 400)
        with self.lock:
            if not self._writable():
                raise ConfigStoreError("readonly", READONLY_MSG, status=500)
            raw_bytes = self._read_bytes()
            doc = self._parse(raw_bytes)
            if not rev or rev != self._rev(raw_bytes):
                raise ConfigStoreError("conflict", "配置已被其他页面修改，请重新载入。", status=409)

            if section == "params":
                clean, warnings = validate_params(data, doc)
                for sec in ("gateway", "tuya", "web", "mqtt", "bemfa"):
                    node = doc.get(sec)
                    if not isinstance(node, dict):
                        node = {}
                        doc[sec] = node
                    for k, v in clean.get(sec, {}).items():
                        node[k] = v
            elif section == "devices":
                clean, warnings = validate_devices(data, doc)
                doc["devices"] = clean
            else:
                clean, warnings = validate_topics(data, doc)
                b = doc.get("bemfa")
                if not isinstance(b, dict):
                    b = {}
                    doc["bemfa"] = b
                b["topics"] = clean

            try:
                new_bytes = yaml.safe_dump(
                    doc, allow_unicode=True, sort_keys=False,
                    default_flow_style=False,
                ).encode("utf-8")
            except yaml.YAMLError as e:
                raise ConfigStoreError("io_error", f"config.yaml 序列化失败：{e}", status=500) from e

            self._write_atomic(raw_bytes, new_bytes)
            return {
                "ok": True,
                "rev": self._rev(new_bytes),
                "saved_at": time.time(),
                "backup": "config.yaml.bak",
                "restart_required": True,
                "warnings": warnings,
            }
