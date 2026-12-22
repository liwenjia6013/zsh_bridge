"""Fake Gateway / TuyaLocal used by the HA 2026.8.3 integration tests."""
from __future__ import annotations

from custom_components.zsh_bridge.gateway import (
    GatewayAuthError,
    GatewayConnectionError,
    parse_load_modules_data,
)


class FakeSession:
    def __init__(self) -> None:
        self.closed = 0

    def close(self) -> None:
        self.closed += 1


class FakeGateway:
    instances: list["FakeGateway"] = []
    login_behavior = "ok"

    def __init__(self, host, user, password, timeout=6.0):
        self.host = host
        self.user = user
        self.password = password
        self.timeout = timeout
        self.session = FakeSession()
        self.query_calls: list[str] = []
        self.control_calls: list[tuple] = []
        self.data_by_module: dict = {
            "255": {"1": 1, "2": 26, "4": 3, "5": 3},
            "256": {"1": 0, "2": 24, "4": 2, "5": 1},
            "257": {"1": 1, "2": 25, "4": 1, "5": 5},
            "258": {"1": 0},
            "259": {"1": 1},
            "261": {"1": 1, "32": 28},
            "262": {"39": 1, "102": 5},
        }
        self.query_none = False
        self.raise_auth = False
        self.raise_conn = False
        self.control_ok = True
        # --- docs/design-scan2.md loadModules behaviour (fully controllable) ---
        self.load_modules_data: list[dict] = []
        self.load_modules_calls = 0
        self.load_modules_failures = 0      # first N calls return ok=False
        self.load_modules_always_fail = False
        self.load_modules_error = "loadModules 请求失败"
        FakeGateway.instances.append(self)

    # config flow validation
    def login_checked(self):
        if FakeGateway.login_behavior == "auth":
            raise GatewayAuthError("fake auth")
        if FakeGateway.login_behavior == "conn":
            raise GatewayConnectionError("fake conn")
        return True

    def login(self):
        return True

    def query_knx(self, module):
        self.query_calls.append(module)
        if self.raise_auth:
            raise GatewayAuthError("fake auth")
        if self.raise_conn:
            raise GatewayConnectionError("fake conn")
        if self.query_none:
            return None
        return dict(self.data_by_module.get(str(module), {}))

    def control_knx(self, addr, dtype, value):
        self.control_calls.append((addr, dtype, value))
        return self.control_ok

    def load_modules_detailed(self):
        self.load_modules_calls += 1
        if (
            self.load_modules_always_fail
            or self.load_modules_calls <= self.load_modules_failures
        ):
            return False, [], self.load_modules_error
        mods, err = parse_load_modules_data(self.load_modules_data)
        if err:
            return False, [], err
        return True, mods, None


class FakeTuya:
    instances: list["FakeTuya"] = []
    default_dps_by_cid = {"a4c1380000000000": {"25": True}}

    def __init__(self, dev_id, host, local_key, timeout=4.0):
        self.dev_id = dev_id
        self.host = host
        self.local_key = local_key
        self.timeout = timeout
        self.status_calls: list = []
        self.set_calls: list = []
        self.none = False
        self.set_ok = True
        self.dps_by_cid = {
            k: dict(v) for k, v in FakeTuya.default_dps_by_cid.items()
        }
        # --- docs/design-discovery.md scan behaviour (fully controllable) ---
        self.online_nodes: list[dict] = []
        self.online_calls = 0
        self.online_failures = 0       # first N calls fail, then success
        self.online_always_fail = False
        self.online_error = "subdev_query 无响应"
        self.scan_status_calls: list = []
        self.scan_missing: set = set()  # cids missing from every scan_status result
        self.scan_errors: dict = {}     # cid -> custom error text
        self.scan_fail_all = False
        self.scan_status_queue: list | None = None  # explicit (dps, errs) queue
        FakeTuya.instances.append(self)

    def status_many(self, cids):
        self.status_calls.append(list(cids))
        if self.none:
            return {}
        return {c: dict(self.dps_by_cid.get(c, {})) for c in cids}

    def online_nodes_detailed(self):
        self.online_calls += 1
        if self.online_always_fail or self.online_calls <= self.online_failures:
            return False, [], self.online_error
        return True, [dict(n) for n in self.online_nodes], None

    def scan_status(self, cids, deadline=None):
        self.scan_status_calls.append({"cids": list(cids), "deadline": deadline})
        if self.scan_status_queue:
            result = self.scan_status_queue.pop(0)
            if isinstance(result, tuple):
                return result
            return result(cids, deadline)
        dps: dict = {}
        errs: dict = {}
        for cid in cids:
            if self.scan_fail_all:
                errs[cid] = "dps 读取失败"
                continue
            if cid in self.dps_by_cid and cid not in self.scan_missing:
                dps[cid] = dict(self.dps_by_cid[cid])
            else:
                errs[cid] = self.scan_errors.get(cid, "dps 读取失败")
        return dps, errs

    def set_dp(self, cid, dp, value):
        self.set_calls.append((cid, str(dp), value))
        return self.set_ok
