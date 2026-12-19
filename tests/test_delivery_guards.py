"""配套改动守卫：compose config 可写、.gitignore 备份、README 新接口、依赖没加。"""
from __future__ import annotations

import os
import re
import unittest

from tests.support import ROOT


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


class DeliveryGuardTests(unittest.TestCase):
    def test_compose_config_is_writable(self):
        text = read("docker-compose.yml")
        lines = [ln.strip() for ln in text.splitlines()
                 if ln.strip() and not ln.strip().startswith("#")]
        self.assertTrue(any(ln == "- ./config:/config" for ln in lines), lines)
        self.assertFalse(any(re.search(r"\./config:/config:ro\b", ln) for ln in lines))
        # 不要整段 :ro 仍挂在 zsh-bridge 上
        self.assertNotIn("./config:/config:ro", text)

    def test_gitignore_covers_backup_and_tmp(self):
        lines = {ln.strip() for ln in read(".gitignore").splitlines() if ln.strip()}
        self.assertIn("config/config.yaml", lines)
        self.assertIn("config/secrets.env", lines)
        self.assertIn("config/config.yaml.bak", lines)
        self.assertIn("config/.config.yaml.*", lines)

    def test_readme_documents_new_endpoints_and_save_behavior(self):
        text = read("README.md")
        for needle in ("/api/scan", "/api/config", "config.yaml.bak",
                       "重启容器生效", "./config:/config", "shadowed",
                       "#/scan", "#/bridges", "#/bemfa", "#/settings"):
            self.assertIn(needle, text, needle)

    def test_no_new_python_dependencies(self):
        reqs = [ln.strip() for ln in read("requirements.txt").splitlines()
                if ln.strip() and not ln.strip().startswith("#")]
        names = {re.split(r"[<>=!~ ]", r, 1)[0].lower() for r in reqs}
        self.assertEqual(names, {"paho-mqtt", "requests", "tinytuya",
                                 "pyyaml", "cryptography"})

    def test_main_wires_config_dir_and_tuya_by_local_key(self):
        text = read("zsh_bridge/__main__.py")
        self.assertIn("config_dir=config_dir", text)
        self.assertIn('if sec["gw_local_key"]', text)
        self.assertIn("TuyaLocal(", text)


if __name__ == "__main__":
    unittest.main()
