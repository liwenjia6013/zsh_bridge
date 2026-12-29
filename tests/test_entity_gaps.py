"""Entity / coordinator 补测：状态、服务、名称、reload、失败恢复、并发锁。"""
from __future__ import annotations

import asyncio
import json
import threading
import time
from pathlib import Path

import pytest
import yaml
from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.zsh_bridge import validators as v
from custom_components.zsh_bridge.const import (
    DOMAIN,
    TYPE_LABELS,
    device_transport,
)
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


def make_entry(entry_id="entgap", data=None, devices=None):
    return MockConfigEntry(
        domain=DOMAIN,
        entry_id=entry_id,
        unique_id="192.168.1.2",
        title="智好生活桥 (192.168.1.2)",
        data=dict(data or DATA),
        options={
            "gateway_poll_interval": 8,
            "tuya_poll_interval": 20,
            "devices": [dict(d) for d in (DEVICES if devices is None else devices)],
        },
    )


async def _setup(hass, entry):
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def ent_id(hass, entry_id, aid):
    reg = er.async_get(hass)
    for e in er.async_entries_for_config_entry(reg, entry_id):
        if e.unique_id == f"{entry_id}_{aid}":
            return e.entity_id
    raise AssertionError(f"no entity for {aid}")


def _fields(schema):
    return {getattr(k, "schema", str(k)): k for k in schema.schema}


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


async def _options_edit(hass, entry, aid, values):
    fid = (await hass.config_entries.options.async_init(entry.entry_id))["flow_id"]
    await hass.config_entries.options.async_configure(fid, {"next_step_id": "devices"})
    await hass.config_entries.options.async_configure(fid, {"device_choice": aid})
    return await hass.config_entries.options.async_configure(fid, values)


async def test_ac_turn_on_off_hvac_mode_from_off_and_validation_error(hass, fakes):
    FG, _FT = fakes
    entry = make_entry()
    await _setup(hass, entry)
    gw = FG.instances[-1]
    ac1 = ent_id(hass, entry.entry_id, "ac1")
    assert hass.states.get(ac1).state == "cool"
    assert hass.states.get(ac1).attributes["fan_modes"] == ["low", "medium", "high"]

    await hass.services.async_call(
        "climate", "turn_off", {"entity_id": ac1}, blocking=True
    )
    assert gw.control_calls[-1] == ("12/1/0", 0, 0)
    assert hass.states.get(ac1).state == "off"

    await hass.services.async_call(
        "climate", "turn_on", {"entity_id": ac1}, blocking=True
    )
    assert gw.control_calls[-1] == ("12/1/0", 0, 1)
    assert hass.states.get(ac1).state == "cool"

    await hass.services.async_call(
        "climate", "set_hvac_mode", {"entity_id": ac1, "hvac_mode": "off"},
        blocking=True,
    )
    before = len(gw.control_calls)
    await hass.services.async_call(
        "climate", "set_hvac_mode", {"entity_id": ac1, "hvac_mode": "heat"},
        blocking=True,
    )
    # 从 off 切 heat：先打开 state_dp，再写 mode dp4=1
    assert gw.control_calls[before:] == [("12/1/0", 0, 1), ("12/2/0", 1, 1)]
    assert hass.states.get(ac1).state == "heat"

    before = len(gw.control_calls)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            "climate", "set_temperature",
            {"entity_id": ac1, "temperature": 99}, blocking=True,
        )
    assert len(gw.control_calls) == before

    with pytest.raises(Exception):
        await hass.services.async_call(
            "climate", "set_hvac_mode",
            {"entity_id": ac1, "hvac_mode": "bogus"}, blocking=True,
        )
    assert len(gw.control_calls) == before


async def test_thermostat_set_temperature_and_hvac_modes(hass, fakes):
    FG, _FT = fakes
    entry = make_entry()
    await _setup(hass, entry)
    rt = entry.runtime_data
    for _ in range(5):   # 256,257,258,259,261 → dinuan
        await rt.knx.async_refresh()
    dn = ent_id(hass, entry.entry_id, "dinuan")
    st = hass.states.get(dn)
    assert st.state == "heat"
    assert st.attributes["hvac_modes"] == ["off", "heat"]
    assert st.attributes["min_temp"] == 5
    assert st.attributes["max_temp"] == 35
    assert st.attributes.get("fan_mode") is None

    gw = FG.instances[-1]
    await hass.services.async_call(
        "climate", "set_temperature", {"entity_id": dn, "temperature": 30},
        blocking=True,
    )
    assert gw.control_calls[-1] == ("11/0/18", 2, 30)
    assert hass.states.get(dn).attributes["temperature"] == 30

    await hass.services.async_call(
        "climate", "set_hvac_mode", {"entity_id": dn, "hvac_mode": "off"},
        blocking=True,
    )
    assert gw.control_calls[-1] == ("11/0/16", 0, 0)
    assert hass.states.get(dn).state == "off"

    await hass.services.async_call(
        "climate", "set_hvac_mode", {"entity_id": dn, "hvac_mode": "heat"},
        blocking=True,
    )
    assert gw.control_calls[-1] == ("11/0/16", 0, 1)
    assert hass.states.get(dn).state == "heat"

    before = len(gw.control_calls)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            "climate", "set_temperature", {"entity_id": dn, "temperature": 4},
            blocking=True,
        )
    assert len(gw.control_calls) == before


async def test_fan_presets_and_turn_on_off(hass, fakes):
    FG, _FT = fakes
    entry = make_entry()
    await _setup(hass, entry)
    rt = entry.runtime_data
    for _ in range(6):
        await rt.knx.async_refresh()
    xf = ent_id(hass, entry.entry_id, "xinfeng")
    st = hass.states.get(xf)
    assert st.state == "on"
    assert st.attributes["preset_mode"] == "high"

    gw = FG.instances[-1]
    for preset, mode in (("low", 1), ("medium", 3), ("high", 5)):
        await hass.services.async_call(
            "fan", "set_preset_mode",
            {"entity_id": xf, "preset_mode": preset}, blocking=True,
        )
        assert gw.control_calls[-1] == ("14/1/2", 1, mode)
        assert hass.states.get(xf).attributes["preset_mode"] == preset

    await hass.services.async_call(
        "fan", "turn_off", {"entity_id": xf}, blocking=True
    )
    assert gw.control_calls[-1] == ("14/0/2", 0, 0)
    assert hass.states.get(xf).state == "off"


async def test_fan_turn_on_service(hass, fakes):
    """缺陷留证：HA 2026.8.3 以 (percentage, preset_mode, **kwargs) 调 FanEntity.async_turn_on，
    本集成 ZshFanEntity.async_turn_on(self) 不接受参数 → fan.turn_on 服务必然 TypeError。"""
    FG, _FT = fakes
    entry = make_entry()
    await _setup(hass, entry)
    rt = entry.runtime_data
    for _ in range(6):
        await rt.knx.async_refresh()
    xf = ent_id(hass, entry.entry_id, "xinfeng")
    await hass.services.async_call(
        "fan", "turn_off", {"entity_id": xf}, blocking=True
    )
    assert hass.states.get(xf).state == "off"
    gw = FG.instances[-1]
    await hass.services.async_call(
        "fan", "turn_on", {"entity_id": xf}, blocking=True
    )
    assert gw.control_calls[-1] == ("14/0/2", 0, 1)
    assert hass.states.get(xf).state == "on"

    # 带 preset_mode 的 turn_on：先按有效风档写 dp102，再开 state_dp
    await hass.services.async_call(
        "fan", "turn_off", {"entity_id": xf}, blocking=True
    )
    await hass.services.async_call(
        "fan", "turn_on",
        {"entity_id": xf, "preset_mode": "low"}, blocking=True,
    )
    st = hass.states.get(xf)
    assert st.state == "on" and st.attributes["preset_mode"] == "low"
    assert ("14/1/2", 1, 1) in gw.control_calls

    # 无效 preset 应报错（HA 或集成 ServiceValidationError），不发控制
    before = len(gw.control_calls)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            "fan", "turn_on",
            {"entity_id": xf, "preset_mode": "bogus"}, blocking=True,
        )
    assert len(gw.control_calls) == before


async def test_cover_stop_keeps_last_state(hass, fakes):
    """缺陷留证：设计 §6.3「stop → 保持最近一次状态（不编造位置）」；实际 stop 后 state=unknown。"""
    _FG, FT = fakes
    devices = [{
        "aid": "curtain1", "name": "示例窗帘", "type": "curtain",
        "cid": "c-stop", "dp": "1", "state_dp": "1",
    }]
    entry = make_entry(entry_id="coverstop", devices=devices)
    await _setup(hass, entry)
    rt = entry.runtime_data
    tuya = FT.instances[-1]
    tuya.dps_by_cid["c-stop"] = {"1": "open"}
    await rt.tuya_coord.async_refresh()
    cover = ent_id(hass, entry.entry_id, "curtain1")
    assert hass.states.get(cover).state == "open"
    await hass.services.async_call(
        "cover", "stop_cover", {"entity_id": cover}, blocking=True
    )
    assert hass.states.get(cover).state == "open"
    # 重新 close / stop / open 后都要正常
    await hass.services.async_call(
        "cover", "close_cover", {"entity_id": cover}, blocking=True
    )
    assert hass.states.get(cover).state == "closed"
    await hass.services.async_call(
        "cover", "stop_cover", {"entity_id": cover}, blocking=True
    )
    assert hass.states.get(cover).state == "closed"
    await hass.services.async_call(
        "cover", "open_cover", {"entity_id": cover}, blocking=True
    )
    assert hass.states.get(cover).state == "open"


async def test_light_turn_on_off_and_no_brightness(hass, fakes):
    _FG, FT = fakes
    entry = make_entry()
    await _setup(hass, entry)
    light = ent_id(hass, entry.entry_id, "light1")
    attrs = hass.states.get(light).attributes
    assert attrs.get("brightness") is None
    assert "onoff" in [str(x) for x in attrs.get("supported_color_modes", [])]
    assert hass.states.get(light).state == "on"

    tuya = FT.instances[-1]
    await hass.services.async_call(
        "light", "turn_off", {"entity_id": light}, blocking=True
    )
    assert tuya.set_calls[-1] == ("a4c1380000000000", "25", False)
    assert hass.states.get(light).state == "off"
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": light}, blocking=True
    )
    assert tuya.set_calls[-1] == ("a4c1380000000000", "25", True)
    assert hass.states.get(light).state == "on"


async def test_initial_unknown_then_populated_by_rotation(hass, fakes):
    entry = make_entry()
    await _setup(hass, entry)
    assert hass.states.get(ent_id(hass, entry.entry_id, "ac1")).state == "cool"
    assert hass.states.get(ent_id(hass, entry.entry_id, "ac2")).state == "unknown"
    assert hass.states.get(ent_id(hass, entry.entry_id, "ac3")).state == "unknown"
    await entry.runtime_data.knx.async_refresh()  # 256 → ac2
    ac2 = hass.states.get(ent_id(hass, entry.entry_id, "ac2"))
    assert ac2.state == "off"
    assert ac2.attributes["temperature"] == 24
    assert hass.states.get(ent_id(hass, entry.entry_id, "ac3")).state == "unknown"


async def test_entity_attributes_contain_no_raw_dps_or_secrets(hass, fakes):
    entry = make_entry()
    await _setup(hass, entry)
    for state in hass.states.async_all():
        attrs = state.attributes
        assert "dps" not in attrs and "zsh_dps" not in attrs, state.entity_id
        text = json.dumps(attrs, default=str)
        for secret in ("password", "local_key", "gw_dev", "gwdev"):
            assert secret not in text, (state.entity_id, secret)


async def test_device_and_entity_registry_details(hass, fakes):
    entry = make_entry()
    await _setup(hass, entry)
    ent_reg = er.async_get(hass)
    dev_reg = dr.async_get(hass)
    ents = er.async_entries_for_config_entry(ent_reg, entry.entry_id)
    assert len(ents) == 8
    assert all(e.has_entity_name for e in ents)

    by_aid = {}
    for e in ents:
        assert e.unique_id.startswith(f"{entry.entry_id}_")
        by_aid[e.unique_id.rsplit("_", 1)[-1]] = e

    for dev in DEVICES:
        ent = by_aid[dev["aid"]]
        st = hass.states.get(ent.entity_id)
        de = dev_reg.async_get(ent.device_id)
        assert de.manufacturer == "智好生活"
        assert de.sw_version == "1.0.0"
        assert de.via_device_id is None
        if dev["type"] == "light":
            assert de.name == f"复合开关 {dev['cid']}"
            assert de.model == "复合开关"
            assert st.attributes["friendly_name"] == (
                f"复合开关 {dev['cid']} dp{dev['state_dp']}"
            )
        else:
            assert st.attributes["friendly_name"] == dev["name"]
            assert de.name == dev["name"]
            assert de.model == TYPE_LABELS[dev["type"]]


async def test_rename_device_via_options_updates_friendly_name_only(hass, fakes):
    entry = make_entry()
    await _setup(hass, entry)
    ent_before = next(
        e for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        if e.unique_id == f"{entry.entry_id}_ac1"
    )
    ac1 = next(d for d in entry.options["devices"] if d["aid"] == "ac1")
    result = await _options_edit(
        hass, entry, "ac1", _edit_values(ac1, name="空调一号")
    )
    assert result["type"].value == "create_entry", result.get("errors")
    await hass.async_block_till_done()
    ent_after = next(
        e for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        if e.unique_id == f"{entry.entry_id}_ac1"
    )
    assert ent_after.entity_id == ent_before.entity_id
    assert ent_after.unique_id == ent_before.unique_id
    assert hass.states.get(ent_after.entity_id).attributes["friendly_name"] == "空调一号"
    dev_reg = dr.async_get(hass)
    de = dev_reg.async_get(ent_after.device_id)
    assert de.name == "空调一号"
    assert len(er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)) == 8


async def test_reload_rebuilds_runtime_and_keeps_entity_ids(hass, fakes):
    entry = make_entry()
    await _setup(hass, entry)
    old_rt = entry.runtime_data
    ids = {e.entity_id for e in er.async_entries_for_config_entry(
        er.async_get(hass), entry.entry_id)}
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data is not old_rt
    assert old_rt.gateway.session.closed >= 1
    ids_after = {e.entity_id for e in er.async_entries_for_config_entry(
        er.async_get(hass), entry.entry_id)}
    assert ids_after == ids and len(ids_after) == 8
    assert len(hass.states.async_all("climate")) == 6


async def test_tuya_failure_marks_zigbee_unavailable_then_recovers(hass, fakes):
    _FG, FT = fakes
    entry = make_entry()
    await _setup(hass, entry)
    rt = entry.runtime_data
    light = ent_id(hass, entry.entry_id, "light1")
    tuya = FT.instances[-1]
    assert hass.states.get(light).state == "on"

    tuya.none = True
    await rt.tuya_coord.async_refresh()
    assert hass.states.get(light).state == "unavailable"
    # 只影响 Tuya；KNX 仍可用
    assert rt.knx.last_update_success is True
    assert hass.states.get(ent_id(hass, entry.entry_id, "ac1")).state == "cool"

    tuya.none = False
    await rt.tuya_coord.async_refresh()
    assert hass.states.get(light).state == "on"


async def test_only_knx_devices_no_tuya_coordinator_or_tuya_requests(hass, fakes):
    _FG, FT = fakes
    entry = make_entry(devices=[dict(DEVICES[0])])  # only ac1
    await _setup(hass, entry)
    rt = entry.runtime_data
    assert rt.tuya_coord is None
    assert rt.knx is not None
    assert len(er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)) == 1
    if FT.instances:
        assert FT.instances[-1].status_calls == []


async def test_executor_offload_and_async_lock_serializes_commands(hass, fakes):
    FG, _FT = fakes
    entry = make_entry()
    await _setup(hass, entry)
    rt = entry.runtime_data
    gw = FG.instances[-1]

    loop_tid = threading.get_ident()
    seen: list[int] = []
    orig_query = gw.query_knx

    def query_wrapper(module):
        seen.append(threading.get_ident())
        return orig_query(module)

    gw.query_knx = query_wrapper
    await rt.knx.async_refresh()
    assert seen and seen[-1] != loop_tid, "gateway query 必须在 executor 线程里跑"

    active = {"n": 0, "max": 0}

    def slow_control(addr, dtype, value):
        active["n"] += 1
        active["max"] = max(active["max"], active["n"])
        time.sleep(0.08)
        active["n"] -= 1
        return True

    gw.control_knx = slow_control

    async def call(temp):
        return await rt.knx.async_execute("ac1", "2", temp)

    results = await asyncio.gather(call(27), call(28))
    assert results == [True, True]
    assert active["max"] == 1, "同一 transport 的并发命令必须被 asyncio.Lock 串行"

    seen.clear()
    await rt.knx.async_execute("ac1", "2", 29)
    # 经过 slow_control 的 control 路径本身不再记录线程，这里用 query 线程证据即可


async def test_unknown_fan_dp_gives_none(hass, fakes):
    FG, _FT = fakes
    entry = make_entry()
    await _setup(hass, entry)
    rt = entry.runtime_data
    gw = FG.instances[-1]
    gw.data_by_module["255"]["5"] = 2  # 未知风档值
    rt.knx._poll_index = 0            # 再轮 255
    await rt.knx.async_refresh()
    ac1 = hass.states.get(ent_id(hass, entry.entry_id, "ac1"))
    assert ac1.attributes.get("fan_mode") is None
    assert ac1.state == "cool"


async def test_delete_and_readd_same_aid_keeps_unique_id(hass, fakes):
    _FG, FT = fakes
    entry = make_entry(entry_id="readd")
    await _setup(hass, entry)
    before = next(
        e for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        if e.unique_id == f"{entry.entry_id}_light1"
    )
    light1 = next(d for d in entry.options["devices"] if d["aid"] == "light1")

    result = await _options_edit(
        hass, entry, "light1", _edit_values(light1, delete_device=True)
    )
    assert result["step_id"] == "device_delete_confirm"
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result["type"].value == "create_entry"
    await hass.async_block_till_done()
    assert next((e for e in er.async_entries_for_config_entry(
        er.async_get(hass), entry.entry_id) if e.unique_id.endswith("_light1")), None) is None

    # 重新加回同 aid
    fid = (await hass.config_entries.options.async_init(entry.entry_id))["flow_id"]
    await hass.config_entries.options.async_configure(fid, {"next_step_id": "devices"})
    await hass.config_entries.options.async_configure(fid, {"device_choice": "__new__"})
    await hass.config_entries.options.async_configure(fid, {"transport": "tuya"})
    result = await hass.config_entries.options.async_configure(
        fid,
        {
            "aid": "light1", "name": "示例灯", "type": "light", "transport": "tuya",
            "cid": light1["cid"], "dp": "25", "state_dp": "25",
            "temp_dp": "", "temp_min": "", "temp_max": "", "delete_device": False,
        },
    )
    assert result["type"].value == "create_entry", result.get("errors")
    await hass.async_block_till_done()
    after = next(
        e for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        if e.unique_id == f"{entry.entry_id}_light1"
    )
    assert after.unique_id == before.unique_id
    assert after.domain == "light"
    assert hass.states.get(after.entity_id).state == "on"
    assert FT.instances[-1].status_calls
