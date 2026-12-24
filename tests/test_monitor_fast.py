"""实时监测 更快看到结果：时长可选 + 变化后 3 秒早停（docs/design-monitor-fast.md）。"""
from __future__ import annotations

import copy

import pytest
from homeassistant.data_entry_flow import FlowResultType

from custom_components.zsh_bridge import monitor
from tests.test_discovery_flow import _options_init
from tests.test_discovery2_flow import NEW_FOUR
from tests.test_monitor_flow import (
    _monitor_to_result,
    _patch_clock,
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


# ---------------------------------------------------------------------------
# A. 常量 / 时长选择
# ---------------------------------------------------------------------------
def test_fast_constants():
    assert monitor.MONITOR_WINDOW_OPTIONS == (10, 20, 30, 60)
    assert monitor.MONITOR_DEFAULT_WINDOW_S == 20.0
    assert monitor.MONITOR_QUIET_S == 3.0
    assert not hasattr(monitor, "MONITOR_WINDOW_S")


async def test_monitor_menu_to_duration_form_defaults(hass, fakes, monkeypatch):
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data

    fid = await _options_init(hass, entry)
    r = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "monitor"}
    )
    assert r["step_id"] == "monitor"
    assert list(r["menu_options"]) == ["monitor_duration", "init"]

    r = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "monitor_duration"}
    )
    assert r["type"] is FlowResultType.FORM
    assert r["step_id"] == "monitor_duration"
    fields = r["data_schema"].schema
    assert {getattr(k, "schema", None) for k in fields} == {"duration"}
    key = next(k for k in fields if getattr(k, "schema", None) == "duration")
    assert key.default() == "20"
    sel = fields[key]
    assert sel.selector_type == "select"
    assert sel.config["mode"] == "dropdown"
    assert [(o["value"], o["label"]) for o in sel.config["options"]] == [
        ("10", "10 秒"), ("20", "20 秒"), ("30", "30 秒"), ("60", "60 秒")
    ]
    # opening 说明/表单 doesn't start anything
    assert rt.tuya.scan_status_calls == []
    assert rt.scan_in_progress is False
    assert hass.config_entries.options._progress[fid].async_get_progress_task() is None


async def test_monitor_duration_invalid_value_stays_on_form(hass, fakes, monkeypatch):
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    fid = await _options_init(hass, entry)
    await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "monitor"}
    )
    await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "monitor_duration"}
    )
    r = await hass.config_entries.options.async_configure(fid, {"duration": "25"})
    assert r["type"] is FlowResultType.FORM
    assert r["step_id"] == "monitor_duration"
    assert r["errors"] == {"duration": "invalid_duration"}
    assert rt.tuya.scan_status_calls == []
    assert rt.scan_in_progress is False
    assert hass.config_entries.options._progress[fid].async_get_progress_task() is None


async def test_four_durations_reach_progress_and_monitor_again_refills_last(
    hass, fakes, monkeypatch
):
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    before = copy.deepcopy(dict(entry.options))

    fid = await _options_init(hass, entry)
    await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "monitor"}
    )
    await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "monitor_duration"}
    )

    for duration in ("10", "20", "30", "60"):
        r = await hass.config_entries.options.async_configure(
            fid, {"duration": duration}
        )
        assert r["type"] is FlowResultType.SHOW_PROGRESS
        assert r["step_id"] == "monitor_start"
        assert r["progress_action"] == "monitoring"
        assert r["description_placeholders"]["window_s"] == duration
        await hass.async_block_till_done()
        r = await hass.config_entries.options.async_configure(fid)
        assert r["step_id"] == "monitor_result"
        text = r["description_placeholders"]["result"]
        assert f"计划 {duration} 秒" in text
        assert f"有效轮询 {duration} / {duration} 轮" in text
        assert "到时结束" in text
        if duration == "60":
            assert "60 秒" in text  # 仅因所选时长本来就 60
        else:
            assert "60 秒" not in text and "60 轮" not in text
        # monitor_again → duration form, default = last selected
        r = await hass.config_entries.options.async_configure(
            fid, {"next_step_id": "monitor_again"}
        )
        assert r["type"] is FlowResultType.FORM
        assert r["step_id"] == "monitor_duration"
        key = next(
            k for k in r["data_schema"].schema
            if getattr(k, "schema", None) == "duration"
        )
        assert key.default() == duration

    assert dict(entry.options) == before
    assert "duration" not in entry.options
    assert all("duration" not in d for d in entry.options["devices"])


async def test_new_options_flow_defaults_back_to_20(hass, fakes, monkeypatch):
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    fid, r = await _monitor_to_result(hass, entry, duration="30")
    assert r["step_id"] == "monitor_result"
    # leave this flow via init → close so a brand new flow is created
    await hass.config_entries.options.async_configure(fid, {"next_step_id": "init"})
    await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "close"}
    )
    fid2 = await _options_init(hass, entry)
    await hass.config_entries.options.async_configure(
        fid2, {"next_step_id": "monitor"}
    )
    r = await hass.config_entries.options.async_configure(
        fid2, {"next_step_id": "monitor_duration"}
    )
    key = next(
        k for k in r["data_schema"].schema
        if getattr(k, "schema", None) == "duration"
    )
    assert key.default() == "20"


# ---------------------------------------------------------------------------
# B. 早停 / 轮数与时长口径 / 竞争
# ---------------------------------------------------------------------------
async def test_60s_window_change_at_10_early_stops_at_13(hass, fakes, monkeypatch):
    clock, sleeps = _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    tuya = rt.tuya
    cid = NEW_FOUR[0]

    # call #11 is at t0+10 → first change → quiet until 13 → stop early
    _script_scan(tuya, {11: lambda dps, errs: dps[cid].__setitem__("24", True)})
    out = await monitor.async_monitor(
        hass, tuya, rt.gateway, devices_45(),
        window_s=60,
        tuya_lock=rt.tuya_coord._io_lock,
        knx_lock=rt.knx._io_lock,
    )
    assert out.window_s == 60
    assert out.deadline == out.started_at + 60.0
    assert out.stop_reason == "changed" and out.early_stopped is True
    assert out.quiet_s == 3.0
    assert out.duration_s == 13.0
    assert out.rounds_total == 13 and out.rounds_ok == 13
    assert len(tuya.scan_status_calls) == 13
    assert out.changed[0].events[0].t_s == 10.0
    assert not rt.tuya_coord._io_lock.locked()

    text = monitor.render_result(out)
    assert text.splitlines()[0] == (
        "实时监测结果 · 计划 60 秒 · 实际 13.0 秒 · "
        "提前结束（变化后 3 秒无新变化） · 38 通道 · 有效轮询 13 / 13 轮"
    )
    assert "开→关" not in text and "关→开 @T+10s" in text

    # 到 end_at 后不再 scan_status
    assert all(c["deadline"] == out.deadline for c in tuya.scan_status_calls)
    assert clock.t == out.started_at + 13.0


async def test_rolling_quiet_resets_on_new_change(hass, fakes, monkeypatch):
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    tuya = rt.tuya
    cid = NEW_FOUR[0]

    def on(dps, errs):
        dps[cid]["24"] = True

    def off(dps, errs):
        dps[cid]["25"] = True

    # first change @T+10 (call 11), another @T+12 (call 13) → quiet until 15
    _script_scan(tuya, {11: on, 13: off})
    out = await monitor.async_monitor(
        hass, tuya, rt.gateway, devices_45(), window_s=60
    )
    assert out.stop_reason == "changed"
    assert out.duration_s == 15.0
    assert out.rounds_total == 15
    assert out.changed[0].last_s == 10.0
    assert out.changed[-1].last_s == 12.0


async def test_quiet_past_deadline_ends_as_duration(hass, fakes, monkeypatch):
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    tuya = rt.tuya
    cid = NEW_FOUR[0]

    # window 10: change at T+9 → quiet would be 12 → capped by deadline → duration
    _script_scan(tuya, {10: lambda dps, errs: dps[cid].__setitem__("24", True)})
    out = await monitor.async_monitor(
        hass, tuya, rt.gateway, devices_45(), window_s=10
    )
    assert out.window_s == 10
    assert out.stop_reason == "duration" and out.early_stopped is False
    assert out.duration_s == 10.0
    assert out.rounds_total == 10
    assert out.changed[0].events[0].t_s == 9.0
    assert "到时结束" in monitor.render_result(out)


async def test_short_window_early_stop_at_6(hass, fakes, monkeypatch):
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    tuya = rt.tuya
    cid = NEW_FOUR[0]

    # window 10: change at T+3 → quiet 6 < 10 → early stop at 6
    _script_scan(tuya, {4: lambda dps, errs: dps[cid].__setitem__("24", True)})
    out = await monitor.async_monitor(
        hass, tuya, rt.gateway, devices_45(), window_s=10
    )
    assert out.stop_reason == "changed"
    assert out.duration_s == 6.0
    assert out.rounds_total == 6
    assert out.changed[0].first_s == 3.0


async def test_default_window_20_no_change_runs_full(hass, fakes, monkeypatch):
    clock, _sleeps = _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    out = await monitor.async_monitor(hass, rt.tuya, rt.gateway, devices_45())
    assert out.window_s == 20 and out.quiet_s == 3.0
    assert out.stop_reason == "duration"
    assert out.duration_s == 20.0
    assert out.rounds_total == 20 and out.rounds_ok == 20
    assert out.started_at + 20.0 == out.deadline
    assert clock.t == out.deadline
    text = monitor.render_result(out)
    assert text.splitlines()[0] == (
        "实时监测结果 · 计划 20 秒 · 实际 20.0 秒 · 到时结束 · 38 通道 · "
        "有效轮询 20 / 20 轮"
    )
    assert "没有检测到变化。" in text
    assert "没列出的通道在本次监测内没有检测到变化。" in text
    assert "60 秒" not in text and "60 轮" not in text


async def test_none_and_equivalent_reading_do_not_arm_quiet(hass, fakes, monkeypatch):
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    tuya = rt.tuya
    cid = NEW_FOUR[0]
    # make the baseline value truthy (开); afterwards 1 is equivalent and None skips
    tuya.dps_by_cid[cid]["24"] = True

    def round2(dps, errs):
        dps[cid]["24"] = 1  # same normalised value → no event

    def round3(dps, errs):
        dps[cid]["24"] = None  # missing → skip, not 关

    _script_scan(tuya, {2: round2, 3: round3})
    out = await monitor.async_monitor(hass, tuya, rt.gateway, devices_45())
    assert out.changed == [] and out.events == []
    assert out.stop_reason == "duration"
    assert out.rounds_total == 20
    assert out.duration_s == 20.0


def test_stop_text_and_header_are_dynamic():
    chans = monitor.channels_from_devices(devices_45())
    out = monitor.MonitorOutcome(
        channels=chans, rounds_total=13, rounds_ok=13,
        duration_s=13.0, window_s=60, stop_reason="changed",
    )
    text = monitor.render_result(out)
    assert text.splitlines()[0].startswith(
        "实时监测结果 · 计划 60 秒 · 实际 13.0 秒 · "
        "提前结束（变化后 3 秒无新变化） · 38 通道 · 有效轮询 13 / 13 轮"
    )
    out.stop_reason = "duration"
    out.duration_s = 60.0
    out.rounds_ok = out.rounds_total = 60
    text2 = monitor.render_result(out)
    assert "到时结束" in text2
    assert "提前结束" not in text2


def test_fatal_error_and_unread_issue_say_this_monitor():
    chans = monitor.channels_from_devices(devices_45())
    out = monitor.MonitorOutcome(channels=chans, last_error="dps 读取失败")
    err = monitor.fatal_error(out)
    assert "基线读取失败：本次监测内没有任何一次成功的 status 读取" in err
    assert "60 秒" not in err

    out.rounds_ok = 1
    out.rounds_failed = 1
    err2 = monitor.fatal_error(out)
    assert err2.startswith("只拿到基线，之后没有一次成功的轮询")
    assert "60 秒" not in err2


async def test_unread_issue_uses_this_monitor_wording(hass, fakes, monkeypatch):
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    tuya = rt.tuya
    # drop one 4-way light cid in every round → 4 unread channels, never change
    cid = NEW_FOUR[0]
    orig = tuya.scan_status

    def scan(cids, deadline=None):
        dps, errs = orig(cids, deadline=deadline)
        dps.pop(cid, None)
        errs[cid] = "dps 读取失败"
        return dps, errs

    tuya.scan_status = scan
    out = await monitor.async_monitor(
        hass, tuya, rt.gateway, devices_45(), window_s=10
    )
    joined = "\n".join(out.issues)
    assert "⚠ 这些通道本次监测内没读到（没有参与比较）" in joined
    assert "60 秒内" not in joined
    assert len(out.unread_channels) == 4


async def test_early_stop_releases_lock_and_flag_in_flow(hass, fakes, monkeypatch):
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    before = copy.deepcopy(dict(entry.options))
    cid = NEW_FOUR[0]
    _script_scan(rt.tuya, {2: lambda dps, errs: dps[cid].__setitem__("24", True)})

    fid = await _options_init(hass, entry)
    await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "monitor"}
    )
    await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "monitor_duration"}
    )
    r = await hass.config_entries.options.async_configure(
        fid, {"duration": "60"}
    )
    assert r["type"] is FlowResultType.SHOW_PROGRESS
    await hass.async_block_till_done()

    # change at T+1 → quiet ends at T+4 → early stop inside the 60 s window
    r = await hass.config_entries.options.async_configure(fid)
    assert r["step_id"] == "monitor_result"
    text = r["description_placeholders"]["result"]
    assert "计划 60 秒 · 实际 4.0 秒 · 提前结束" in text
    assert "有效轮询 4 / 4 轮" in text
    assert rt.scan_in_progress is False
    assert rt.tuya_coord._io_lock.locked() is False
    assert dict(entry.options) == before
    assert "duration" not in entry.options
