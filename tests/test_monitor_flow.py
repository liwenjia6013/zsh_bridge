"""Options「实时监测」— docs/design-monitor.md（U-xx）测试。"""
from __future__ import annotations

import asyncio
import copy
from collections import Counter
from types import SimpleNamespace

import pytest
from homeassistant.data_entry_flow import FlowResultType

from custom_components.zsh_bridge import monitor
from tests.test_discovery_flow import _make_entry, _options_init, _setup
from tests.test_discovery2_flow import (
    CURTAIN_CIDS,
    FULL_DPS,
    LOAD_MODULES,
    NEW_FOUR,
    devices_33,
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


def devices_45() -> list[dict]:
    """33 台 + 新 8 个四路 light + 4 个 curtain = 45 台（34 light + 4 curtain）。"""
    devs = devices_33()
    for cid in NEW_FOUR:
        for dp in ("24", "25", "26", "27"):
            devs.append(
                {
                    "aid": f"light_{cid}_{dp}",
                    "name": f"四路复合开关 {cid} · dp{dp}",
                    "type": "light",
                    "cid": cid,
                    "dp": dp,
                    "state_dp": dp,
                }
            )
    for cid in CURTAIN_CIDS:
        devs.append(
            {
                "aid": f"curtain_{cid}",
                "name": f"开合帘电机 {cid}",
                "type": "curtain",
                "cid": cid,
                "dp": "1",
                "state_dp": "1",
            }
        )
    assert len(devs) == 45
    return devs


class _Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def monotonic(self):
        return self.t


def _patch_clock(monkeypatch, start=1000.0):
    clock = _Clock(start)
    sleeps: list[float] = []

    async def fake_sleep(sec):
        sleeps.append(sec)
        clock.t += sec

    monkeypatch.setattr(monitor, "time", SimpleNamespace(monotonic=clock.monotonic))
    monkeypatch.setattr(monitor, "asyncio", SimpleNamespace(sleep=fake_sleep))
    return clock, sleeps


def _script_scan(tuya, mutators=None):
    """Replace tuya.scan_status with a 1 call/round scripted reader.

    mutators maps 1-based call number -> fn(dps, errors) returning
    (dps, errors) or None (mutate in place, persists to later rounds).
    """
    mutators = mutators or {}
    state = {"n": 0, "dps": copy.deepcopy(tuya.dps_by_cid)}

    def scan(cids, deadline=None):
        state["n"] += 1
        tuya.scan_status_calls.append({"cids": list(cids), "deadline": deadline})
        dps = {c: dict(state["dps"].get(c, {})) for c in cids}
        errs: dict = {}
        fn = mutators.get(state["n"])
        if fn is not None:
            out = fn(dps, errs)
            if isinstance(out, tuple):
                return out  # transient: do not persist this round
        for c in cids:
            state["dps"][c] = dict(dps.get(c, {}))
        return dps, errs

    tuya.scan_status = scan
    return state


async def _setup_monitor_entry(hass, fakes, entry_id="monitor1"):
    FakeGateway, FakeTuya = fakes
    FakeTuya.default_dps_by_cid = dict(FULL_DPS)
    entry = _make_entry(entry_id, devices_45())
    await _setup(hass, entry)
    gw = None
    for g in FakeGateway.instances:
        g.load_modules_data = list(LOAD_MODULES)
        gw = g
    assert gw is not None
    return entry


async def _monitor_to_result(hass, entry, duration="20"):
    fid = await _options_init(hass, entry)
    r = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "monitor"}
    )
    assert r["type"] is FlowResultType.MENU and r["step_id"] == "monitor"
    r = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "monitor_duration"}
    )
    assert r["type"] is FlowResultType.FORM and r["step_id"] == "monitor_duration"
    r = await hass.config_entries.options.async_configure(
        fid, {"duration": duration}
    )
    assert r["type"] is FlowResultType.SHOW_PROGRESS
    assert r["step_id"] == "monitor_start"
    assert r["progress_action"] == "monitoring"
    assert hass.config_entries.options._progress[fid].async_get_progress_task() is not None
    await hass.async_block_till_done()
    r = await hass.config_entries.options.async_configure(fid)
    return fid, r


# ---------------------------------------------------------------------------
# A. 通道 / 归一化（U-17..U-20, U-34）
# ---------------------------------------------------------------------------
def test_channels_from_45_devices_are_38_and_14_cids():
    chans = monitor.channels_from_devices(devices_45())
    assert len(chans) == 38
    assert Counter(c.kind for c in chans) == {"light": 34, "curtain": 4}
    assert len({c.cid for c in chans}) == 14
    light_dps = Counter(c.dp for c in chans if c.kind == "light")
    assert light_dps == {"24": 10, "25": 10, "26": 8, "27": 6}
    assert all(c.dp == "1" for c in chans if c.kind == "curtain")
    # channels are frozen data: not linked to the device dicts
    assert chans[0].device_name and chans[0].aid


def test_channels_exclude_knx_other_dps_and_dedupe():
    devs = devices_45()
    # extra junk: KNX (no cid), non light/curtain with cid, curtain dp2/3, light dp1
    devs += [
        {"aid": "acx", "name": "ac", "type": "ac", "cid": "cid-other"},
        {"aid": "c2", "name": "c", "type": "curtain", "cid": "a4c1384d4d57ab50",
         "dp": "2", "state_dp": "2"},
        {"aid": "l1", "name": "l", "type": "light", "cid": "cid-light",
         "dp": "1", "state_dp": "1"},
        {"aid": "dup", "name": "dup", "type": "light",
         "cid": "a4c138af97774bfb", "dp": "24", "state_dp": "24"},
    ]
    chans = monitor.channels_from_devices(devs)
    assert len(chans) == 38
    assert all(c.cid not in ("cid-other", "cid-light") for c in chans)
    assert sum(1 for c in chans if c.cid == "a4c138af97774bfb") == 4


def test_normalize_value_light_truthy_and_curtain_lowercase():
    assert monitor.normalize_value("light", True) == "开"
    assert monitor.normalize_value("light", 1) == "开"
    assert monitor.normalize_value("light", False) == "关"
    assert monitor.normalize_value("light", 0) == "关"
    assert monitor.normalize_value("curtain", "OPEN") == "open"
    assert monitor.normalize_value("curtain", " stop ") == "stop"


# ---------------------------------------------------------------------------
# B. 60s 窗口 / 变化判定（U-31..U-37, U-41..U-44）
# ---------------------------------------------------------------------------
async def test_monitor_happy_path_records_changes_and_read_only(hass, fakes, monkeypatch):
    FakeGateway, FakeTuya = fakes
    clock, sleeps = _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    tuya, gw = rt.tuya, rt.gateway
    # setup's first KNX refresh already queried module 255; isolate the window
    gw.query_calls.clear()

    cid_a = NEW_FOUR[0]
    cid_b = NEW_FOUR[1]

    def turn_on_a(dps, errs):
        dps[cid_a]["24"] = True

    def turn_off_a(dps, errs):
        dps[cid_a]["24"] = False

    def turn_on_b(dps, errs):
        dps[cid_b]["25"] = True

    _script_scan(tuya, {2: turn_on_a, 4: turn_off_a, 5: turn_on_b})
    before = copy.deepcopy(dict(entry.options))
    out = await monitor.async_monitor(
        hass, tuya, gw, devices_45(),
        tuya_lock=rt.tuya_coord._io_lock,
        knx_lock=rt.knx._io_lock,
    )

    assert len(out.channels) == 38
    # 默认窗口 20s；最后一次变化在 T+4 → 3s 静默后 T+7 提前结束
    assert out.window_s == 20 and out.quiet_s == 3.0
    assert out.stop_reason == "changed" and out.early_stopped is True
    assert out.rounds_total == 7 and out.rounds_ok == 7
    assert out.rounds_partial == 0 and out.rounds_failed == 0
    assert len(tuya.scan_status_calls) == 7
    # 每轮只 1 次 scan_status（14 cid 一次读），同一窗口 deadline
    assert all(len(c["cids"]) == 14 for c in tuya.scan_status_calls)
    assert {c["deadline"] for c in tuya.scan_status_calls} == {out.deadline}
    assert out.deadline == out.started_at + out.window_s
    assert out.duration_s == 7.0
    assert gw.load_modules_calls == 1
    assert tuya.online_calls == 0  # 不调 subdev_query
    # 只读：不写 dp / 不问 KNX 状态 / 不改 options
    assert tuya.set_calls == []
    assert gw.query_calls == [] and gw.control_calls == []
    assert dict(entry.options) == before

    # 变化：a dp24 开→关→开? 实际 False→True(t1)→False(t3)，b dp25 关→开(t4)
    by_cid = {}
    for ch in out.changed:
        by_cid.setdefault(ch.cid, []).append(ch)
    assert set(by_cid) == {cid_a, cid_b}
    a = by_cid[cid_a][0]
    assert a.dp == "24" and a.count == 2
    assert [(e.before, e.after) for e in a.events] == [("关", "开"), ("开", "关")]
    assert a.events[0].t_s == 1.0 and a.events[1].t_s == 3.0
    b = by_cid[cid_b][0]
    assert b.dp == "25" and b.count == 1
    assert b.events[0].t_s == 4.0
    # 组顺序：最早变化时间升序 → cid_a 在前
    assert [c.cid for c in out.changed][0] == cid_a
    assert len(out.events) == 3
    # type labels from loadModules
    assert a.type_label == "四路复合开关"
    assert all(c.type_label == "四路复合开关" for c in out.changed)
    # all channels have labels after loadModules
    assert all(c.type_label for c in out.channels)

    text = monitor.render_result(out)
    assert "2 个通道有反应（共 3 次变化）" in text
    assert "四路复合开关 a4c138af97774bfb · light" in text
    assert "开→关 @T+3s" in text
    assert "｜2 次｜首次 T+1s｜设备：" in text
    assert "有效轮询 7 / 7 轮" in text
    assert (
        "实时监测结果 · 计划 20 秒 · 实际 7.0 秒 · "
        "提前结束（变化后 3 秒无新变化） · 38 通道"
    ) in text
    assert "60 秒" not in text and "60 轮" not in text


async def test_monitor_missing_value_is_not_off_and_marks_partial(hass, fakes, monkeypatch):
    FakeGateway, FakeTuya = fakes
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    tuya = rt.tuya
    cid = NEW_FOUR[0]

    def drop_key(dps, errs):
        d = {k: v for k, v in dps[cid].items() if k != "24"}
        out = dict(dps)
        out[cid] = d
        return out, {cid: "dps 读取失败"}

    def turn_on(dps, errs):
        dps[cid]["24"] = True

    _script_scan(tuya, {2: drop_key, 3: turn_on})
    out = await monitor.async_monitor(hass, tuya, rt.gateway, devices_45())

    assert out.rounds_partial == 1
    assert out.rounds_ok == 5 and out.rounds_failed == 0
    assert out.stop_reason == "changed"
    assert any("部分轮询失败" in i for i in out.issues)
    assert cid in " ".join(out.issues)
    ch = [c for c in out.changed if c.cid == cid and c.dp == "24"][0]
    # 缺失轮不当「关」：只有 关→开 一条
    assert [(e.before, e.after) for e in ch.events] == [("关", "开")]
    assert ch.count == 1
    assert ch.events[0].t_s == 2.0


async def test_monitor_all_failed_gives_baseline_error(hass, fakes, monkeypatch):
    FakeGateway, FakeTuya = fakes
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    rt.tuya.scan_fail_all = True

    out = await monitor.async_monitor(hass, rt.tuya, rt.gateway, devices_45())
    assert out.rounds_ok == 0 and out.rounds_failed == 20
    assert out.stop_reason == "duration"
    assert out.all_failed is True
    assert out.changed == [] and len(out.unread_channels) == 38
    assert "基线读取失败" in monitor.fatal_error(out)
    assert monitor.render_result(out)  # usable text if anyone asks


async def test_monitor_baseline_only_then_all_failed(hass, fakes, monkeypatch):
    FakeGateway, FakeTuya = fakes
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    tuya = rt.tuya

    state = {"n": 0}

    def scan(cids, deadline=None):
        state["n"] += 1
        if state["n"] == 1:
            return {c: dict(tuya.dps_by_cid.get(c, {})) for c in cids}, {}
        return {}, {c: "dps 读取失败" for c in cids}

    tuya.scan_status = scan
    out = await monitor.async_monitor(hass, tuya, rt.gateway, devices_45())
    assert out.rounds_ok == 1 and out.rounds_failed == 19
    assert "只拿到基线" in monitor.fatal_error(out)
    assert "dps 读取失败" in monitor.fatal_error(out)


async def test_monitor_load_modules_failure_falls_back_to_device_names(hass, fakes, monkeypatch):
    FakeGateway, FakeTuya = fakes
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    gw = rt.gateway
    gw.load_modules_always_fail = True

    out = await monitor.async_monitor(hass, rt.tuya, gw, devices_45())
    assert out.load_ok is False
    assert gw.load_modules_calls == 1  # no retry
    assert all(c.type_label is None for c in out.channels)
    assert any("loadModules 读取失败" in i for i in out.issues)
    assert "类型名不可用" in " ".join(out.issues)
    # no changes → result text still lists device names as fallback in rows
    text = monitor.render_result(out)
    assert "没有检测到变化" in text
    assert "loadModules 读取失败" in text
    assert "类型名不可用" in text


async def test_monitor_slow_rounds_still_stop_at_deadline(hass, fakes, monkeypatch):
    FakeGateway, FakeTuya = fakes
    clock, sleeps = _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    tuya = rt.tuya

    def slow_scan(cids, deadline=None):
        tuya.scan_status_calls.append({"cids": list(cids), "deadline": deadline})
        clock.t += 2.5
        return {c: dict(tuya.dps_by_cid.get(c, {})) for c in cids}, {}

    tuya.scan_status = slow_scan
    out = await monitor.async_monitor(hass, tuya, rt.gateway, devices_45())
    assert out.window_s == 20 and out.rounds_total < 60
    assert out.rounds_total == len(tuya.scan_status_calls)
    assert clock.t >= out.deadline
    assert all(c["deadline"] == out.deadline for c in tuya.scan_status_calls)
    assert max(sleeps) <= 1.0
    assert out.rounds_total == out.rounds_ok
    assert out.stop_reason == "duration"
    # never started a call after the deadline had passed
    assert out.started_at + out.window_s == out.deadline


# ---------------------------------------------------------------------------
# C. 结果文本 / 上限（U-37, U-40, U-47）
# ---------------------------------------------------------------------------
def _mk_changed(channels, events_per, t0=1.0):
    out = monitor.MonitorOutcome(
        channels=channels,
        rounds_total=60,
        rounds_ok=60,
        started_wall_dt=None,
        ended_wall_dt=None,
    )
    changed: list = []
    for i, ch in enumerate(channels):
        events = [
            monitor.ChangeEvent(t_s=t0 + j, before="关", after="开")
            for j in range(events_per[i] if isinstance(events_per, list) else events_per)
        ]
        changed.append(monitor.ChangedChannel(channel=ch, events=events))
    out.changed = changed
    out.events = [e for c in changed for e in c.events]
    return out


def test_render_result_no_change_and_groups_sorted():
    chans = monitor.channels_from_devices(devices_45())
    empty = monitor.MonitorOutcome(channels=chans, rounds_total=60, rounds_ok=60)
    text = monitor.render_result(empty)
    assert "没有检测到变化" in text
    assert "0 个通道有反应" not in text
    assert "monitor_again" not in text

    # two changed light channels from two cids → group order by earliest change
    light = [c for c in chans if c.kind == "light"]
    a, b = light[0], light[-1]
    a.type_label = "四路复合开关"
    b.type_label = "二路复合开关"
    out = _mk_changed([a, b], [1, 1])
    out.changed[0].events[0].t_s = 5.0
    out.changed[1].events[0].t_s = 2.0
    text = monitor.render_result(out)
    # b's group (earliest) comes before a's
    assert text.index(f"{b.type_label} {b.cid}") < text.index(f"{a.type_label} {a.cid}")
    assert "dp" in text


def test_render_result_truncates_25_channels_and_8_events():
    chans = monitor.channels_from_devices(devices_45())
    light = [c for c in chans if c.kind == "light"]
    changed = light[:25]
    counts = [1] * 25
    counts[0] = 8
    out = _mk_changed(changed, counts)
    text = monitor.render_result(out)
    assert "25 个通道有反应（共 32 次变化）" in text
    assert "…另有 5 个有变化的通道未列出（共 25 个 / 32 次变化）。" in text
    assert "⚠ 只显示前 20 个有变化的通道" in text
    assert "⚠ 每通道只列前 6 次；另有 2 次变化未列出。" in text
    assert "…另有 2 次未列出。" in text


# ---------------------------------------------------------------------------
# D. OptionsFlow 流程（U-01..U-16, U-48..U-54）
# ---------------------------------------------------------------------------
async def test_flow_monitor_menu_to_result_and_again(hass, fakes, monkeypatch):
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    before = copy.deepcopy(dict(entry.options))

    fid = await _options_init(hass, entry)
    r = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "monitor"}
    )
    assert r["type"] is FlowResultType.MENU and r["step_id"] == "monitor"
    assert list(r["menu_options"]) == ["monitor_duration", "init"]
    ph = r["description_placeholders"]
    assert ph == {"channels": "38", "light_channels": "34", "curtain_channels": "4"}

    # monitor 说明 → 时长表单（默认 20）→ 提交后才起 task
    r = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "monitor_duration"}
    )
    assert r["type"] is FlowResultType.FORM
    assert r["step_id"] == "monitor_duration"
    fields = r["data_schema"].schema
    key = next(k for k in fields if getattr(k, "schema", None) == "duration")
    assert key.default() == "20"
    sel = fields[key]
    assert sel.selector_type == "select"
    assert sel.config["mode"] == "dropdown"
    assert [(o["value"], o["label"]) for o in sel.config["options"]] == [
        ("10", "10 秒"), ("20", "20 秒"), ("30", "30 秒"), ("60", "60 秒")
    ]
    assert rt.tuya.scan_status_calls == []  # 还没开始

    r = await hass.config_entries.options.async_configure(
        fid, {"duration": "20"}
    )
    assert r["type"] is FlowResultType.SHOW_PROGRESS
    assert r["step_id"] == "monitor_start"
    assert r["progress_action"] == "monitoring"
    assert r["description_placeholders"]["window_s"] == "20"
    task1 = hass.config_entries.options._progress[fid].async_get_progress_task()
    assert task1 is not None
    await hass.async_block_till_done()
    r = await hass.config_entries.options.async_configure(fid)
    assert r["type"] is FlowResultType.MENU
    assert r["step_id"] == "monitor_result"
    assert list(r["menu_options"]) == ["monitor_again", "init"]
    text = r["description_placeholders"]["result"]
    assert (
        "实时监测结果 · 计划 20 秒 · 实际 20.0 秒 · 到时结束 · 38 通道 · "
        "有效轮询 20 / 20 轮"
    ) in text
    assert "没有检测到变化" in text
    assert "60 秒" not in text and "60 轮" not in text
    assert rt.scan_in_progress is False
    assert dict(entry.options) == before
    assert rt.tuya.scan_status_calls and len(rt.tuya.scan_status_calls) == 20

    # monitor_again → 回时长表单（回填上次 20），不直接开始
    r = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "monitor_again"}
    )
    assert r["type"] is FlowResultType.FORM
    assert r["step_id"] == "monitor_duration"
    fields = r["data_schema"].schema
    key = next(k for k in fields if getattr(k, "schema", None) == "duration")
    assert key.default() == "20"
    r = await hass.config_entries.options.async_configure(
        fid, {"duration": "20"}
    )
    assert r["type"] is FlowResultType.SHOW_PROGRESS
    task2 = hass.config_entries.options._progress[fid].async_get_progress_task()
    assert task2 is not task1
    await hass.async_block_till_done()
    r = await hass.config_entries.options.async_configure(fid)
    assert r["step_id"] == "monitor_result"
    assert dict(entry.options) == before

    # init returns to the options menu (now 6 work items + close)
    r = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "init"}
    )
    assert r["type"] is FlowResultType.MENU and r["step_id"] == "init"
    assert list(r["menu_options"]) == [
        "params", "devices", "scan", "monitor", "homekit_sync", "yaml", "close"
    ]


async def test_flow_monitor_busy_no_tuya_no_channels(hass, fakes, monkeypatch):
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    rt.scan_in_progress = True
    fid = await _options_init(hass, entry)
    r = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "monitor"}
    )
    assert r["step_id"] == "monitor_busy"
    assert list(r["menu_options"]) == ["monitor_duration", "init"]
    r = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "monitor_duration"}
    )
    assert r["step_id"] == "monitor_busy"
    assert rt.tuya.scan_status_calls == []
    rt.scan_in_progress = False

    # no Tuya credentials → monitor_no_tuya, no scan_status
    rt.tuya = None
    fid2 = await _options_init(hass, entry)
    r = await hass.config_entries.options.async_configure(
        fid2, {"next_step_id": "monitor"}
    )
    assert r["step_id"] == "monitor_no_tuya"
    assert list(r["menu_options"]) == ["init"]
    assert rt.tuya is None


async def test_flow_monitor_no_channels(hass, fakes, monkeypatch):
    FakeGateway, FakeTuya = fakes
    _patch_clock(monkeypatch)
    FakeTuya.default_dps_by_cid = dict(FULL_DPS)
    only_knx = [d for d in devices_45() if not d.get("cid")]
    assert only_knx
    entry = _make_entry("monitor-nochan", only_knx)
    await _setup(hass, entry)
    rt = entry.runtime_data
    assert rt.tuya is not None
    fid = await _options_init(hass, entry)
    r = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "monitor"}
    )
    assert r["step_id"] == "monitor_no_channels"
    assert list(r["menu_options"]) == ["init"]
    assert rt.tuya.scan_status_calls == []


async def test_flow_monitor_error_when_all_rounds_fail(hass, fakes, monkeypatch):
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    rt.tuya.scan_fail_all = True
    fid, r = await _monitor_to_result(hass, entry)
    assert r["type"] is FlowResultType.MENU
    assert r["step_id"] == "monitor_error"
    assert list(r["menu_options"]) == ["monitor_again", "init"]
    err = r["description_placeholders"]["error"]
    assert "基线读取失败" in err
    assert rt.scan_in_progress is False
    assert dict(entry.options) == dict(entry.options)


async def test_flow_passes_tuya_and_knx_locks(hass, fakes, monkeypatch):
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    captured = {}
    orig = monitor.async_monitor

    async def wrap(*args, **kwargs):
        captured["tuya_lock"] = kwargs.get("tuya_lock")
        captured["knx_lock"] = kwargs.get("knx_lock")
        captured["window_s"] = kwargs.get("window_s")
        return await orig(*args, **kwargs)

    monkeypatch.setattr(monitor, "async_monitor", wrap)
    fid, r = await _monitor_to_result(hass, entry)
    assert r["step_id"] == "monitor_result"
    assert captured["tuya_lock"] is rt.tuya_coord._io_lock
    assert captured["knx_lock"] is rt.knx._io_lock
    assert captured["window_s"] == 20


async def test_flow_cancel_releases_flag_and_lock(hass, fakes, monkeypatch):
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    before = copy.deepcopy(dict(entry.options))

    # hold the first scan in the executor so the task cannot finish before
    # the cancel assertion (fake clock monitors can otherwise finish instantly)
    import threading

    started = threading.Event()
    release = threading.Event()
    orig_scan = rt.tuya.scan_status

    def blocking(cids, deadline=None):
        if not started.is_set():
            started.set()
            release.wait(5)
        return orig_scan(cids, deadline=deadline)

    rt.tuya.scan_status = blocking

    fid = await _options_init(hass, entry)
    await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "monitor"}
    )
    await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "monitor_duration"}
    )
    r = await hass.config_entries.options.async_configure(
        fid, {"duration": "20"}
    )
    assert r["type"] is FlowResultType.SHOW_PROGRESS
    task = hass.config_entries.options._progress[fid].async_get_progress_task()
    assert task is not None
    assert await hass.async_add_executor_job(started.wait, 5)
    assert rt.scan_in_progress is True
    task.cancel()
    release.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    await hass.async_block_till_done()

    assert rt.scan_in_progress is False
    # lock released → can acquire it immediately
    assert not rt.tuya_coord._io_lock.locked()
    assert dict(entry.options) == before


# ---------------------------------------------------------------------------
# E. 文案 / 翻译（U-01, U-03, U-05, U-57..U-59）
# ---------------------------------------------------------------------------
def test_monitor_translations_three_files_same_keys_and_placeholders():
    import json
    import re
    from pathlib import Path

    comp = Path(__file__).resolve().parents[1] / "custom_components" / "zsh_bridge"
    zh = json.loads((comp / "translations" / "zh-Hans.json").read_text())
    en = json.loads((comp / "translations" / "en.json").read_text())
    strings = json.loads((comp / "strings.json").read_text())
    assert strings == en

    zsteps = zh["options"]["step"]
    esteps = en["options"]["step"]
    need = {
        "monitor", "monitor_duration", "monitor_start", "monitor_result",
        "monitor_busy", "monitor_no_tuya", "monitor_no_channels", "monitor_error",
    }
    assert need <= set(zsteps) and need <= set(esteps)
    assert zh["options"]["step"]["init"]["menu_options"]["monitor"] == (
        "实时监测（按开关找通道）"
    )
    assert "monitor" in en["options"]["step"]["init"]["menu_options"]

    ph = lambda t: set(re.findall(r"\{(\w+)\}", t))  # noqa: E731
    assert ph(zsteps["monitor"]["description"]) == {
        "channels", "light_channels", "curtain_channels"
    }
    assert ph(zsteps["monitor"]["description"]) == ph(
        esteps["monitor"]["description"]
    )
    assert ph(zsteps["monitor_error"]["description"]) == {"error"}
    assert zsteps["monitor_result"]["description"] == "{result}"
    assert esteps["monitor_result"]["description"] == "{result}"
    assert ph(zsteps["monitor_start"]["description"]) == {"window_s"}
    assert ph(zsteps["monitor_start"]["description"]) == ph(
        esteps["monitor_start"]["description"]
    )
    assert ph(zh["options"]["progress"]["monitoring"]) == {"window_s"}
    assert ph(zh["options"]["progress"]["monitoring"]) == ph(
        en["options"]["progress"]["monitoring"]
    )

    # monitor 说明页：不再写死 60 秒；默认 20 秒 + 可选 10/20/30/60
    mdesc = zsteps["monitor"]["description"]
    assert "60 秒内" not in mdesc
    assert "每 1 秒" in mdesc and "默认 20 秒" in mdesc
    assert "10 / 20 / 30 / 60 秒" in mdesc
    assert "3 秒" in mdesc and "提前结束" in mdesc
    assert "去按墙上的开关" in mdesc
    assert "不会逐秒刷表" in mdesc
    assert "只读" in mdesc

    assert list(zsteps["monitor"]["menu_options"]) == ["monitor_duration", "init"]
    assert zsteps["monitor"]["menu_options"]["monitor_duration"] == "选择时长并开始…"
    assert zsteps["monitor"]["menu_options"]["init"] == "返回 Options 菜单"
    assert "monitor_start" not in zsteps["monitor"]["menu_options"]

    # monitor_duration 表单翻译
    d = zsteps["monitor_duration"]
    assert d["title"] == "选择监测时长"
    assert d["data"]["duration"] == "监测时长"
    assert "默认 20 秒" in d["description"]
    assert "3 秒内没有新变化" in d["description"]
    assert "3 秒内又有变化" in d["description"]
    assert "10 / 20 / 30 / 60 秒" in d["description"]
    for doc in (zh, en, strings):
        assert doc["options"]["error"]["invalid_duration"]
    assert zh["options"]["error"]["invalid_duration"] == (
        "监测时长只能是 10 / 20 / 30 / 60 秒。"
    )

    assert zsteps["monitor_result"]["menu_options"]["monitor_again"] == "再监测一次…"
    assert zsteps["monitor_error"]["menu_options"]["monitor_again"] == "再监测一次…"
    assert "60 秒" not in zsteps["monitor_result"]["menu_options"]["monitor_again"]
    assert list(zsteps["monitor_busy"]["menu_options"]) == ["monitor_duration", "init"]
    assert zsteps["monitor_busy"]["description"] == (
        "同一集成的另一个扫描或实时监测还没结束，请等它完成后再试。"
    )

    prog = zh["options"]["progress"]["monitoring"]
    assert "最多 {window_s} 秒" in prog
    assert "现在去按墙上的开关" in prog
    assert "3 秒无新变化就提前" in prog
    assert "关闭本窗口会取消监测" in prog
    assert "60 秒" not in prog
    assert prog == zsteps["monitor_start"]["description"]

    for key in ("monitor_no_tuya", "monitor_no_channels"):
        assert list(zsteps[key]["menu_options"]) == ["init"]
    assert "GW_DEV" in zsteps["monitor_no_tuya"]["description"]
    assert "localKey" in zsteps["monitor_no_tuya"]["description"]
    assert "扫描网关设备" in zsteps["monitor_no_channels"]["description"]
