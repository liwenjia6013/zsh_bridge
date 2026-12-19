"""入口：加载配置 → 起 MQTT（HA + 巴法云）→ 定时轮询网关/KNX/Tuya。"""
from __future__ import annotations

import logging
import os
import signal
import sys
import time

from . import config as cfgmod
from . import zlog
from .gateway import Gateway
from .tuya_local import TuyaLocal
from .core import Core
from .ha_mqtt import HaMqtt
from .bemfa import Bemfa
from .webui import WebUI

log = logging.getLogger("main")


def main() -> int:
    fmt = "%(asctime)s %(levelname)-7s [%(name)s] %(message)s"
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format=fmt)
    # Web 控制台用的内存日志环形缓冲
    rh = zlog.RingHandler()
    rh.setFormatter(logging.Formatter(fmt))
    logging.getLogger().addHandler(rh)
    config_dir = os.environ.get("CONFIG_DIR", "/config")
    cfg = cfgmod.load(config_dir)
    sec = cfg["_secrets"]
    log.info("配置加载：%d 台设备，%d 个巴法云主题", len(cfg["devices"]), len(cfg["bemfa"]["topics"]))
    if not sec["gw_pass"]:
        log.warning("GW_PASS 为空，网关控制会失败（检查 config/secrets.env）")

    gw = Gateway(cfg["gateway"]["host"], sec["gw_user"], sec["gw_pass"])
    tuya = None
    # 有 localKey 就创建：设备表为空 / 还没有 Tuya 设备时也要能扫描 Zigbee 子设备。
    if sec["gw_local_key"]:
        tuya = TuyaLocal(sec["gw_dev"], cfg["gateway"]["host"], sec["gw_local_key"])
    core = Core(cfg, gw, tuya)

    ha = HaMqtt(cfg, core)
    bemfa = Bemfa(cfg, core)
    core.ha = ha
    core.bemfa = bemfa
    ha.start()
    bemfa.start()

    ui = WebUI(cfg, core, gw, tuya, ha, bemfa, config_dir=config_dir)
    ui.start()

    stop = False

    def _sig(*_):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGINT, _sig)
    signal.signal(signal.SIGTERM, _sig)

    poll_gw = float(cfg["gateway"].get("poll_interval", 8))
    poll_tuya = float(cfg["tuya"].get("poll_interval", 20))
    next_gw = time.time() + 2
    next_tuya = time.time() + 4
    log.info("zsh-bridge 启动完成")
    while not stop:
        now = time.time()
        if now >= next_gw:
            next_gw = now + poll_gw
            try:
                core.poll_knx_step()
            except Exception as e:  # noqa: BLE001
                log.warning("poll_knx_step error: %s", e)
        if now >= next_tuya:
            next_tuya = now + poll_tuya
            try:
                if tuya is not None:
                    core.poll_tuya()
            except Exception as e:  # noqa: BLE001
                log.warning("poll_tuya error: %s", e)
        time.sleep(0.5)
    ha.stop()
    bemfa.stop()
    log.info("退出")
    return 0


if __name__ == "__main__":
    sys.exit(main())
