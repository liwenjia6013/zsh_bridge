"""涂鸦 Zigbee 网关本地协议（LAN v3.5，端口 6668）——灯/窗帘面板回路的本地读写。

依赖 tinytuya；连接目标 = 中枢网关（HC5），用网关 localKey 建立会话，
子设备用 cid（Zigbee 节点 id，形如 a4c138xxxxxxxx）寻址。
"""
from __future__ import annotations

import logging
import threading
import time

_LOGGER = logging.getLogger(__name__)

_ONLINE_LIST_KEYS = ("online", "onlineList", "online_list", "cids")
_CID_KEYS = ("cid", "nodeId", "node_id", "id", "devId", "dev_id")
_NAME_KEYS = ("name", "nodeName", "node_name")


def _parse_online_tokens(data):
    """从 subdev_query 的 data 里取在线 cid 列表；返回 (nodes, error)。"""
    if data is None:
        return [], "subdev_query 返回格式无法识别（没有 data）"
    if isinstance(data, str):
        import json
        try:
            data = json.loads(data)
        except Exception:
            return [], "subdev_query 返回格式无法识别（data 不是 JSON）"
    if isinstance(data, list):
        tokens = data
    elif isinstance(data, dict):
        tokens = None
        for k in _ONLINE_LIST_KEYS:
            if isinstance(data.get(k), list):
                tokens = data[k]
                break
        if tokens is None:
            return [], "subdev_query 返回格式无法识别（data.online 缺失）"
    else:
        return [], "subdev_query 返回格式无法识别（data 类型不支持）"

    nodes = []
    seen = set()
    for tok in tokens:
        cid = None
        name = None
        if isinstance(tok, str):
            cid = tok.strip()
        elif isinstance(tok, dict):
            for k in _CID_KEYS:
                if tok.get(k) not in (None, ""):
                    cid = str(tok[k]).strip()
                    break
            for k in _NAME_KEYS:
                if isinstance(tok.get(k), str) and tok[k].strip():
                    name = tok[k].strip()
                    break
        else:
            continue
        if cid and cid not in seen:
            seen.add(cid)
            nodes.append({"cid": cid, "name": name})
    if tokens and not nodes:
        return [], "subdev_query 返回格式无法识别（online 条目没有 cid）"
    return nodes, None


class TuyaLocal:
    def __init__(self, dev_id: str, host: str, local_key: str, version: float = 3.5,
                 timeout: float = 4.0):
        self.dev_id = dev_id
        self.host = host
        self.local_key = local_key
        self.version = version
        self.timeout = timeout
        # 扫描与轮询共用同一网关；串行化每次会话，避免并发 6668 连接（未实测的并发行为）。
        self._io_lock = threading.RLock()
        self.last_online_error = None

    def _make(self):
        import tinytuya
        gw = tinytuya.Device(self.dev_id, self.host, self.local_key, version=self.version)
        gw.set_socketTimeout(self.timeout)
        gw.set_socketRetryLimit(1)
        gw.set_socketRetryDelay(1)
        return gw

    def status(self, cid: str) -> dict | None:
        """读取子设备状态 dps（失败返回 None）。"""
        import tinytuya
        with self._io_lock:
            gw = None
            try:
                gw = self._make()
                ch = tinytuya.Device(cid, None, "", parent=gw, cid=cid)
                ch.set_socketTimeout(self.timeout)
                ch.set_socketRetryLimit(1)
                r = ch.status()
                if isinstance(r, dict) and "dps" in r:
                    return r["dps"]
                if isinstance(r, dict) and "Err" in r:
                    _LOGGER.warning("tuya status %s -> %s", cid, r.get("Err"))
                return None
            except Exception as e:  # noqa: BLE001
                _LOGGER.warning("tuya status %s error: %s", cid, e)
                return None
            finally:
                if gw is not None:
                    try:
                        gw.close()
                    except Exception:  # noqa: BLE001
                        pass

    def scan_status(self, cids: list[str], deadline: float | None = None):
        """一次会话里逐 cid 读 dps（供扫描用）。

        返回 (dps_by_cid, errors_by_cid)。deadline 是 time.monotonic() 截止时间；
        到点后不再发起新的 cid 读取，并把剩余项标成「扫描超时」。
        """
        import tinytuya
        out: dict[str, dict] = {}
        errs: dict[str, str] = {}
        with self._io_lock:
            gw = None
            try:
                gw = self._make()
            except Exception as e:  # noqa: BLE001
                _LOGGER.warning("tuya scan create gateway error: %s", e)
                for cid in cids:
                    errs[cid] = "dps 读取失败"
                return out, errs
            try:
                for idx, cid in enumerate(cids):
                    if deadline is not None and time.monotonic() >= deadline:
                        for rest in cids[idx:]:
                            errs.setdefault(rest, "扫描超时")
                        break
                    try:
                        ch = tinytuya.Device(cid, None, "", parent=gw, cid=cid)
                        ch.set_socketTimeout(self.timeout)
                        ch.set_socketRetryLimit(1)
                        r = ch.status()
                        if isinstance(r, dict) and isinstance(r.get("dps"), dict):
                            out[cid] = r["dps"]
                        else:
                            if isinstance(r, dict) and "Err" in r:
                                _LOGGER.warning("tuya status %s -> %s", cid, r.get("Err"))
                            errs[cid] = "dps 读取失败"
                    except Exception as e:  # noqa: BLE001
                        _LOGGER.warning("tuya status %s error: %s", cid, e)
                        errs[cid] = "dps 读取失败"
            except Exception as e:  # noqa: BLE001
                _LOGGER.warning("tuya scan_status error: %s", e)
                for cid in cids:
                    errs.setdefault(cid, "dps 读取失败")
            finally:
                if gw is not None:
                    try:
                        gw.close()
                    except Exception:  # noqa: BLE001
                        pass
        return out, errs

    def status_many(self, cids: list[str]) -> dict[str, dict]:
        """一次会话里读多个子设备（返回 cid -> dps）。"""
        return self.scan_status(cids)[0]

    def set_dp(self, cid: str, dp: str, value) -> bool:
        """向子设备写 dp（bool / str / int）。"""
        import tinytuya
        with self._io_lock:
            gw = None
            try:
                gw = self._make()
                ch = tinytuya.Device(cid, None, "", parent=gw, cid=cid)
                ch.set_socketTimeout(self.timeout)
                ch.set_socketRetryLimit(1)
                r = ch.set_value(int(dp), value)
                ok = isinstance(r, dict) and "Err" not in r
                if ok:
                    # 广播结果是 {"dps": {...}} 还是空，统一再确认一次
                    dps = r.get("dps")
                    if isinstance(dps, dict) and dp in dps:
                        _LOGGER.info("set_dp %s %s=%s -> %s", cid, dp, value, dps[dp])
                        return True
                    _LOGGER.info("set_dp %s %s=%s -> sent", cid, dp, value)
                    return True
                _LOGGER.warning("set_dp %s %s=%s -> %s", cid, dp, value, r)
                return False
            except Exception as e:  # noqa: BLE001
                _LOGGER.warning("set_dp %s error: %s", cid, e)
                return False
            finally:
                if gw is not None:
                    try:
                        gw.close()
                    except Exception:  # noqa: BLE001
                        pass

    def online_nodes_detailed(self):
        """只读 subdev_query，返回 (ok, nodes[{cid,name}], error)。"""
        gw = None
        with self._io_lock:
            try:
                gw = self._make()
                r = gw.subdev_query()
                if r is None:
                    self.last_online_error = "subdev_query 无响应"
                    return False, [], self.last_online_error
                if isinstance(r, str):
                    import json
                    try:
                        r = json.loads(r)
                    except Exception:
                        self.last_online_error = "subdev_query 返回格式无法识别"
                        return False, [], self.last_online_error
                if not isinstance(r, dict):
                    self.last_online_error = "subdev_query 返回格式无法识别"
                    return False, [], self.last_online_error
                if "Err" in r and not r.get("data"):
                    self.last_online_error = f"subdev_query 返回错误：{r.get('Err')}"
                    return False, [], self.last_online_error
                data = r.get("data")
                if data is None and any(k in r for k in _ONLINE_LIST_KEYS):
                    data = r  # 容忍顶层直接返回 {"online": [...]} 的变体
                nodes, err = _parse_online_tokens(data)
                if err:
                    self.last_online_error = err
                    return False, [], err
                self.last_online_error = None
                return True, nodes, None
            except Exception as e:  # noqa: BLE001
                _LOGGER.warning("subdev_query error: %s", e)
                self.last_online_error = f"subdev_query 失败：{e}"
                return False, [], self.last_online_error
            finally:
                if gw is not None:
                    try:
                        gw.close()
                    except Exception:  # noqa: BLE001
                        pass

    def online_nodes(self) -> list[str]:
        """网关下在线子设备 node 列表（调试/发现用）。"""
        ok, nodes, _err = self.online_nodes_detailed()
        if not ok:
            return []
        return [n["cid"] for n in nodes]
