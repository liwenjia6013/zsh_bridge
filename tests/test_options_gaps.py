"""Options Flow 补测：新增 KNX 设备、校验、cid warning、type 切换、YAML 预览不落地。"""
from __future__ import annotations

import copy
import logging
from pathlib import Path

import pytest
import yaml
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.zsh_bridge import validators as v
from custom_components.zsh_bridge.const import DOMAIN, device_transport
from tests.fakes import FakeGateway, FakeTuya

ROOT = Path(__file__).resolve().parents[1]
RAW = yaml.safe_load((ROOT / "docs" / "config.example.yaml").read_text())
DEVICES, _W, _P = v.validate_devices(RAW["devices"])
DATA = {
    "host": "192.168.1.2",
    "username": "admin",
    "password": "pw",
    "gw_dev": "gwdev",
    "local_key": "key",
}


@pytest.fixture
def fakes(monkeypatch):
    FakeGateway.instances.clear()
    FakeTuya.instances.clear()
    FakeGateway.login_behavior = "ok"
    monkeypatch.setattr("custom_components.zsh_bridge.Gateway", FakeGateway)
    monkeypatch.setattr("custom_components.zsh_bridge.TuyaLocal", FakeTuya)
    monkeypatch.setattr("custom_components.zsh_bridge.config_flow.Gateway", FakeGateway)
    return FakeGateway, FakeTuya


@pytest.fixture
async def entry(hass, fakes):
    e = MockConfigEntry(
        domain=DOMAIN,
        entry_id="optgap",
        unique_id="192.168.1.2",
        data=dict(DATA),
        options={
            "gateway_poll_interval": 8,
            "tuya_poll_interval": 20,
            "devices": [dict(d) for d in DEVICES],
        },
    )
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    return e


def _fields(schema):
    return {getattr(k, "schema", str(k)): k for k in schema.schema}


def _suggested(schema, name):
    key = _fields(schema).get(name)
    desc = getattr(key, "description", None) or {}
    return desc.get("suggested_value") if isinstance(desc, dict) else None


def _device(entry, aid):
    return next(d for d in entry.options["devices"] if d["aid"] == aid)


def _edit_values(dev, **changes):
    out = {
        "name": dev["name"],
        "type": dev["type"],
        "transport": device_transport(dev),
        "delete_device": False,
    }
    if "knx" in dev:
        out.update({
            "module": dev["module"],
            "state_dp": dev["state_dp"],
            "temp_dp": dev.get("temp_dp", ""),
            "temp_min": str(dev.get("temp_min", "")),
            "temp_max": str(dev.get("temp_max", "")),
            "knx_yaml": v.format_knx_map(dev["knx"]),
        })
    else:
        out.update({
            "cid": dev["cid"],
            "dp": dev["dp"],
            "state_dp": dev["state_dp"],
            "temp_dp": dev.get("temp_dp", ""),
            "temp_min": str(dev.get("temp_min", "")),
            "temp_max": str(dev.get("temp_max", "")),
        })
    out.update(changes)
    return out


async def _open_options(hass, entry):
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["step_id"] == "init"
    return result["flow_id"]


async def _to_edit(hass, fid, aid):
    await hass.config_entries.options.async_configure(fid, {"next_step_id": "devices"})
    result = await hass.config_entries.options.async_configure(
        fid, {"device_choice": aid}
    )
    assert result["step_id"] == "device_edit"
    return result


def _unique(hass, entry_id, aid):
    reg = er.async_get(hass)
    for e in er.async_entries_for_config_entry(reg, entry_id):
        if e.unique_id == f"{entry_id}_{aid}":
            return e
    return None


async def test_add_knx_device_via_options(hass, entry):
    fid = await _open_options(hass, entry)
    await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "devices"}
    )
    result = await hass.config_entries.options.async_configure(
        fid, {"device_choice": "__new__"}
    )
    assert result["step_id"] == "device_new"
    result = await hass.config_entries.options.async_configure(
        fid, {"transport": "knx"}
    )
    assert result["step_id"] == "device_edit"
    names = set(_fields(result["data_schema"]))
    assert {"aid", "module", "knx_yaml", "state_dp"} <= names
    assert "cid" not in names

    result = await hass.config_entries.options.async_configure(
        fid,
        {
            "aid": "ac6", "name": "新空调", "type": "ac", "transport": "knx",
            "module": "263", "state_dp": "1", "temp_dp": "2",
            "temp_min": "16", "temp_max": "32",
            "knx_yaml": '"1": {addr: "12/5/0", type: 0}\n'
                        '"2": {addr: "12/5/1", type: 2}',
            "delete_device": False,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY, result.get("errors")
    await hass.async_block_till_done()
    assert len(entry.options["devices"]) == 9
    added = _device(entry, "ac6")
    assert added["knx"]["1"] == {"addr": "12/5/0", "type": 0}
    assert added["knx"]["2"] == {"addr": "12/5/1", "type": 2}
    assert added["module"] == "263"
    assert "transport" not in added
    ent = _unique(hass, entry.entry_id, "ac6")
    assert ent is not None and ent.domain == "climate"
    assert entry.runtime_data.knx.modules[-1] == "263"
    assert len(entry.runtime_data.knx.modules) == 8


async def test_knx_validation_errors_in_options(hass, entry):
    before = copy.deepcopy(list(entry.options["devices"]))
    fid = await _open_options(hass, entry)
    await _to_edit(hass, fid, "ac1")
    ac1 = _device(entry, "ac1")
    cases = [
        ({"knx_yaml": ""}, "knx_yaml", "knx_map_required"),
        ({"knx_yaml": '1: {addr: "12/1/0", type: 0}\n"1": {addr: "12/1/1", type: 0}'},
         "knx_yaml", "duplicate_dp"),
        ({"temp_dp": "9"}, "temp_dp", "temp_dp_not_in_knx"),
        ({"temp_min": "40", "temp_max": "30"}, "temp_min", "temp_range"),
        ({"module": ""}, "module", "missing_module"),
        ({"name": "x" * 65}, "name", "name_too_long"),
        ({"state_dp": "9"}, "state_dp", "state_dp_not_in_knx"),
    ]
    for changes, field, key in cases:
        result = await hass.config_entries.options.async_configure(
            fid, _edit_values(ac1, **changes)
        )
        assert result["step_id"] == "device_edit", (changes, result.get("type"))
        assert result["errors"].get(field) == key, (changes, result.get("errors"))
    hass.config_entries.options.async_abort(fid)
    assert entry.options["devices"] == before


async def test_zigbee_cid_validation_and_duplicate_cid_warning(hass, entry, caplog):
    caplog.set_level(logging.WARNING)
    fid = await _open_options(hass, entry)
    await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "devices"}
    )
    await hass.config_entries.options.async_configure(
        fid, {"device_choice": "__new__"}
    )
    await hass.config_entries.options.async_configure(fid, {"transport": "tuya"})
    base = {
        "aid": "light2", "name": "示例灯2", "type": "light", "transport": "tuya",
        "cid": "", "dp": "25", "state_dp": "25", "temp_dp": "",
        "temp_min": "", "temp_max": "", "delete_device": False,
    }
    result = await hass.config_entries.options.async_configure(fid, dict(base))
    assert result["errors"].get("cid") == "missing_cid"

    base["cid"] = "a4c1380000000000"  # 与 light1 同 cid → warning 但仍保存
    result = await hass.config_entries.options.async_configure(fid, dict(base))
    assert result["type"] is FlowResultType.CREATE_ENTRY, result.get("errors")
    assert any("同一 cid" in rec.getMessage() for rec in caplog.records)
    await hass.async_block_till_done()
    assert len(entry.options["devices"]) == 9
    ent = _unique(hass, entry.entry_id, "light2")
    assert ent is not None and ent.domain == "light"
    assert hass.states.get(ent.entity_id).state == "on"
    await hass.services.async_call(
        "light", "turn_off", {"entity_id": ent.entity_id}, blocking=True
    )
    assert ("a4c1380000000000", "25", False) in FakeTuya.instances[-1].set_calls


async def test_existing_device_has_no_aid_field(hass, entry):
    fid = await _open_options(hass, entry)
    result = await _to_edit(hass, fid, "ac1")
    assert "aid" not in _fields(result["data_schema"])
    assert result["description_placeholders"]["aid"] == "ac1"
    assert result["description_placeholders"]["type"] == "ac"
    assert result["description_placeholders"]["transport"] == "KNX"
    hass.config_entries.options.async_abort(fid)

    fid = await _open_options(hass, entry)
    result = await _to_edit(hass, fid, "light1")
    assert "aid" not in _fields(result["data_schema"])
    assert result["description_placeholders"]["transport"] == "Zigbee"
    hass.config_entries.options.async_abort(fid)


async def test_type_change_switches_platform_and_removes_old_entity(hass, entry):
    before = _unique(hass, entry.entry_id, "light1")
    assert before is not None and before.domain == "light"
    fid = await _open_options(hass, entry)
    await _to_edit(hass, fid, "light1")
    light = _device(entry, "light1")
    result = await hass.config_entries.options.async_configure(
        fid, _edit_values(light, type="curtain")
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY, result.get("errors")
    await hass.async_block_till_done()
    after = _unique(hass, entry.entry_id, "light1")
    assert after is not None and after.domain == "cover"
    assert after.unique_id == before.unique_id
    assert hass.states.get(after.entity_id).state == "open"
    # 旧 light 平台上的同名 unique_id 已清理干净（只剩一个）
    reg = er.async_get(hass)
    hits = [e for e in er.async_entries_for_config_entry(reg, entry.entry_id)
            if e.unique_id == f"{entry.entry_id}_light1"]
    assert len(hits) == 1 and hits[0].domain == "cover"


async def test_options_validation_keeps_typed_input(hass, entry):
    fid = await _open_options(hass, entry)
    await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "params"}
    )
    result = await hass.config_entries.options.async_configure(
        fid, {"gateway_poll_interval": 1, "tuya_poll_interval": 30}
    )
    assert result["errors"] == {"gateway_poll_interval": "invalid_interval"}
    assert _suggested(result["data_schema"], "gateway_poll_interval") == 1
    assert _suggested(result["data_schema"], "tuya_poll_interval") == 30
    hass.config_entries.options.async_abort(fid)
    assert entry.options["gateway_poll_interval"] == 8


async def test_yaml_preview_not_applied_until_confirm_and_abort_keeps_state(hass, entry):
    before_options = copy.deepcopy(dict(entry.options))
    before_entities = len(er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id))
    doc = yaml.safe_load(v.export_options_yaml(entry.options))
    doc["devices"] = doc["devices"][:-1]        # 删掉一台
    doc["gateway"]["poll_interval"] = 12
    text = yaml.safe_dump(doc, allow_unicode=True, sort_keys=False)

    fid = await _open_options(hass, entry)
    await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "yaml"}
    )
    result = await hass.config_entries.options.async_configure(
        fid, {"config_yaml": text}
    )
    assert result["step_id"] == "yaml_confirm"
    summary = result["description_placeholders"]["summary"]
    assert "设备 8 → 7" in summary and "8s → 12s" in summary
    # 预览阶段不能已经改了 options
    assert entry.options == before_options

    hass.config_entries.options.async_abort(fid)
    await hass.async_block_till_done()
    assert entry.options == before_options
    assert len(er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)) == before_entities
    assert entry.state.value == "loaded"


async def test_params_save_keeps_entity_ids(hass, entry):
    reg = er.async_get(hass)
    before = {e.entity_id for e in er.async_entries_for_config_entry(reg, entry.entry_id)}
    fid = await _open_options(hass, entry)
    await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "params"}
    )
    result = await hass.config_entries.options.async_configure(
        fid, {"gateway_poll_interval": 9, "tuya_poll_interval": 21}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    after = {e.entity_id for e in er.async_entries_for_config_entry(reg, entry.entry_id)}
    assert after == before
    assert len(after) == 8


async def test_device_selector_lists_all_devices_plus_new(hass, entry):
    fid = await _open_options(hass, entry)
    result = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "devices"}
    )
    marker = next(
        k for k in result["data_schema"].schema
        if getattr(k, "schema", k) == "device_choice"
    )
    selector = result["data_schema"].schema[marker]
    opts = selector.config["options"]
    vals = {o["value"] for o in opts}
    assert "__new__" in vals
    assert vals - {"__new__"} == {d["aid"] for d in DEVICES}
    assert any("新增设备" in o["label"] for o in opts)
    hass.config_entries.options.async_abort(fid)
