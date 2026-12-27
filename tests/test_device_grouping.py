"""设备与网关一致：按物理模块合并（docs/design-device-grouping.md, U-01…U-50）。"""
from __future__ import annotations

import copy
import logging
from collections import Counter

import pytest
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components.zsh_bridge import _sync_device_groups
from custom_components.zsh_bridge.const import (
    DOMAIN,
    HUB_MODEL,
    INTEGRATION_VERSION,
    MANUFACTURER,
    TYPE_LABELS,
    TYPE_PLATFORM,
    device_identifier,
    gateway_hub_identifier,
    switch_device_name,
    switch_identifier,
)
from tests.test_discovery2_flow import FULL_DPS
from tests.test_discovery_flow import _make_entry, _setup
from tests.test_monitor_flow import _setup_monitor_entry, devices_45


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


def _light_groups(devices: list[dict]) -> dict[str, list[dict]]:
    groups: dict[str, list[dict]] = {}
    for d in devices:
        if d.get("type") == "light" and str(d.get("cid") or "").strip():
            groups.setdefault(d["cid"], []).append(d)
    return groups


def _seed_old_registry(hass, entry, devices):
    """Seed the pre-migration 46-device registry (34 light + hub + 13 modules)."""
    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)
    hub = dev_reg.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={gateway_hub_identifier(entry.entry_id)},
        name="智好生活桥（192.168.1.2）",
        manufacturer=MANUFACTURER,
        model=HUB_MODEL,
        sw_version=INTEGRATION_VERSION,
    )
    by_aid: dict[str, dr.DeviceEntry] = {}
    for dev in devices:
        aid = dev["aid"]
        de = dev_reg.async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={device_identifier(entry.entry_id, aid)},
            name=dev.get("name") or aid,
            manufacturer=MANUFACTURER,
            model=TYPE_LABELS.get(dev["type"], dev["type"]),
            sw_version=INTEGRATION_VERSION,
            via_device_id=hub.id,
        )
        by_aid[aid] = de
        ent_reg.async_get_or_create(
            TYPE_PLATFORM[dev["type"]],
            DOMAIN,
            f"{entry.entry_id}_{aid}",
            config_entry=entry,
            device_id=de.id,
            has_entity_name=True,
            suggested_object_id=aid,
        )
    return hub, by_aid


async def _setup_45_with_old_registry(hass, fakes, entry_id="group-old"):
    FakeGateway, FakeTuya = fakes
    FakeTuya.default_dps_by_cid = dict(FULL_DPS)
    entry = _make_entry(entry_id, devices_45())
    entry.add_to_hass(hass)
    hub, by_aid = _seed_old_registry(hass, entry, devices_45())
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry, hub, by_aid


# ---------------------------------------------------------------------------
# A. 目标设备模型
# ---------------------------------------------------------------------------
async def test_fresh_install_directly_21_grouped_devices(hass, fakes):
    FakeGateway, FakeTuya = fakes
    FakeTuya.default_dps_by_cid = dict(FULL_DPS)
    entry = await _setup_monitor_entry(hass, fakes)
    dev_reg = dr.async_get(hass)
    devs = dr.async_entries_for_config_entry(dev_reg, entry.entry_id)
    assert len(devs) == 21
    assert Counter(d.model for d in devs) == {
        "空调": 5, "地暖": 1, "新风": 1, "复合开关": 10, "窗帘": 4,
    }
    assert all(d.via_device_id is None for d in devs)
    assert not any(
        d.identifiers == {(DOMAIN, f"{entry.entry_id}_gateway")} for d in devs
    )
    assert all(d.config_entry_id == entry.entry_id for d in devs)

    groups = _light_groups(devices_45())
    assert len(groups) == 10
    switch_ids = {
        switch_identifier(entry.entry_id, cid) for cid in groups
    }
    switch_devs = [d for d in devs if d.identifiers & switch_ids]
    assert len(switch_devs) == 10
    by_cid = {next(iter(d.identifiers))[1].split("::switch::")[1]: d for d in switch_devs}
    for cid, members in groups.items():
        d = by_cid[cid]
        assert d.identifiers == {switch_identifier(entry.entry_id, cid)}
        assert d.name == switch_device_name(cid, len(members))
        assert d.manufacturer == "智好生活"
        assert d.model == "复合开关"
        assert d.sw_version == "1.0.0"
    assert Counter(d.name.split(" ")[0] for d in switch_devs) == {
        "四路复合开关": 6, "三路复合开关": 2, "二路复合开关": 2,
    }

    # 34 light entities all sit on the 10 switch group devices
    ents = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    assert Counter(e.domain for e in ents) == {
        "climate": 6, "fan": 1, "light": 34, "cover": 4,
    }
    light_ents = [e for e in ents if e.domain == "light"]
    group_ids = {d.id for d in switch_devs}
    assert 34 == len(light_ents)
    assert all(e.device_id in group_ids for e in light_ents)
    assert Counter(e.device_id for e in light_ents).most_common()[-1][1] == 2
    # default light name = <复合开关 name> dpNN; registry name stays None
    devs_by_aid = {d["aid"]: d for d in devices_45()}
    for e in light_ents:
        aid = e.unique_id[len(entry.entry_id) + 1:]
        d = devs_by_aid[aid]
        dp = str(d.get("state_dp") or d.get("dp"))
        group_dev = dev_reg.async_get(e.device_id)
        state = hass.states.get(e.entity_id)
        assert state.attributes["friendly_name"] == f"{group_dev.name} dp{dp}"
        assert e.name is None and e.has_entity_name
    # 14 switch cids → 4 curtain / 7 KNX legacy identifiers untouched
    non_group = [d for d in devs if d.id not in group_ids]
    assert Counter(d.model for d in non_group) == {
        "空调": 5, "地暖": 1, "新风": 1, "窗帘": 4,
    }
    expected_legacy = {
        device_identifier(entry.entry_id, d["aid"]) for d in devices_45()
        if not (d.get("type") == "light" and d.get("cid"))
    }
    actual_legacy = set().union(*(d.identifiers for d in non_group))
    assert actual_legacy == expected_legacy
    assert entry.runtime_data.gateway.load_modules_calls == 0


async def test_migration_from_46_state_to_21_and_identity_preserved(hass, fakes, caplog):
    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)
    entry = _make_entry("group-migrate", devices_45())
    entry.add_to_hass(hass)
    hub, old_by_aid = _seed_old_registry(hass, entry, devices_45())
    old_devs = dr.async_entries_for_config_entry(dev_reg, entry.entry_id)
    assert len(old_devs) == 46
    light_aids = {
        d["aid"] for d in devices_45()
        if d.get("type") == "light" and d.get("cid")
    }
    old_light_ids = {
        d.id for d in old_devs
        if any(
            ident == (DOMAIN, f"{entry.entry_id}_{aid}")
            for ident in d.identifiers
            for aid in light_aids
        )
    }
    assert len(old_light_ids) == 34
    # pre-existing entity identity (incl. user-renamed entity name)
    ens = er.async_entries_for_config_entry(ent_reg, entry.entry_id)
    sfdd_ent = next(
        e for e in ens if e.unique_id == f"{entry.entry_id}_sfdd_deng"
    )
    ent_reg.async_update_entity(sfdd_ent.entity_id, name="书房-灯带")
    some_light = next(e for e in ens if e.domain == "light" and e.unique_id != sfdd_ent.unique_id)
    ent_reg.async_update_entity(
        some_light.entity_id, new_entity_id="light.wo_de_ming_zi"
    )
    after_custom = er.async_entries_for_config_entry(ent_reg, entry.entry_id)
    before_ids = {(e.entity_id, e.unique_id) for e in after_custom}
    before_names = {e.entity_id: e.name for e in after_custom}
    old_other_ids = {
        d.id: (d.identifiers, d.name, d.area_id, d.model)
        for d in old_devs if d.id not in old_light_ids and d.id != hub.id
    }

    caplog.set_level(logging.INFO)
    FakeGateway, FakeTuya = fakes
    FakeTuya.default_dps_by_cid = dict(FULL_DPS)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    new_devs = dr.async_entries_for_config_entry(dev_reg, entry.entry_id)
    assert len(new_devs) == 21
    assert all(d.via_device_id is None for d in new_devs)
    assert all(d.id not in old_light_ids for d in new_devs)
    assert hub.id not in {d.id for d in new_devs}
    assert not any(
        d.identifiers == {(DOMAIN, f"{entry.entry_id}_gateway")} for d in new_devs
    )
    # 7 KNX + 4 curtain device identity untouched (except via cleared)
    for did, (idents, name, area, model) in old_other_ids.items():
        d = dev_reg.async_get(did)
        assert d is not None
        assert d.identifiers == idents
        assert d.name == name and d.area_id == area and d.model == model

    new_ents = er.async_entries_for_config_entry(ent_reg, entry.entry_id)
    assert Counter(e.domain for e in new_ents) == {
        "climate": 6, "fan": 1, "light": 34, "cover": 4,
    }
    assert {(e.entity_id, e.unique_id) for e in new_ents} == before_ids
    assert {
        e.entity_id: e.name for e in new_ents
    } == before_names
    assert ent_reg.async_get(sfdd_ent.entity_id).name == "书房-灯带"

    # every light entity moved to one of 10 group devices
    lights = [e for e in new_ents if e.domain == "light"]
    group_ids = {
        d.id for d in new_devs
        if d.model == "复合开关"
    }
    assert len(group_ids) == 10
    assert all(e.device_id in group_ids for e in lights)
    assert Counter(e.device_id for e in lights).most_common()[-1][1] == 2
    # 中文 message logged on migration
    msgs = [r.getMessage() for r in caplog.records]
    assert any("设备按物理模块合并" in m and "34" in m and "10" in m and "21" in m
               for m in msgs), msgs


async def test_idempotent_reload_no_churn_no_migration_log(hass, fakes, caplog):
    entry, hub, _ = await _setup_45_with_old_registry(hass, fakes, "group-idem")
    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)
    ids1 = {d.id for d in dr.async_entries_for_config_entry(dev_reg, entry.entry_id)}
    links1 = {
        (e.entity_id, e.unique_id, e.device_id)
        for e in er.async_entries_for_config_entry(ent_reg, entry.entry_id)
    }
    caplog.clear()
    caplog.set_level(logging.INFO)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    ids2 = {d.id for d in dr.async_entries_for_config_entry(dev_reg, entry.entry_id)}
    links2 = {
        (e.entity_id, e.unique_id, e.device_id)
        for e in er.async_entries_for_config_entry(ent_reg, entry.entry_id)
    }
    assert ids2 == ids1 and links2 == links1
    assert len(ids2) == 21
    assert not any("设备按物理模块合并" in r.getMessage() for r in caplog.records)
    # third setup is also a no-op
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert {d.id for d in dr.async_entries_for_config_entry(dev_reg, entry.entry_id)} == ids1


async def test_area_name_labels_inheritance_and_conflicts(hass, fakes, caplog):
    from homeassistant.helpers import area_registry as ar

    entry = _make_entry("group-area", devices_45())
    entry.add_to_hass(hass)
    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)
    hub, by_aid = _seed_old_registry(hass, entry, devices_45())
    areg = ar.async_get(hass)
    area_a = areg.async_create("A区")
    area_b = areg.async_create("B区")

    groups = _light_groups(devices_45())
    # pick a 4-way cid: all old light devices have the same area -> inherit it
    cid_same = next(c for c, ms in groups.items() if len(ms) == 4)
    for dev in groups[cid_same]:
        old = by_aid[dev["aid"]]
        dev_reg.async_update_device(old.id, area_id=area_a.id)
        dev_reg.async_update_device(old.id, labels={"lab-a"})
    # one old device in the same cid has a unique device name_by_user → inherit
    dev_reg.async_update_device(by_aid[groups[cid_same][0]["aid"]].id, name_by_user="厨房开关")

    # another 3-way cid: area conflict (2x A + 1x B → A); name_by_user conflict → no guess
    cid_mixed = next(c for c, ms in groups.items() if len(ms) == 3)
    dev_reg.async_update_device(by_aid[groups[cid_mixed][0]["aid"]].id, area_id=area_a.id)
    dev_reg.async_update_device(by_aid[groups[cid_mixed][1]["aid"]].id, area_id=area_a.id)
    dev_reg.async_update_device(by_aid[groups[cid_mixed][2]["aid"]].id, area_id=area_b.id)
    dev_reg.async_update_device(by_aid[groups[cid_mixed][0]["aid"]].id, name_by_user="名字一")
    dev_reg.async_update_device(by_aid[groups[cid_mixed][1]["aid"]].id, name_by_user="名字二")
    dev_reg.async_update_device(by_aid[groups[cid_mixed][2]["aid"]].id, labels={"lab-b"})

    caplog.set_level(logging.WARNING)
    FakeGateway, FakeTuya = fakes
    FakeTuya.default_dps_by_cid = dict(FULL_DPS)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    g_same = dev_reg.async_get_device(identifiers={switch_identifier(entry.entry_id, cid_same)})
    assert g_same.area_id == area_a.id
    assert g_same.name_by_user == "厨房开关"
    assert g_same.labels == {"lab-a"}
    g_mixed = dev_reg.async_get_device(identifiers={switch_identifier(entry.entry_id, cid_mixed)})
    assert g_mixed.area_id == area_a.id  # majority 2:1, not guessing
    assert g_mixed.name_by_user is None  # conflicting name_by_user → do not guess
    assert g_mixed.labels == {"lab-b"}
    warned = "\n".join(r.getMessage() for r in caplog.records)
    assert "区域不一致" in warned
    assert "name_by_user" in warned


async def test_group_existing_area_is_not_overridden(hass, fakes):
    from homeassistant.helpers import area_registry as ar

    entry = _make_entry("group-keep", devices_45())
    entry.add_to_hass(hass)
    dev_reg = dr.async_get(hass)
    hub, by_aid = _seed_old_registry(hass, entry, devices_45())
    areg = ar.async_get(hass)
    new_area = areg.async_create("新区域")
    cid = next(iter(_light_groups(devices_45())))
    # simulate: group was created on a previous attempt and user set its area
    grp = dev_reg.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={switch_identifier(entry.entry_id, cid)},
        name=switch_device_name(cid, len(_light_groups(devices_45())[cid])),
        manufacturer=MANUFACTURER, model="复合开关", sw_version=INTEGRATION_VERSION,
    )
    dev_reg.async_update_device(grp.id, area_id=new_area.id)
    for dev in _light_groups(devices_45())[cid]:
        dev_reg.async_update_device(by_aid[dev["aid"]].id, area_id=new_area.id)
    FakeGateway, FakeTuya = fakes
    FakeTuya.default_dps_by_cid = dict(FULL_DPS)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert dev_reg.async_get(grp.id).area_id == new_area.id
    assert len(dr.async_entries_for_config_entry(dev_reg, entry.entry_id)) == 21


async def test_sfdd_deng_grouped_by_cid_and_ids_unchanged(hass, fakes):
    entry = (await _setup_45_with_old_registry(hass, fakes, "group-sfdd"))[0]
    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)
    cid = "a4c1389f8a38d578"
    group = dev_reg.async_get_device(
        identifiers={switch_identifier(entry.entry_id, cid)}
    )
    assert group is not None
    assert group.name == f"二路复合开关 {cid}"
    lights = [
        e for e in er.async_entries_for_config_entry(ent_reg, entry.entry_id)
        if e.domain == "light" and e.device_id == group.id
    ]
    assert {e.unique_id for e in lights} == {
        f"{entry.entry_id}_sfdd_deng",
        f"{entry.entry_id}_light_{cid}_24",
    }
    sfdd = next(e for e in lights if e.unique_id.endswith("sfdd_deng"))
    assert sfdd.entity_id == "light.sfdd_deng"


async def test_no_cid_light_stays_standalone_and_single_channel_group(hass, fakes):
    FakeGateway, FakeTuya = fakes
    FakeTuya.default_dps_by_cid = dict(FULL_DPS)
    devs = devices_45()[:8]  # 5 ac + 1 thermostat + 1 fan + sfdd_deng
    # add one light without cid (stays standalone) and a single-channel cid group
    devs = devs + [
        {"aid": "nocid_light", "name": "无cid灯", "type": "light",
         "dp": "24", "state_dp": "24"},
    ]
    entry = _make_entry("group-nocid", devs)
    await _setup(hass, entry)
    dev_reg = dr.async_get(hass)
    all_devs = dr.async_entries_for_config_entry(dev_reg, entry.entry_id)
    # 7 KNX + 1 group (sfdd 1 channel) + 1 standalone nocid = 9
    assert len(all_devs) == 9
    assert dev_reg.async_get_device(
        identifiers={device_identifier(entry.entry_id, "nocid_light")}
    ) is not None
    group = dev_reg.async_get_device(
        identifiers={switch_identifier(entry.entry_id, "a4c1389f8a38d578")}
    )
    assert group is not None and group.name == "复合开关 a4c1389f8a38d578"
    assert all(d.via_device_id is None for d in all_devs)


async def test_old_device_with_foreign_entity_is_not_deleted(hass, fakes):
    entry = _make_entry("group-foreign", devices_45())
    entry.add_to_hass(hass)
    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)
    hub, by_aid = _seed_old_registry(hass, entry, devices_45())
    # add a foreign integration entity on one old light device → must not delete it
    some = next(iter(_light_groups(devices_45()).values()))[0]
    foreign = ent_reg.async_get_or_create(
        "sensor", "other_integration", "foreign-1",
        config_entry=None,
        device_id=by_aid[some["aid"]].id,
        suggested_object_id="foreign_sensor",
    )
    FakeGateway, FakeTuya = fakes
    FakeTuya.default_dps_by_cid = dict(FULL_DPS)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    # 21 expected + the old device kept for the foreign entity
    assert len(dr.async_entries_for_config_entry(dev_reg, entry.entry_id)) == 22
    assert dev_reg.async_get(by_aid[some["aid"]].id) is not None
    assert ent_reg.async_get(foreign.entity_id) is not None


async def test_migration_failure_does_not_fail_setup_and_retries(hass, fakes, caplog):
    entry = _make_entry("group-fail", devices_45())
    entry.add_to_hass(hass)
    hub, _ = _seed_old_registry(hass, entry, devices_45())
    old_count = len(dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id))
    FakeGateway, FakeTuya = fakes
    FakeTuya.default_dps_by_cid = dict(FULL_DPS)

    import custom_components.zsh_bridge as integ

    real_inner = integ._sync_device_groups_inner
    calls = {"n": 0}

    def boom(*args, **kwargs):
        calls["n"] += 1
        raise RuntimeError("boom device grouping")

    integ._sync_device_groups_inner = boom
    try:
        caplog.set_level(logging.ERROR)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    finally:
        integ._sync_device_groups_inner = real_inner

    assert entry.state.name == "LOADED"
    assert any("设备合并迁移失败" in r.getMessage() for r in caplog.records)
    # entities are still there; no old device with entities was deleted
    ent_reg = er.async_get(hass)
    assert len(er.async_entries_for_config_entry(ent_reg, entry.entry_id)) == 45
    assert old_count == 46
    # next reload retried and completed → 21
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert len(dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)) == 21
    assert calls["n"] == 1


async def test_grouping_leaves_options_data_and_channels_untouched(hass, fakes):
    FakeGateway, FakeTuya = fakes
    FakeTuya.default_dps_by_cid = dict(FULL_DPS)
    entry = _make_entry("group-readonly", devices_45())
    entry.add_to_hass(hass)
    _seed_old_registry(hass, entry, devices_45())
    opts_before = copy.deepcopy(dict(entry.options))
    data_before = copy.deepcopy(dict(entry.data))
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert dict(entry.options) == opts_before
    assert dict(entry.data) == data_before
    from custom_components.zsh_bridge import monitor

    chans = monitor.channels_from_devices(entry.options["devices"])
    assert len(chans) == 38
    assert Counter(c.kind for c in chans) == {"light": 34, "curtain": 4}
    # no new dependencies
    import json
    from pathlib import Path

    man = json.loads(
        (Path(__file__).resolve().parents[1] / "custom_components" / "zsh_bridge" / "manifest.json").read_text()
    )
    assert man["requirements"] == ["tinytuya==1.22.0"]


async def test_disabled_and_hidden_entities_are_moved_too(hass, fakes):
    entry = _make_entry("group-disabled", devices_45())
    entry.add_to_hass(hass)
    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)
    _seed_old_registry(hass, entry, devices_45())
    from homeassistant.helpers.entity_registry import RegistryEntryDisabler, RegistryEntryHider

    ens = [
        e for e in er.async_entries_for_config_entry(ent_reg, entry.entry_id)
        if e.domain == "light"
    ][:2]
    ent_reg.async_update_entity(ens[0].entity_id, disabled_by=RegistryEntryDisabler.USER)
    ent_reg.async_update_entity(ens[1].entity_id, hidden_by=RegistryEntryHider.USER)
    FakeGateway, FakeTuya = fakes
    FakeTuya.default_dps_by_cid = dict(FULL_DPS)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    for e in ens:
        after = ent_reg.async_get(e.entity_id)
        d = dev_reg.async_get(after.device_id)
        assert d is not None and d.model == "复合开关"
    assert ent_reg.async_get(ens[0].entity_id).disabled_by is not None
    assert ent_reg.async_get(ens[1].entity_id).hidden_by is not None
    assert len(dr.async_entries_for_config_entry(dev_reg, entry.entry_id)) == 21


async def test_partial_state_resume_moves_left_over_light_again(hass, fakes):
    entry, _hub, by_aid = await _setup_45_with_old_registry(hass, fakes, "group-resume")
    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)
    aid = "sfdd_deng"
    ent = next(
        e for e in er.async_entries_for_config_entry(ent_reg, entry.entry_id)
        if e.unique_id == f"{entry.entry_id}_{aid}"
    )
    old = dev_reg.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={device_identifier(entry.entry_id, aid)},
        name="旧灯",
        manufacturer=MANUFACTURER, model=TYPE_LABELS["light"],
        sw_version=INTEGRATION_VERSION,
    )
    ent_reg.async_update_entity(ent.entity_id, device_id=old.id)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert dev_reg.async_get(old.id) is None
    assert len(dr.async_entries_for_config_entry(dev_reg, entry.entry_id)) == 21
    assert ent_reg.async_get(ent.entity_id).device_id != old.id


async def test_legacy_orphan_removed_but_shared_or_foreign_kept(hass, fakes):
    entry = _make_entry("group-legacy", devices_45())
    entry.add_to_hass(hass)
    dev_reg = dr.async_get(hass)
    _seed_old_registry(hass, entry, devices_45())
    orphan = dev_reg.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, f"{entry.entry_id}_old_orphan")},
        name="old orphan",
        manufacturer=MANUFACTURER, model="灯", sw_version=INTEGRATION_VERSION,
    )
    shared = dev_reg.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, f"{entry.entry_id}_old_shared"), ("other", "dev")},
        name="shared", manufacturer=MANUFACTURER, model="x",
    )
    foreign = dev_reg.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={("other2", "dev2")}, name="foreign",
    )
    FakeGateway, FakeTuya = fakes
    FakeTuya.default_dps_by_cid = dict(FULL_DPS)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert dev_reg.async_get(orphan.id) is None
    assert dev_reg.async_get(shared.id) is not None
    assert dev_reg.async_get(foreign.id) is not None
