#!/usr/bin/env python3
"""
Build the static Paradise crest assets.

Outputs:
  static/crest.svg        gold P-monogram crest (favicon, lock page, receipts, Qt)
  paradise_icon.png       256 px desktop/app icon for the PySide6 POS

The crest geometry mirrors crestSVG() in static/brand.js (the animated web version).
If you change one, change the other.

Usage:  python3 tools/build_brand_assets.py
"""

import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARCH_OUTER = "M42 228V140A66 66 0 1 1 158 140V228Z"
P_PATH = ("M66 64H114C142 64 158 80 158 102C158 124 142 140 114 140H98V166C98 170 101 172 106 172H112V178H66"
          "V172H72C77 172 80 170 80 166V76C80 72 77 70 72 70H66Z M98 76V128H112C130 128 139 118 139 102C139 86 130 76 112 76Z")


def laurel():
    p0, c, p1 = (98, 212), (70, 214), (60, 186)
    leaves = []
    for i in range(6):
        u = 0.16 + i * 0.155
        x = (1 - u) ** 2 * p0[0] + 2 * (1 - u) * u * c[0] + u * u * p1[0]
        y = (1 - u) ** 2 * p0[1] + 2 * (1 - u) * u * c[1] + u * u * p1[1]
        dx = 2 * (1 - u) * (c[0] - p0[0]) + 2 * u * (p1[0] - c[0])
        dy = 2 * (1 - u) * (c[1] - p0[1]) + 2 * u * (p1[1] - c[1])
        ln = math.hypot(dx, dy) or 1
        side = 1 if i % 2 else -1
        cx = x + (-dy / ln) * side * 3.2
        cy = y + (dx / ln) * side * 3.2
        ang = math.degrees(math.atan2(dy, dx)) + side * 34
        leaves.append(f'<ellipse cx="{cx:.1f}" cy="{cy:.1f}" rx="5.4" ry="2.1" transform="rotate({ang:.1f} {cx:.1f} {cy:.1f})"/>')
    stem = f"M{p0[0]} {p0[1]}Q{c[0]} {c[1]} {p1[0]} {p1[1]}"
    return stem, "".join(leaves)


def crest_svg() -> str:
    stem, leaves = laurel()
    mirror = 'transform="translate(200 0) scale(-1 1)"'
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 240" width="200" height="240">
  <title>Paradise Restaurant Tlemcen</title>
  <defs>
    <linearGradient id="gold" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#f6e7bb"/><stop offset=".22" stop-color="#d4b06a"/><stop offset=".46" stop-color="#9c7a38"/>
      <stop offset=".64" stop-color="#ead08f"/><stop offset=".82" stop-color="#b8924a"/><stop offset="1" stop-color="#f3dfa6"/>
    </linearGradient>
    <radialGradient id="em" cx="100" cy="125" r="110" gradientUnits="userSpaceOnUse">
      <stop offset="0" stop-color="#2c4d42"/><stop offset=".55" stop-color="#182420"/><stop offset="1" stop-color="#0e1513"/>
    </radialGradient>
  </defs>
  <path d="{ARCH_OUTER}" fill="url(#em)"/>
  <g fill="none" stroke="url(#gold)" stroke-linecap="round">
    <path d="{ARCH_OUTER}" stroke-width="3.2"/>
    <path d="M48 220V141A60.5 60.5 0 1 1 152 141V220" stroke-width="1.6" stroke-dasharray="0 5.2"/>
    <path d="M54 220V142A55 55 0 1 1 146 142V220" stroke-width="1.2" stroke-opacity=".8"/>
    <path d="M28 229H172" stroke-width="2.6"/>
    <path d="M38 235H162" stroke-width="1"/>
    <path d="{stem}" stroke-width="1.3"/>
    <path d="{stem}" stroke-width="1.3" {mirror}/>
  </g>
  <g fill="url(#gold)">
    {leaves}<g {mirror}>{leaves}</g>
    <path d="M93 17H107V31H93Z"/><path d="M100 14.1L109.9 24L100 33.9L90.1 24Z"/>
    <circle cx="100" cy="24" r="2.6" fill="#0e1513"/>
    <circle cx="78" cy="31" r="1.8"/><circle cx="122" cy="31" r="1.8"/>
  </g>
  <g transform="translate(100 124) scale(.66) translate(-112 -121)">
    <path d="{P_PATH}" fill-rule="evenodd" fill="#050908" opacity=".75" transform="translate(0 2.6)"/>
    <path d="{P_PATH}" fill-rule="evenodd" fill="url(#gold)"/>
    <path d="{P_PATH}" fill="none" stroke="#f6e7bb" stroke-width="1.5" stroke-opacity=".55"/>
  </g>
</svg>
"""


def render_icon(svg_path: str, out_png: str, size: int = 256) -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPainterPath, QPen, QRadialGradient
    from PySide6.QtSvg import QSvgRenderer

    _app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    img = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    tile = QPainterPath()
    tile.addRoundedRect(QRectF(4, 4, size - 8, size - 8), size * 0.2, size * 0.2)
    grad = QRadialGradient(size / 2, size * 0.4, size * 0.75)
    grad.setColorAt(0, QColor("#22413a"))
    grad.setColorAt(1, QColor("#0e1513"))
    p.fillPath(tile, grad)
    p.setPen(QPen(QColor("#d4b06a"), size / 85))
    p.drawPath(tile)
    renderer = QSvgRenderer(svg_path)
    h = size * 0.80
    w = h * 200 / 240
    renderer.render(p, QRectF((size - w) / 2, (size - h) / 2, w, h))
    p.end()
    img.save(out_png)


def main():
    svg_path = os.path.join(ROOT, "static", "crest.svg")
    with open(svg_path, "w", encoding="utf-8") as f:
        f.write(crest_svg())
    print("wrote", os.path.relpath(svg_path, ROOT))
    icon = os.path.join(ROOT, "paradise_icon.png")
    render_icon(svg_path, icon)
    print("wrote", os.path.relpath(icon, ROOT))


if __name__ == "__main__":
    main()
