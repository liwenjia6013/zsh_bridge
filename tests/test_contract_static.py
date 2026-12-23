"""Static contract tests: manifest/hacs.json, no cloud-MQTT residue, docs, i18n."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from custom_components.zsh_bridge import const as c  # noqa: E402
from custom_components.zsh_bridge import validators as v  # noqa: E402
from custom_components.zsh_bridge.const import DOMAIN  # noqa: E402
COMP = ROOT / "custom_components" / "zsh_bridge"
MANIFEST = json.loads((COMP / "manifest.json").read_text())
HACS = json.loads((ROOT / "hacs.json").read_text())
ZH = json.loads((COMP / "translations" / "zh-Hans.json").read_text())
EN = json.loads((COMP / "translations" / "en.json").read_text())
STRINGS = json.loads((COMP / "strings.json").read_text())


def _py_files():
    return sorted(COMP.glob("*.py"))


def _all_text():
    files = list(COMP.rglob("*.py")) + list(COMP.rglob("*.json"))
    files.append(ROOT / "hacs.json")
    return {str(p.relative_to(ROOT)): p.read_text(encoding="utf-8") for p in sorted(files)}


def _error_keys() -> set[str]:
    code = (COMP / "config_flow.py").read_text()
    keys = set(re.findall(r'errors\[[^\]]+\]\s*=\s*"([a-z_]+)"', code))
    keys |= set(re.findall(r'errors\.setdefault\([^,]+,\s*"([a-z_]+)"\)', code))
    keys |= set(re.findall(r'errors=\{"base":\s*"([a-z_]+)"\}', code))
    # "device_not_found" / "device_must_be_object" 是通过 errors={"base": ...} 字面量出的
    keys |= set(re.findall(r'errors=\{"[a-z]+":\s*"([a-z_]+)"\}', code))
    return keys


def test_manifest_and_hacs_json_shape():
    for key in ("domain", "name", "version", "documentation", "issue_tracker",
                "codeowners", "config_flow", "integration_type", "iot_class",
                "requirements"):
        assert key in MANIFEST, f"manifest 缺 {key}"
    assert MANIFEST["domain"] == "zsh_bridge"
    assert re.fullmatch(r"\d+\.\d+\.\d+", MANIFEST["version"])
    assert MANIFEST["config_flow"] is True
    assert MANIFEST["integration_type"] == "hub"
    assert MANIFEST["iot_class"] == "local_polling"
    assert MANIFEST["requirements"] == ["tinytuya==1.22.0"]
    assert MANIFEST["codeowners"] and all(c.startswith("@") for c in MANIFEST["codeowners"])
    assert "github.com" in MANIFEST["documentation"]
    assert "github.com" in MANIFEST["issue_tracker"]

    assert HACS.get("name") == "zsh_bridge"
    assert HACS.get("homeassistant")

    # 不列 HA 核心自带的 requests / PyYAML，不出现其它依赖
    joined = " ".join(MANIFEST["requirements"])
    assert "requests" not in joined and "yaml" not in joined.lower()
    assert len(MANIFEST["requirements"]) == 1


def test_no_cloud_mqtt_residue():
    """用户明确不要巴法云：集成代码/翻译/manifest 里不得有云 MQTT 残留。

    `mqtt` 只允许出现在导入说明里（「mqtt、web 段会被忽略」）——不是要保留 MQTT。
    """
    banned = ("bemfa", "paho", "小爱", "米家", "巴法云", "zhsh")
    for name, text in _all_text().items():
        low = text.lower()
        for word in banned:
            assert word not in low, f"{name} 含 {word}"
    # mqtt 出现的地方只允许是 import 说明
    for name, text in _all_text().items():
        for i, line in enumerate(text.splitlines(), 1):
            if "mqtt" not in line.lower():
                continue
            assert name.endswith(("strings.json", "en.json", "zh-Hans.json")), \
                f"{name}:{i} 出现 mqtt: {line}"
            assert ("mqtt、web" in line or "mqtt and web" in line), \
                f"{name}:{i} 出现非允许的 mqtt: {line}"
    # manifest 无 MQTT 依赖；requirements 仅 tinytuya
    assert not any("mqtt" in r.lower() for r in MANIFEST["requirements"])


def test_no_old_web_console_routes_or_ports():
    for p in _py_files():
        text = p.read_text()
        for needle in ("api/status", "api/cmd", "api/scan", "api/config",
                       "8080", "webui", "aiohttp", "HTTPServer",
                       "scanner", "config_store", "ha_mqtt"):
            assert needle not in text, f"{p.name} 残留 {needle}"
    assert not (COMP / "webui.py").exists()
    assert not (COMP / "bemfa.py").exists()
    assert not (COMP / "ha_mqtt.py").exists()


def test_no_custom_css_or_design_tokens():
    for p in _py_files():
        text = p.read_text()
        assert "--c-" not in text and "<style" not in text.lower(), p.name
        assert "font-family" not in text and "css" not in text.lower(), p.name
        assert not re.search(r"\bstyle\s*=", text), p.name


def test_integration_does_not_import_legacy_top_level_package():
    for p in _py_files():
        text = p.read_text()
        assert not re.search(r"^\s*(?:from|import)\s+zsh_bridge\b(?!\.)", text, re.M), p.name


def test_translations_parity_and_no_missing_error_keys():
    assert STRINGS == EN  # strings.json 是英文源，应与 en.json 同步
    def flat(d, pre=""):
        out = set()
        for k, val in d.items():
            if isinstance(val, dict):
                out |= flat(val, pre + k + ".")
            else:
                out.add(pre + k)
        return out
    assert flat(ZH) == flat(EN)
    err_keys = _error_keys()
    assert err_keys, "没提取到 config_flow 的 error key"
    zh_err = set(ZH["config"]["error"]) | set(ZH["options"]["error"])
    en_err = set(EN["config"]["error"]) | set(EN["options"]["error"])
    assert err_keys <= zh_err, err_keys - zh_err
    assert err_keys <= en_err

    assert set(v.MESSAGES) <= zh_err
    # 2/2 步骤文案与 1/2 一致
    assert ZH["config"]["step"]["gateway"]["title"].startswith("1/2")
    assert ZH["config"]["step"]["tuya"]["title"].startswith("2/2")
    # 所有 error 值在 zh 里是中文（不含裸 key）
    for key, val in ZH["config"]["error"].items():
        assert val and val != key, key


def test_docs_cover_install_options_and_unverified_items():
    readme = (ROOT / "README.md").read_text()
    for needle in ("HACS", "custom_components/zsh_bridge", "Options",
                   "扫描网关设备", "未验证", "zsh_bridge_import.yaml"):
        assert needle in readme, needle
    # 旧 standalone / Docker / 巴法云时代的指令已清出 README
    for gone in ("docker compose stop zsh-bridge", "docker stop zsh-bridge",
                 "zhsh_", "8080", "paho"):
        assert gone not in readme, gone
    design = (ROOT / "docs" / "design.md").read_text()
    assert "未验证" in design
    # 118 条验收仍在文档里
    assert len(re.findall(r"^- \[ \] \*\*[A-Z]", design, re.M)) == 118


def test_option_and_data_keys_are_exactly_the_minimal_set():
    assert set(c.OPTION_KEYS) == {"gateway_poll_interval", "tuya_poll_interval", "devices"}
    assert set(c.DATA_KEYS) == {"host", "username", "password", "gw_dev", "local_key"}
    assert not any("mqtt" in k.lower() or "topic" in k.lower() for k in c.OPTION_KEYS)
    assert not any("uid" in k.lower() for k in c.DATA_KEYS)


def test_no_background_thread_or_mqtt_client_created():
    # 集成不新增线程（tuya_local 的 RLock 不算线程）、无 paho / mqtt 客户端 import
    for p in _py_files():
        text = p.read_text()
        assert "paho" not in text, p.name
        assert re.search(r"\bThread\s*\(", text) is None, p.name
        assert "mqtt." not in text.lower(), p.name


async def test_en_translations_load_runtime(hass):
    from homeassistant.helpers import translation
    from homeassistant.loader import async_get_integration

    integ = await async_get_integration(hass, DOMAIN)
    assert integ.has_translations
    tr = await translation.async_get_translations(hass, "en", "config", {"zsh_bridge"})
    assert tr
    assert any("Gateway" in str(v) or "gateway" in str(v).lower() for v in tr.values())
