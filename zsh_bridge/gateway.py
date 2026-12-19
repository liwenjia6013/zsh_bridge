"""智好生活中枢网关 HTTP API 客户端（PHPSESSID 会话 + controlKnx/queryKnx）。"""
from __future__ import annotations

import logging
import requests

log = logging.getLogger("gateway")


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
        resp = self.post_api(
            "/api.php?service=KnxService&method=loadModules",
            {"roomId": "-1"},
        )
        return (resp or {}).get("data") or []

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
