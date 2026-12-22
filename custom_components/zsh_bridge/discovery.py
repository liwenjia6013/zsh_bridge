"""Read-only gateway Zigbee sub-device scan helpers.

Spec: docs/design-discovery.md.  This module knows nothing about flows: it reads
``subdev_query`` (with retry) and per-cid ``status`` dps via the existing
``TuyaLocal`` instance, then turns dps keys 24/25/26/27 into relay channels.

All blocking I/O is executed through ``hass.async_add_executor_job`` by the
caller-provided coroutine helper below; no new connection / no lock is created.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
import functools
import hashlib
import logging
import re
import time

from .const import TUYA_TIMEOUT
from .validators import AID_RE

_LOGGER = logging.getLogger(__name__)

RELAY_DPS = frozenset({"24", "25", "26", "27"})
SUBDEV_ATTEMPTS = 3
SUBDEV_RETRY_DELAY = 1.5
SCAN_BUDGET = 60.0
SCAN_STATUS_RETRY = 1

DPS_FAILED = "dps 读取失败"
SCAN_TIMEOUT = "扫描超时"
SUBDEV_DEFAULT_ERROR = "subdev_query 无响应"


@dataclass
class ScanOutcome:
    """Result snapshot of one scan (no I/O happens after this is built)."""

    started_at: float
    duration_s: float
    subdev_ok: bool
    subdev_attempts: int
    subdev_error: str | None
    online_cids: list[str]
    configured_cids: list[str]
    cids: list[str]
    channels: list[dict]
    addable: list[dict]
    added: list[dict]
    failed: dict[str, str]
    ignored: list[str]
    timed_out: bool


# ---------------------------------------------------------------------------
# channel helpers
# ---------------------------------------------------------------------------
def is_added(devices: list[dict], cid: str, dp: str) -> bool:
    """Any device type occupies a channel when cid matches and dp/state_dp hits."""
    cid = str(cid)
    dp = str(dp)
    for dev in devices or []:
        if str(dev.get("cid") or "") != cid:
            continue
        if str(dev.get("dp") or "") == dp or str(dev.get("state_dp") or "") == dp:
            return True
    return False


def _matching_device(devices: list[dict], cid: str, dp: str) -> dict | None:
    cid = str(cid)
    dp = str(dp)
    for dev in devices or []:
        if str(dev.get("cid") or "") != cid:
            continue
        if str(dev.get("dp") or "") == dp or str(dev.get("state_dp") or "") == dp:
            return dev
    return None


def split_channels(channels: list[dict], devices: list[dict]) -> tuple[list[dict], list[dict]]:
    """Return (addable, added) channel lists relative to the current devices."""
    addable: list[dict] = []
    added: list[dict] = []
    for ch in channels:
        cid = str(ch["cid"])
        dp = str(ch["dp"])
        if is_added(devices, cid, dp):
            dev = _matching_device(devices, cid, dp) or {}
            added.append(
                {
                    "cid": cid,
                    "dp": dp,
                    "aid": str(dev.get("aid") or ""),
                    "name": str(dev.get("name") or ""),
                }
            )
        else:
            addable.append({"cid": cid, "dp": dp})
    return addable, added


def channel_value(channel: dict) -> str:
    """SelectSelector value: ``{cid}:{dp}``."""
    return f"{channel['cid']}:{channel['dp']}"


def parse_channel_value(value) -> tuple[str, str] | None:
    """Reverse :func:`channel_value`; ``None`` when the value is malformed."""
    if not isinstance(value, str) or ":" not in value:
        return None
    cid, _, dp = value.rpartition(":")
    cid = cid.strip()
    dp = dp.strip()
    if not cid or not dp or not dp.isdigit():
        return None
    return cid, dp


# ---------------------------------------------------------------------------
# automatic aid / name
# ---------------------------------------------------------------------------
def _short_base(cid: str, dp: str) -> str:
    digest = hashlib.sha1(cid.encode("utf-8")).hexdigest()[:8]
    return f"light_{digest}_{dp}"


def make_aid(cid: str, dp: str, used_lower: set[str]) -> str:
    """Generate a unique aid ``light_{cid}_{dp}`` (case-insensitive collision check)."""
    clean = re.sub(r"[^A-Za-z0-9_-]", "", str(cid))
    base = f"light_{clean}_{dp}"
    if not AID_RE.match(base):
        base = _short_base(str(cid), str(dp))
    if not AID_RE.match(base):
        base = f"light_{str(dp)}"
    candidate = base
    n = 2
    while candidate.lower() in used_lower:
        nxt = f"{base}_{n}"
        if not AID_RE.match(nxt):
            base = _short_base(str(cid), str(dp))
            nxt = f"{base}_{n}"
        candidate = nxt
        n += 1
    used_lower.add(candidate.lower())
    return candidate


def make_default_name(cid: str, dp: str, used_lower: set[str]) -> str:
    """``灯 {cid} · dp{dp}`` with `` (2)`` suffix on collisions (≤64 chars)."""
    base = f"灯 {cid} · dp{dp}"
    if len(base) > 64:
        base = f"灯 {cid[:8]} · dp{dp}"
    candidate = base
    n = 2
    while candidate.lower() in used_lower:
        candidate = f"{base} ({n})"
        n += 1
    if len(candidate) > 64:
        candidate = candidate[:64]
    used_lower.add(candidate.lower())
    return candidate


# ---------------------------------------------------------------------------
# the scan coroutine
# ---------------------------------------------------------------------------
def _normalize_scan_result(result):
    """Tolerate odd fakes: expect (dps_by_cid, errors_by_cid)."""
    if isinstance(result, tuple) and len(result) == 2:
        dps, errors = result
        return (
            dict(dps) if isinstance(dps, dict) else {},
            dict(errors) if isinstance(errors, dict) else {},
        )
    return {}, {}


async def async_scan(hass, tuya, devices: list[dict]) -> ScanOutcome:
    """Run one read-only scan; never writes coordinator state or options."""
    started = time.monotonic()
    deadline = started + SCAN_BUDGET

    online_cids: list[str] = []
    subdev_ok = False
    attempts = 0
    subdev_error: str | None = None

    for attempt in range(1, SUBDEV_ATTEMPTS + 1):
        attempts = attempt
        try:
            ok, nodes, err = await hass.async_add_executor_job(
                tuya.online_nodes_detailed
            )
        except Exception as exc:  # noqa: BLE001
            ok, nodes, err = False, [], str(exc) or SUBDEV_DEFAULT_ERROR
        if ok:
            subdev_ok = True
            online_cids = sorted(
                {
                    str(n.get("cid") or "").strip()
                    for n in (nodes or [])
                    if isinstance(n, dict) and str(n.get("cid") or "").strip()
                }
            )
            subdev_error = None
            break
        subdev_error = str(err) if err else SUBDEV_DEFAULT_ERROR
        if attempt < SUBDEV_ATTEMPTS:
            await asyncio.sleep(SUBDEV_RETRY_DELAY)

    configured_cids = sorted(
        {
            str(d.get("cid") or "").strip()
            for d in (devices or [])
            if isinstance(d, dict) and str(d.get("cid") or "").strip()
        }
    )
    cids = sorted(set(online_cids) | set(configured_cids))

    dps: dict[str, dict] = {}
    errors: dict[str, str] = {}

    if cids:
        try:
            raw = await hass.async_add_executor_job(
                functools.partial(tuya.scan_status, cids, deadline=deadline)
            )
            dps, errors = _normalize_scan_result(raw)
        except Exception as exc:  # noqa: BLE001
            _LOGGER.warning("scan_status failed: %s", exc)
            dps, errors = {}, {c: DPS_FAILED for c in cids}

        missing = [c for c in cids if c not in dps]
        if (
            missing
            and SCAN_STATUS_RETRY > 0
            and (deadline - time.monotonic()) >= TUYA_TIMEOUT
        ):
            try:
                raw2 = await hass.async_add_executor_job(
                    functools.partial(tuya.scan_status, missing, deadline=deadline)
                )
                dps2, errors2 = _normalize_scan_result(raw2)
                dps.update(dps2)
                for cid, err in errors2.items():
                    if cid not in dps:
                        errors[cid] = err
            except Exception as exc:  # noqa: BLE001
                _LOGGER.warning("scan_status retry failed: %s", exc)

    failed: dict[str, str] = {}
    for cid in cids:
        if cid not in dps:
            failed[cid] = str(errors.get(cid) or DPS_FAILED)

    channels: list[dict] = []
    for cid in cids:
        dps_cid = dps.get(cid)
        if not isinstance(dps_cid, dict):
            continue
        for dp in dps_cid:
            sdp = str(dp)
            if sdp in RELAY_DPS:
                channels.append({"cid": cid, "dp": sdp})
    channels.sort(key=lambda ch: (ch["cid"], int(ch["dp"])))

    channel_cids = {ch["cid"] for ch in channels}
    ignored = [cid for cid in cids if cid in dps and cid not in channel_cids]
    addable, added = split_channels(channels, devices or [])
    timed_out = any(v == SCAN_TIMEOUT for v in failed.values())

    return ScanOutcome(
        started_at=started,
        duration_s=time.monotonic() - started,
        subdev_ok=subdev_ok,
        subdev_attempts=attempts,
        subdev_error=subdev_error,
        online_cids=online_cids,
        configured_cids=configured_cids,
        cids=cids,
        channels=channels,
        addable=addable,
        added=added,
        failed=failed,
        ignored=ignored,
        timed_out=timed_out,
    )
