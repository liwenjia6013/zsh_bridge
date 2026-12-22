"""Config Flow / reconfigure / reauth 补测（覆盖 118 条验收中的缺口）。"""
from __future__ import annotations

import copy
from pathlib import Path

import pytest
import yaml
from homeassistant.config_entries import (
    SOURCE_REAUTH,
    SOURCE_RECONFIGURE,
    ConfigEntryState,
)
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.zsh_bridge import validators as v
from custom_components.zsh_bridge.const import DOMAIN
from tests_ha.fakes import FakeGateway, FakeTuya

ROOT = Path(__file__).resolve().parents[1]
RAW = yaml.safe_load((ROOT / "config" / "config.example.yaml").read_text())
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


def make_entry(data=None, entry_id="flowgap", devices=None):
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


def _fields(schema):
    return {getattr(k, "schema", str(k)): k for k in schema.schema}


def _suggested(schema, name):
    key = _fields(schema).get(name)
    desc = getattr(key, "description", None) or {}
    return desc.get("suggested_value") if isinstance(desc, dict) else None


def _default(schema, name):
    key = _fields(schema).get(name)
    d = getattr(key, "default", None)
    try:
        return d() if callable(d) else d
    except Exception:  # noqa: BLE001
        return d


def _ent_id(hass, entry_id, aid):
    reg = er.async_get(hass)
    for ent in er.async_entries_for_config_entry(reg, entry_id):
        if ent.unique_id == f"{entry_id}_{aid}":
            return ent.entity_id
    return None


async def _start_manual(hass, host="192.168.1.2"):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    fid = result["flow_id"]
    await hass.config_entries.flow.async_configure(fid, {"next_step_id": "manual"})
    result = await hass.config_entries.flow.async_configure(
        fid, {"host": host, "username": "admin", "password": "pw"}
    )
    assert result["step_id"] == "tuya"
    return fid, result


async def test_tuya_disabled_flow_creates_no_tuya_coordinator(hass, fakes):
    _FG, FT = fakes
    fid, _ = await _start_manual(hass)
    # 到 Tuya 步骤为止，Config Flow 不实例化 TuyaLocal / 不连 6668
    assert FT.instances == []
    result = await hass.config_entries.flow.async_configure(
        fid, {"tuya_enabled": False, "gw_dev": "should-be-ignored", "local_key": "x"}
    )
    assert result["step_id"] == "confirm"
    assert "未启用" in result["description_placeholders"]["zigbee"]
    result = await hass.config_entries.flow.async_configure(fid, {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["gw_dev"] == ""
    assert result["data"]["local_key"] == ""
    entry = result["result"]
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.tuya_coord is None
    assert entry.runtime_data.knx is None
    assert FT.instances == []
    assert entry.options["devices"] == []


async def test_cancel_flow_leaves_no_entry_or_leftover(hass, fakes):
    FG, FT = fakes
    fid, _ = await _start_manual(hass)
    assert FG.instances, "登录验证应创建过 gateway 实例"
    hass.config_entries.flow.async_abort(fid)
    await hass.async_block_till_done()
    assert hass.config_entries.flow.async_progress() == []
    assert hass.config_entries.async_entries(DOMAIN) == []
    assert all(g.session.closed >= 1 for g in FG.instances)
    assert FT.instances == []


async def test_gateway_errors_keep_typed_values(hass, fakes):
    FG, _FT = fakes
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    fid = result["flow_id"]
    await hass.config_entries.flow.async_configure(fid, {"next_step_id": "manual"})
    result = await hass.config_entries.flow.async_configure(
        fid, {"host": "http://bad", "username": "admin", "password": "pw"}
    )
    assert result["errors"]["host"] == "invalid_host"
    assert _suggested(result["data_schema"], "host") == "http://bad"
    assert _suggested(result["data_schema"], "username") == "admin"

    FG.login_behavior = "conn"
    result = await hass.config_entries.flow.async_configure(
        fid, {"host": "192.168.1.2", "username": "admin", "password": "pw"}
    )
    assert result["errors"]["base"] == "cannot_connect"
    assert _suggested(result["data_schema"], "host") == "192.168.1.2"

    FG.login_behavior = "auth"
    result = await hass.config_entries.flow.async_configure(
        fid, {"host": "192.168.1.2", "username": "admin", "password": "pw"}
    )
    assert result["errors"]["base"] == "invalid_auth"
    assert _suggested(result["data_schema"], "host") == "192.168.1.2"
    hass.config_entries.flow.async_abort(fid)


async def test_reconfigure_prefill_and_blank_keeps_values(hass, fakes):
    entry = make_entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    before = dict(entry.data)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id}
    )
    assert result["step_id"] == "reconfigure"
    assert _default(result["data_schema"], "username") == "admin"
    assert _default(result["data_schema"], "gw_dev") == "gwdev"
    # password / local_key 不回显旧值
    assert _suggested(result["data_schema"], "password") in (None, "")
    assert _suggested(result["data_schema"], "local_key") in (None, "")

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"username": "", "password": "", "gw_dev": "", "local_key": ""},
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert dict(entry.data) == before
    assert entry.state is ConfigEntryState.LOADED


async def test_reconfigure_wrong_auth_keeps_entities(hass, fakes):
    FG, _FT = fakes
    entry = make_entry(entry_id="reconfwrong")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    ac1 = _ent_id(hass, entry.entry_id, "ac1")
    before = hass.states.get(ac1).state
    assert before == "cool"

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id}
    )
    fid = result["flow_id"]
    FG.login_behavior = "auth"
    result = await hass.config_entries.flow.async_configure(
        fid,
        {"username": "admin", "password": "wrong", "gw_dev": "gwdev", "local_key": "key"},
    )
    assert result["errors"]["base"] == "invalid_auth"
    assert entry.data["password"] == "pw"
    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.get(ac1).state == before
    hass.config_entries.flow.async_abort(fid)


async def test_reconfigure_enables_tuya_and_creates_light_entity(hass, fakes):
    FG, FT = fakes
    data = dict(DATA, gw_dev="", local_key="")
    entry = make_entry(data=data, entry_id="reconfenable")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.tuya_coord is None
    assert _ent_id(hass, entry.entry_id, "light1") is None
    assert FT.instances == []

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"username": "admin", "password": "", "gw_dev": "gwdev", "local_key": "key"},
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.data["gw_dev"] == "gwdev"
    assert entry.data["local_key"] == "key"
    assert entry.runtime_data.tuya_coord is not None
    assert FT.instances
    light = _ent_id(hass, entry.entry_id, "light1")
    assert light is not None
    assert hass.states.get(light).state == "on"
    await hass.services.async_call(
        "light", "turn_off", {"entity_id": light}, blocking=True
    )
    assert ("a4c1380000000000", "25", False) in FT.instances[-1].set_calls


async def test_auth_failure_reauth_success_reloads_and_keeps_options(hass, fakes):
    FG, _FT = fakes
    entry = make_entry(entry_id="reauthgap")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    old_rt = entry.runtime_data
    options_before = copy.deepcopy(dict(entry.options))

    # simulate password invalid → ConfigEntryAuthFailed → reauth flow
    gw = FG.instances[-1]
    gw.raise_auth = True
    await old_rt.knx.async_refresh()
    await hass.async_block_till_done()
    flows = [
        f for f in hass.config_entries.flow.async_progress()
        if f["context"].get("source") == "reauth"
    ]
    assert flows
    result = await hass.config_entries.flow.async_configure(
        flows[0]["flow_id"], {"password": "newpw"}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data["password"] == "newpw"
    assert entry.data["username"] == "admin"
    assert entry.options == options_before
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data is not old_rt
    ac1 = _ent_id(hass, entry.entry_id, "ac1")
    assert hass.states.get(ac1).state == "cool"


async def test_auth_failure_on_command_raises_homeassistant_error(hass, fakes):
    FG, _FT = fakes
    entry = make_entry(entry_id="authcmd")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    from custom_components.zsh_bridge.gateway import GatewayAuthError

    gw = FG.instances[-1]
    ac1 = _ent_id(hass, entry.entry_id, "ac1")

    def _raise_auth(*_a):
        raise GatewayAuthError("fake auth on control")

    gw.control_knx = _raise_auth
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "climate", "turn_on", {"entity_id": ac1}, blocking=True
        )
    await hass.async_block_till_done()
    assert any(
        f["context"].get("source") == "reauth"
        for f in hass.config_entries.flow.async_progress()
    )


async def test_passwords_not_in_flow_errors_or_logs(hass, fakes, caplog):
    import logging

    caplog.set_level(logging.DEBUG)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    fid = result["flow_id"]
    await hass.config_entries.flow.async_configure(fid, {"next_step_id": "manual"})
    secret = "PW-SENTINEL-9f3a"
    fakes[0].login_behavior = "auth"
    result = await hass.config_entries.flow.async_configure(
        fid, {"host": "192.168.1.2", "username": "admin", "password": secret}
    )
    assert result["errors"]["base"] == "invalid_auth"
    text = caplog.text + repr(result)
    assert secret not in text


async def test_host_uniqueness_is_case_insensitive(hass, fakes):
    """回归：设计 §2.1 要求 unique_id = host.strip().lower()。

    第一次 `MyHost.local` 成功后，第二次 `myhost.local` 在 gateway 提交那一步就
    abort already_configured（与既有 test_config_flow 的去重时机一致）。
    """

    async def _add(host):
        r = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": "user"}
        )
        fid = r["flow_id"]
        await hass.config_entries.flow.async_configure(
            fid, {"next_step_id": "manual"}
        )
        r = await hass.config_entries.flow.async_configure(
            fid, {"host": host, "username": "admin", "password": "pw"}
        )
        if r["type"] is FlowResultType.ABORT and r.get("reason") == "already_configured":
            return r
        assert r["step_id"] == "tuya", r.get("reason") or r.get("errors")
        await hass.config_entries.flow.async_configure(
            fid, {"tuya_enabled": False}
        )
        return await hass.config_entries.flow.async_configure(fid, {})

    first = await _add("MyHost.local")
    assert first["type"] is FlowResultType.CREATE_ENTRY
    entry = first["result"]
    assert entry.unique_id == "myhost.local"
    assert entry.data["host"] == "myhost.local"
    await hass.async_block_till_done()
    second = await _add("myhost.local")
    assert second["type"] is FlowResultType.ABORT and second["reason"] == "already_configured", \
        second
    # 大写入口同样被去重
    third = await _add("MYHOST.LOCAL")
    assert third["type"] is FlowResultType.ABORT and third["reason"] == "already_configured"

    # reconfigure 路径也别漏：host 也走 strip().lower()（只读占位 + 写回 data）
    ent2 = make_entry(data=dict(DATA, host="MyHost.Local"), entry_id="hostnorm", devices=[])
    ent2.add_to_hass(hass)
    assert await hass.config_entries.async_setup(ent2.entry_id)
    await hass.async_block_till_done()
    rr = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": ent2.entry_id}
    )
    assert rr["description_placeholders"]["host"] == "myhost.local"
    rr = await hass.config_entries.flow.async_configure(
        rr["flow_id"],
        {"username": "admin", "password": "pw", "gw_dev": "gwdev", "local_key": "key"},
    )
    assert rr["type"] is FlowResultType.ABORT
    assert rr["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert ent2.data["host"] == "myhost.local"


async def test_confirm_placeholders_do_not_leak_password_or_localkey(hass, fakes):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    fid = result["flow_id"]
    await hass.config_entries.flow.async_configure(fid, {"next_step_id": "manual"})
    await hass.config_entries.flow.async_configure(
        fid, {"host": "192.168.1.2", "username": "admin", "password": "pw-very-secret"}
    )
    result = await hass.config_entries.flow.async_configure(
        fid, {"tuya_enabled": True, "gw_dev": "gwdev", "local_key": "lk-very-secret"}
    )
    assert result["step_id"] == "confirm"
    ph = result["description_placeholders"]
    blob = " ".join(str(v) for v in ph.values())
    assert "pw-very-secret" not in blob
    assert "lk-very-secret" not in blob
    assert "192.168.1.2" in ph["gateway"]
    assert "登录验证通过" in ph["gateway"]


async def test_import_yaml_error_keeps_pasted_text(hass, fakes):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    fid = result["flow_id"]
    await hass.config_entries.flow.async_configure(
        fid, {"next_step_id": "import_yaml"}
    )
    text = "devices: ["
    result = await hass.config_entries.flow.async_configure(
        fid, {"config_yaml": text, "read_import_file": False}
    )
    assert result["errors"]["base"] == "invalid_yaml"
    assert _suggested(result["data_schema"], "config_yaml") == text
    hass.config_entries.flow.async_abort(fid)
