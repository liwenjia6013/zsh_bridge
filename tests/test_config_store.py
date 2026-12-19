"""config_store 的校验 / rev 冲突 / 备份原子写 / shadowed / 不改内存 cfg。"""
from __future__ import annotations

import copy
import errno
import hashlib
import json
import os
import stat
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

import yaml

from tests import support
from zsh_bridge import config as cfgmod
from zsh_bridge.config_store import (
    ConfigStore,
    ConfigStoreError,
    PARAM_FIELDS,
    READONLY_MSG,
    validate_devices,
    validate_params,
    validate_topics,
)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def set_param(params, path, value):
    sec, key = path.split(".")
    params.setdefault(sec, {})[key] = value


class BaseCase(unittest.TestCase):
    def setUp(self):
        self._env = support.no_shadow_env()
        self._env.__enter__()
        self.addCleanup(self._env.__exit__, None, None, None)
        self.tmp = support.make_config_dir()
        self.addCleanup(support.rmtree, self.tmp)
        self.path = os.path.join(self.tmp, "config.yaml")
        self.store = ConfigStore(self.tmp)

    def read_doc(self):
        return support.read_yaml(self.path)

    def write_doc(self, doc):
        support.write_yaml(self.path, doc)


class ReadShapeTests(BaseCase):
    def test_get_shape_and_rev(self):
        g = self.store.get()
        self.assertEqual(set(g), {"ok", "rev", "writable", "params", "devices",
                                  "topics", "shadowed"})
        self.assertTrue(g["ok"])
        self.assertTrue(g["writable"])
        self.assertEqual(g["rev"], sha(support.read_bytes(self.path)))
        self.assertEqual(g["shadowed"], {})

    def test_params_has_exactly_ten_whitelisted_leaves(self):
        g = self.store.get()
        flat = support.flatten_params(g["params"])
        self.assertEqual(set(flat), set(PARAM_FIELDS))
        self.assertEqual(len(PARAM_FIELDS), 10)
        self.assertEqual(PARAM_FIELDS, (
            "gateway.host", "gateway.poll_interval", "tuya.poll_interval",
            "web.port", "mqtt.host", "mqtt.port", "mqtt.base_topic",
            "mqtt.discovery_prefix", "bemfa.server", "bemfa.port"))
        self.assertEqual(flat["gateway.host"], "192.168.1.100")
        self.assertEqual(flat["gateway.poll_interval"], 8)
        self.assertEqual(flat["web.port"], 8080)

    def test_devices_are_raw_editable_shape(self):
        """GET 的 devices 来自 raw config：含 knx / dp，无 transport 派生字段。"""
        g = self.store.get()
        self.assertEqual(len(g["devices"]), 8)
        by_aid = {d["aid"]: d for d in g["devices"]}
        self.assertIn("knx", by_aid["ac1"])
        self.assertIn("state_dp", by_aid["ac1"])
        self.assertEqual(by_aid["light1"]["cid"], "a4c1380000000000")
        self.assertEqual(by_aid["light1"]["dp"], "25")
        for d in g["devices"]:
            self.assertNotIn("transport", d)
        self.assertEqual(len(g["topics"]), 2)

    def test_get_never_exposes_secrets(self):
        secret = "TOP-SECRET-UID-9f3a"
        passw = "PASS-SENTINEL-x7"
        support.write_secrets(
            self.tmp,
            f"BEMFA_UID={secret}\nGW_PASS={passw}\nGW_USER=admin\n"
            f"GW_LOCAL_KEY=KEY-{secret}\nMQTT_PASS={passw}\n")
        cfg = cfgmod.load(self.tmp)
        store = ConfigStore(self.tmp, cfg)
        payload = store.get()
        text = json.dumps(payload, ensure_ascii=False)
        self.assertNotIn(secret, text)
        self.assertNotIn(passw, text)
        self.assertNotIn("_secrets", payload)
        self.assertNotIn("_secrets", text)
        # params 只含 10 个白名单字段，不含 user/password/uid
        self.assertEqual(set(support.flatten_params(payload["params"])),
                         set(PARAM_FIELDS))

    def test_shadowed_from_environment(self):
        with mock.patch.dict(os.environ, {"GW_HOST": "10.0.0.9", "MQTT_PORT": "1884"}):
            cfg = cfgmod.load(self.tmp)
            store = ConfigStore(self.tmp, cfg)
            sh = store.get()["shadowed"]
        self.assertEqual(set(sh), {"gateway.host", "mqtt.port"})
        self.assertEqual(sh["gateway.host"]["env"], "GW_HOST")
        self.assertEqual(sh["gateway.host"]["value"], "10.0.0.9")
        self.assertEqual(sh["mqtt.port"]["env"], "MQTT_PORT")
        self.assertEqual(str(sh["mqtt.port"]["value"]), "1884")

    def test_shadowed_from_secrets_env_does_not_leak_uid(self):
        support.write_secrets(
            self.tmp, "GW_HOST=10.9.9.9\nBEMFA_UID=uid-should-not-leak\n")
        cfg = cfgmod.load(self.tmp)
        store = ConfigStore(self.tmp, cfg)
        payload = store.get()
        self.assertIn("gateway.host", payload["shadowed"])
        self.assertEqual(payload["shadowed"]["gateway.host"]["env"], "GW_HOST")
        self.assertEqual(payload["shadowed"]["gateway.host"]["value"], "10.9.9.9")
        self.assertNotIn("uid-should-not-leak", json.dumps(payload))

    def test_shadowed_is_fixed_at_first_get(self):
        with mock.patch.dict(os.environ, {"GW_HOST": "10.0.0.9"}):
            cfg = cfgmod.load(self.tmp)
            store = ConfigStore(self.tmp, cfg)
            first = store.get()["shadowed"]
            os.environ["GW_HOST"] = "10.9.9.99"
            second = store.get()["shadowed"]
        self.assertEqual(first["gateway.host"]["value"], "10.0.0.9")
        self.assertEqual(second, first)


class ParamsValidationTests(BaseCase):
    def setUp(self):
        super().setUp()
        self.g = self.store.get()
        self.raw = self.read_doc()

    def _errors_for(self, path, value):
        params = copy.deepcopy(self.g["params"])
        set_param(params, path, value)
        try:
            validate_params(params, self.raw)
        except ConfigStoreError as e:
            return e
        return None

    def test_valid_boundaries_are_accepted_and_saved(self):
        p = copy.deepcopy(self.g["params"])
        set_param(p, "gateway.host", "a" * 253)
        set_param(p, "gateway.poll_interval", 2)
        set_param(p, "tuya.poll_interval", 3600)
        set_param(p, "web.port", 1)
        set_param(p, "mqtt.host", "mosquitto")
        set_param(p, "mqtt.port", 65535)
        set_param(p, "mqtt.base_topic", "A_b.c-d")
        set_param(p, "mqtt.discovery_prefix", "home_assistant")
        set_param(p, "bemfa.server", "mqtt.bemfa.com")
        set_param(p, "bemfa.port", 1)
        res = self.store.save("params", self.g["rev"], p)
        self.assertTrue(res["ok"])
        got = support.flatten_params(self.store.get()["params"])
        self.assertEqual(got["gateway.host"], "a" * 253)
        self.assertEqual(got["gateway.poll_interval"], 2)
        self.assertEqual(got["tuya.poll_interval"], 3600)
        self.assertEqual(got["web.port"], 1)
        self.assertEqual(got["mqtt.port"], 65535)
        self.assertEqual(got["bemfa.port"], 1)

    def test_invalid_values_rejected_with_field(self):
        cases = [
            ("gateway.host", "http://192.168.1.100"),
            ("gateway.host", "192.168.1.100:1883"),
            ("gateway.host", "192.168.1.100/api"),
            ("gateway.host", ""),
            ("gateway.host", "bad host"),
            ("gateway.host", "a" * 254),
            ("gateway.poll_interval", 1),
            ("gateway.poll_interval", 3601),
            ("gateway.poll_interval", 0),
            ("gateway.poll_interval", "abc"),
            ("gateway.poll_interval", 2.5),
            ("gateway.poll_interval", True),
            ("tuya.poll_interval", 1),
            ("tuya.poll_interval", 3601),
            ("web.port", 0),
            ("web.port", 65536),
            ("mqtt.port", 0),
            ("mqtt.port", 65536),
            ("mqtt.base_topic", ""),
            ("mqtt.base_topic", "a b"),
            ("mqtt.base_topic", "a/b"),
            ("mqtt.base_topic", "a+b"),
            ("mqtt.base_topic", "#"),
            ("mqtt.discovery_prefix", ""),
            ("mqtt.discovery_prefix", "bad prefix"),
            ("bemfa.server", "http://x"),
            ("bemfa.server", "x:1"),
            ("bemfa.port", 0),
            ("bemfa.port", 65536),
        ]
        for path, value in cases:
            with self.subTest(path=path, value=value):
                err = self._errors_for(path, value)
                self.assertIsNotNone(err, f"{path}={value!r} 应被拒绝")
                self.assertEqual(err.status, 400)
                self.assertEqual(err.code, "validation")
                fields = {e["field"] for e in err.errors}
                self.assertIn(path, fields)
                self.assertTrue(all(e.get("msg") for e in err.errors))

    def test_unknown_whitelist_field_rejected(self):
        p = copy.deepcopy(self.g["params"])
        p["gateway"]["password"] = "nope"
        p["_secrets"] = {"GW_PASS": "nope"}
        with self.assertRaises(ConfigStoreError) as cm:
            self.store.save("params", self.g["rev"], p)
        e = cm.exception
        self.assertEqual(e.status, 400)
        fields = {x["field"] for x in e.errors}
        self.assertIn("gateway.password", fields)
        self.assertTrue(any(f.startswith("_secrets") for f in fields), fields)
        # 文件没被写
        self.assertEqual(self.store.get()["rev"], self.g["rev"])
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "config.yaml.bak")))

    def test_missing_fields_are_filled_from_current(self):
        p = {"gateway": {"host": "192.168.1.150"}}
        clean, warnings = validate_params(p, self.raw)
        flat = support.flatten_params(clean)
        self.assertEqual(flat["gateway.host"], "192.168.1.150")
        self.assertEqual(flat["gateway.poll_interval"], 8)
        self.assertEqual(flat["mqtt.port"], 1883)
        self.assertEqual(warnings, [])

    def test_numeric_string_is_normalized_to_int(self):
        p = copy.deepcopy(self.g["params"])
        set_param(p, "gateway.poll_interval", "12")
        clean, _ = validate_params(p, self.raw)
        self.assertEqual(clean["gateway"]["poll_interval"], 12)

    def test_warnings_for_ha_prefix_and_web_port(self):
        p = copy.deepcopy(self.g["params"])
        set_param(p, "mqtt.base_topic", "newbase")
        clean, warnings = validate_params(p, self.raw)
        self.assertTrue(any("base_topic" in w for w in warnings))
        p = copy.deepcopy(self.g["params"])
        set_param(p, "web.port", 8081)
        _clean, warnings = validate_params(p, self.raw)
        self.assertTrue(any("web.port" in w for w in warnings))
        # 只改 host 不应出现 warning
        p = copy.deepcopy(self.g["params"])
        set_param(p, "gateway.host", "192.168.1.101")
        _clean, warnings = validate_params(p, self.raw)
        self.assertEqual(warnings, [])

    def test_failed_save_does_not_write_or_backup(self):
        before = support.read_bytes(self.path)
        p = copy.deepcopy(self.g["params"])
        set_param(p, "gateway.host", "http://bad")
        set_param(p, "gateway.poll_interval", 1)
        with self.assertRaises(ConfigStoreError) as cm:
            self.store.save("params", self.g["rev"], p)
        self.assertEqual(cm.exception.status, 400)
        self.assertEqual(len(cm.exception.errors), 2)
        self.assertEqual(support.read_bytes(self.path), before)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "config.yaml.bak")))


class SaveTransactionTests(BaseCase):
    def setUp(self):
        super().setUp()
        self.g = self.store.get()
        self.old = support.read_bytes(self.path)

    def test_save_params_rev_backup_and_preservation(self):
        # 直接追加 extra_section（不走 safe_dump），保留原文件注释以验证「保存丢注释」
        with open(self.path, "a", encoding="utf-8") as fh:
            fh.write("\nextra_section:\n  keep: [1, 2]\n")
        doc = self.read_doc()
        self.g = self.store.get()
        old = support.read_bytes(self.path)
        old_rev = self.g["rev"]
        old_mode = stat.S_IMODE(os.stat(self.path).st_mode)
        # 原文件里有注释，保存后会被 safe_dump 丢
        self.assertIn(b"# ===", old)

        params = copy.deepcopy(self.g["params"])
        set_param(params, "gateway.host", "192.168.1.150")
        set_param(params, "gateway.poll_interval", 15)
        res = self.store.save("params", old_rev, params)

        self.assertEqual(set(res), {"ok", "rev", "saved_at", "backup",
                                    "restart_required", "warnings"})
        self.assertTrue(res["ok"])
        self.assertTrue(res["restart_required"])
        self.assertEqual(res["backup"], "config.yaml.bak")
        self.assertIsInstance(res["saved_at"], float)
        self.assertLess(abs(res["saved_at"] - time.time()), 5)
        self.assertNotEqual(res["rev"], old_rev)

        new = support.read_bytes(self.path)
        self.assertEqual(res["rev"], sha(new))
        self.assertEqual(self.store.get()["rev"], res["rev"])
        self.assertEqual(support.read_bytes(os.path.join(self.tmp, "config.yaml.bak")), old)
        self.assertNotIn(b"# ===", new)
        self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode), old_mode)
        self.assertEqual([n for n in os.listdir(self.tmp) if n.startswith(".config.yaml")], [])

        parsed = support.read_yaml(self.path)
        self.assertEqual(parsed["gateway"]["host"], "192.168.1.150")
        self.assertEqual(parsed["gateway"]["poll_interval"], 15)
        self.assertEqual(parsed["extra_section"], {"keep": [1, 2]})
        self.assertEqual(parsed["devices"], doc["devices"])
        self.assertEqual(parsed["bemfa"]["topics"], doc["bemfa"]["topics"])
        self.assertEqual(parsed["web"], doc["web"])

    def test_conflict_on_stale_rev(self):
        params = copy.deepcopy(self.g["params"])
        set_param(params, "gateway.poll_interval", 9)
        new_rev = self.store.save("params", self.g["rev"], params)["rev"]
        after = support.read_bytes(self.path)
        params2 = copy.deepcopy(self.g["params"])
        set_param(params2, "gateway.poll_interval", 10)
        with self.assertRaises(ConfigStoreError) as cm:
            self.store.save("params", self.g["rev"], params2)
        self.assertEqual(cm.exception.code, "conflict")
        self.assertEqual(cm.exception.status, 409)
        self.assertEqual(support.read_bytes(self.path), after)
        self.assertEqual(self.store.get()["rev"], new_rev)
        for bad_rev in (None, "", "0" * 64):
            with self.assertRaises(ConfigStoreError) as cm:
                self.store.save("params", bad_rev, params2)
            self.assertEqual(cm.exception.status, 409)

    def test_unknown_section_400(self):
        with self.assertRaises(ConfigStoreError) as cm:
            self.store.save("secrets", self.g["rev"], {})
        self.assertEqual(cm.exception.status, 400)
        self.assertEqual(cm.exception.errors[0]["field"], "section")
        self.assertEqual(support.read_bytes(self.path), self.old)

    def test_concurrent_same_rev_one_wins_one_conflict(self):
        barrier = threading.Barrier(2)

        def worker(host):
            p = copy.deepcopy(self.g["params"])
            set_param(p, "gateway.host", host)
            barrier.wait(timeout=5)
            try:
                return ("ok", self.store.save("params", self.g["rev"], p))
            except ConfigStoreError as e:
                return ("err", e.code, e.status)

        with ThreadPoolExecutor(max_workers=2) as ex:
            results = list(ex.map(worker, ["192.168.1.151", "192.168.1.152"]))
        kinds = sorted(r[0] for r in results)
        self.assertEqual(kinds, ["err", "ok"])
        err = [r for r in results if r[0] == "err"][0]
        self.assertEqual(err[1], "conflict")
        self.assertEqual(err[2], 409)
        ok = [r for r in results if r[0] == "ok"][0][1]
        self.assertEqual(self.store.get()["rev"], ok["rev"])
        self.assertEqual(support.read_bytes(os.path.join(self.tmp, "config.yaml.bak")), self.old)
        self.assertIn(self.store.get()["params"]["gateway"]["host"],
                      ("192.168.1.151", "192.168.1.152"))

    def test_io_error_on_atomic_replace_keeps_old_file(self):
        p = copy.deepcopy(self.g["params"])
        set_param(p, "gateway.poll_interval", 11)
        with mock.patch("zsh_bridge.config_store.os.replace",
                        side_effect=OSError(errno.EIO, "simulated disk error")):
            with self.assertRaises(ConfigStoreError) as cm:
                self.store.save("params", self.g["rev"], p)
        self.assertEqual(cm.exception.status, 500)
        self.assertEqual(cm.exception.code, "io_error")
        self.assertEqual(support.read_bytes(self.path), self.old)
        self.assertEqual([n for n in os.listdir(self.tmp) if n.startswith(".config.yaml")], [])

    def test_save_does_not_mutate_runtime_cfg(self):
        cfg = cfgmod.load(self.tmp)
        store = ConfigStore(self.tmp, cfg)
        snap = copy.deepcopy(cfg)
        g = store.get()
        p = copy.deepcopy(g["params"])
        set_param(p, "gateway.host", "192.168.1.151")
        store.save("params", g["rev"], p)
        self.assertEqual(cfg, snap)
        g2 = store.get()
        devs = copy.deepcopy(g2["devices"])
        devs.append({"aid": "newlight9", "name": "新灯9", "type": "light",
                     "cid": "a4c138f2b9c0009", "dp": "25", "state_dp": "25"})
        store.save("devices", g2["rev"], devs)
        self.assertEqual(cfg, snap)
        self.assertEqual(len(cfg["devices"]), 8)
        self.assertEqual(len(store.get()["devices"]), 9)

    def test_save_does_not_touch_secrets_env(self):
        support.write_secrets(self.tmp, "BEMFA_UID=keep-me\nGW_PASS=pw\n")
        before = support.read_bytes(os.path.join(self.tmp, "secrets.env"))
        g = self.store.get()
        p = copy.deepcopy(g["params"])
        set_param(p, "gateway.poll_interval", 21)
        self.store.save("params", g["rev"], p)
        self.assertEqual(
            support.read_bytes(os.path.join(self.tmp, "secrets.env")), before)


class ReadonlyTests(BaseCase):
    def setUp(self):
        super().setUp()
        self.g = self.store.get()
        self.old = support.read_bytes(self.path)

    def test_chmod_444_is_readonly(self):
        os.chmod(self.path, 0o444)
        self.addCleanup(os.chmod, self.path, 0o644)
        if os.access(self.path, os.W_OK):
            self.skipTest("当前进程（可能是 root）仍可写 chmod 444 文件")
        self.assertFalse(self.store.get()["writable"])
        p = copy.deepcopy(self.g["params"])
        set_param(p, "gateway.poll_interval", 9)
        with self.assertRaises(ConfigStoreError) as cm:
            self.store.save("params", self.g["rev"], p)
        self.assertEqual(cm.exception.status, 500)
        self.assertEqual(cm.exception.code, "readonly")
        self.assertEqual(cm.exception.msg, READONLY_MSG)
        self.assertIn("docker-compose.yml", cm.exception.msg)
        self.assertEqual(support.read_bytes(self.path), self.old)

    def test_readonly_directory_is_readonly(self):
        os.chmod(self.tmp, 0o555)
        self.addCleanup(os.chmod, self.tmp, 0o755)
        if os.access(self.tmp, os.W_OK):
            self.skipTest("当前进程（可能是 root）仍可写 chmod 555 目录")
        self.assertFalse(self.store.get()["writable"])
        with self.assertRaises(ConfigStoreError) as cm:
            self.store.save("params", self.g["rev"], copy.deepcopy(self.g["params"]))
        self.assertEqual(cm.exception.code, "readonly")
        self.assertEqual(cm.exception.status, 500)

    def test_can_save_again_after_chmod_restored(self):
        os.chmod(self.path, 0o444)
        self.addCleanup(os.chmod, self.path, 0o644)
        if os.access(self.path, os.W_OK):
            self.skipTest("当前进程（可能是 root）仍可写 chmod 444 文件")
        os.chmod(self.path, 0o644)
        self.assertTrue(self.store.get()["writable"])
        p = copy.deepcopy(self.g["params"])
        set_param(p, "gateway.poll_interval", 9)
        self.assertTrue(self.store.save("params", self.g["rev"], p)["ok"])


class DevicesValidationTests(BaseCase):
    def setUp(self):
        super().setUp()
        self.raw = self.read_doc()
        self.devices = copy.deepcopy(self.raw["devices"])
        self.ac_idx = next(i for i, d in enumerate(self.devices) if d["aid"] == "ac1")
        self.light_idx = next(i for i, d in enumerate(self.devices) if d["aid"] == "light1")

    def errors(self, devices=None):
        try:
            validate_devices(self.devices if devices is None else devices, self.raw)
        except ConfigStoreError as e:
            self.assertEqual(e.status, 400)
            self.assertEqual(e.code, "validation")
            return e.errors
        return []

    def test_accepts_unchanged_example_devices(self):
        out, warnings = validate_devices(self.devices, self.raw)
        self.assertEqual(len(out), 8)
        self.assertEqual(warnings, [])
        self.assertTrue(all("aid" in d and "type" in d for d in out))

    def test_aid_format_and_uniqueness(self):
        for bad in ("", "bad aid", "-bad", "x" * 49, "带中文", "a b"):
            with self.subTest(bad=bad):
                d = copy.deepcopy(self.devices)
                d[self.ac_idx]["aid"] = bad
                fields = {e["field"] for e in self.errors(d)}
                self.assertIn(f"devices[{self.ac_idx}].aid", fields)
        free_idx = next(i for i, x in enumerate(self.devices) if x["aid"] == "ac5")
        d = copy.deepcopy(self.devices)
        d[free_idx]["aid"] = "x" * 48
        self.assertEqual(self.errors(d), [])
        d = copy.deepcopy(self.devices)
        d[1]["aid"] = d[0]["aid"]
        errs = self.errors(d)
        self.assertTrue(any(e["field"] == "devices[1].aid" and "重复" in e["msg"] for e in errs))

    def test_name_required_and_type_whitelist(self):
        d = copy.deepcopy(self.devices)
        d[self.ac_idx]["name"] = "   "
        self.assertIn(f"devices[{self.ac_idx}].name",
                      {e["field"] for e in self.errors(d)})
        for bad in ("switch", "socket", "fan", "AC"):
            with self.subTest(bad=bad):
                d = copy.deepcopy(self.devices)
                d[self.ac_idx]["type"] = bad
                self.assertIn(f"devices[{self.ac_idx}].type",
                              {e["field"] for e in self.errors(d)})
        for ok_type in ("ac", "thermostat", "freshair", "light", "curtain"):
            d = copy.deepcopy(self.devices)
            d[self.ac_idx]["type"] = ok_type
            self.assertEqual(self.errors(d), [])

    def test_knx_map_required(self):
        d = copy.deepcopy(self.devices)
        d[self.ac_idx]["knx"] = {}
        self.assertIn(f"devices[{self.ac_idx}].knx",
                      {e["field"] for e in self.errors(d)})

    def test_knx_addr_and_type(self):
        d = copy.deepcopy(self.devices)
        d[self.ac_idx]["knx"]["1"]["addr"] = "12/1"
        self.assertIn(f"devices[{self.ac_idx}].knx.1.addr",
                      {e["field"] for e in self.errors(d)})
        d = copy.deepcopy(self.devices)
        d[self.ac_idx]["knx"]["1"]["type"] = 3
        self.assertIn(f"devices[{self.ac_idx}].knx.1.type",
                      {e["field"] for e in self.errors(d)})

    def test_state_dp_and_temp_dp_must_be_in_knx_map(self):
        d = copy.deepcopy(self.devices)
        d[self.ac_idx]["state_dp"] = "99"
        self.assertIn(f"devices[{self.ac_idx}].state_dp",
                      {e["field"] for e in self.errors(d)})
        d = copy.deepcopy(self.devices)
        d[self.ac_idx]["temp_dp"] = "99"
        self.assertIn(f"devices[{self.ac_idx}].temp_dp",
                      {e["field"] for e in self.errors(d)})

    def test_temp_range(self):
        for mn, mx in ((32, 16), (0, 0), (-1, 20), (16, 51), (0, 50)):
            with self.subTest(mn=mn, mx=mx):
                d = copy.deepcopy(self.devices)
                d[self.ac_idx]["temp_min"] = mn
                d[self.ac_idx]["temp_max"] = mx
                errs = self.errors(d)
                bad = (mn, mx) not in ((0, 50),)
                self.assertEqual(bool(errs), bad, f"{mn},{mx}: {errs}")
                if bad:
                    self.assertIn(f"devices[{self.ac_idx}].temp_min",
                                  {e["field"] for e in errs})

    def test_zigbee_fields(self):
        d = copy.deepcopy(self.devices)
        d[self.light_idx]["cid"] = ""
        self.assertIn(f"devices[{self.light_idx}].cid",
                      {e["field"] for e in self.errors(d)})
        d = copy.deepcopy(self.devices)
        d[self.light_idx]["cid"] = "has space"
        self.assertIn(f"devices[{self.light_idx}].cid",
                      {e["field"] for e in self.errors(d)})
        d = copy.deepcopy(self.devices)
        d[self.light_idx]["dp"] = "abc"
        self.assertIn(f"devices[{self.light_idx}].dp",
                      {e["field"] for e in self.errors(d)})
        d = copy.deepcopy(self.devices)
        d[self.light_idx]["state_dp"] = "x2"
        self.assertIn(f"devices[{self.light_idx}].state_dp",
                      {e["field"] for e in self.errors(d)})
        d = copy.deepcopy(self.devices)
        d[self.light_idx]["dp"] = "27"
        del d[self.light_idx]["state_dp"]
        out, _ = validate_devices(d, self.raw)
        got = next(x for x in out if x["aid"] == "light1")
        self.assertEqual(got["state_dp"], "27")
        self.assertEqual(got["dp"], "27")

    def test_duplicate_dp_in_knx_map(self):
        d = copy.deepcopy(self.devices)
        # JSON 表达不出重复 key；直接传入 Python dict 的两种 key 形态（"1" 与 1）。
        d[self.ac_idx]["knx"] = {
            "1": {"addr": "12/1/0", "type": 0},
            1: {"addr": "12/1/1", "type": 0},
        }
        errs = self.errors(d)
        self.assertTrue(any("DP 重复" in e["msg"] for e in errs), errs)

    def test_multiple_field_errors_are_aggregated(self):
        d = copy.deepcopy(self.devices)
        d[self.ac_idx]["aid"] = "bad aid"
        d[self.ac_idx]["name"] = ""
        d[self.ac_idx]["type"] = "switch"
        fields = {e["field"] for e in self.errors(d)}
        self.assertTrue({
            f"devices[{self.ac_idx}].aid",
            f"devices[{self.ac_idx}].name",
            f"devices[{self.ac_idx}].type",
        } <= fields)

    def test_cross_table_removing_or_renaming_referenced_device_blocked(self):
        d = [x for x in copy.deepcopy(self.devices)
             if x["aid"] != "light1"]
        errs = self.errors(d)
        self.assertTrue(any("LIGHT002" in e["msg"] for e in errs), errs)
        d = copy.deepcopy(self.devices)
        d[self.light_idx]["aid"] = "lamp_x"
        errs = self.errors(d)
        self.assertTrue(any("LIGHT002" in e["msg"] and "旧 aid" in e["msg"]
                            for e in errs), errs)

    def test_duplicate_cid_is_warning_not_error(self):
        d = copy.deepcopy(self.devices)
        d.append({"aid": "light2", "name": "灯2", "type": "light",
                  "cid": d[self.light_idx]["cid"], "dp": "24", "state_dp": "24"})
        out, warnings = validate_devices(d, self.raw)
        self.assertEqual(len(out), 9)
        self.assertTrue(any("同一 cid" in w for w in warnings), warnings)

    def test_save_devices_roundtrip_and_rename_warning(self):
        g = self.store.get()
        devs = copy.deepcopy(g["devices"])
        devs.append({"aid": "newlight1", "name": "新灯", "type": "light",
                     "cid": "a4c138f2b9c0001", "dp": "25", "state_dp": "25"})
        res = self.store.save("devices", g["rev"], devs)
        self.assertTrue(res["ok"])
        self.assertEqual(len(self.store.get()["devices"]), 9)
        g2 = self.store.get()
        devs2 = copy.deepcopy(g2["devices"])
        for d in devs2:
            if d["aid"] == "newlight1":
                d["aid"] = "newlight2"
        res2 = self.store.save("devices", g2["rev"], devs2)
        self.assertTrue(res2["ok"])
        self.assertTrue(any("修改 aid 会改变 HA 实体 topic" in w
                            for w in res2["warnings"]), res2["warnings"])
        self.assertTrue(any(d["aid"] == "newlight2"
                            for d in self.store.get()["devices"]))
        # 其它 section 保留
        self.assertEqual(len(self.store.get()["topics"]), 2)

    def test_bad_devices_save_returns_400_and_keeps_file(self):
        g = self.store.get()
        before = support.read_bytes(self.path)
        devs = copy.deepcopy(g["devices"])
        devs[self.ac_idx]["aid"] = "bad aid"
        devs[self.ac_idx]["name"] = ""
        devs[self.ac_idx]["type"] = "switch"
        with self.assertRaises(ConfigStoreError) as cm:
            self.store.save("devices", g["rev"], devs)
        self.assertEqual(cm.exception.status, 400)
        self.assertTrue({f"devices[{self.ac_idx}].aid",
                         f"devices[{self.ac_idx}].name",
                         f"devices[{self.ac_idx}].type"}
                        <= {e["field"] for e in cm.exception.errors})
        self.assertEqual(support.read_bytes(self.path), before)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "config.yaml.bak")))

    def test_devices_must_be_list(self):
        with self.assertRaises(ConfigStoreError) as cm:
            validate_devices({"aid": "x"}, self.raw)
        self.assertEqual(cm.exception.errors[0]["field"], "devices")


RENAME_MSG = "aid {old} → {new}：修改 aid 会改变 HA 实体 topic。"


class AidRenameWarningRegressionTests(BaseCase):
    """回归：P2「改 aid」warning 误报（原按下标比较）→ 改成 aid 集合差后。"""

    def setUp(self):
        super().setUp()
        self.raw = self.read_doc()
        self.devices = copy.deepcopy(self.raw["devices"])

    @staticmethod
    def _rename(devs, old, new):
        for d in devs:
            if d["aid"] == old:
                d["aid"] = new
                return
        raise AssertionError(f"no device aid={old}")

    def _warnings(self, devs):
        _out, warnings = validate_devices(devs, self.raw)
        return warnings

    def test_delete_device_does_not_warn_rename(self):
        devs = [d for d in copy.deepcopy(self.devices) if d["aid"] != "ac5"]
        self.assertEqual(self._warnings(devs), [])

    def test_reorder_does_not_warn_rename(self):
        self.assertEqual(self._warnings(list(reversed(copy.deepcopy(self.devices)))), [])
        devs = copy.deepcopy(self.devices)
        devs.insert(0, devs.pop(5))   # 中间设备挪到最前，后面所有下标都变
        self.assertEqual(self._warnings(devs), [])

    def test_real_rename_still_warns_exact_message(self):
        devs = copy.deepcopy(self.devices)
        self._rename(devs, "ac2", "ac2x")
        self.assertEqual(self._warnings(devs),
                         [RENAME_MSG.format(old="ac2", new="ac2x")])

    def test_reorder_plus_rename_warns_only_real_pair(self):
        devs = list(reversed(copy.deepcopy(self.devices)))
        self._rename(devs, "ac2", "ac2x")
        self.assertEqual(self._warnings(devs),
                         [RENAME_MSG.format(old="ac2", new="ac2x")])

    def test_two_renames_in_place_pair_correctly(self):
        devs = copy.deepcopy(self.devices)
        self._rename(devs, "ac2", "ac2x")
        self._rename(devs, "xinfeng", "xin2")
        self.assertEqual(self._warnings(devs), [
            RENAME_MSG.format(old="ac2", new="ac2x"),
            RENAME_MSG.format(old="xinfeng", new="xin2"),
        ])

    def test_add_device_does_not_warn_rename(self):
        new = {"aid": "newlight1", "name": "新灯", "type": "light",
               "cid": "a4c138f2b9c0001", "dp": "25", "state_dp": "25"}
        devs = copy.deepcopy(self.devices)
        devs.append(copy.deepcopy(new))
        self.assertEqual(self._warnings(devs), [])
        devs2 = copy.deepcopy(self.devices)
        devs2.insert(0, copy.deepcopy(new))   # 插到最前，下标全变
        self.assertEqual(self._warnings(devs2), [])

    def test_rename_with_delete_deleted_after_renamed(self):
        devs = [d for d in copy.deepcopy(self.devices) if d["aid"] != "ac5"]
        self._rename(devs, "ac2", "ac2x")
        self.assertEqual(self._warnings(devs),
                         [RENAME_MSG.format(old="ac2", new="ac2x")])

    def test_rename_with_delete_does_not_pair_unrelated_deleted_aid(self):
        # 删除的 ac5 在旧顺序里排在改名的 xinfeng 之前。
        # 不是真改名的 ac5 不能被配成「ac5 → xin2」；只应提示 xinfeng → xin2。
        devs = [d for d in copy.deepcopy(self.devices) if d["aid"] != "ac5"]
        self._rename(devs, "xinfeng", "xin2")
        self.assertEqual(self._warnings(devs),
                         [RENAME_MSG.format(old="xinfeng", new="xin2")])


class TopicsValidationTests(BaseCase):
    def setUp(self):
        super().setUp()
        self.raw = self.read_doc()
        self.topics = copy.deepcopy(self.raw["bemfa"]["topics"])

    def errors(self, topics):
        try:
            validate_topics(topics, self.raw)
        except ConfigStoreError as e:
            self.assertEqual(e.status, 400)
            self.assertEqual(e.code, "validation")
            return e.errors
        return []

    def test_valid_topics_unchanged(self):
        out, warnings = validate_topics(self.topics, self.raw)
        self.assertEqual(len(out), 2)
        self.assertEqual(warnings, [])

    def test_topic_format_and_uniqueness(self):
        for bad in ("", "has space", "a/b", "a+b", "a#b"):
            with self.subTest(bad=bad):
                t = copy.deepcopy(self.topics)
                t[0]["topic"] = bad
                fields = {e["field"] for e in self.errors(t)}
                self.assertIn("topics[0].topic", fields)
        t = copy.deepcopy(self.topics)
        t[1]["topic"] = t[0]["topic"]
        fields = {e["field"] for e in self.errors(t)}
        self.assertIn("topics[1].topic", fields)

    def test_device_must_exist(self):
        t = copy.deepcopy(self.topics)
        t[0]["device"] = "no_such_aid"
        errs = self.errors(t)
        self.assertEqual(errs[0]["field"], "topics[0].device")
        self.assertIn("绑定的设备不存在", errs[0]["msg"])

    def test_kind_whitelist(self):
        for k in ("ac", "light", "switch", "socket", "curtain", "scene"):
            t = copy.deepcopy(self.topics)
            t[0]["kind"] = k
            self.assertEqual(self.errors(t), [], k)
        t = copy.deepcopy(self.topics)
        t[0]["kind"] = "fan"
        self.assertIn("topics[0].kind", {e["field"] for e in self.errors(t)})

    def test_dp_optional_and_numeric(self):
        t = copy.deepcopy(self.topics)
        t[0]["dp"] = "abc"
        self.assertIn("topics[0].dp", {e["field"] for e in self.errors(t)})
        t = copy.deepcopy(self.topics)
        t[0]["dp"] = ""
        out, _ = validate_topics(t, self.raw)
        self.assertNotIn("dp", out[0])
        t = copy.deepcopy(self.topics)
        del t[0]["dp"]
        out, _ = validate_topics(t, self.raw)
        self.assertNotIn("dp", out[0])

    def test_suffix_mismatch_is_warning_only(self):
        t = copy.deepcopy(self.topics)
        t[0]["kind"] = "light"  # AC005 后缀 005 应为 ac
        out, warnings = validate_topics(t, self.raw)
        self.assertEqual(len(out), 2)
        self.assertTrue(any("后缀 005" in w and "仍可保存" in w for w in warnings), warnings)
        # 一致时不 warning
        t = copy.deepcopy(self.topics)
        t[0]["kind"] = "ac"
        self.assertEqual(validate_topics(t, self.raw)[1], [])
        # 无后缀约定的主题不 warning
        t = copy.deepcopy(self.topics)
        t[0]["topic"] = "MYBUTTON"
        self.assertEqual(validate_topics(t, self.raw)[1], [])

    def test_all_suffix_mapping(self):
        for suffix, kind, cn in (("001", "socket", "插座"), ("002", "light", "灯"),
                                 ("005", "ac", "空调"), ("006", "switch", "开关"),
                                 ("009", "curtain", "窗帘")):
            with self.subTest(suffix=suffix):
                t = [{"topic": "T" + suffix, "device": "light1",
                      "kind": "light" if kind != "light" else "ac"}]
                _out, warnings = validate_topics(t, self.raw)
                self.assertTrue(any("后缀 " + suffix in w and cn in w
                                    for w in warnings), warnings)

    def test_multiple_topic_errors_aggregated(self):
        t = copy.deepcopy(self.topics)
        t[0]["topic"] = ""
        t[0]["device"] = "nope"
        t[0]["kind"] = "fan"
        t[0]["dp"] = "abc"
        fields = {e["field"] for e in self.errors(t)}
        self.assertTrue({"topics[0].topic", "topics[0].device",
                         "topics[0].kind", "topics[0].dp"} <= fields)

    def test_save_topics_suffix_warning_and_roundtrip(self):
        g = self.store.get()
        topics = copy.deepcopy(g["topics"])
        topics[0]["kind"] = "light"
        topics[0]["dp"] = ""
        res = self.store.save("topics", g["rev"], topics)
        self.assertTrue(res["ok"])
        self.assertTrue(any("后缀 005" in w for w in res["warnings"]))
        got = self.store.get()
        self.assertEqual(got["topics"][0]["kind"], "light")
        self.assertNotIn("dp", got["topics"][0])
        self.assertEqual(len(got["topics"]), 2)
        self.assertEqual(len(got["devices"]), 8)

    def test_save_topics_bad_returns_400(self):
        g = self.store.get()
        before = support.read_bytes(self.path)
        topics = copy.deepcopy(g["topics"])
        topics[0]["device"] = "nope"
        topics[1]["topic"] = "bad topic"
        with self.assertRaises(ConfigStoreError) as cm:
            self.store.save("topics", g["rev"], topics)
        self.assertEqual(cm.exception.status, 400)
        fields = {e["field"] for e in cm.exception.errors}
        self.assertTrue({"topics[0].device", "topics[1].topic"} <= fields)
        self.assertEqual(support.read_bytes(self.path), before)


if __name__ == "__main__":
    unittest.main()
