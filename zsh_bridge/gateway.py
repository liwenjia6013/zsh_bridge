"""智好生活中枢网关 HTTP API 客户端（PHPSESSID 会话 + controlKnx/queryKnx）。"""
from __future__ import annotations

import logging
import requests

log = logging.getLogger("gateway")

# loadModules 的返回形状没有公开契约，以下别名只用于防御式读取。
_MODULE_ID_KEYS = ("module", "moduleId", "module_id", "moduleID", "id", "moduleNo", "no")
_MODULE_NAME_KEYS = ("name", "moduleName", "module_name", "title", "label")
_MODULE_ONLINE_KEYS = ("online", "isOnline", "is_online")
_MODULE_LIST_KEYS = ("list", "modules", "moduleList", "module_list", "rows",
                     "items", "records", "content", "data", "children")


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
    return {"module": mid, "name": name, "online": online}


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
                out.append({"module": s, "name": None, "online": None})


def parse_load_modules_data(data):
    """防御式解析 loadModules 的 data；返回 (modules, error)。

    modules: [{"module": str, "name": str|None, "online": bool|None}]
    error:   None | "格式无法识别…"
    """
    if data is None:
        return [], None
    if isinstance(data, str):
        import json
        try:
            data = json.loads(data)
        except Exception:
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
                # 容忍 {"255": {...}} 这类以 module id 为键的对象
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


def _ok(resp: requests.Response) -> bool:
    try:
        j = resp.json()
    except Exception:
        return False
    return str(j.get("code")) == "200"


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
        self.last_control = None   # {ts, addr, ok}
        self.last_modules_error = None

    def login(self) -> bool:
        try:
            r = self.session.post(
                self.base + "/api.php?service=UserService&method=login",
                data={"name": self.user, "pwd": self.passwd},
                timeout=self.timeout,
            )
            self.logged_in = r.status_code == 200 and _ok(r)
        except Exception as e:  # noqa: BLE001
            log.warning("gateway login error: %s", e)
            self.logged_in = False
        if self.logged_in:
            import time as _t
            self.last_login_ts = _t.time()
        log.info("gateway login %s", "OK" if self.logged_in else "FAIL")
        return self.logged_in

    def post_api(self, path: str, data: dict | None = None) -> dict | None:
        """带会话 POST；会话过期自动重登一次。失败返回 None。"""
        if not self.logged_in:
            self.login()
        for attempt in range(2):
            try:
                r = self.session.post(self.base + path, data=data or {},
                                      timeout=self.timeout)
                if r.status_code == 200 and _ok(r):
                    self.logged_in = True
                    return r.json()
            except Exception as e:  # noqa: BLE001
                log.warning("gateway POST %s error: %s", path, e)
            self.logged_in = False
            if attempt == 0:
                self.login()
        return None

    # --- 控制 ---
    def control_knx(self, addr: str, dtype: int, value: int) -> bool:
        resp = self.post_api(
            "/api.php?service=KnxService&method=controlKnx",
            {"addr": addr, "type": dtype, "value": value},
        )
        ok = resp is not None
        self.last_control = {"ts": __import__("time").time(), "addr": addr, "ok": ok}
        log.info("controlKnx %s type=%d value=%d -> %s", addr, dtype, value,
                 "OK" if ok else "FAIL")
        return ok

    # --- 状态 ---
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
        """读取 KNX 模块（供扫描用），失败/解析失败时 last_modules_error 有原因。

        返回规范化列表：[{"module": str, "name": str|None, "online": bool|None}]
        """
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
        """返回 (ok, modules, error)，err 为 None 表示调用与解析均成功。"""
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
        except Exception as e:  # noqa: BLE001
            log.warning("exportConfig error: %s", e)
        return None
