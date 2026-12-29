"""Options「HomeKit 同步」清单 — docs/design-homekit-sync.md（U-01…U-50）。"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_registry import RegistryEntryDisabler, RegistryEntryHider
from homeassistant.helpers.entityfilter import FILTER_SCHEMA
from pytest_homeassistant_custom_component.common import MockConfigEntry

from tests.fakes import FakeGateway, FakeTuya
from tests.test_discovery_flow import _make_entry, _options_init, _setup
from tests.test_monitor_flow import devices_45

ROOT = Path(__file__).resolve().parents[1]
COMP = ROOT / "custom_components" / "zsh_bridge"

INCLUDE_DOMAINS = [
    "light",
    "switch",
    "climate",
    "cover",
    "fan",
    "sensor",
    "binary_sensor",
    "media_player",
    "vacuum",
    "lock",
    "number",
    "select",
    "button",
]
MIDEA_EXCLUDES = [f"climate.midea_ac_{i}" for i in range(1, 14)]


def _base_filter() -> dict:
    return {
        "include_domains": list(INCLUDE_DOMAINS),
        "exclude_entities": list(MIDEA_EXCLUDES),
    }


@pytest.fixture
def fakes(monkeypatch):
    FakeGateway.instances.clear()
    FakeTuya.instances.clear()
    FakeGateway.login_behavior = "ok"
    FakeTuya.default_dps_by_cid = {"a4c1380000000000": {"25": True}}
    monkeypatch.setattr("custom_components.zsh_bridge.Gateway", FakeGateway)
    monkeypatch.setattr("custom_components.zsh_bridge.TuyaLocal", FakeTuya)
    monkeypatch.setattr("custom_components.zsh_bridge.config_flow.Gateway", FakeGateway)
    yield FakeGateway, FakeTuya
    FakeTuya.default_dps_by_cid = {"a4c1380000000000": {"25": True}}


@pytest.fixture
async def hk_factory(hass):
    created = []

    def _make(
        entry_id="hk-main",
        title="HASS Bridge:21064",
        options=None,
        state=ConfigEntryState.LOADED,
    ):
        hk = MockConfigEntry(
            domain="homekit",
            entry_id=entry_id,
            title=title,
            data={"mode": "bridge"},
            options=copy.deepcopy(options) if options is not None else {},
            state=state,
        )
        hk.add_to_hass(hass)
        created.append(hk)
        return hk

    yield _make
    for hk in created:
        object.__setattr__(hk, "state", ConfigEntryState.NOT_LOADED)
    await hass.async_block_till_done()


async def _setup_45(hass, entry_id="hk-entry"):
    entry = _make_entry(entry_id, devices_45())
    await _setup(hass, entry)
    return entry


def _zsh_entries(hass, entry):
    reg = er.async_get(hass)
    return [
        e
        for e in er.async_entries_for_config_entry(reg, entry.entry_id)
        if e.platform == "zsh_bridge"
    ]


def _disable_19_and_hide_1(hass, entry):
    """Reproduce the day-one HomeKit picture: 19 disabled + 1 hidden."""
    reg = er.async_get(hass)
    zsh = _zsh_entries(hass, entry)
    lights = [e for e in zsh if e.domain == "light"]
    assert len(lights) == 34
    for e in lights[:19]:
        reg.async_update_entity(e.entity_id, disabled_by=RegistryEntryDisabler.USER)
    hidden = lights[19].entity_id
    reg.async_update_entity(hidden, hidden_by=RegistryEntryHider.USER)
    disabled = {e.entity_id for e in lights[:19]}
    return {
        "disabled": disabled,
        "hidden": hidden,
        "selectable": {e.entity_id for e in zsh if e.entity_id not in disabled},
    }


async def _open_sync(hass, entry):
    fid = await _options_init(hass, entry)
    result = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "homekit_sync"}
    )
    return fid, result


def _field(result, name):
    for key, validator in result["data_schema"].schema.items():
        if getattr(key, "schema", None) == name:
            return key, validator
    raise KeyError(name)


def _default(result, name):
    key, _ = _field(result, name)
    value = key.default
    return value() if callable(value) else value


def _suggested(result, name):
    key, _ = _field(result, name)
    desc = getattr(key, "description", None)
    return desc.get("suggested_value") if isinstance(desc, dict) else None


def _effective_ids(hass, entry, filter_dict):
    """HomeKit's effective rule: filter + hidden/entity_category skip."""
    ef = FILTER_SCHEMA(copy.deepcopy(filter_dict))
    out = set()
    for ent in _zsh_entries(hass, entry):
        if ent.disabled_by is not None or hass.states.get(ent.entity_id) is None:
            continue
        if not ef(ent.entity_id):
            continue
        if (
            (ent.entity_category is not None or ent.hidden_by is not None)
            and not ef.explicitly_included(ent.entity_id)
        ):
            continue
        out.add(ent.entity_id)
    return out


def _choice_values(result):
    _, sel = _field(result, "sync_entities")
    return [o["value"] for o in sel.config["options"]]


def _choice_labels(result):
    _, sel = _field(result, "sync_entities")
    return {o["value"]: o["label"] for o in sel.config["options"]}


async def test_form_lists_26_selectable_defaults_25_and_labels(
    hass, fakes, hk_factory
):
    entry = await _setup_45(hass, "hk-form")
    prep = _disable_19_and_hide_1(hass, entry)
    hk_factory(options={"filter": _base_filter()})
    fid, r = await _open_sync(hass, entry)
    try:
        assert r["type"] is FlowResultType.FORM
        assert r["step_id"] == "homekit_sync"
        ph = r["description_placeholders"]
        assert ph["hk_title"] == "HASS Bridge:21064"
        assert (ph["total"], ph["synced"], ph["disabled"], ph["hidden"], ph["selectable"]) == (
            "45", "25", "19", "1", "26"
        )
        assert ph["disabled_list"]
        assert len(ph["disabled_list"].split(", ")) == 19

        _, sel = _field(r, "sync_entities")
        cfg = sel.config
        assert sel.selector_type == "select"
        assert cfg["multiple"] is True
        assert cfg["mode"] == "list"
        assert cfg["sort"] is False
        values = _choice_values(r)
        assert len(values) == 26 and len(set(values)) == 26
        assert set(values) == prep["selectable"]
        assert not (prep["disabled"] & set(values))
        assert prep["hidden"] in values
        labels = _choice_labels(r)
        assert "(hidden)" in labels[prep["hidden"]]
        assert len(set(labels.values())) == 26

        order = {"light": 0, "climate": 1, "cover": 2, "fan": 3}
        seq = [order[v.split(".", 1)[0]] for v in values]
        assert seq == sorted(seq)

        visible = next(v for v in values if v != prep["hidden"])
        assert labels[visible].startswith(visible.split(".")[0] + " · ")
        assert labels[visible].endswith(" · " + visible)

        default = _default(r, "sync_entities")
        assert len(default) == 25
        assert set(default) == _effective_ids(hass, entry, _base_filter())
        assert prep["hidden"] not in default
        assert _default(r, "select_all") is False
    finally:
        hass.config_entries.options.async_abort(fid)


async def test_default_save_adds_hidden_exclude_and_second_save_is_noop(
    hass, fakes, hk_factory
):
    entry = await _setup_45(hass, "hk-defaults")
    prep = _disable_19_and_hide_1(hass, entry)
    hk = hk_factory(options={"filter": _base_filter()})
    fid, r = await _open_sync(hass, entry)
    default = _default(r, "sync_entities")
    r = await hass.config_entries.options.async_configure(
        fid, {"sync_entities": default, "select_all": False}
    )
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    f = dict(hk.options["filter"])
    assert f["include_domains"] == INCLUDE_DOMAINS
    assert f["exclude_entities"][:13] == MIDEA_EXCLUDES
    assert prep["hidden"] in f["exclude_entities"]
    assert _effective_ids(hass, entry, f) == set(default)
    assert dict(entry.options)["devices"] == [
        d for d in copy.deepcopy(entry.options["devices"])
    ]

    # Opening again shows the just-saved wanted selection; submitting it again
    # makes no change and must not fire the HomeKit entry's update listener.
    fid2, r2 = await _open_sync(hass, entry)
    default2 = _default(r2, "sync_entities")
    assert set(default2) == set(default)
    seen = []

    async def listener(hass, entry):
        seen.append(entry.entry_id)

    hk.add_update_listener(listener)
    before = copy.deepcopy(dict(hk.options))
    r2 = await hass.config_entries.options.async_configure(
        fid2, {"sync_entities": default2, "select_all": False}
    )
    assert r2["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert seen == []
    assert dict(hk.options) == before


async def test_uncheck_writes_exclude_and_preserves_domains_midea_options(
    hass, fakes, hk_factory
):
    entry = await _setup_45(hass, "hk-uncheck")
    prep = _disable_19_and_hide_1(hass, entry)
    flt = _base_filter()
    flt["exclude_domains"] = ["group"]
    flt["include_entity_globs"] = ["sensor.temp*"]
    options = {"filter": flt, "entity_config": {"light.foo": {"name": "x"}}}
    hk = hk_factory(options=options)
    fid, r = await _open_sync(hass, entry)
    default = _default(r, "sync_entities")
    removed = next(v for v in default if v.startswith("light."))
    wanted = sorted(set(default) - {removed})

    r = await hass.config_entries.options.async_configure(
        fid, {"sync_entities": wanted, "select_all": False}
    )
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    new = dict(hk.options["filter"])
    assert new["include_domains"] == flt["include_domains"]
    assert new["exclude_domains"] == ["group"]
    assert new["include_entity_globs"] == ["sensor.temp*"]
    assert new["exclude_entities"][:13] == MIDEA_EXCLUDES
    assert removed in new["exclude_entities"]
    assert prep["hidden"] in new["exclude_entities"]
    assert "include_entities" not in new
    assert dict(hk.options)["entity_config"] == {"light.foo": {"name": "x"}}
    assert _effective_ids(hass, entry, new) == set(wanted)


async def test_hidden_check_adds_include_and_uncheck_adds_exclude(
    hass, fakes, hk_factory
):
    entry = await _setup_45(hass, "hk-hidden")
    prep = _disable_19_and_hide_1(hass, entry)
    hk = hk_factory(options={"filter": _base_filter()})
    fid, r = await _open_sync(hass, entry)
    default = set(_default(r, "sync_entities"))
    hidden = prep["hidden"]
    assert hidden not in default

    r = await hass.config_entries.options.async_configure(
        fid, {"sync_entities": sorted(default | {hidden}), "select_all": False}
    )
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    new = dict(hk.options["filter"])
    assert new["include_entities"] == [hidden]
    assert new["exclude_entities"] == MIDEA_EXCLUDES
    assert hidden in _effective_ids(hass, entry, new)

    fid2, r2 = await _open_sync(hass, entry)
    assert set(_default(r2, "sync_entities")) == default | {hidden}
    r2 = await hass.config_entries.options.async_configure(
        fid2, {"sync_entities": sorted(default), "select_all": False}
    )
    assert r2["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    new2 = dict(hk.options["filter"])
    assert hidden not in (new2.get("include_entities") or [])
    assert hidden in new2["exclude_entities"]
    assert hidden not in _effective_ids(hass, entry, new2)


async def test_domain_not_included_is_unchecked_and_check_adds_include(
    hass, fakes, hk_factory
):
    entry = await _setup_45(hass, "hk-domain")
    prep = _disable_19_and_hide_1(hass, entry)
    flt = {"include_domains": ["light"], "exclude_entities": list(MIDEA_EXCLUDES)}
    hk = hk_factory(options={"filter": flt})
    fid, r = await _open_sync(hass, entry)
    assert r["type"] is FlowResultType.FORM
    assert r["description_placeholders"]["synced"] == "14"
    default = set(_default(r, "sync_entities"))
    assert all(v.startswith("light.") for v in default)
    labels = _choice_labels(r)
    climate_id = next(v for v in _choice_values(r) if v.startswith("climate."))
    assert "(domain not included)" in labels[climate_id]

    r = await hass.config_entries.options.async_configure(
        fid, {"sync_entities": sorted(default | {climate_id}), "select_all": False}
    )
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    new = dict(hk.options["filter"])
    assert new["include_domains"] == ["light"]
    assert new["include_entities"] == [climate_id]
    assert climate_id in _effective_ids(hass, entry, new)
    assert prep["hidden"] in new["exclude_entities"]


async def test_select_all_selects_26_including_hidden_excluding_disabled(
    hass, fakes, hk_factory
):
    entry = await _setup_45(hass, "hk-selectall")
    prep = _disable_19_and_hide_1(hass, entry)
    hk = hk_factory(options={"filter": _base_filter()})
    fid, r = await _open_sync(hass, entry)
    r = await hass.config_entries.options.async_configure(
        fid, {"select_all": True, "sync_entities": ["light.not_real"]}
    )
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    new = dict(hk.options["filter"])
    assert new["include_entities"] == [prep["hidden"]]
    assert new["exclude_entities"] == MIDEA_EXCLUDES
    filtered = set(new.get("include_entities", [])) | set(new.get("exclude_entities", []))
    assert not (filtered & prep["disabled"])
    assert _effective_ids(hass, entry, new) == prep["selectable"]


async def test_empty_selection_is_valid_and_excludes_all_selectable(
    hass, fakes, hk_factory
):
    entry = await _setup_45(hass, "hk-empty")
    prep = _disable_19_and_hide_1(hass, entry)
    hk = hk_factory(options={"filter": _base_filter()})
    fid, r = await _open_sync(hass, entry)
    r = await hass.config_entries.options.async_configure(
        fid, {"sync_entities": [], "select_all": False}
    )
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    new = dict(hk.options["filter"])
    assert set(new["exclude_entities"]) == set(MIDEA_EXCLUDES) | prep["selectable"]
    assert _effective_ids(hass, entry, new) == set()


async def test_invalid_selection_redisplays_form_without_writing(
    hass, fakes, hk_factory
):
    entry = await _setup_45(hass, "hk-invalid")
    prep = _disable_19_and_hide_1(hass, entry)
    hk = hk_factory(options={"filter": _base_filter()})
    before = copy.deepcopy(dict(hk.options))
    fid, r = await _open_sync(hass, entry)
    default = _default(r, "sync_entities")

    r = await hass.config_entries.options.async_configure(
        fid, {"sync_entities": ["light.not_a_real_entity"]}
    )
    assert r["type"] is FlowResultType.FORM
    assert r["step_id"] == "homekit_sync"
    assert r["errors"] == {"sync_entities": "invalid_selection"}
    assert _suggested(r, "sync_entities") == ["light.not_a_real_entity"]
    assert dict(hk.options) == before

    disabled_id = next(iter(prep["disabled"]))
    r = await hass.config_entries.options.async_configure(
        fid, {"sync_entities": [disabled_id]}
    )
    assert r["errors"] == {"sync_entities": "invalid_selection"}
    assert dict(hk.options) == before

    r = await hass.config_entries.options.async_configure(
        fid, {"sync_entities": "not-a-list"}
    )
    assert r["type"] is FlowResultType.FORM
    assert r["errors"] == {"sync_entities": "invalid_selection"}
    assert dict(hk.options) == before

    r = await hass.config_entries.options.async_configure(
        fid, {"sync_entities": default, "select_all": False}
    )
    assert r["type"] is FlowResultType.CREATE_ENTRY


async def test_missing_homekit_bridge_shows_menu_and_goes_back_to_init(
    hass, fakes
):
    entry = await _setup_45(hass, "hk-missing")
    fid, r = await _open_sync(hass, entry)
    try:
        assert r["type"] is FlowResultType.MENU
        assert r["step_id"] == "homekit_sync_missing"
        assert list(r["menu_options"]) == ["init"]
        back = await hass.config_entries.options.async_configure(
            fid, {"next_step_id": "init"}
        )
        assert back["type"] is FlowResultType.MENU and back["step_id"] == "init"
    finally:
        hass.config_entries.options.async_abort(fid)


async def test_multiple_bridges_uses_unique_matching_filter_else_refuses(
    hass, fakes, hk_factory
):
    entry = await _setup_45(hass, "hk-multiple")
    hk_factory(entry_id="hk-a", title="HASS Bridge:21064", options={"filter": _base_filter()})
    hk_factory(
        entry_id="hk-b",
        title="HASS Bridge:21063",
        options={"filter": {"include_domains": ["sensor"]}},
    )
    fid, r = await _open_sync(hass, entry)
    assert r["type"] is FlowResultType.FORM
    assert r["step_id"] == "homekit_sync"
    hass.config_entries.options.async_abort(fid)

    hk_factory(entry_id="hk-c", title="HASS Bridge:21065", options={"filter": _base_filter()})
    fid2, r2 = await _open_sync(hass, entry)
    try:
        assert r2["type"] is FlowResultType.MENU
        assert r2["step_id"] == "homekit_sync_multiple"
        assert list(r2["menu_options"]) == ["init"]
        titles = r2["description_placeholders"]["titles"]
        assert "HASS Bridge:21064" in titles and "HASS Bridge:21065" in titles
    finally:
        hass.config_entries.options.async_abort(fid2)


async def test_unloaded_bridge_and_invalid_filter_show_error_step(
    hass, fakes, hk_factory
):
    entry = await _setup_45(hass, "hk-errors")
    hk = hk_factory(
        options={"filter": _base_filter()}, state=ConfigEntryState.NOT_LOADED
    )
    fid, r = await _open_sync(hass, entry)
    try:
        assert r["type"] is FlowResultType.MENU
        assert r["step_id"] == "homekit_sync_error"
        assert r["description_placeholders"]["error"]
        assert list(r["menu_options"]) == ["init"]
    finally:
        hass.config_entries.options.async_abort(fid)

    object.__setattr__(hk, "state", ConfigEntryState.LOADED)
    hass.config_entries.async_update_entry(hk, options={"filter": ["not-a-dict"]})
    fid2, r2 = await _open_sync(hass, entry)
    try:
        assert r2["type"] is FlowResultType.MENU
        assert r2["step_id"] == "homekit_sync_error"
        assert "filter" in r2["description_placeholders"]["error"]
    finally:
        hass.config_entries.options.async_abort(fid2)


async def test_empty_filter_means_all_45_and_submitting_defaults_writes_nothing(
    hass, fakes, hk_factory
):
    entry = await _setup_45(hass, "hk-emptyfilter")
    hk = hk_factory(options={})
    fid, r = await _open_sync(hass, entry)
    ph = r["description_placeholders"]
    assert (ph["total"], ph["synced"], ph["disabled"], ph["hidden"], ph["selectable"]) == (
        "45", "45", "0", "0", "45"
    )
    assert ph["disabled_list"] == "(none)"
    default = _default(r, "sync_entities")
    assert len(default) == 45

    seen = []

    async def listener(hass, entry):
        seen.append(entry.entry_id)

    hk.add_update_listener(listener)
    r = await hass.config_entries.options.async_configure(
        fid, {"sync_entities": default, "select_all": False}
    )
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert seen == []
    assert dict(hk.options) == {}


async def test_submit_re_reads_latest_homekit_filter_and_preserves_it(
    hass, fakes, hk_factory
):
    entry = await _setup_45(hass, "hk-latest")
    hk = hk_factory(
        options={"filter": {"include_domains": ["light", "climate", "cover", "fan"]}}
    )
    fid, r = await _open_sync(hass, entry)
    default = _default(r, "sync_entities")
    assert len(default) == 45

    hass.config_entries.async_update_entry(
        hk,
        options={
            "filter": {
                "include_domains": ["light"],
                "exclude_entities": list(MIDEA_EXCLUDES),
            }
        },
    )
    r = await hass.config_entries.options.async_configure(
        fid, {"sync_entities": default, "select_all": False}
    )
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    new = dict(hk.options["filter"])
    assert new["include_domains"] == ["light"]
    assert set(new["include_entities"]) == {
        eid for eid in default if not eid.startswith("light.")
    }
    assert _effective_ids(hass, entry, new) == set(default)


async def test_update_exception_returns_error_and_changes_nothing(
    hass, fakes, hk_factory, monkeypatch
):
    entry = await _setup_45(hass, "hk-exc")
    _disable_19_and_hide_1(hass, entry)
    hk = hk_factory(options={"filter": _base_filter()})
    before = copy.deepcopy(dict(hk.options))
    before_zsh = copy.deepcopy(dict(entry.options))
    fid, r = await _open_sync(hass, entry)
    default = _default(r, "sync_entities")
    removed = next(v for v in default if v.startswith("light."))

    orig = hass.config_entries.async_update_entry

    def boom(entry, *args, **kwargs):
        if entry.domain == "homekit":
            raise RuntimeError("homekit-update-boom")
        return orig(entry, *args, **kwargs)

    monkeypatch.setattr(hass.config_entries, "async_update_entry", boom)
    r = await hass.config_entries.options.async_configure(
        fid,
        {
            "sync_entities": sorted(set(default) - {removed}),
            "select_all": False,
        },
    )
    assert r["type"] is FlowResultType.MENU
    assert r["step_id"] == "homekit_sync_error"
    assert "homekit-update-boom" in r["description_placeholders"]["error"]
    assert dict(hk.options) == before
    assert dict(entry.options) == before_zsh
    hass.config_entries.options.async_abort(fid)


async def test_update_listener_once_entities_unchanged_and_zsh_not_reloaded(
    hass, fakes, hk_factory, monkeypatch
):
    entry = await _setup_45(hass, "hk-listener")
    _disable_19_and_hide_1(hass, entry)
    hk = hk_factory(options={"filter": _base_filter()})
    before_entities = [
        (e.entity_id, e.unique_id, e.device_id) for e in _zsh_entries(hass, entry)
    ]
    seen = []

    async def listener(hass, entry):
        seen.append(entry.entry_id)

    hk.add_update_listener(listener)
    reloads = []

    async def fake_reload(entry_id):
        reloads.append(entry_id)

    scheduled = []
    monkeypatch.setattr(hass.config_entries, "async_reload", fake_reload)
    monkeypatch.setattr(
        hass.config_entries,
        "async_schedule_reload",
        lambda entry_id: scheduled.append(entry_id),
    )
    fid, r = await _open_sync(hass, entry)
    default = _default(r, "sync_entities")
    removed = next(v for v in default if v.startswith("light."))
    r = await hass.config_entries.options.async_configure(
        fid,
        {
            "sync_entities": sorted(set(default) - {removed}),
            "select_all": False,
        },
    )
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert seen == [hk.entry_id]
    assert reloads == []
    assert scheduled == []
    after_entities = [
        (e.entity_id, e.unique_id, e.device_id) for e in _zsh_entries(hass, entry)
    ]
    assert sorted(after_entities) == sorted(before_entities)
    assert len(after_entities) == 45


async def test_zh_runtime_labels_use_translated_hidden_tag(
    hass, fakes, hk_factory
):
    old_language = hass.config.language
    hass.config.language = "zh-Hans"
    try:
        entry = await _setup_45(hass, "hk-zh")
        prep = _disable_19_and_hide_1(hass, entry)
        hk_factory(options={"filter": _base_filter()})
        fid, r = await _open_sync(hass, entry)
        try:
            labels = _choice_labels(r)
            assert "（已隐藏）" in labels[prep["hidden"]]
            assert "、" in r["description_placeholders"]["disabled_list"]
        finally:
            hass.config_entries.options.async_abort(fid)
    finally:
        hass.config.language = old_language


def test_homekit_sync_translations_and_menu_contract():
    zh = json.loads((COMP / "translations" / "zh-Hans.json").read_text())
    en = json.loads((COMP / "translations" / "en.json").read_text())
    strings = json.loads((COMP / "strings.json").read_text())
    assert strings == en

    assert zh["options"]["step"]["init"]["menu_options"]["homekit_sync"] == "HomeKit 同步"
    assert en["options"]["step"]["init"]["menu_options"]["homekit_sync"] == "HomeKit sync"
    ph_names = {
        "hk_title", "total", "synced", "disabled", "hidden", "selectable", "disabled_list"
    }
    for doc in (zh, en):
        step = doc["options"]["step"]["homekit_sync"]
        assert "HomeKit" in step["title"]
        assert set(re.findall(r"\{(\w+)\}", step["description"])) == ph_names
        assert set(step["data"]) == {"sync_entities", "select_all"}
        assert step["hidden_tag"] and step["domain_missing_tag"]
        assert doc["options"]["step"]["homekit_sync_missing"]["menu_options"]["init"]
        assert set(re.findall(r"\{(\w+)\}", doc["options"]["step"]["homekit_sync_multiple"]["description"])) == {"titles"}
        assert set(re.findall(r"\{(\w+)\}", doc["options"]["step"]["homekit_sync_error"]["description"])) == {"error"}
        assert doc["options"]["error"]["homekit_filter_invalid"]

    # zh and en have exactly the same leaf keys (HA placeholder parity runs on them too)
    def flat(d, prefix=""):
        out = set()
        for k, val in d.items():
            if isinstance(val, dict):
                out |= flat(val, prefix + k + ".")
            else:
                out.add(prefix + k)
        return out

    assert flat(zh) == flat(en)
