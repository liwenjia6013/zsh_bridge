"""device_edit schema 必须可被 HA 的 voluptuous_serialize 序列化。

回归：temp_min/temp_max 用 vol.Any(int, str, None)（3 参 Any）会让 HA HTTP 层
voluptuous_serialize.convert 抛 ValueError，整个设备编辑表单 500。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
import voluptuous_serialize
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import config_validation as cv

from custom_components.zsh_bridge import validators as v
from custom_components.zsh_bridge.config_flow import ZshBridgeOptionsFlow
from tests.test_curtain_invert import _edit_values, _open_edit
from tests.test_monitor_flow import _setup_monitor_entry

TYPES = ("ac", "thermostat", "freshair", "light", "curtain")
TRANS = ("tuya", "knx")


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


def _flow():
    flow = object.__new__(ZshBridgeOptionsFlow)
    flow._draft_type = None
    flow._draft_name = None
    return flow


def _dev(typ: str, transport: str) -> dict:
    if transport == "knx":
        return {
            "aid": f"dev-{typ}", "name": f"name-{typ}", "type": typ,
            "module": "255", "state_dp": "1", "temp_dp": "2",
            "temp_min": 16, "temp_max": 32,
            "knx": {
                "1": {"addr": "12/1/0", "type": 0},
                "2": {"addr": "12/4/0", "type": 2},
            },
        }
    return {
        "aid": f"dev-{typ}", "name": f"name-{typ}", "type": typ,
        "cid": "cid1", "dp": "1", "state_dp": "1", "temp_dp": "2",
        "temp_min": 16, "temp_max": 32,
    }


@pytest.mark.parametrize("transport", TRANS)
@pytest.mark.parametrize("typ", TYPES)
def test_device_edit_schema_serializes_for_every_type_and_transport(typ, transport):
    schema = _flow()._device_schema(_dev(typ, transport), transport)
    out = voluptuous_serialize.convert(schema, custom_serializer=cv.custom_serializer)
    json.dumps(out)  # real HA HTTP layer must be able to encode it
    by_name = {field["name"]: field for field in out}
    assert "invert" in by_name if typ == "curtain" else "invert" not in by_name
    if typ == "curtain":
        assert by_name["invert"]["selector"] == {"boolean": {}}
        assert by_name["invert"]["default"] is False
    # temp_min/max now text selectors; default is a string (never an int)
    for key in ("temp_min", "temp_max"):
        assert isinstance(by_name[key]["default"], str)
        assert "text" in by_name[key]["selector"]


def test_device_edit_schema_serializes_for_new_and_missing_temps():
    for transport in TRANS:
        schema = _flow()._device_schema(None, transport)
        out = voluptuous_serialize.convert(schema, custom_serializer=cv.custom_serializer)
        json.dumps(out)
        assert "invert" not in {f["name"] for f in out}
    src = Path(__file__).resolve().parents[1].joinpath("custom_components", "zsh_bridge", "config_flow.py").read_text()
    assert "vol.Any(int, str, None)" not in src

    # int 0 / None temp bounds must still become string defaults
    dev = _dev("thermostat", "knx")
    dev["temp_min"] = 0
    dev["temp_max"] = None
    schema = _flow()._device_schema(dev, "knx")
    out = voluptuous_serialize.convert(schema, custom_serializer=cv.custom_serializer)
    by_name = {f["name"]: f for f in out}
    assert by_name["temp_min"]["default"] == "0"
    assert by_name["temp_max"]["default"] == ""


async def test_device_edit_flow_form_schema_serializes_and_has_invert(hass, fakes):
    entry = await _setup_monitor_entry(hass, fakes, "serialize-flow")
    curtain = next(d for d in entry.options["devices"] if d["type"] == "curtain")
    fid, form = await _open_edit(hass, entry, curtain["aid"])
    out = voluptuous_serialize.convert(form["data_schema"], custom_serializer=cv.custom_serializer)
    json.dumps(out)
    assert "invert" in {f["name"] for f in out}
    hass.config_entries.options.async_abort(fid)

    # non-curtain (ac) form also converts, without invert
    fid, form = await _open_edit(hass, entry, "ac1")
    out = voluptuous_serialize.convert(form["data_schema"], custom_serializer=cv.custom_serializer)
    assert "invert" not in {f["name"] for f in out}
    hass.config_entries.options.async_abort(fid)


async def test_temp_min_max_accept_text_string_26_and_range_semantics(hass, fakes):
    entry = await _setup_monitor_entry(hass, fakes, "serialize-temp")
    ac1 = next(d for d in entry.options["devices"] if d["aid"] == "ac1")
    assert ac1.get("temp_dp") == "2" and ac1.get("temp_min") == 16

    fid, _form = await _open_edit(hass, entry, "ac1")
    # 40/30 → existing temp_range error still fires on strings
    r = await hass.config_entries.options.async_configure(
        fid, _edit_values(ac1, temp_min="40", temp_max="30")
    )
    assert r["type"] is FlowResultType.FORM and r["step_id"] == "device_edit"
    assert r["errors"].get("temp_min") == "temp_range"
    # valid text strings "26" / "32" → saved as normalised ints
    r = await hass.config_entries.options.async_configure(
        fid, _edit_values(ac1, temp_min="26", temp_max="32")
    )
    assert r["type"] is FlowResultType.CREATE_ENTRY, r.get("errors")
    await hass.async_block_till_done()
    saved = next(d for d in entry.options["devices"] if d["aid"] == "ac1")
    assert saved["temp_min"] == 26 and saved["temp_max"] == 32


def test_normalize_accepts_string_temp_bounds_and_keeps_semantics():
    raw = {
        "aid": "ac1", "name": "ac", "type": "ac", "cid": "c1", "dp": "24",
        "state_dp": "1", "temp_dp": "2", "temp_min": "26", "temp_max": "32",
    }
    dev, probs = v.normalize_device(raw)
    assert probs == []
    assert dev["temp_min"] == 26 and dev["temp_max"] == 32
    # temp_dp empty → temp_min/max ignored as before
    dev2, probs2 = v.normalize_device({
        **raw, "temp_dp": "", "temp_min": "", "temp_max": "",
    })
    assert probs2 == [] and "temp_min" not in dev2
