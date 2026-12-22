"""loadModules 补全扫描（8 灯 + 4 帘电机）—— docs/design-scan2.md."""
from __future__ import annotations

import copy
import hashlib
from collections import Counter
from types import SimpleNamespace

import pytest
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er

from custom_components.zsh_bridge import discovery
from custom_components.zsh_bridge import gateway as gwmod
from custom_components.zsh_bridge import validators as v
from custom_components.zsh_bridge.config_flow import ZshBridgeOptionsFlow
from tests.test_discovery_flow import (
    AC_DPS,
    BASE_DEVICES,
    ONLINE_NODES,
    REAL_DPS,
    RELAY_DPS,
    SFDD_CID,
    _devices_with_sfdd,
    _make_entry,
    _scan_fake_sleep,
    _scan_to_result,
    _setup,
)

# ---------------------------------------------------------------------------
# 真机数据（docs/design-scan2.md §2）—— 16 位完整 cid
# ---------------------------------------------------------------------------
FULL_BY_SHORT = {s: "a4c138" + s for s in RELAY_DPS}
NEW_FOUR = ["a4c138af97774bfb", "a4c1385d4b65544f"]
CURTAIN_CIDS = [
    "a4c1384d4d57ab50",
    "a4c1386f215c0045",
    "a4c138d0deaec125",
    "a4c13891a994f5ee",
]
TYPE_BY_COUNT = {4: "ZA8_四路复合开关", 3: "ZA8_三路复合开关", 2: "ZA8_二路复合开关"}

FULL_DPS: dict = {}
for short, dps in RELAY_DPS.items():
    FULL_DPS[FULL_BY_SHORT[short]] = dict(dps)
for _cid in NEW_FOUR:
    FULL_DPS[_cid] = {"24": False, "25": False, "26": False, "27": False}
FULL_DPS[SFDD_CID] = {"24": False, "25": True}
for _cid in CURTAIN_CIDS:
    FULL_DPS[_cid] = {"1": "open", "2": 0, "3": 0}
FULL_DPS.update(AC_DPS)

ONLINE2 = (
    [{"cid": FULL_BY_SHORT[s]} for s in RELAY_DPS]
    + [{"cid": c} for c in AC_DPS]
    + [{"cid": c} for c in CURTAIN_CIDS]
)


def _zigbee(cid: str, type_full: str) -> dict:
    return {
        "module": "z_" + cid[-6:],
        "name": f"zg_{type_full}_{cid}",
        "type": type_full,
        "productType": "ZIGBEE",
        "pType": 1,
        "room_name": "",
        "online": None,
    }


def build_load_modules() -> list:
    mods = [
        {"module": str(255 + i), "name": f"knx-{i}", "productType": "标准KNX", "position": i + 1}
        for i in range(7)
    ]
    for short, dps in RELAY_DPS.items():
        mods.append(_zigbee(FULL_BY_SHORT[short], TYPE_BY_COUNT[len(dps)]))
    for cid in NEW_FOUR:
        mods.append(_zigbee(cid, "ZA8_四路复合开关"))
    mods.append(_zigbee(SFDD_CID, "ZA8_二路复合开关"))
    for cid in CURTAIN_CIDS:
        mods.append(_zigbee(cid, "开合帘电机"))
    return mods


LOAD_MODULES = build_load_modules()


def devices_33() -> list:
    """上一轮之后的 33 台：8 原始 + 24 旧面板通道 + sfdd dp24。"""
    devs = [dict(d) for d in _devices_with_sfdd()]
    for short, dps in RELAY_DPS.items():
        full = FULL_BY_SHORT[short]
        for dp in sorted(dps, key=int):
            devs.append(
                {
                    "aid": f"light_{full}_{dp}",
                    "name": f"灯 {full} · dp{dp}",
                    "type": "light",
                    "cid": full,
                    "dp": dp,
                    "state_dp": dp,
                }
            )
    devs.append(
        {
            "aid": f"light_{SFDD_CID}_24",
            "name": f"灯 {SFDD_CID} · dp24",
            "type": "light",
            "cid": SFDD_CID,
            "dp": "24",
            "state_dp": "24",
        }
    )
    assert len(devs) == 33
    return devs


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


def _arm(FakeGateway, FakeTuya):
    for gw in FakeGateway.instances:
        gw.load_modules_data = list(LOAD_MODULES)
    for tuya in FakeTuya.instances:
        tuya.online_nodes = list(ONLINE2)


async def _setup_real2(hass, fakes):
    FakeGateway, FakeTuya = fakes
    FakeTuya.default_dps_by_cid = dict(FULL_DPS)
    entry = _make_entry("scan2real", devices_33())
    await _setup(hass, entry)
    _arm(FakeGateway, FakeTuya)
    return entry


def _fields(schema):
    return {getattr(k, "schema", str(k)): k for k in schema.schema}


def _selector(schema, name):
    for k, val in schema.schema.items():
        if getattr(k, "schema", None) == name:
            return k, val
    raise KeyError(name)


# ---------------------------------------------------------------------------
# gateway loadModules 字段扩展
# ---------------------------------------------------------------------------
def test_gateway_load_modules_fields_and_helpers():
    mods, err = gwmod.parse_load_modules_data({"modules": LOAD_MODULES})
    assert err is None
    assert len(mods) == 21

    zb = [m for m in mods if discovery.is_zigbee_module(m)]
    assert len(zb) == 14
    first = zb[0]
    assert first["type"] is not None and first["product_type"] == "ZIGBEE"
    assert first["p_type"] == "1"
    assert "room_name" in first and "position" in first

    # cid from name tail
    assert discovery.cid_from_name("zg_ZA8_四路复合开关_a4c138af97774bfb") == "a4c138af97774bfb"
    assert discovery.cid_from_name("zg_开合帘电机_a4c1384d4d57ab50") == "a4c1384d4d57ab50"
    assert discovery.cid_from_name("no-cid") == ""
    assert discovery.type_short_label("ZA8_四路复合开关") == "四路复合开关"
    assert discovery.type_short_label("开合帘电机") == "开合帘电机"
    assert discovery.classify_type("ZA8_二路复合开关") == "light"
    assert discovery.classify_type("开合帘电机") == "curtain"
    assert discovery.classify_type("mystery") is None

    # filter rules
    assert discovery.is_zigbee_module({"product_type": "zigbee", "name": "x_a4c138af97774bfb"})
    assert not discovery.is_zigbee_module({"product_type": "标准KNX", "name": "x"})
    assert discovery.is_zigbee_module({"p_type": "1", "name": "zg_a4c138af97774bfb"})
    assert not discovery.is_zigbee_module({"name": "zg_ZA8_二路复合开关_a4c1389f8a38d578"})


# ---------------------------------------------------------------------------
# 真机 33 → 45 主流程
# ---------------------------------------------------------------------------
async def test_real2_scan_counts_select_all_add_to_45(hass, fakes):
    FakeGateway, FakeTuya = fakes
    entry = await _setup_real2(hass, fakes)
    assert len(entry.options["devices"]) == 33
    before = copy.deepcopy(dict(entry.options))
    data_before = dict(entry.data)

    fid, result = await _scan_to_result(hass, entry)
    assert result["step_id"] == "scan_result"
    ph = result["description_placeholders"]
    assert ph["load_zigbee"] == "14"
    assert ph["online"] == "15"
    assert ph["cids"] == "18"
    assert ph["light_total"] == "34"
    assert ph["light_addable"] == "8"
    assert ph["light_added"] == "26"
    assert ph["curtain_total"] == "4"
    assert ph["curtain_addable"] == "4"
    assert ph["curtain_added"] == "0"
    assert ph["addable"] == "12"
    assert ph["added"] == "26"
    assert "dps 读取失败" not in ph["issues"]

    result = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "scan_select"}
    )
    assert result["step_id"] == "scan_select"
    _, sel = _selector(result["data_schema"], "channels")
    opts = sel.config["options"]
    assert len(opts) == 12
    # light first (cid, dp) -> the two new four-way panels
    assert opts[0] == {
        "value": "a4c1385d4b65544f:24",
        "label": "四路复合开关 a4c1385d4b65544f · dp24",
    }
    assert opts[7]["value"] == "a4c138af97774bfb:27"
    assert opts[8] == {
        "value": "a4c1384d4d57ab50:1",
        "label": "开合帘电机 a4c1384d4d57ab50",
    }
    assert [o["value"] for o in opts[8:]] == [
        "a4c1384d4d57ab50:1",
        "a4c1386f215c0045:1",
        "a4c13891a994f5ee:1",
        "a4c138d0deaec125:1",
    ]
    assert all("zg_" not in o["label"] for o in opts)
    sp = result["description_placeholders"]
    assert sp["light_addable"] == "8" and sp["curtain_addable"] == "4"
    assert sp["added"] == "26"
    assert "二路复合开关 a4c1389f8a38d578 · dp24" in sp["added_list"]
    assert "开合帘电机" not in sp["added_list"]

    # select all → 12 new devices
    result = await hass.config_entries.options.async_configure(
        fid, {"channels": [], "select_all": True}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    new_devices = result["data"]["devices"]
    assert len(new_devices) == 45
    assert new_devices[:33] == before["devices"]
    assert result["data"]["gateway_poll_interval"] == 8
    assert result["data"]["tuya_poll_interval"] == 20
    assert set(result["data"]) == {"gateway_poll_interval", "tuya_poll_interval", "devices"}

    added = new_devices[33:]
    assert added[0] == {
        "aid": "light_a4c1385d4b65544f_24",
        "name": "四路复合开关 a4c1385d4b65544f · dp24",
        "type": "light",
        "cid": "a4c1385d4b65544f",
        "dp": "24",
        "state_dp": "24",
    }
    assert added[7]["cid"] == "a4c138af97774bfb"
    assert added[8] == {
        "aid": "curtain_a4c1384d4d57ab50",
        "name": "开合帘电机 a4c1384d4d57ab50",
        "type": "curtain",
        "cid": "a4c1384d4d57ab50",
        "dp": "1",
        "state_dp": "1",
    }
    assert [d["type"] for d in added] == ["light"] * 8 + ["curtain"] * 4
    assert all(set(d) == {"aid", "name", "type", "cid", "dp", "state_dp"} for d in added)
    aids = [d["aid"] for d in new_devices]
    assert len(aids) == len(set(a.lower() for a in aids)) == 45
    assert all(v.AID_RE.match(a) for a in aids[33:])

    await hass.async_block_till_done()
    assert entry.options["devices"] == new_devices
    assert dict(entry.data) == data_before

    # reload → 45 entities = 6 climate + 1 fan + 34 light + 4 cover
    reg = er.async_get(hass)
    ents = er.async_entries_for_config_entry(reg, entry.entry_id)
    assert len(ents) == 45
    assert Counter(e.domain for e in ents) == {
        "climate": 6, "fan": 1, "light": 34, "cover": 4
    }
    old_ids = {
        e.unique_id for e in ents
        if e.unique_id in {f"{entry.entry_id}_{d['aid']}" for d in before["devices"]}
    }
    assert len(old_ids) == 33
    for aid in ("curtain_a4c1384d4d57ab50", "light_a4c138af97774bfb_24"):
        assert any(e.unique_id == f"{entry.entry_id}_{aid}" for e in ents)

    # cover entity via existing cover platform
    cover_ids = [e.entity_id for e in ents if e.domain == "cover"]
    assert len(cover_ids) == 4
    # rescan after arming fakes again → all added (34 light + 4 curtain = 38)
    _arm(FakeGateway, FakeTuya)
    fid2, result = await _scan_to_result(hass, entry)
    assert result["step_id"] == "scan_all_added"
    ph = result["description_placeholders"]
    assert ph["light_total"] == "34"
    assert ph["curtain_total"] == "4"
    assert ph["added"] == "38"
    assert "scan_select" not in result["menu_options"]


# ---------------------------------------------------------------------------
# loadModules retry / failure paths
# ---------------------------------------------------------------------------
async def test_load_modules_retry_three_times(hass, fakes, monkeypatch):
    FakeGateway, FakeTuya = fakes
    sleeps = _scan_fake_sleep(monkeypatch)
    gw = FakeGateway("gwdev", "192.168.1.2", "key")
    gw.load_modules_failures = 2
    gw.load_modules_data = list(LOAD_MODULES)
    tuya = FakeTuya("gwdev", "192.168.1.2", "key")
    tuya.dps_by_cid = dict(FULL_DPS)

    outcome = await discovery.async_scan(hass, tuya, gw, [])
    assert outcome.load_ok is True
    assert outcome.load_attempts == 3
    assert outcome.load_zigbee == 14
    assert sleeps == [1.5, 1.5]
    assert gw.load_modules_calls == 3


async def test_load_modules_all_fail_partial_scan_result(hass, fakes, monkeypatch):
    FakeGateway, FakeTuya = fakes
    _scan_fake_sleep(monkeypatch)
    FakeTuya.default_dps_by_cid = REAL_DPS
    entry = _make_entry("scan2loadfail", _devices_with_sfdd())
    await _setup(hass, entry)
    gw = FakeGateway.instances[-1]
    gw.load_modules_always_fail = True
    FakeTuya.instances[-1].online_nodes = ONLINE_NODES

    fid, result = await _scan_to_result(hass, entry)
    assert result["step_id"] == "scan_result"
    assert result["description_placeholders"]["addable"] == "25"
    issues = result["description_placeholders"]["issues"]
    assert "loadModules 读取失败" in issues
    assert "已重试 3 次" in issues
    assert gw.load_modules_calls == 3


async def test_subdev_fail_but_load_modules_gives_12(hass, fakes, monkeypatch):
    FakeGateway, FakeTuya = fakes
    _scan_fake_sleep(monkeypatch)
    entry = await _setup_real2(hass, fakes)
    FakeTuya.instances[-1].online_always_fail = True

    fid, result = await _scan_to_result(hass, entry)
    assert result["step_id"] == "scan_result"
    ph = result["description_placeholders"]
    assert ph["addable"] == "12"
    assert ph["online"] == "0"
    assert "在线设备列表读取失败" in ph["issues"]
    assert "已重试 3 次" in ph["issues"]


async def test_both_sources_fail_no_candidate_goes_scan_error(hass, fakes, monkeypatch):
    FakeGateway, FakeTuya = fakes
    _scan_fake_sleep(monkeypatch)
    entry = _make_entry(
        "scan2bothfail", [d for d in BASE_DEVICES if "knx" in d]
    )
    await _setup(hass, entry)
    gw = FakeGateway.instances[-1]
    gw.load_modules_always_fail = True
    FakeTuya.instances[-1].online_always_fail = True

    fid, result = await _scan_to_result(hass, entry)
    assert result["step_id"] == "scan_error"
    err = result["description_placeholders"]["error"]
    assert "loadModules:" in err and "subdev_query:" in err
    assert "已重试 3 次" in err


async def test_load_modules_fail_with_all_added_is_scan_all_added(hass, fakes, monkeypatch):
    FakeGateway, FakeTuya = fakes
    _scan_fake_sleep(monkeypatch)
    FakeTuya.default_dps_by_cid = dict(FULL_DPS)
    entry = _make_entry("scan2alladd", devices_33())
    await _setup(hass, entry)
    gw = FakeGateway.instances[-1]
    gw.load_modules_always_fail = True
    FakeTuya.instances[-1].online_nodes = list(ONLINE2)

    fid, result = await _scan_to_result(hass, entry)
    assert result["step_id"] == "scan_all_added"
    assert "loadModules 读取失败" in result["description_placeholders"]["issues"]


# ---------------------------------------------------------------------------
# cursorless / unknown / curtain edge rules
# ---------------------------------------------------------------------------
async def test_curtain_missing_dp1_is_issue_not_candidate(hass, fakes):
    FakeGateway, FakeTuya = fakes
    cid = CURTAIN_CIDS[0]
    gw = FakeGateway("gwdev", "192.168.1.2", "key")
    gw.load_modules_data = [_zigbee(cid, "开合帘电机")]
    tuya = FakeTuya("gwdev", "192.168.1.2", "key")
    tuya.online_nodes = [{"cid": cid}]
    tuya.dps_by_cid = {cid: {"2": 0, "3": 0}}

    outcome = await discovery.async_scan(hass, tuya, gw, [])
    assert outcome.candidates == []
    assert outcome.curtain_no_dp1 == [cid]
    issues = ZshBridgeOptionsFlow._scan_issues(outcome)
    assert "dps 里没有 dp1" in issues
    assert discovery.classify_type("开合帘电机") == "curtain"


async def test_unknown_type_falls_back_to_light_dp24_27(hass, fakes):
    FakeGateway, FakeTuya = fakes
    cid = "a4c138000000abcd"
    gw = FakeGateway("gwdev", "192.168.1.2", "key")
    gw.load_modules_data = [_zigbee(cid, "神秘设备")]
    tuya = FakeTuya("gwdev", "192.168.1.2", "key")
    tuya.online_nodes = [{"cid": cid}]
    tuya.dps_by_cid = {cid: {"1": "open", "24": 0, "25": None}}

    outcome = await discovery.async_scan(hass, tuya, gw, [])
    assert [(c["kind"], c["dp"], c["type_label"]) for c in outcome.candidates] == [
        ("light", "24", None),
        ("light", "25", None),
    ]


async def test_curtain_is_added_uses_cid_and_type(hass, fakes):
    devs = [
        {"aid": "l", "type": "light", "cid": "cidC", "dp": "24", "state_dp": "24"},
        {"aid": "c", "type": "curtain", "cid": "cidD", "dp": "1", "state_dp": "1"},
    ]
    assert discovery.is_added(devs, "cidC", "24") is True
    assert discovery.is_added(devs, "cidC", "1", kind="curtain") is False
    assert discovery.is_added(devs, "cidD", "1", kind="curtain") is True
    addable, added = discovery.split_candidates(
        [
            {"kind": "curtain", "cid": "cidC", "dp": "1", "type_label": "开合帘电机"},
            {"kind": "curtain", "cid": "cidD", "dp": "1", "type_label": "开合帘电机"},
        ],
        devs,
    )
    assert addable == [{"kind": "curtain", "cid": "cidC", "dp": "1",
                        "type_label": "开合帘电机"}]
    assert added[0]["cid"] == "cidD" and added[0]["aid"] == "c"


def test_curtain_aid_and_name_generation():
    used = {"curtain_a4c1384d4d57ab50"}
    aid = discovery.make_aid(CURTAIN_CIDS[0], "1", used, kind="curtain")
    assert aid == "curtain_a4c1384d4d57ab50_2"
    assert discovery.make_aid(CURTAIN_CIDS[1], "1", used, kind="curtain") == (
        "curtain_a4c1386f215c0045"
    )
    long_cid = "d" * 80
    long_aid = discovery.make_aid(long_cid, "1", set(), kind="curtain")
    digest = hashlib.sha1(long_cid.encode()).hexdigest()[:8]
    assert long_aid == f"curtain_{digest}" and v.AID_RE.match(long_aid)

    names = {"开合帘电机 a4c1384d4d57ab50"}
    n = discovery.make_default_name(
        CURTAIN_CIDS[0], "1", names, type_label="开合帘电机", kind="curtain"
    )
    assert n == "开合帘电机 a4c1384d4d57ab50 (2)"
    assert discovery.candidate_label(
        {"kind": "curtain", "cid": "c", "dp": "1", "type_label": "开合帘电机"}
    ) == "开合帘电机 c"


async def test_deadline_uses_load_modules_too(hass, fakes, monkeypatch):
    """loadModules failure also consumes retry budget within the same 60s deadline."""
    FakeGateway, FakeTuya = fakes
    sleeps = _scan_fake_sleep(monkeypatch)
    gw = FakeGateway("gwdev", "192.168.1.2", "key")
    gw.load_modules_failures = 1
    gw.load_modules_data = list(LOAD_MODULES)
    tuya = FakeTuya("gwdev", "192.168.1.2", "key")
    tuya.dps_by_cid = dict(FULL_DPS)
    outcome = await discovery.async_scan(hass, tuya, gw, [])
    assert outcome.duration_s >= 0
    assert sleeps == [1.5]
    assert outcome.load_attempts == 2 and outcome.load_ok is True


async def test_scan_reuses_knx_io_lock(hass, fakes, monkeypatch):
    entry = await _setup_real2(hass, fakes)
    captured = {}
    orig = discovery.async_scan

    async def wrap(*args, **kwargs):
        captured["lock"] = kwargs.get("lock")
        return await orig(*args, **kwargs)

    monkeypatch.setattr(discovery, "async_scan", wrap)
    await _scan_to_result(hass, entry)
    assert captured["lock"] is entry.runtime_data.knx._io_lock


async def test_curtain_stale_selection_is_kind_aware(hass, fakes):
    entry = await _setup_real2(hass, fakes)
    fid, result = await _scan_to_result(hass, entry)
    assert result["step_id"] == "scan_result"
    await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "scan_select"}
    )
    # another writer adds the same curtain (cid+type) before submit
    opts = copy.deepcopy(dict(entry.options))
    opts["devices"].append(
        {"aid": "curtain_racer", "name": "racer", "type": "curtain",
         "cid": "a4c1384d4d57ab50", "dp": "1", "state_dp": "1"}
    )
    hass.config_entries.async_update_entry(entry, options=opts)
    r = await hass.config_entries.options.async_configure(
        fid, {"channels": ["a4c1384d4d57ab50:1"], "select_all": False}
    )
    assert r["type"] is FlowResultType.FORM
    assert r["errors"]["base"] == "stale_selection"
    assert r["description_placeholders"]["curtain_addable"] == "3"
    assert r["description_placeholders"]["light_addable"] == "8"
    _, sel = _selector(r["data_schema"], "channels")
    assert len(sel.config["options"]) == 11
    assert all(o["value"] != "a4c1384d4d57ab50:1" for o in sel.config["options"])


async def test_unparsed_zigbee_cid_is_ignored_with_issue(hass, fakes):
    FakeGateway, FakeTuya = fakes
    gw = FakeGateway("gwdev", "192.168.1.2", "key")
    gw.load_modules_data = [
        {
            "module": "m-bad",
            "name": "zg_ZA8_四路复合开关_not-a-cid",
            "type": "ZA8_四路复合开关",
            "productType": "ZIGBEE",
        }
    ]
    tuya = FakeTuya("gwdev", "192.168.1.2", "key")
    outcome = await discovery.async_scan(hass, tuya, gw, [])
    assert outcome.load_ok is True
    assert outcome.load_zigbee == 0
    assert outcome.load_unparsed == ["zg_ZA8_四路复合开关_not-a-cid"]
    issues = ZshBridgeOptionsFlow._scan_issues(outcome)
    assert "无法解析 cid" in issues
