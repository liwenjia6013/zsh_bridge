"""涂鸦 Zigbee 网关本地协议（LAN v3.5，端口 6668）——灯/窗帘面板回路的本地读写。

依赖 tinytuya；连接目标 = 中枢网关（HC5），用网关 localKey 建立会话，
子设备用 cid（Zigbee 节点 id，形如 a4c138xxxxxxxx）寻址。
"""
from __future__ import annotations

import logging
import time

log = logging.getLogger("tuya")


class TuyaLocal:
    def __init__(self, dev_id: str, host: str, local_key: str, version: float = 3.5,
                 timeout: float = 4.0):
        self.dev_id = dev_id
        self.host = host
        self.local_key = local_key
        self.version = version
        self.timeout = timeout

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
                log.warning("tuya status %s -> %s", cid, r.get("Err"))
            return None
        except Exception as e:  # noqa: BLE001
            log.warning("tuya status %s error: %s", cid, e)
            return None
        finally:
            if gw is not None:
                try:
                    gw.close()
                except Exception:  # noqa: BLE001
                    pass

    def status_many(self, cids: list[str]) -> dict[str, dict]:
        """一次会话里读多个子设备（返回 cid -> dps）。"""
        import tinytuya
        out: dict[str, dict] = {}
        gw = None
        try:
            gw = self._make()
            for cid in cids:
                try:
                    ch = tinytuya.Device(cid, None, "", parent=gw, cid=cid)
                    ch.set_socketTimeout(self.timeout)
                    ch.set_socketRetryLimit(1)
                    r = ch.status()
                    if isinstance(r, dict) and isinstance(r.get("dps"), dict):
                        out[cid] = r["dps"]
                except Exception as e:  # noqa: BLE001
                    log.warning("tuya status %s error: %s", cid, e)
        except Exception as e:  # noqa: BLE001
            log.warning("tuya status_many error: %s", e)
        finally:
            if gw is not None:
                try:
                    gw.close()
                except Exception:  # noqa: BLE001
                    pass
        return out

    def set_dp(self, cid: str, dp: str, value) -> bool:
        """向子设备写 dp（bool / str / int）。"""
        import tinytuya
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
                    log.info("set_dp %s %s=%s -> %s", cid, dp, value, dps[dp])
                    return True
                log.info("set_dp %s %s=%s -> sent", cid, dp, value)
                return True
            log.warning("set_dp %s %s=%s -> %s", cid, dp, value, r)
            return False
        except Exception as e:  # noqa: BLE001
            log.warning("set_dp %s error: %s", cid, e)
            return False
        finally:
            if gw is not None:
                try:
                    gw.close()
                except Exception:  # noqa: BLE001
                    pass

    def online_nodes(self) -> list[str]:
        """网关下在线子设备 node 列表（调试/发现用）。"""
        gw = None
        try:
            gw = self._make()
            r = gw.subdev_query()
            data = (r or {}).get("data") or {}
            return list(data.get("online") or [])
        except Exception as e:  # noqa: BLE001
            log.warning("subdev_query error: %s", e)
            return []
        finally:
            if gw is not None:
                try:
                    gw.close()
                except Exception:  # noqa: BLE001
                    pass
