"""桥测独立补测：loadModules 补全扫描 / curtain 的 T-01…T-54 验收缺口。"""
from __future__ import annotations

import copy
import json
import logging
import re
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import pytest
from homeassistant.components.cover import CoverEntityFeature
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components.zsh_bridge import discovery
from custom_components.zsh_bridge import gateway as gwmod
from custom_components.zsh_bridge import validators as v
from custom_components.zsh_bridge.const import DOMAIN
from tests.test_discovery_flow import (
    SFDD_CID,
    _scan_fake_sleep,
    _scan_to_result,
)
from tests.test_discovery2_flow import (
    CURTAIN_CIDS,
    FULL_DPS,
    LOAD_MODULES,
    NEW_FOUR,
    ONLINE2,
    _arm,
    _setup_real2,
    _zigbee,
    devices_33,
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


def _issues(outcome) -> str:
    from custom_components.zsh_bridge.config_flow import ZshBridgeOptionsFlow

    return ZshBridgeOptionsFlow._scan_issues(outcome)


# ---------------------------------------------------------------------------
# A. loadModules 过滤 / cid 解析 / 类型分布
# ---------------------------------------------------------------------------
def test_zigbee_filter_and_cid_regex_edge_cases():
    # product_type 大小写不敏感
    assert discovery.is_zigbee_module(
        {"product_type": "zigbee", "name": "x_a4c138af97774bfb"}
    )
    # 非空且不是 ZIGBEE 的 product_type → 即使 pType==1 且有 cid 也不是 Zigbee
    assert not discovery.is_zigbee_module(
        {"product_type": "标准KNX", "p_type": "1",
         "name": "zg_x_a4c138af97774bfb"}
    )
    # product_type 缺失 → pType==1(含 int) + name 末尾 cid 兜底
    assert discovery.is_zigbee_module(
        {"p_type": 1, "name": "zg_x_A4C138AF97774BFB"}
    )
    assert not discovery.is_zigbee_module({"p_type": "1", "name": "zg_no_cid"})
    assert not discovery.is_zigbee_module({"p_type": "0", "name": "x_a4c138af97774bfb"})
    assert discovery.cid_from_name("  zg_开合帘电机_A4C1384D4D57AB50  ") == (
        "a4c1384d4d57ab50"
    )
    assert discovery.cid_from_name("a4c138af97774bfb") == "a4c138af97774bfb"
    assert discovery.cid_from_name("a4c138af97774bf") == ""
    assert discovery.cid_from_name(None) == ""
    assert discovery.type_short_label("ZA8_开合帘电机") == "开合帘电机"
    assert discovery.classify_type("窗帘") == "curtain"
    assert discovery.classify_type("ZA8_复合开关") == "light"


def test_zigbee_type_distribution_6_4_2_4():
    mods, err = gwmod.parse_load_modules_data({"modules": LOAD_MODULES})
    assert err is None and len(mods) == 21
    zb = [m for m in mods if discovery.is_zigbee_module(m)]
    assert len(zb) == 14
    assert Counter(discovery.type_short_label(m["type"]) for m in zb) == {
        "四路复合开关": 6,
        "三路复合开关": 2,
        "二路复合开关": 2,
        "开合帘电机": 4,
    }
    assert Counter(discovery.classify_type(m["type"]) for m in zb) == {
        "light": 10,
        "curtain": 4,
    }


async def test_real2_outcome_union_candidates_and_labels(hass):
    from tests.fakes import FakeGateway, FakeTuya

    gw = FakeGateway("gwdev", "192.168.1.2", "key")
    gw.load_modules_data = list(LOAD_MODULES)
    tuya = FakeTuya("gwdev", "192.168.1.2", "key")
    tuya.online_nodes = list(ONLINE2)
    tuya.dps_by_cid = dict(FULL_DPS)

    out = await discovery.async_scan(hass, tuya, gw, devices_33())
    assert out.load_ok is True and out.subdev_ok is True
    assert out.load_attempts == 1 and out.subdev_attempts == 1
    assert out.load_zigbee == 14
    assert len(out.online_cids) == 15
    assert len(out.cids) == 18
    # 并集 = loadModules Zigbee ∪ online ∪ configured
    expected = set(out.online_cids) | set(out.configured_cids) | {
        z["cid"] for z in out.load_zigbee_modules
    }
    assert set(out.cids) == expected and out.cids == sorted(expected)
    # 不在 online 的 3 个 cid（2 个新四路 + sfdd）靠 loadModules 补进来
    for cid in NEW_FOUR + [SFDD_CID]:
        assert cid in out.cids and cid not in out.online_cids
    assert out.failed == {} and out.curtain_no_dp1 == []

    kinds = Counter(c["kind"] for c in out.candidates)
    assert kinds == {"light": 34, "curtain": 4}
    assert len(out.addable) == 12
    assert Counter(c["kind"] for c in out.addable) == {"light": 8, "curtain": 4}
    assert len(out.added) == 26
    assert all(c["kind"] == "light" for c in out.added)
    # 排序：light 前 (cid, int(dp)) → curtain 后 (cid)
    assert out.candidates == sorted(
        out.candidates,
        key=lambda c: (0 if c["kind"] == "light" else 1, c["cid"], int(c["dp"])),
    )
    labels = [discovery.candidate_label(c) for c in out.candidates]
    assert len(set(labels)) == 38
    assert "四路复合开关 a4c138af97774bfb · dp24" in labels
    assert "四路复合开关 a4c1385d4b65544f · dp27" in labels
    assert "开合帘电机 a4c1384d4d57ab50" in labels
    assert all("zg_" not in label for label in labels)
    assert not any("knx" in label.lower() for label in labels)
    assert not any(label.startswith("灯 ") for label in labels)
    assert _issues(out) == ""


# ---------------------------------------------------------------------------
# T-02 / T-20：只用 load_modules_detailed()；解析失败也重试；0 Zigbee 不算失败
# ---------------------------------------------------------------------------
class _DetailedOnlyGateway:
    """Exposes only load_modules_detailed(); load_modules() must not be called."""

    def __init__(self, result):
        self.result = result
        self.detailed_calls = 0
        self.legacy_calls = 0

    def load_modules_detailed(self):
        self.detailed_calls += 1
        return self.result

    def load_modules(self):  # 被扫描调用即失败（design T-02）
        self.legacy_calls += 1
        raise AssertionError("scan must call load_modules_detailed(), not load_modules()")


async def test_scan_uses_load_modules_detailed_not_legacy(hass):
    from tests.fakes import FakeTuya

    gw = _DetailedOnlyGateway((True, discovery_parse(LOAD_MODULES), None))
    tuya = FakeTuya("gwdev", "192.168.1.2", "key")
    tuya.online_nodes = list(ONLINE2)
    tuya.dps_by_cid = dict(FULL_DPS)
    out = await discovery.async_scan(hass, tuya, gw, devices_33())
    assert gw.detailed_calls == 1 and gw.legacy_calls == 0
    assert out.load_ok is True and out.load_attempts == 1
    assert out.load_zigbee == 14
    assert "loadModules 读取失败" not in _issues(out)


def discovery_parse(rows):
    mods, err = gwmod.parse_load_modules_data(list(rows))
    assert err is None
    return mods


async def test_load_modules_parse_failure_is_retried_with_sleep(hass, monkeypatch):
    from tests.fakes import FakeGateway, FakeTuya

    sleeps = _scan_fake_sleep(monkeypatch)
    gw = FakeGateway("gwdev", "192.168.1.2", "key")
    gw.load_modules_data = "definitely-not-json"  # parse → ok=False
    tuya = FakeTuya("gwdev", "192.168.1.2", "key")
    tuya.online_nodes = []

    out = await discovery.async_scan(hass, tuya, gw, [])
    assert out.load_ok is False
    assert out.load_attempts == 3
    assert gw.load_modules_calls == 3
    assert sleeps == [1.5, 1.5]
    assert "无法识别" in (out.load_error or "")
    # 解析失败也不中断：subdev 成功 → 继续（此处无候选 → 由 flow 判 scan_empty）
    assert out.subdev_ok is True
    assert "loadModules 读取失败" in _issues(out)


async def test_load_modules_ok_with_zero_zigbee_is_not_failure(hass):
    from tests.fakes import FakeGateway, FakeTuya

    knx_only = [m for m in LOAD_MODULES if m.get("productType") != "ZIGBEE"]
    assert len(knx_only) == 7
    gw = FakeGateway("gwdev", "192.168.1.2", "key")
    gw.load_modules_data = list(knx_only)
    tuya = FakeTuya("gwdev", "192.168.1.2", "key")
    cid = "a4c1380000abcdef"
    tuya.online_nodes = [{"cid": cid}]
    tuya.dps_by_cid = {cid: {"24": 0, "25": False}}

    out = await discovery.async_scan(hass, tuya, gw, [])
    assert out.load_ok is True and out.load_attempts == 1
    assert out.load_zigbee == 0 and out.load_error is None
    assert [(c["kind"], c["dp"], c["type_label"]) for c in out.candidates] == [
        ("light", "24", None),
        ("light", "25", None),
    ]
    assert "loadModules 读取失败" not in _issues(out)
    assert "无法解析 cid" not in _issues(out)


# ---------------------------------------------------------------------------
# T-19：60 秒预算到点后不应再发起新的源尝试 / cid 读取
# ---------------------------------------------------------------------------
class _Clock:
    def __init__(self, t):
        self.t = t

    def monotonic(self):
        return self.t


async def test_deadline_exhausted_stops_new_source_attempts(hass, monkeypatch):
    """T-19：到 60s 预算后，不应再发起 scan_status 的新 cid 读取。

    每次网关/Tuya 调用按 6s timeout 最坏慢路径的 ~18s（含 post_api 内部重登重试）
    估计：loadModules 3 次失败 = 54s + 2×1.5s = 57s（还在预算内）；
    subdev 第 1 次从 157s 开始、18s 后到 175s > deadline=160 → 之后不应再读 cid。
    """
    from tests.fakes import FakeGateway, FakeTuya

    clock = _Clock(100.0)
    sleeps: list[float] = []

    async def fake_sleep(sec):
        sleeps.append(sec)
        clock.t += sec

    monkeypatch.setattr(discovery, "time", SimpleNamespace(monotonic=clock.monotonic))
    monkeypatch.setattr(discovery, "asyncio", SimpleNamespace(sleep=fake_sleep))

    gw = FakeGateway("gwdev", "192.168.1.2", "key")
    gw.load_modules_data = []

    def slow_load_fail():
        gw.load_modules_calls += 1
        clock.t += 18.0
        return False, [], "loadModules timeout"

    gw.load_modules_detailed = slow_load_fail
    tuya = FakeTuya("gwdev", "192.168.1.2", "key")

    def slow_online_fail():
        tuya.online_calls += 1
        clock.t += 18.0
        return False, [], "subdev_query 无响应"

    tuya.online_nodes_detailed = slow_online_fail
    devices = [
        {"aid": "l1", "name": "灯", "type": "light",
         "cid": "cidX", "dp": "24", "state_dp": "24"}
    ]

    out = await discovery.async_scan(hass, tuya, gw, devices)
    assert out.load_attempts == 3 and out.subdev_attempts == 1
    assert sleeps == [1.5, 1.5]
    assert clock.t == 175.0 > out.started_at + discovery.SCAN_BUDGET
    # T-19：到点后不再发起新 cid 读取（也不应新开 6668 会话）
    assert tuya.scan_status_calls == [], tuya.scan_status_calls


# ---------------------------------------------------------------------------
# C. type 分类互斥 / curtain 缺 dps
# ---------------------------------------------------------------------------
async def test_curtain_never_emits_light_and_relay_ignores_dp1(hass):
    from tests.fakes import FakeGateway, FakeTuya

    cid_c = "a4c13800000000c1"
    cid_l = "a4c13800000000l1".replace("l", "a")
    gw = FakeGateway("gwdev", "192.168.1.2", "key")
    gw.load_modules_data = [
        _zigbee(cid_c, "开合帘电机"),
        _zigbee(cid_l, "ZA8_四路复合开关"),
    ]
    tuya = FakeTuya("gwdev", "192.168.1.2", "key")
    tuya.online_nodes = [{"cid": cid_c}, {"cid": cid_l}]
    tuya.dps_by_cid = {
        cid_c: {"1": "open", "24": True, "25": False},
        cid_l: {"1": True, "24": True, "25": False},
    }

    out = await discovery.async_scan(hass, tuya, gw, [])
    got = [(c["cid"], c["kind"], c["dp"]) for c in out.candidates]
    assert got == [
        (cid_l, "light", "24"),
        (cid_l, "light", "25"),
        (cid_c, "curtain", "1"),
    ]
    assert discovery.candidate_label(out.candidates[2]) == f"开合帘电机 {cid_c}"
    assert discovery.candidate_label(out.candidates[0]) == (
        f"四路复合开关 {cid_l} · dp24"
    )
    assert out.curtain_no_dp1 == []


async def test_curtain_missing_dps_goes_failed_not_candidate(hass):
    from tests.fakes import FakeGateway, FakeTuya

    cid = CURTAIN_CIDS[1]
    gw = FakeGateway("gwdev", "192.168.1.2", "key")
    gw.load_modules_data = [_zigbee(cid, "开合帘电机")]
    tuya = FakeTuya("gwdev", "192.168.1.2", "key")
    tuya.online_nodes = [{"cid": cid}]
    tuya.dps_by_cid = {}  # dps 读不到

    out = await discovery.async_scan(hass, tuya, gw, [])
    assert out.candidates == []
    assert out.curtain_no_dp1 == []
    assert out.failed.get(cid) == discovery.DPS_FAILED
    assert out.timed_out is False
    assert f"dps 读取失败 1 个 cid：{cid}" in _issues(out)


# ---------------------------------------------------------------------------
# D. aid / name 冲突（curtain）与全部唯一
# ---------------------------------------------------------------------------
def test_curtain_aid_case_insensitive_conflicts_and_exhaustive_names():
    cid = CURTAIN_CIDS[0]
    used = {f"CURTAIN_{cid}".lower()}
    a2 = discovery.make_aid(cid, "1", used, kind="curtain")
    a3 = discovery.make_aid(cid, "1", used, kind="curtain")
    assert a2 == f"curtain_{cid}_2" and a3 == f"curtain_{cid}_3"
    assert all(v.AID_RE.match(a) for a in (a2, a3))

    # 真机 12 个候选的默认 name 必须互不相同（size 8+4）
    used_names: set[str] = set()
    names = []
    for c in CURTAIN_CIDS:
        names.append(discovery.make_default_name(
            c, "1", used_names, type_label="开合帘电机", kind="curtain"))
    for cid4 in NEW_FOUR:
        for dp in ("24", "25", "26", "27"):
            names.append(discovery.make_default_name(
                cid4, dp, used_names, type_label="四路复合开关", kind="light"))
    assert len(names) == 12 and len(set(names)) == 12
    assert all(len(n) <= 64 for n in names)
    assert names[0] == f"开合帘电机 {CURTAIN_CIDS[0]}"
    assert names[4] == f"四路复合开关 {NEW_FOUR[0]} · dp24"


# ---------------------------------------------------------------------------
# T-45：normalize_device 不通过 → invalid_selection 且不写
# ---------------------------------------------------------------------------
async def test_scan_select_invalid_normalized_device_is_not_written(hass, fakes, monkeypatch):
    entry = await _setup_real2(hass, fakes)
    fid, result = await _scan_to_result(hass, entry)
    assert result["step_id"] == "scan_result"
    await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "scan_select"}
    )
    before = copy.deepcopy(entry.options["devices"])

    real = v.normalize_device

    def bad(raw, existing):
        if raw.get("type") == "curtain":
            return {}, ["bad curtain"]
        return real(raw, existing)

    monkeypatch.setattr(
        "custom_components.zsh_bridge.config_flow.v.normalize_device", bad
    )
    r = await hass.config_entries.options.async_configure(
        fid, {"channels": ["a4c1384d4d57ab50:1"], "select_all": False}
    )
    assert r["type"] is FlowResultType.FORM
    assert r["step_id"] == "scan_select"
    assert r["errors"]["base"] == "invalid_selection"
    assert entry.options["devices"] == before


# ---------------------------------------------------------------------------
# T-46：同 cid 多 aid 的 warning 仍保留（新四路通道会触发）
# ---------------------------------------------------------------------------
async def test_new_four_way_same_cid_warning_is_logged(hass, fakes, caplog):
    entry = await _setup_real2(hass, fakes)
    fid, result = await _scan_to_result(hass, entry)
    assert result["step_id"] == "scan_result"
    await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "scan_select"}
    )
    caplog.set_level(logging.WARNING, logger="custom_components.zsh_bridge.config_flow")
    r = await hass.config_entries.options.async_configure(
        fid, {"channels": ["a4c1385d4b65544f:24", "a4c1385d4b65544f:25"],
              "select_all": False}
    )
    assert r["type"] is FlowResultType.CREATE_ENTRY
    msgs = [rec.getMessage() for rec in caplog.records]
    assert any("同一 cid 已被 2 个 aid 使用" in m and "a4c1385d4b65544f" in m
               for m in msgs), msgs


# ---------------------------------------------------------------------------
# T-35：added_list 26 行；T-44：scan 后 4 个 curtain 实体细节 + 控制
# ---------------------------------------------------------------------------
async def test_added_list_26_lines_and_scanned_curtain_entities(hass, fakes):
    entry = await _setup_real2(hass, fakes)
    fid, result = await _scan_to_result(hass, entry)
    assert result["step_id"] == "scan_result"
    result = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "scan_select"}
    )
    sp = result["description_placeholders"]
    lines = sp["added_list"].splitlines()
    assert len(lines) == 26
    assert all(line.startswith("- ") and " → " in line and "（" in line
               for line in lines)
    assert all("开合帘" not in line for line in lines)
    assert (
        f"二路复合开关 {SFDD_CID} · dp24 → 灯 {SFDD_CID} · dp24"
        f"（light_{SFDD_CID}_24）" in sp["added_list"]
    )
    assert "二路复合开关 " + SFDD_CID + " · dp25 → sfdd灯（sfdd_deng）" in sp["added_list"]

    result = await hass.config_entries.options.async_configure(
        fid, {"channels": [], "select_all": True}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    ents = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    covers = [e for e in ents if e.domain == "cover"]
    assert len(covers) == 4
    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)
    cover_ids = {e.unique_id: e for e in covers}
    assert set(cover_ids) == {
        f"{entry.entry_id}_curtain_{cid}" for cid in CURTAIN_CIDS
    }
    for uid, e in cover_ids.items():
        aid = uid.split("_", 1)[1]
        cid = aid.removeprefix("curtain_")
        st = hass.states.get(e.entity_id)
        assert st is not None
        assert st.attributes["device_class"] == "curtain"
        features = CoverEntityFeature(st.attributes["supported_features"])
        assert features & CoverEntityFeature.OPEN
        assert features & CoverEntityFeature.CLOSE
        assert features & CoverEntityFeature.STOP
        assert not (features & CoverEntityFeature.SET_POSITION)
        assert st.attributes.get("current_position") is None
        assert st.attributes["friendly_name"] == f"开合帘电机 {cid}"
        dev = dev_reg.async_get(e.device_id)
        assert dev is not None and dev.name == f"开合帘电机 {cid}"
        assert dev.model == "窗帘" and dev.manufacturer == "智好生活"
        assert dev.identifiers == {(DOMAIN, f"{entry.entry_id}_{aid}")}
        assert dev.via_device_id is None
        assert ent_reg.async_get(e.entity_id).unique_id == f"{entry.entry_id}_{aid}"
    assert all(
        d.via_device_id is None
        for d in dr.async_entries_for_config_entry(dev_reg, entry.entry_id)
    )
    assert not any(
        d.identifiers == {(DOMAIN, f"{entry.entry_id}_gateway")}
        for d in dr.async_entries_for_config_entry(dev_reg, entry.entry_id)
    )

    # 4 个新 curtain 在 reload 后可控（state_dp=1 的 open/close/stop）
    rt = entry.runtime_data
    tuya = rt.tuya
    cid = CURTAIN_CIDS[0]
    cover_ent = cover_ids[f"{entry.entry_id}_curtain_{cid}"]
    tuya.dps_by_cid[cid] = {"1": "open"}
    await rt.tuya_coord.async_refresh()
    assert hass.states.get(cover_ent.entity_id).state == "open"
    await hass.services.async_call(
        "cover", "close_cover", {"entity_id": cover_ent.entity_id}, blocking=True
    )
    assert tuya.set_calls[-1] == (cid, "1", "close")
    assert hass.states.get(cover_ent.entity_id).state == "closed"
    await hass.services.async_call(
        "cover", "stop_cover", {"entity_id": cover_ent.entity_id}, blocking=True
    )
    assert tuya.set_calls[-1] == (cid, "1", "stop")
    assert hass.states.get(cover_ent.entity_id).state == "closed"
    await hass.services.async_call(
        "cover", "open_cover", {"entity_id": cover_ent.entity_id}, blocking=True
    )
    assert hass.states.get(cover_ent.entity_id).state == "open"


# ---------------------------------------------------------------------------
# T-49：全加后重扫 → scan_all_added + 精确计数；T-41/42/50 无重复
# ---------------------------------------------------------------------------
async def test_after_all_added_rescan_counts_and_no_duplicates(hass, fakes):
    entry = await _setup_real2(hass, fakes)
    fid, result = await _scan_to_result(hass, entry)
    assert result["step_id"] == "scan_result"
    await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "scan_select"}
    )
    r = await hass.config_entries.options.async_configure(
        fid, {"channels": [], "select_all": True}
    )
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    devs = entry.options["devices"]
    assert len(devs) == 45
    # 无重复 aid / 无重复 (cid,dp) light / curtain 一 cid 一条
    assert len({d["aid"].lower() for d in devs}) == 45
    light_pairs = [(d["cid"], d["dp"]) for d in devs if d.get("type") == "light"]
    assert len(light_pairs) == len(set(light_pairs)) == 34
    curtain_cids = [d["cid"] for d in devs if d.get("type") == "curtain"]
    assert len(curtain_cids) == len(set(curtain_cids)) == 4
    for d in devs[33:]:
        assert set(d) == {"aid", "name", "type", "cid", "dp", "state_dp"}
        assert v.AID_RE.match(d["aid"])

    FakeGateway, FakeTuya = fakes
    _arm(FakeGateway, FakeTuya)
    fid2, result = await _scan_to_result(hass, entry)
    assert result["step_id"] == "scan_all_added"
    ph = result["description_placeholders"]
    assert ph["light_total"] == "34"
    assert ph["curtain_total"] == "4"
    assert ph["added"] == "38"
    assert "scan_select" not in result["menu_options"]
    assert set(result["menu_options"]) == {"scan", "init"}

    # 直接看 summarize：light_added=34 / curtain_added=4 / addable=0
    rt = entry.runtime_data
    out = await discovery.async_scan(hass, rt.tuya, rt.gateway, devs)
    s = discovery.summarize(out.candidates, devs)
    assert s["light_added"] == 34 and s["curtain_added"] == 4
    assert s["light_addable"] == 0 and s["curtain_addable"] == 0
    assert not s["addable"]


# ---------------------------------------------------------------------------
# T-51 / T-52：scan2 新增占位符 / 菜单文案 / 三文件一致
# ---------------------------------------------------------------------------
def test_scan2_translations_placeholders_and_menu_text():
    zh = json.loads((COMP / "translations" / "zh-Hans.json").read_text())
    en = json.loads((COMP / "translations" / "en.json").read_text())
    strings = json.loads((COMP / "strings.json").read_text())
    assert strings == en

    def ph(text):
        return set(re.findall(r"\{(\w+)\}", text))

    zsteps = zh["options"]["step"]
    esteps = en["options"]["step"]
    ssteps = strings["options"]["step"]
    assert ph(zsteps["scan_result"]["description"]) == {
        "load_zigbee", "online", "cids", "configured",
        "light_total", "light_addable", "light_added",
        "curtain_total", "curtain_addable", "curtain_added", "issues",
    }
    assert ph(zsteps["scan_result"]["description"]) == ph(esteps["scan_result"]["description"]
                                                         ) == ph(ssteps["scan_result"]["description"])
    assert ph(zsteps["scan_select"]["description"]) == {"light_addable",
                                                         "curtain_addable",
                                                         "added", "issues",
                                                         "added_list"}
    assert ph(zsteps["scan_select"]["description"]) == ph(esteps["scan_select"]["description"])
    assert zsteps["scan_result"]["menu_options"]["scan_select"] == "选择要添加的灯 / 窗帘…"
    assert "curtain" in esteps["scan_result"]["menu_options"]["scan_select"].lower()
    assert "light" in esteps["scan_result"]["menu_options"]["scan_select"].lower()
    assert ph(zsteps["scan_all_added"]["description"]) == {
        "light_total", "curtain_total", "added", "issues"}
    assert ph(esteps["scan_all_added"]["description"]) == {
        "light_total", "curtain_total", "added", "issues"}
    assert "loadModules" in zsteps["scan_result"]["description"]
    assert "开合帘电机" in zsteps["scan_result"]["description"]
    assert "开合帘电机" in zsteps["scan_select"]["description"]
    assert "扫描了 {cids} 个 cid" in zsteps["scan_empty"]["description"]
    assert "已重试" not in zsteps["scan_result"]["description"]  # 由 issues 动态给


# ---------------------------------------------------------------------------
# T-54：54 条 T 与 59 条 S 契约计数；旧文仅按 Chief 指令加一行 design-scan2 链接
# ---------------------------------------------------------------------------
def test_scan2_contract_static_and_doc_link():
    scan2 = (ROOT / "docs" / "design-scan2.md").read_text()
    assert len(re.findall(r"^- \[ \] \*\*T-", scan2, re.M)) == 54
    old = (ROOT / "docs" / "design-discovery.md").read_text()
    assert len(re.findall(r"^- \[ \] \*\*S-", old, re.M)) == 59
    # 旧 59 条仍在；只多了 Chief 要求的一行增量链接（T-54 字面「未被改」的授权例外）
    link_lines = [ln for ln in old.splitlines() if "design-scan2.md" in ln]
    assert len(link_lines) == 1
    manifest = json.loads((COMP / "manifest.json").read_text())
    assert manifest["requirements"] == ["tinytuya==1.22.0"]
    blob = (COMP / "discovery.py").read_text()
    for needle in ("query_knx", "control_knx", "set_dp", "paho", "bemfa"):
        assert needle not in blob
    assert "load_modules_detailed" in blob


# ---------------------------------------------------------------------------
# T-16 / T-24：loadModules 全失败后没有 type → 不出 curtain 候选、已有 33 不动
# ---------------------------------------------------------------------------
async def test_load_modules_fail_with_33_devices_no_curtain_and_all_added(
    hass, fakes, monkeypatch
):
    entry = await _setup_real2(hass, fakes)
    before = copy.deepcopy(entry.options["devices"])
    FakeGateway = fakes[0]
    FakeGateway.instances[-1].load_modules_always_fail = True
    _scan_fake_sleep(monkeypatch)

    fid, result = await _scan_to_result(hass, entry)
    assert result["step_id"] == "scan_all_added"
    ph = result["description_placeholders"]
    assert ph["light_total"] == "26"
    assert ph["curtain_total"] == "0"
    assert ph["added"] == "26"
    assert "loadModules 读取失败" in ph["issues"]
    assert "已重试 3 次" in ph["issues"]
    assert entry.options["devices"] == before
    assert set(result["menu_options"]) == {"scan", "init"}
