"""桥测独立补测：Options「HomeKit 同步」清单（docs/design-homekit-sync.md U-01…U-50）。"""
from __future__ import annotations

import copy
import json
from collections import Counter

import pytest
import voluptuous_serialize
from homeassistant.config_entries import ConfigEntryState
from homeassistant.data_entry_flow import UnknownFlow
from homeassistant.const import EntityCategory
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from tests.test_homekit_sync import (
    MIDEA_EXCLUDES,
    _base_filter,
    _choice_values,
    _default,
    _disable_19_and_hide_1,
    _effective_ids,
    _field,
    _open_sync,
    _setup_45,
    _zsh_entries,
)


def _abort(hass, fid):
    try:
        hass.config_entries.options.async_abort(fid)
    except UnknownFlow:
        pass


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


@pytest.fixture
async def hk_factory(hass):
    created = []

    def _make(entry_id="hk-main", title="HASS Bridge:21064", options=None,
              state=ConfigEntryState.LOADED, data=None):
        hk = MockConfigEntry(
            domain="homekit",
            entry_id=entry_id,
            title=title,
            data=dict(data) if data is not None else {"mode": "bridge"},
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


# ---------------------------------------------------------------------------
# U-17 / U-16 / U-30：默认 25 的构成；entity_category 规则；state 缺失不默认
# ---------------------------------------------------------------------------
async def test_default_25_breakdown_is_14_light_6_climate_4_cover_1_fan(
    hass, fakes, hk_factory
):
    entry = await _setup_45(hass, "hkg-breakdown")
    _disable_19_and_hide_1(hass, entry)
    hk_factory(options={"filter": _base_filter()})
    fid, r = await _open_sync(hass, entry)
    try:
        default = _default(r, "sync_entities")
        assert len(default) == 25
        assert Counter(e.split(".", 1)[0] for e in default) == {
            "light": 14, "climate": 6, "cover": 4, "fan": 1,
        }
        assert r["description_placeholders"]["synced"] == "25"
    finally:
        _abort(hass, fid)


async def test_entity_category_is_blocked_unless_explicitly_included(
    hass, fakes, hk_factory
):
    entry = await _setup_45(hass, "hkg-category")
    reg = er.async_get(hass)
    zsh = _zsh_entries(hass, entry)
    ent = next(e for e in zsh if e.domain == "light")
    reg.async_update_entity(ent.entity_id, entity_category=EntityCategory.DIAGNOSTIC)
    hk = hk_factory(options={"filter": _base_filter()})

    fid, r = await _open_sync(hass, entry)
    try:
        default = set(_default(r, "sync_entities"))
        assert ent.entity_id not in default
        assert r["description_placeholders"]["synced"] == "44"
        assert len(_choice_values(r)) == 45  # still selectable
        wanted = sorted(default | {ent.entity_id})
        r2 = await hass.config_entries.options.async_configure(
            fid, {"sync_entities": wanted, "select_all": False}
        )
        assert r2["type"] is FlowResultType.CREATE_ENTRY
    finally:
        _abort(hass, fid)
    await hass.async_block_till_done()
    f = hk.options.get("filter") or {}
    assert ent.entity_id in (f.get("include_entities") or [])
    assert ent.entity_id in _effective_ids(hass, entry, f)


async def test_missing_state_entity_is_not_default_included(hass, fakes, hk_factory):
    entry = await _setup_45(hass, "hkg-nostate")
    zsh = _zsh_entries(hass, entry)
    ent = next(e for e in zsh if e.domain == "light")
    hass.states.async_remove(ent.entity_id)
    hk_factory(options={"filter": _base_filter()})

    fid, r = await _open_sync(hass, entry)
    try:
        default = _default(r, "sync_entities")
        assert ent.entity_id not in default
        assert r["description_placeholders"]["synced"] == "44"
        assert ent.entity_id in _choice_values(r)  # 仍可勾
    finally:
        _abort(hass, fid)


# ---------------------------------------------------------------------------
# U-04：area（entity 优先 / device 兜底）排序
# ---------------------------------------------------------------------------
async def test_area_sorting_uses_entity_area_or_device_area(hass, fakes, hk_factory):
    from homeassistant.helpers import area_registry as ar

    entry = await _setup_45(hass, "hkg-area")
    areg = ar.async_get(hass)
    aaa = areg.async_create("AAA区")
    zzz = areg.async_create("ZZZ区")
    zsh = [e for e in _zsh_entries(hass, entry) if e.domain == "light"]
    e_aaa = zsh[0]
    e_zzz = next(e for e in zsh if e.device_id != e_aaa.device_id)
    reg = er.async_get(hass)
    reg.async_update_entity(e_aaa.entity_id, area_id=aaa.id)
    dr.async_get(hass).async_update_device(e_zzz.device_id, area_id=zzz.id)
    hk_factory(options={"filter": _base_filter()})

    fid, r = await _open_sync(hass, entry)
    try:
        values = _choice_values(r)
        assert values.index(e_aaa.entity_id) < values.index(e_zzz.entity_id)
    finally:
        _abort(hass, fid)


# ---------------------------------------------------------------------------
# U-19 / U-37：disabled、其他集成 filter 条目保持原样
# ---------------------------------------------------------------------------
async def test_disabled_and_foreign_filter_entries_are_preserved(hass, fakes, hk_factory):
    entry = await _setup_45(hass, "hkg-keep")
    prep = _disable_19_and_hide_1(hass, entry)
    disabled = sorted(prep["disabled"])
    d1, d2 = disabled[0], disabled[1]
    flt = _base_filter()
    flt["include_entities"] = [d1, "light.other_integration_x"]
    flt["exclude_entities"] = list(MIDEA_EXCLUDES) + [d2, "switch.foreign_y"]
    hk = hk_factory(options={"filter": flt})

    fid, r = await _open_sync(hass, entry)
    try:
        default = _default(r, "sync_entities")
        wanted = set(default)
        sel = set(_choice_values(r))
        r2 = await hass.config_entries.options.async_configure(
            fid, {"sync_entities": sorted(wanted), "select_all": False}
        )
        assert r2["type"] is FlowResultType.CREATE_ENTRY
    finally:
        _abort(hass, fid)
    await hass.async_block_till_done()
    new = hk.options["filter"]
    assert new["include_domains"] == flt["include_domains"]
    # disabled zsh / other integration entries preserved (only selectable zsh may move)
    assert d1 in new.get("include_entities", [])
    assert "light.other_integration_x" in new["include_entities"]
    assert d2 in new["exclude_entities"]
    assert "switch.foreign_y" in new["exclude_entities"]
    # prefix order of non-selectable excludes untouched; hidden (unchecked, domain
    # included but blocked) gets excluded per design §5.2 pseudocode
    kept = [x for x in flt["exclude_entities"] if x not in sel]
    assert new["exclude_entities"][:len(kept)] == kept
    assert prep["hidden"] in new["exclude_entities"][len(kept):]
    assert _effective_ids(hass, entry, new) == wanted


# ---------------------------------------------------------------------------
# U-35 / U-36：勾回在 exclude 里的实体 → 移出 exclude、不额外加 include；
# 取消一个 include_entities 里的实体 → 移出 include、加 exclude
# ---------------------------------------------------------------------------
async def test_check_removes_exclude_and_does_not_add_unneeded_include(
    hass, fakes, hk_factory
):
    entry = await _setup_45(hass, "hkg-reinclude")
    zsh = [e for e in _zsh_entries(hass, entry) if e.domain == "light"]
    target = zsh[0].entity_id
    flt = _base_filter()
    flt["exclude_entities"] = list(MIDEA_EXCLUDES) + [target]
    hk = hk_factory(options={"filter": flt})

    fid, r = await _open_sync(hass, entry)
    try:
        default = set(_default(r, "sync_entities"))
        assert target not in default and len(default) == 44
        r2 = await hass.config_entries.options.async_configure(
            fid, {"sync_entities": sorted(default | {target}), "select_all": False}
        )
        assert r2["type"] is FlowResultType.CREATE_ENTRY
    finally:
        _abort(hass, fid)
    await hass.async_block_till_done()
    new = hk.options["filter"]
    assert target not in new["exclude_entities"]
    assert new["exclude_entities"] == list(MIDEA_EXCLUDES)
    assert not new.get("include_entities")  # domain 已包含 → 不乱加 include
    assert _effective_ids(hass, entry, new) == set(default | {target})


async def test_uncheck_removes_include_entity_and_adds_exclude(hass, fakes, hk_factory):
    entry = await _setup_45(hass, "hkg-uninclude")
    zsh = [e for e in _zsh_entries(hass, entry) if e.domain == "light"]
    target = zsh[0].entity_id
    flt = _base_filter()
    flt["include_entities"] = [target]
    hk = hk_factory(options={"filter": flt})

    fid, r = await _open_sync(hass, entry)
    try:
        default = set(_default(r, "sync_entities"))
        assert target in default
        r2 = await hass.config_entries.options.async_configure(
            fid, {"sync_entities": sorted(default - {target}), "select_all": False}
        )
        assert r2["type"] is FlowResultType.CREATE_ENTRY
    finally:
        _abort(hass, fid)
    await hass.async_block_till_done()
    new = hk.options["filter"]
    assert target not in new.get("include_entities", [])
    assert target in new["exclude_entities"]
    assert _effective_ids(hass, entry, new) == set(default - {target})


# ---------------------------------------------------------------------------
# U-25：空 filter 全包含；取消一个 → 只写 exclude_entities，不乱写 include
# ---------------------------------------------------------------------------
async def test_empty_filter_uncheck_writes_only_exclude(hass, fakes, hk_factory):
    entry = await _setup_45(hass, "hkg-empty-uncheck")
    zsh = [e for e in _zsh_entries(hass, entry) if e.domain == "light"]
    target = zsh[0].entity_id
    hk = hk_factory(options={})

    fid, r = await _open_sync(hass, entry)
    try:
        assert r["description_placeholders"]["synced"] == "45"
        default = set(_default(r, "sync_entities"))
        assert len(default) == 45
        r2 = await hass.config_entries.options.async_configure(
            fid, {"sync_entities": sorted(default - {target}), "select_all": False}
        )
        assert r2["type"] is FlowResultType.CREATE_ENTRY
    finally:
        _abort(hass, fid)
    await hass.async_block_till_done()
    new = hk.options["filter"]
    assert new == {"exclude_entities": [target]}
    assert _effective_ids(hass, entry, new) == set(default - {target})


# ---------------------------------------------------------------------------
# U-28 / U-42：外部改 filter 后重新打开 → 默认按最新 filter
# ---------------------------------------------------------------------------
async def test_reopen_after_external_filter_change_sees_latest_defaults(
    hass, fakes, hk_factory
):
    entry = await _setup_45(hass, "hkg-reopen")
    hk = hk_factory(options={"filter": _base_filter()})
    fid, r = await _open_sync(hass, entry)
    assert r["description_placeholders"]["synced"] == "45"
    _abort(hass, fid)

    hass.config_entries.async_update_entry(
        hk, options={"filter": {"include_domains": ["light"]}}
    )
    fid2, r2 = await _open_sync(hass, entry)
    try:
        assert r2["step_id"] == "homekit_sync"
        assert r2["description_placeholders"]["synced"] == "34"
        assert all(v.startswith("light.") for v in _default(r2, "sync_entities"))
    finally:
        _abort(hass, fid2)


# ---------------------------------------------------------------------------
# U-21：accessory 模式不算 bridge；缺 mode 默认 bridge；不硬编码 id
# ---------------------------------------------------------------------------
async def test_accessory_mode_ignored_and_default_mode_is_bridge(
    hass, fakes, hk_factory
):
    entry = await _setup_45(hass, "hkg-mode")
    acc = hk_factory(
        entry_id="hk-acc", title="Accessory:123", options={"mode": "accessory"},
        data={"mode": "bridge"},
    )
    fid, r = await _open_sync(hass, entry)
    assert r["step_id"] == "homekit_sync_missing"
    _abort(hass, fid)

    plain = hk_factory(entry_id="hk-plain", title="Plain Bridge", options={}, data={})
    fid2, r2 = await _open_sync(hass, entry)
    try:
        assert r2["step_id"] == "homekit_sync"
        assert r2["description_placeholders"]["hk_title"] == "Plain Bridge"
    finally:
        _abort(hass, fid2)
    assert plain.entry_id == "hk-plain" and acc.entry_id == "hk-acc"


# ---------------------------------------------------------------------------
# U-27：多种坏的 filter 结构 → error 菜单、不写
# ---------------------------------------------------------------------------
async def test_malformed_filter_variants_go_error_without_writing(
    hass, fakes, hk_factory
):
    entry = await _setup_45(hass, "hkg-badfilter")
    hk = hk_factory(options={"filter": _base_filter()})
    bads = [
        {"include_entities": [123]},
        {"exclude_entities": "x"},
        {"include_domains": ["light"], "exclude_entities": None},
    ]
    for bad in bads:
        hass.config_entries.async_update_entry(hk, options={"filter": copy.deepcopy(bad)})
        before = copy.deepcopy(dict(hk.options))
        fid, r = await _open_sync(hass, entry)
        try:
            assert r["type"] is FlowResultType.MENU
            assert r["step_id"] == "homekit_sync_error"
            assert list(r["menu_options"]) == ["init"]
            assert dict(hk.options) == before
        finally:
            _abort(hass, fid)


# ---------------------------------------------------------------------------
# U-13 / U-10：非字符串 items 的 invalid；select_all 优先
# ---------------------------------------------------------------------------
async def test_invalid_selection_non_string_and_select_all_priority(
    hass, fakes, hk_factory
):
    entry = await _setup_45(hass, "hkg-invalid2")
    prep = _disable_19_and_hide_1(hass, entry)
    hk = hk_factory(options={"filter": _base_filter()})
    before = copy.deepcopy(dict(hk.options))
    fid, r = await _open_sync(hass, entry)
    try:
        for bad in ([123], [None], {"light.x": True}):
            r = await hass.config_entries.options.async_configure(
                fid, {"sync_entities": bad, "select_all": False}
            )
            assert r["type"] is FlowResultType.FORM
            assert r["errors"].get("sync_entities") == "invalid_selection"
            assert dict(hk.options) == before
        # select_all=True 忽略 sync_entities 里的垃圾值 → 成功，含 hidden、不含 disabled
        r = await hass.config_entries.options.async_configure(
            fid, {"sync_entities": ["not-real"], "select_all": True}
        )
        assert r["type"] is FlowResultType.CREATE_ENTRY
    finally:
        _abort(hass, fid)
    await hass.async_block_till_done()
    new = hk.options["filter"]
    assert prep["hidden"] in (new.get("include_entities") or [])
    assert _effective_ids(hass, entry, new) == prep["selectable"]
    assert not (set(new.get("include_entities", [])) & prep["disabled"])


# ---------------------------------------------------------------------------
# U-39 / U-40 / U-38：只调一次 HomeKit update；zsh options/data deep-equal；
# 同选择第二次不 update
# ---------------------------------------------------------------------------
async def test_update_once_homekit_zsh_untouched_and_repeat_is_noop(
    hass, fakes, hk_factory, monkeypatch
):
    entry = await _setup_45(hass, "hkg-update-count")
    _disable_19_and_hide_1(hass, entry)
    hk = hk_factory(options={"filter": _base_filter()})
    before_zsh_opts = copy.deepcopy(dict(entry.options))
    before_data = copy.deepcopy(dict(entry.data))
    before_hk = copy.deepcopy(dict(hk.options))

    calls = []
    orig_update = hass.config_entries.async_update_entry

    def spy(entry_, *args, **kwargs):
        calls.append(entry_.domain)
        return orig_update(entry_, *args, **kwargs)

    monkeypatch.setattr(hass.config_entries, "async_update_entry", spy)
    scheduled = []
    monkeypatch.setattr(
        hass.config_entries, "async_schedule_reload",
        lambda entry_id: scheduled.append(entry_id),
    )

    fid, r = await _open_sync(hass, entry)
    default = _default(r, "sync_entities")
    removed = next(v for v in default if v.startswith("light."))
    wanted = sorted(set(default) - {removed})
    r = await hass.config_entries.options.async_configure(
        fid, {"sync_entities": wanted, "select_all": False}
    )
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    assert calls.count("homekit") == 1
    assert dict(entry.options) == before_zsh_opts
    assert dict(entry.data) == before_data
    assert scheduled == []  # zsh 不 reload
    f_after_first = copy.deepcopy(dict(hk.options["filter"]))
    assert f_after_first != before_hk["filter"]

    # 再开一次，提交同一选择 → 不再调 async_update_entry
    calls.clear()
    fid2, r2 = await _open_sync(hass, entry)
    assert set(_default(r2, "sync_entities")) == set(wanted)
    r2 = await hass.config_entries.options.async_configure(
        fid2, {"sync_entities": wanted, "select_all": False}
    )
    assert r2["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert calls.count("homekit") == 0
    assert dict(hk.options["filter"]) == f_after_first


# ---------------------------------------------------------------------------
# U-12 / U-31：打开/关闭不提交 → 只读、零写入
# ---------------------------------------------------------------------------
async def test_open_and_abort_is_read_only(hass, fakes, hk_factory):
    entry = await _setup_45(hass, "hkg-readonly")
    _disable_19_and_hide_1(hass, entry)
    hk = hk_factory(options={"filter": _base_filter()})
    before_hk = copy.deepcopy(dict(hk.options))
    before_zsh = copy.deepcopy(dict(entry.options))
    before_entities = sorted(
        (e.entity_id, e.unique_id, e.device_id) for e in _zsh_entries(hass, entry)
    )
    seen = []

    async def listener(h, e):
        seen.append(e.entry_id)

    hk.add_update_listener(listener)
    fid, r = await _open_sync(hass, entry)
    assert r["step_id"] == "homekit_sync"
    assert dict(hk.options) == before_hk
    _abort(hass, fid)
    await hass.async_block_till_done()
    assert dict(hk.options) == before_hk
    assert dict(entry.options) == before_zsh
    assert seen == []
    assert sorted(
        (e.entity_id, e.unique_id, e.device_id) for e in _zsh_entries(hass, entry)
    ) == before_entities


# ---------------------------------------------------------------------------
# 表单 schema 可被真实 HA 序列化（自定义 SelectSelector 子类仍可序列化）
# ---------------------------------------------------------------------------
async def test_homekit_sync_form_schema_is_serializable(hass, fakes, hk_factory):
    entry = await _setup_45(hass, "hkg-serialize")
    _disable_19_and_hide_1(hass, entry)
    hk_factory(options={"filter": _base_filter()})
    fid, r = await _open_sync(hass, entry)
    try:
        out = voluptuous_serialize.convert(
            r["data_schema"], custom_serializer=cv.custom_serializer
        )
        json.dumps(out)
        by = {f["name"]: f for f in out}
        assert set(by) == {"sync_entities", "select_all"}
        sel = by["sync_entities"]["selector"]["select"]
        assert sel["multiple"] is True and sel["mode"] == "list"
        assert len(sel["options"]) == 26
        # invalid rerender schema also serializable
        r2 = await hass.config_entries.options.async_configure(
            fid, {"sync_entities": "not-a-list"}
        )
        out2 = voluptuous_serialize.convert(
            r2["data_schema"], custom_serializer=cv.custom_serializer
        )
        json.dumps(out2)
    finally:
        _abort(hass, fid)


# ---------------------------------------------------------------------------
# U-27 边界：HA FILTER_SCHEMA 会接受单字符串 include_entities（ensure_list）；
# 当前实现把它按“字符”迭代 → 表单能打开，但提交默认选择就报 Entity ID l 无效。
# ---------------------------------------------------------------------------
async def test_string_include_entities_filter_is_rejected_or_saved_cleanly(
    hass, fakes, hk_factory
):
    entry = await _setup_45(hass, "hkg-string-entities")
    zsh = [e for e in _zsh_entries(hass, entry) if e.domain == "light"]
    target = zsh[0].entity_id
    # FILTER_SCHEMA 接受字符串（内部 ensure_list 成 [target]）
    hk = hk_factory(
        options={"filter": {"include_domains": ["light"], "include_entities": target}}
    )
    fid, r = await _open_sync(hass, entry)
    try:
        # 若按 U-27「值不是 list → error」，这里就该是 homekit_sync_error
        assert r["step_id"] in ("homekit_sync", "homekit_sync_error")
        if r["step_id"] == "homekit_sync":
            # 能打开就可以「不改选择」直接保存：必须是成功 no-op，不能报错
            default = _default(r, "sync_entities")
            r2 = await hass.config_entries.options.async_configure(
                fid, {"sync_entities": default, "select_all": False}
            )
            assert r2["type"] is FlowResultType.CREATE_ENTRY, r2.get(
                "description_placeholders", {}
            ).get("error")
    finally:
        _abort(hass, fid)
