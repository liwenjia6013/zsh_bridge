"""gateway / tuya_local 新增的防御式解析与 TuyaLocal.scan_status deadline。"""
from __future__ import annotations

import sys
import time
import types
import unittest
from unittest import mock

from zsh_bridge.gateway import parse_load_modules_data
from zsh_bridge.tuya_local import TuyaLocal, _parse_online_tokens


class LoadModulesParseTests(unittest.TestCase):
    def test_canonical_list(self):
        rows = [{"module": "255", "name": "空调1", "online": None},
                {"module": "256", "name": "", "online": True}]
        mods, err = parse_load_modules_data(rows)
        self.assertIsNone(err)
        self.assertEqual(mods, [{"module": "255", "name": "空调1", "online": None},
                                {"module": "256", "name": None, "online": True}])

    def test_list_of_strings_and_ints(self):
        mods, err = parse_load_modules_data(["255", 256, "255"])
        self.assertIsNone(err)
        self.assertEqual([m["module"] for m in mods], ["255", "256"])
        self.assertEqual(mods[0]["name"], None)
        self.assertEqual(mods[0]["online"], None)

    def test_wrapper_keys(self):
        for key in ("list", "modules", "moduleList", "module_list", "rows",
                    "items", "records", "content", "data", "children"):
            with self.subTest(key=key):
                mods, err = parse_load_modules_data({key: [{"module": "7"}]})
                self.assertIsNone(err, key)
                self.assertEqual([m["module"] for m in mods], ["7"])

    def test_nested_children(self):
        data = [{"name": "房间A", "children": [{"moduleId": "77", "name": "模块77"}]}]
        mods, err = parse_load_modules_data(data)
        self.assertIsNone(err)
        self.assertEqual(mods, [{"module": "77", "name": "模块77", "online": None}])

    def test_mapping_by_module_key(self):
        data = {"255": {"name": "A"}, "256": {"name": "B", "online": "true"}}
        mods, err = parse_load_modules_data(data)
        self.assertIsNone(err)
        self.assertEqual([(m["module"], m["name"], m["online"]) for m in mods],
                         [("255", "A", None), ("256", "B", True)])

    def test_single_object(self):
        mods, err = parse_load_modules_data({"moduleId": "88", "name": "单模块"})
        self.assertIsNone(err)
        self.assertEqual(mods[0]["module"], "88")

    def test_json_string(self):
        mods, err = parse_load_modules_data('[{"module": "9", "name": "S"}]')
        self.assertIsNone(err)
        self.assertEqual(mods[0]["module"], "9")

    def test_online_aliases_and_bool_strings(self):
        for raw, expect in ((True, True), (False, False), (1, True), (0, False),
                            ("true", True), ("1", True), ("online", True), ("on", True),
                            ("yes", True), ("false", False), ("0", False),
                            ("offline", False), ("off", False), ("no", False)):
            with self.subTest(raw=raw):
                mods, err = parse_load_modules_data([{"module": "1", "online": raw}])
                self.assertIsNone(err)
                self.assertIs(mods[0]["online"], expect)
        mods, _ = parse_load_modules_data([{"module": "1", "online": "weird"}])
        self.assertIsNone(mods[0]["online"])

    def test_alias_keys_dedupe(self):
        data = [{"module": "5", "name": "A"}, {"moduleId": "5", "name": "B"}]
        mods, err = parse_load_modules_data(data)
        self.assertIsNone(err)
        self.assertEqual(len(mods), 1)
        self.assertEqual(mods[0]["name"], "A")
        mods, _ = parse_load_modules_data([{"moduleNo": 42, "isOnline": 0}])
        self.assertEqual(mods[0]["module"], "42")
        self.assertIs(mods[0]["online"], False)

    def test_empty_is_ok(self):
        for data in ([], {}, None, {"list": []}, ""):
            if data == "":
                # 空串不是合法 JSON → 错误（不是「空结果成功」）
                mods, err = parse_load_modules_data(data)
                self.assertIsNotNone(err)
                continue
            mods, err = parse_load_modules_data(data)
            self.assertIsNone(err)
            self.assertEqual(mods, [])

    def test_malformed_is_error_not_empty(self):
        for data in (123, 1.5, True, "not json", {"foo": "bar"},
                     [{"name": "no id"}], [{"foo": 1}]):
            with self.subTest(data=data):
                mods, err = parse_load_modules_data(data)
                self.assertEqual(mods, [])
                self.assertTrue(err, f"{data!r} 应返回 error")
                self.assertIn("无法识别", err)


class OnlineTokensParseTests(unittest.TestCase):
    def test_list_of_tokens(self):
        nodes, err = _parse_online_tokens({"online": ["a", "b", {"cid": "c", "name": "N"}, "a"]})
        self.assertIsNone(err)
        self.assertEqual(nodes, [{"cid": "a", "name": None}, {"cid": "b", "name": None},
                                 {"cid": "c", "name": "N"}])

    def test_alt_keys_and_aliases(self):
        nodes, err = _parse_online_tokens({"onlineList": [{"nodeId": "x1"}]})
        self.assertIsNone(err)
        self.assertEqual(nodes, [{"cid": "x1", "name": None}])
        nodes, err = _parse_online_tokens([{"devId": "d1", "nodeName": "灯"}])
        self.assertEqual(nodes, [{"cid": "d1", "name": "灯"}])

    def test_empty_online_list_is_ok(self):
        self.assertEqual(_parse_online_tokens({"online": []}), ([], None))
        self.assertEqual(_parse_online_tokens([]), ([], None))

    def test_missing_or_malformed_is_error(self):
        for data in (None, {}, {"foo": []}, 42, "not json"):
            with self.subTest(data=data):
                nodes, err = _parse_online_tokens(data)
                self.assertEqual(nodes, [])
                self.assertTrue(err)

    def test_tokens_without_cid_is_error(self):
        nodes, err = _parse_online_tokens({"online": [{"name": "no cid"}]})
        self.assertEqual(nodes, [])
        self.assertTrue(err)


class FakeTinytuyaFactory:
    """最小 tinytuya 替身：Device(...) / status() / subdev_query() / close()。"""

    def __init__(self):
        self.state = {"status_calls": [], "subdev_calls": 0,
                      "status": {}, "subdev": None, "by_pass": True}

    def module(self):
        state = self.state
        mod = types.ModuleType("tinytuya")

        class Device:
            def __init__(self, dev_id, address=None, local_key=None,
                         parent=None, cid=None, version=None):
                self.dev_id = dev_id
                self.parent = parent
                self.cid = cid

            def set_socketTimeout(self, t):
                pass

            def set_socketRetryLimit(self, n):
                pass

            def set_socketRetryDelay(self, n):
                pass

            def status(self):
                state["status_calls"].append(self.cid)
                val = state["status"].get(self.cid, {"dps": {"1": True}})
                if isinstance(val, Exception):
                    raise val
                return val

            def subdev_query(self):
                state["subdev_calls"] += 1
                return state["subdev"]

            def set_value(self, dp, value):
                return {"dps": {str(dp): value}}

            def close(self):
                pass

        mod.Device = Device
        return mod


class TuyaLocalScanTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeTinytuyaFactory()
        self._patch = mock.patch.dict(sys.modules, {"tinytuya": self.fake.module()})
        self._patch.start()
        self.addCleanup(self._patch.stop)
        self.t = TuyaLocal("gwdev", "127.0.0.1", "localkey")

    def test_scan_status_reads_all_cids(self):
        out, errs = self.t.scan_status(["a", "b"])
        self.assertEqual(sorted(out), ["a", "b"])
        self.assertEqual(errs, {})
        self.assertEqual(self.fake.state["status_calls"], ["a", "b"])

    def test_scan_status_deadline_marks_remaining_timeout(self):
        deadline = time.monotonic() - 1
        out, errs = self.t.scan_status(["a", "b", "c"], deadline=deadline)
        self.assertEqual(out, {})
        self.assertEqual(errs, {"a": "扫描超时", "b": "扫描超时", "c": "扫描超时"})
        self.assertEqual(self.fake.state["status_calls"], [])

    def test_scan_status_deadline_after_first(self):
        self.fake.state["status"] = {"a": {"dps": {"25": True}}}
        # 用一个刚刚创建的过去 deadline：不调用任何 cid；用未来 deadline 正常读。
        out, errs = self.t.scan_status(["a"], deadline=time.monotonic() + 5)
        self.assertEqual(out, {"a": {"25": True}})

    def test_scan_status_error_results(self):
        self.fake.state["status"] = {"a": {"Err": "timeout"},
                                     "b": RuntimeError("boom")}
        out, errs = self.t.scan_status(["a", "b", "c"])
        self.assertEqual(errs["a"], "dps 读取失败")
        self.assertEqual(errs["b"], "dps 读取失败")
        self.assertEqual(out.get("c"), {"1": True})

    def test_online_nodes_detailed_parses_data_online(self):
        self.fake.state["subdev"] = {"data": {"online": [{"cid": "x1", "name": "灯A"}]}}
        ok, nodes, err = self.t.online_nodes_detailed()
        self.assertTrue(ok)
        self.assertIsNone(err)
        self.assertEqual(nodes, [{"cid": "x1", "name": "灯A"}])

    def test_online_nodes_detailed_errors_not_empty(self):
        self.fake.state["subdev"] = None
        ok, nodes, err = self.t.online_nodes_detailed()
        self.assertFalse(ok)
        self.assertEqual(nodes, [])
        self.assertTrue(err)
        self.fake.state["subdev"] = {"Err": "auth failed"}
        ok, nodes, err = self.t.online_nodes_detailed()
        self.assertFalse(ok)
        self.assertIn("auth failed", err)
        self.fake.state["subdev"] = {"data": {"no_online": []}}
        ok, nodes, err = self.t.online_nodes_detailed()
        self.assertFalse(ok)
        self.assertIn("无法识别", err)

    def test_online_nodes_returns_cids(self):
        self.fake.state["subdev"] = {"data": {"online": ["a", "b"]}}
        self.assertEqual(self.t.online_nodes(), ["a", "b"])


if __name__ == "__main__":
    unittest.main()
