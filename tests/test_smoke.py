"""Smoke: HA 2026.8.3 loads the custom integration and sets up an entry."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from homeassistant.loader import async_get_integration
from pytest_homeassistant_custom_component.common import MockConfigEntry

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from custom_components.zsh_bridge.const import DOMAIN  # noqa: E402


async def test_manifest_and_minimal_entry(hass):
    integration = await async_get_integration(hass, DOMAIN)
    assert integration.version == "1.0.0"
    assert integration.config_flow is True

    manifest = json.loads(
        (ROOT / "custom_components" / "zsh_bridge" / "manifest.json").read_text()
    )
    assert manifest["requirements"] == ["tinytuya==1.22.0"]

    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            "host": "192.168.1.2",
            "username": "admin",
            "password": "pw",
            "gw_dev": "gwdev",
            "local_key": "key",
        },
        options={
            "gateway_poll_interval": 8,
            "tuya_poll_interval": 20,
            "devices": [],
        },
        unique_id="192.168.1.2",
        entry_id="smokeentry",
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state.value == "loaded"
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state.value == "not_loaded"


async def test_zh_translations_load_in_ha(hass):
    from homeassistant.helpers import translation

    integ = await async_get_integration(hass, DOMAIN)
    assert integ.has_translations
    tr = await translation.async_get_translations(
        hass, "zh-Hans", "config", {"zsh_bridge"}
    )
    tr_opts = await translation.async_get_translations(
        hass, "zh-Hans", "options", {"zsh_bridge"}
    )
    assert tr and tr_opts
    assert any("添加智好生活桥" in str(v) for v in tr.values())
    assert any("轮询参数" in str(v) for v in tr_opts.values())
    assert any("网关登录失败" in str(v) for v in tr.values())
