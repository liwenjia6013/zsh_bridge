"""桥测独立补测：实时监测 时长可选 + 3 秒滚动早停（docs/design-monitor-fast.md, U-65…U-120）。"""
from __future__ import annotations

import asyncio
import copy
from types import SimpleNamespace

import pytest
from homeassistant.data_entry_flow import FlowResultType

from custom_components.zsh_bridge import monitor
from tests.test_discovery_flow import _options_init
from tests.test_discovery2_flow import NEW_FOUR
from tests.test_monitor_flow import (
    _Clock,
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


def _duration_key(form):
    fields = form["data_schema"].schema
    key = next(k for k in fields if getattr(k, "schema", None) == "duration")
    return key, fields[key]


async def _to_duration_form(hass, entry):
    fid = await _options_init(hass, entry)
    r = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "monitor"}
    )
    assert r["step_id"] == "monitor"
    r = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "monitor_duration"}
    )
    assert r["type"] is FlowResultType.FORM
    assert r["step_id"] == "monitor_duration"
    return fid, r


# ---------------------------------------------------------------------------
# A. 时长表单 / 非法值 / 入口守卫
# ---------------------------------------------------------------------------
async def test_duration_invalid_variants_custom_value_then_valid(hass, fakes, monkeypatch):
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    fid, form = await _to_duration_form(hass, entry)
    key, sel = _duration_key(form)
    # HA select 的 custom_value=True 才让非法值能到 handler（U-69）
    assert sel.config.get("custom_value") is True
    assert sel.config["mode"] == "dropdown"
    assert [o["value"] for o in sel.config["options"]] == ["10", "20", "30", "60"]
    assert key.default() == "20"

    flow_obj = hass.config_entries.options._progress[fid]
    assert flow_obj._monitor_window_s == 20
    for bad in ("15", "0", "-1", "abc", "10.5", "30.0"):
        r = await hass.config_entries.options.async_configure(
            fid, {"duration": bad}
        )
        assert r["type"] is FlowResultType.FORM
        assert r["step_id"] == "monitor_duration"
        assert r["errors"] == {"duration": "invalid_duration"}
        # 非法值不落 flow 状态 / 不创建 task / 不多次读
        assert flow_obj._monitor_window_s == 20
        assert rt.tuya.scan_status_calls == []
        assert rt.scan_in_progress is False
        assert hass.config_entries.options._progress[fid].async_get_progress_task() is None
        k2, _ = _duration_key(r)
        assert k2.default() == "20"

    r = await hass.config_entries.options.async_configure(fid, {"duration": "30"})
    assert r["type"] is FlowResultType.SHOW_PROGRESS
    assert r["step_id"] == "monitor_start"
    assert r["description_placeholders"]["window_s"] == "30"
    assert flow_obj._monitor_window_s == 30
    await hass.async_block_till_done()
    r = await hass.config_entries.options.async_configure(fid)
    assert r["step_id"] == "monitor_result"


async def test_duration_submit_rechecks_busy_and_no_tuya(hass, fakes, monkeypatch):
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    fid, _ = await _to_duration_form(hass, entry)

    # 表单打开后另一个 scan/monitor 开始 → 提交时必须重新判 busy
    rt.scan_in_progress = True
    r = await hass.config_entries.options.async_configure(fid, {"duration": "20"})
    assert r["step_id"] == "monitor_busy"
    assert list(r["menu_options"]) == ["monitor_duration", "init"]
    assert rt.tuya.scan_status_calls == []
    assert hass.config_entries.options._progress[fid].async_get_progress_task() is None

    rt.scan_in_progress = False
    r = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "monitor_duration"}
    )
    assert r["type"] is FlowResultType.FORM
    # 表单打开后 Tuya 被清 → 提交时回 monitor_no_tuya，不开始
    rt.tuya = None
    r = await hass.config_entries.options.async_configure(fid, {"duration": "20"})
    assert r["step_id"] == "monitor_no_tuya"
    assert list(r["menu_options"]) == ["init"]
    assert rt.scan_in_progress is False


async def test_duration_submit_rechecks_no_channels(hass, fakes, monkeypatch):
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    fid, _ = await _to_duration_form(hass, entry)
    flow_obj = hass.config_entries.options._progress[fid]
    monkeypatch.setattr(flow_obj, "_monitor_channels", lambda: [])
    r = await hass.config_entries.options.async_configure(fid, {"duration": "20"})
    assert r["step_id"] == "monitor_no_channels"
    assert list(r["menu_options"]) == ["init"]
    assert rt.tuya.scan_status_calls == []
    assert rt.scan_in_progress is False


# ---------------------------------------------------------------------------
# B. 早停边界 / 滚动 / 时长口径
# ---------------------------------------------------------------------------
async def test_sustained_changes_run_to_window_and_stop_duration(hass, fakes, monkeypatch):
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    tuya = rt.tuya
    cid = NEW_FOUR[0]
    state = {"v": False}

    def flip(dps, errs):
        state["v"] = not state["v"]
        dps[cid]["24"] = state["v"]

    _script_scan(tuya, {i: flip for i in range(2, 12)})
    out = await monitor.async_monitor(hass, tuya, rt.gateway, devices_45(), window_s=10)
    assert out.rounds_total == 10 and out.rounds_ok == 10
    assert out.duration_s == 10.0
    assert out.stop_reason == "duration" and out.early_stopped is False
    assert len(out.events) == 9  # 每轮都在变，不提前停
    assert max(e.t_s for e in out.events) == 9.0
    assert all(0.0 <= e.t_s <= out.window_s for e in out.events)
    assert "到时结束" in monitor.render_result(out)


async def test_quiet_exactly_at_deadline_is_duration_just_before_is_changed(
    hass, fakes, monkeypatch
):
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    tuya = rt.tuya
    cid = NEW_FOUR[0]

    # window 20, change at T+17 → quiet 20 == deadline → 到时结束（不是提前）
    _script_scan(tuya, {18: lambda d, e: d[cid].__setitem__("24", True)})
    out = await monitor.async_monitor(hass, tuya, rt.gateway, devices_45(), window_s=20)
    assert out.changed[0].first_s == 17.0
    assert out.stop_reason == "duration" and out.early_stopped is False
    assert out.rounds_total == 20 and out.duration_s == 20.0

    # window 20, change at T+16 → quiet 19 < 20 → 提前结束
    _script_scan(tuya, {17: lambda d, e: d[cid].__setitem__("24", True)})
    out = await monitor.async_monitor(hass, tuya, rt.gateway, devices_45(), window_s=20)
    assert out.changed[0].first_s == 16.0
    assert out.stop_reason == "changed" and out.early_stopped is True
    assert out.rounds_total == 19 and out.duration_s == 19.0
    assert "提前结束（变化后 3 秒无新变化）" in monitor.render_result(out)

    # U-95：20 秒窗、T+10 首次变化、之后无变化 → 13 轮结束
    _script_scan(tuya, {11: lambda d, e: d[cid].__setitem__("24", True)})
    out = await monitor.async_monitor(hass, tuya, rt.gateway, devices_45(), window_s=20)
    assert out.stop_reason == "changed"
    assert out.rounds_total == 13 and out.duration_s == 13.0
    assert out.changed[0].first_s == 10.0


async def test_multiple_channels_same_round_arm_only_one_quiet(
    hass, fakes, monkeypatch
):
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    tuya = rt.tuya
    cid = NEW_FOUR[0]

    def both(dps, errs):
        dps[cid]["24"] = True
        dps[cid]["25"] = True

    _script_scan(tuya, {6: both})  # T+5 同一轮两个通道变化
    out = await monitor.async_monitor(hass, tuya, rt.gateway, devices_45(), window_s=20)
    assert len(out.changed) == 2 and len(out.events) == 2
    assert out.stop_reason == "changed"
    # 只重置一次 quiet：T+5 → T+8（不是每通道各加 3 秒）
    assert out.duration_s == 8.0 and out.rounds_total == 8
    assert all(e.t_s == 5.0 for e in out.events)


async def test_t_s_clamped_to_window_on_slow_change_round(hass, fakes, monkeypatch):
    clock, _sleeps = _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    tuya = rt.tuya
    cid = NEW_FOUR[0]
    n = {"i": 0}

    def scan(cids, deadline=None):
        n["i"] += 1
        if n["i"] == 1:
            return {c: dict(tuya.dps_by_cid.get(c, {})) for c in cids}, {}
        clock.t += 12.0  # 第 2 轮一次慢过 10 秒窗口
        d = {c: dict(tuya.dps_by_cid.get(c, {})) for c in cids}
        d[cid]["24"] = True
        return d, {}

    tuya.scan_status = scan
    out = await monitor.async_monitor(hass, tuya, rt.gateway, devices_45(), window_s=10)
    assert out.rounds_total == 2
    assert out.changed[0].events[0].t_s == 10.0  # clamp 到 window_s，不是 13.0
    assert out.duration_s == 13.0  # 实际耗时如实
    assert out.stop_reason == "duration"
    assert all(0.0 <= e.t_s <= 10.0 for e in out.events)


async def test_load_modules_time_is_inside_selected_window(hass, fakes, monkeypatch):
    clock, _sleeps = _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    orig = rt.gateway.load_modules_detailed

    def slow():
        clock.t += 2.0
        return orig()

    rt.gateway.load_modules_detailed = slow
    out = await monitor.async_monitor(
        hass, rt.tuya, rt.gateway, devices_45(), window_s=10
    )
    assert out.window_s == 10
    assert out.duration_s == 10.0
    assert out.rounds_total == 8  # 前 2 秒用在 loadModules 标签
    assert out.rounds_ok == 8
    assert out.stop_reason == "duration"
    assert rt.gateway.load_modules_calls == 1


async def test_change_after_monitor_again_clears_previous_events(hass, fakes, monkeypatch):
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    cid = NEW_FOUR[0]
    _script_scan(rt.tuya, {2: lambda d, e: d[cid].__setitem__("24", True)})
    fid, r = await _monitor_to_result(hass, entry, duration="60")
    assert r["step_id"] == "monitor_result"
    assert "提前结束" in r["description_placeholders"]["result"]
    assert rt.scan_in_progress is False

    # 结果 → monitor_again 回时长表单（默认上次 60）；改为 10 秒且无变化 → 跑满、
    # 上次 events 不残留
    r = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "monitor_again"}
    )
    assert r["type"] is FlowResultType.FORM and r["step_id"] == "monitor_duration"
    key, _ = _duration_key(r)
    assert key.default() == "60"
    _script_scan(rt.tuya, {})  # 新的 10 秒无变化窗口
    r = await hass.config_entries.options.async_configure(fid, {"duration": "10"})
    assert r["type"] is FlowResultType.SHOW_PROGRESS
    assert r["description_placeholders"]["window_s"] == "10"
    await hass.async_block_till_done()
    r = await hass.config_entries.options.async_configure(fid)
    text = r["description_placeholders"]["result"]
    assert r["step_id"] == "monitor_result"
    assert "计划 10 秒 · 实际 10.0 秒 · 到时结束" in text
    assert "有效轮询 10 / 10 轮" in text
    assert "没有检测到变化" in text
    assert "dp24" not in text


# ---------------------------------------------------------------------------
# D. 取消 / 锁 / error 后 again
# ---------------------------------------------------------------------------
async def test_cancel_during_quiet_period_releases_lock_and_flag(
    hass, fakes, monkeypatch
):
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    clock = _Clock(1000.0)
    monkeypatch.setattr(monitor, "time", SimpleNamespace(monotonic=clock.monotonic))

    reached = asyncio.Event()
    gate = asyncio.Event()
    n = {"i": 0}

    async def fake_sleep(sec):
        n["i"] += 1
        if n["i"] == 4:  # 即将等满 3 秒静默的那次 wait
            reached.set()
            await gate.wait()
            return
        clock.t += sec

    monkeypatch.setattr(monitor, "asyncio", SimpleNamespace(sleep=fake_sleep))
    cid = NEW_FOUR[0]
    _script_scan(rt.tuya, {2: lambda d, e: d[cid].__setitem__("24", True)})
    before = copy.deepcopy(dict(entry.options))

    fid, _ = await _to_duration_form(hass, entry)
    r = await hass.config_entries.options.async_configure(fid, {"duration": "60"})
    assert r["type"] is FlowResultType.SHOW_PROGRESS
    task = hass.config_entries.options._progress[fid].async_get_progress_task()
    assert task is not None
    await asyncio.wait_for(reached.wait(), 5)

    assert rt.scan_in_progress is True
    assert rt.tuya_coord._io_lock.locked() is True
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await hass.async_block_till_done()
    assert rt.scan_in_progress is False
    assert rt.tuya_coord._io_lock.locked() is False
    assert dict(entry.options) == before


async def test_early_stop_lock_released_and_coordinator_recovers(
    hass, fakes, monkeypatch
):
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    cid = NEW_FOUR[0]
    _script_scan(rt.tuya, {2: lambda d, e: d[cid].__setitem__("24", True)})
    before = copy.deepcopy(dict(entry.options))

    fid, r = await _monitor_to_result(hass, entry, duration="60")
    assert r["step_id"] == "monitor_result"
    text = r["description_placeholders"]["result"]
    assert "计划 60 秒 · 实际 4.0 秒 · 提前结束" in text
    assert "有效轮询 4 / 4 轮" in text
    assert rt.scan_in_progress is False
    assert rt.tuya_coord._io_lock.locked() is False

    # 早停后下一轮 Tuya 轮询恢复
    before_calls = len(rt.tuya.status_calls)
    await rt.tuya_coord.async_refresh()
    assert len(rt.tuya.status_calls) > before_calls
    assert rt.tuya_coord.last_update_success is True
    assert dict(entry.options) == before


async def test_monitor_again_from_error_returns_duration_default_last(
    hass, fakes, monkeypatch
):
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    rt = entry.runtime_data
    rt.tuya.scan_fail_all = True
    fid, r = await _monitor_to_result(hass, entry, duration="30")
    assert r["step_id"] == "monitor_error"

    r = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "monitor_again"}
    )
    assert r["type"] is FlowResultType.FORM
    assert r["step_id"] == "monitor_duration"
    key, _ = _duration_key(r)
    assert key.default() == "30"
    flow_obj = hass.config_entries.options._progress[fid]
    assert flow_obj._monitor_outcome is None
    assert flow_obj._monitor_task is None

    # 回填的是上次选的值；改成 10 后 window 也换成 10
    rt.tuya.scan_fail_all = False
    r = await hass.config_entries.options.async_configure(fid, {"duration": "10"})
    assert r["type"] is FlowResultType.SHOW_PROGRESS
    assert r["description_placeholders"]["window_s"] == "10"
    await hass.async_block_till_done()
    r = await hass.config_entries.options.async_configure(fid)
    assert r["step_id"] == "monitor_result"


async def test_invalid_after_again_keeps_last_good_and_default(hass, fakes, monkeypatch):
    _patch_clock(monkeypatch)
    entry = await _setup_monitor_entry(hass, fakes)
    fid, r = await _monitor_to_result(hass, entry, duration="30")
    assert r["step_id"] == "monitor_result"
    r = await hass.config_entries.options.async_configure(
        fid, {"next_step_id": "monitor_again"}
    )
    assert r["step_id"] == "monitor_duration"
    key, _ = _duration_key(r)
    assert key.default() == "30"

    r = await hass.config_entries.options.async_configure(fid, {"duration": "15"})
    assert r["type"] is FlowResultType.FORM
    assert r["errors"] == {"duration": "invalid_duration"}
    assert hass.config_entries.options._progress[fid]._monitor_window_s == 30
    key2, _ = _duration_key(r)
    assert key2.default() == "30"

    r = await hass.config_entries.options.async_configure(fid, {"duration": "10"})
    assert r["type"] is FlowResultType.SHOW_PROGRESS
    assert r["description_placeholders"]["window_s"] == "10"
    await hass.async_block_till_done()
    r = await hass.config_entries.options.async_configure(fid)
    assert r["step_id"] == "monitor_result"


# ---------------------------------------------------------------------------
# E. 文案 / 只读口径（不改 60 秒写死）
# ---------------------------------------------------------------------------
def test_duration_related_translations_and_no_stale_60():
    import json
    import re
    from pathlib import Path

    comp = Path(__file__).resolve().parents[1] / "custom_components" / "zsh_bridge"
    docs = [
        json.loads((comp / "translations" / name).read_text())
        for name in ("zh-Hans.json", "en.json")
    ] + [json.loads((comp / "strings.json").read_text())]
    ph = lambda t: set(re.findall(r"\{(\w+)\}", t))  # noqa: E731
    for d in docs:
        steps = d["options"]["step"]
        assert "monitor_duration" in steps
        assert "duration" in steps["monitor_duration"]["data"]
        assert d["options"]["error"]["invalid_duration"]
        for key in ("monitor_start", "monitor_result", "monitor_error",
                    "monitor_busy"):
            assert steps[key]
        assert ph(d["options"]["progress"]["monitoring"]) == {"window_s"}
        assert ph(steps["monitor_start"]["description"]) == {"window_s"}
    assert docs[0]["options"]["step"]["monitor"]["menu_options"]["monitor_duration"] == (
        "选择时长并开始…"
    )
    assert "duration" in docs[1]["options"]["step"]["monitor"]["menu_options"][
        "monitor_duration"
    ].lower()
    # 20 秒窗口的结果文案不含固定 60 秒/60 轮（直接构造 outcome 验证）
    chans = monitor.channels_from_devices(devices_45())
    out = monitor.MonitorOutcome(
        channels=chans, rounds_total=20, rounds_ok=20,
        duration_s=20.0, window_s=20, stop_reason="duration",
    )
    text = monitor.render_result(out)
    assert "计划 20 秒 · 实际 20.0 秒 · 到时结束" in text
    assert "60 秒" not in text and "60 轮" not in text
    assert "本次监测内没有检测到变化" in text


def test_fast_static_contract_and_docs():
    import json
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    comp = root / "custom_components" / "zsh_bridge"
    src = (comp / "monitor.py").read_text()
    assert "<style" not in src and "--c-" not in src
    assert "http" not in src.lower() and "websocket" not in src.lower()
    assert "paho" not in src.lower() and "bemfa" not in src.lower()
    manifest = json.loads((comp / "manifest.json").read_text())
    assert manifest["requirements"] == ["tinytuya==1.22.0"]
    # U-113：scan_status 仍用 TuyaLocal._io_lock
    tsrc = (comp / "tuya_local.py").read_text()
    i = tsrc.index("def scan_status")
    assert "with self._io_lock:" in tsrc[i:i + 4000]
    # 旧 64 条 + 新 56 条；design-discovery/scan2 计数未动
    dm = (root / "docs" / "design-monitor.md").read_text()
    df = (root / "docs" / "design-monitor-fast.md").read_text()
    assert len(re.findall(r"^- \[ \] \*\*U-", dm, re.M)) == 64
    assert len(re.findall(r"^- \[ \] \*\*U-", df, re.M)) == 56
    assert "monitor_duration" not in dm  # 旧设计文本未改
    d1 = (root / "docs" / "design-discovery.md").read_text()
    d2 = (root / "docs" / "design-scan2.md").read_text()
    assert len(re.findall(r"^- \[ \] \*\*S-", d1, re.M)) == 59
    assert len(re.findall(r"^- \[ \] \*\*T-", d2, re.M)) == 54
