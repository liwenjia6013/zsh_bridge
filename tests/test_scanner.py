"""ScanManager：状态机 / 来源失败 / 逐项 dps 失败 / 匹配 / 只读 / deadline。"""
from __future__ import annotations

import copy
import json
import math
import threading
import time
import types
import unittest
from types import SimpleNamespace
from unittest import mock

from tests import support
from zsh_bridge.scanner import ScanManager, json_safe


def make_core():
    devices = {
        "ac1": {"aid": "ac1", "name": "空调1", "transport": "knx", "module": "255"},
        "dinuan": {"aid": "dinuan", "name": "地暖", "transport": "knx", "module": "261"},
        "light1": {"aid": "light1", "name": "示例灯", "transport": "tuya",
                   "cid": "a4c1380000000000"},
        "light1b": {"aid": "light1b", "name": "示例灯副路", "transport": "tuya",
                    "cid": "a4c1380000000000"},
    }
    return SimpleNamespace(
        devices=devices,
        state={"ac1": {"1": True, "2": 26}, "light1": {"25": True}},
        last_knx_poll={"ts": 111.0, "ok": True, "module": "255"},
        last_tuya_poll={"ts": 222.0, "ok": True},
    )


class ScannerFlowTests(unittest.TestCase):
    def setUp(self):
        self.core = make_core()
        self.gw = support.FakeGateway()
        self.tuya = support.FakeTuya()
        self.scan = ScanManager(self.gw, self.tuya, self.core, budget_s=5)

    def run_scan(self):
        snap, started = self.scan.start()
        self.assertTrue(started)
        self.assertEqual(snap["status"], "running")
        return self.scan.wait(5)

    # ---------------- 形状 / 状态机 ----------------
    def test_idle_snapshot_shape_and_no_io(self):
        s = self.scan.snapshot()
        self.assertEqual(s["status"], "idle")
        self.assertEqual(s["started_at"], 0)
        self.assertEqual(s["finished_at"], 0)
        self.assertEqual(s["duration_ms"], 0)
        self.assertEqual(s["devices"], [])
        self.assertEqual(s["errors"], [])
        self.assertEqual(set(s["sources"]), {"knx", "zigbee"})
        for src in s["sources"].values():
            self.assertEqual(src, {"ok": None, "count": 0, "error": None})
        self.scan.snapshot()
        self.assertEqual(self.gw.load_calls, 0)
        self.assertEqual(self.tuya.online_calls, 0)

    def test_idle_running_done(self):
        t0 = time.time()
        snap, started = self.scan.start()
        self.assertTrue(started)
        self.assertEqual(snap["status"], "running")
        self.assertGreaterEqual(snap["started_at"], t0)
        self.assertEqual(snap["finished_at"], 0)
        self.assertEqual(snap["devices"], [])
        final = self.scan.wait(5)
        self.assertEqual(final["status"], "done")
        self.assertEqual(final["errors"], [])
        self.assertGreater(final["finished_at"], 0)
        self.assertGreaterEqual(final["duration_ms"], 0)
        self.assertEqual(final["sources"]["knx"],
                         {"ok": True, "count": 3, "error": None})
        self.assertEqual(final["sources"]["zigbee"],
                         {"ok": True, "count": 2, "error": None})
        self.assertEqual(len(final["devices"]), 5)
        self.assertEqual(set(final["devices"][0]),
                         {"kind", "id", "cid", "module", "name", "online",
                          "bridged", "aids", "dps", "error"})
        json.dumps(final, ensure_ascii=False)  # 必须可 JSON 序列化

    def test_devices_online_bridged_match_and_sort(self):
        final = self.run_scan()
        devs = final["devices"]
        by_id = {d["id"]: d for d in devs}
        # online:null 必须原样保留（不能变成 False/离线）
        self.assertIn("online", by_id["255"])
        self.assertIsNone(by_id["255"]["online"])
        self.assertIs(by_id["299"]["online"], True)
        # KNX：无 dps，error None；按 module 匹配已桥接 aid
        self.assertEqual(by_id["255"]["bridged"], True)
        self.assertEqual(by_id["255"]["aids"], ["ac1"])
        self.assertEqual(by_id["255"]["kind"], "knx")
        self.assertIsNone(by_id["255"]["cid"])
        self.assertIsNone(by_id["255"]["dps"])
        self.assertIsNone(by_id["255"]["error"])
        self.assertEqual(by_id["261"]["aids"], ["dinuan"])
        self.assertEqual(by_id["299"]["bridged"], False)
        self.assertEqual(by_id["299"]["aids"], [])
        # Zigbee：按 cid 匹配，多 aid 都列出
        zg = by_id["a4c1380000000000"]
        self.assertEqual(zg["kind"], "zigbee")
        self.assertEqual(zg["bridged"], True)
        self.assertEqual(zg["aids"], ["light1", "light1b"])
        self.assertEqual(zg["dps"], {"25": True})
        self.assertIsNone(zg["error"])
        self.assertIs(zg["online"], True)
        self.assertEqual(by_id["a4c138f2b9c0001"]["bridged"], False)
        self.assertEqual(by_id["a4c138f2b9c0001"]["dps"], {"24": False, "25": True})
        # 未桥接排前；同组 zigbee 优先，再按 id
        flags = [bool(d["bridged"]) for d in devs]
        self.assertEqual(flags, sorted(flags))
        expect_order = sorted(devs, key=lambda d: (
            1 if d["bridged"] else 0,
            0 if d["kind"] == "zigbee" else 1,
            str(d["id"]),
        ))
        self.assertEqual(devs, expect_order)

    def test_name_falls_back_to_core_device_name(self):
        final = self.run_scan()
        zg = next(d for d in final["devices"] if d["id"] == "a4c1380000000000")
        self.assertEqual(zg["name"], "示例灯")  # gateway 节点 name=None
        self.assertEqual(next(d for d in final["devices"]
                              if d["id"] == "a4c138f2b9c0001")["name"], "新灯")

    def test_online_false_and_null_are_distinct(self):
        gw = support.FakeGateway(modules=[
            {"module": "400", "name": "离线模块", "online": False},
            {"module": "401", "name": "未知模块", "online": None},
        ])
        scan = ScanManager(gw, support.FakeTuya(nodes=[]), self.core, budget_s=5)
        snap, _ = scan.start()
        final = scan.wait(5)
        by_id = {d["id"]: d for d in final["devices"]}
        self.assertIs(by_id["400"]["online"], False)
        self.assertIsNone(by_id["401"]["online"])

    def test_start_while_running_does_not_restart(self):
        gate = threading.Event()
        gw = support.FakeGateway(gate=gate)
        scan = ScanManager(gw, support.FakeTuya(), self.core, budget_s=5)
        first, started = scan.start()
        self.assertTrue(started)
        second, started2 = scan.start()
        self.assertFalse(started2)
        self.assertEqual(second["status"], "running")
        self.assertEqual(second["started_at"], first["started_at"])
        gate.set()
        final = scan.wait(5)
        self.assertEqual(final["status"], "done")
        self.assertEqual(gw.load_calls, 1)

    def test_snapshot_is_deep_copy_and_does_not_call_io(self):
        self.run_scan()
        load_calls, online_calls = self.gw.load_calls, self.tuya.online_calls
        s = self.scan.snapshot()
        s["devices"].clear()
        s["sources"]["knx"]["count"] = 999
        fresh = self.scan.snapshot()
        self.assertEqual(len(fresh["devices"]), 5)
        self.assertEqual(fresh["sources"]["knx"]["count"], 3)
        self.scan.snapshot()
        self.scan.snapshot()
        self.assertEqual(self.gw.load_calls, load_calls)
        self.assertEqual(self.tuya.online_calls, online_calls)

    def test_scan_does_not_touch_core_state_or_poll_timestamps(self):
        before_state = copy.deepcopy(self.core.state)
        before_knx = copy.deepcopy(self.core.last_knx_poll)
        before_tuya = copy.deepcopy(self.core.last_tuya_poll)
        self.run_scan()
        self.assertEqual(self.core.state, before_state)
        self.assertEqual(self.core.last_knx_poll, before_knx)
        self.assertEqual(self.core.last_tuya_poll, before_tuya)
        # 也不应写入新的状态 key
        self.assertEqual(set(self.core.state), {"ac1", "light1"})

    def test_can_scan_again_after_done(self):
        self.run_scan()
        again, started = self.scan.start()
        self.assertTrue(started)
        self.assertEqual(again["status"], "running")
        self.assertEqual(self.scan.wait(5)["status"], "done")
        self.assertEqual(self.gw.load_calls, 2)

    def test_new_manager_is_idle(self):
        self.run_scan()
        fresh = ScanManager(self.gw, self.tuya, self.core, budget_s=5)
        self.assertEqual(fresh.snapshot()["status"], "idle")
        self.assertEqual(fresh.snapshot()["devices"], [])

    # ---------------- 失败 / partial / error ----------------
    def test_zigbee_unconfigured_is_partial(self):
        scan = ScanManager(self.gw, None, self.core, budget_s=5)
        scan.start()
        final = scan.wait(5)
        self.assertEqual(final["status"], "partial")
        self.assertFalse(final["sources"]["zigbee"]["ok"])
        self.assertIn("GW_LOCAL_KEY", final["sources"]["zigbee"]["error"])
        self.assertTrue(final["sources"]["knx"]["ok"])
        self.assertTrue(any("Zigbee:" in e for e in final["errors"]))
        self.assertEqual(len(final["devices"]), 3)

    def test_knx_source_failure_is_partial_zigbee_kept(self):
        self.gw.error = "loadModules 请求失败"
        final = self.run_scan()
        self.assertEqual(final["status"], "partial")
        self.assertEqual(final["sources"]["knx"],
                         {"ok": False, "count": 0, "error": "loadModules 请求失败"})
        self.assertTrue(final["sources"]["zigbee"]["ok"])
        self.assertTrue(any("KNX:" in e for e in final["errors"]))
        self.assertEqual({d["kind"] for d in final["devices"]}, {"zigbee"})

    def test_per_item_dps_failure_keeps_row_and_is_partial(self):
        self.tuya.errors = {"a4c138f2b9c0001": "dps 读取失败"}
        # 该错误 cid 不在 dps 里
        self.tuya.dps.pop("a4c138f2b9c0001", None)
        final = self.run_scan()
        self.assertEqual(final["status"], "partial")
        dev = next(d for d in final["devices"] if d["id"] == "a4c138f2b9c0001")
        self.assertEqual(dev["error"], "dps 读取失败")
        self.assertIsNone(dev["dps"])
        self.assertEqual(dev["online"], True)
        self.assertTrue(any("dps 读取失败" in e for e in final["errors"]))
        # 其余设备正常
        okdev = next(d for d in final["devices"] if d["id"] == "a4c1380000000000")
        self.assertIsNone(okdev["error"])

    def test_missing_dps_entry_becomes_error(self):
        self.tuya.dps = {}
        final = self.run_scan()
        self.assertEqual(final["status"], "partial")
        zg = [d for d in final["devices"] if d["kind"] == "zigbee"]
        self.assertEqual(len(zg), 2)
        self.assertTrue(all(d["error"] == "dps 读取失败" for d in zg))

    def test_scan_status_exception_marks_every_cid_failed(self):
        self.tuya.scan_raises = RuntimeError("boom")
        final = self.run_scan()
        self.assertEqual(final["status"], "partial")
        zg = [d for d in final["devices"] if d["kind"] == "zigbee"]
        self.assertEqual(len(zg), 2)
        self.assertTrue(all(d["error"] == "dps 读取失败" for d in zg))

    def test_both_sources_fail_is_error(self):
        self.gw.error = "loadModules 请求失败"
        self.tuya.fail = "subdev_query 请求失败"
        final = self.run_scan()
        self.assertEqual(final["status"], "error")
        self.assertFalse(final["sources"]["knx"]["ok"])
        self.assertFalse(final["sources"]["zigbee"]["ok"])
        self.assertEqual(final["devices"], [])
        self.assertEqual(len(final["errors"]), 2)

    def test_empty_result_is_done(self):
        gw = support.FakeGateway(modules=[])
        tuya = support.FakeTuya(nodes=[], dps={})
        scan = ScanManager(gw, tuya, self.core, budget_s=5)
        scan.start()
        final = scan.wait(5)
        self.assertEqual(final["status"], "done")
        self.assertEqual(final["devices"], [])
        self.assertEqual(final["errors"], [])
        self.assertEqual(final["sources"]["knx"]["ok"], True)
        self.assertEqual(final["sources"]["zigbee"]["ok"], True)

    # ---------------- deadline / 兼容路径 ----------------
    def test_scan_status_receives_deadline(self):
        self.run_scan()
        self.assertEqual(len(self.tuya.scan_calls), 1)
        dl = self.tuya.scan_calls[0]["deadline"]
        self.assertIsNotNone(dl)
        self.assertLess(abs(dl - (time.monotonic() + 5)), 2.0)
        self.assertEqual(self.tuya.scan_calls[0]["cids"],
                         ["a4c1380000000000", "a4c138f2b9c0001"])

    def test_scan_status_keyword_only_deadline_detected(self):
        class KwOnlyTuya(support.FakeTuya):
            def scan_status(self, cids, *, deadline=None):
                self.scan_calls.append({"cids": list(cids), "deadline": deadline})
                return {c: self.dps[c] for c in cids if c in self.dps}, {}
        t = KwOnlyTuya()
        scan = ScanManager(self.gw, t, self.core, budget_s=5)
        scan.start()
        self.assertEqual(scan.wait(5)["status"], "done")
        self.assertIsNotNone(t.scan_calls[0]["deadline"])

    def test_fallback_status_loop_times_out_remaining(self):
        class LegacyTuya(support.FakeTuya):
            scan_status = None
            status_many = None

            def status(self, cid):
                self.status_calls.append(cid)
                return {"25": True}

        t = LegacyTuya()
        t.status_calls = []
        scan = ScanManager(self.gw, t, self.core, budget_s=5)
        clock = {"t": 0.0}
        orig_status = t.status

        def slow_status(cid):
            clock["t"] += 2.0
            return orig_status(cid)

        t.status = slow_status
        with mock.patch("zsh_bridge.scanner.time.monotonic",
                        side_effect=lambda: clock["t"]):
            ok, _nodes, dps_by, errs, err = scan._zigbee_source(deadline_mono=1.5)
        self.assertTrue(ok)
        self.assertIsNone(err)
        # 第一个 cid 读完就用掉 2 秒 > deadline 1.5，剩下的标「扫描超时」
        self.assertEqual(t.status_calls, ["a4c1380000000000"])
        self.assertEqual(set(dps_by), {"a4c1380000000000"})
        self.assertEqual(errs, {"a4c138f2b9c0001": "扫描超时"})

    def test_budget_zero_marks_zigbee_timeout_and_status_not_called(self):
        class LegacyTuya(support.FakeTuya):
            scan_status = None
            status_many = None

            def status(self, cid):
                self.calls.append(cid)
                return {"25": True}

        t = LegacyTuya()
        t.calls = []
        scan = ScanManager(self.gw, t, self.core, budget_s=0)
        scan.start()
        final = scan.wait(5)
        self.assertEqual(t.calls, [])
        self.assertEqual(final["status"], "partial")
        zg = [d for d in final["devices"] if d["kind"] == "zigbee"]
        self.assertEqual(len(zg), 2)
        self.assertTrue(all(d["error"] == "扫描超时" for d in zg))

    def test_legacy_gateway_load_modules_fallback(self):
        class LegacyGateway:
            def __init__(self):
                self.last_modules_error = None
                self.calls = 0

            def load_modules(self):
                self.calls += 1
                return [{"module": "500", "name": "老接口模块", "online": None}]

        gw = LegacyGateway()
        scan = ScanManager(gw, support.FakeTuya(), self.core, budget_s=5)
        scan.start()
        final = scan.wait(5)
        self.assertEqual(gw.calls, 1)
        self.assertEqual(final["sources"]["knx"]["ok"], True)
        self.assertIn("500", {d["id"] for d in final["devices"]})

    def test_legacy_gateway_load_modules_error_is_failure(self):
        class LegacyGateway:
            def __init__(self):
                self.last_modules_error = "loadModules 返回格式无法识别"

            def load_modules(self):
                return []

        scan = ScanManager(LegacyGateway(), support.FakeTuya(), self.core, budget_s=5)
        scan.start()
        final = scan.wait(5)
        self.assertEqual(final["status"], "partial")
        self.assertFalse(final["sources"]["knx"]["ok"])
        self.assertIn("格式无法识别", final["sources"]["knx"]["error"])

    def test_legacy_tuya_online_nodes_fallback(self):
        class LegacyTuya(support.FakeTuya):
            online_nodes_detailed = None

            def online_nodes(self):
                self.online_calls += 1
                self.last_online_error = None
                return [n["cid"] for n in self.nodes]

        t = LegacyTuya()
        scan = ScanManager(self.gw, t, self.core, budget_s=5)
        scan.start()
        final = scan.wait(5)
        self.assertEqual(final["status"], "done")
        self.assertEqual(len(final["devices"]), 5)
        self.assertEqual(t.online_calls, 1)


class JsonSafeTests(unittest.TestCase):
    def test_json_safe_values(self):
        v = {"s": "x", "t": True, "n": None, "i": 3,
             "b": bytearray(b"\x01\xab"), "f": float("inf"),
             "x": (1, {"a": float("nan")}), "set": {1}}
        out = json_safe(v)
        self.assertEqual(out["b"], "01ab")
        self.assertEqual(out["f"], "inf")
        self.assertEqual(out["x"], [1, {"a": "nan"}])
        self.assertEqual(out["set"], [1])
        json.dumps(out)  # 必须没有 NaN/Infinity 字面量
        self.assertNotIn("Infinity", json.dumps(out))

    def test_json_safe_handles_unknown_objects(self):
        class X:
            def __str__(self):
                return "xstr"
        self.assertEqual(json_safe(X()), "xstr")
        self.assertEqual(json_safe(1.5), 1.5)


if __name__ == "__main__":
    unittest.main()
