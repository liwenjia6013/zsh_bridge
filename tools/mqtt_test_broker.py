#!/usr/bin/env python3
"""极简 MQTT 3.1.1 broker —— 仅用于本机冒烟测试（非生产组件）。

生产用 eclipse-mosquitto 容器。支持：CONNECT/SUBSCRIBE/PUBLISH(q0/q1)/PING/DISCONNECT，
以及 + / # 通配路由。
"""
import logging
import socket
import threading

logging.basicConfig(level=logging.INFO, format="%(asctime)s [broker] %(message)s")
log = logging.getLogger("broker")

CLIENTS = {}   # sock -> {"subs": set(), "id": str}
RETAIN = {}    # topic -> (payload, qos)
LOCK = threading.Lock()


def send_publish(sock, topic: str, payload: bytes, qos: int, pkt_id: int, retain: bool = False):
    t = topic.encode()
    hdr = 0x30 | (qos << 1) | (1 if retain else 0)
    if qos > 0:
        body = len(t).to_bytes(2, "big") + t + pkt_id.to_bytes(2, "big") + payload
    else:
        body = len(t).to_bytes(2, "big") + t + payload
    sock.sendall(bytes([hdr]) + enc_varint(len(body)) + body)


def match(topic_filter: str, topic: str) -> bool:
    if topic_filter == "#" or topic_filter == topic:
        return True
    f = topic_filter.split("/")
    t = topic.split("/")
    for i, seg in enumerate(f):
        if seg == "#":
            return True
        if i >= len(t):
            return False
        if seg != "+" and seg != t[i]:
            return False
    return len(f) == len(t)


def read_exact(sock, n):
    buf = b""
    while len(buf) < n:
        c = sock.recv(n - len(buf))
        if not c:
            raise EOFError
        buf += c
    return buf


def read_varint(sock):
    mult, val = 1, 0
    while True:
        b = read_exact(sock, 1)[0]
        val += (b & 127) * mult
        mult *= 128
        if not (b & 128):
            return val


def enc_varint(n):
    out = b""
    while True:
        d = n % 128
        n //= 128
        if n:
            d |= 128
        out += bytes([d])
        if not n:
            return out


def route_publish(topic: str, payload: bytes, qos: int, pkt_id: int, src_sock):
    with LOCK:
        targets = [(s, st) for s, st in CLIENTS.items() if any(match(f, topic) for f in st["subs"])]
    for sock, _st in targets:
        try:
            send_publish(sock, topic, payload, qos, pkt_id)
        except Exception:  # noqa: BLE001
            pass
    log.info("PUB publish topic=%s payload=%s subs=%d", topic, payload[:80], len(targets))


def handle(sock, addr):
    sock.settimeout(300)
    cid = "?"
    try:
        while True:
            h = read_exact(sock, 1)[0]
            ptype = h >> 4
            flags = h & 0x0F
            length = read_varint(sock)
            body = read_exact(sock, length) if length else b""
            if ptype == 1:  # CONNECT
                try:
                    i = 0
                    plen = int.from_bytes(body[0:2], "big")
                    i = 2 + plen + 4  # proto name/level
                    # flags byte is at i-3; keepalive i..i+2
                    i += 3
                    # client id
                    clen = int.from_bytes(body[i:i+2], "big"); i += 2
                    cid = body[i:i+clen].decode("utf-8", "replace"); i += clen
                except Exception:  # noqa: BLE001
                    cid = "?"
                with LOCK:
                    CLIENTS[sock] = {"subs": set(), "id": cid}
                sock.sendall(b"\x20\x02\x00\x00")
                log.info("CONNECT cid=%s addr=%s", cid, addr)
            elif ptype == 8:  # SUBSCRIBE
                pid = body[0:2]
                i = 2
                granted = []
                subs = []
                while i < len(body):
                    tlen = int.from_bytes(body[i:i+2], "big"); i += 2
                    tf = body[i:i+tlen].decode(); i += tlen
                    qos = body[i]; i += 1
                    subs.append(tf)
                    granted.append(qos)
                with LOCK:
                    CLIENTS[sock]["subs"].update(subs)
                sock.sendall(b"\x90" + enc_varint(2 + len(granted)) + pid + bytes(granted))
                # 补发 retained 消息
                with LOCK:
                    ret = [(t, rp, rq) for t, (rp, rq) in RETAIN.items()
                           if any(match(f, t) for f in subs)]
                for t, rp, rq in ret:
                    try:
                        send_publish(sock, t, rp, 0, 0, retain=True)
                    except Exception:  # noqa: BLE001
                        pass
                log.info("SUB cid=%s %s", cid, subs)
            elif ptype == 3:  # PUBLISH
                qos = (flags >> 1) & 3
                tlen = int.from_bytes(body[0:2], "big")
                topic = body[2:2+tlen].decode()
                i = 2 + tlen
                pkt_id = 0
                if qos > 0:
                    pkt_id = int.from_bytes(body[i:i+2], "big"); i += 2
                    sock.sendall(b"\x40\x02" + pkt_id.to_bytes(2, "big"))  # PUBACK
                payload = body[i:]
                retain = bool(flags & 1)
                if retain:
                    with LOCK:
                        if payload:
                            RETAIN[topic] = (payload, qos)
                        else:
                            RETAIN.pop(topic, None)
                route_publish(topic, payload, qos, pkt_id, sock)
            elif ptype == 6:  # PUBREL
                sock.sendall(b"\x70\x02" + body[0:2])
            elif ptype == 12:  # PINGREQ
                sock.sendall(b"\xd0\x00")
            elif ptype == 14:  # DISCONNECT
                break
    except (EOFError, ConnectionError, OSError):
        pass
    finally:
        with LOCK:
            CLIENTS.pop(sock, None)
        try:
            sock.close()
        except Exception:  # noqa: BLE001
            pass
        log.info("CLOSE cid=%s", cid)


def main():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 1883))
    srv.listen(32)
    log.info("test broker listening on 127.0.0.1:1883")
    while True:
        c, a = srv.accept()
        threading.Thread(target=handle, args=(c, a), daemon=True).start()


if __name__ == "__main__":
    main()
