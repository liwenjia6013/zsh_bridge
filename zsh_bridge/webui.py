"""Web 控制台：HTTP 服务（端口默认 8080）——桥接状态总览 / 设备状态与控制 / 主题表 / 日志。"""
from __future__ import annotations

import json
import logging
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import zlog

log = logging.getLogger("webui")

PAGE = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>zsh-bridge 控制台</title>
<style>
:root{--bg:#0f172a;--card:#1e293b;--line:#334155;--txt:#e2e8f0;--dim:#94a3b8;--ac:#38bdf8;--ok:#22c55e;--err:#ef4444;--warn:#f59e0b}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--txt);font:14px/1.5 system-ui,-apple-system,"PingFang SC","Microsoft YaHei",sans-serif}
.wrap{max-width:1080px;margin:0 auto;padding:16px 14px 40px}
h1{font-size:20px;margin:6px 0 12px}h2{font-size:15px;color:var(--ac);margin:20px 0 8px;border-left:3px solid var(--ac);padding-left:8px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px}
.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px 12px}
.card .k{color:var(--dim);font-size:12px}.card .v{font-size:16px;font-weight:600;margin-top:2px}.card .d{color:var(--dim);font-size:12px;margin-top:2px;word-break:break-all}
.ok{color:var(--ok)}.err{color:var(--err)}.warn{color:var(--warn)}.dim{color:var(--dim)}
table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);border-radius:8px;overflow:hidden}
th,td{padding:7px 8px;border-bottom:1px solid var(--line);text-align:left;font-size:13px;vertical-align:middle}
th{color:var(--dim);font-weight:500;background:#172033}
tr:last-child td{border-bottom:none}
code{background:#0b1220;padding:1px 5px;border-radius:4px;font-size:12px;color:#7dd3fc}
button{background:#0ea5e9;border:0;color:#06121f;font-weight:600;border-radius:6px;padding:4px 10px;cursor:pointer;font-size:12px;margin-right:4px}
button.off{background:#475569;color:#e2e8f0}button:hover{opacity:.85}
input[type=number]{width:56px;background:#0b1220;color:var(--txt);border:1px solid var(--line);border-radius:6px;padding:3px 6px}
pre{background:#0b1220;border:1px solid var(--line);border-radius:8px;padding:10px;max-height:360px;overflow:auto;font:12px/1.45 ui-monospace,Menlo,monospace;white-space:pre-wrap;word-break:break-all}
.dot{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px}.dot.g{background:var(--ok)}.dot.r{background:var(--err)}.dot.d{background:#64748b}
.small{font-size:12px;color:var(--dim)}
.flex{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap}
</style></head><body><div class="wrap">
<div class="flex"><h1>⇄ 智好生活桥 · zsh-bridge 控制台</h1><span class="small" id="tick"></span></div>

<h2>链路状态</h2>
<div class="cards" id="cards"></div>

<h2>设备与状态 <span class="small" id="devcount"></span></h2>
<table><thead><tr><th>aid</th><th>名称</th><th>类型</th><th>通道</th><th>状态</th><th>控制</th></tr></thead><tbody id="devs"></tbody></table>

<h2>巴法云主题（小爱 / 米家入口）</h2>
<table><thead><tr><th>主题</th><th>绑定设备</th><th>kind</th><th>dp</th><th>最近消息</th></tr></thead><tbody id="topics"></tbody></table>

<h2>运行日志 <span class="small">（最近 150 条，3 秒自动刷新）</span></h2>
<pre id="logs">加载中…</pre>
</div>
<script>
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const fmtUp = s => { s=Math.floor(s); const d=Math.floor(s/86400), h=Math.floor(s%86400/3600), m=Math.floor(s%3600/60), ss=s%60;
  return (d?d+'天 ':'') + (h?h+'小时 ':'') + m + '分 ' + ss + '秒'; };
const fmtT = t => t ? new Date(t*1000).toLocaleTimeString() : '—';

async function cmd(aid, dp, value){
  try{ const r = await fetch('/api/cmd', {method:'POST', headers:{'Content-Type':'application/json'},
        body: JSON.stringify({aid, dp, value})}); const j = await r.json();
        if(!j.ok) alert('执行失败: ' + (j.msg||'unknown')); refresh();
  }catch(e){ alert('请求失败 ' + e); }
}
function tempSet(aid){ const v = $('t-'+aid).value; if(v) cmd(aid, window.__tempdp[aid] || '2', v); }
function card(k, ok, v, d){ return `<div class="card"><div class="k">${esc(k)}</div><div class="v ${ok===true?'ok':ok===false?'err':'dim'}">
  <span class="dot ${ok===true?'g':ok===false?'r':'d'}"></span>${esc(v)}</div><div class="d">${d||''}</div></div>`; }

async function refresh(){
  let s; try{ s = await (await fetch('/api/status')).json(); }catch(e){ return; }
  const L = s.links;
  $('tick').textContent = '运行 ' + fmtUp(s.uptime_s) + ' · ' + new Date().toLocaleTimeString();
  $('cards').innerHTML =
    card('中枢网关', L.gateway.ok, L.gateway.ok?'已登录':'未连接', esc(L.gateway.host) + (L.gateway.last_ok_ts?' · 最近 '+fmtT(L.gateway.last_ok_ts):'')) +
    card('本地 MQTT', L.mqtt.ok, L.mqtt.ok?'已连接':'未连接', esc(L.mqtt.host+':'+L.mqtt.port) + ' · 发现 '+L.mqtt.discovery_count+' 个实体') +
    card('巴法云(小爱/米家)', L.bemfa.ok, L.bemfa.enabled ? (L.bemfa.ok?'已连接':'未连接') : '未启用', L.bemfa.enabled ? ('订阅 '+L.bemfa.topic_count+' 主题 · uid '+esc(L.bemfa.uid_mask)) : 'BEMFA_UID 为空') +
    card('涂鸦本地(Zigbee)', L.tuya.ok, L.tuya.devices? '轮询正常':'无设备', L.tuya.devices+' 台子设备' + (L.tuya.last_ts?' · 最近 '+fmtT(L.tuya.last_ts):'')) +
    card('KNX 轮询', L.knx_poll.ok, L.knx_poll.ok?'正常':'等待', '最近 '+fmtT(L.knx_poll.ts) + (L.knx_poll.module?(' · 模块 '+L.knx_poll.module):'')) +
    card('设备总数', null, s.devices.length + ' 台', '桥梁运行 ' + fmtUp(s.uptime_s));

  window.__tempdp = {};
  $('devs').innerHTML = s.devices.map(d => {
    const st = d.state || {};
    const main = st[d.state_dp];
    const on = (main === true || main === 'true');
    const stText = Object.keys(st).length ? JSON.stringify(st) : '—';
    let ctl = `<button class="${on?'':'off'}" onclick="cmd('${d.aid}','${d.state_dp}','true')">开</button>`
            + `<button class="${on?'off':''}" onclick="cmd('${d.aid}','${d.state_dp}','false')">关</button>`;
    if(d.temp_dp){ window.__tempdp[d.aid]=d.temp_dp;
      ctl += ` <input id="t-${d.aid}" type="number" min="${d.temp_min||5}" max="${d.temp_max||35}" value="${st[d.temp_dp]??''}" step="1">`
           + `<button onclick="tempSet('${d.aid}')">设温</button>`; }
    return `<tr><td><code>${esc(d.aid)}</code></td><td>${esc(d.name)}</td><td>${esc(d.type)}</td>
      <td>${d.transport==='knx'?('KNX'+(d.module?' / 模块'+esc(d.module):'')):('Tuya本地 <code>'+esc(d.cid||'')+'</code>')}</td>
      <td><code>${esc(stText)}</code></td><td>${ctl}</td></tr>`;
  }).join('');
  $('devcount').textContent = '（' + s.devices.length + ' 台）';

  $('topics').innerHTML = s.topics.length ? s.topics.map(t => `<tr><td><code>${esc(t.topic)}</code></td><td><code>${esc(t.device)}</code></td>
      <td>${esc(t.kind)}</td><td>${esc(t.dp)}</td><td>${esc(t.last ?? '—')}</td></tr>`).join('')
    : '<tr><td colspan="5" class="dim">没有配置巴法云主题</td></tr>';

  const logs = $('logs'); const atBottom = logs.scrollTop + logs.clientHeight >= logs.scrollHeight - 20;
  logs.textContent = (s.logs||[]).join('\n');
  if(atBottom) logs.scrollTop = logs.scrollHeight;
}
refresh(); setInterval(refresh, 3000);
</script></body></html>"""


class _Handler(BaseHTTPRequestHandler):
    ui = None  # 注入 WebUI 实例

    def log_message(self, fmt, *args):  # 静音访问日志（避免刷屏）
        return

    def _send(self, code: int, ctype: str, body: bytes):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code: int = 200):
        self._send(code, "application/json; charset=utf-8",
                   json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            self._send(200, "text/html; charset=utf-8", PAGE.encode("utf-8"))
        elif path == "/api/status":
            self._json(self.ui.status())
        else:
            self._send(404, "text/plain; charset=utf-8", b"not found")

    def do_POST(self):
        path = self.path.split("?")[0]
        if path != "/api/cmd":
            self._send(404, "text/plain; charset=utf-8", b"not found")
            return
        try:
            n = int(self.headers.get("Content-Length", "0"))
            data = json.loads(self.rfile.read(n) or b"{}")
        except Exception:  # noqa: BLE001
            self._json({"ok": False, "msg": "bad json"}, 400)
            return
        aid = str(data.get("aid", ""))
        dp = str(data.get("dp", "1"))
        val = data.get("value")
        if isinstance(val, bool):
            val = "true" if val else "false"
        val = str(val)
        ok = self.ui.core.execute(aid, dp, val)
        self._json({"ok": ok, "aid": aid, "dp": dp, "value": val})


class WebUI:
    def __init__(self, cfg: dict, core, gw, tuya, ha, bemfa):
        self.cfg = cfg
        self.core = core
        self.gw = gw
        self.tuya = tuya
        self.ha = ha
        self.bemfa = bemfa
        self.started = time.time()
        self.port = int(cfg.get("web", {}).get("port", 8080))
        self._srv = None

    def start(self):
        handler = type("Handler", (_Handler,), {"ui": self})
        try:
            self._srv = ThreadingHTTPServer(("0.0.0.0", self.port), handler)
        except OSError as e:
            log.error("Web 控制台启动失败（端口 %d）: %s", self.port, e)
            return
        t = threading.Thread(target=self._srv.serve_forever, name="webui", daemon=True)
        t.start()
        log.info("Web 控制台已启动: http://<本机IP>:%d/", self.port)

    def status(self) -> dict:
        now = time.time()
        devs = []
        for d in self.core.devices.values():
            devs.append({
                "aid": d["aid"], "name": d["name"], "type": d["type"],
                "transport": d["transport"],
                "state": self.core.state.get(d["aid"], {}),
                "state_dp": d.get("state_dp", "1"),
                "temp_dp": d.get("temp_dp"),
                "temp_min": d.get("temp_min"), "temp_max": d.get("temp_max"),
                "module": d.get("module") or "", "cid": d.get("cid") or "",
            })
        last_raw = getattr(self.bemfa, "_last_raw", {}) if self.bemfa else {}
        topics = [{
            "topic": t.get("topic"), "device": t.get("device"),
            "kind": t.get("kind"), "dp": t.get("dp"),
            "last": last_raw.get(t.get("topic")),
        } for t in self.cfg["bemfa"].get("topics", [])]

        uid = (self.cfg["bemfa"].get("uid") or "")
        uid_mask = (uid[:4] + "…" + uid[-4:]) if len(uid) > 10 else ("已配" if uid else "—")

        gw = self.gw
        gateway_link = {
            "ok": bool(gw and gw.logged_in),
            "host": self.cfg["gateway"].get("host"),
            "last_ok_ts": getattr(gw, "last_login_ts", 0) if gw else 0,
            "last_control": getattr(gw, "last_control", None) if gw else None,
        }
        ha = self.ha
        mqtt_link = {
            "ok": bool(ha and ha.connected.is_set()),
            "host": self.cfg["mqtt"].get("host"), "port": self.cfg["mqtt"].get("port"),
            "discovery_ts": getattr(ha, "discovery_ts", 0) if ha else 0,
            "discovery_count": getattr(ha, "discovery_count", 0) if ha else 0,
        }
        bemfa = self.bemfa
        bemfa_link = {
            "enabled": bool(bemfa and bemfa.enabled),
            "ok": bool(bemfa and bemfa.enabled and bemfa.connected.is_set()),
            "topic_count": len(topics), "uid_mask": uid_mask,
        }
        knx_poll = dict(getattr(self.core, "last_knx_poll", {"ts": 0, "ok": None, "module": None}))
        tuya_poll = dict(getattr(self.core, "last_tuya_poll", {"ts": 0, "ok": None}))
        tuya_link = {
            "ok": bool(tuya_poll.get("ok")),
            "devices": sum(1 for d in self.core.devices.values() if d["transport"] == "tuya"),
            "last_ts": tuya_poll.get("ts", 0),
        }
        return {
            "now": now,
            "uptime_s": now - self.started,
            "links": {"gateway": gateway_link, "mqtt": mqtt_link, "bemfa": bemfa_link,
                      "tuya": tuya_link, "knx_poll": {
                          "ok": knx_poll.get("ok"), "ts": knx_poll.get("ts", 0),
                          "module": knx_poll.get("module")}},
            "devices": devs,
            "topics": topics,
            "logs": zlog.tail(150),
        }
