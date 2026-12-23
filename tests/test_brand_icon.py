"""Brand assets: HA 2026.8 本地 brand/ 目录（icon.png / icon@2x.png）。"""
from __future__ import annotations

import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BRAND = ROOT / "custom_components" / "zsh_bridge" / "brand"


def _png_size(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    w, h = struct.unpack(">II", data[16:24])
    return w, h


def test_brand_icons_exist_and_are_square_png():
    icon = BRAND / "icon.png"
    icon2x = BRAND / "icon@2x.png"
    assert icon.is_file() and icon2x.is_file()
    assert _png_size(icon) == (256, 256)
    assert _png_size(icon2x) == (512, 512)


def test_brand_dir_is_ha_branding_marker():
    # HA loader: Integration.has_branding == "brand" in top-level files
    assert BRAND.is_dir() and (BRAND / "icon.png").is_file()
