"""Config flow / reconfigure / reauth tests for zsh_bridge (HA 2026.8.3)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from homeassistant.config_entries import (
    SOURCE_REAUTH,
    SOURCE_RECONFIGURE,
    SOURCE_USER,
)
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.zsh_bridge.const import DOMAIN
from tests_ha.fakes import FakeGateway, FakeTuya

ROOT = Path(__file__).resolve().parents[1]
CONFIG_TEXT = (ROOT / "config" / "config.example.yaml").read_text()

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


def _field_names(schema) -> set[str]:
    names = set()
    for key in schema.schema:
        names.add(getattr(key, "schema", str(key)))
    return names


async def _start_user_flow(hass):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "user"
    assert set(result["menu_options"]) == {"manual", "import_yaml"}
    return result


async def test_manual_flow_errors_and_create(hass, fakes):
    FakeGateway = fakes
    result = await _start_user_flow(hass)
    fid = result["flow_id"]
    result = await hass.config_entries.flow.async_configure(
        fid, {"next_step_id": "manual"}
    )
    assert result["step_id"] == "gateway"
    assert _field_names(result["data_schema"]) == {"host", "username", "password"}

    # invalid host does not call login
    before = len(FakeGateway.instances)
    result = await hass.config_entries.flow.async_configure(
        fid, {"host": "http://bad", "username": "admin", "password": "pw"}
    )
    assert result["errors"]["host"] == "invalid_host"
    assert len(FakeGateway.instances) == before

    FakeGateway.login_behavior = "conn"
    result = await hass.config_entries.flow.async_configure(
        fid, {"host": "192.168.1.2", "username": "admin", "password": "pw"}
    )
    assert result["errors"]["base"] == "cannot_connect"

    FakeGateway.login_behavior = "auth"
    result = await hass.config_entries.flow.async_configure(
        fid, {"host": "192.168.1.2", "username": "admin", "password": "pw"}
    )
    assert result["errors"]["base"] == "invalid_auth"

    FakeGateway.login_behavior = "ok"
    result = await hass.config_entries.flow.async_configure(
        fid, {"host": "192.168.1.2", "username": "admin", "password": "pw"}
    )
    assert result["step_id"] == "tuya"
    assert _field_names(result["data_schema"]) == {
        "tuya_enabled", "gw_dev", "local_key"
    }

    result = await hass.config_entries.flow.async_configure(
        fid, {"tuya_enabled": True, "gw_dev": "", "local_key": ""}
    )
    assert result["errors"]["gw_dev"] == "gw_dev_required"
    assert result["errors"]["local_key"] == "local_key_required"

    result = await hass.config_entries.flow.async_configure(
        fid, {"tuya_enabled": True, "gw_dev": "gwdev", "local_key": "key"}
    )
    assert result["step_id"] == "confirm"
    ph = result["description_placeholders"]
    assert "网关：192.168.1.2" in ph["gateway"]
    assert "已启用" in ph["zigbee"]
    assert "设备表为空" in ph["devices"]

    result = await hass.config_entries.flow.async_configure(fid, {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "智好生活桥 (192.168.1.2)"
    assert result["data"] == {
        "host": "192.168.1.2",
        "username": "admin",
        "password": "pw",
        "gw_dev": "gwdev",
        "local_key": "key",
    }
    assert "bemfa_uid" not in result["data"]
    assert result["options"] == {
        "gateway_poll_interval": 8,
        "tuya_poll_interval": 20,
        "devices": [],
    }
    await hass.async_block_till_done()
    entry = result["result"]
    assert entry.state.value == "loaded"

    # duplicate host -> abort already_configured
    result = await _start_user_flow(hass)
    fid = result["flow_id"]
    await hass.config_entries.flow.async_configure(fid, {"next_step_id": "manual"})
    result = await hass.config_entries.flow.async_configure(
        fid, {"host": "192.168.1.2", "username": "admin", "password": "pw"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_import_flow_creates_8_devices(hass, fakes):
    result = await _start_user_flow(hass)
    fid = result["flow_id"]
    result = await hass.config_entries.flow.async_configure(
        fid, {"next_step_id": "import_yaml"}
    )
    assert result["step_id"] == "import_yaml"

    result = await hass.config_entries.flow.async_configure(
        fid, {"config_yaml": CONFIG_TEXT, "read_import_file": False}
    )
    assert result["step_id"] == "import_summary"
    summary = result["description_placeholders"]["summary"]
    assert "解析成功：8 台设备" in summary
    assert "5 ac" in summary and "1 thermostat" in summary
    assert "KNX 轮询 8 秒" in summary

    result = await hass.config_entries.flow.async_configure(fid, {})
    assert result["step_id"] == "gateway"
    host_key = next(
        k for k in result["data_schema"].schema
        if getattr(k, "schema", None) == "host"
    )
    assert host_key.default() == "192.168.1.100"

    result = await hass.config_entries.flow.async_configure(
        fid,
        {"host": "192.168.1.100", "username": "admin", "password": "pw"},
    )
    assert result["step_id"] == "tuya"
    result = await hass.config_entries.flow.async_configure(
        fid, {"tuya_enabled": True, "gw_dev": "gwdev", "local_key": "key"}
    )
    assert result["step_id"] == "confirm"
    assert "设备：8 台（KNX 7 · Zigbee 1）" in result["description_placeholders"]["devices"]
    assert "已启用" in result["description_placeholders"]["zigbee"]

    result = await hass.config_entries.flow.async_configure(fid, {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["host"] == "192.168.1.100"
    options = result["options"]
    assert len(options["devices"]) == 8
    assert options["gateway_poll_interval"] == 8
    assert options["tuya_poll_interval"] == 20
    assert "topics" not in options and "bemfa_enabled" not in options
    await hass.async_block_till_done()


async def test_import_errors_keep_flow_alive(hass, fakes):
    result = await _start_user_flow(hass)
    fid = result["flow_id"]
    result = await hass.config_entries.flow.async_configure(
        fid, {"next_step_id": "import_yaml"}
    )

    result = await hass.config_entries.flow.async_configure(
        fid, {"config_yaml": "devices: [", "read_import_file": False}
    )
    assert result["step_id"] == "import_yaml"
    assert result["errors"]["base"] == "invalid_yaml"

    result = await hass.config_entries.flow.async_configure(
        fid, {"config_yaml": "foo: 1", "read_import_file": False}
    )
    assert result["errors"]["base"] == "invalid_import"

    bad = yaml.safe_load(CONFIG_TEXT)
    bad["devices"][0]["knx"]["1"]["addr"] = "badaddr"
    result = await hass.config_entries.flow.async_configure(
        fid, {"config_yaml": yaml.safe_dump(bad), "read_import_file": False}
    )
    assert result["errors"]["base"] == "invalid_devices"
    assert result["description_placeholders"]["detail"]

    result = await hass.config_entries.flow.async_configure(
        fid, {"config_yaml": CONFIG_TEXT, "read_import_file": False}
    )
    assert result["step_id"] == "import_summary"


async def test_import_from_file_path(hass, fakes):
    import_path = Path(hass.config.path("zsh_bridge_import.yaml"))
    import_path.unlink(missing_ok=True)
    result = await _start_user_flow(hass)
    fid = result["flow_id"]
    result = await hass.config_entries.flow.async_configure(
        fid, {"next_step_id": "import_yaml"}
    )
    result = await hass.config_entries.flow.async_configure(
        fid, {"config_yaml": "", "read_import_file": True}
    )
    assert result["errors"]["base"] == "import_file_missing"

    import_path.write_text(CONFIG_TEXT)
    try:
        result = await hass.config_entries.flow.async_configure(
            fid, {"config_yaml": "", "read_import_file": True}
        )
        assert result["step_id"] == "import_summary"
        assert "8 台设备" in result["description_placeholders"]["summary"]
    finally:
        import_path.unlink(missing_ok=True)


async def _loaded_entry(hass):
    entry = MockConfigEntry(
        domain=DOMAIN,
        entry_id="flowentry",
        unique_id="192.168.1.2",
        data=dict(DATA),
        options={
            "gateway_poll_interval": 8,
            "tuya_poll_interval": 20,
            "devices": [],
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_reconfigure_validates_and_aborts(hass, fakes):
    FakeGateway = fakes
    entry = await _loaded_entry(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id},
    )
    assert result["step_id"] == "reconfigure"
    names = _field_names(result["data_schema"])
    assert "host" not in names
    assert {"username", "password", "gw_dev", "local_key"} <= names
    # host shown read-only via description placeholder
    assert result["description_placeholders"]["host"] == "192.168.1.2"

    fid = result["flow_id"]
    FakeGateway.login_behavior = "auth"
    result = await hass.config_entries.flow.async_configure(
        fid, {"username": "admin", "password": "wrong", "gw_dev": "", "local_key": ""}
    )
    assert result["errors"]["base"] == "invalid_auth"
    assert entry.data["password"] == "pw"

    FakeGateway.login_behavior = "ok"
    result = await hass.config_entries.flow.async_configure(
        fid,
        {"username": "admin", "password": "newpw", "gw_dev": "newdev", "local_key": "newkey"},
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.data["password"] == "newpw"
    assert entry.data["gw_dev"] == "newdev"
    assert entry.data["local_key"] == "newkey"
    assert entry.data["host"] == "192.168.1.2"
    assert entry.options == {
        "gateway_poll_interval": 8,
        "tuya_poll_interval": 20,
        "devices": [],
    }
    assert entry.state.value == "loaded"


async def test_reauth_only_asks_password(hass, fakes):
    FakeGateway = fakes
    entry = await _loaded_entry(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_REAUTH, "entry_id": entry.entry_id},
        data=dict(entry.data),
    )
    assert result["step_id"] == "reauth_confirm"
    assert _field_names(result["data_schema"]) == {"password"}
    assert result["description_placeholders"]["username"] == "admin"
    fid = result["flow_id"]

    FakeGateway.login_behavior = "auth"
    result = await hass.config_entries.flow.async_configure(fid, {"password": "bad"})
    assert result["errors"]["base"] == "invalid_auth"
    assert entry.data["password"] == "pw"

    FakeGateway.login_behavior = "ok"
    result = await hass.config_entries.flow.async_configure(fid, {"password": "recovered"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    await hass.async_block_till_done()
    assert entry.data["password"] == "recovered"
    assert entry.data["username"] == "admin"


def test_translations_have_all_error_keys():
    """Every error key used in code exists in zh-Hans + en translations."""
    import re

    base = ROOT / "custom_components" / "zsh_bridge"
    code = (base / "config_flow.py").read_text()
    keys = set(re.findall(r'errors\[[^\]]+\]\s*=\s*"([a-z_]+)"', code))
    keys |= set(re.findall(r'errors\.setdefault\([^,]+,\s*"([a-z_]+)"\)', code))
    keys |= set(re.findall(r'errors=\{"base":\s*"([a-z_]+)"\}', code))
    assert keys, "no error keys found"
    zh = json.loads((base / "translations" / "zh-Hans.json").read_text())
    en = json.loads((base / "translations" / "en.json").read_text())
    for lang in (zh, en):
        all_err = set(lang["config"]["error"]) | set(lang["options"]["error"])
        missing = keys - all_err
        assert not missing, f"missing error translations: {missing}"
    # key error names from validators MESSAGES too
    from custom_components.zsh_bridge import validators as v

    all_err = set(zh["config"]["error"]) | set(zh["options"]["error"])
    assert set(v.MESSAGES) <= all_err
