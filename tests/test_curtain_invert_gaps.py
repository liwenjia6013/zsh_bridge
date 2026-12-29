"""桥测独立补测：窗帘「开合反向」invert（docs/design-curtain-invert.md, U-01…U-48）。"""
from __future__ import annotations

import copy

import pytest
import yaml
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er

from custom_components.zsh_bridge import monitor
from custom_components.zsh_bridge import validators as v
from custom_components.zsh_bridge.const import device_transport
from custom_components.zsh_bridge.coordinator import normalize_tuya_value
from tests.test_curtain_invert import (
    CURTAIN_A,
    CURTAIN_B,
    _cover_obj,
    _curtain_raw,
    _dev,
    _edit_values,
    _fields,
    _open_edit,
    _reg_ent,
)
from tests.test_discovery_flow import _make_entry, _options_init, _setup
from tests.test_discovery2_flow import FULL_DPS
from tests.test_monitor_flow import _setup_monitor_entry, devices_45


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


# ---------------------------------------------------------------------------
# U-17：invert 字段只看 type，不看 transport（KNX curtain 也有）
# ---------------------------------------------------------------------------
def test_knx_curtain_schema_shows_invert_by_type_not_transport():
    from custom_components.zsh_bridge.config_flow import ZshBridgeOptionsFlow

    flow = object.__new__(ZshBridgeOptionsFlow)
    flow._draft_type = None
    flow._draft_name = None
    knx_curtain = {
        "aid": "kc1", "name": "KNX帘", "type": "curtain", "module": "255",
        "state_dp": "1", "knx": {"1": {"addr": "12/1/0", "type": 0}},
        "invert": True,
    }
    schema = flow._device_schema(knx_curtain, "knx")
    keys = [getattr(k, "schema", str(k)) for k in schema.schema]
    assert "invert" in keys
    marker = next(k for k in schema.schema if getattr(k, "schema", None) == "invert")
    assert marker.default() is True
    assert keys.index("invert") < keys.index("delete_device")

    knx_ac = dict(knx_curtain, aid="ka1", type="ac", invert=True)
    keys_ac = [getattr(k, "schema", str(k)) for k in flow._device_schema(knx_ac, "knx").schema]
    assert "invert" not in keys_ac

    # Zigbee curtain without invert → checkbox default False
    tuya_curtain = _curtain_raw("tc1", "cid-x")
    schema2 = flow._device_schema(tuya_curtain, "tuya")
    m2 = next(k for k in schema2.schema if getattr(k, "schema", None) == "invert")
    assert m2.default() is False


# ---------------------------------------------------------------------------
# U-10：旧 options 无 invert 加载后原样（不迁移/不写回）
# ---------------------------------------------------------------------------
async def test_old_options_without_invert_are_not_migrated_on_load(hass, fakes):
    entry = await _setup_monitor_entry(hass, fakes, "cinv-old")
    # 旧的 45 台 dict 原样，没有因为 setup 自动补 invert: false
    assert entry.options["devices"] == devices_45()
    assert all("invert" not in d for d in entry.options["devices"])
    assert "invert" not in entry.options and "invert" not in (entry.data or {})
    assert all("invert" not in d for d in entry.data.get("devices", []) or [])

    cur = next(d for d in entry.options["devices"] if d["type"] == "curtain")
    ent = _reg_ent(hass, entry, cur["aid"])
    assert hass.states.get(ent.entity_id).state == "open"  # 缺省=关（旧行为）


# ---------------------------------------------------------------------------
# U-22/U-25：改 name + invert 同次保存，只动该条 device；entry.data 不变
# ---------------------------------------------------------------------------
async def test_edit_name_and_invert_saves_only_that_device_and_data_unchanged(
    hass, fakes
):
    entry = await _setup_monitor_entry(hass, fakes, "cinv-name-invert")
    curtains = [d for d in entry.options["devices"] if d["type"] == "curtain"]
    target = curtains[0]
    before_devices = copy.deepcopy(entry.options["devices"])
    before_data = copy.deepcopy(dict(entry.data))
    before_opts_keys = set(entry.options)

    fid, form = await _open_edit(hass, entry, target["aid"])
    assert "invert" in _fields(form)
    r = await hass.config_entries.options.async_configure(
        fid, _edit_values(target, name="反向帘-新名", invert=True)
    )
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    after = _dev(entry, target["aid"])
    assert after["name"] == "反向帘-新名"
    assert after["invert"] is True
    # 其它 44 条原样，且只有目标一条多出 invert
    assert entry.options["devices"] == [
        after if d["aid"] == target["aid"] else d for d in before_devices
    ]
    assert sum(1 for d in entry.options["devices"] if d.get("invert") is True) == 1
    assert "invert" not in entry.options
    assert set(entry.options) == before_opts_keys
    assert dict(entry.data) == before_data
    assert "invert" not in (entry.data or {})
    # 38 通道口径不变
    chans = monitor.channels_from_devices(entry.options["devices"])
    assert len(chans) == 38
    assert sum(1 for c in chans if c.kind == "curtain") == 4
    # 实体身份未变
    e = _reg_ent(hass, entry, target["aid"])
    assert e.unique_id == f"{entry.entry_id}_{target['aid']}"


# ---------------------------------------------------------------------------
# U-40：state_dp 不是 1 时 invert 仍走 state_dp；reload 后 _last 从 None 开始
# ---------------------------------------------------------------------------
async def test_invert_uses_state_dp_and_reload_resets_last_state(hass, fakes):
    FakeGateway, FakeTuya = fakes
    cid = "a4c13800000000aa"
    FakeTuya.default_dps_by_cid = {cid: {"2": "open"}}
    dev = {"aid": "curt2", "name": "状态dp2帘", "type": "curtain",
           "cid": cid, "dp": "1", "state_dp": "2", "invert": True}
    entry = _make_entry("cinv-statedp", [dev])
    await _setup(hass, entry)
    ent = _reg_ent(hass, entry, "curt2")
    # raw open at dp2 → invert → closed
    assert hass.states.get(ent.entity_id).state == "closed"
    await hass.services.async_call(
        "cover", "open_cover", {"entity_id": ent.entity_id}, blocking=True
    )
    assert entry.runtime_data.tuya.set_calls[-1] == (cid, "2", "close")
    assert hass.states.get(ent.entity_id).state == "open"

    # reload 后 raw stop → 新实体 _last 从 None → unknown（不是把旧 last 带过来）
    FakeTuya.default_dps_by_cid = {cid: {"2": "stop"}}
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(ent.entity_id).state == "unknown"


# ---------------------------------------------------------------------------
# U-39：coordinator 的 dp1 原值映射不受 invert 影响
# ---------------------------------------------------------------------------
def test_normalize_tuya_value_ignores_invert():
    on = {"type": "curtain", "state_dp": "1", "invert": True}
    off = {"type": "curtain", "state_dp": "1"}
    for raw in (True, False, "open", "close", "stop", "1", "0"):
        assert normalize_tuya_value(on, "1", raw) == normalize_tuya_value(off, "1", raw)
    assert normalize_tuya_value(on, "1", "open") is True
    assert normalize_tuya_value(on, "1", "close") is False
    assert normalize_tuya_value(on, "1", "stop") == "stop"


# ---------------------------------------------------------------------------
# U-37：未知 raw 返回 None 且不覆盖 _last_is_closed；随后 stop 仍用上次
# ---------------------------------------------------------------------------
def test_unknown_raw_does_not_clobber_last_under_invert():
    e, state = _cover_obj(True, "open")
    assert e.is_closed is True
    state["1"] = "weird-value"
    assert e.is_closed is None
    state["1"] = "stop"
    assert e.is_closed is True  # weird 没改写 last
    state["1"] = "close"
    assert e.is_closed is False
    state["1"] = None
    assert e.is_closed is None
    state["1"] = "stop"
    assert e.is_closed is False


# ---------------------------------------------------------------------------
# U-08：通过 Options 的 YAML 流程导入 invert（compare_summary 计 modified）
# ---------------------------------------------------------------------------
async def test_options_yaml_flow_import_invert_roundtrip(hass, fakes):
    entry = await _setup_monitor_entry(hass, fakes, "cinv-yaml-flow")
    fid = await _options_init(hass, entry)
    r = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "yaml"}
    )
    assert r["step_id"] == "yaml"
    exported = r["description_placeholders"]["export_yaml"]
    doc = yaml.safe_load(exported)
    curtain = next(d for d in doc["devices"] if d["type"] == "curtain")
    assert "invert" not in curtain
    curtain["invert"] = True
    text = yaml.safe_dump(doc, allow_unicode=True, sort_keys=False)
    r = await hass.config_entries.options.async_configure(fid, {"config_yaml": text})
    assert r["step_id"] == "yaml_confirm"
    assert "修改 1" in r["description_placeholders"]["summary"]
    r = await hass.config_entries.options.async_configure(fid, {})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    saved = _dev(entry, curtain["aid"])
    assert saved.get("invert") is True
    # YAML 导入后 reload → 行为生效（raw open → closed）
    ent = _reg_ent(hass, entry, curtain["aid"])
    assert hass.states.get(ent.entity_id).state == "closed"

    # 把 invert 从 YAML 里删掉再导入 → 回到旧语义（不新增 invert:false）
    fid2 = await _options_init(hass, entry)
    r = await hass.config_entries.options.async_configure(
        fid2, {"next_step_id": "yaml"}
    )
    doc2 = yaml.safe_load(r["description_placeholders"]["export_yaml"])
    c2 = next(d for d in doc2["devices"] if d["aid"] == curtain["aid"])
    assert c2.get("invert") is True
    c2.pop("invert")
    text2 = yaml.safe_dump(doc2, allow_unicode=True, sort_keys=False)
    r = await hass.config_entries.options.async_configure(
        fid2, {"config_yaml": text2}
    )
    assert r["step_id"] == "yaml_confirm"
    h = r["description_placeholders"]["summary"]
    assert "修改 1" in h
    r = await hass.config_entries.options.async_configure(fid2, {})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert "invert" not in _dev(entry, curtain["aid"])
    assert hass.states.get(ent.entity_id).state == "open"


# ---------------------------------------------------------------------------
# U-33：untick 之后行为也还原（命令回 open/close）
# ---------------------------------------------------------------------------
async def test_untick_invert_restores_command_mapping(hass, fakes):
    entry = await _setup_monitor_entry(hass, fakes, "cinv-untick")
    curtain = next(d for d in entry.options["devices"] if d["type"] == "curtain")
    aid, cid = curtain["aid"], curtain["cid"]
    fid, _ = await _open_edit(hass, entry, aid)
    r = await hass.config_entries.options.async_configure(
        fid, _edit_values(curtain, invert=True)
    )
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    ent = _reg_ent(hass, entry, aid)
    await hass.services.async_call(
        "cover", "open_cover", {"entity_id": ent.entity_id}, blocking=True
    )
    assert entry.runtime_data.tuya.set_calls[-1] == (cid, "1", "close")

    fid2, _ = await _open_edit(hass, entry, aid)
    r = await hass.config_entries.options.async_configure(
        fid2, _edit_values(_dev(entry, aid), invert=False)
    )
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    set_calls_before = len(entry.runtime_data.tuya.set_calls)
    await hass.services.async_call(
        "cover", "open_cover", {"entity_id": ent.entity_id}, blocking=True
    )
    assert entry.runtime_data.tuya.set_calls[-1] == (cid, "1", "open")
    assert len(entry.runtime_data.tuya.set_calls) == set_calls_before + 1


# ---------------------------------------------------------------------------
# U-41/42/46：文档计数、manifest、旧文档 U 计数不变
# ---------------------------------------------------------------------------
def test_invert_static_docs_counts_and_manifest():
    import json
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    comp = root / "custom_components" / "zsh_bridge"
    text = (root / "docs" / "design-curtain-invert.md").read_text()
    assert len(re.findall(r"^- \[ \] \*\*U-", text, re.M)) == 48
    readme = (root / "README.md").read_text()
    assert "275" in readme
    assert "开合反向" in readme
    t = (root / "tests" / "README.md").read_text()
    assert "275" in t and "curtain_invert" in t
    design = (root / "docs" / "design.md").read_text()
    assert "invert" in design and "开合反向" in design
    man = json.loads((comp / "manifest.json").read_text())
    assert man["requirements"] == ["tinytuya==1.22.0"]
    # 旧验收条数仍不破
    assert (root / "docs" / "design-discovery.md").read_text().count("- [ ] **S-") == 59
    assert (root / "docs" / "design-scan2.md").read_text().count("- [ ] **T-") == 54
    assert (root / "docs" / "design-monitor.md").read_text().count("- [ ] **U-") == 64
    assert (root / "docs" / "design-monitor-fast.md").read_text().count("- [ ] **U-") == 56
    assert (root / "docs" / "design-device-grouping.md").read_text().count("- [ ] **U-") == 50
