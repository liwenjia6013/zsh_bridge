"""桥测独立补测：设备按物理模块合并（docs/design-device-grouping.md, U-01…U-50）。"""
from __future__ import annotations

import copy
import logging
from collections import Counter
from pathlib import Path

import pytest
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components.zsh_bridge import _sync_device_groups
from custom_components.zsh_bridge.const import (
    DOMAIN,
    MANUFACTURER,
    device_identifier,
    switch_identifier,
)
from tests.test_device_grouping import (
    _light_groups,
    _seed_old_registry,
    _setup_45_with_old_registry,
)
from tests.test_discovery_flow import _make_entry
from tests.test_discovery2_flow import FULL_DPS
from tests.test_monitor_flow import devices_45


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


def _light_entity_for_aid(hass, entry, aid):
    return next(
        e for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        if e.unique_id == f"{entry.entry_id}_{aid}"
    )


# ---------------------------------------------------------------------------
# U-42 / U-43：面积并列最小 dp；无 area 不设；已有 name_by_user/area 不覆盖
# ---------------------------------------------------------------------------
async def test_area_tie_break_by_smallest_dp_and_no_area_left_none(hass, fakes, caplog):
    entry = _make_entry("group-tie", devices_45())
    entry.add_to_hass(hass)
    dev_reg = dr.async_get(hass)
    hub, by_aid = _seed_old_registry(hass, entry, devices_45())
    areg = ar.async_get(hass)
    area_a = areg.async_create("A区")
    area_b = areg.async_create("B区")

    groups = _light_groups(devices_45())
    fours = [
        (cid, sorted(ms, key=lambda d: int(str(d.get("state_dp") or d.get("dp")))))
        for cid, ms in groups.items() if len(ms) == 4
    ]
    assert len(fours) >= 3
    c1, m1 = fours[0]
    c2, m2 = fours[1]
    c3, _m3 = fours[2]
    # c1: A=dp24,26 (2) / B=dp25,27 (2) → tie, smallest dp in A → A
    for i, d in enumerate(m1):
        dev_reg.async_update_device(
            by_aid[d["aid"]].id, area_id=area_a.id if i % 2 == 0 else area_b.id
        )
    # c2: A=dp25,26 (2) / B=dp24,27 (2) → tie, smallest dp (24) is B → B
    for i, d in enumerate(m2):
        dev_reg.async_update_device(
            by_aid[d["aid"]].id, area_id=area_a.id if i in (1, 2) else area_b.id
        )
    caplog.set_level(logging.WARNING)

    FakeGateway, FakeTuya = fakes
    FakeTuya.default_dps_by_cid = dict(FULL_DPS)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    g1 = dev_reg.async_get_device(
        identifiers={switch_identifier(entry.entry_id, c1)}
    )
    g2 = dev_reg.async_get_device(
        identifiers={switch_identifier(entry.entry_id, c2)}
    )
    g3 = dev_reg.async_get_device(
        identifiers={switch_identifier(entry.entry_id, c3)}
    )
    assert g1.area_id == area_a.id
    assert g2.area_id == area_b.id
    assert g3.area_id is None  # 无 area → 不设
    warns = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    assert any("区域不一致" in w and c1 in w for w in warns), warns
    assert any("区域不一致" in w and c2 in w for w in warns), warns


async def test_existing_name_by_user_area_labels_are_not_overwritten(hass, fakes):
    entry = _make_entry("group-existing-name", devices_45())
    entry.add_to_hass(hass)
    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)
    hub, by_aid = _seed_old_registry(hass, entry, devices_45())
    groups = _light_groups(devices_45())
    cid = next(c for c, ms in groups.items() if len(ms) == 4)
    members = groups[cid]

    from custom_components.zsh_bridge.const import (
        INTEGRATION_VERSION,
        switch_device_name,
    )

    grp = dev_reg.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={switch_identifier(entry.entry_id, cid)},
        name=switch_device_name(cid, 4),
        manufacturer=MANUFACTURER,
        model="复合开关",
        sw_version=INTEGRATION_VERSION,
    )
    dev_reg.async_update_device(
        grp.id, name_by_user="用户改的开关名", labels={"group-old"}
    )
    dev_reg.async_update_device(
        by_aid[members[0]["aid"]].id, name_by_user="旧灯名字", labels={"old-light"}
    )
    areg = ar.async_get(hass)
    area = areg.async_create("旧区")
    for d in members:
        dev_reg.async_update_device(by_aid[d["aid"]].id, area_id=area.id)

    FakeGateway, FakeTuya = fakes
    FakeTuya.default_dps_by_cid = dict(FULL_DPS)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    grew = dev_reg.async_get(grp.id)
    assert grew.name_by_user == "用户改的开关名"  # 已有不覆盖、也不猜旧名字
    assert grew.labels == {"group-old", "old-light"}  # labels 并集
    assert grew.area_id == area.id  # 之前空 → 继承旧 area
    assert len(dr.async_entries_for_config_entry(dev_reg, entry.entry_id)) == 21

    # 用户之后改 area / name_by_user / labels → reload 不覆盖
    new_area = areg.async_create("新区")
    dev_reg.async_update_device(
        grp.id, area_id=new_area.id, name_by_user="后来的名字", labels={"later"}
    )
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    grew2 = dev_reg.async_get(grp.id)
    assert grew2.area_id == new_area.id
    assert grew2.name_by_user == "后来的名字"
    assert grew2.labels == {"later"}


# ---------------------------------------------------------------------------
# U-04 / U-22 / U-25 / U-26 / U-27：迁移保留其它字段与状态
# ---------------------------------------------------------------------------
async def test_migration_preserves_entity_fields_knx_curtain_and_states(hass, fakes):
    entry = _make_entry("group-fields", devices_45())
    entry.add_to_hass(hass)
    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)
    hub, by_aid = _seed_old_registry(hass, entry, devices_45())
    areg = ar.async_get(hass)
    area = areg.async_create("书房")

    # entity other fields (must survive: only device_id may change)
    light_ent = next(
        e for e in er.async_entries_for_config_entry(ent_reg, entry.entry_id)
        if e.domain == "light"
    )
    ent_reg.async_update_entity(
        light_ent.entity_id,
        name="书房-灯带",
        area_id=area.id,
        labels={"我的灯"},
        icon="mdi:lightbulb",
        aliases=["老灯"],
    )
    before = ent_reg.async_get(light_ent.entity_id)
    before_fields = (
        before.entity_id, before.unique_id, before.name, before.area_id,
        set(before.labels or ()), before.icon, list(before.aliases or []),
    )

    # KNX and curtain device area/name/identifier must not change
    aid_ac = next(d["aid"] for d in devices_45() if d["type"] == "ac")
    aid_curtain = next(d["aid"] for d in devices_45() if d["type"] == "curtain")
    ac_dev = by_aid[aid_ac]
    curtain_dev = by_aid[aid_curtain]
    dev_reg.async_update_device(ac_dev.id, area_id=area.id, labels={"knx-dev"})
    dev_reg.async_update_device(curtain_dev.id, area_id=area.id)
    ac_before = dev_reg.async_get(ac_dev.id)
    curtain_before = dev_reg.async_get(curtain_dev.id)

    FakeGateway, FakeTuya = fakes
    FakeTuya.default_dps_by_cid = dict(FULL_DPS)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    after = ent_reg.async_get(light_ent.entity_id)
    assert (
        after.entity_id, after.unique_id, after.name, after.area_id,
        set(after.labels or ()), after.icon, list(after.aliases or []),
    ) == before_fields
    assert after.device_id != before.device_id
    assert dev_reg.async_get(after.device_id).model == "复合开关"
    assert after.has_entity_name is True

    ac_after = dev_reg.async_get(ac_before.id)
    assert ac_after is not None
    assert ac_after.identifiers == ac_before.identifiers
    assert ac_after.name == ac_before.name and ac_after.area_id == area.id
    assert ac_after.labels == {"knx-dev"}
    assert ac_after.via_device_id is None
    curtain_after = dev_reg.async_get(curtain_before.id)
    assert curtain_after is not None
    assert curtain_after.identifiers == curtain_before.identifiers
    assert curtain_after.name == curtain_before.name
    assert curtain_after.area_id == area.id
    assert curtain_after.via_device_id is None

    # 45 entities all have states after migration; renamed light shows user name
    ents = er.async_entries_for_config_entry(ent_reg, entry.entry_id)
    assert len(ents) == 45
    assert all(hass.states.get(e.entity_id) is not None for e in ents)
    assert hass.states.get(after.entity_id).attributes["friendly_name"] == "书房-灯带"


# ---------------------------------------------------------------------------
# U-30 / U-31 / U-34：删设备硬门 + 先清 via 再删 hub
# ---------------------------------------------------------------------------
async def test_removal_hard_gate_and_via_cleared_before_hub(hass, fakes):
    entry = _make_entry("group-gate", devices_45())
    entry.add_to_hass(hass)
    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)
    hub, _by_aid = _seed_old_registry(hass, entry, devices_45())
    hub_id = hub.id

    events: list[tuple[str, str]] = []
    orig_remove = dev_reg.async_remove_device
    orig_update = dev_reg.async_update_device

    def spy_remove(device_id):
        # 硬门：删之前该 device 上必须没有任何 entity（含 disabled/hidden）
        assert er.async_entries_for_device(
            ent_reg, device_id, include_disabled_entities=True
        ) == [], f"removed {device_id} still has entities"
        events.append(("remove", device_id))
        return orig_remove(device_id)

    def spy_update(device_id, **changes):
        if "via_device_id" in changes and changes["via_device_id"] is None:
            events.append(("via", device_id))
        return orig_update(device_id, **changes)

    dev_reg.async_remove_device = spy_remove
    dev_reg.async_update_device = spy_update
    FakeGateway, FakeTuya = fakes
    FakeTuya.default_dps_by_cid = dict(FULL_DPS)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert events and any(t == "remove" for t, _ in events)
    hub_remove_idx = next(
        i for i, (t, did) in enumerate(events) if t == "remove" and did == hub_id
    )
    first_via = next(i for i, (t, _) in enumerate(events) if t == "via")
    assert first_via < hub_remove_idx  # 先把 via 清完（至少开始清）再删 hub
    assert all(d.via_device_id is None for d in
               dr.async_entries_for_config_entry(dev_reg, entry.entry_id))
    assert dev_reg.async_get(hub_id) is None
    assert len(dr.async_entries_for_config_entry(dev_reg, entry.entry_id)) == 21


# ---------------------------------------------------------------------------
# U-33 / U-44：迁移中途失败不丢、下一次 reload 续完
# ---------------------------------------------------------------------------
async def test_midway_removal_failure_is_nonfatal_and_reload_resumes(
    hass, fakes, monkeypatch, caplog
):
    entry = _make_entry("group-midfail", devices_45())
    entry.add_to_hass(hass)
    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)
    hub, _by_aid = _seed_old_registry(hass, entry, devices_45())
    before_ids = {
        (e.entity_id, e.unique_id)
        for e in er.async_entries_for_config_entry(ent_reg, entry.entry_id)
    }
    orig_remove = dev_reg.async_remove_device
    n = {"i": 0}

    def flaky_remove(device_id):
        n["i"] += 1
        if n["i"] == 1:
            raise RuntimeError("boom mid migration")
        return orig_remove(device_id)

    dev_reg.async_remove_device = flaky_remove
    caplog.set_level(logging.ERROR)
    FakeGateway, FakeTuya = fakes
    FakeTuya.default_dps_by_cid = dict(FULL_DPS)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state.name == "LOADED"
    assert any("设备合并迁移失败" in r.getMessage() for r in caplog.records)
    assert len(er.async_entries_for_config_entry(ent_reg, entry.entry_id)) == 45
    partial_count = len(dr.async_entries_for_config_entry(dev_reg, entry.entry_id))
    assert partial_count > 21  # 有旧设备仍未删（下一次续）
    assert {
        (e.entity_id, e.unique_id)
        for e in er.async_entries_for_config_entry(ent_reg, entry.entry_id)
    } == before_ids

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert len(dr.async_entries_for_config_entry(dev_reg, entry.entry_id)) == 21
    assert len(er.async_entries_for_config_entry(ent_reg, entry.entry_id)) == 45
    assert {
        (e.entity_id, e.unique_id)
        for e in er.async_entries_for_config_entry(ent_reg, entry.entry_id)
    } == before_ids


# ---------------------------------------------------------------------------
# U-45 / U-11：二次手动 sync 不动 states / coordinator / 设备 id
# ---------------------------------------------------------------------------
async def test_manual_resync_does_not_touch_states_or_coordinator(hass, fakes):
    entry = (await _setup_45_with_old_registry(hass, fakes, "group-ro-state"))[0]
    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)
    rt = entry.runtime_data
    ents = er.async_entries_for_config_entry(ent_reg, entry.entry_id)
    states = {
        e.entity_id: (hass.states.get(e.entity_id).state,
                      copy.deepcopy(dict(hass.states.get(e.entity_id).attributes)))
        for e in ents
    }
    device_ids = {d.id for d in dr.async_entries_for_config_entry(dev_reg, entry.entry_id)}
    links = {(e.entity_id, e.device_id) for e in ents}
    tuya_data = copy.deepcopy(rt.tuya_coord.data)
    knx_data = copy.deepcopy(rt.knx.data)
    poll = rt.knx._poll_index
    options = copy.deepcopy(dict(entry.options))

    _sync_device_groups(hass, entry, list(entry.options["devices"]))
    await hass.async_block_till_done()

    assert {d.id for d in dr.async_entries_for_config_entry(dev_reg, entry.entry_id)} == device_ids
    ents2 = er.async_entries_for_config_entry(ent_reg, entry.entry_id)
    assert {(e.entity_id, e.device_id) for e in ents2} == links
    assert {
        e.entity_id: (hass.states.get(e.entity_id).state,
                      copy.deepcopy(dict(hass.states.get(e.entity_id).attributes)))
        for e in ents2
    } == states
    assert rt.tuya_coord.data == tuya_data and rt.knx.data == knx_data
    assert rt.knx._poll_index == poll
    assert dict(entry.options) == options


# ---------------------------------------------------------------------------
# 静态：无 hub 创建 / 无 via_device / 文档计数
# ---------------------------------------------------------------------------
def test_grouping_static_contract_and_docs():
    import json
    import re

    root = Path(__file__).resolve().parents[1]
    comp = root / "custom_components" / "zsh_bridge"
    ent_src = (comp / "entity.py").read_text()
    init_src = (comp / "__init__.py").read_text()
    assert "via_device=" not in ent_src
    assert "gateway_hub_identifier" not in ent_src
    # gateway_hub_identifier 只在 __init__ 里作 legacy lookup / 删除
    assert init_src.count("gateway_hub_identifier") >= 1
    assert "gateway_hub_identifier" not in (comp / "light.py").read_text()
    # HUB_MODEL 不再用于创建设备
    assert "HUB_MODEL" not in init_src
    for doc, pat, n in (
        ("design-device-grouping.md", r"^- \[ \] \*\*U-", 50),
        ("design-monitor-fast.md", r"^- \[ \] \*\*U-", 56),
        ("design-monitor.md", r"^- \[ \] \*\*U-", 64),
        ("design-discovery.md", r"^- \[ \] \*\*S-", 59),
        ("design-scan2.md", r"^- \[ \] \*\*T-", 54),
    ):
        text = (root / "docs" / doc).read_text()
        assert len(re.findall(pat, text, re.M)) == n, doc
    man = json.loads((comp / "manifest.json").read_text())
    assert man["requirements"] == ["tinytuya==1.22.0"]
