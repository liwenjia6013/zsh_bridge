"""智好生活中枢网关 HTTP API 客户端（PHPSESSID 会话 + controlKnx/queryKnx）。

从旧 standalone gateway 客户端移植，按 HA 集成需要补了可判别的异常：
``GatewayAuthError``（登录被拒 → ConfigEntryAuthFailed / reauth）与
``GatewayConnectionError``（超时、连接被拒等 → UpdateFailed / ConfigEntryNotReady）。

调用方必须在 executor 线程里使用它（并在外面用 asyncio.Lock 串行化 ——
``requests.Session`` 不是线程安全的）。
"""
from __future__ import annotations

import json
import logging
import time

import requests

_LOGGER = logging.getLogger(__name__)

# loadModules 的返回形状没有公开契约，以下别名只用于防御式读取。
_MODULE_ID_KEYS = ("module", "moduleId", "module_id", "moduleID", "id", "moduleNo", "no")
_MODULE_NAME_KEYS = ("name", "moduleName", "module_name", "title", "label")
_MODULE_ONLINE_KEYS = ("online", "isOnline", "is_online")
_MODULE_TYPE_KEYS = ("type", "moduleType", "module_type")
_MODULE_PRODUCT_TYPE_KEYS = ("productType", "product_type")
_MODULE_P_TYPE_KEYS = ("pType", "p_type")
_MODULE_ROOM_KEYS = ("room_name", "roomName")
_MODULE_POSITION_KEYS = ("position",)
_MODULE_LIST_KEYS = ("list", "modules", "moduleList", "module_list", "rows",
                     "items", "records", "content", "data", "children")


class GatewayError(Exception):
    """Base class for gateway errors."""


class GatewayConnectionError(GatewayError):
    """The gateway could not be reached / answered with unusable data."""


class GatewayAuthError(GatewayError):
    """The gateway refused the login (HTTP 200 with non-200 code)."""


def _online_bool(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return bool(v)
    if isinstance(v, str):
        s = v.strip().lower()
        if s in ("true", "1", "online", "on", "yes"):
            return True
        if s in ("false", "0", "offline", "off", "no"):
            return False
    return None


def _module_id(row: dict) -> str:
    for k in _MODULE_ID_KEYS:
        if k in row and row[k] not in (None, ""):
            return str(row[k]).strip()
    return ""


def _module_attr(row: dict, keys) -> str | None:
    """First non-empty value among defensive key aliases (as stripped text)."""
    for k in keys:
        v = row.get(k)
        if v is None or isinstance(v, bool):
            continue
        s = str(v).strip()
        if s:
            return s
    return None


def _module_dict(row: dict) -> dict | None:
    mid = _module_id(row)
    if not mid:
        return None
    name = None
    for k in _MODULE_NAME_KEYS:
        v = row.get(k)
        if isinstance(v, str) and v.strip():
            name = v.strip()
            break
    online = None
    for k in _MODULE_ONLINE_KEYS:
        if k in row:
            online = _online_bool(row[k])
            if online is not None:
                break
    return {
        "module": mid,
        "name": name,
        "online": online,
        # 本轮 loadModules 扫描需要的额外字段（defensive：缺失为 None）。
        "type": _module_attr(row, _MODULE_TYPE_KEYS),
        "product_type": _module_attr(row, _MODULE_PRODUCT_TYPE_KEYS),
        "p_type": _module_attr(row, _MODULE_P_TYPE_KEYS),
        "room_name": _module_attr(row, _MODULE_ROOM_KEYS),
        "position": _module_attr(row, _MODULE_POSITION_KEYS),
    }


def _walk_module_rows(rows, out: list, seen: set) -> None:
    for row in rows:
        if isinstance(row, dict):
            md = _module_dict(row)
            if md:
                if md["module"] not in seen:
                    seen.add(md["module"])
                    out.append(md)
                continue
            child = None
            for k in _MODULE_LIST_KEYS:
                if isinstance(row.get(k), list):
                    child = row[k]
                    break
            if child is not None:
                _walk_module_rows(child, out, seen)
        elif isinstance(row, (str, int)) and not isinstance(row, bool):
            s = str(row).strip()
            if s and s not in seen:
                seen.add(s)
                out.append({
                    "module": s, "name": None, "online": None,
                    "type": None, "product_type": None, "p_type": None,
                    "room_name": None, "position": None,
                })


def parse_load_modules_data(data):
    """防御式解析 loadModules 的 data；返回 (modules, error)。"""
    if data is None:
        return [], None
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except Exception:  # noqa: BLE001
            return [], "loadModules 返回格式无法识别（data 不是 JSON 对象或数组）"
    if isinstance(data, list):
        rows = data
    elif isinstance(data, dict):
        rows = None
        for k in _MODULE_LIST_KEYS:
            if isinstance(data.get(k), list):
                rows = data[k]
                break
        if rows is None:
            if _module_id(data):
                rows = [data]
            elif not data:
                rows = []
            else:
                cand = []
                for key, val in data.items():
                    if isinstance(val, dict):
                        vv = dict(val)
                        if not _module_id(vv) and str(key).strip():
                            vv.setdefault("module", str(key))
                        if _module_id(vv):
                            cand.append(vv)
                if cand:
                    rows = cand
                else:
                    return [], "loadModules 返回格式无法识别（data 为未识别的对象）"
    else:
        return [], "loadModules 返回格式无法识别（data 类型不支持）"

    out: list = []
    _walk_module_rows(rows, out, set())
    if rows and not out:
        return [], "loadModules 返回格式无法识别（条目缺少 module id）"
    return out, None


def _json_code_ok(resp: requests.Response) -> bool:
    try:
        j = resp.json()
    except Exception:  # noqa: BLE001
        return False
    return isinstance(j, dict) and str(j.get("code")) == "200"


class Gateway:
    def __init__(self, host: str, user: str, password: str, timeout: float = 6.0):
        self.base = "http://" + host
        self.user = user
        self.passwd = password
        self.timeout = timeout
        self.session = requests.Session()
        self.session.trust_env = False  # 绕过系统代理
        self.logged_in = False
        self.last_login_ts = 0
        self.last_control = None
        self.last_modules_error = None

    # ------------------------------------------------------------------
    # login
    # ------------------------------------------------------------------
    def login_checked(self) -> bool:
        """Login and raise a distinguishable error on failure.

        Raises GatewayAuthError when the gateway answers HTTP 200 with a
        non-200 body code (wrong username/password); GatewayConnectionError
        for timeouts / connection refused / bad HTTP status or body.
        """
        try:
            r = self.session.post(
                self.base + "/api.php?service=UserService&method=login",
                data={"name": self.user, "pwd": self.passwd},
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            self.logged_in = False
            raise GatewayConnectionError(str(exc)) from exc
        except Exception as exc:  # noqa: BLE001
            self.logged_in = False
            raise GatewayConnectionError(str(exc)) from exc

        if r.status_code != 200:
            self.logged_in = False
            if r.status_code in (401, 403):
                raise GatewayAuthError(f"HTTP {r.status_code}")
            raise GatewayConnectionError(f"HTTP {r.status_code}")
        try:
            j = r.json()
        except Exception as exc:  # noqa: BLE001
            self.logged_in = False
            raise GatewayConnectionError("登录响应不是 JSON") from exc
        if not isinstance(j, dict) or str(j.get("code")) != "200":
            self.logged_in = False
            code = j.get("code") if isinstance(j, dict) else "?"
            raise GatewayAuthError(f"login code {code}")

        self.logged_in = True
        self.last_login_ts = time.time()
        _LOGGER.debug("gateway login OK")
        return True

    def login(self) -> bool:
        """Legacy boolean login (kept for compatibility/debug)."""
        try:
            self.login_checked()
            _LOGGER.info("gateway login OK")
            return True
        except GatewayError as exc:
            _LOGGER.warning("gateway login failed: %s", exc.__class__.__name__)
            return False

    def post_api(self, path: str, data: dict | None = None) -> dict | None:
        """带会话 POST；会话过期自动重登一次。

        GatewayAuthError (login refused) is propagated; connection failures
        return None so a transient network problem becomes UpdateFailed.
        """
        if not self.logged_in:
            self.login_checked()
        for attempt in range(2):
            try:
                r = self.session.post(
                    self.base + path, data=data or {}, timeout=self.timeout
                )
            except requests.RequestException as exc:
                _LOGGER.warning("gateway POST %s error: %s", path, exc)
                self.logged_in = False
                if attempt == 0:
                    try:
                        self.login_checked()
                    except GatewayConnectionError:
                        return None
                continue
            except Exception as exc:  # noqa: BLE001
                _LOGGER.warning("gateway POST %s error: %s", path, exc)
                self.logged_in = False
                if attempt == 0:
                    try:
                        self.login_checked()
                    except GatewayConnectionError:
                        return None
                continue

            if r.status_code == 200:
                try:
                    j = r.json()
                except Exception:  # noqa: BLE001
                    j = None
                if isinstance(j, dict) and str(j.get("code")) == "200":
                    self.logged_in = True
                    return j

            # 401 / 业务 code 非 200 → 可能是会话过期，重登一次再试。
            self.logged_in = False
            if attempt == 0:
                try:
                    self.login_checked()
                except GatewayConnectionError:
                    return None
        return None

    # ------------------------------------------------------------------
    # controls / queries
    # ------------------------------------------------------------------
    def control_knx(self, addr: str, dtype: int, value: int) -> bool:
        resp = self.post_api(
            "/api.php?service=KnxService&method=controlKnx",
            {"addr": addr, "type": dtype, "value": value},
        )
        ok = resp is not None
        self.last_control = {"ts": time.time(), "addr": addr, "ok": ok}
        _LOGGER.debug("controlKnx %s type=%s value=%s -> %s", addr, dtype, value,
                      "OK" if ok else "FAIL")
        return ok

    def query_knx(self, module_id: str) -> dict | None:
        resp = self.post_api(
            "/api.php?service=KnxService&method=queryKnx",
            {"moduleId": str(module_id)},
        )
        if not resp:
            return None
        data = resp.get("data")
        return data if isinstance(data, dict) else None

    def load_modules(self) -> list:
        """读取 KNX 模块（供扫描/调试用）。"""
        self.last_modules_error = None
        resp = self.post_api(
            "/api.php?service=KnxService&method=loadModules",
            {"roomId": "-1"},
        )
        if resp is None:
            self.last_modules_error = "loadModules 请求失败"
            return []
        modules, err = parse_load_modules_data(resp.get("data"))
        if err:
            self.last_modules_error = err
            return []
        return modules

    def load_modules_detailed(self) -> tuple[bool, list, str | None]:
        mods = self.load_modules()
        return (self.last_modules_error is None, mods, self.last_modules_error)

    def export_config(self) -> dict | None:
        try:
            r = self.session.get(
                self.base + "/api.php?service=KnxService&method=exportConfig",
                timeout=max(self.timeout, 15),
            )
            if r.status_code == 200:
                return r.json()
        except Exception as exc:  # noqa: BLE001
            _LOGGER.warning("exportConfig error: %s", exc)
        return None
