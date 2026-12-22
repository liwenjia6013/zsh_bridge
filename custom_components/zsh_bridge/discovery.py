"""Read-only gateway Zigbee scan helpers (loadModules ∪ subdev_query ∪ configured).

Spec: docs/design-discovery.md + docs/design-scan2.md.

* source cids = loadModules Zigbee ∪ subdev_query online ∪ configured devices cid
* ``loadModules`` zigbee names carry ``type`` (e.g. 四路复合开关 / 开合帘电机) and
  a trailing 16-hex cid; relay types → dp24–27 light channels, curtain motor
  types → one curtain candidate at dp=1; unknown types fall back to the old
  dp24–27 light rule.
* all blocking I/O runs through ``hass.async_add_executor_job``; loadModules
  shares the runtime KNX asyncio lock (``lock``) and never creates a session.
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
LOAD_ATTEMPTS = 3
LOAD_RETRY_DELAY = 1.5
SCAN_BUDGET = 60.0
SCAN_STATUS_RETRY = 1

DPS_FAILED = "dps 读取失败"
SCAN_TIMEOUT = "扫描超时"
BUDGET_ERROR = "扫描超时（60 秒预算用尽）"
SUBDEV_DEFAULT_ERROR = "subdev_query 无响应"
LOAD_DEFAULT_ERROR = "loadModules 请求失败"


@dataclass
class ScanOutcome:
    """Result snapshot of one scan (no I/O happens after this is built)."""

    started_at: float
    duration_s: float
    load_ok: bool
    load_attempts: int
    load_error: str | None
    load_zigbee: int
    load_zigbee_modules: list[dict]
    load_unparsed: list[str]
    subdev_ok: bool
    subdev_attempts: int
    subdev_error: str | None
    online_cids: list[str]
    configured_cids: list[str]
    cids: list[str]
    candidates: list[dict]
    addable: list[dict]
    added: list[dict]
    failed: dict[str, str]
    ignored: list[str]
    timed_out: bool
    curtain_no_dp1: list[str]

    @property
    def channels(self):
        """Backward-compatible alias of :attr:`candidates`."""
        return self.candidates


# ---------------------------------------------------------------------------
# loadModules parsing (zigbee only)
# ---------------------------------------------------------------------------
_CID_TAIL_RE = re.compile(r"([0-9a-fA-F]{16})\s*$")


def cid_from_name(name) -> str:
    """Gateway zigbee module name ends with the 16 hex cid."""
    m = _CID_TAIL_RE.search(str(name or "").strip())
    return m.group(1).lower() if m else ""


def is_zigbee_module(mod: dict) -> bool:
    """product_type ZIGBEE, else pType==1 + trailing cid fallback."""
    pt = str(mod.get("product_type") or "").strip().upper()
    if pt == "ZIGBEE":
        return True
    if pt:
        return False
    return str(mod.get("p_type") or "").strip() == "1" and bool(
        cid_from_name(mod.get("name"))
    )


def type_short_label(type_raw) -> str:
    """``ZA8_四路复合开关`` → ``四路复合开关``; ``开合帘电机`` stays."""
    s = str(type_raw or "").strip()
    if s.upper().startswith("ZA8_"):
        s = s.split("_", 1)[1]
    return s


def classify_type(type_raw) -> str | None:
    """Return candidate kind: ``light`` relay / ``curtain`` motor / None unknown."""
    s = str(type_raw or "")
    if "复合开关" in s:
        return "light"
    if "开合帘" in s or "帘" in s:
        return "curtain"
    return None


# ---------------------------------------------------------------------------
# candidate helpers
# ---------------------------------------------------------------------------
def candidate_label(candidate: dict) -> str:
    """Select option label == default device name."""
    cid = str(candidate.get("cid") or "")
    kind = candidate.get("kind") or "light"
    tl = candidate.get("type_label")
    if kind == "curtain":
        return f"{tl} {cid}" if tl else f"开合帘电机 {cid}"
    dp = str(candidate.get("dp") or "")
    if tl:
        return f"{tl} {cid} · dp{dp}"
    return f"{cid} · dp{dp}"


def is_added(devices: list[dict], cid: str, dp: str, kind: str = "light") -> bool:
    """light: same cid + dp/state_dp hit; curtain: same cid + a curtain device."""
    cid = str(cid)
    if kind == "curtain":
        return any(
            str(dev.get("cid") or "") == cid and dev.get("type") == "curtain"
            for dev in devices or []
        )
    dp = str(dp)
    for dev in devices or []:
        if str(dev.get("cid") or "") != cid:
            continue
        if str(dev.get("dp") or "") == dp or str(dev.get("state_dp") or "") == dp:
            return True
    return False


def _matching_device(devices: list[dict], cid: str, dp: str, kind: str):
    cid = str(cid)
    if kind == "curtain":
        for dev in devices or []:
            if str(dev.get("cid") or "") == cid and dev.get("type") == "curtain":
                return dev
        return None
    dp = str(dp)
    for dev in devices or []:
        if str(dev.get("cid") or "") != cid:
            continue
        if str(dev.get("dp") or "") == dp or str(dev.get("state_dp") or "") == dp:
            return dev
    return None


def _normalized_candidate(cand: dict) -> dict:
    kind = cand.get("kind") or "light"
    out = {
        "kind": kind,
        "cid": str(cand["cid"]),
        "dp": str(cand["dp"]),
        "type_label": cand.get("type_label"),
    }
    return out


def split_candidates(candidates: list[dict], devices: list[dict]):
    """Return (addable, added) candidate lists relative to the current devices."""
    addable: list[dict] = []
    added: list[dict] = []
    for cand in candidates:
        c = _normalized_candidate(cand)
        if is_added(devices, c["cid"], c["dp"], c["kind"]):
            dev = _matching_device(devices, c["cid"], c["dp"], c["kind"]) or {}
            added.append(
                {
                    **c,
                    "aid": str(dev.get("aid") or ""),
                    "name": str(dev.get("name") or ""),
                }
            )
        else:
            addable.append(c)
    return addable, added


# Backward-compatible alias (old light-only naming).
split_channels = split_candidates


def summarize(candidates: list[dict], devices: list[dict]) -> dict:
    """Kind-aware counts + addable/added lists for placeholders."""
    addable, added = split_candidates(candidates, devices)
    light_total = sum(1 for c in candidates if c.get("kind") == "light")
    curtain_total = sum(1 for c in candidates if c.get("kind") == "curtain")
    light_addable = sum(1 for c in addable if c.get("kind") == "light")
    curtain_addable = sum(1 for c in addable if c.get("kind") == "curtain")
    light_added = sum(1 for c in added if c.get("kind") == "light")
    curtain_added = sum(1 for c in added if c.get("kind") == "curtain")
    return {
        "addable": addable,
        "added": added,
        "light_total": light_total,
        "curtain_total": curtain_total,
        "light_addable": light_addable,
        "curtain_addable": curtain_addable,
        "light_added": light_added,
        "curtain_added": curtain_added,
    }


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
def _short_base(cid: str, dp: str, kind: str = "light") -> str:
    digest = hashlib.sha1(cid.encode("utf-8")).hexdigest()[:8]
    if kind == "curtain":
        return f"curtain_{digest}"
    return f"light_{digest}_{dp}"


def make_aid(cid: str, dp: str, used_lower: set[str], kind: str = "light") -> str:
    """Generate ``light_{cid}_{dp}`` / ``curtain_{cid}`` (case-insensitive conflict check)."""
    clean = re.sub(r"[^A-Za-z0-9_-]", "", str(cid))
    if kind == "curtain":
        base = f"curtain_{clean}"
    else:
        base = f"light_{clean}_{dp}"
    if not AID_RE.match(base):
        base = _short_base(str(cid), str(dp), kind)
    if not AID_RE.match(base):
        base = f"light_{str(dp)}" if kind != "curtain" else "curtain"
    candidate = base
    n = 2
    while candidate.lower() in used_lower:
        nxt = f"{base}_{n}"
        if not AID_RE.match(nxt):
            base = _short_base(str(cid), str(dp), kind)
            nxt = f"{base}_{n}"
        candidate = nxt
        n += 1
    used_lower.add(candidate.lower())
    return candidate


def make_default_name(
    cid: str,
    dp: str,
    used_lower: set[str],
    type_label: str | None = None,
    kind: str = "light",
) -> str:
    """Default device name; old light callers (no type_label) keep 灯 … format."""
    if kind == "curtain":
        base = f"{type_label or '开合帘电机'} {cid}"
        if len(base) > 64:
            base = f"{type_label or '开合帘电机'} {cid[:8]}"
    elif type_label:
        base = f"{type_label} {cid} · dp{dp}"
        if len(base) > 64:
            base = f"{type_label} {cid[:8]} · dp{dp}"
    else:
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


async def _run_locked(hass, lock, func):
    """executor call; reuse the runtime KNX asyncio lock when provided."""
    if lock is None:
        return await hass.async_add_executor_job(func)
    async with lock:
        return await hass.async_add_executor_job(func)


def _normalize_load_modules(result):
    """Expect (ok, modules, err) from gateway.load_modules_detailed()."""
    if isinstance(result, tuple) and len(result) == 3:
        ok, mods, err = result
        if isinstance(mods, list):
            return bool(ok), mods, err
        return bool(ok), [], err
    return False, [], "loadModules 返回格式无法识别"


async def async_scan(hass, tuya, gateway, devices=None, *, lock=None) -> ScanOutcome:
    """Run one read-only scan; never writes coordinator state or options.

    ``async_scan(hass, tuya, devices)`` (old 3-arg call) is accepted as a
    compatibility path: it skips loadModules (load_zigbee=0).
    """
    if devices is None and isinstance(gateway, (list, tuple)):
        devices = list(gateway)
        gateway = None
    devices = list(devices or [])

    started = time.monotonic()
    deadline = started + SCAN_BUDGET

    # ---------------- loadModules (zigbee names, retry) ----------------
    load_ok = False
    load_attempts = 0
    load_error: str | None = None
    raw_mods: list = []

    if gateway is None:
        # compatibility / no-gateway path: cannot read loadModules.
        load_ok = True
        load_attempts = 0
    else:
        for attempt in range(1, LOAD_ATTEMPTS + 1):
            if time.monotonic() >= deadline:
                load_error = load_error or BUDGET_ERROR
                break
            load_attempts = attempt
            try:
                res = await _run_locked(
                    hass, lock, functools.partial(gateway.load_modules_detailed)
                )
                ok, mods, err = _normalize_load_modules(res)
            except Exception as exc:  # noqa: BLE001
                ok, mods, err = False, [], str(exc) or LOAD_DEFAULT_ERROR
            if ok:
                load_ok = True
                raw_mods = mods or []
                load_error = None
                break
            load_error = str(err) if err else LOAD_DEFAULT_ERROR
            if attempt < LOAD_ATTEMPTS and (
                time.monotonic() + LOAD_RETRY_DELAY < deadline
            ):
                await asyncio.sleep(LOAD_RETRY_DELAY)
            else:
                break

    # ---------------- parse zigbee module list ----------------
    load_unparsed: list[str] = []
    zigbee_modules: list[dict] = []
    seen_zigbee: set[str] = set()
    if load_ok:
        for mod in raw_mods:
            if not isinstance(mod, dict):
                continue
            if not is_zigbee_module(mod):
                continue
            cid = cid_from_name(mod.get("name"))
            if not cid:
                load_unparsed.append(str(mod.get("name") or ""))
                continue
            if cid in seen_zigbee:
                continue
            seen_zigbee.add(cid)
            raw_type = mod.get("type")
            kind = classify_type(raw_type)
            zigbee_modules.append(
                {
                    "cid": cid,
                    "type": raw_type,
                    "type_label": type_short_label(raw_type) if kind else None,
                    "kind": kind,
                }
            )

    # ---------------- subdev_query (online list, retry) ----------------
    online_cids: list[str] = []
    subdev_ok = False
    attempts = 0
    subdev_error: str | None = None

    for attempt in range(1, SUBDEV_ATTEMPTS + 1):
        if time.monotonic() >= deadline:
            subdev_error = subdev_error or BUDGET_ERROR
            break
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
        if attempt < SUBDEV_ATTEMPTS and (
            time.monotonic() + SUBDEV_RETRY_DELAY < deadline
        ):
            await asyncio.sleep(SUBDEV_RETRY_DELAY)
        else:
            break

    configured_cids = sorted(
        {
            str(d.get("cid") or "").strip()
            for d in (devices or [])
            if isinstance(d, dict) and str(d.get("cid") or "").strip()
        }
    )
    zigbee_by_cid = {z["cid"]: z for z in zigbee_modules}
    cids = sorted(set(online_cids) | set(configured_cids) | set(zigbee_by_cid))

    # ---------------- dps per cid ----------------
    dps: dict[str, dict] = {}
    errors: dict[str, str] = {}

    if cids and time.monotonic() >= deadline:
        # Budget exhausted before any cid read: do not open a new Tuya session.
        dps, errors = {}, {cid: SCAN_TIMEOUT for cid in cids}
    elif cids:
        try:
            raw = await hass.async_add_executor_job(
                functools.partial(tuya.scan_status, cids, deadline=deadline)
            )
            dps, errors = _normalize_scan_result(raw)
        except Exception as exc:  # noqa: BLE001
            _LOGGER.warning("scan_status failed: %s", exc)
            dps, errors = {}, {c: DPS_FAILED for c in cids}

        missing = [c for c in cids if c not in dps]
        now = time.monotonic()
        if (
            missing
            and SCAN_STATUS_RETRY > 0
            and now < deadline
            and (deadline - now) >= TUYA_TIMEOUT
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

    # ---------------- candidates (kind aware) ----------------
    candidates: list[dict] = []
    curtain_no_dp1: list[str] = []
    for cid in cids:
        dps_cid = dps.get(cid)
        if not isinstance(dps_cid, dict):
            continue
        z = zigbee_by_cid.get(cid)
        kind = z["kind"] if z else None
        if kind == "curtain":
            if "1" in {str(k) for k in dps_cid}:
                candidates.append(
                    {
                        "kind": "curtain",
                        "cid": cid,
                        "dp": "1",
                        "type_label": z["type_label"],
                    }
                )
            else:
                curtain_no_dp1.append(cid)
            continue
        type_label = z["type_label"] if z and kind == "light" else None
        for dp in dps_cid:
            sdp = str(dp)
            if sdp in RELAY_DPS:
                candidates.append(
                    {
                        "kind": "light",
                        "cid": cid,
                        "dp": sdp,
                        "type_label": type_label,
                    }
                )

    candidates.sort(
        key=lambda c: (
            0 if c["kind"] == "light" else 1,
            c["cid"],
            int(c["dp"]),
        )
    )

    candidate_cids = {c["cid"] for c in candidates}
    ignored = [cid for cid in cids if cid in dps and cid not in candidate_cids]
    addable, added = split_candidates(candidates, devices)
    timed_out = any(v == SCAN_TIMEOUT for v in failed.values())

    return ScanOutcome(
        started_at=started,
        duration_s=time.monotonic() - started,
        load_ok=load_ok,
        load_attempts=load_attempts,
        load_error=load_error,
        load_zigbee=len(zigbee_modules),
        load_zigbee_modules=zigbee_modules,
        load_unparsed=load_unparsed,
        subdev_ok=subdev_ok,
        subdev_attempts=attempts,
        subdev_error=subdev_error,
        online_cids=online_cids,
        configured_cids=configured_cids,
        cids=cids,
        candidates=candidates,
        addable=addable,
        added=added,
        failed=failed,
        ignored=ignored,
        timed_out=timed_out,
        curtain_no_dp1=curtain_no_dp1,
    )
