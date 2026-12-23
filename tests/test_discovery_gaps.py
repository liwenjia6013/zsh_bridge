"""独立补测：扫描网关设备 / 批量添加 light 的 59 条验收缺口。"""
from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import logging
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.zsh_bridge import discovery
from custom_components.zsh_bridge import validators as v
from custom_components.zsh_bridge.const import DOMAIN
from tests.test_discovery_flow import (
    AC_DPS,
    BASE_DEVICES,
    DATA,
    ONLINE_NODES,
    REAL_DPS,
    RELAY_DPS,
    SFDD_CID,
    _devices_with_sfdd,
    _make_entry,
    _options_init,
    _scan_to_result,
    _small_scan_setup,
    _setup,
)

ROOT = Path(__file__).resolve().parents[1]
COMP = ROOT / "custom_components" / "zsh_bridge"


@pytest.fixture
def fakes(monkeypatch):
    from tests.fakes import FakeGateway, FakeTuya

    FakeGateway.instances.clear()
    FakeTuya.instances.clear()
    FakeGateway.login_behavior = "ok"
    FakeTuya.default_dps_by_cid = {"a4c1380000000000": {"25": True}}
    monkeypatch.setattr("custom_components.zsh_bridge.Gateway", FakeGateway)
    monkeypatch.setattr("custom_components.zsh_bridge.TuyaLocal", FakeTuya)
    monkeypatch.setattr("custom_components.zsh_bridge.config_flow.Gateway", FakeGateway)
    yield FakeGateway, FakeTuya
    FakeTuya.default_dps_by_cid = {"a4c1380000000000": {"25": True}}


def _fields(schema):
    return {getattr(k, "schema", str(k)): k for k in schema.schema}


def _selector(schema, name):
    for k, val in schema.schema.items():
        if getattr(k, "schema", None) == name:
            return k, val
    raise KeyError(name)


def _flat(d, pre=""):
    out = {}
    for k, val in d.items():
        if isinstance(val, dict):
            out.update(_flat(val, pre + k + "."))
        else:
            out[pre + k] = val
    return out


def test_discovery_contract_static():
    src = (COMP / "discovery.py").read_text()
    for needle in ("query_knx", "control_knx", "set_dp", "paho", "bemfa"):
        assert needle not in src
    assert "load_modules_detailed" in src
    assert "normalize_device" in (COMP / "config_flow.py").read_text()
    manifest = json.loads((COMP / "manifest.json").read_text())
    assert manifest["requirements"] == ["tinytuya==1.22.0"]
    doc = (ROOT / "docs" / "design-discovery.md").read_text()
    assert len(re.findall(r"^- \[ \] \*\*S-", doc, re.M)) == 59
    # 新翻译/代码无自定义 CSS / 设计令牌
    for p in (COMP / "discovery.py", COMP / "translations" / "zh-Hans.json",
              COMP / "translations" / "en.json"):
        text = p.read_text()
        assert "<style" not in text and "--c-" not in text


def test_scan_translation_contract():
    zh = json.loads((COMP / "translations" / "zh-Hans.json").read_text())
    en = json.loads((COMP / "translations" / "en.json").read_text())
    strings = json.loads((COMP / "strings.json").read_text())
    assert strings == en
    assert set(_flat(zh)) == set(_flat(en))

    zsteps = zh["options"]["step"]
    assert zh["options"]["step"]["init"]["menu_options"]["scan"] == "扫描网关设备"
    assert en["options"]["step"]["init"]["menu_options"]["scan"]
    assert zsteps["scan_result"]["title"] == "扫描完成：发现可添加的通道"
    assert zsteps["scan_select"]["title"] == "选择要添加的灯"
    assert zsteps["scan_empty"]["title"] == "扫描完成：没有发现可添加的候选"
    assert zsteps["scan_all_added"]["title"] == "扫描完成：没有可添加的候选"
    assert zsteps["scan_error"]["title"] == "扫描失败"
    assert zsteps["scan_busy"]["title"] == "已有扫描在进行中"
    assert zsteps["scan_no_tuya"]["title"] == "未配置 Zigbee 网关"
    for title in ("scan_result", "scan_select", "scan_empty", "scan_all_added",
                  "scan_error", "scan_busy", "scan_no_tuya"):
        assert zsteps[title]["title"] and en["options"]["step"][title]["title"]

    assert "正在扫描网关的 Zigbee 子设备" in zh["options"]["progress"]["scanning"]
    assert "loadModules" in zh["options"]["progress"]["scanning"]
    assert "最多约 60 秒" in zh["options"]["progress"]["scanning"]
    assert "同一节点多通道 → 同一 cid 多个 aid，属正常。" in zsteps["scan_select"]["description"]
    assert "已添加（不可重复添加，{added} 条）" in zsteps["scan_select"]["description"]
    assert set(zsteps["scan_select"]["data"]) == {"channels", "select_all"}
    assert zsteps["scan_select"]["data"]["channels"] == "要添加的候选（灯通道 + 开合帘电机，可多选）"
    assert "全选：添加全部未添加的灯通道与开合帘电机" in zsteps["scan_select"]["data"]["select_all"]
    assert "灯通道" in zsteps["scan_empty"]["description"] and "开合帘电机" in zsteps["scan_empty"]["description"]
    assert "全部已添加" in zsteps["scan_all_added"]["description"]
    assert "至少一个扫描源读取失败" in zsteps["scan_error"]["description"]
    assert "GW_DEV" in zsteps["scan_no_tuya"]["description"]
    assert "localKey" in zsteps["scan_no_tuya"]["description"]
    assert "已有扫描在进行中" in zsteps["scan_busy"]["title"]
    assert zh["options"]["error"]["no_selection"] == "请至少选择一个通道，或勾选「全选」。"
    assert zh["options"]["error"]["invalid_selection"]
    assert zh["options"]["error"]["stale_selection"]
    assert set(zh["options"]["step"]["init"]["menu_options"]) == {
        "params", "devices", "scan", "monitor", "yaml", "close"}

    def ph(text):
        return set(re.findall(r"\{(\w+)\}", text))

    for key in ("scan_result", "scan_select", "scan_empty", "scan_all_added",
                "scan_error", "scan_no_tuya"):
        assert ph(zsteps[key]["description"]) == ph(en["options"]["step"][key]["description"])
        assert ph(zsteps[key]["description"]) == ph(strings["options"]["step"][key]["description"])


async def test_scan_translations_load_runtime(hass):
    from homeassistant.helpers import translation

    tr = await translation.async_get_translations(hass, "zh-Hans", "options", {"zsh_bridge"})
    blob = " ".join(str(v) for v in tr.values())
    assert "扫描网关设备" in blob
    assert "正在扫描网关的 Zigbee 子设备" in blob


async def test_scan_menu_navigation_rescan_and_init(hass, fakes):
    entry = await _small_scan_setup(hass, fakes)
    fid, result = await _scan_to_result(hass, entry)
    assert result["step_id"] == "scan_result"

    # scan_result → init menu
    r = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "init"}
    )
    assert r["type"] is FlowResultType.MENU and r["step_id"] == "init"
    assert list(r["menu_options"]) == ["params", "devices", "scan", "monitor", "yaml", "close"]

    # init → scan → again scan_result
    r = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "scan"}
    )
    assert r["type"] is FlowResultType.SHOW_PROGRESS
    await hass.async_block_till_done()
    r = await hass.config_entries.options.async_configure(fid)
    assert r["step_id"] == "scan_result"

    # scan_result → scan = 重新扫描（旧 outcome 清掉、新一次 progress）
    r = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "scan"}
    )
    assert r["type"] is FlowResultType.SHOW_PROGRESS
    assert r["step_id"] == "scan"
    await hass.async_block_till_done()
    r = await hass.config_entries.options.async_configure(fid)
    assert r["step_id"] == "scan_result"
    assert r["description_placeholders"]["addable"] == "1"

    # scan_empty → init / scan
    from tests.fakes import FakeTuya

    FakeTuya.default_dps_by_cid = {}
    entry2 = _make_entry("disc_nav_empty", [d for d in BASE_DEVICES if "knx" in d])
    await _setup(hass, entry2)
    FakeTuya.instances[-1].online_nodes = []
    fid2, r = await _scan_to_result(hass, entry2)
    assert r["step_id"] == "scan_empty"
    assert set(r["menu_options"]) == {"scan", "init"}
    r = await hass.config_entries.options.async_configure(fid2, {"next_step_id": "init"})
    assert r["step_id"] == "init"
    r = await hass.config_entries.options.async_configure(fid2, {"next_step_id": "scan"})
    assert r["type"] is FlowResultType.SHOW_PROGRESS
    await hass.async_block_till_done()
    r = await hass.config_entries.options.async_configure(fid2)
    assert r["step_id"] == "scan_empty"


async def test_scan_select_options_sorted_and_select_all_default(hass, fakes):
    _FG, FakeTuya = fakes
    FakeTuya.default_dps_by_cid = REAL_DPS
    entry = _make_entry("disc_sorted", _devices_with_sfdd())
    await _setup(hass, entry)
    FakeTuya.instances[-1].online_nodes = ONLINE_NODES
    fid, result = await _scan_to_result(hass, entry)
    assert result["step_id"] == "scan_result"
    result = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "scan_select"}
    )
    keys = _fields(result["data_schema"])
    assert set(keys) == {"channels", "select_all"}
    _, sel = _selector(result["data_schema"], "channels")
    opts = sel.config["options"]
    expected = sorted(
        (cid, dp) for cid, dps in REAL_DPS.items() for dp in dps
        if dp in ("24", "25", "26", "27") and not (cid == SFDD_CID and dp == "25")
    )
    expected.sort(key=lambda t: (t[0], int(t[1])))
    assert [o["value"] for o in opts] == [f"{c}:{d}" for c, d in expected]
    assert [o["label"] for o in opts] == [f"{c} · dp{d}" for c, d in expected]
    assert len(opts) == 25
    assert opts[0] == {"value": "169fd3c47d:24", "label": "169fd3c47d · dp24"}
    assert len({o["value"] for o in opts}) == 25
    # select_all 默认 False
    key, _ = _selector(result["data_schema"], "select_all")
    d = getattr(key, "default", None)
    assert (d() if callable(d) else d) is False


async def test_real_data_scan_outcome_details(hass, fakes):
    from tests.fakes import FakeTuya

    FakeTuya.default_dps_by_cid = REAL_DPS
    tuya = FakeTuya("gwdev", "192.168.1.2", "key")
    tuya.online_nodes = ONLINE_NODES
    outcome = await discovery.async_scan(hass, tuya, _devices_with_sfdd())

    assert outcome.subdev_ok is True and outcome.subdev_attempts == 1
    assert len(outcome.online_cids) == 15
    assert outcome.online_cids == sorted(outcome.online_cids)
    assert outcome.configured_cids == [SFDD_CID]
    assert len(outcome.cids) == 16
    assert outcome.cids == sorted(set(outcome.online_cids) | {SFDD_CID})
    assert len(outcome.channels) == 26
    assert outcome.channels == sorted(outcome.channels,
                                      key=lambda c: (c["cid"], int(c["dp"])))
    assert len(outcome.addable) == 25
    assert outcome.added == [{"kind": "light", "cid": SFDD_CID, "dp": "25",
                              "type_label": None,
                              "aid": "sfdd_deng", "name": "sfdd灯"}]
    assert sorted(outcome.failed) == ["bad-1", "bad-2", "bad-3", "bad-4"]
    assert set(outcome.failed.values()) == {"dps 读取失败"}
    assert outcome.ignored == sorted(AC_DPS)
    assert outcome.timed_out is False
    # 7 个面板里 d7b 必须 24/25/26 各一条
    assert [c["dp"] for c in outcome.channels if c["cid"] == "d7b4487a75"] == [
        "24", "25", "26"]
    assert len([c for c in outcome.channels if c["cid"] == "5548ec323b"]) == 4
    # scan_status 的 deadline = started + 60；缺的 4 个 cid 补读一次
    assert len(tuya.scan_status_calls) == 2
    assert tuya.scan_status_calls[0]["deadline"] == outcome.started_at + 60.0
    assert tuya.scan_status_calls[1]["cids"] == ["bad-1", "bad-2", "bad-3", "bad-4"]


async def test_channel_detection_by_keys_only_and_sorted(hass, fakes):
    from tests.fakes import FakeTuya

    FakeTuya.default_dps_by_cid = {}
    tuya = FakeTuya("gwdev", "192.168.1.2", "key")
    tuya.online_nodes = [{"cid": "b-node"}, {"cid": "a-node"}, {"cid": "c-ac"}]
    tuya.dps_by_cid = {
        "b-node": {"26": "false", "24": None, "1": True, "101": "x"},
        "a-node": {"27": 0, "25": 0, "4": True},
        "c-ac": {"1": True, "2": 24},
    }
    outcome = await discovery.async_scan(hass, tuya, [])
    assert [(c["cid"], c["dp"]) for c in outcome.channels] == [
        ("a-node", "25"), ("a-node", "27"),
        ("b-node", "24"), ("b-node", "26"),
    ]
    assert outcome.ignored == ["c-ac"]
    assert outcome.failed == {}
    assert len(outcome.addable) == 4
    assert outcome.subdev_attempts == 1


def test_is_added_uses_dp_or_state_dp_any_type():
    devs = [
        {"aid": "c", "type": "curtain", "cid": "cidX", "dp": "1", "state_dp": "24"},
        {"aid": "l", "type": "light", "cid": "cidY", "dp": 25, "state_dp": 25},
    ]
    assert discovery.is_added(devs, "cidX", "24") is True   # state_dp 命中
    assert discovery.is_added(devs, "cidX", "1") is True    # dp 命中
    assert discovery.is_added(devs, "cidX", "25") is False
    assert discovery.is_added(devs, "cidY", "25") is True   # int → str
    assert discovery.is_added(devs, "cidZ", "24") is False
    addable, added = discovery.split_channels(
        [{"cid": "cidX", "dp": "24"}, {"cid": "cidY", "dp": "26"}], devs)
    assert addable == [{"kind": "light", "cid": "cidY", "dp": "26", "type_label": None}]
    assert added == [{"kind": "light", "cid": "cidX", "dp": "24", "type_label": None,
                      "aid": "c", "name": ""}]


async def test_deadline_budget_blocks_missing_cid_retry(hass, fakes, monkeypatch):
    from tests.fakes import FakeTuya

    FakeTuya.default_dps_by_cid = {}
    tuya = FakeTuya("gwdev", "192.168.1.2", "key")
    tuya.online_nodes = [{"cid": "c1"}]
    tuya.dps_by_cid = {}
    tuya.scan_missing = {"c1"}
    tuya.scan_errors = {"c1": "扫描超时"}

    seq = [100.0, 158.0, 158.1]
    calls = {"n": 0}

    def mono():
        i = min(calls["n"], len(seq) - 1)
        calls["n"] += 1
        return seq[i]

    monkeypatch.setattr(discovery, "time", SimpleNamespace(monotonic=mono))
    outcome = await discovery.async_scan(hass, tuya, [])
    # 剩余 2 秒 < TUYA_TIMEOUT(4) → 不补读
    assert len(tuya.scan_status_calls) == 1
    assert tuya.scan_status_calls[0]["deadline"] == 160.0
    assert outcome.failed == {"c1": "扫描超时"}
    assert outcome.timed_out is True
    assert outcome.channels == []
    assert outcome.subdev_ok is True


async def test_aid_sha1_long_cid_exact_and_long_name():
    long_cid = "c" * 80
    digest = hashlib.sha1(long_cid.encode()).hexdigest()[:8]
    aid = discovery.make_aid(long_cid, "24", set())
    assert aid == f"light_{digest}_24"
    assert v.AID_RE.match(aid) and len(aid) <= 48
    conflict = discovery.make_aid(long_cid, "24", {aid})
    assert conflict == f"light_{digest}_24_2" and v.AID_RE.match(conflict)

    nm = discovery.make_default_name(long_cid, "24", set())
    assert nm == f"灯 {long_cid[:8]} · dp24"
    assert len(nm) <= 64
    nm2 = discovery.make_default_name(long_cid, "24", {nm})
    assert nm2 == f"灯 {long_cid[:8]} · dp24 (2)"

    # 大小写不敏感冲突：契约要求 used 集合已是小写（flow 里会 lower）
    assert discovery.make_aid("abc", "24", {"light_abc_24"}) == "light_abc_24_2"
    # 非法字符剔除
    assert discovery.make_aid("a:b/c", "24", set()) == "light_abc_24"


async def test_partial_scan_adds_configured_candidate_controls_light(hass, fakes, caplog):
    FakeGateway, FakeTuya = fakes
    FakeTuya.default_dps_by_cid = {SFDD_CID: {"24": False, "25": True}}
    entry = _make_entry("disc_partial_add", _devices_with_sfdd())
    await _setup(hass, entry)
    old_uid = {e.unique_id for e in er.async_entries_for_config_entry(
        er.async_get(hass), entry.entry_id)}
    assert len(old_uid) == 8
    tuya = FakeTuya.instances[-1]
    tuya.online_always_fail = True

    fid, result = await _scan_to_result(hass, entry)
    assert result["step_id"] == "scan_result"
    assert result["description_placeholders"]["addable"] == "1"
    assert "已重试 3 次" in result["description_placeholders"]["issues"]
    result = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "scan_select"}
    )
    assert result["step_id"] == "scan_select"
    _, sel = _selector(result["data_schema"], "channels")
    assert [o["value"] for o in sel.config["options"]] == [f"{SFDD_CID}:24"]

    caplog.set_level(logging.WARNING)
    result = await hass.config_entries.options.async_configure(
        fid, {"channels": [f"{SFDD_CID}:24"], "select_all": False}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert len(result["data"]["devices"]) == 9
    assert any("同一 cid 已被 2 个 aid 使用" in rec.getMessage()
               for rec in caplog.records)
    await hass.async_block_till_done()

    reg = er.async_get(hass)
    ents = er.async_entries_for_config_entry(reg, entry.entry_id)
    from collections import Counter
    assert Counter(e.domain for e in ents) == {"climate": 6, "fan": 1, "light": 2}
    new = next(e for e in ents if e.unique_id == f"{entry.entry_id}_light_{SFDD_CID}_24")
    assert new.domain == "light"
    assert old_uid <= {e.unique_id for e in ents}       # 旧 8 个 unique_id 不变
    st = hass.states.get(new.entity_id)
    assert st.attributes["friendly_name"] == f"灯 {SFDD_CID} · dp24"
    dev_reg = dr.async_get(hass)
    dev = dev_reg.async_get(new.device_id)
    assert dev.name == f"灯 {SFDD_CID} · dp24"
    assert dev.identifiers == {(DOMAIN, f"{entry.entry_id}_light_{SFDD_CID}_24")}
    hub = next(d for d in dr.async_entries_for_config_entry(dev_reg, entry.entry_id)
               if d.identifiers == {(DOMAIN, f"{entry.entry_id}_gateway")})
    assert dev.via_device_id == hub.id
    assert dev.manufacturer == "智好生活"

    tuya2 = FakeTuya.instances[-1]
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": new.entity_id}, blocking=True
    )
    assert (SFDD_CID, "24", True) in tuya2.set_calls
    assert hass.states.get(new.entity_id).state == "on"
    await hass.services.async_call(
        "light", "turn_off", {"entity_id": new.entity_id}, blocking=True
    )
    assert (SFDD_CID, "24", False) in tuya2.set_calls


async def test_new_light_unknown_then_poll_populates(hass, fakes):
    _FG, FakeTuya = fakes
    entry = await _small_scan_setup(hass, fakes)
    fid, result = await _scan_to_result(hass, entry)
    await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "scan_select"}
    )
    # 提交前把默认 dps 换成只有 25 → 新灯 state_dp=24 拿不到 → 首屏 unknown
    FakeTuya.default_dps_by_cid = {SFDD_CID: {"25": True}}
    result = await hass.config_entries.options.async_configure(
        fid, {"channels": [f"{SFDD_CID}:24"], "select_all": False}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    new = next(e for e in er.async_entries_for_config_entry(
        er.async_get(hass), entry.entry_id)
        if e.unique_id == f"{entry.entry_id}_light_{SFDD_CID}_24")
    assert hass.states.get(new.entity_id).state == "unknown"

    tuya = FakeTuya.instances[-1]
    tuya.dps_by_cid[SFDD_CID] = {"24": True, "25": True}
    await entry.runtime_data.tuya_coord.async_refresh()
    assert hass.states.get(new.entity_id).state == "on"


async def test_scan_flag_per_entry_and_reset_after_error(hass, fakes):
    _FG, FakeTuya = fakes
    FakeTuya.default_dps_by_cid = {}
    e1 = _make_entry("disc_flag_e1", _devices_with_sfdd())
    await _setup(hass, e1)
    e2 = MockConfigEntry(
        domain=DOMAIN, entry_id="disc_flag_e2", unique_id="192.168.1.3",
        title="智好生活桥 (192.168.1.3)", data=dict(e1.data),
        options={"gateway_poll_interval": 8, "tuya_poll_interval": 20,
                 "devices": [dict(d) for d in e1.options["devices"]]},
    )
    await _setup(hass, e2)
    e1.runtime_data.scan_in_progress = True

    fid1 = await _options_init(hass, e1)
    r = await hass.config_entries.options.async_configure(
        fid1, {"next_step_id": "scan"}
    )
    assert r["step_id"] == "scan_busy"

    fid2 = await _options_init(hass, e2)
    r = await hass.config_entries.options.async_configure(
        fid2, {"next_step_id": "scan"}
    )
    assert r["type"] is FlowResultType.SHOW_PROGRESS
    await hass.async_block_till_done()
    r = await hass.config_entries.options.async_configure(fid2)
    assert e2.runtime_data.scan_in_progress is False
    assert e1.runtime_data.scan_in_progress is True
    assert e1.runtime_data.tuya.online_calls == 0   # busy 没有再开一次扫描
    e1.runtime_data.scan_in_progress = False

    # error 路径也要复位旗标
    e3 = _make_entry("disc_flag_e3", [d for d in BASE_DEVICES if "knx" in d])
    await _setup(hass, e3)
    tuya = FakeTuya.instances[-1]
    tuya.online_always_fail = True
    fid3, r = await _scan_to_result(hass, e3)
    assert r["step_id"] == "scan_error"
    assert e3.runtime_data.scan_in_progress is False


async def test_select_all_stale_refresh_and_reconfirm(hass, fakes):
    _FG, FakeTuya = fakes
    FakeTuya.default_dps_by_cid = REAL_DPS
    entry = _make_entry("disc_stale_all", _devices_with_sfdd())
    await _setup(hass, entry)
    FakeTuya.instances[-1].online_nodes = ONLINE_NODES
    fid, result = await _scan_to_result(hass, entry)
    await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "scan_select"}
    )
    # 另一窗口先加了 1 个候选
    opts = copy.deepcopy(dict(entry.options))
    opts["devices"].append({
        "aid": "racer", "name": "racer", "type": "light",
        "cid": "169fd3c47d", "dp": "24", "state_dp": "24",
    })
    hass.config_entries.async_update_entry(entry, options=opts)
    r = await hass.config_entries.options.async_configure(
        fid, {"channels": [], "select_all": True}
    )
    assert r["type"] is FlowResultType.FORM
    assert r["errors"]["base"] == "stale_selection"
    assert r["description_placeholders"]["light_addable"] == "24"
    _, sel = _selector(r["data_schema"], "channels")
    assert len(sel.config["options"]) == 24
    assert "169fd3c47d:24" not in [o["value"] for o in sel.config["options"]]

    # 从刷新后的 options 里选一条 → 可成功保存（重新确认路径）
    pick = sel.config["options"][0]["value"]
    r = await hass.config_entries.options.async_configure(
        fid, {"channels": [pick], "select_all": False}
    )
    assert r["type"] is FlowResultType.CREATE_ENTRY
    assert len(r["data"]["devices"]) == 10


async def test_duplicate_submit_rejected_and_no_second_write(hass, fakes):
    entry = await _small_scan_setup(hass, fakes)
    fid, result = await _scan_to_result(hass, entry)
    await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "scan_select"}
    )
    r = await hass.config_entries.options.async_configure(
        fid, {"channels": [f"{SFDD_CID}:24"], "select_all": False}
    )
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert len(entry.options["devices"]) == 9
    with pytest.raises(Exception):
        await hass.config_entries.options.async_configure(
            fid, {"channels": [f"{SFDD_CID}:24"], "select_all": False}
        )
    assert len(entry.options["devices"]) == 9


async def test_aid_conflict_with_existing_uppercase_aid_in_flow(hass, fakes):
    _FG, FakeTuya = fakes
    FakeTuya.default_dps_by_cid = {SFDD_CID: {"24": False, "25": True}}
    devices = _devices_with_sfdd()
    # 让已有 ac1 的 aid 与将生成的 light_a4c..._24 大小写不敏感冲突
    for d in devices:
        if d["aid"] == "ac1":
            d["aid"] = f"LIGHT_{SFDD_CID}_24".upper()
    entry = _make_entry("disc_aid_conflict", devices)
    await _setup(hass, entry)
    FakeTuya.instances[-1].online_nodes = [{"cid": SFDD_CID}]

    fid, result = await _scan_to_result(hass, entry)
    assert result["step_id"] == "scan_result"
    await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "scan_select"}
    )
    r = await hass.config_entries.options.async_configure(
        fid, {"channels": [f"{SFDD_CID}:24"], "select_all": False}
    )
    assert r["type"] is FlowResultType.CREATE_ENTRY
    new = r["data"]["devices"][-1]
    assert new["aid"] == f"light_{SFDD_CID}_24_2"
    aids = [d["aid"].lower() for d in r["data"]["devices"]]
    assert len(aids) == len(set(aids)) == 9


async def test_scan_read_only_coordinator_state_unchanged(hass, fakes):
    _FG, FakeTuya = fakes
    FakeTuya.default_dps_by_cid = REAL_DPS
    entry = _make_entry("disc_ro_state", _devices_with_sfdd())
    await _setup(hass, entry)
    FakeTuya.instances[-1].online_nodes = ONLINE_NODES
    rt = entry.runtime_data
    knx_state = copy.deepcopy(rt.knx._state)
    tuya_state = copy.deepcopy(rt.tuya_coord._state)
    knx_index = rt.knx._poll_index
    last_ok = rt.knx.last_update_success
    opts_before = copy.deepcopy(dict(entry.options))
    data_before = dict(entry.data)
    fid, result = await _scan_to_result(hass, entry)
    assert result["step_id"] == "scan_result"
    assert rt.knx._state == knx_state
    assert rt.tuya_coord._state == tuya_state
    assert rt.knx._poll_index == knx_index
    assert rt.knx.last_update_success == last_ok
    assert entry.options == opts_before
    assert dict(entry.data) == data_before


async def test_two_real_options_flows_second_gets_stale(hass, fakes):
    """S-54：真的开两个 Options flow 各扫一次，后提交者 stale_selection、不重复写。"""
    entry = await _small_scan_setup(hass, fakes)
    fid_a, result_a = await _scan_to_result(hass, entry)
    assert result_a["step_id"] == "scan_result"

    fid_b = await _options_init(hass, entry)
    r = await hass.config_entries.options.async_configure(
        fid_b, {"next_step_id": "scan"}
    )
    assert r["type"] is FlowResultType.SHOW_PROGRESS
    await hass.async_block_till_done()
    r = await hass.config_entries.options.async_configure(fid_b)
    assert r["step_id"] == "scan_result"

    await hass.config_entries.options.async_configure(
        fid_a, {"next_step_id": "scan_select"}
    )
    r = await hass.config_entries.options.async_configure(
        fid_a, {"channels": [f"{SFDD_CID}:24"], "select_all": False}
    )
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert len(entry.options["devices"]) == 9

    await hass.config_entries.options.async_configure(
        fid_b, {"next_step_id": "scan_select"}
    )
    r = await hass.config_entries.options.async_configure(
        fid_b, {"channels": [f"{SFDD_CID}:24"], "select_all": False}
    )
    assert r["type"] is FlowResultType.FORM
    assert r["step_id"] == "scan_select"
    assert r["errors"]["base"] == "stale_selection"
    assert len(entry.options["devices"]) == 9
    # 无重复 aid、(cid, dp)
    aids = [d["aid"].lower() for d in entry.options["devices"]]
    assert len(aids) == len(set(aids))
    pairs = [(d.get("cid"), str(d.get("dp"))) for d in entry.options["devices"]
             if d.get("cid")]
    assert len(pairs) == len(set(pairs))
