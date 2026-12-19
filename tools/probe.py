#!/usr/bin/env python3
"""发现工具：列出网关下 Zigbee 子设备的在线状态与关键 dp，帮助在 config.yaml 里填 cid/dp。

用法：
    CONFIG_DIR=/path/to/config python3 tools/probe.py            # 列出所有在线子设备 dps
    python3 tools/probe.py <cid> 24 true                          # 对某 cid 写 dp（真控制！）
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from zsh_bridge import config as cfgmod  # noqa: E402
from zsh_bridge.tuya_local import TuyaLocal  # noqa: E402


def main() -> int:
    config_dir = os.environ.get("CONFIG_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config"))
    cfg = cfgmod.load(config_dir)
    sec = cfg["_secrets"]
    t = TuyaLocal(sec["gw_dev"], cfg["gateway"]["host"], sec["gw_local_key"])

    if len(sys.argv) >= 4:
        cid, dp, val = sys.argv[1], sys.argv[2], sys.argv[3]
        if val.lower() in ("true", "false"):
            v = val.lower() == "true"
        elif val.lower() in ("open", "close", "stop"):
            v = val.lower()
        else:
            v = int(val)
        ok = t.set_dp(cid, dp, v)
        print("set", cid, dp, v, "->", ok)
        return 0 if ok else 1

    nodes = t.online_nodes()
    print(f"在线节点 ({len(nodes)}):")
    for cid in nodes:
        st = t.status(cid)
        if not st:
            print(f"  {cid}  (无响应)")
            continue
        keys = {k: v for k, v in st.items()
                if k in ("1", "2", "18", "19", "24", "25", "26", "27", "39", "102")}
        print(f"  {cid} -> {keys}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
