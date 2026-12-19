"""PAGE 静态检查：19 个颜色令牌 / 无裸 hex / 无 alert-confirm / 无外链 / JS 语法。"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

from zsh_bridge.webui import PAGE

# design.md §3.1 的令牌块（原文写「20 个」是笔误；令牌块与 07-tokens 图都是 19 个，
# 群内已裁决以 §3.1 令牌块为准）。
COLOR_TOKENS = {
    "--c-bg": "#0B1220", "--c-surface": "#111C2E", "--c-surface-2": "#17263B",
    "--c-line": "#25364B", "--c-line-strong": "#3A5168", "--c-code": "#08101D",
    "--c-text": "#E8EFF8", "--c-text-muted": "#93A4BA",
    "--c-text-faint": "#7C90A6", "--c-disabled": "#56687E",
    "--c-accent": "#38BDF8", "--c-accent-weak": "#0E2E41",
    "--c-accent-ink": "#05121D", "--c-ok": "#34D399",
    "--c-ok-weak": "#0D2B22", "--c-warn": "#FBBF24",
    "--c-warn-weak": "#33270A", "--c-err": "#F87171",
    "--c-err-weak": "#35181B",
}


def root_span(page=PAGE):
    m = re.search(r":root\s*\{([^}]*)\}", page)
    return m


def root_text(page=PAGE):
    return root_span(page).group(1)


def script_text(page=PAGE):
    m = re.search(r"<script[^>]*>(.*?)</script>", page, re.S)
    return m.group(1)


class TokenTests(unittest.TestCase):
    def test_root_has_exactly_19_color_tokens(self):
        root = root_text()
        names = re.findall(r"(--c-[a-z0-9-]+)\s*:", root)
        self.assertEqual(len(names), 19, names)
        self.assertEqual(len(set(names)), 19)
        self.assertEqual(set(names), set(COLOR_TOKENS))
        # 全文没有在 :root 之外定义 --c-* 变量
        all_defs = re.findall(r"(--c-[a-z0-9-]+)\s*:", PAGE)
        self.assertEqual(len(all_defs), 19, all_defs)

    def test_color_values_match_design(self):
        root = root_text()
        got = dict(re.findall(r"(--c-[a-z0-9-]+)\s*:\s*([^;]+);", root))
        for name, want in COLOR_TOKENS.items():
            self.assertIn(name, got)
            self.assertEqual(got[name].strip().upper(), want.upper(), name)

    def test_no_bare_hex_outside_root(self):
        m = root_span()
        without_root = PAGE[:m.start()] + PAGE[m.end():]
        found = re.findall(r"#[0-9a-fA-F]{3,8}\b", without_root)
        self.assertEqual(found, [])
        # :root 里的 hex 只出现在 19 个颜色令牌的值里
        in_root = re.findall(r"#[0-9a-fA-F]{3,8}\b", m.group(1))
        self.assertEqual(len(in_root), 19)

    def test_other_design_tokens_present(self):
        root = root_text()
        for tok in ("--font-sans", "--font-mono", "--fs-11", "--fs-28",
                    "--sp-1", "--sp-10", "--r-sm", "--r-full",
                    "--sidebar-w:232px", "--content-w:1144px",
                    "--page-pad:32px", "--page-pad-sm:16px",
                    "--control-h:36px", "--touch-min:44px",
                    "--dur-fast:150ms", "--dur-base:200ms",
                    "--ease-out:cubic-bezier(0.23,1,0.32,1)",
                    "--bp-mobile:720px", "--bp-compact:1024px",
                    "--tabbar-h:60px"):
            self.assertIn(tok, root)
        self.assertNotIn("transition: all", PAGE)
        self.assertNotRegex(PAGE, r"transition\s*:\s*all")
        self.assertIn("@media (prefers-reduced-motion: reduce)", PAGE)
        self.assertIn("@media (hover:hover) and (pointer:fine)", PAGE)

    def test_no_alert_or_confirm_calls(self):
        self.assertIsNone(re.search(r"(?<![\w.$])alert\s*\(", PAGE))
        self.assertIsNone(re.search(r"(?<![\w.$])confirm\s*\(", PAGE))
        self.assertNotIn("window.alert", PAGE)
        self.assertNotIn("window.confirm", PAGE)
        self.assertIn("confirmModal(", PAGE)

    def test_no_external_resource(self):
        self.assertNotIn("<link", PAGE.lower())
        self.assertNotIn("@import", PAGE)
        self.assertNotRegex(PAGE, r"(?:src|href)\s*=\s*[\"']https?://")
        self.assertNotRegex(PAGE, r"url\(\s*[\"']?https?://")
        self.assertNotRegex(PAGE, r"<script[^>]+src\s*=")
        # 只有 CSS 里那一条校验文案会提到 http://
        self.assertNotIn("cdn.", PAGE.lower())

    def test_no_password_input_or_secret_placeholder(self):
        self.assertNotIn('type="password"', PAGE)
        self.assertNotIn("_secrets", PAGE)


class ContractTextTests(unittest.TestCase):
    def test_five_nav_labels_in_order(self):
        m = re.search(r"const NAV = \[(.*?)\];", PAGE, re.S)
        self.assertIsNotNone(m)
        rows = re.findall(r"id:\s*'([^']+)',\s*label:\s*'([^']+)',\s*short:\s*'([^']+)'", m.group(1))
        self.assertEqual([r[1] for r in rows],
                         ["现状", "扫描设备", "桥接设置", "巴法云主题", "参数设置"])
        self.assertEqual([r[2] for r in rows], ["现状", "扫描", "桥接", "巴法云", "参数"])
        self.assertEqual([r[0] for r in rows],
                         ["overview", "scan", "bridges", "bemfa", "settings"])
        # settings 路由来自 NAV id（'#/' + id），不在源码里写成字面量
        for r in ("#/overview", "#/scan", "#/bridges", "#/bemfa"):
            self.assertTrue(r in PAGE, f"missing route literal {r}")

    def test_contract_anchor_texts(self):
        for text in ("保存并重写 config.yaml？",
                     "YAML 注释与原有排版会丢失。旧文件会备份为 config.yaml.bak。保存后需重启容器生效。",
                     "已保存 config.yaml，并备份为 config.yaml.bak。重启容器后生效。",
                     "配置已被其他页面修改，你的更改未保存。",
                     "config.yaml 当前不可写：请把 docker-compose.yml 的 ./config:/config:ro 改成 :rw 后重建容器。",
                     "尚未扫描", "部分结果", "扫描失败", "已从扫描带入",
                     "网关无响应，或返回内容无法识别。请检查参数设置里的 gateway.host。",
                     "只读扫描：不修改配置，不会发起 Zigbee 配网，也不会扫描 KNX 总线。",
                     "立即刷新", "回到最新", "还没有设备"):
            self.assertIn(text, PAGE, text)

    def test_accessibility_markers_present(self):
        self.assertIn('aria-live="polite"', PAGE)
        self.assertIn('role="dialog" aria-modal="true"', PAGE)
        self.assertIn('@media (prefers-reduced-motion: reduce)', PAGE)
        # icon-only 刷新按钮必须有 aria-label
        self.assertIn('aria-label="立即刷新"', PAGE)
        self.assertIn(":focus-visible", PAGE)


class JsSyntaxTests(unittest.TestCase):
    JSC_CANDIDATES = (
        "/System/Library/Frameworks/JavaScriptCore.framework/Versions/A/Helpers/jsc",
        "/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc",
    )

    def _jsc(self):
        w = shutil.which("jsc")
        if w:
            return w
        for p in self.JSC_CANDIDATES:
            if os.path.exists(p):
                return p
        return None

    def test_script_block_exists_once(self):
        self.assertEqual(PAGE.count("<script"), 1)
        self.assertEqual(PAGE.count("</script>"), 1)
        self.assertGreater(len(script_text()), 10000)

    def test_js_syntax_parses_with_jsc(self):
        jsc = self._jsc()
        if not jsc:
            self.skipTest("本机没有 JavaScriptCore 的 jsc 命令")
        src = script_text()
        with tempfile.TemporaryDirectory(prefix="zsh-js-syntax-") as d:
            js = os.path.join(d, "page.js")
            checker = os.path.join(d, "check.js")
            with open(js, "w", encoding="utf-8") as f:
                f.write(src)
            with open(checker, "w", encoding="utf-8") as f:
                f.write("try {\n"
                        "  new Function(readFile(" + json.dumps(js) + "));\n"
                        "  print('JS_SYNTAX_OK');\n"
                        "} catch (e) {\n"
                        "  print('JS_SYNTAX_ERR: ' + e);\n"
                        "  quit(1);\n"
                        "}\n")
            proc = subprocess.run([jsc, checker], capture_output=True, text=True,
                                  timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("JS_SYNTAX_OK", proc.stdout)

    def test_js_no_deprecated_dom_calls(self):
        src = script_text()
        for bad in ("document.write(", "eval(", "innerHTML = data"):
            self.assertNotIn(bad, src)


if __name__ == "__main__":
    unittest.main()
