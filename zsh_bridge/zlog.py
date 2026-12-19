"""内存日志环形缓冲（供 Web 控制台显示最近日志）。"""
from __future__ import annotations

import logging
import threading
from collections import deque

LOG_RING: deque = deque(maxlen=300)
_LOCK = threading.Lock()


class RingHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = self.format(record)
        except Exception:  # noqa: BLE001
            return
        with _LOCK:
            LOG_RING.append(msg)


def tail(n: int = 150) -> list:
    with _LOCK:
        return list(LOG_RING)[-n:]
