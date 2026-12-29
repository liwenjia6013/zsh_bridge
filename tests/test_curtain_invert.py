"""窗帘「开合反向」per-device invert 选项（docs/design-curtain-invert.md，U-01…U-48）。"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er

from custom_components.zsh_bridge import validators as v
from custom_components.zsh_bridge.const import device_transport
from custom_components.zsh_bridge.cover import ZshCoverEntity
from tests.test_discovery_flow import _make_entry, _setup
from tests.test_monitor_flow import _setup_monitor_entry, devices_45

CURTAIN_A = "a4c1384d4d57ab50"
CURTAIN_B = "a4c1386f215c0045"
COMP = Path(__file__).resolve().parents[1] / "custom_components" / "zsh_bridge"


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


def _curtain_raw(aid="c1", cid="cid1", invert=None) -> dict:
    dev = {"aid": aid, "name": "示例帘", "type": "curtain",
           "cid": cid, "dp": "1", "state_dp": "1"}
    if invert is not None:
        dev["invert"] = invert
    return dev


def _knx_curtain(aid="kc1", invert=True) -> dict:
    return {
        "aid": aid,
        "name": "KNX帘",
        "type": "curtain",
        "module": "255",
        "state_dp": "1",
        "knx": {"1": {"addr": "12/1/0", "type": 0}},
        "invert": invert,
    }


# ---------------------------------------------------------------------------
# A. normalize / validate / YAML roundtrip
# ---------------------------------------------------------------------------
def test_normalize_curtain_invert_true_for_both_transports():
    zig, p1 = v.normalize_device(_curtain_raw(invert=True))
    assert p1 == []
    assert zig["invert"] is True
    assert zig["type"] == "curtain"

    knx, p2 = v.normalize_device(_knx_curtain())
    assert p2 == []
    assert knx["invert"] is True
    assert knx["type"] == "curtain" and knx["knx"]


def test_normalize_curtain_false_absent_nonbool_omits_key():
    for value in (False, None, "true", 1, 0, "yes", [], {}):
        dev, problems = v.normalize_device(_curtain_raw(invert=value))
        assert problems == [], value
        assert "invert" not in dev, value
    dev, _ = v.normalize_device(_curtain_raw())
    assert "invert" not in dev


def test_normalize_non_curtain_drops_invert_even_with_true():
    for typ in ("ac", "thermostat", "freshair", "light"):
        knx = {
            "aid": f"k-{typ}", "name": "k", "type": typ, "module": "255",
            "state_dp": "1", "knx": {"1": {"addr": "12/1/0", "type": 0}},
            "invert": True,
        }
        dev, problems = v.normalize_device(knx)
        assert problems == [], typ
        assert "invert" not in dev, typ
        zig = {
            "aid": f"z-{typ}", "name": "z", "type": typ, "cid": "c1",
            "dp": "24", "state_dp": "24", "invert": True,
        }
        dev2, problems2 = v.normalize_device(zig)
        assert problems2 == [], typ
        assert "invert" not in dev2, typ


def test_normalize_type_change_drops_or_defaults_invert():
    # curtain → light：raw 里即便还有 invert: True 也因新 type 被丢弃
    raw = _curtain_raw(invert=True)
    raw["type"] = "light"
    dev, _ = v.normalize_device(raw)
    assert dev["type"] == "light" and "invert" not in dev
    # 非 curtain → curtain，提交里没有 invert 字段 → 默认关、没有 key
    raw2 = _curtain_raw(aid="c2")
    dev2, _ = v.normalize_device(raw2)
    assert dev2["type"] == "curtain" and "invert" not in dev2


def test_validate_devices_keeps_curtain_and_drops_light_invert():
    devs = [
        _curtain_raw("c1", "cc1", invert=True),
        {**_curtain_raw("c2", "cc2"), "invert": False},
        {"aid": "l1", "name": "灯", "type": "light", "cid": "ll1",
         "dp": "24", "state_dp": "24", "invert": True},
    ]
    out, warnings, problems = v.validate_devices(devs)
    assert problems == []
    assert out[0]["invert"] is True
    assert "invert" not in out[1]
    assert "invert" not in out[2]


def test_yaml_export_import_roundtrip_preserves_invert_and_old_unchanged():
    options = {
        "gateway_poll_interval": 8,
        "tuya_poll_interval": 20,
        "devices": [
            _curtain_raw("c1", "cc1", invert=True),
            _curtain_raw("c2", "cc2"),
            {"aid": "l1", "name": "灯", "type": "light", "cid": "ll1",
             "dp": "24", "state_dp": "24"},
        ],
    }
    text = v.export_options_yaml(options)
    assert "invert: true" in text
    parsed = v.parse_import_yaml(text)
    again = v.options_from_import(parsed)
    by_aid = {d["aid"]: d for d in again["devices"]}
    assert by_aid["c1"]["invert"] is True
    assert "invert" not in by_aid["c2"]
    assert "invert" not in by_aid["l1"]
    assert again["devices"] == options["devices"]

    # old YAML without invert: roundtrip keeps devices byte-equal (no invert:false)
    old = copy.deepcopy(options)
    old["devices"][0].pop("invert")
    old_text = v.export_options_yaml(old)
    assert "invert" not in old_text
    again_old = v.options_from_import(v.parse_import_yaml(old_text))
    assert again_old["devices"] == old["devices"]

    # a forbidden invert: true on a light in imported YAML is silently dropped
    bad_yaml = yaml.safe_dump({
        "gateway": {"poll_interval": 8}, "tuya": {"poll_interval": 20},
        "devices": [{"aid": "l1", "name": "灯", "type": "light",
                     "cid": "ll1", "dp": "24", "state_dp": "24", "invert": True}],
    }, allow_unicode=True)
    parsed_bad = v.parse_import_yaml(bad_yaml)
    assert "invert" not in parsed_bad["devices"][0]


# ---------------------------------------------------------------------------
# B. Options 表单
# ---------------------------------------------------------------------------
def _fields(form):
    return {getattr(k, "schema", str(k)): (k, val)
            for k, val in form["data_schema"].schema.items()}


async def _open_edit(hass, entry, aid):
    r = await hass.config_entries.options.async_init(entry.entry_id)
    fid = r["flow_id"]
    await hass.config_entries.options.async_configure(fid, {"next_step_id": "devices"})
    r = await hass.config_entries.options.async_configure(fid, {"device_choice": aid})
    assert r["type"] is FlowResultType.FORM
    assert r["step_id"] == "device_edit"
    return fid, r


def _edit_values(dev: dict, **changes) -> dict:
    out = {
        "name": dev["name"], "type": dev["type"],
        "transport": device_transport(dev), "delete_device": False,
    }
    if "knx" in dev:
        out.update({
            "module": dev["module"], "state_dp": dev["state_dp"],
            "temp_dp": dev.get("temp_dp", ""),
            "temp_min": dev.get("temp_min", ""),
            "temp_max": dev.get("temp_max", ""),
            "knx_yaml": v.format_knx_map(dev.get("knx") or {}),
        })
    else:
        out.update({
            "cid": dev["cid"], "dp": dev["dp"],
            "state_dp": dev["state_dp"],
            "temp_dp": dev.get("temp_dp", ""),
            "temp_min": dev.get("temp_min", ""),
            "temp_max": dev.get("temp_max", ""),
        })
    out.update(changes)
    return out


def _dev(entry, aid):
    return next(d for d in entry.options["devices"] if d["aid"] == aid)


def _reg_ent(hass, entry, aid):
    for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id):
        if e.unique_id == f"{entry.entry_id}_{aid}":
            return e
    raise AssertionError(aid)


async def test_device_edit_invert_field_only_for_curtain(hass, fakes):
    entry = await _setup_monitor_entry(hass, fakes, "invert-ui")
    curtain = next(d for d in entry.options["devices"] if d["type"] == "curtain")
    fid, form = await _open_edit(hass, entry, curtain["aid"])
    fields = _fields(form)
    assert "invert" in fields
    key, sel = fields["invert"]
    assert key.default() is False
    assert sel.selector_type == "boolean"
    names = list(fields)
    assert names.index("invert") < names.index("delete_device")
    hass.config_entries.options.async_abort(fid)

    for aid in ("ac1", "dinuan", "xinfeng", "sfdd_deng"):
        dev = _dev(entry, aid)
        assert dev["type"] in ("ac", "thermostat", "freshair", "light")
        fid, form = await _open_edit(hass, entry, aid)
        assert "invert" not in _fields(form), aid
        hass.config_entries.options.async_abort(fid)


async def test_options_toggle_invert_save_reload_and_identity(hass, fakes):
    entry = await _setup_monitor_entry(hass, fakes, "invert-toggle")
    curtain = next(d for d in entry.options["devices"] if d["type"] == "curtain")
    aid, cid = curtain["aid"], curtain["cid"]
    before = _reg_ent(hass, entry, aid)
    eid, uid, did = before.entity_id, before.unique_id, before.device_id
    assert hass.states.get(eid).state == "open"  # raw open, invert off

    # open the edit form → tick invert → save
    fid, form = await _open_edit(hass, entry, aid)
    assert "invert" in _fields(form)
    r = await hass.config_entries.options.async_configure(
        fid, _edit_values(curtain, invert=True)
    )
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    after = _dev(entry, aid)
    assert after["invert"] is True
    assert (after["aid"], after["cid"], after["dp"], after["state_dp"]) == (
        curtain["aid"], curtain["cid"], curtain["dp"], curtain["state_dp"]
    )
    e2 = _reg_ent(hass, entry, aid)
    assert (e2.entity_id, e2.unique_id, e2.device_id) == (eid, uid, did)
    assert hass.states.get(eid).state == "closed"  # raw open + invert → closed

    # re-open: checkbox default reflects saved True
    fid2, form2 = await _open_edit(hass, entry, aid)
    k2, sel2 = _fields(form2)["invert"]
    assert k2.default() is True
    # untick → normalized removes the key entirely (canonical, not invert:false)
    r = await hass.config_entries.options.async_configure(
        fid2, _edit_values(after, invert=False)
    )
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    after2 = _dev(entry, aid)
    assert "invert" not in after2
    e3 = _reg_ent(hass, entry, aid)
    assert (e3.entity_id, e3.unique_id, e3.device_id) == (eid, uid, did)
    assert hass.states.get(eid).state == "open"
    # 38 channels / options untouched except that one device
    assert "invert" not in entry.options
    assert all("invert" not in d for d in entry.options["devices"] if d["type"] != "curtain")


async def test_options_curtain_to_light_drops_invert_and_light_to_curtain_defaults_off(
    hass, fakes
):
    entry = await _setup_monitor_entry(hass, fakes, "invert-type")
    curtain = next(d for d in entry.options["devices"] if d["type"] == "curtain")
    aid = curtain["aid"]

    # curtain → light same submit: invert field shown, save drops it
    fid, form = await _open_edit(hass, entry, aid)
    assert "invert" in _fields(form)
    r = await hass.config_entries.options.async_configure(
        fid, _edit_values(curtain, type="light", invert=True)
    )
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    changed = _dev(entry, aid)
    assert changed["type"] == "light" and "invert" not in changed
    fid, form = await _open_edit(hass, entry, aid)
    assert "invert" not in _fields(form)
    hass.config_entries.options.async_abort(fid)

    # light → curtain same submit: no invert field then; saved default off;
    # after saving + re-open the checkbox appears
    light = _dev(entry, "sfdd_deng")
    assert light["type"] == "light"
    fid2, form2 = await _open_edit(hass, entry, "sfdd_deng")
    assert "invert" not in _fields(form2)
    r = await hass.config_entries.options.async_configure(
        fid2, _edit_values(light, type="curtain")
    )
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    changed_light = _dev(entry, "sfdd_deng")
    assert changed_light["type"] == "curtain" and "invert" not in changed_light
    fid3, form3 = await _open_edit(hass, entry, "sfdd_deng")
    k3, sel3 = _fields(form3)["invert"]
    assert k3.default() is False
    hass.config_entries.options.async_abort(fid3)


async def test_device_edit_error_rerender_keeps_invert_checked(hass, fakes):
    entry = await _setup_monitor_entry(hass, fakes, "invert-err")
    curtain = next(d for d in entry.options["devices"] if d["type"] == "curtain")
    fid, form = await _open_edit(hass, entry, curtain["aid"])
    assert "invert" in _fields(form)
    r = await hass.config_entries.options.async_configure(
        fid, _edit_values(curtain, cid="", invert=True)
    )
    assert r["type"] is FlowResultType.FORM
    assert r["step_id"] == "device_edit"
    assert "cid" in r["errors"]
    k, _sel = _fields(r)["invert"]
    # add_suggested_values_to_schema 把回填值放在 marker 的 description 里
    desc = getattr(k, "description", None)
    assert isinstance(desc, dict) and desc.get("suggested_value") is True
    hass.config_entries.options.async_abort(fid)


def test_new_device_draft_type_curtain_shows_invert():
    # Unit-level: dev None → decide by draft type only; default draft is light.
    from custom_components.zsh_bridge.config_flow import ZshBridgeOptionsFlow

    flow = object.__new__(ZshBridgeOptionsFlow)
    flow._draft_type = None
    flow._draft_name = None
    assert "invert" not in flow._device_schema(None, "tuya").schema
    flow._draft_type = "curtain"
    schema = flow._device_schema(None, "tuya").schema
    keys = {getattr(k, "schema", None): k for k in schema}
    assert "invert" in keys
    assert keys["invert"].default() is False


# ---------------------------------------------------------------------------
# C. cover 行为
# ---------------------------------------------------------------------------
async def test_invert_cover_commands_and_states(hass, fakes):
    FakeGateway, FakeTuya = fakes
    FakeTuya.default_dps_by_cid = {
        CURTAIN_A: {"1": "open"},
        CURTAIN_B: {"1": "open"},
    }
    devs = [
        {**_curtain_raw("curtain_a", CURTAIN_A), "invert": True},
        _curtain_raw("curtain_b", CURTAIN_B),
    ]
    entry = _make_entry("invert-behavior", devs)
    await _setup(hass, entry)
    rt = entry.runtime_data
    tuya = rt.tuya
    cover_a = _reg_ent(hass, entry, "curtain_a").entity_id
    cover_b = _reg_ent(hass, entry, "curtain_b").entity_id

    # raw "open" with invert → closed; non-inverted curtain stays open
    assert hass.states.get(cover_a).state == "closed"
    assert hass.states.get(cover_b).state == "open"

    await hass.services.async_call(
        "cover", "open_cover", {"entity_id": cover_a}, blocking=True
    )
    assert tuya.set_calls[-1] == (CURTAIN_A, "1", "close")
    assert hass.states.get(cover_a).state == "open"  # command/display consistent
    await hass.services.async_call(
        "cover", "close_cover", {"entity_id": cover_a}, blocking=True
    )
    assert tuya.set_calls[-1] == (CURTAIN_A, "1", "open")
    assert hass.states.get(cover_a).state == "closed"
    await hass.services.async_call(
        "cover", "stop_cover", {"entity_id": cover_a}, blocking=True
    )
    assert tuya.set_calls[-1] == (CURTAIN_A, "1", "stop")
    assert hass.states.get(cover_a).state == "closed"  # stop keeps last state

    # other curtain unaffected (no invert): close sends "close"
    await hass.services.async_call(
        "cover", "close_cover", {"entity_id": cover_b}, blocking=True
    )
    assert tuya.set_calls[-1] == (CURTAIN_B, "1", "close")
    assert hass.states.get(cover_b).state == "closed"

    # no position, features and device_class unchanged
    attrs = hass.states.get(cover_a).attributes
    assert attrs.get("current_position") is None
    assert attrs.get("device_class") == "curtain"
    from homeassistant.components.cover import CoverEntityFeature

    feats = CoverEntityFeature(attrs["supported_features"])
    assert feats == (
        CoverEntityFeature.OPEN | CoverEntityFeature.CLOSE | CoverEntityFeature.STOP
    )


def _cover_obj(invert: bool, raw):
    obj = object.__new__(ZshCoverEntity)
    obj._state_dp = "1"
    obj._invert = invert
    obj._last_is_closed = None
    obj._aid = "curtain_x"
    state = {"1": raw}
    obj.coordinator = SimpleNamespace(device_state=lambda aid: state)
    return obj, state


def test_is_closed_mapping_with_invert_true_and_stop_semantics():
    for raw in (True, "open", "true", "1"):
        e, _ = _cover_obj(True, raw)
        assert e.is_closed is True, raw
    for raw in (False, "close", "closed", "false", "0"):
        e, _ = _cover_obj(True, raw)
        assert e.is_closed is False, raw

    # stop without any prior open/close → unknown (None)
    e, state = _cover_obj(True, "stop")
    assert e.is_closed is None
    # invert true: raw open → closed=True (last); stop repeats it, not double-flipped
    state["1"] = "open"
    assert e.is_closed is True
    state["1"] = "stop"
    assert e.is_closed is True
    state["1"] = "close"
    assert e.is_closed is False
    state["1"] = "stop"
    assert e.is_closed is False
    # unknown / None still None and does not rewrite last state
    state["1"] = "weird"
    assert e.is_closed is None
    state["1"] = None
    assert e.is_closed is None

    # boolean branches are flipped too (not only strings)
    e2, _ = _cover_obj(True, True)
    assert e2.is_closed is True
    e3, _ = _cover_obj(True, False)
    assert e3.is_closed is False


def test_is_closed_mapping_without_invert_unchanged():
    for raw in (True, "open", "true", "1"):
        e, _ = _cover_obj(False, raw)
        assert e.is_closed is False, raw
    for raw in (False, "close", "closed", "false", "0"):
        e, _ = _cover_obj(False, raw)
        assert e.is_closed is True, raw
    e, state = _cover_obj(False, "stop")
    assert e.is_closed is None
    state["1"] = "open"
    assert e.is_closed is False
    state["1"] = "stop"
    assert e.is_closed is False
    state["1"] = "weird"
    assert e.is_closed is None
    state["1"] = None
    assert e.is_closed is None


# ---------------------------------------------------------------------------
# D. 翻译
# ---------------------------------------------------------------------------
def test_invert_translations_three_files_and_keys():
    zh = json.loads((COMP / "translations" / "zh-Hans.json").read_text())
    en = json.loads((COMP / "translations" / "en.json").read_text())
    strings = json.loads((COMP / "strings.json").read_text())
    assert strings == en

    for d in (zh, en, strings):
        de = d["options"]["step"]["device_edit"]
        assert de["data"].get("invert")
        assert de["data_description"].get("invert")
        assert set(re.findall(r"\{(\w+)\}", de["data"]["invert"])) == set()
        assert set(re.findall(r"\{(\w+)\}", de["data_description"]["invert"])) == set()

    zh_de = zh["options"]["step"]["device_edit"]
    en_de = en["options"]["step"]["device_edit"]
    assert zh_de["data"]["invert"] == "开合反向（窗帘）"
    assert en_de["data"]["invert"] == "Reverse open/close (curtain)"
    assert zh_de["data_description"]["invert"] == (
        "勾选后：「打开」发 close、「关闭」发 open，开/关状态也反过来；「停止」不变。仅窗帘有效。"
    )
    assert en_de["data_description"]["invert"] == (
        "When on: Open sends close and Close sends open, and the open/closed state "
        "is inverted too. Stop is unchanged. Curtain only."
    )
