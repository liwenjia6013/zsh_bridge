"""测试公共支撑：临时 config、fake 网关/涂鸦/HA/巴法云、HTTP 客户端。

约束：不读项目真实的 config/config.yaml 与 config/secrets.env，不连真实网关。
"""
from __future__ import annotations

import copy
import http.client
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from contextlib import contextmanager

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from zsh_bridge import config as cfgmod
from zsh_bridge.core import Core

EXAMPLE_CONFIG = os.path.join(ROOT, "config", "config.example.yaml")

# config.load() 会用这些环境变量覆盖 config.yaml；测试默认清掉，避免受本机 env 影响。
SHADOW_ENV_NAMES = ("GW_HOST", "MQTT_HOST", "MQTT_PORT")


# --------------------------------------------------------------------------- #
# 临时 config
# --------------------------------------------------------------------------- #
def make_config_dir(port=None, secrets_text=None, extra=None):
    """复制 config.example.yaml 到新临时目录，返回该目录。

    port: 写入 web.port（HTTP 测试用 0 让内核选端口）。
    secrets_text: 可选 secrets.env 内容（测试凭据用哨兵值）。
    extra: 可选 callable(doc) 在写盘前改 doc。
    """
    d = tempfile.mkdtemp(prefix="zsh-bridge-test-")
    with open(EXAMPLE_CONFIG, "rb") as fh:
        raw = fh.read()
    if port is not None or extra is not None:
        doc = yaml.safe_load(raw)
        if port is not None:
            doc.setdefault("web", {})["port"] = port
        if extra is not None:
            extra(doc)
        raw = yaml.safe_dump(doc, allow_unicode=True, sort_keys=False).encode("utf-8")
    with open(os.path.join(d, "config.yaml"), "wb") as fh:
        fh.write(raw)
    if secrets_text is not None:
        write_secrets(d, secrets_text)
    return d


def write_secrets(config_dir, text):
    with open(os.path.join(config_dir, "secrets.env"), "w", encoding="utf-8") as fh:
        fh.write(text)


def read_bytes(path):
    with open(path, "rb") as fh:
        return fh.read()


def read_yaml(path):
    with open(path, "rb") as fh:
        return yaml.safe_load(fh.read())


def write_yaml(path, doc):
    with open(path, "wb") as fh:
        fh.write(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False).encode("utf-8"))


def rmtree(path):
    """即使目录/文件被 chmod 成只读也能删掉临时目录。"""
    for root, _dirs, files in os.walk(path):
        try:
            os.chmod(root, 0o700)
        except OSError:
            pass
        for name in files:
            try:
                os.chmod(os.path.join(root, name), 0o600)
            except OSError:
                pass
    shutil.rmtree(path, ignore_errors=True)


@contextmanager
def no_shadow_env():
    """暂时移除会覆盖 config.yaml 的环境变量，退出时原样恢复。"""
    saved = {}
    for k in SHADOW_ENV_NAMES:
        if k in os.environ:
            saved[k] = os.environ.pop(k)
    try:
        yield
    finally:
        os.environ.update(saved)


def flatten_params(params):
    """把 {gateway:{host:...}} 摊平成 {gateway.host: ...}。"""
    out = {}
    for sec, node in (params or {}).items():
        if isinstance(node, dict):
            for k, v in node.items():
                out[f"{sec}.{k}"] = v
        else:
            out[str(sec)] = node
    return out


# --------------------------------------------------------------------------- #
# fake 依赖
# --------------------------------------------------------------------------- #
DEFAULT_KNX = [
    {"module": "255", "name": "空调1", "online": None},
    {"module": "261", "name": "地暖", "online": None},
    {"module": "299", "name": "新模块", "online": True},
]
DEFAULT_NODES = [
    {"cid": "a4c1380000000000", "name": None},
    {"cid": "a4c138f2b9c0001", "name": "新灯"},
]
DEFAULT_DPS = {
    "a4c1380000000000": {"25": True},
    "a4c138f2b9c0001": {"24": False, "25": True},
}


class FakeGateway:
    """fake 中枢网关：只实现 scanner / core 用到的接口。"""

    def __init__(self, modules=None, error=None, gate=None):
        self.logged_in = True
        self.last_login_ts = time.time() - 5
        self.last_control = None
        self.last_modules_error = None
        self.modules = copy.deepcopy(DEFAULT_KNX if modules is None else modules)
        self.error = error
        self.gate = gate
        self.load_calls = 0
        self.control_calls = []
        self.query_calls = []

    def load_modules_detailed(self):
        self.load_calls += 1
        if self.gate is not None:
            self.gate.wait(5)
        if self.error:
            return False, [], self.error
        return True, copy.deepcopy(self.modules), None

    def load_modules(self):
        self.load_calls += 1
        if self.error:
            self.last_modules_error = self.error
            return []
        return copy.deepcopy(self.modules)

    def control_knx(self, addr, dtype, value):
        self.control_calls.append((addr, dtype, value))
        return True

    def query_knx(self, module):
        self.query_calls.append(module)
        return {"1": True}


class FakeTuya:
    """fake 涂鸦本地：online_nodes_detailed + scan_status + set_dp。"""

    def __init__(self, nodes=None, dps=None, errors=None, fail=None, gate=None):
        self.nodes = copy.deepcopy(DEFAULT_NODES if nodes is None else nodes)
        self.dps = copy.deepcopy(DEFAULT_DPS if dps is None else dps)
        self.errors = dict(errors or {})
        self.fail = fail
        self.gate = gate
        self.online_calls = 0
        self.scan_calls = []
        self.set_calls = []
        self.last_online_error = None
        self.scan_raises = None

    def online_nodes_detailed(self):
        self.online_calls += 1
        if self.gate is not None:
            self.gate.wait(5)
        if self.fail:
            return False, [], self.fail
        return True, copy.deepcopy(self.nodes), None

    def online_nodes(self):
        self.online_calls += 1
        if self.fail:
            self.last_online_error = self.fail
            return []
        self.last_online_error = None
        return [n["cid"] for n in self.nodes]

    def scan_status(self, cids, deadline=None):
        self.scan_calls.append({"cids": list(cids), "deadline": deadline})
        if self.scan_raises is not None:
            raise self.scan_raises
        out = {c: copy.deepcopy(self.dps[c]) for c in cids if c in self.dps}
        errs = {c: self.errors[c] for c in cids if c in self.errors}
        return out, errs

    def status_many(self, cids):
        return self.scan_status(cids)[0]

    def set_dp(self, cid, dp, value):
        self.set_calls.append((cid, str(dp), value))
        return True


class FakeHA:
    def __init__(self):
        self.connected = threading.Event()
        self.connected.set()
        self.discovery_ts = time.time() - 3
        self.discovery_count = 4

    def publish_state(self, *a, **k):
        pass

    def publish_temp(self, *a, **k):
        pass

    def publish_availability(self, *a, **k):
        pass


class FakeBemfa:
    def __init__(self, enabled=True):
        self.enabled = enabled
        self.connected = threading.Event()
        if enabled:
            self.connected.set()
        self._last_raw = {"AC005": "on"}

    def sync_state(self, *a, **k):
        pass


# --------------------------------------------------------------------------- #
# 组装 WebUI / HTTP
# --------------------------------------------------------------------------- #
def build_ui(config_dir, gw=None, tuya=None, ha=None, bemfa=None, port=None):
    """组装一个 WebUI 实例（不 start）。

    port: 只在内存里改 cfg.web.port（通常传 0 让内核选端口），不改磁盘 config.yaml——
          否则磁盘上的 web.port=0 会让 params 校验失败（0 不在 1–65535）。
    """
    from zsh_bridge.webui import WebUI

    cfg = cfgmod.load(config_dir)
    if port is not None:
        cfg.setdefault("web", {})["port"] = port
    gw = gw if gw is not None else FakeGateway()
    tuya = tuya if tuya is not None else FakeTuya()
    ha = ha if ha is not None else FakeHA()
    bemfa = bemfa if bemfa is not None else FakeBemfa()
    core = Core(cfg, gw, tuya)
    core.ha = ha
    core.bemfa = bemfa
    ui = WebUI(cfg, core, gw, tuya, ha, bemfa, config_dir=config_dir)
    return ui


def start_ui_server(testcase, config_dir=None, **fakes):
    """起真实 WebUI HTTP 服务（临时端口），并注册清理。返回 (ui, port)。"""
    if config_dir is None:
        config_dir = make_config_dir(port=0)
        testcase.addCleanup(rmtree, config_dir)
    ui = build_ui(config_dir, port=0, **fakes)
    ui.start()
    if ui._srv is None:
        testcase.fail("WebUI 未启动（端口占用？）")
    port = ui._srv.server_address[1]

    def stop():
        srv = ui._srv
        if srv is None:
            return
        try:
            srv.shutdown()
        finally:
            srv.server_close()

    testcase.addCleanup(stop)
    return ui, port


class Resp:
    def __init__(self, status, headers, body):
        self.status = status
        self.headers = headers
        self.body = body

    def json(self):
        return json.loads(self.body.decode("utf-8"))

    @property
    def text(self):
        return self.body.decode("utf-8", "replace")


def http_request(port, method, path, body=None, raw=None, timeout=10):
    """用标准库 http.client 发请求，不对 4xx/5xx 抛异常。"""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        headers = {}
        if raw is not None:
            data = raw if isinstance(raw, bytes) else raw.encode("utf-8")
            headers["Content-Type"] = "application/json"
        elif body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        else:
            data = None
        conn.request(method, path, body=data, headers=headers)
        r = conn.getresponse()
        payload = r.read()
        return Resp(r.status, dict(r.getheaders()), payload)
    finally:
        conn.close()


def wait_scan_done(port, timeout=10.0, interval=0.02):
    """轮询 GET /api/scan 直到非 running；返回最后一次 JSON。"""
    deadline = time.time() + timeout
    snap = None
    while time.time() < deadline:
        snap = http_request(port, "GET", "/api/scan").json()
        if snap.get("status") != "running":
            return snap
        time.sleep(interval)
    raise AssertionError(f"scan still running after {timeout}s: {snap}")
