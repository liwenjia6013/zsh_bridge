"""Validator / import-export tests (no HA needed)."""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from custom_components.zsh_bridge import validators as v

ROOT = Path(__file__).resolve().parents[1]
RAW = yaml.safe_load((ROOT / "config" / "config.example.yaml").read_text())
CONFIG_TEXT = (ROOT / "config" / "config.example.yaml").read_text()


def test_example_config_normalises_to_8_devices():
    devices, warnings, probs = v.validate_devices(RAW["devices"])
    assert probs == []
    assert warnings == []
    assert len(devices) == 8
    assert sum(1 for d in devices if d["type"] == "ac") == 5
    assert {d["type"] for d in devices} == {"ac", "thermostat", "freshair", "light"}
    assert all("transport" not in d for d in devices)
    ac1 = devices[0]
    assert ac1["knx"]["2"] == {"addr": "12/4/0", "type": 2}
    light = next(d for d in devices if d["aid"] == "light1")
    assert light["cid"] == "a4c1380000000000"
    assert light["state_dp"] == "25"


def test_parse_import_yaml_ignores_mqtt_web():
    parsed = v.parse_import_yaml(CONFIG_TEXT)
    assert len(parsed["devices"]) == 8
    assert parsed["gateway_poll_interval"] == 8
    assert parsed["tuya_poll_interval"] == 20
    assert parsed["host"] == "192.168.1.100"
    assert "topics" not in parsed and "bemfa_server" not in parsed
    assert "解析成功：8 台设备" in parsed["summary"]
    assert "5 ac" in parsed["summary"]
    assert "KNX 轮询 8 秒" in parsed["summary"]


@pytest.mark.parametrize(
    ("text", "key"),
    [
        ("devices: [", "invalid_yaml"),
        ("foo: 1", "invalid_import"),
        ("devices: {}", "invalid_import"),
    ],
)
def test_import_errors(text, key):
    with pytest.raises(v.ImportProblem) as exc:
        v.parse_import_yaml(text)
    assert exc.value.key == key


def test_import_bad_device_is_blocked():
    bad = yaml.safe_load(CONFIG_TEXT)
    bad["devices"][0]["knx"]["1"]["addr"] = "not-an-address"
    with pytest.raises(v.ImportProblem) as exc:
        v.parse_import_yaml(yaml.safe_dump(bad))
    assert exc.value.key == "invalid_devices"


def test_export_roundtrip():
    devices, _w, _p = v.validate_devices(RAW["devices"])
    options = {
        "gateway_poll_interval": 8,
        "tuya_poll_interval": 20,
        "devices": devices,
    }
    exported = v.export_options_yaml(options)
    for secret in ("password", "gw_dev", "local_key", "username", "host"):
        assert secret not in exported
    parsed = v.parse_import_yaml(exported)
    new_options = v.options_from_import(parsed)
    assert new_options["devices"] == devices
    assert new_options["gateway_poll_interval"] == 8
    assert new_options["tuya_poll_interval"] == 20
    assert "设备 8 → 8" in v.compare_summary(options, new_options)


def test_knx_text_roundtrip_and_errors():
    knx = {"1": {"addr": "12/1/0", "type": 0}, "2": {"addr": "12/4/0", "type": 2}}
    text = v.format_knx_map(knx)
    parsed, probs = v.parse_knx_text(text)
    assert probs == []
    assert parsed == knx

    _, probs = v.parse_knx_text("")
    assert probs[0].key == "knx_map_required"
    _, probs = v.parse_knx_text("not a dict")
    assert probs[0].key == "knx_map_required"
    _, probs = v.parse_knx_text('1: {addr: "bad", type: 0}')
    assert probs[0].key == "invalid_knx_addr"
    _, probs = v.parse_knx_text('1: {addr: "12/1/0", type: 9}')
    assert probs[0].key == "invalid_knx_type"
    _, probs = v.parse_knx_text('abc: {addr: "12/1/0", type: 0}')
    assert probs[0].key == "invalid_dp"


def test_poll_params_bounds():
    ok, errs = v.validate_poll_params(
        {"gateway_poll_interval": 2, "tuya_poll_interval": "3600"}
    )
    assert errs == []
    assert ok == {"gateway_poll_interval": 2, "tuya_poll_interval": 3600}
    for bad in (1, 3601, "abc", None, True):
        _ok, errs = v.validate_poll_params(
            {"gateway_poll_interval": bad, "tuya_poll_interval": 20}
        )
        assert errs and errs[0].key == "invalid_interval"
    _ok, errs = v.validate_poll_params(
        {"gateway_poll_interval": 8, "tuya_poll_interval": 20.5}
    )
    assert errs and errs[0].key == "invalid_interval"


def test_check_host_and_device_validation():
    assert v.check_host("192.168.1.2")[0] == "192.168.1.2"
    for bad in ("", "http://x", "x:80", "x/y", "a" * 254):
        assert v.check_host(bad)[1] == "invalid_host"

    raw = {
        "aid": "ac1",
        "name": "空调1",
        "type": "ac",
        "module": "255",
        "state_dp": "9",
        "knx": {"1": {"addr": "12/1/0", "type": 0}},
    }
    _dev, probs = v.normalize_device(raw)
    assert any(p.key == "state_dp_not_in_knx" for p in probs)

    raw = dict(RAW["devices"][0], temp_min=32, temp_max=16)
    _dev, probs = v.normalize_device(raw)
    assert any(p.key == "temp_range" for p in probs)

    raw = {"aid": "x", "name": "x", "type": "light", "cid": "c", "dp": "x"}
    _dev, probs = v.normalize_device(raw)
    assert any(p.key == "invalid_dp" for p in probs)

    # duplicate cid -> warning only (not blocking)
    two = [
        {"aid": "l1", "name": "l1", "type": "light", "cid": "c1", "dp": "1"},
        {"aid": "l2", "name": "l2", "type": "light", "cid": "c1", "dp": "2"},
    ]
    devices, warnings, probs = v.validate_devices(two)
    assert probs == []
    assert any("同一 cid" in w for w in warnings)


def test_duplicate_dp_text_is_detected():
    text = '1: {addr: "12/1/0", type: 0}\n"1": {addr: "12/1/1", type: 0}'
    knx, probs = v.parse_knx_text(text)
    assert knx == {}
    assert probs and probs[0].key == "duplicate_dp"
    assert probs[0].detail == "1"
