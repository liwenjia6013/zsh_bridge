"""Read-only realtime monitor: press a wall switch, see which channel reacted.

Spec: docs/design-monitor.md + docs/design-monitor-fast.md (56 U-xx checks).

A configurable window (``MONITOR_WINDOW_OPTIONS`` = 10/20/30/60 s, default
20 s): from a frozen channel list (known light dp24-27 + curtain dp1 from the
current options.devices) it polls ``tuya.scan_status`` once per 1 s tick,
keeps a per-channel baseline (first valid value) and records every transition.
After any change, a 3 s rolling quiet period decides the early stop
(``MONITOR_QUIET_S``); without changes the whole selected window runs.
It never writes options, devices, coordinator state or calls any write RPC.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime
import functools
import logging
import time

from homeassistant.core import HomeAssistant

from . import discovery
from .coordinator import truthy

_LOGGER = logging.getLogger(__name__)

MONITOR_WINDOW_OPTIONS = (10, 20, 30, 60)
MONITOR_DEFAULT_WINDOW_S = 20.0
MONITOR_QUIET_S = 3.0
MONITOR_INTERVAL_S = 1.0
MONITOR_MAX_CHANNELS = 20
MONITOR_MAX_EVENTS = 6

LIGHT_DPS = frozenset({"24", "25", "26", "27"})
CURTAIN_DP = "1"


# ---------------------------------------------------------------------------
# Channels from options.devices
# ---------------------------------------------------------------------------
@dataclass
class MonitorChannel:
    """One known Zigbee channel (light dp24-27 / curtain dp1)."""

    kind: str
    cid: str
    dp: str
    type_label: str | None = None
    device_name: str = ""
    aid: str = ""

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.kind, self.cid, self.dp)


@dataclass
class ChangeEvent:
    """One transition of a channel (normalised before/after)."""

    t_s: float
    before: str
    after: str


@dataclass
class ChangedChannel:
    """A channel that changed at least once during the window."""

    channel: MonitorChannel
    events: list[ChangeEvent] = field(default_factory=list)

    @property
    def kind(self) -> str:
        return self.channel.kind

    @property
    def cid(self) -> str:
        return self.channel.cid

    @property
    def dp(self) -> str:
        return self.channel.dp

    @property
    def type_label(self) -> str | None:
        return self.channel.type_label

    @property
    def device_name(self) -> str:
        return self.channel.device_name

    @property
    def aid(self) -> str:
        return self.channel.aid

    @property
    def count(self) -> int:
        return len(self.events)

    @property
    def first_s(self) -> float:
        return self.events[0].t_s if self.events else 0.0

    @property
    def last_s(self) -> float:
        return self.events[-1].t_s if self.events else 0.0


@dataclass
class MonitorOutcome:
    """Everything a finished monitor window produced (read-only snapshot)."""

    started_wall_dt: datetime | None = None
    ended_wall_dt: datetime | None = None
    duration_s: float = 0.0
    channels: list[MonitorChannel] = field(default_factory=list)
    rounds_total: int = 0
    rounds_ok: int = 0
    rounds_partial: int = 0
    rounds_failed: int = 0
    events: list[ChangeEvent] = field(default_factory=list)
    changed: list[ChangedChannel] = field(default_factory=list)
    unread_channels: list[MonitorChannel] = field(default_factory=list)
    baseline_missing: list[MonitorChannel] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)
    all_failed: bool = False
    last_error: str | None = None
    load_ok: bool = True
    started_at: float = 0.0
    deadline: float = 0.0
    # docs/design-monitor-fast.md: selected window + early-stop bookkeeping
    window_s: float = MONITOR_DEFAULT_WINDOW_S
    stop_reason: str = "duration"
    quiet_s: float = MONITOR_QUIET_S

    @property
    def early_stopped(self) -> bool:
        return self.stop_reason == "changed"


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------
def channels_from_devices(devices) -> list[MonitorChannel]:
    """Derive the known 38 channels from the current options.devices."""
    out: list[MonitorChannel] = []
    seen: set[tuple[str, str, str]] = set()
    for dev in devices or []:
        if not isinstance(dev, dict):
            continue
        cid = str(dev.get("cid") or "").strip()
        if not cid:
            continue
        kind = dev.get("type")
        if kind not in ("light", "curtain"):
            continue
        dp = str(dev.get("state_dp") or dev.get("dp") or "").strip()
        if kind == "light" and dp not in LIGHT_DPS:
            continue
        if kind == "curtain" and dp != CURTAIN_DP:
            continue
        key = (kind, cid, dp)
        if key in seen:
            continue
        seen.add(key)
        out.append(
            MonitorChannel(
                kind=kind,
                cid=cid,
                dp=dp,
                device_name=str(dev.get("name") or ""),
                aid=str(dev.get("aid") or ""),
            )
        )
    out.sort(key=lambda c: (0 if c.kind == "light" else 1, c.cid, int(c.dp)))
    return out


def normalize_value(kind: str, raw) -> str:
    """Normalise a light/curtain value for comparison and display."""
    if kind == "light":
        return "开" if truthy(raw) else "关"
    if kind == "curtain":
        return str(raw).strip().lower()
    return str(raw)


def channel_label(ch: MonitorChannel) -> str:
    """Label used in issue lines: type prefix when known, else device name."""
    if ch.type_label:
        if ch.kind == "curtain":
            return f"{ch.type_label} {ch.cid}"
        return f"{ch.type_label} {ch.cid} · dp{ch.dp}"
    if ch.device_name:
        return ch.device_name
    return f"{ch.cid} · dp{ch.dp}"


def _group_title(channels: list[ChangedChannel]) -> str:
    ch = channels[0]
    if ch.type_label:
        return f"{ch.type_label} {ch.cid} · {ch.kind}"
    if ch.device_name:
        return f"{ch.device_name}（{ch.cid}） · {ch.kind}"
    return f"{ch.cid} · {ch.kind}"


def _apply_type_labels(channels: list[MonitorChannel], modules) -> None:
    """Fill type_label from loadModules zigbee modules (no room guessing)."""
    labels: dict[str, tuple[str | None, str | None]] = {}
    for mod in modules or []:
        if not isinstance(mod, dict):
            continue
        if not discovery.is_zigbee_module(mod):
            continue
        cid = discovery.cid_from_name(mod.get("name"))
        if not cid or cid in labels:
            continue
        kind = discovery.classify_type(mod.get("type"))
        label = discovery.type_short_label(mod.get("type")) if kind else None
        labels[cid] = (kind, label)
    for ch in channels:
        hit = labels.get(ch.cid)
        if hit and hit[0] == ch.kind and hit[1]:
            ch.type_label = hit[1]


def _round_error(errors) -> str:
    if isinstance(errors, dict):
        texts = [str(v) for v in errors.values() if v]
        if texts:
            return "；".join(sorted(set(texts)))
    return ""


def fatal_error(outcome: MonitorOutcome) -> str:
    """``monitor_error`` text; empty string when the outcome is usable."""
    if outcome.rounds_ok == 0:
        return "基线读取失败：本次监测内没有任何一次成功的 status 读取（{}）。".format(
            outcome.last_error or "无有效读数"
        )
    if outcome.rounds_ok == 1 and outcome.rounds_failed > 0:
        return "只拿到基线，之后没有一次成功的轮询（{}）。".format(
            outcome.last_error or "无有效读数"
        )
    return ""


# ---------------------------------------------------------------------------
# The selected window (early stop after a 3 s rolling quiet period)
# ---------------------------------------------------------------------------
async def _call_scan_status(hass: HomeAssistant, tuya, cids, deadline):
    return await hass.async_add_executor_job(
        functools.partial(tuya.scan_status, cids, deadline=deadline)
    )


async def async_monitor(
    hass: HomeAssistant,
    tuya,
    gateway,
    devices,
    *,
    window_s: float = MONITOR_DEFAULT_WINDOW_S,
    tuya_lock=None,
    knx_lock=None,
) -> MonitorOutcome:
    """Run one read-only monitor window of ``window_s`` seconds.

    Any channel change arms a rolling 3 s quiet deadline; if the quiet period
    completes before the selected window, the monitor stops early
    (``stop_reason == "changed"``).  Without changes it runs the full window
    (``stop_reason == "duration"``).

    ``tuya_lock`` (the TuyaCoordinator ``_io_lock``) is held for the whole
    actual window.  ``knx_lock`` is the runtime KNX lock used only for the
    single (optional) loadModules label read.
    """
    window = float(window_s)
    if tuya_lock is not None:
        async with tuya_lock:
            return await _async_monitor_window(
                hass, tuya, gateway, devices, knx_lock, window
            )
    return await _async_monitor_window(
        hass, tuya, gateway, devices, knx_lock, window
    )


async def _async_monitor_window(
    hass: HomeAssistant, tuya, gateway, devices, knx_lock, window_s=MONITOR_DEFAULT_WINDOW_S
) -> MonitorOutcome:
    window = float(window_s)
    started_wall_dt = datetime.now()
    t0 = time.monotonic()
    deadline = t0 + window

    channels = channels_from_devices(devices)
    outcome = MonitorOutcome(
        started_wall_dt=started_wall_dt,
        channels=channels,
        started_at=t0,
        deadline=deadline,
        window_s=window,
        quiet_s=MONITOR_QUIET_S,
    )
    if not channels:
        outcome.ended_wall_dt = datetime.now()
        outcome.duration_s = time.monotonic() - t0
        return outcome

    issues: list[str] = []
    load_ok = True

    # ---- optional labels: loadModules once, no retry, never blocks ----
    if gateway is not None:
        try:
            if knx_lock is not None:
                async with knx_lock:
                    res = await hass.async_add_executor_job(
                        gateway.load_modules_detailed
                    )
            else:
                res = await hass.async_add_executor_job(
                    gateway.load_modules_detailed
                )
            ok, mods, err = discovery._normalize_load_modules(res)
            if ok:
                _apply_type_labels(channels, mods)
            else:
                load_ok = False
                issues.append(
                    "⚠ loadModules 读取失败：{}。类型名不可用，用当前设备名代替。".format(
                        err or discovery.LOAD_DEFAULT_ERROR
                    )
                )
        except Exception as exc:  # noqa: BLE001
            load_ok = False
            issues.append(
                "⚠ loadModules 读取失败：{}。类型名不可用，用当前设备名代替。".format(
                    str(exc) or discovery.LOAD_DEFAULT_ERROR
                )
            )
    outcome.load_ok = load_ok

    cids = sorted({ch.cid for ch in channels})
    last: dict[tuple[str, str, str], str] = {}
    baseline_round: dict[tuple[str, str, str], int] = {}
    events_by_key: dict[tuple[str, str, str], list[ChangeEvent]] = {}
    missing_cids: set[str] = set()
    last_error: str | None = None
    rounds_total = 0
    rounds_ok = 0
    rounds_partial = 0
    rounds_failed = 0

    next_tick = t0 + MONITOR_INTERVAL_S
    quiet_until: float | None = None

    while time.monotonic() < deadline:
        rounds_total += 1
        try:
            raw = await _call_scan_status(hass, tuya, cids, deadline)
            dps, errors = discovery._normalize_scan_result(raw)
        except Exception as exc:  # noqa: BLE001
            _LOGGER.warning("monitor scan_status failed: %s", exc)
            dps, errors = {}, {"": str(exc) or "dps 读取失败"}
            last_error = str(exc) or "dps 读取失败"

        now = time.monotonic()
        t_s = round(min(window, max(0.0, now - t0)), 1)

        round_valid: dict[tuple[str, str, str], str] = {}
        for ch in channels:
            cid_dps = dps.get(ch.cid)
            if not isinstance(cid_dps, dict):
                continue
            strdps = {str(k): v for k, v in cid_dps.items()}
            if ch.dp not in strdps:
                continue
            raw_value = strdps[ch.dp]
            if raw_value is None:
                continue
            round_valid[ch.key] = normalize_value(ch.kind, raw_value)

        valid_count = len(round_valid)
        if valid_count == 0:
            rounds_failed += 1
        else:
            rounds_ok += 1
            if valid_count < len(channels):
                rounds_partial += 1
                for ch in channels:
                    if ch.key not in round_valid:
                        missing_cids.add(ch.cid)

        err_text = _round_error(errors)
        if err_text:
            last_error = err_text
        elif valid_count == 0 and not last_error:
            last_error = "无有效读数"

        changed_this_round = False
        for ch in channels:
            new = round_valid.get(ch.key)
            if new is None:
                continue  # missing / None: skip, reuse previous valid value
            if ch.key not in last:
                last[ch.key] = new
                baseline_round[ch.key] = rounds_total
                continue
            if new != last[ch.key]:
                events_by_key.setdefault(ch.key, []).append(
                    ChangeEvent(t_s=t_s, before=last[ch.key], after=new)
                )
                last[ch.key] = new
                changed_this_round = True

        if changed_this_round:
            # rolling quiet period: every new change (same or another channel)
            # resets the 3 s deadline (one reset per round, not per channel).
            quiet_until = time.monotonic() + MONITOR_QUIET_S

        now = time.monotonic()
        end_at = deadline if quiet_until is None else min(deadline, quiet_until)
        if now >= end_at:
            break
        if next_tick <= now:
            # missed tick(s): skip them, next tick is now + 1s (no catch-up)
            next_tick = now + MONITOR_INTERVAL_S
        if next_tick >= end_at:
            # quiet deadline / window reached before the next tick: wait it
            # out and stop — never fire an extra scan_status round.
            await asyncio.sleep(max(0.0, end_at - now))
            break
        sleep_for = max(0.0, next_tick - time.monotonic())
        await asyncio.sleep(sleep_for)
        next_tick += MONITOR_INTERVAL_S

    outcome.ended_wall_dt = datetime.now()
    outcome.duration_s = time.monotonic() - t0
    outcome.stop_reason = (
        "changed"
        if quiet_until is not None and quiet_until < deadline
        else "duration"
    )
    outcome.rounds_total = rounds_total
    outcome.rounds_ok = rounds_ok
    outcome.rounds_partial = rounds_partial
    outcome.rounds_failed = rounds_failed
    outcome.last_error = last_error
    outcome.all_failed = rounds_ok == 0

    outcome.unread_channels = [ch for ch in channels if ch.key not in last]
    outcome.baseline_missing = [
        ch
        for ch in channels
        if baseline_round.get(ch.key, 0) > 1
    ]

    changed_all: list[ChangedChannel] = []
    for ch in channels:
        evs = events_by_key.get(ch.key) or []
        if evs:
            changed_all.append(ChangedChannel(channel=ch, events=evs))
    # Display order: group by cid; group order = earliest change time then cid;
    # channels inside a group sorted by numeric dp.
    group_first: dict[str, float] = {}
    for ch in changed_all:
        cur = group_first.get(ch.cid)
        if cur is None or ch.first_s < cur:
            group_first[ch.cid] = ch.first_s
    changed_all.sort(
        key=lambda c: (group_first.get(c.cid, 0.0), c.cid, int(c.dp))
    )
    outcome.changed = changed_all

    all_events = [e for ch in changed_all for e in ch.events]
    all_events.sort(key=lambda e: e.t_s)
    outcome.events = all_events

    # ---- issues ----
    if rounds_partial:
        issues.append(
            "⚠ 部分轮询失败：{} 轮只读到部分通道（{} 缺）；"
            "缺失轮次已跳过，不当成「关」。".format(
                rounds_partial, "、".join(sorted(missing_cids))
            )
        )
    if rounds_failed and rounds_ok >= 2:
        # 有 ≥2 次有效轮又出现整轮失败（无任何有效读数）→ 仍是正常结果，
        # 但必须用 issue 说明这些被跳过的失败轮（U-46 / §6.4）。
        issues.append(
            "⚠ 部分轮询失败：{} / {} 轮没有读到任何有效通道；"
            "这些轮次已跳过，不当成「关」。".format(
                rounds_failed, rounds_total
            )
        )
    if outcome.unread_channels:
        issues.append(
            "⚠ 这些通道本次监测内没读到（没有参与比较）：{}。".format(
                "、".join(channel_label(ch) for ch in outcome.unread_channels)
            )
        )
    if outcome.baseline_missing:
        issues.append(
            "⚠ 基线缺 {} 个通道，改用它第一次读到的值作基线：{}。".format(
                len(outcome.baseline_missing),
                "、".join(channel_label(ch) for ch in outcome.baseline_missing),
            )
        )
    outcome.issues = issues
    return outcome


# ---------------------------------------------------------------------------
# Result text
# ---------------------------------------------------------------------------
def _hhmmss(dt) -> str:
    try:
        return dt.strftime("%H:%M:%S")
    except Exception:  # noqa: BLE001
        return "--:--:--"


def _channel_row(ch: ChangedChannel) -> str:
    shown = ch.events[:MONITOR_MAX_EVENTS]
    seq = "；".join(
        f"{e.before}→{e.after} @T+{int(round(e.t_s))}s" for e in shown
    )
    if ch.count > MONITOR_MAX_EVENTS:
        seq += f"；…另有 {ch.count - MONITOR_MAX_EVENTS} 次未列出。"
    return (
        f"- dp{ch.dp}　{seq}　｜{ch.count} 次｜"
        f"首次 T+{int(round(ch.first_s))}s｜"
        f"设备：{ch.device_name}（{ch.aid}）"
    )


def _window_text(window_s) -> str:
    try:
        value = float(window_s)
    except (TypeError, ValueError):
        return str(window_s)
    if value.is_integer():
        return str(int(value))
    return f"{value:g}"


def render_result(outcome: MonitorOutcome) -> str:
    """The {result} placeholder: grouped changes + stats + issues."""
    total_channels = len(outcome.channels)
    stop_text = (
        "提前结束（变化后 3 秒无新变化）"
        if outcome.stop_reason == "changed"
        else "到时结束"
    )
    lines: list[str] = [
        "实时监测结果 · 计划 {} 秒 · 实际 {:.1f} 秒 · {} · {} 通道 · "
        "有效轮询 {} / {} 轮".format(
            _window_text(outcome.window_s),
            outcome.duration_s,
            stop_text,
            total_channels,
            outcome.rounds_ok,
            outcome.rounds_total,
        ),
        "开始 {} · 结束 {}".format(
            _hhmmss(outcome.started_wall_dt), _hhmmss(outcome.ended_wall_dt)
        ),
        "",
    ]

    changed = list(outcome.changed)
    if not changed:
        lines += ["没有检测到变化。", ""]
        hidden_channels = 0
        hidden_events = 0
    else:
        groups: dict[str, list[ChangedChannel]] = {}
        for ch in changed:
            groups.setdefault(ch.cid, []).append(ch)
        order = sorted(
            groups,
            key=lambda cid: (
                min(c.first_s for c in groups[cid]),
                cid,
            ),
        )
        flat: list[ChangedChannel] = []
        for cid in order:
            flat.extend(sorted(groups[cid], key=lambda c: (int(c.dp), c.kind)))

        shown = flat[:MONITOR_MAX_CHANNELS]
        hidden_channels = len(flat) - len(shown)

        lines.append(
            "{} 个通道有反应（共 {} 次变化）：".format(
                len(changed), len(outcome.events)
            )
        )
        lines.append("")

        shown_groups: dict[str, list[ChangedChannel]] = {}
        for ch in shown:
            shown_groups.setdefault(ch.cid, []).append(ch)
        for cid in order:
            if cid not in shown_groups:
                continue
            chs = shown_groups[cid]
            lines.append(_group_title(chs))
            for ch in chs:
                lines.append(_channel_row(ch))
            lines.append("")

        if hidden_channels:
            lines.append(
                "…另有 {} 个有变化的通道未列出（共 {} 个 / {} 次变化）。".format(
                    hidden_channels, len(changed), len(outcome.events)
                )
            )
            lines.append("")

        hidden_events = sum(
            max(0, ch.count - MONITOR_MAX_EVENTS) for ch in shown
        )

    issues = list(outcome.issues)
    if hidden_channels:
        issues.append(
            "⚠ 只显示前 {} 个有变化的通道；共 {} 个通道 / {} 次变化。".format(
                MONITOR_MAX_CHANNELS, len(changed), len(outcome.events)
            )
        )
    if hidden_events:
        issues.append(
            "⚠ 每通道只列前 {} 次；另有 {} 次变化未列出。".format(
                MONITOR_MAX_EVENTS, hidden_events
            )
        )
    if issues:
        lines.append("\n".join(issues))
        lines.append("")

    lines.append(
        "只比较这 {} 个已知 Zigbee 通道；"
        "没列出的通道在本次监测内没有检测到变化。".format(total_channels)
    )
    return "\n".join(lines)
