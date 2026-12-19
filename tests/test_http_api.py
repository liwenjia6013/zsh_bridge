"""HTTP 层：GET /、/api/status /api/cmd 兼容、/api/scan、/api/config 错误码。"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import threading
import time
import unittest
from unittest import mock

from tests import support
from zsh_bridge.webui import PAGE, MAX_BODY

SECRET_UID = "UID-SENTINEL-71ac9"
SECRET_PASS = "PASS-SENTINEL-42f0"
SECRETS = (
    f"BEMFA_UID={SECRET_UID}\nGW_PASS={SECRET_PASS}\nGW_USER=admin\n"
    f"GW_DEV=DEV-{SECRET_UID}\nGW_LOCAL_KEY=KEY-{SECRET_UID}\n"
    f"MQTT_USER=mu-{SECRET_UID}\nMQTT_PASS=mp-{SECRET_UID}\n"
)


class HttpCase(unittest.TestCase):
    def setUp(self):
        self._env = support.no_shadow_env()
        self._env.__enter__()
        self.addCleanup(self._env.__exit__, None, None, None)
        self.tmp = support.make_config_dir(secrets_text=SECRETS)
        self.addCleanup(support.rmtree, self.tmp)
        self.path = os.path.join(self.tmp, "config.yaml")
        self.ui = None
        self._start_ui()

    def _start_ui(self, **fakes):
        self.ui, self.port = support.start_ui_server(self, self.tmp, **fakes)

    def _stop_ui(self):
        if self.ui is not None and self.ui._srv is not None:
            try:
                self.ui._srv.shutdown()
            finally:
                self.ui._srv.server_close()
            self.ui._srv = None

    def get(self, path):
        return support.http_request(self.port, "GET", path)

    def post(self, path, body=None, raw=None):
        return support.http_request(self.port, "POST", path, body=body, raw=raw)

    def get_config(self):
        r = self.get("/api/config")
        self.assertEqual(r.status, 200)
        return r.json()

    def start_scan(self):
        r = self.post("/api/scan")
        self.assertIn(r.status, (200, 202))
        return r


class IndexAndStaticServingTests(HttpCase):
    def test_index_is_new_ui(self):
        r = self.get("/")
        self.assertEqual(r.status, 200)
        self.assertIn("text/html", r.headers.get("Content-Type", ""))
        self.assertEqual(r.body.decode("utf-8"), PAGE)
        for label in ("现状", "扫描设备", "桥接设置", "巴法云主题", "参数设置"):
            self.assertIn(label, r.text)
        self.assertIn('id="view"', r.text)
        self.assertIn('id="tabbar"', r.text)
        self.assertIn("aria-live", r.text)
        self.assertEqual(self.get("/index.html").status, 200)
        self.assertEqual(self.get("/no-such").status, 404)
        self.assertEqual(self.post("/api/nope", {}).status, 404)

    def test_index_has_no_alert_confirm_external_resources(self):
        r = self.get("/")
        self.assertNotIn("alert(", r.text)
        self.assertNotIn("confirm(", r.text)
        self.assertNotIn("<link", r.text.lower())
        self.assertNotIn("@import", r.text)
        self.assertNotIn('<script src', r.text)
        self.assertNotIn("http://cdn", r.text)

    def test_html_and_api_do_not_leak_secrets(self):
        for path in ("/", "/api/status", "/api/config"):
            r = self.get(path)
            self.assertEqual(r.status, 200, path)
            self.assertNotIn(SECRET_UID, r.text, path)
            self.assertNotIn(SECRET_PASS, r.text, path)
            self.assertNotIn("_secrets", r.text, path)


class StatusCompatTests(HttpCase):
    def test_status_top_level_shape(self):
        r = self.get("/api/status")
        self.assertEqual(r.status, 200)
        self.assertIn("application/json", r.headers.get("Content-Type", ""))
        j = r.json()
        self.assertEqual(set(j), {"now", "uptime_s", "links", "devices",
                                  "topics", "logs"})
        self.assertNotIn("scan", j)
        self.assertIsInstance(j["now"], (int, float))
        self.assertGreaterEqual(j["uptime_s"], 0)
        self.assertEqual(set(j["links"]),
                         {"gateway", "mqtt", "bemfa", "tuya", "knx_poll"})
        self.assertTrue({"ok", "host", "last_ok_ts"} <= set(j["links"]["gateway"]))
        self.assertTrue({"ok", "host", "port", "discovery_count"}
                        <= set(j["links"]["mqtt"]))
        self.assertTrue({"enabled", "ok", "topic_count"} <= set(j["links"]["bemfa"]))
        self.assertTrue({"ok", "devices", "last_ts"} <= set(j["links"]["tuya"]))
        self.assertTrue({"ok", "ts", "module"} <= set(j["links"]["knx_poll"]))
        self.assertIsInstance(j["logs"], list)

    def test_status_devices_and_topics_old_fields(self):
        j = self.get("/api/status").json()
        self.assertEqual(len(j["devices"]), 8)
        need = {"aid", "name", "type", "transport", "state", "state_dp",
                "temp_dp", "temp_min", "temp_max", "module", "cid"}
        for d in j["devices"]:
            self.assertTrue(need <= set(d), set(d))
        self.assertEqual(len(j["topics"]), 2)
        for t in j["topics"]:
            self.assertTrue({"topic", "device", "kind", "dp", "last"} <= set(t))
        by_topic = {t["topic"]: t for t in j["topics"]}
        self.assertEqual(by_topic["AC005"]["last"], "on")
        self.assertIsNone(by_topic["LIGHT002"]["last"])

    def test_status_uid_is_masked_not_full(self):
        j = self.get("/api/status").json()
        self.assertEqual(j["links"]["bemfa"]["uid_mask"], "UID-…1ac9")
        self.assertNotEqual(j["links"]["bemfa"]["uid_mask"], SECRET_UID)


class CmdCompatTests(HttpCase):
    def test_cmd_knx_response_shape(self):
        r = self.post("/api/cmd", {"aid": "ac1", "dp": "2", "value": "26"})
        self.assertEqual(r.status, 200)
        j = r.json()
        self.assertEqual(j, {"ok": True, "aid": "ac1", "dp": "2", "value": "26"})
        self.assertEqual(set(j), {"ok", "aid", "dp", "value"})
        self.assertEqual(self.ui.gw.control_calls, [("12/4/0", 2, 26)])

    def test_cmd_bool_value_becomes_string(self):
        r = self.post("/api/cmd", {"aid": "ac1", "dp": "1", "value": True})
        self.assertEqual(r.json(), {"ok": True, "aid": "ac1", "dp": "1",
                                    "value": "true"})
        self.assertEqual(self.ui.gw.control_calls[0], ("12/1/0", 0, 1))

    def test_cmd_zigbee_and_unknown_aid(self):
        r = self.post("/api/cmd", {"aid": "light1", "dp": "25", "value": "false"})
        self.assertEqual(r.json(), {"ok": True, "aid": "light1", "dp": "25",
                                    "value": "false"})
        self.assertEqual(self.ui.tuya.set_calls, [("a4c1380000000000", "25", False)])
        r = self.post("/api/cmd", {"aid": "nope", "dp": "1", "value": "true"})
        self.assertEqual(r.status, 200)
        self.assertEqual(set(r.json()), {"ok", "aid", "dp", "value"})
        self.assertFalse(r.json()["ok"])

    def test_cmd_bad_json_still_400_ok_false(self):
        r = self.post("/api/cmd", raw="{not json")
        self.assertEqual(r.status, 400)
        self.assertEqual(r.json(), {"ok": False, "msg": "bad json"})


class ScanHttpTests(HttpCase):
    def test_scan_initial_idle_and_get_has_no_io(self):
        r = self.get("/api/scan")
        self.assertEqual(r.status, 200)
        j = r.json()
        self.assertEqual(j["status"], "idle")
        self.assertEqual(j["devices"], [])
        self.assertEqual(j["started_at"], 0)
        self.get("/api/scan")
        self.get("/api/scan")
        self.assertEqual(self.ui.gw.load_calls, 0)
        self.assertEqual(self.ui.tuya.online_calls, 0)

    def test_post_running_duplicate_and_done(self):
        gate = threading.Event()
        self.ui.gw.gate = gate
        before = support.read_bytes(self.path)
        state_before = copy.deepcopy(self.ui.core.state)

        r = self.post("/api/scan")
        self.assertEqual(r.status, 202)
        snap = r.json()
        self.assertEqual(snap["status"], "running")
        started_at = snap["started_at"]

        r2 = self.post("/api/scan")
        self.assertEqual(r2.status, 200)
        self.assertEqual(r2.json()["status"], "running")
        self.assertEqual(r2.json()["started_at"], started_at)

        gate.set()
        final = support.wait_scan_done(self.port, timeout=5)
        self.assertEqual(final["status"], "done")
        self.assertEqual(len(final["devices"]), 5)
        self.assertEqual(self.ui.gw.load_calls, 1)
        # 扫描只读：不动 config.yaml、不动 core.state
        self.assertEqual(support.read_bytes(self.path), before)
        self.assertEqual(self.ui.core.state, state_before)

    def test_scan_error_state_via_http(self):
        self.ui.gw.error = "loadModules 请求失败"
        self.ui.tuya.fail = "subdev_query 请求失败"
        self.start_scan()
        final = support.wait_scan_done(self.port, timeout=5)
        self.assertEqual(final["status"], "error")
        self.assertFalse(final["sources"]["knx"]["ok"])
        self.assertFalse(final["sources"]["zigbee"]["ok"])

    def test_scan_partial_via_http(self):
        self.ui.tuya.errors = {"a4c138f2b9c0001": "dps 读取失败"}
        self.ui.tuya.dps.pop("a4c138f2b9c0001", None)
        self.start_scan()
        final = support.wait_scan_done(self.port, timeout=5)
        self.assertEqual(final["status"], "partial")
        bad = next(d for d in final["devices"] if d["id"] == "a4c138f2b9c0001")
        self.assertEqual(bad["error"], "dps 读取失败")


class ConfigHttpTests(HttpCase):
    def test_get_config_shape(self):
        j = self.get_config()
        self.assertEqual(set(j), {"ok", "rev", "writable", "params", "devices",
                                  "topics", "shadowed"})
        self.assertTrue(j["ok"])
        self.assertTrue(j["writable"])
        self.assertEqual(j["rev"], hashlib.sha256(support.read_bytes(self.path)).hexdigest())
        self.assertEqual(len(j["devices"]), 8)
        self.assertEqual(len(j["topics"]), 2)
        self.assertEqual(set(support.flatten_params(j["params"])),
                         {"gateway.host", "gateway.poll_interval", "tuya.poll_interval",
                          "web.port", "mqtt.host", "mqtt.port", "mqtt.base_topic",
                          "mqtt.discovery_prefix", "bemfa.server", "bemfa.port"})
        self.assertEqual(j["shadowed"], {})

    def test_post_params_success_and_rev(self):
        g = self.get_config()
        p = copy.deepcopy(g["params"])
        p["gateway"]["poll_interval"] = 9
        r = self.post("/api/config", {"section": "params", "rev": g["rev"], "data": p})
        self.assertEqual(r.status, 200)
        res = r.json()
        self.assertEqual(set(res), {"ok", "rev", "saved_at", "backup",
                                    "restart_required", "warnings"})
        self.assertTrue(res["ok"])
        self.assertTrue(res["restart_required"])
        self.assertEqual(res["backup"], "config.yaml.bak")
        self.assertNotEqual(res["rev"], g["rev"])
        self.assertEqual(res["rev"], hashlib.sha256(support.read_bytes(self.path)).hexdigest())
        g2 = self.get_config()
        self.assertEqual(g2["rev"], res["rev"])
        self.assertEqual(g2["params"]["gateway"]["poll_interval"], 9)
        # 内存 cfg 不变（重启后才生效）
        self.assertEqual(self.ui.cfg["gateway"]["poll_interval"], 8)

    def test_post_validation_400(self):
        g = self.get_config()
        p = copy.deepcopy(g["params"])
        p["gateway"]["host"] = "http://bad"
        p["web"]["port"] = 70000
        before = support.read_bytes(self.path)
        r = self.post("/api/config", {"section": "params", "rev": g["rev"], "data": p})
        self.assertEqual(r.status, 400)
        j = r.json()
        self.assertFalse(j["ok"])
        self.assertEqual(j["code"], "validation")
        fields = {e["field"] for e in j["errors"]}
        self.assertEqual(fields, {"gateway.host", "web.port"})
        self.assertEqual(support.read_bytes(self.path), before)

    def test_post_devices_validation_400_field_paths(self):
        g = self.get_config()
        devs = copy.deepcopy(g["devices"])
        devs[0]["aid"] = "bad aid"
        r = self.post("/api/config", {"section": "devices", "rev": g["rev"], "data": devs})
        self.assertEqual(r.status, 400)
        self.assertEqual(r.json()["code"], "validation")
        self.assertIn("devices[0].aid", {e["field"] for e in r.json()["errors"]})

    def test_post_topics_warning_still_200(self):
        g = self.get_config()
        topics = copy.deepcopy(g["topics"])
        topics[0]["kind"] = "light"
        r = self.post("/api/config", {"section": "topics", "rev": g["rev"], "data": topics})
        self.assertEqual(r.status, 200)
        res = r.json()
        self.assertTrue(any("后缀 005" in w for w in res["warnings"]))

    def test_post_conflict_409(self):
        g = self.get_config()
        p = copy.deepcopy(g["params"])
        p["gateway"]["poll_interval"] = 9
        self.assertEqual(
            self.post("/api/config", {"section": "params", "rev": g["rev"], "data": p}).status,
            200)
        p2 = copy.deepcopy(g["params"])
        p2["gateway"]["poll_interval"] = 10
        r = self.post("/api/config", {"section": "params", "rev": g["rev"], "data": p2})
        self.assertEqual(r.status, 409)
        self.assertEqual(r.json().get("code"), "conflict")
        self.assertFalse(r.json()["ok"])

    def test_post_unknown_section_and_bad_json(self):
        g = self.get_config()
        r = self.post("/api/config", {"section": "secrets", "rev": g["rev"], "data": {}})
        self.assertEqual(r.status, 400)
        self.assertEqual(r.json()["code"], "validation")
        r = self.post("/api/config", raw="{not json")
        self.assertEqual(r.status, 400)
        self.assertEqual(r.json()["code"], "validation")
        r = self.post("/api/config", raw="[1,2]")
        self.assertEqual(r.status, 400)
        # 超大 body：只发 header 声明 Content-Length > MAX_BODY，服务端应立即 400 并关闭，无需真的发完 512KB
        status, payload = self._post_oversized(g)
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(payload)["code"], "validation")

    def _post_oversized(self, g):
        import socket
        s = socket.create_connection(("127.0.0.1", self.port), timeout=5)
        try:
            s.sendall(
                b"POST /api/config HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                b"Content-Type: application/json\r\n"
                b"Content-Length: " + str(MAX_BODY + 10).encode() + b"\r\n"
                b"Connection: close\r\n\r\n")
            data = b""
            while b"\r\n\r\n" not in data:
                chunk = s.recv(4096)
                if not chunk:
                    break
                data += chunk
            head, _, body = data.partition(b"\r\n\r\n")
            status = int(head.split(b" ", 2)[1])
            while True:
                chunk = s.recv(4096)
                if not chunk:
                    break
                body += chunk
            return status, body.decode("utf-8")
        finally:
            s.close()

    def test_post_readonly_500(self):
        os.chmod(self.path, 0o444)
        self.addCleanup(os.chmod, self.path, 0o644)
        if os.access(self.path, os.W_OK):
            self.skipTest("当前进程（可能是 root）仍可写 chmod 444 文件")
        g = self.get_config()
        self.assertFalse(g["writable"])
        r = self.post("/api/config", {"section": "params", "rev": g["rev"],
                                      "data": copy.deepcopy(g["params"])})
        self.assertEqual(r.status, 500)
        j = r.json()
        self.assertEqual(j["code"], "readonly")
        self.assertIn("docker-compose.yml", j["msg"])
        self.assertIn("./config:/config:ro", j["msg"])

    def test_post_ignores_client_path_and_does_not_write_elsewhere(self):
        g = self.get_config()
        p = copy.deepcopy(g["params"])
        p["gateway"]["poll_interval"] = 9
        target = os.path.join(self.tmp, "other.yaml")
        r = self.post("/api/config", {"section": "params", "rev": g["rev"],
                                      "data": p, "path": target,
                                      "file": target, "config_dir": "/etc"})
        self.assertEqual(r.status, 200)
        self.assertFalse(os.path.exists(target))
        self.assertFalse(os.path.exists("/etc/config.yaml"))

    def test_http_shadowed(self):
        self._stop_ui()
        with mock.patch.dict(os.environ, {"GW_HOST": "10.1.1.1"}):
            self._start_ui()
            j = self.get_config()
            self.assertIn("gateway.host", j["shadowed"])
            self.assertEqual(j["shadowed"]["gateway.host"]["env"], "GW_HOST")
            self.assertEqual(j["shadowed"]["gateway.host"]["value"], "10.1.1.1")


if __name__ == "__main__":
    unittest.main()
