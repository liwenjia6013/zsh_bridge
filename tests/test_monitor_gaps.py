"""桥测独立补测：Options「实时监测」64 条 U 验收缺口（docs/design-monitor.md）。"""
from __future__ import annotations

import asyncio
import copy
import threading
from collections import Counter
from types import SimpleNamespace

import pytest
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components.zsh_bridge import gateway as gwmod
from custom_components.zsh_bridge import monitor
from tests.test_discovery_flow import _options_init
from tests.test_discovery2_flow import (
    CURTAIN_CIDS,
    FULL_DPS,
    LOAD_MODULES,
    NEW_FOUR,
)
from tests.test_monitor_flow import (
    _patch_clock,
    _monitor_to_result,
    _script_scan,
    _setup_monitor_entry,
    devices_45,
)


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


def _labels_for(chans):
    """Fill type_label like the monitor does (parsed loadModules modules)."""
    mods, err = gwmod.parse_load_modules_data(LOAD_MODULES)
    assert err is None
    monitor._apply_type_labels(chans, mods)
    return chans


# ---------------------------------------------------------------------------
# B. 通道 / 来源 / 标签
# ---------------------------------------------------------------------------
def test_channels_use_state_dp_priority_dedupe_and_45_to_38():
    devs = [
        {"aid": "l1", "name": "L1", "type": "light", "cid": "c1",
         "dp": "24", "state_dp": "25"},
        {"aid": "l2", "name": "L2", "type": "light", "cid": "c1",
         "dp": "24", "state_dp": "24"},
        {"aid": "l3", "name": "L3", "type": "light", "cid": "c1",
         "dp": "24", "state_dp": ""},          # 空 state_dp → 用 dp24（与 l2 同 key）
        {"aid": "l4", "name": "L4", "type": "light", "cid": "c1",
         "dp": "24", "state_dp": "10"},        # state_dp 优先 → 非 24–27 → 排除
        {"aid": "c1", "name": "C1", "type": "curtain", "cid": "c2",
         "dp": "2", "state_dp": "1"},          # curtain 用 state_dp=1 → 通道
        {"aid": "c2", "name": "C2", "type": "curtain", "cid": "c2",
         "dp": "1", "state_dp": "2"},          # state_dp=2 → 排除
        {"aid": "k1", "name": "K", "type": "ac", "cid": "c3",
         "dp": "24", "state_dp": "24"},        # 非 light/curtain → 排除
        {"aid": "k2", "name": "K2", "type": "light", "cid": "",
         "dp": "24", "state_dp": "24"},        # 无 cid → 排除
        {"aid": "x", "name": "X", "type": "light", "cid": "c1",
         "dp": "24", "state_dp": "25"},        # 与 l1 同 key → 去重，保留 l1
    ]
    chans = monitor.channels_from_devices(devs)
    assert [(c.kind, c.cid, c.dp) for c in chans] == [
        ("light", "c1", "24"), ("light", "c1", "25"), ("curtain", "c2", "1"),
    ]
    by_key = {c.key: c for c in chans}
    assert by_key[("light", "c1", "24")].aid == "l2"
    assert by_key[("light", "c1", "25")].aid == "l1"
    assert by_key[("curtain", "c2", "1")].aid == "c1"

    real = monitor.channels_from_devices(devices_45())
    assert len(real) == 38
    assert len({c.key for c in real}) == 38
    assert Counter(c.kind for c in real) == {"light": 34, "curtain": 4}
    assert real == sorted(
        real, key=lambda c: (0 if c.kind == "light" else 1, c.cid, int(c.dp))
    )


async def test_curtain_dp1_events_group_title_and_other_dps_ignored(hass, fakes, monkeypatch):
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    tuya = rt.tuya
    cid = CURTAIN_CIDS[0]

    def round2(dps, errs):
        dps[cid]["1"] = "CLOSE"
        dps[cid]["2"] = 1  # 帘的 dp2/3 不是监测通道，必须忽略

    def round4(dps, errs):
        dps[cid]["1"] = "stop"

    _script_scan(tuya, {2: round2, 3: lambda d, e: None, 4: round4})
    out = await monitor.async_monitor(
        hass, tuya, rt.gateway, devices_45(),
        tuya_lock=rt.tuya_coord._io_lock, knx_lock=rt.knx._io_lock,
    )
    assert len(out.channels) == 38
    assert len(out.changed) == 1
    ch = out.changed[0]
    assert (ch.kind, ch.cid, ch.dp) == ("curtain", cid, "1")
    assert ch.type_label == "开合帘电机"
    assert ch.device_name == f"开合帘电机 {cid}"
    assert ch.aid == f"curtain_{cid}"
    assert [(e.before, e.after, e.t_s) for e in ch.events] == [
        ("open", "close", 1.0), ("close", "stop", 3.0),
    ]
    assert ch.count == 2 and ch.first_s == 1.0 and ch.last_s == 3.0
    assert out.rounds_ok == 6 and out.rounds_partial == 0 and out.rounds_failed == 0
    assert out.stop_reason == "changed"
    text = monitor.render_result(out)
    assert f"开合帘电机 {cid} · curtain" in text
    assert Counter(c.type_label for c in out.channels) == {
        "四路复合开关": 24, "三路复合开关": 6,
        "二路复合开关": 4, "开合帘电机": 4,
    }  # U-21/U-23：标签来自 loadModules，无房间/KNX 名
    assert "open→close @T+1s" in text
    assert "close→stop @T+3s" in text
    assert f"设备：开合帘电机 {cid}（curtain_{cid}）" in text
    assert "1 个通道有反应（共 2 次变化）" in text
    # curtain dp2 的 1 不应出现为 light 事件
    assert "dp2　" not in text


async def test_other_dps_and_non_channel_cids_are_ignored(hass, fakes, monkeypatch):
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    tuya = rt.tuya
    cid_a = NEW_FOUR[0]

    def junk(dps, errs):
        dps[cid_a]["1"] = True
        dps[cid_a]["10"] = 1
        for ac in ("0-ac-1", "0-ac-2"):
            if ac in dps:
                dps[ac]["1"] = True
                dps[ac]["2"] = 99

    mut = {i: junk for i in range(2, 60)}
    _script_scan(tuya, mut)
    out = await monitor.async_monitor(hass, tuya, rt.gateway, devices_45())
    assert out.changed == [] and out.events == []
    assert out.rounds_total == 20 and out.rounds_ok == 20
    assert out.stop_reason == "duration"
    assert "没有检测到变化" in monitor.render_result(out)


async def test_frozen_channels_during_window(hass, monkeypatch):
    _patch_clock(monkeypatch)
    devices = devices_45()
    calls = {"cids": []}

    class _Tuya:
        def scan_status(self, cids, deadline=None):
            calls["cids"].append(list(cids))
            devices.clear()  # 窗口开始后，调用方的设备表被改
            return {}, {}

    out = await monitor.async_monitor(hass, _Tuya(), None, devices)
    assert len(out.channels) == 38
    assert out.rounds_total == 20
    assert all(len(c) == 14 for c in calls["cids"])
    # 下一次「开始监测」重新取（此时设备表已空）
    assert monitor.channels_from_devices(devices) == []


# ---------------------------------------------------------------------------
# C. 基线 / 缺失值 / 事件 / 排序 / 上限
# ---------------------------------------------------------------------------
async def test_missing_none_skips_and_truthy_equivalent_not_change(hass, fakes, monkeypatch):
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    tuya = rt.tuya
    cid = NEW_FOUR[0]

    def s2(dps, errs):
        dps[cid]["24"] = None   # None 不是「关」：跳过

    def s3(dps, errs):
        dps[cid]["24"] = False

    def s5(dps, errs):
        dps[cid]["24"] = True

    def s6(dps, errs):
        dps[cid]["24"] = 1      # True 与 1 归一化后都是「开」→ 不算变化

    def s7(dps, errs):
        dps[cid]["24"] = False

    _script_scan(tuya, {2: s2, 3: s3, 5: s5, 6: s6, 7: s7})
    out = await monitor.async_monitor(hass, tuya, rt.gateway, devices_45())
    assert out.rounds_partial == 1  # 只有 None 的那轮少 1 通道
    assert out.rounds_ok == 9 and out.rounds_failed == 0
    assert out.stop_reason == "changed"
    chs = [c for c in out.changed if c.cid == cid and c.dp == "24"]
    assert len(chs) == 1
    assert [(e.before, e.after, e.t_s) for e in chs[0].events] == [
        ("关", "开", 4.0), ("开", "关", 6.0),
    ]
    assert chs[0].count == 2


async def test_late_baseline_and_unread_channels_issues(hass, fakes, monkeypatch):
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    tuya = rt.tuya
    late_cid = NEW_FOUR[0]
    unread_cid = NEW_FOUR[1]

    def mut(dps, errs):
        dps.pop(unread_cid, None)  # 全程没读到
        if mut.n == 1:
            mut.n += 1
            return {k: v for k, v in dps.items() if k != late_cid}, {}
        mut.n += 1

    mut.n = 1
    _script_scan(tuya, {i: mut for i in range(1, 61)})
    out = await monitor.async_monitor(hass, tuya, rt.gateway, devices_45())
    assert out.rounds_total == 20 and out.rounds_ok == 20 and out.rounds_failed == 0
    assert out.rounds_partial == 20
    assert {c.cid for c in out.unread_channels} == {unread_cid}
    assert len(out.unread_channels) == 4
    assert {c.cid for c in out.baseline_missing} == {late_cid}
    assert len(out.baseline_missing) == 4
    assert out.changed == []
    joined = "\n".join(out.issues)
    assert "部分轮询失败：20 轮" in joined
    assert "没读到" in joined and unread_cid in joined
    assert "基线缺 4 个通道" in joined and late_cid in joined
    assert "没有检测到变化" in monitor.render_result(out)


def test_render_group_tie_dp_numeric_and_row_fields():
    chans = _labels_for(monitor.channels_from_devices(devices_45()))
    by = {(c.cid, c.dp): c for c in chans}
    cid_a, cid_b = sorted(NEW_FOUR)  # 5d4b… < af97…
    # 两组的首个变化时间相同 → 按 cid 升序；组内按 dp 数值升序
    a24 = by[(cid_a, "24")]
    a25 = by[(cid_a, "25")]
    b24 = by[(cid_b, "24")]
    assert cid_a < cid_b
    out = monitor.MonitorOutcome(
        channels=chans, rounds_total=60, rounds_ok=60,
        started_wall_dt=None, ended_wall_dt=None,
    )
    out.changed = [
        monitor.ChangedChannel(
            channel=a25,
            events=[monitor.ChangeEvent(1.0, "关", "开"),
                    monitor.ChangeEvent(2.0, "开", "关")],
        ),
        monitor.ChangedChannel(
            channel=a24, events=[monitor.ChangeEvent(3.0, "关", "开")],
        ),
        monitor.ChangedChannel(
            channel=b24, events=[monitor.ChangeEvent(1.0, "关", "开")],
        ),
    ]
    out.events = [e for ch in out.changed for e in ch.events]
    text = monitor.render_result(out)
    assert "3 个通道有反应（共 4 次变化）" in text
    ga = text.index(f"四路复合开关 {cid_a} · light")
    gb = text.index(f"四路复合开关 {cid_b} · light")
    assert ga < gb  # tie → cid asc
    idx24 = text.index("- dp24")
    idx25 = text.index("- dp25")
    assert idx24 < idx25  # 组内 dp 数值升序（不是事件时间序）
    assert "关→开 @T+3s" in text
    assert (
        f"设备：四路复合开关 {cid_a} · dp24（light_{cid_a}_24）" in text
    )
    assert "｜2 次｜首次 T+1s｜" in text


async def test_tick_grid_slow_rounds_no_catchup(hass, fakes, monkeypatch):
    clock, sleeps = _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    tuya = rt.tuya
    starts: list[float] = []

    def slow(cids, deadline=None):
        starts.append(clock.t)
        clock.t += 2.5
        return {c: dict(tuya.dps_by_cid.get(c, {})) for c in cids}, {}

    tuya.scan_status = slow
    out = await monitor.async_monitor(hass, tuya, rt.gateway, devices_45())
    assert out.rounds_total == len(starts) == 6
    assert out.deadline == out.started_at + 20.0
    assert all(t < out.deadline for t in starts)
    gaps = [b - a for a, b in zip(starts, starts[1:])]
    assert all(g >= 3.5 - 1e-9 for g in gaps)  # 2.5s 读 + 1.0s 等
    assert set(sleeps) == {1.0}
    assert out.rounds_ok == 6 and out.rounds_failed == 0


async def test_exception_round_counted_failed_no_crash(hass, fakes, monkeypatch):
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    tuya = rt.tuya
    n = {"i": 0}

    def scan(cids, deadline=None):
        n["i"] += 1
        if n["i"] == 5:
            raise RuntimeError("boom")
        return {c: dict(tuya.dps_by_cid.get(c, {})) for c in cids}, {}

    tuya.scan_status = scan
    out = await monitor.async_monitor(hass, tuya, rt.gateway, devices_45())
    assert out.rounds_total == 20
    assert out.rounds_failed == 1 and out.rounds_ok == 19 and out.rounds_partial == 0
    assert out.last_error == "boom"
    assert monitor.fatal_error(out) == ""
    assert monitor.render_result(out)


async def test_monitor_partial_failed_rounds_after_valid_must_issue(hass, fakes, monkeypatch):
    """U-46：有 ≥2 次有效轮且（后续）部分失败 → 正常结果 + issues。"""
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    tuya = rt.tuya
    n = {"i": 0}

    def scan(cids, deadline=None):
        n["i"] += 1
        if n["i"] <= 2:
            return {c: dict(tuya.dps_by_cid.get(c, {})) for c in cids}, {}
        return {}, {c: "dps 读取失败" for c in cids}

    tuya.scan_status = scan
    out = await monitor.async_monitor(hass, tuya, rt.gateway, devices_45())
    assert out.rounds_ok == 2 and out.rounds_failed == 18
    assert monitor.fatal_error(out) == ""  # 不是 error 态
    # U-46 / §6.4：有成功读数但之后 58 轮全失败 → 结果要带 issues 说明失败轮次
    assert out.issues and any("失败" in i for i in out.issues), out.issues


# ---------------------------------------------------------------------------
# D. 只读 / 锁 / 并发
# ---------------------------------------------------------------------------
async def test_monitor_deep_read_only_state_registries_and_counters(hass, fakes, monkeypatch):
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    tuya = rt.tuya
    gw = rt.gateway
    cid = NEW_FOUR[0]

    def turn_on(dps, errs):
        dps[cid]["24"] = True

    _script_scan(tuya, {2: turn_on})

    ent_reg = er.async_get(hass)
    dev_reg = dr.async_get(hass)
    ents_before = sorted(
        (e.entity_id, e.unique_id, e.device_id)
        for e in er.async_entries_for_config_entry(ent_reg, entry.entry_id)
    )
    devs_before = sorted(
        (d.id, d.name, tuple(sorted(d.identifiers)), d.via_device_id)
        for d in dr.async_entries_for_config_entry(dev_reg, entry.entry_id)
    )
    states_before = {
        e.entity_id: (hass.states.get(e.entity_id).state,
                      copy.deepcopy(dict(hass.states.get(e.entity_id).attributes)))
        for e in er.async_entries_for_config_entry(ent_reg, entry.entry_id)
    }
    opts_before = copy.deepcopy(dict(entry.options))
    data_before = copy.deepcopy(dict(entry.data))
    tuya_data_before = copy.deepcopy(rt.tuya_coord.data)
    knx_data_before = copy.deepcopy(rt.knx.data)
    poll_before = rt.knx._poll_index
    query_before = list(gw.query_calls)
    control_before = list(gw.control_calls)

    out = await monitor.async_monitor(
        hass, tuya, gw, devices_45(),
        tuya_lock=rt.tuya_coord._io_lock, knx_lock=rt.knx._io_lock,
    )
    assert len(out.changed) == 1  # 确实在跑（有变化）
    assert dict(entry.options) == opts_before
    assert dict(entry.data) == data_before
    assert sorted(
        (e.entity_id, e.unique_id, e.device_id)
        for e in er.async_entries_for_config_entry(ent_reg, entry.entry_id)
    ) == ents_before
    assert sorted(
        (d.id, d.name, tuple(sorted(d.identifiers)), d.via_device_id)
        for d in dr.async_entries_for_config_entry(dev_reg, entry.entry_id)
    ) == devs_before
    now_states = {
        e.entity_id: (hass.states.get(e.entity_id).state,
                      copy.deepcopy(dict(hass.states.get(e.entity_id).attributes)))
        for e in er.async_entries_for_config_entry(ent_reg, entry.entry_id)
    }
    assert now_states == states_before
    assert rt.tuya_coord.data == tuya_data_before
    assert rt.knx.data == knx_data_before
    assert rt.knx._poll_index == poll_before
    assert gw.query_calls == query_before and gw.control_calls == control_before
    assert tuya.set_calls == [] and tuya.online_calls == 0


async def test_monitor_holds_tuya_lock_blocks_poll_keeps_entity_available(
    hass, fakes, monkeypatch
):
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    clock, _sleeps = _patch_clock(monkeypatch)
    tuya = rt.tuya
    started = threading.Event()
    release = threading.Event()
    first = {"v": True}

    def blocking(cids, deadline=None):
        if first["v"]:
            first["v"] = False
            started.set()
            release.wait(10)
        return {c: dict(tuya.dps_by_cid.get(c, {})) for c in cids}, {}

    tuya.scan_status = blocking
    ent = next(
        e for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        if e.domain == "light"
    )
    state_before = hass.states.get(ent.entity_id).state

    task = hass.async_create_task(
        monitor.async_monitor(
            hass, tuya, rt.gateway, devices_45(),
            tuya_lock=rt.tuya_coord._io_lock, knx_lock=rt.knx._io_lock,
        )
    )
    assert await hass.async_add_executor_job(started.wait, 5)
    assert rt.tuya_coord._io_lock.locked() is True
    assert rt.knx._io_lock.locked() is False  # loadModules 的 knx_lock 已释放

    acquired = asyncio.Event()

    async def waiter():
        async with rt.tuya_coord._io_lock:
            acquired.set()

    w = hass.async_create_task(waiter())
    for _ in range(5):
        await asyncio.sleep(0)
    assert acquired.is_set() is False  # 整窗持锁：轮询/控制在等锁
    st = hass.states.get(ent.entity_id)
    assert st.state == state_before and st.state != "unavailable"
    assert rt.tuya_coord.last_update_success is True

    release.set()
    out = await asyncio.wait_for(task, 10)
    await asyncio.wait_for(acquired.wait(), 2)
    await w
    assert out.rounds_total == 20
    assert rt.tuya_coord._io_lock.locked() is False

    # 窗口结束后 coordinator 轮询恢复
    before_calls = len(tuya.status_calls)
    await rt.tuya_coord.async_refresh()
    assert len(tuya.status_calls) > before_calls
    assert rt.tuya_coord.last_update_success is True


async def test_knx_lock_wraps_load_modules_and_executor_threads(hass, fakes, monkeypatch):
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    obs = {"scan_threads": set()}
    orig_lm = rt.gateway.load_modules_detailed
    orig_scan = rt.tuya.scan_status

    def wrapped_lm():
        obs["load_locked"] = rt.knx._io_lock.locked()
        obs["load_thread"] = threading.get_ident()
        return orig_lm()

    def wrapped_scan(cids, deadline=None):
        obs["scan_threads"].add(threading.get_ident())
        return orig_scan(cids, deadline=deadline)

    rt.gateway.load_modules_detailed = wrapped_lm
    rt.tuya.scan_status = wrapped_scan
    await monitor.async_monitor(
        hass, rt.tuya, rt.gateway, devices_45(),
        tuya_lock=rt.tuya_coord._io_lock, knx_lock=rt.knx._io_lock,
    )
    main = threading.main_thread().ident
    assert obs["load_locked"] is True  # loadModules 在 knx_lock 内跑 executor
    assert obs["load_thread"] != main
    assert obs["scan_threads"] and main not in obs["scan_threads"]
    assert rt.gateway.load_modules_calls == 1


async def test_other_flows_scan_and_monitor_busy_while_monitor_running(
    hass, fakes, monkeypatch
):
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    started = threading.Event()
    release = threading.Event()
    first = {"v": True}

    def blocking(cids, deadline=None):
        if first["v"]:
            first["v"] = False
            started.set()
            release.wait(10)
        return {c: dict(rt.tuya.dps_by_cid.get(c, {})) for c in cids}, {}

    rt.tuya.scan_status = blocking
    fid = await _options_init(hass, entry)
    r = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "monitor"}
    )
    assert r["step_id"] == "monitor"
    r = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "monitor_duration"}
    )
    assert r["type"] is FlowResultType.FORM and r["step_id"] == "monitor_duration"
    r = await hass.config_entries.options.async_configure(
        fid, {"duration": "20"}
    )
    assert r["type"] is FlowResultType.SHOW_PROGRESS
    task = hass.config_entries.options._progress[fid].async_get_progress_task()
    assert await hass.async_add_executor_job(started.wait, 5)
    assert rt.scan_in_progress is True

    fid2 = await _options_init(hass, entry)
    r2 = await hass.config_entries.options.async_configure(
        fid2, {"next_step_id": "scan"}
    )
    assert r2["step_id"] == "scan_busy"

    fid3 = await _options_init(hass, entry)
    r3 = await hass.config_entries.options.async_configure(
        fid3, {"next_step_id": "monitor"}
    )
    assert r3["step_id"] == "monitor_busy"
    r3b = await hass.config_entries.options.async_configure(
        fid3, {"next_step_id": "monitor_duration"}
    )
    assert r3b["step_id"] == "monitor_busy"

    # 同一 flow 再进 monitor_start → 同一个 task，不新起第二个
    flow_obj = hass.config_entries.options._progress[fid]
    again = await flow_obj.async_step_monitor_start()
    assert again["type"] is FlowResultType.SHOW_PROGRESS
    assert hass.config_entries.options._progress[fid].async_get_progress_task() is task

    release.set()
    await hass.async_block_till_done()
    r = await hass.config_entries.options.async_configure(fid)
    assert r["step_id"] == "monitor_result"
    assert rt.scan_in_progress is False


async def test_no_tuya_and_no_channels_do_not_call_load_modules_or_scan(hass, fakes, monkeypatch):
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    gw = rt.gateway
    before_lm = gw.load_modules_calls
    rt.tuya = None
    fid = await _options_init(hass, entry)
    r = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "monitor"}
    )
    assert r["step_id"] == "monitor_no_tuya"
    assert gw.load_modules_calls == before_lm

    from tests.test_discovery_flow import _make_entry, _setup

    only_knx = [d for d in devices_45() if not d.get("cid")]
    entry2 = _make_entry("monitor-gap-nochan", only_knx)
    await _setup(hass, entry2)
    rt2 = entry2.runtime_data
    assert rt2.tuya is not None
    assert rt2.gateway.load_modules_calls == 0
    fid2 = await _options_init(hass, entry2)
    r2 = await hass.config_entries.options.async_configure(
        fid2, {"next_step_id": "monitor"}
    )
    assert r2["step_id"] == "monitor_no_channels"
    assert rt2.gateway.load_modules_calls == 0
    assert rt2.tuya.scan_status_calls == []


async def test_flow_baseline_only_goes_monitor_error(hass, fakes, monkeypatch):
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    tuya = rt.tuya
    n = {"i": 0}

    def scan(cids, deadline=None):
        n["i"] += 1
        if n["i"] == 1:
            return {c: dict(tuya.dps_by_cid.get(c, {})) for c in cids}, {}
        return {}, {c: "dps 读取失败" for c in cids}

    tuya.scan_status = scan
    fid, r = await _monitor_to_result(hass, entry)
    assert r["step_id"] == "monitor_error"
    assert "只拿到基线" in r["description_placeholders"]["error"]
    assert list(r["menu_options"]) == ["monitor_again", "init"]
    assert rt.scan_in_progress is False
    flow_obj = hass.config_entries.options._progress[fid]
    assert flow_obj._monitor_task is None


async def test_renamed_device_row_uses_current_name_and_aid(hass, fakes, monkeypatch):
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    cid = NEW_FOUR[0]
    devs = devices_45()
    for d in devs:
        if d["aid"] == f"light_{cid}_24":
            d["name"] = "客厅主灯"
    _script_scan(rt.tuya, {2: lambda dps, errs: dps[cid].__setitem__("24", True)})
    out = await monitor.async_monitor(hass, rt.tuya, rt.gateway, devs)
    text = monitor.render_result(out)
    assert f"设备：客厅主灯（light_{cid}_24）" in text


# ---------------------------------------------------------------------------
# E. 静态 / 文档（U-27 / U-59 / U-60 / U-62 / U-64）
# ---------------------------------------------------------------------------
def test_monitor_static_contract_and_docs():
    import json
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    comp = root / "custom_components" / "zsh_bridge"
    src = (comp / "monitor.py").read_text()
    flow_src = (comp / "config_flow.py").read_text()
    assert "async_register" not in src and "webhook" not in src.lower()
    assert "http" not in src.lower() and "websocket" not in src.lower()
    assert "<style" not in src and "--c-" not in src
    manifest = json.loads((comp / "manifest.json").read_text())
    assert manifest["requirements"] == ["tinytuya==1.22.0"]
    assert "paho" not in src.lower() and "bemfa" not in src.lower()
    # 64 条 U；旧文档 59 S / 54 T 计数不变
    ug = (root / "docs" / "design-monitor.md").read_text()
    assert len([ln for ln in ug.splitlines() if ln.startswith("- [ ] **U-")]) == 64
    d1 = (root / "docs" / "design-discovery.md").read_text()
    d2 = (root / "docs" / "design-scan2.md").read_text()
    assert len([ln for ln in d1.splitlines() if ln.startswith("- [ ] **S-")]) == 59
    assert len([ln for ln in d2.splitlines() if ln.startswith("- [ ] **T-")]) == 54
    assert "## 7. 未验证" in ug
    # 新菜单 monitor 在 config_flow 的 init 菜单里
    assert '"monitor"' in flow_src
    # U-49：scan_status 内部仍用 TuyaLocal._io_lock（和 scan 同一把 RLock）
    tsrc = (comp / "tuya_local.py").read_text()
    i = tsrc.index("def scan_status")
    assert "with self._io_lock:" in tsrc[i:i + 4000]
    assert tsrc.count("self._io_lock = threading.RLock()") == 1
    assert not (comp / "http.py").exists()
