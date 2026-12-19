"""按需扫描网关已接入设备：KNX 模块（loadModules）+ Zigbee 子设备（subdev_query）。

只读：不写 core.state，不动轮询时间戳，不修改 config.yaml。
结果只保存在进程内存；任务在 daemon 线程里执行；同一时刻只跑一个扫描。
"""
from __future__ import annotations

import copy
import inspect
import json
import math
import threading
import time

from .gateway import parse_load_modules_data

SCAN_BUDGET_S = 50.0


def json_safe(v):
    """把 tinytuya dps 的值清理成 JSON 安全的类型。"""
    if v is None or isinstance(v, (str, bool, int)):
        return v
    if isinstance(v, float):
        return v if math.isfinite(v) else str(v)
    if isinstance(v, (bytes, bytearray, memoryview)):
        try:
            return bytes(v).hex()
        except Exception:  # noqa: BLE001
            return str(v)
    if isinstance(v, dict):
        return {str(k): json_safe(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, set)):
        return [json_safe(x) for x in v]
    return str(v)


def _norm_nodes(raw):
    """把 online_nodes()/online_nodes_detailed() 的返回统一成 [{cid,name}]。"""
    if isinstance(raw, dict):
        # 也许有人直接返回了 data 对象
        raw = raw.get("online") or raw.get("nodes") or raw.get("cids") or []
    out = []
    seen = set()
    if not isinstance(raw, (list, tuple)):
        return out
    for n in raw:
        if isinstance(n, str):
            cid, name = n.strip(), None
        elif isinstance(n, dict):
            cid = ""
            for k in ("cid", "id", "nodeId", "node_id", "devId", "dev_id"):
                if n.get(k) not in (None, ""):
                    cid = str(n[k]).strip()
                    break
            name = n.get("name") if isinstance(n.get("name"), str) else None
        else:
            continue
        if cid and cid not in seen:
            seen.add(cid)
            out.append({"cid": cid, "name": name})
    return out


class ScanManager:
    def __init__(self, gw, tuya, core, budget_s: float = SCAN_BUDGET_S):
        self.gw = gw
        self.tuya = tuya
        self.core = core
        self.budget_s = float(budget_s)
        self._lock = threading.Lock()
        self._state = self._idle_state()
        self._thread = None

    @staticmethod
    def _idle_state() -> dict:
        return {
            "status": "idle", "started_at": 0, "finished_at": 0, "duration_ms": 0,
            "sources": {
                "knx": {"ok": None, "count": 0, "error": None},
                "zigbee": {"ok": None, "count": 0, "error": None},
            },
            "devices": [], "errors": [],
        }

    def snapshot(self) -> dict:
        with self._lock:
            return copy.deepcopy(self._state)

    def start(self):
        """启动一次扫描；返回 (snapshot, started_bool)。正在跑时返回当前快照。"""
        with self._lock:
            if self._state.get("status") == "running":
                return copy.deepcopy(self._state), False
            self._state = {
                "status": "running",
                "started_at": time.time(), "finished_at": 0, "duration_ms": 0,
                "sources": {
                    "knx": {"ok": None, "count": 0, "error": None},
                    "zigbee": {"ok": None, "count": 0, "error": None},
                },
                "devices": [], "errors": [],
            }
            t = threading.Thread(target=self._run, name="zsh-scan", daemon=True)
            self._thread = t
            t.start()
            return copy.deepcopy(self._state), True

    # ---------- 运行 ----------
    def _bridge_maps(self):
        cid_map: dict[str, list] = {}
        mod_map: dict[str, list] = {}
        try:
            devices = list(self.core.devices.values())
        except Exception:  # noqa: BLE001
            devices = []
        for d in devices:
            try:
                if d.get("transport") == "knx":
                    mod = str(d.get("module") or "").strip()
                    if mod:
                        mod_map.setdefault(mod, []).append(str(d.get("aid")))
                elif d.get("transport") == "tuya":
                    cid = str(d.get("cid") or "").strip()
                    if cid:
                        cid_map.setdefault(cid, []).append(str(d.get("aid")))
            except Exception:  # noqa: BLE001
                continue
        return cid_map, mod_map

    def _knx_source(self):
        """返回 (ok, modules, error)。modules 已规范成 {module,name,online}。"""
        gw = self.gw
        try:
            detailed = getattr(gw, "load_modules_detailed", None)
            if callable(detailed):
                res = detailed()
                if isinstance(res, tuple) and len(res) == 3:
                    ok, rows, err = res
                else:  # 防御：不按约定返回就回退到 load_modules
                    rows = gw.load_modules()
                    err = getattr(gw, "last_modules_error", None)
                    ok = err is None
            else:
                rows = gw.load_modules()
                err = getattr(gw, "last_modules_error", None)
                if rows is None:
                    ok = False
                    err = err or "loadModules 请求失败"
                    rows = []
                else:
                    ok = err is None
        except Exception as e:  # noqa: BLE001
            return False, [], f"loadModules 异常：{e}"

        if not isinstance(rows, list):
            return False, [], "loadModules 返回格式无法识别"
        normalized, perr = parse_load_modules_data(rows)
        if perr:
            return False, [], perr
        if not ok:
            return False, [], err or "loadModules 请求失败"
        return True, normalized, None

    def _zigbee_source(self, deadline_mono):
        """返回 (ok, nodes, dps, errors, error)。"""
        t = self.tuya
        if t is None:
            return False, [], {}, {}, "未配置 GW_LOCAL_KEY，无法扫描 Zigbee 子设备"
        try:
            detailed = getattr(t, "online_nodes_detailed", None)
            if callable(detailed):
                res = detailed()
                if isinstance(res, tuple) and len(res) == 3:
                    ok, raw_nodes, err = res
                else:
                    raw_nodes = t.online_nodes()
                    err = getattr(t, "last_online_error", None)
                    ok = err is None
            else:
                raw_nodes = t.online_nodes()
                err = getattr(t, "last_online_error", None)
                if raw_nodes is None:
                    ok, err = False, err or "subdev_query 无响应"
                    raw_nodes = []
                else:
                    ok = err is None
        except Exception as e:  # noqa: BLE001
            return False, [], {}, {}, f"subdev_query 异常：{e}"

        if not ok:
            return False, [], {}, {}, err or "subdev_query 失败"
        nodes = _norm_nodes(raw_nodes)
        if not nodes:
            return True, [], {}, {}, None

        cids = [n["cid"] for n in nodes]
        dps_by: dict = {}
        errs: dict = {}
        if hasattr(t, "scan_status") and callable(getattr(t, "scan_status")):
            try:
                sig = inspect.signature(t.scan_status)
                supports_deadline = ("deadline" in sig.parameters or
                                     any(p.kind == inspect.Parameter.VAR_KEYWORD
                                         for p in sig.parameters.values()))
            except (TypeError, ValueError):
                supports_deadline = False
            try:
                if supports_deadline:
                    res = t.scan_status(cids, deadline=deadline_mono)
                else:
                    res = t.scan_status(cids)
                if isinstance(res, tuple) and len(res) == 2:
                    dps_by, errs = res
                elif isinstance(res, dict):
                    dps_by = res
            except Exception as e:  # noqa: BLE001
                errs = {cid: f"dps 读取失败" for cid in cids}
        elif hasattr(t, "status_many") and callable(getattr(t, "status_many")):
            try:
                dps_by = t.status_many(cids) or {}
            except Exception:  # noqa: BLE001
                dps_by = {}
        else:
            for i, cid in enumerate(cids):
                if time.monotonic() >= deadline_mono:
                    for rest in cids[i:]:
                        errs.setdefault(rest, "扫描超时")
                    break
                try:
                    dps = t.status(cid)
                    if isinstance(dps, dict):
                        dps_by[cid] = dps
                    else:
                        errs[cid] = "dps 读取失败"
                except Exception:  # noqa: BLE001
                    errs[cid] = "dps 读取失败"

        for cid in cids:
            if cid not in dps_by and cid not in errs:
                errs[cid] = "dps 读取失败"
        return True, nodes, dps_by, errs, None

    def _run(self):
        started_at = self._state.get("started_at") or time.time()
        deadline = time.monotonic() + self.budget_s
        errors: list = []
        devices: list = []
        sources = {
            "knx": {"ok": None, "count": 0, "error": None},
            "zigbee": {"ok": None, "count": 0, "error": None},
        }
        try:
            cid_map, mod_map = self._bridge_maps()

            # --- KNX ---
            k_ok, mods, k_err = self._knx_source()
            sources["knx"] = {"ok": bool(k_ok), "count": len(mods) if k_ok else 0,
                              "error": k_err if not k_ok else None}
            if not k_ok:
                errors.append(f"KNX: {k_err}")
            else:
                for m in mods:
                    mid = str(m.get("module") or m.get("id") or "").strip()
                    if not mid:
                        continue
                    aids = mod_map.get(mid, [])
                    nm = m.get("name")
                    if not nm and aids:
                        cfgdev = getattr(self.core, "devices", {}).get(aids[0], {})
                        nm = cfgdev.get("name")
                    devices.append({
                        "kind": "knx", "id": mid, "cid": None, "module": mid,
                        "name": nm, "online": m.get("online"),
                        "bridged": bool(aids), "aids": list(aids),
                        "dps": None, "error": None,
                    })

            # --- Zigbee ---
            z_ok, nodes, dps_by, errs, z_err = self._zigbee_source(deadline)
            sources["zigbee"] = {"ok": bool(z_ok), "count": len(nodes) if z_ok else 0,
                                 "error": z_err if not z_ok else None}
            if not z_ok:
                errors.append(f"Zigbee: {z_err}")
            else:
                bad = 0
                for n in nodes:
                    cid = n["cid"]
                    aids = cid_map.get(cid, [])
                    nm = n.get("name")
                    if not nm and aids:
                        cfgdev = getattr(self.core, "devices", {}).get(aids[0], {})
                        nm = cfgdev.get("name")
                    if cid in dps_by:
                        dps = json_safe(dps_by[cid])
                        derr = None
                    else:
                        dps = None
                        derr = errs.get(cid, "dps 读取失败")
                        bad += 1
                    devices.append({
                        "kind": "zigbee", "id": cid, "cid": cid, "module": None,
                        "name": nm, "online": True, "bridged": bool(aids),
                        "aids": list(aids), "dps": dps, "error": derr,
                    })
                if bad:
                    errors.append(f"Zigbee: {bad} 个子设备 dps 读取失败")

            # 未桥接排前；同组 zigbee 在前，id 稳定排序
            devices.sort(key=lambda x: (1 if x.get("bridged") else 0,
                                        0 if x.get("kind") == "zigbee" else 1,
                                        str(x.get("id"))))

            any_ok = bool(sources["knx"]["ok"] or sources["zigbee"]["ok"])
            any_src_fail = not (sources["knx"]["ok"] and sources["zigbee"]["ok"])
            any_item_err = any(d.get("error") for d in devices)
            if not any_ok:
                status = "error"
            elif any_src_fail or any_item_err:
                status = "partial"
            else:
                status = "done"

            finished = time.time()
            state = {
                "status": status, "started_at": started_at, "finished_at": finished,
                "duration_ms": int(round((finished - started_at) * 1000)),
                "sources": sources, "devices": devices, "errors": errors,
            }
        except Exception as e:  # noqa: BLE001
            finished = time.time()
            state = {
                "status": "error", "started_at": started_at, "finished_at": finished,
                "duration_ms": int(round((finished - started_at) * 1000)),
                "sources": sources, "devices": devices,
                "errors": errors + [f"扫描异常：{e}"],
            }
        with self._lock:
            self._state = state

    def wait(self, timeout: float | None = None) -> dict:
        """测试/自测用：等待后台线程结束（不用于 Web 请求）。"""
        t = self._thread
        if t is not None:
            t.join(timeout)
        return self.snapshot()
