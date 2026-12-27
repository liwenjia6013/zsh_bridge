"""HA 2026.8.3 setup / coordinator / entity tests for zsh_bridge."""
from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest
import yaml
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.zsh_bridge import validators as v
from custom_components.zsh_bridge.const import DOMAIN
from tests.fakes import FakeGateway, FakeTuya

ROOT = Path(__file__).resolve().parents[1]

DATA = {
    "host": "192.168.1.2",
    "username": "admin",
    "password": "pw",
    "gw_dev": "gwdev",
    "local_key": "key",
}


def load_example_devices() -> list[dict]:
    raw = yaml.safe_load((ROOT / "docs" / "config.example.yaml").read_text())
    devices, _warnings, problems = v.validate_devices(raw["devices"])
    assert not problems, problems
    return devices


def make_entry(devices, entry_id="entry1", options=None) -> MockConfigEntry:
    opts = {
        "gateway_poll_interval": 8,
        "tuya_poll_interval": 20,
        "devices": devices,
    }
    if options:
        opts.update(options)
    return MockConfigEntry(
        domain=DOMAIN,
        entry_id=entry_id,
        unique_id="192.168.1.2",
        title="智好生活桥 (192.168.1.2)",
        data=dict(DATA),
        options=opts,
    )


@pytest.fixture
def fakes(monkeypatch):
    FakeGateway.instances.clear()
    FakeTuya.instances.clear()
    FakeGateway.login_behavior = "ok"
    monkeypatch.setattr("custom_components.zsh_bridge.Gateway", FakeGateway)
    monkeypatch.setattr("custom_components.zsh_bridge.TuyaLocal", FakeTuya)
    monkeypatch.setattr("custom_components.zsh_bridge.config_flow.Gateway", FakeGateway)
    return FakeGateway, FakeTuya


def entity_id_for(hass, entry_id: str, aid: str) -> str:
    registry = er.async_get(hass)
    for ent in er.async_entries_for_config_entry(registry, entry_id):
        if ent.unique_id == f"{entry_id}_{aid}":
            return ent.entity_id
    raise AssertionError(f"no entity for {aid}")


async def test_setup_8_devices_and_services(hass, fakes):
    FakeGateway, FakeTuya = fakes
    devices = load_example_devices()
    entry = make_entry(devices)
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED

    runtime = entry.runtime_data
    assert runtime.knx is not None and runtime.tuya_coord is not None
    assert runtime.knx.modules == ["255", "256", "257", "258", "259", "261", "262"]
    assert runtime.knx.update_interval.total_seconds() == 8
    assert runtime.tuya_coord.update_interval.total_seconds() == 20
    assert runtime.tuya_coord.cids == ["a4c1380000000000"]

    # 8 main entities only, no switch/number/sensor duplicates
    registry = er.async_get(hass)
    entries = er.async_entries_for_config_entry(registry, entry.entry_id)
    assert Counter(e.domain for e in entries) == {"climate": 6, "fan": 1, "light": 1}
    assert {e.unique_id for e in entries} == {
        f"{entry.entry_id}_{d['aid']}" for d in devices
    }
    assert all(e.has_entity_name for e in entries)

    # device registry: 7 KNX devices + 1 grouped switch device; no hub/via
    dev_reg = dr.async_get(hass)
    dev_entries = dr.async_entries_for_config_entry(dev_reg, entry.entry_id)
    assert len(dev_entries) == 8
    assert all(d.via_device_id is None for d in dev_entries)
    assert not any(
        d.identifiers == {(DOMAIN, f"{entry.entry_id}_gateway")}
        for d in dev_entries
    )
    ac1_dev = next(
        d for d in dev_entries if d.identifiers == {(DOMAIN, f"{entry.entry_id}_ac1")}
    )
    assert ac1_dev.name == "空调1"
    assert ac1_dev.via_device_id is None
    assert ac1_dev.manufacturer == "智好生活"
    light = next(d for d in devices if d["type"] == "light")
    switch_dev = next(
        d for d in dev_entries
        if d.identifiers
        == {(DOMAIN, f"{entry.entry_id}::switch::{light['cid']}")}
    )
    assert switch_dev.name == f"复合开关 {light['cid']}"
    assert switch_dev.model == "复合开关"
    assert switch_dev.via_device_id is None

    # first refresh: only module 255 polled (rotation); ac1 state is known
    gw = FakeGateway.instances[-1]
    assert gw.query_calls == ["255"]
    ac1 = entity_id_for(hass, entry.entry_id, "ac1")
    st = hass.states.get(ac1)
    assert st.state == "cool"
    assert st.attributes["temperature"] == 26
    assert st.attributes["fan_mode"] == "medium"
    assert st.attributes["hvac_modes"] == [
        "off", "auto", "cool", "dry", "heat", "fan_only"
    ]
    assert st.attributes["min_temp"] == 16
    assert st.attributes["max_temp"] == 32

    # climate.set_temperature -> controlKnx dp2 addr, type 2, value 27
    await hass.services.async_call(
        "climate", "set_temperature", {"entity_id": ac1, "temperature": 27}, blocking=True
    )
    assert ("12/4/0", 2, 27) in gw.control_calls
    assert hass.states.get(ac1).attributes["temperature"] == 27

    # climate.set_hvac_mode cool (already on) -> dp4 = 3
    await hass.services.async_call(
        "climate", "set_hvac_mode", {"entity_id": ac1, "hvac_mode": "cool"}, blocking=True
    )
    assert ("12/2/0", 1, 3) in gw.control_calls

    # climate.set_hvac_mode off -> dp1 false
    await hass.services.async_call(
        "climate", "set_hvac_mode", {"entity_id": ac1, "hvac_mode": "off"}, blocking=True
    )
    assert ("12/1/0", 0, 0) in gw.control_calls
    assert hass.states.get(ac1).state == "off"

    # climate.set_fan_mode medium -> dp5 = 3
    await hass.services.async_call(
        "climate", "set_fan_mode", {"entity_id": ac1, "fan_mode": "medium"}, blocking=True
    )
    assert ("12/3/0", 1, 3) in gw.control_calls

    # out-of-range temperature -> ServiceValidationError, no request
    before = len(gw.control_calls)
    with pytest.raises(Exception):
        await hass.services.async_call(
            "climate", "set_temperature", {"entity_id": ac1, "temperature": 99}, blocking=True
        )
    assert len(gw.control_calls) == before

    # rotate through remaining 6 modules (one query per refresh)
    for _ in range(6):
        await runtime.knx.async_refresh()
    assert gw.query_calls == ["255", "256", "257", "258", "259", "261", "262"]
    await runtime.knx.async_refresh()
    assert gw.query_calls[-1] == "255"

    # xinfeng fan state after its module was polled
    xf = entity_id_for(hass, entry.entry_id, "xinfeng")
    stf = hass.states.get(xf)
    assert stf.state == "on"
    assert stf.attributes["preset_mode"] == "high"
    assert stf.attributes["preset_modes"] == ["low", "medium", "high"]
    await hass.services.async_call(
        "fan", "set_preset_mode", {"entity_id": xf, "preset_mode": "medium"}, blocking=True
    )
    assert ("14/1/2", 1, 3) in gw.control_calls

    # dinuan thermostat
    dn = entity_id_for(hass, entry.entry_id, "dinuan")
    std = hass.states.get(dn)
    assert std.state == "heat"
    assert std.attributes["temperature"] == 28.0
    assert std.attributes["hvac_modes"] == ["off", "heat"]

    # light1 (Tuya initial refresh already loaded state)
    light = entity_id_for(hass, entry.entry_id, "light1")
    assert hass.states.get(light).state == "on"
    tuya = FakeTuya.instances[-1]
    await hass.services.async_call("light", "turn_off", {"entity_id": light}, blocking=True)
    assert ("a4c1380000000000", "25", False) in tuya.set_calls
    assert hass.states.get(light).state == "off"

    # unload cleans up
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert getattr(entry, "runtime_data", None) is None
    assert gw.session.closed >= 1

    # F-11: can be set up again after unload
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.knx is not None


async def test_update_failed_then_recover(hass, fakes):
    FakeGateway, _ = fakes
    entry = make_entry(load_example_devices())
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    runtime = entry.runtime_data
    gw = FakeGateway.instances[-1]
    ac1 = entity_id_for(hass, entry.entry_id, "ac1")

    gw.query_none = True
    await runtime.knx.async_refresh()
    assert runtime.knx.last_update_success is False
    assert hass.states.get(ac1).state == "unavailable"

    gw.query_none = False
    await runtime.knx.async_refresh()
    assert runtime.knx.last_update_success is True
    assert hass.states.get(ac1).state != "unavailable"


async def test_first_refresh_failure_not_ready(hass, fakes, monkeypatch):
    FakeGateway, _ = fakes

    class NoneGateway(FakeGateway):
        def query_knx(self, module):
            self.query_calls.append(module)
            return None

    monkeypatch.setattr("custom_components.zsh_bridge.Gateway", NoneGateway)
    entry = make_entry(load_example_devices())
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert NoneGateway.instances[-1].session.closed >= 1


async def test_cover_curtain_and_attributes(hass, fakes):
    FakeGateway, FakeTuya = fakes
    devices = [
        {
            "aid": "curtain1",
            "name": "示例窗帘",
            "type": "curtain",
            "cid": "a4c1380000000001",
            "dp": "1",
            "state_dp": "1",
        }
    ]
    # only Tuya transport: no KNX coordinator / no KNX queries
    entry = make_entry(devices)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    runtime = entry.runtime_data
    assert runtime.knx is None
    assert runtime.tuya_coord is not None
    tuya = FakeTuya.instances[-1]
    tuya.dps_by_cid["a4c1380000000001"] = {"1": "open"}
    await runtime.tuya_coord.async_refresh()
    cover_id = entity_id_for(hass, entry.entry_id, "curtain1")
    st = hass.states.get(cover_id)
    assert st.attributes["device_class"] == "curtain"
    assert st.state == "open"
    assert st.attributes.get("current_position") is None

    await hass.services.async_call("cover", "close_cover", {"entity_id": cover_id}, blocking=True)
    assert tuya.set_calls[-1] == ("a4c1380000000001", "1", "close")
    await hass.services.async_call("cover", "stop_cover", {"entity_id": cover_id}, blocking=True)
    assert tuya.set_calls[-1] == ("a4c1380000000001", "1", "stop")
    await hass.services.async_call("cover", "open_cover", {"entity_id": cover_id}, blocking=True)
    assert tuya.set_calls[-1] == ("a4c1380000000001", "1", "open")


async def test_auth_failure_starts_reauth(hass, fakes):
    FakeGateway, _ = fakes
    entry = make_entry(load_example_devices())
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    gw = FakeGateway.instances[-1]
    gw.raise_auth = True
    await entry.runtime_data.knx.async_refresh()
    await hass.async_block_till_done()
    flows = hass.config_entries.flow.async_progress()
    assert any(f["context"].get("source") == "reauth" for f in flows)


async def test_write_failure_raises_home_assistant_error(hass, fakes):
    from homeassistant.exceptions import HomeAssistantError

    FakeGateway, _ = fakes
    entry = make_entry(load_example_devices())
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    gw = FakeGateway.instances[-1]
    ac1 = entity_id_for(hass, entry.entry_id, "ac1")
    gw.control_ok = False
    before = dict(hass.states.get(ac1).attributes)
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "climate", "turn_on", {"entity_id": ac1}, blocking=True
        )
    assert hass.states.get(ac1).attributes["temperature"] == before["temperature"]
