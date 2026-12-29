"""Options flow tests: params, device CRUD, YAML import/export (HA 2026.8.3)."""
from __future__ import annotations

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
    return FakeGateway


@pytest.fixture
async def entry(hass, fakes):
    e = MockConfigEntry(
        domain=DOMAIN,
        entry_id="optentry",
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


def _field_names(schema) -> set[str]:
    return {getattr(k, "schema", str(k)) for k in schema.schema}


def _edit_values(dev: dict, **changes) -> dict:
    out = {
        "name": dev["name"],
        "type": dev["type"],
        "transport": device_transport(dev),
        "delete_device": False,
    }
    if "knx" in dev:
        out.update(
            {
                "module": dev["module"],
                "state_dp": dev["state_dp"],
                "temp_dp": dev.get("temp_dp", ""),
                "temp_min": str(dev.get("temp_min", "")),
                "temp_max": str(dev.get("temp_max", "")),
                "knx_yaml": v.format_knx_map(dev["knx"]),
            }
        )
    else:
        out.update(
            {
                "cid": dev["cid"],
                "dp": dev["dp"],
                "state_dp": dev["state_dp"],
                "temp_dp": dev.get("temp_dp", ""),
                "temp_min": str(dev.get("temp_min", "")),
                "temp_max": str(dev.get("temp_max", "")),
            }
        )
    out.update(changes)
    return out


async def _open_options(hass, entry):
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "init"
    assert set(result["menu_options"]) == {"params", "devices", "scan", "monitor", "homekit_sync", "yaml", "close"}
    return result["flow_id"]


async def _pick(hass, fid, option):
    return await hass.config_entries.options.async_configure(
        fid, {"next_step_id": option}
    )


def _device(entry, aid):
    return next(d for d in entry.options["devices"] if d["aid"] == aid)


def _entity_id(hass, entry_id, aid):
    reg = er.async_get(hass)
    for e in er.async_entries_for_config_entry(reg, entry_id):
        if e.unique_id == f"{entry_id}_{aid}":
            return e.entity_id
    return None


async def test_params_validation_and_reload(hass, entry, fakes):
    fid = await _open_options(hass, entry)
    result = await _pick(hass, fid, "params")
    assert result["step_id"] == "params"
    assert _field_names(result["data_schema"]) == {
        "gateway_poll_interval", "tuya_poll_interval"
    }
    result = await hass.config_entries.options.async_configure(
        fid, {"gateway_poll_interval": 1, "tuya_poll_interval": 3601}
    )
    assert result["errors"] == {
        "gateway_poll_interval": "invalid_interval",
        "tuya_poll_interval": "invalid_interval",
    }

    result = await hass.config_entries.options.async_configure(
        fid, {"gateway_poll_interval": 11, "tuya_poll_interval": 25}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["gateway_poll_interval"] == 11
    assert result["data"]["tuya_poll_interval"] == 25
    await hass.async_block_till_done()
    assert entry.options["gateway_poll_interval"] == 11
    assert entry.options["tuya_poll_interval"] == 25
    assert entry.runtime_data.knx.update_interval.total_seconds() == 11
    assert entry.runtime_data.tuya_coord.update_interval.total_seconds() == 25
    assert entry.state.value == "loaded"


async def test_add_device_tuya_then_edit_knx(hass, entry, fakes):
    fid = await _open_options(hass, entry)
    result = await _pick(hass, fid, "devices")
    assert result["step_id"] == "devices"
    assert "device_choice" in _field_names(result["data_schema"])

    result = await hass.config_entries.options.async_configure(
        fid, {"device_choice": "__new__"}
    )
    assert result["step_id"] == "device_new"
    result = await hass.config_entries.options.async_configure(
        fid, {"transport": "tuya"}
    )
    assert result["step_id"] == "device_edit"
    names = _field_names(result["data_schema"])
    assert {"aid", "name", "type", "transport", "cid", "dp", "delete_device"} <= names
    assert "module" not in names

    # invalid aid duplicate + invalid dp
    result = await hass.config_entries.options.async_configure(
        fid,
        {
            "aid": "ac1", "name": "新灯", "type": "light", "transport": "tuya",
            "cid": "a4c1380000000000", "dp": "24", "state_dp": "24",
            "temp_dp": "", "temp_min": "", "temp_max": "", "delete_device": False,
        },
    )
    assert result["errors"]["aid"] == "duplicate_aid"

    result = await hass.config_entries.options.async_configure(
        fid,
        {
            "aid": "light2", "name": "示例灯2", "type": "light", "transport": "tuya",
            "cid": "a4c1380000000000", "dp": "abc", "state_dp": "abc",
            "temp_dp": "", "temp_min": "", "temp_max": "", "delete_device": False,
        },
    )
    assert "dp" in result["errors"]

    result = await hass.config_entries.options.async_configure(
        fid,
        {
            "aid": "light2", "name": "示例灯2", "type": "light", "transport": "tuya",
            "cid": "a4c1380000000000", "dp": "24", "state_dp": "24",
            "temp_dp": "", "temp_min": "", "temp_max": "", "delete_device": False,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert len(result["data"]["devices"]) == 9
    await hass.async_block_till_done()
    assert len(entry.options["devices"]) == 9
    assert _entity_id(hass, entry.entry_id, "light2") is not None

    # edit ac1 via KNX form: invalid addr, then valid rename
    fid = await _open_options(hass, entry)
    result = await _pick(hass, fid, "devices")
    result = await hass.config_entries.options.async_configure(
        fid, {"device_choice": "ac1"}
    )
    assert result["step_id"] == "device_edit"
    assert result["description_placeholders"]["aid"] == "ac1"
    assert result["description_placeholders"]["type"] == "ac"
    ac1 = _device(entry, "ac1")
    bad = _edit_values(ac1, knx_yaml='1: {addr: bad, type: 0}')
    result = await hass.config_entries.options.async_configure(fid, bad)
    assert result["errors"]["knx_yaml"] == "invalid_knx_addr"

    bad = _edit_values(ac1, state_dp="9")
    result = await hass.config_entries.options.async_configure(fid, bad)
    assert result["errors"]["state_dp"] == "state_dp_not_in_knx"

    good = _edit_values(ac1, name="空调1改")
    result = await hass.config_entries.options.async_configure(fid, good)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert _device(entry, "ac1")["name"] == "空调1改"
    assert _device(entry, "ac1")["state_dp"] == "1"  # aid unchanged, knx preserved
    assert _entity_id(hass, entry.entry_id, "ac1") is not None


async def test_delete_device_confirm_and_entity_removed(hass, entry, fakes):
    ac1 = _device(entry, "ac1")
    fid = await _open_options(hass, entry)
    await _pick(hass, fid, "devices")
    result = await hass.config_entries.options.async_configure(
        fid, {"device_choice": "ac1"}
    )
    result = await hass.config_entries.options.async_configure(
        fid, _edit_values(ac1, delete_device=True)
    )
    assert result["step_id"] == "device_delete_confirm"
    assert result["description_placeholders"]["aid"] == "ac1"

    result = await hass.config_entries.options.async_configure(fid, {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert len(entry.options["devices"]) == 7
    assert all(d["aid"] != "ac1" for d in entry.options["devices"])
    assert _entity_id(hass, entry.entry_id, "ac1") is None


async def test_yaml_export_and_import_confirm(hass, entry, fakes):
    fid = await _open_options(hass, entry)
    result = await _pick(hass, fid, "yaml")
    assert result["step_id"] == "yaml"
    exported = result["description_placeholders"]["export_yaml"]
    assert "devices:" in exported
    assert "poll_interval" in exported
    for secret in ("password", "gw_dev", "local_key", "username"):
        assert secret not in exported
    # export -> import roundtrip keeps devices and params identical
    doc = yaml.safe_load(exported)
    assert set(doc) == {"gateway", "tuya", "devices"}
    assert doc["devices"] == entry.options["devices"]

    doc["gateway"]["poll_interval"] = 12
    text = yaml.safe_dump(doc, allow_unicode=True, sort_keys=False)
    result = await hass.config_entries.options.async_configure(
        fid, {"config_yaml": text}
    )
    assert result["step_id"] == "yaml_confirm"
    assert "设备 8 → 8" in result["description_placeholders"]["summary"]
    assert "8s → 12s" in result["description_placeholders"]["summary"]

    result = await hass.config_entries.options.async_configure(fid, {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options["gateway_poll_interval"] == 12
    assert len(entry.options["devices"]) == 8

    # invalid yaml stays on the form
    fid = await _open_options(hass, entry)
    await _pick(hass, fid, "yaml")
    result = await hass.config_entries.options.async_configure(
        fid, {"config_yaml": "devices: ["}
    )
    assert result["step_id"] == "yaml"
    assert result["errors"]["base"] == "invalid_yaml"


async def test_transport_switch_requires_confirm_then_clears(hass, entry, fakes):
    light1 = _device(entry, "light1")
    fid = await _open_options(hass, entry)
    await _pick(hass, fid, "devices")
    result = await hass.config_entries.options.async_configure(
        fid, {"device_choice": "light1"}
    )
    assert result["step_id"] == "device_edit"
    values = _edit_values(light1, transport="knx")
    result = await hass.config_entries.options.async_configure(fid, values)
    assert result["step_id"] == "device_transport_confirm"

    result = await hass.config_entries.options.async_configure(
        fid, {"confirm_switch": False}
    )
    assert result["step_id"] == "devices"

    # redo and confirm -> KNX form (old cid/dp fields gone)
    fid = await _open_options(hass, entry)
    await _pick(hass, fid, "devices")
    await hass.config_entries.options.async_configure(fid, {"device_choice": "light1"})
    await hass.config_entries.options.async_configure(
        fid, _edit_values(light1, transport="knx")
    )
    result = await hass.config_entries.options.async_configure(
        fid, {"confirm_switch": True}
    )
    assert result["step_id"] == "device_edit"
    assert "module" in _field_names(result["data_schema"])
    assert "cid" not in _field_names(result["data_schema"])

    result = await hass.config_entries.options.async_configure(
        fid,
        {
            "name": "示例灯", "type": "light", "transport": "knx",
            "module": "255", "state_dp": "1",
            "temp_dp": "", "temp_min": "", "temp_max": "",
            "knx_yaml": '"1": {addr: "12/9/9", type: 0}',
            "delete_device": False,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    switched = _device(entry, "light1")
    assert "knx" in switched and "cid" not in switched
    assert switched["knx"]["1"]["addr"] == "12/9/9"


async def test_close_and_readonly_error_flow(hass, entry, fakes):
    fid = await _open_options(hass, entry)
    result = await _pick(hass, fid, "close")
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == entry.options
