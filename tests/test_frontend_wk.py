"""前端关键路径（本机 WKWebView，仅测试用 runner，不引入项目依赖）。

若不在 macOS / 没有 clang，整个模块 skip（报告里标「未覆盖」）。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest

from tests import support

HERE = os.path.dirname(os.path.abspath(__file__))
RUNNER_SRC = os.path.join(HERE, "wk_runner.m")

SECRET_UID = "UID-WK-SENTINEL-98ab"
SECRET_PASS = "PASS-WK-SENTINEL-77cd"
SECRETS = (
    f"BEMFA_UID={SECRET_UID}\nGW_PASS={SECRET_PASS}\nGW_USER=admin\n"
    f"GW_LOCAL_KEY=KEY-{SECRET_UID}\n"
)

# JS 公共 helper（拼在每个脚本前面）
JS_PRELUDE = r"""
const sleep = (ms) => new Promise(r => setTimeout(r, ms));
async function until(fn, label, ms) {
  ms = ms || 12000;
  const t0 = Date.now();
  while (Date.now() - t0 < ms) {
    try { if (await fn()) return true; } catch (e) {}
    await sleep(50);
  }
  throw new Error('timeout: ' + label);
}
const q = (s) => document.querySelector(s);
const qa = (s) => Array.from(document.querySelectorAll(s));
"""


def js_quote(s):
    return json.dumps(s, ensure_ascii=False)


class WKWebViewBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if sys.platform != "darwin":
            raise unittest.SkipTest("WKWebView runner 仅支持 macOS")
        if not shutil.which("clang"):
            raise unittest.SkipTest("没有 clang，无法编译 WKWebView runner")
        cls._runner_dir = tempfile.mkdtemp(prefix="zsh-wk-runner-")
        cls.runner = os.path.join(cls._runner_dir, "wk_runner")
        cmd = ["clang", "-fobjc-arc", "-framework", "Cocoa", "-framework",
               "WebKit", "-Wno-deprecated-declarations", RUNNER_SRC,
               "-o", cls.runner]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        except Exception as e:  # noqa: BLE001
            raise unittest.SkipTest(f"clang 编译 WK runner 失败：{e}")
        if p.returncode != 0:
            raise unittest.SkipTest("WK runner 编译失败：" + (p.stderr or p.stdout)[-500:])

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "_runner_dir", None):
            shutil.rmtree(cls._runner_dir, ignore_errors=True)

    def setUp(self):
        self.tmp = support.make_config_dir(secrets_text=SECRETS)
        self.addCleanup(support.rmtree, self.tmp)
        self.ui, self.port = support.start_ui_server(self, self.tmp)

    def wk_run(self, script_body, width=1440, height=1000, timeout=50):
        """执行 async JS（body 形式），返回 JSON 解析后的结果。"""
        path = os.path.join(self.tmp, "wk_script.js")
        with open(path, "w", encoding="utf-8") as f:
            f.write(JS_PRELUDE + "\n" + script_body)
        env = os.environ.copy()
        env.update(WK_WIDTH=str(width), WK_HEIGHT=str(height),
                   WK_TIMEOUT=str(max(5, timeout - 5)))
        url = f"http://127.0.0.1:{self.port}/#/overview"
        try:
            p = subprocess.run([self.runner, url, path], capture_output=True,
                               text=True, timeout=timeout, env=env)
        except subprocess.TimeoutExpired:
            self.fail(f"WK runner 超时（{timeout}s）")
        result = None
        for line in p.stdout.splitlines():
            if line.startswith("RESULT:"):
                result = json.loads(line[len("RESULT:"):])
        if result is None:
            self.fail(f"WK runner 无 RESULT：rc={p.returncode}\nSTDOUT={p.stdout[-2000:]}\nSTDERR={p.stderr[-1000:]}")
        return result


class DesktopFlowTests(WKWebViewBase):
    def test_overview_scan_prefill(self):
        # 让扫描在 running 停留约 2.4 秒，以验证 1s 轮询与「扫描中…」状态。
        gate = threading.Event()
        self.ui.gw.gate = gate
        self.addCleanup(gate.set)

        def releaser():
            t0 = time.time()
            while time.time() - t0 < 20:
                if self.ui.scanner.snapshot().get("status") == "running":
                    time.sleep(2.4)
                    gate.set()
                    return
                time.sleep(0.02)

        threading.Thread(target=releaser, daemon=True).start()

        script = r"""
const out = {};
try {
  await until(() => qa('#ovDevices .dev-card').length === 8, 'overview devices');
  out.navLabels = qa('#sideNav .nav-item .label').map(e => e.textContent.trim());
  out.sidebarWidth = q('.sidebar').getBoundingClientRect().width;
  out.linkNames = qa('#linkGrid .link-card .name').map(e => e.textContent.trim());
  out.overviewNoHScroll = document.documentElement.scrollWidth <= window.innerWidth;
  out.overviewDevCount = qa('#ovDevices .dev-card').length;

  q('#sideNav [data-route="scan"]').click();
  await until(() => q('#page-scan') && document.body.innerText.includes('尚未扫描'), 'scan idle');
  await sleep(1500);
  out.postScanBeforeClick = window.__fetchLog.filter(e => e.m === 'POST' && e.u.indexOf('/api/scan') === 0).length;
  out.idleStartBtn = !!q('[data-action="scan-start"]');

  q('[data-action="scan-start"]').click();
  await until(() => document.body.innerText.includes('扫描中…'), 'scan running');
  out.runningButtonDisabled = qa('#scanBody button[disabled]').length > 0;
  out.runningHasTimer = /^\d{2}:\d{2}$/.test(((q('.scan-timer') || {}).textContent || '').trim());
  out.runningText = (q('#scanBody') || {}).innerText || '';
  const baseGets = window.__fetchLog.filter(e => e.m === 'GET' && e.u.indexOf('/api/scan') === 0).length;

  await until(() => document.body.innerText.includes('扫描结果'), 'scan done', 15000);
  const gets = window.__fetchLog.filter(e => e.m === 'GET' && e.u.indexOf('/api/scan') === 0);
  out.scanPollGets = gets.length - baseGets;
  if (gets.length >= 2) out.pollGapMs = gets[gets.length - 1].t - gets[gets.length - 2].t;

  out.summary = qa('.scan-summary .cs-v').map(e => e.textContent.trim());
  out.rows = qa('#scanListWrap tbody tr').length;
  const onlines = qa('.scan-online').map(e => e.textContent.trim());
  out.onlineCounts = {
    unknown: onlines.filter(x => x === '未知').length,
    online: onlines.filter(x => x === '在线').length,
    offline: onlines.filter(x => x === '离线').length
  };
  out.hasOfflineText = q('#scanBody').innerText.includes('离线');

  q('[data-scan-filter="unbridged"]').click();
  out.unbridgedRows = qa('#scanListWrap tbody tr').length;
  q('[data-scan-filter="all"]').click();
  out.allRows = qa('#scanListWrap tbody tr').length;

  const pre = q('#scanListWrap a.scan-action[href*="prefill=1"][href*="kind=zigbee"]');
  out.prefillHref = pre ? pre.getAttribute('href') : null;
  pre.click();
  await until(() => q('#page-bridges') && document.body.innerText.includes('已从扫描带入'), 'bridge prefill');
  out.bridgeBanner = (qa('.banner').map(e => e.innerText).find(s => s.includes('已从扫描带入')) || '');
  const cid = q('#brEditor [data-f="cid"]');
  out.cidValue = cid ? cid.value : null;
  out.cidReadonly = cid ? cid.readOnly : null;
  out.aidValue = (q('#br-aid') || {}).value;
  out.nameValue = (q('#br-name') || {}).value;
  out.dpValue = (q('#brEditor [data-f="dp"]') || {}).value;
  out.candidateText = (q('#brEditor') || {}).innerText || '';
  out.saveDisabled = q('#brSaveBtn').disabled;
  out.configPostsBeforePrefillSave = window.__fetchLog.filter(e => e.m === 'POST' && e.u === '/api/config').length;
  out.errs = (window.__errs || []).slice();
} catch (e) {
  out.error = String(e && e.message || e) + ' | ' + String(e && e.stack || '');
  out.errs = (window.__errs || []).slice();
}
return JSON.stringify(out);
"""
        r = self.wk_run(script, 1440, 1000)
        self.assertNotIn("error", r, r)
        self.assertEqual(r["errs"], [])
        self.assertEqual(r["navLabels"], ["现状", "扫描设备", "桥接设置", "巴法云主题", "参数设置"])
        self.assertAlmostEqual(r["sidebarWidth"], 232, delta=0.5)
        self.assertEqual(r["linkNames"], ["中枢网关", "本地 MQTT", "巴法云",
                                          "涂鸦本地 Zigbee", "KNX 轮询"])
        self.assertTrue(r["overviewNoHScroll"])
        self.assertEqual(r["overviewDevCount"], 8)
        self.assertEqual(r["postScanBeforeClick"], 0)
        self.assertTrue(r["idleStartBtn"])
        self.assertTrue(r["runningButtonDisabled"])
        self.assertTrue(r["runningHasTimer"])
        self.assertIn("正在扫描…", r["runningText"])
        self.assertGreaterEqual(r.get("scanPollGets", 0), 1)
        if "pollGapMs" in r:
            self.assertGreaterEqual(r["pollGapMs"], 600)
            self.assertLessEqual(r["pollGapMs"], 1600)
        self.assertEqual(r["summary"], ["5", "3", "2"])
        self.assertEqual(r["rows"], 5)
        self.assertEqual(r["onlineCounts"], {"unknown": 2, "online": 3, "offline": 0})
        self.assertEqual(r["unbridgedRows"], 2)
        self.assertEqual(r["allRows"], 5)
        self.assertIn("prefill=1", r["prefillHref"])
        self.assertIn("kind=zigbee", r["prefillHref"])
        self.assertIn("a4c138f2b9c0001", r["prefillHref"])
        self.assertIn("已从扫描带入 Zigbee 设备 a4c138f2b9c0001", r["bridgeBanner"])
        self.assertEqual(r["cidValue"], "a4c138f2b9c0001")
        self.assertTrue(r["cidReadonly"])
        self.assertEqual(r["aidValue"], "")
        self.assertEqual(r["nameValue"], "")
        self.assertEqual(r["dpValue"], "")
        self.assertIn("24=false", r["candidateText"])
        self.assertIn("25=true", r["candidateText"])
        self.assertTrue(r["saveDisabled"])
        self.assertEqual(r["configPostsBeforePrefillSave"], 0)

    def test_overview_poll_does_not_override_focused_input(self):
        # 先给 ac1 一个 state，让设定温度输入框有值
        self.ui.core.state["ac1"] = {"1": True, "2": 26, "4": 3, "5": 3}
        script = r"""
const out = {};
try {
  await until(() => qa('#ovDevices .dev-card').length === 8, 'overview devices');
  const sel = '#ovDevices .dev-card[data-aid="ac1"] .temp-input';
  let inp = q(sel);
  out.initial = inp.value;
  inp.focus();
  inp.value = '28';
  inp.dispatchEvent(new Event('input', {bubbles: true}));
  await sleep(3600);
  out.after = q(sel).value;
  out.sameNode = q(sel) === inp;
  out.focused = document.activeElement === inp;
  out.statusGets = window.__fetchLog.filter(e => e.m === 'GET' && e.u.indexOf('/api/status') === 0).length;
  out.errs = (window.__errs || []).slice();
} catch (e) {
  out.error = String(e && e.message || e) + ' | ' + String(e && e.stack || '');
  out.errs = (window.__errs || []).slice();
}
return JSON.stringify(out);
"""
        r = self.wk_run(script, 1440, 1000)
        self.assertNotIn("error", r, r)
        self.assertEqual(r["errs"], [])
        self.assertEqual(r["initial"], "26")
        self.assertEqual(r["after"], "28")
        self.assertTrue(r["sameNode"])   # 3s 刷新没有整卡重建/没覆盖输入
        self.assertTrue(r["focused"])
        self.assertGreaterEqual(r["statusGets"], 2)  # 初次 + 至少一次 3s 轮询

    def test_settings_validation_save_conflict_readonly(self):
        script = r"""
const out = {};
try {
  location.hash = '#/settings';
  await until(() => qa('#page-settings [data-st-path]').length === 10, 'settings fields');
  out.fields = qa('#page-settings [data-st-path]').map(e => e.getAttribute('data-st-path'));
  out.credNames = qa('#page-settings .cred-list li').map(e => e.textContent.trim());
  out.bodyHasSecret = document.body.innerText.includes(SECRET_UID) || document.body.innerText.includes(SECRET_PASS);
  out.saveDisabledInitial = q('#stSaveBtn').disabled;

  let host = q('#st-gateway-host');
  host.value = 'http://bad host';
  host.dispatchEvent(new Event('input', {bubbles: true}));
  await sleep(50);
  out.dirtyText = q('#stDirtyText').textContent.trim();
  out.saveEnabledAfterEdit = !q('#stSaveBtn').disabled;
  q('#stSaveBtn').click();
  await sleep(100);
  out.clientErr = q('[data-st-err="gateway.host"]').textContent.trim();
  out.postsAfterClientErr = window.__fetchLog.filter(e => e.m === 'POST' && e.u === '/api/config').length;

  host = q('#st-gateway-host');   // 校验后页面重渲染过，旧节点已脱离文档
  host.value = '192.168.1.101';
  host.dispatchEvent(new Event('input', {bubbles: true}));
  await sleep(30);
  q('#stSaveBtn').click();
  await until(() => q('#dlg[open]'), 'confirm dialog');
  out.confirmTitle = q('#dlg .dialog-title').textContent.trim();
  out.confirmBody = q('#dlg .dialog-body').textContent.trim();
  q('#dlg [data-choice="confirm"]').click();
  await until(() => q('#stNotice .banner-ok'), 'success banner');
  out.successText = q('#stNotice .banner-ok').innerText.replace(/\s+/g, ' ').trim();
  out.toastText = ((q('#toasts .toast') || {}).innerText || '').trim();
  out.saveDisabledAfter = q('#stSaveBtn').disabled;
  const posts = window.__postBodies.filter(b => b.section === 'params');
  out.postBodyTopKeys = posts.length ? Object.keys(posts[posts.length - 1].data).sort() : [];
  out.postBodyHasSecret = JSON.stringify(posts).includes('UID-WK') || JSON.stringify(posts).includes('PASS-WK');
  out.postBodyHost = posts.length ? posts[posts.length - 1].data.gateway.host : null;

  // --- 409 conflict：模拟另一个页面抢先用最新 rev 保存 ---
  const cfg = await (await fetch('/api/config')).json();
  const p = JSON.parse(JSON.stringify(cfg.params));
  p.gateway.poll_interval = 77;
  const rr = await fetch('/api/config', {method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({section: 'params', rev: cfg.rev, data: p})});
  out.otherPageStatus = rr.status;
  let pollInp = q('[data-st-path="gateway.poll_interval"]');
  pollInp.value = '55';
  pollInp.dispatchEvent(new Event('input', {bubbles: true}));
  await sleep(30);
  q('#stSaveBtn').click();
  await until(() => (q('#stNotice') || {}).innerText && q('#stNotice').innerText.includes('配置已被其他页面修改，你的更改未保存。'), 'conflict banner');
  out.conflictText = q('#stNotice').innerText.includes('配置已被其他页面修改，你的更改未保存。');
  out.conflictSaveDisabled = q('#stSaveBtn').disabled;
  q('[data-action="st-reload-conflict"]').click();
  await until(() => q('#dlg[open]'), 'reload confirm');
  q('#dlg [data-choice="confirm"]').click();
  await until(() => q('[data-st-path="gateway.poll_interval"]') && q('[data-st-path="gateway.poll_interval"]').value === '77', 'reloaded value');
  out.pollAfterReload = q('[data-st-path="gateway.poll_interval"]').value;
  out.conflictCleared = !((q('#stNotice') || {}).innerText || '').includes('配置已被其他页面修改');
  out.saveDisabledAfterReload = q('#stSaveBtn').disabled;

  // --- 500 readonly：替换 window.fetch，仅模拟服务端返回 readonly ---
  const realFetch = window.fetch;
  window.fetch = function(input, init) {
    if (init && init.method === 'POST' && String(input).indexOf('/api/config') === 0) {
      return Promise.resolve(new Response(JSON.stringify({ok: false, code: 'readonly',
        msg: 'config.yaml 当前不可写：请把 docker-compose.yml 的 ./config:/config:ro 改成 :rw 后重建容器。'}),
        {status: 500, headers: {'Content-Type': 'application/json'}}));
    }
    return realFetch(input, init);
  };
  pollInp = q('[data-st-path="gateway.poll_interval"]');
  pollInp.value = '66';
  pollInp.dispatchEvent(new Event('input', {bubbles: true}));
  await sleep(30);
  q('#stSaveBtn').click();
  await until(() => document.body.innerText.includes('config.yaml 当前不可写'), 'readonly banner');
  out.readonlyShown = true;
  out.readonlySaveDisabled = q('#stSaveBtn').disabled;
  out.errs = (window.__errs || []).slice();
} catch (e) {
  out.error = String(e && e.message || e) + ' | ' + String(e && e.stack || '');
  out.errs = (window.__errs || []).slice();
}
return JSON.stringify(out);
""".replace("SECRET_UID", js_quote(SECRET_UID)).replace("SECRET_PASS", js_quote(SECRET_PASS))

        r = self.wk_run(script, 1440, 1000)
        self.assertNotIn("error", r, r)
        self.assertEqual(r["errs"], [])
        self.assertEqual(r["fields"], [
            "gateway.host", "gateway.poll_interval", "tuya.poll_interval",
            "web.port", "mqtt.host", "mqtt.port", "mqtt.base_topic",
            "mqtt.discovery_prefix", "bemfa.server", "bemfa.port"])
        self.assertEqual(r["credNames"], [
            "GW_USER", "GW_PASS", "GW_DEV", "GW_LOCAL_KEY",
            "BEMFA_UID", "MQTT_USER", "MQTT_PASS"])
        self.assertFalse(r["bodyHasSecret"])
        self.assertTrue(r["saveDisabledInitial"])
        self.assertIn("1 项未保存", r["dirtyText"])
        self.assertTrue(r["saveEnabledAfterEdit"])
        self.assertIn("主机地址不能包含 http://、端口或路径。", r["clientErr"])
        self.assertEqual(r["postsAfterClientErr"], 0)
        self.assertEqual(r["confirmTitle"], "保存并重写 config.yaml？")
        self.assertIn("YAML 注释与原有排版会丢失", r["confirmBody"])
        self.assertIn("config.yaml.bak", r["confirmBody"])
        self.assertIn("已保存 config.yaml，并备份为 config.yaml.bak。重启容器后生效。",
                      r["successText"])
        self.assertIn("已保存 config.yaml，重启容器后生效", r["toastText"])
        self.assertTrue(r["saveDisabledAfter"])
        self.assertEqual(set(r["postBodyTopKeys"]), {"gateway", "tuya", "web", "mqtt", "bemfa"})
        self.assertFalse(r["postBodyHasSecret"])
        self.assertEqual(r["postBodyHost"], "192.168.1.101")
        self.assertEqual(r["otherPageStatus"], 200)
        self.assertTrue(r["conflictText"])
        self.assertTrue(r["conflictSaveDisabled"])
        self.assertEqual(r["pollAfterReload"], "77")
        self.assertTrue(r["conflictCleared"])
        self.assertTrue(r["saveDisabledAfterReload"])
        self.assertTrue(r["readonlyShown"])
        self.assertTrue(r["readonlySaveDisabled"])

        # 落盘证据：修好的 host 已写入；.bak 存在且是旧文件；冲突方写的 77。
        doc = support.read_yaml(os.path.join(self.tmp, "config.yaml"))
        self.assertEqual(doc["gateway"]["host"], "192.168.1.101")
        self.assertEqual(doc["gateway"]["poll_interval"], 77)
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "config.yaml.bak")))
        self.assertNotIn(b"# ===", support.read_bytes(os.path.join(self.tmp, "config.yaml")))


class ResponsiveTests(WKWebViewBase):
    def test_mobile_390_layout(self):
        script = r"""
const out = {};
try {
  await until(() => qa('#ovDevices .dev-card').length === 8, 'overview');
  const sb = getComputedStyle(q('.sidebar'));
  const tb = q('.tabbar');
  out.sidebarDisplay = sb.display;
  out.tabbarDisplay = getComputedStyle(tb).display;
  out.tabbarPos = getComputedStyle(tb).position;
  out.tabbarH = tb.getBoundingClientRect().height;
  out.tabLabels = qa('#tabbar .tab-item').map(e => e.textContent.trim());
  out.overviewOverflow = document.documentElement.scrollWidth - window.innerWidth;
  out.overflow = {};
  for (const name of ['overview', 'scan', 'bridges', 'bemfa', 'settings']) {
    if (location.hash.indexOf('#/' + name) !== 0) location.hash = '#/' + name;
    await until(() => q('#page-' + name), 'route ' + name);
    await sleep(600);
    out.overflow[name] = document.documentElement.scrollWidth - window.innerWidth;
  }
  await until(() => qa('#page-settings [data-st-path]').length === 10, 'settings');
  const inputs = qa('#page-settings [data-st-path]');
  out.smallInputs = inputs.filter(i => parseFloat(getComputedStyle(i).fontSize) < 16 || i.getBoundingClientRect().height < 44).length;
  out.inputFontSizes = Array.from(new Set(inputs.map(i => getComputedStyle(i).fontSize)));
  out.saveBtnH = q('#stSaveBtn').getBoundingClientRect().height;
  out.smallVisibleButtons = qa('#page-settings button').filter(b => b.offsetParent !== null && b.getBoundingClientRect().height < 44).length;
  out.settingsOverflow = document.documentElement.scrollWidth - window.innerWidth;
  out.sidebarDisplayAfter = getComputedStyle(q('.sidebar')).display;
  out.tabbarDisplayAfter = getComputedStyle(q('.tabbar')).display;
  out.errs = (window.__errs || []).slice();
} catch (e) {
  out.error = String(e && e.message || e) + ' | ' + String(e && e.stack || '');
  out.errs = (window.__errs || []).slice();
}
return JSON.stringify(out);
"""
        r = self.wk_run(script, 390, 800)
        self.assertNotIn("error", r, r)
        self.assertEqual(r["errs"], [])
        self.assertEqual(r["sidebarDisplay"], "none")
        self.assertNotEqual(r["tabbarDisplay"], "none")
        self.assertEqual(r["tabbarPos"], "fixed")
        self.assertAlmostEqual(r["tabbarH"], 60, delta=1.0)
        self.assertEqual(r["tabLabels"], ["现状", "扫描", "桥接", "巴法云", "参数"])
        self.assertLessEqual(r["overviewOverflow"], 0)
        for name, ov in r["overflow"].items():
            self.assertLessEqual(ov, 0, f"{name} 横向溢出 {ov}px")
        self.assertEqual(r["smallInputs"], 0)
        self.assertEqual(r["inputFontSizes"], ["16px"])
        self.assertGreaterEqual(r["saveBtnH"], 44)
        self.assertEqual(r["smallVisibleButtons"], 0)
        self.assertLessEqual(r["settingsOverflow"], 0)

    def test_no_horizontal_scroll_five_widths(self):
        script = r"""
const out = {widths: {}, overflows: {}};
try {
  await until(() => qa('#ovDevices .dev-card').length === 8, 'overview');
  out.width = window.innerWidth;
  out.sidebarWidth = Math.round(q('.sidebar').getBoundingClientRect().width);
  out.sidebarDisplay = getComputedStyle(q('.sidebar')).display;
  out.tabbarDisplay = getComputedStyle(q('.tabbar')).display;
  for (const name of ['overview', 'scan', 'bridges', 'bemfa', 'settings']) {
    if (location.hash.indexOf('#/' + name) !== 0) location.hash = '#/' + name;
    await until(() => q('#page-' + name), 'route ' + name);
    await sleep(600);
    out.overflows[name] = document.documentElement.scrollWidth - window.innerWidth;
  }
  out.errs = (window.__errs || []).slice();
} catch (e) {
  out.error = String(e && e.message || e) + ' | ' + String(e && e.stack || '');
  out.errs = (window.__errs || []).slice();
}
return JSON.stringify(out);
"""
        sidebar_w = {768: 72.0, 1024: 232.0, 1440: 232.0}
        for w in (360, 390, 768, 1024, 1440):
            with self.subTest(width=w):
                r = self.wk_run(script, w, 900)
                self.assertNotIn("error", r, r)
                self.assertEqual(r["errs"], [])
                self.assertEqual(r["width"], w)
                if w < 720:
                    self.assertEqual(r["sidebarDisplay"], "none")
                    self.assertEqual(r["tabbarDisplay"], "flex")
                else:
                    self.assertNotEqual(r["sidebarDisplay"], "none")
                    self.assertEqual(r["tabbarDisplay"], "none")
                    self.assertAlmostEqual(r["sidebarWidth"], sidebar_w[w], delta=0.5)
                for name, ov in r["overflows"].items():
                    self.assertLessEqual(ov, 0, f"{w}px/{name} 横向溢出 {ov}px")


if __name__ == "__main__":
    unittest.main()
