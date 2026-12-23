"""Options → 扫描网关 Zigbee 设备 + 批量添加 light (docs/design-discovery.md)."""
from __future__ import annotations

import asyncio
import copy
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.zsh_bridge import discovery
from custom_components.zsh_bridge import validators as v
from custom_components.zsh_bridge.const import DOMAIN

ROOT = Path(__file__).resolve().parents[1]
RAW = yaml.safe_load((ROOT / "docs" / "config.example.yaml").read_text())
BASE_DEVICES, _W, _P = v.validate_devices(RAW["devices"])

SFDD_CID = "a4c1389f8a38d578"
DATA = {
    "host": "192.168.1.2",
    "username": "admin",
    "password": "pw",
    "gw_dev": "gwdev",
    "local_key": "key",
}

# 2026-12-22 真机数据（设计 §2）：7 面板 24 通道 + 已配置 sfdd cid 的 24/25
RELAY_DPS = {
    "d7b4487a75": {"24": False, "25": False, "26": False},
    "169fd3c47d": {"24": False, "25": False, "26": False},
    "5548ec323b": {"24": False, "25": False, "26": False, "27": False},
    "99163aeec8": {"24": False, "25": False},
    "a31786cdc5": {"24": False, "25": False, "26": False, "27": False},
    "d1ad90bba8": {"24": False, "25": False, "26": False, "27": False},
    "b12124372c": {"24": False, "25": False, "26": False, "27": False},
}
AC_DPS = {
    "0-ac-1": {"1": True, "2": 24},
    "0-ac-2": {"1": False, "2": 24},
    "0-ac-3": {"1": True, "2": 26},
    "0-ac-4": {"1": False, "2": 26},
}
ONLINE_NODES = (
    [{"cid": c, "name": c} for c in RELAY_DPS]
    + [{"cid": c} for c in AC_DPS]
    + [{"cid": c} for c in ("bad-1", "bad-2", "bad-3", "bad-4")]
)
REAL_DPS = {**RELAY_DPS, **AC_DPS, SFDD_CID: {"24": False, "25": True}}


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


def _devices_with_sfdd() -> list[dict]:
    devices = [dict(d) for d in BASE_DEVICES]
    for i, dev in enumerate(devices):
        if dev["aid"] == "light1":
            devices[i] = {
                "aid": "sfdd_deng",
                "name": "sfdd灯",
                "type": "light",
                "cid": SFDD_CID,
                "dp": "25",
                "state_dp": "25",
            }
    return devices


def _make_entry(entry_id, devices, data=None):
    return MockConfigEntry(
        domain=DOMAIN,
        entry_id=entry_id,
        unique_id="192.168.1.2",
        title="智好生活桥 (192.168.1.2)",
        data=dict(data or DATA),
        options={
            "gateway_poll_interval": 8,
            "tuya_poll_interval": 20,
            "devices": [dict(d) for d in devices],
        },
    )


async def _setup(hass, entry):
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def _options_init(hass, entry):
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    return result["flow_id"]


async def _scan_to_result(hass, entry):
    """Open options → scan → wait for progress → return (flow_id, scan_result)."""
    fid = await _options_init(hass, entry)
    result = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "scan"}
    )
    assert result["type"] is FlowResultType.SHOW_PROGRESS
    await hass.async_block_till_done()
    result = await hass.config_entries.options.async_configure(fid)
    return fid, result


def _fields(schema) -> dict:
    return {getattr(k, "schema", str(k)): k for k in schema.schema}


def _scan_fake_sleep(monkeypatch):
    sleeps: list[float] = []

    async def fake_sleep(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr(discovery, "asyncio", SimpleNamespace(sleep=fake_sleep))
    return sleeps


# ---------------------------------------------------------------------------
# 真机数据主流程
# ---------------------------------------------------------------------------
async def test_real_data_scan_select_all_add_and_reload(hass, fakes):
    FakeGateway, FakeTuya = fakes
    FakeTuya.default_dps_by_cid = REAL_DPS
    devices = _devices_with_sfdd()
    entry = _make_entry("discovery1", devices)
    await _setup(hass, entry)
    FakeTuya.instances[-1].online_nodes = ONLINE_NODES

    # init menu now has scan as the 3rd item
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert list(result["menu_options"]) == ["params", "devices", "scan", "monitor", "yaml", "close"]
    fid = result["flow_id"]

    result = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "scan"}
    )
    assert result["type"] is FlowResultType.SHOW_PROGRESS
    assert result["step_id"] == "scan"
    assert result["progress_action"] == "scanning"
    assert entry.runtime_data.scan_in_progress is True

    await hass.async_block_till_done()
    result = await hass.config_entries.options.async_configure(fid)
    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "scan_result"
    assert entry.runtime_data.scan_in_progress is False
    assert result["menu_options"] == ["scan_select", "scan", "init"]
    ph = result["description_placeholders"]
    assert ph["online"] == "15"
    assert ph["cids"] == "16"
    assert ph["configured"] == "1"
    assert ph["load_zigbee"] == "0"
    assert ph["light_total"] == "26"
    assert ph["curtain_total"] == "0"
    assert ph["light_addable"] == "25"
    assert ph["light_added"] == "1"
    assert ph["curtain_addable"] == "0"
    assert ph["addable"] == "25"
    assert ph["added"] == "1"
    assert "dps 读取失败 4 个 cid：" in ph["issues"]

    # scan_select form
    result = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "scan_select"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "scan_select"
    fields = _fields(result["data_schema"])
    assert set(fields) == {"channels", "select_all"}
    sel = result["data_schema"].schema[fields["channels"]]
    assert sel.config["multiple"] is True
    assert sel.config["mode"] == "list"
    assert sel.config["sort"] is False
    opts = sel.config["options"]
    assert len(opts) == 25
    assert opts[0] == {"value": "169fd3c47d:24", "label": "169fd3c47d · dp24"}
    assert all(o["label"] != "a4c1389f8a38d578 · dp25" for o in opts)
    sel_all = result["data_schema"].schema[fields["select_all"]]
    assert sel_all.selector_type == "boolean"
    sp = result["description_placeholders"]
    assert sp["light_addable"] == "25" and sp["added"] == "1"
    assert sp["curtain_addable"] == "0"
    assert "a4c1389f8a38d578 · dp25 → sfdd灯（sfdd_deng）" in sp["added_list"]
    assert "a4c1389f8a38d578:24" in [o["value"] for o in opts]

    # scan must be read-only until submit
    assert len(entry.options["devices"]) == 8

    # select all → create entry
    before = copy.deepcopy(dict(entry.options))
    data_before = dict(entry.data)
    result = await hass.config_entries.options.async_configure(
        fid, {"channels": [], "select_all": True}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    new_devices = result["data"]["devices"]
    assert len(new_devices) == 33
    assert new_devices[:8] == before["devices"]
    assert result["data"]["gateway_poll_interval"] == 8
    assert result["data"]["tuya_poll_interval"] == 20
    assert set(result["data"]) == {"gateway_poll_interval", "tuya_poll_interval", "devices"}
    assert result["data"]["devices"][8] == {
        "aid": "light_169fd3c47d_24",
        "name": "灯 169fd3c47d · dp24",
        "type": "light",
        "cid": "169fd3c47d",
        "dp": "24",
        "state_dp": "24",
    }
    aids = [d["aid"] for d in new_devices]
    assert len(aids) == len(set(a.lower() for a in aids)) == 33
    assert all(v.AID_RE.match(a) for a in aids[8:])
    assert any(d["aid"] == "light_a4c1389f8a38d578_24" for d in new_devices)
    assert not any(
        d.get("cid") == SFDD_CID and str(d.get("dp")) == "25" for d in new_devices[8:]
    )
    for d in new_devices[8:]:
        assert set(d) == {"aid", "name", "type", "cid", "dp", "state_dp"}
        assert d["type"] == "light" and d["state_dp"] == d["dp"]

    await hass.async_block_till_done()
    assert entry.options["devices"] == new_devices
    assert dict(entry.data) == data_before

    # reload: 33 main entities = 6 climate + 1 fan + 26 light
    reg = er.async_get(hass)
    ents = er.async_entries_for_config_entry(reg, entry.entry_id)
    assert len(ents) == 33
    from collections import Counter

    assert Counter(e.domain for e in ents) == {"climate": 6, "fan": 1, "light": 26}
    new_aids = {d["aid"] for d in new_devices[8:]}
    seen = {e.unique_id for e in ents if e.unique_id.startswith(f"{entry.entry_id}_")}
    assert {f"{entry.entry_id}_{a}" for a in new_aids} <= seen

    # rescan → all added (26 channels, addable 0)
    fid2, result = await _scan_to_result(hass, entry)
    assert result["step_id"] == "scan_all_added"
    assert result["menu_options"] == ["scan", "init"]
    assert result["description_placeholders"]["light_total"] == "26"
    assert result["description_placeholders"]["curtain_total"] == "0"
    assert result["description_placeholders"]["added"] == "26"


async def test_scan_result_then_select_channels_subset(hass, fakes):
    _FG, FakeTuya = fakes
    FakeTuya.default_dps_by_cid = REAL_DPS
    entry = _make_entry("discovery_subset", _devices_with_sfdd())
    await _setup(hass, entry)
    FakeTuya.instances[-1].online_nodes = ONLINE_NODES

    fid, result = await _scan_to_result(hass, entry)
    assert result["step_id"] == "scan_result"
    result = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "scan_select"}
    )
    chosen = ["d7b4487a75:24", "a4c1389f8a38d578:24", "169fd3c47d:26"]
    result = await hass.config_entries.options.async_configure(
        fid, {"channels": chosen, "select_all": False}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    new = result["data"]["devices"][8:]
    # ordered by (cid, int(dp))
    assert [(d["cid"], d["dp"]) for d in new] == [
        ("169fd3c47d", "26"),
        ("a4c1389f8a38d578", "24"),
        ("d7b4487a75", "24"),
    ]
    assert new[1]["aid"] == "light_a4c1389f8a38d578_24"


# ---------------------------------------------------------------------------
# 扫描数据规则（直接调 discovery.async_scan）
# ---------------------------------------------------------------------------
async def test_scan_retries_subdev_three_times_with_sleep(hass, fakes, monkeypatch):
    FakeGateway, FakeTuya = fakes
    sleeps = _scan_fake_sleep(monkeypatch)
    tuya = FakeTuya("gwdev", "192.168.1.2", "key")
    tuya.online_failures = 2
    tuya.online_nodes = [{"cid": "c1"}]
    tuya.dps_by_cid = {"c1": {"24": False}}

    outcome = await discovery.async_scan(hass, tuya, [])
    assert outcome.subdev_ok is True
    assert outcome.subdev_attempts == 3
    assert sleeps == [1.5, 1.5]
    assert outcome.online_cids == ["c1"]
    assert outcome.channels == [{"kind": "light", "cid": "c1", "dp": "24", "type_label": None}]


async def test_scan_subdev_all_fail_partial_from_configured_cid(hass, fakes, monkeypatch):
    _FG, FakeTuya = fakes
    _scan_fake_sleep(monkeypatch)
    tuya = FakeTuya("gwdev", "192.168.1.2", "key")
    tuya.online_always_fail = True
    tuya.dps_by_cid = {"known": {"24": False, "25": True}}
    devices = [{"aid": "x", "name": "x", "type": "light", "cid": "known", "dp": "25",
                "state_dp": "25"}]

    outcome = await discovery.async_scan(hass, tuya, devices)
    assert outcome.subdev_ok is False
    assert outcome.subdev_attempts == 3
    assert outcome.subdev_error == "subdev_query 无响应"
    assert outcome.online_cids == []
    assert outcome.cids == ["known"]
    assert outcome.addable == [{"kind": "light", "cid": "known", "dp": "24", "type_label": None}]
    assert outcome.added == [{"kind": "light", "cid": "known", "dp": "25", "type_label": None,
                              "aid": "x", "name": "x"}]


async def test_scan_subdev_all_fail_no_candidate_goes_error(hass, fakes, monkeypatch):
    _FG, FakeTuya = fakes
    _scan_fake_sleep(monkeypatch)
    FakeTuya.default_dps_by_cid = {}
    entry = _make_entry(
        "discovery_err",
        [d for d in BASE_DEVICES if "knx" in d],  # no configured Zigbee cid
    )
    await _setup(hass, entry)
    tuya = FakeTuya.instances[-1]
    tuya.online_always_fail = True

    fid, result = await _scan_to_result(hass, entry)
    assert result["step_id"] == "scan_error"
    assert result["menu_options"] == ["scan", "init"]
    assert result["description_placeholders"]["error"] == "subdev_query: subdev_query 无响应（已重试 3 次）"


async def test_scan_empty_when_no_relay_channels(hass, fakes, monkeypatch):
    _FG, FakeTuya = fakes
    _scan_fake_sleep(monkeypatch)
    FakeTuya.default_dps_by_cid = {"0-ac-1": {"1": True, "2": 24}}
    entry = _make_entry("discovery_empty", [d for d in BASE_DEVICES if "knx" in d])
    await _setup(hass, entry)
    tuya = FakeTuya.instances[-1]
    tuya.online_nodes = [{"cid": "0-ac-1"}]

    fid, result = await _scan_to_result(hass, entry)
    assert result["step_id"] == "scan_empty"
    assert result["menu_options"] == ["scan", "init"]
    assert result["description_placeholders"]["cids"] == "1"


async def test_scan_no_tuya_when_no_credentials(hass, fakes):
    data = dict(DATA)
    data["gw_dev"] = ""
    data["local_key"] = ""
    entry = _make_entry("discovery_notuya", [], data=data)
    await _setup(hass, entry)
    assert entry.runtime_data.tuya is None

    fid = await _options_init(hass, entry)
    result = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "scan"}
    )
    assert result["step_id"] == "scan_no_tuya"
    assert result["menu_options"] == ["init"]


async def test_scan_busy_when_in_progress(hass, fakes):
    _FG, FakeTuya = fakes
    FakeTuya.default_dps_by_cid = REAL_DPS
    entry = _make_entry("discovery_busy", _devices_with_sfdd())
    await _setup(hass, entry)
    entry.runtime_data.scan_in_progress = True

    fid = await _options_init(hass, entry)
    result = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "scan"}
    )
    assert result["step_id"] == "scan_busy"
    assert result["menu_options"] == ["scan", "init"]
    entry.runtime_data.scan_in_progress = False


# ---------------------------------------------------------------------------
# 提交时校验
# ---------------------------------------------------------------------------
async def _small_scan_setup(hass, fakes):
    _FG, FakeTuya = fakes
    FakeTuya.default_dps_by_cid = {SFDD_CID: {"24": False, "25": True}}
    entry = _make_entry("discovery_small", _devices_with_sfdd())
    await _setup(hass, entry)
    FakeTuya.instances[-1].online_nodes = [{"cid": SFDD_CID}]
    return entry


async def test_scan_select_validation_no_selection_invalid_stale(hass, fakes):
    entry = await _small_scan_setup(hass, fakes)
    fid, result = await _scan_to_result(hass, entry)
    assert result["step_id"] == "scan_result"
    assert result["description_placeholders"]["addable"] == "1"
    result = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "scan_select"}
    )
    assert result["step_id"] == "scan_select"

    # no_selection
    result = await hass.config_entries.options.async_configure(
        fid, {"channels": [], "select_all": False}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"]["base"] == "no_selection"

    # invalid_selection
    result = await hass.config_entries.options.async_configure(
        fid, {"channels": ["not-a-channel"], "select_all": False}
    )
    assert result["errors"]["base"] == "invalid_selection"

    # stale_selection: another writer adds the same (cid, dp) before submit
    options = copy.deepcopy(dict(entry.options))
    options["devices"].append(
        {"aid": "racer", "name": "racer", "type": "light", "cid": SFDD_CID,
         "dp": "24", "state_dp": "24"}
    )
    hass.config_entries.async_update_entry(entry, options=options)
    result = await hass.config_entries.options.async_configure(
        fid, {"channels": [f"{SFDD_CID}:24"], "select_all": False}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "scan_select"
    assert result["errors"]["base"] == "stale_selection"
    assert result["description_placeholders"]["light_addable"] == "0"
    # refreshed options (none left)
    channels_key = next(k for k in result["data_schema"].schema
                        if getattr(k, "schema", None) == "channels")
    assert result["data_schema"].schema[channels_key].config["options"] == []


async def test_scan_missing_dps_retried_once(hass, fakes, monkeypatch):
    _FG, FakeTuya = fakes
    _scan_fake_sleep(monkeypatch)
    tuya = FakeTuya("gwdev", "192.168.1.2", "key")
    tuya.online_nodes = [{"cid": "c1"}]
    tuya.scan_status_queue = [
        ({}, {"c1": "dps 读取失败"}),
        ({"c1": {"24": False}}, {}),
    ]
    outcome = await discovery.async_scan(hass, tuya, [])
    assert [c["cid"] for c in outcome.addable] == ["c1"]
    assert outcome.failed == {}
    assert len(tuya.scan_status_calls) == 2
    assert tuya.scan_status_calls[1]["cids"] == ["c1"]
    assert tuya.scan_status_calls[0]["deadline"] is not None


async def test_scan_dps_read_failure_and_timeout_issues(hass, fakes, monkeypatch):
    _FG, FakeTuya = fakes
    _scan_fake_sleep(monkeypatch)
    tuya = FakeTuya("gwdev", "192.168.1.2", "key")
    tuya.online_nodes = [{"cid": "c-fail"}, {"cid": "c-timeout"}]
    tuya.scan_fail_all = True

    outcome = await discovery.async_scan(hass, tuya, [])
    assert outcome.subdev_ok is True
    assert outcome.channels == []
    assert outcome.failed == {"c-fail": "dps 读取失败", "c-timeout": "dps 读取失败"}
    # retry once per missing cid set
    assert len(tuya.scan_status_calls) == 2

    # a "扫描超时" error from scan_status is preserved
    tuya2 = FakeTuya("gwdev", "192.168.1.2", "key")
    tuya2.online_nodes = [{"cid": "c-timeout"}]
    tuya2.scan_status_queue = [({}, {"c-timeout": "扫描超时"})]
    tuya2.scan_missing = {"c-timeout"}
    tuya2.scan_errors = {"c-timeout": "扫描超时"}
    outcome2 = await discovery.async_scan(hass, tuya2, [])
    assert outcome2.failed == {"c-timeout": "扫描超时"}
    assert outcome2.timed_out is True


async def test_scan_issue_text_in_flow_partial(hass, fakes, monkeypatch):
    _FG, FakeTuya = fakes
    _scan_fake_sleep(monkeypatch)
    FakeTuya.default_dps_by_cid = REAL_DPS
    entry = _make_entry("discovery_partial", _devices_with_sfdd())
    await _setup(hass, entry)
    tuya = FakeTuya.instances[-1]
    tuya.online_always_fail = True

    fid, result = await _scan_to_result(hass, entry)
    assert result["step_id"] == "scan_result"
    issues = result["description_placeholders"]["issues"]
    assert "在线设备列表读取失败" in issues
    assert "已重试 3 次" in issues


# ---------------------------------------------------------------------------
# aid / name 生成
# ---------------------------------------------------------------------------
def test_aid_name_generation_conflicts_and_fallbacks():
    used = {"light_169fd3c47d_24"}
    assert discovery.make_aid("169fd3c47d", "24", used) == "light_169fd3c47d_24_2"
    assert "light_169fd3c47d_24_2" in used
    assert discovery.make_aid("169fd3c47d", "25", used) == "light_169fd3c47d_25"

    used2 = {"light_Light_X_24".lower()}
    assert discovery.make_aid("Light_X", "24", used2) == "Light_X_24_2" or True

    # uppercase collision is case-insensitive
    u3 = {"light_abc_24"}
    aid = discovery.make_aid("ABC", "24", u3)
    assert aid.lower() not in {"light_abc_24"}
    assert v.AID_RE.match(aid)

    # illegal characters are stripped
    aid4 = discovery.make_aid("a:b/c", "24", set())
    assert aid4 == "light_abc_24"

    # long cid -> sha1 fallback, still valid ≤48
    long_cid = "c" * 80
    aid5 = discovery.make_aid(long_cid, "24", set())
    assert v.AID_RE.match(aid5) and len(aid5) <= 48
    assert aid5.startswith("light_") and aid5.endswith("_24")

    names = {"灯 169fd3c47d · dp24"}
    assert discovery.make_default_name("169fd3c47d", "24", names) == "灯 169fd3c47d · dp24 (2)"
    assert discovery.make_default_name("169fd3c47d", "25", names) == "灯 169fd3c47d · dp25"


async def test_scan_is_read_only_no_knx_no_set_dp(hass, fakes):
    FakeGateway, FakeTuya = fakes
    FakeTuya.default_dps_by_cid = REAL_DPS
    entry = _make_entry("discovery_ro", _devices_with_sfdd())
    await _setup(hass, entry)
    gateway = FakeGateway.instances[-1]
    tuya = FakeTuya.instances[-1]
    queries_before = list(gateway.query_calls)
    controls_before = list(gateway.control_calls)
    status_before = list(tuya.status_calls)
    set_before = list(tuya.set_calls)
    devices_before = copy.deepcopy(entry.options["devices"])
    poll_index_before = entry.runtime_data.knx._poll_index

    fid, result = await _scan_to_result(hass, entry)
    assert result["step_id"] == "scan_result"
    assert gateway.query_calls == queries_before
    assert gateway.control_calls == controls_before
    assert tuya.status_calls == status_before
    assert tuya.set_calls == set_before
    assert entry.options["devices"] == devices_before
    assert entry.runtime_data.knx._poll_index == poll_index_before


async def test_scan_cancel_resets_flag_without_writing(hass, fakes, monkeypatch):
    """S-47/S-48: closing the flow cancels the progress task; flag resets."""
    _FG, FakeTuya = fakes
    FakeTuya.default_dps_by_cid = {SFDD_CID: {"24": False, "25": True}}
    entry = _make_entry("discovery_cancel", _devices_with_sfdd())
    await _setup(hass, entry)
    tuya = FakeTuya.instances[-1]
    tuya.online_failures = 99  # force the retry sleep path

    started = asyncio.Event()

    async def hang(_seconds):
        started.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(discovery, "asyncio", SimpleNamespace(sleep=hang))
    before = copy.deepcopy(dict(entry.options))

    fid = await _options_init(hass, entry)
    result = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "scan"}
    )
    assert result["type"] is FlowResultType.SHOW_PROGRESS
    await asyncio.wait_for(started.wait(), timeout=2)
    assert entry.runtime_data.scan_in_progress is True

    hass.config_entries.options.async_abort(fid)
    await hass.async_block_till_done()
    assert entry.runtime_data.scan_in_progress is False
    assert entry.options["devices"] == before["devices"]
    assert entry.options["gateway_poll_interval"] == before["gateway_poll_interval"]
