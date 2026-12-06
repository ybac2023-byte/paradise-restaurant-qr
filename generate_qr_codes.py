#!/usr/bin/env python3
"""
Generate the signed QR cards for Paradise Restaurant Tlemcen: Table 01 … Table 32
plus card 33 « ACCÈS CAISSIER ».

Table cards encode each table's unique signed URL:
    https://paradise-restaurant-qr.onrender.com/table/<N>/<token>
Card 33 logs a phone into the cashier app:
    https://paradise-restaurant-qr.onrender.com/cashier?key=<PARADISE_STAFF_KEY>

Outputs (all gitignored: they contain the live table tokens and the staff key; the repo is public):
    paradise_qr_codes.pdf                  ONE file: 33 cards, A4, 4 per page, cut guides
    paradise_qr_codes.html                 ONE self-contained printable page with the same 33 cards
    qr_codes/table_01.png … table_32.png   105 × 148.5 mm table cards at 300 dpi (needs PySide6)

The PDF and HTML come from qr_sheet.py, the same code the server uses for the protected
/cashier/qr-sheet page, so they need only qrcode + reportlab (no PySide6).

The tokens come from table_secrets.json (or PARADISE_QR_SECRET), so run this on the
machine whose secret matches the server's PARADISE_QR_SECRET (and pass --staff-key, or set
PARADISE_STAFF_KEY, when the server's staff key differs from the local one).

Usage:
    python3 generate_qr_codes.py                    # 33-card PDF + HTML (+ PNG cards if PySide6)
    python3 generate_qr_codes.py --tables 3         # re-render table 3's PNG, rebuild the sheet
    python3 generate_qr_codes.py --base-url http://192.168.1.20:8000
"""

from __future__ import annotations

import argparse
import html
import os
import sys

import qrcode

import qr_sheet
import table_security as ts

try:  # PySide6 renders the 300 dpi PNG cards (POS preview / single-card print) only.
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import (
        QBrush, QColor, QFont, QFontDatabase, QGuiApplication, QImage, QLinearGradient,
        QPainter, QPainterPath, QPen, QRadialGradient,
    )
    from PySide6.QtSvg import QSvgRenderer
    HAVE_QT = True
except ImportError:
    HAVE_QT = False

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(BASE_DIR, "qr_codes")
PDF_PATH = os.path.join(BASE_DIR, "paradise_qr_codes.pdf")
HTML_PATH = os.path.join(BASE_DIR, "paradise_qr_codes.html")
CREST_SVG = os.path.join(BASE_DIR, "static", "crest.svg")
FONT_DIR = os.path.join(BASE_DIR, "assets", "fonts")

CARD_W, CARD_H = 1240, 1754          # 105 × 148.5 mm @ 300 dpi (an A4 quarter)
OBSIDIAN, OBSIDIAN_2, EMERALD = "#0e1513", "#141e1b", "#182420"
GOLD, GOLD_2, CREAM, BRONZE = "#d4b06a", "#ebd094", "#f4f1ea", "#4a3410"

_fonts: dict[str, str] = {}


def ensure_app():
    if not HAVE_QT:
        raise RuntimeError("PySide6 est requis pour les cartes PNG (pip install PySide6)")
    app = QGuiApplication.instance()
    if app is None:
        # Standalone run (no POS window): render without a display.
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        app = QGuiApplication(sys.argv[:1])
    if not _fonts:
        for fname in sorted(os.listdir(FONT_DIR)) if os.path.isdir(FONT_DIR) else []:
            if fname.lower().endswith(".ttf"):
                fid = QFontDatabase.addApplicationFont(os.path.join(FONT_DIR, fname))
                fams = QFontDatabase.applicationFontFamilies(fid) if fid >= 0 else []
                if fams:
                    _fonts[fname.split("-")[0].split(".")[0]] = fams[0]
        _fonts.setdefault("Cinzel", "DejaVu Serif")
        _fonts.setdefault("Amiri", "Noto Naskh Arabic")
        _fonts.setdefault("CormorantGaramond", "DejaVu Serif")
    return app


def _font(key: str, px: float, bold: bool = False, italic: bool = False, spacing: float = 0.0) -> QFont:
    f = QFont(_fonts.get(key, "DejaVu Serif"))
    f.setPixelSize(int(px))
    f.setBold(bold)
    f.setItalic(italic)
    if spacing:
        # Cards are 300 dpi images and Qt applies absolute spacing in points: convert from px.
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing * 72 / 300)
    return f


def _gold_gradient(rect: QRectF, vertical: bool = False) -> QLinearGradient:
    g = QLinearGradient(rect.topLeft(), rect.bottomLeft() if vertical else rect.bottomRight())
    for pos, col in ((0, "#f6e7bb"), (0.25, GOLD), (0.5, "#9c7a38"), (0.72, GOLD_2), (1, "#b8924a")):
        g.setColorAt(pos, QColor(col))
    return g


def _text(p: QPainter, rect: QRectF, text: str, font: QFont, brush):
    """Draw centred text filled with a brush (supports gradients) via a path."""
    path = QPainterPath()
    path.addText(QPointF(0, 0), font, text)
    br = path.boundingRect()
    path.translate(rect.center().x() - br.center().x(), rect.center().y() - br.center().y())
    p.fillPath(path, brush)


def _engraved(p: QPainter, rect: QRectF, text: str, font: QFont):
    p.setFont(font)
    p.setPen(QColor(255, 238, 195, 190))
    p.drawText(rect.translated(0, 2), int(Qt.AlignmentFlag.AlignCenter), text)
    p.setPen(QColor(70, 48, 12, 110))
    p.drawText(rect.translated(0, -1.5), int(Qt.AlignmentFlag.AlignCenter), text)
    p.setPen(QColor(BRONZE))
    p.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), text)


def _diamond(p: QPainter, c: QPointF, r: float, brush):
    path = QPainterPath()
    path.moveTo(c.x(), c.y() - r)
    path.lineTo(c.x() + r, c.y())
    path.lineTo(c.x(), c.y() + r)
    path.lineTo(c.x() - r, c.y())
    path.closeSubpath()
    p.fillPath(path, brush)


def render_card(table: int, url: str) -> QImage:
    ensure_app()
    img = QImage(CARD_W, CARD_H, QImage.Format.Format_ARGB32_Premultiplied)
    img.setDotsPerMeterX(11811)  # 300 dpi
    img.setDotsPerMeterY(11811)
    img.fill(QColor(OBSIDIAN))
    p = QPainter(img)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    W, H = CARD_W, CARD_H

    # Background: emerald spotlight on obsidian + fine brushed lines
    bg = QRadialGradient(W / 2, H * 0.28, H * 0.75)
    bg.setColorAt(0, QColor("#24443a"))
    bg.setColorAt(0.45, QColor(EMERALD))
    bg.setColorAt(1, QColor(OBSIDIAN))
    p.fillRect(QRectF(0, 0, W, H), bg)
    p.setPen(QPen(QColor(212, 176, 106, 9), 1))
    for y in range(0, H, 6):
        p.drawLine(0, y, W, y)

    # Gold frame
    frame = QRectF(44, 44, W - 88, H - 88)
    p.setPen(QPen(QBrush(_gold_gradient(frame)), 6))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(frame, 36, 36)
    p.setPen(QPen(QColor(212, 176, 106, 110), 2))
    p.drawRoundedRect(frame.adjusted(18, 18, -18, -18), 24, 24)
    gold_brush = QBrush(_gold_gradient(frame))
    for cx, cy in ((frame.left() + 18, frame.top() + 18), (frame.right() - 18, frame.top() + 18),
                   (frame.left() + 18, frame.bottom() - 18), (frame.right() - 18, frame.bottom() - 18)):
        _diamond(p, QPointF(cx, cy), 13, gold_brush)

    # Crest
    crest_h = 300
    crest_w = crest_h * 200 / 240
    QSvgRenderer(CREST_SVG).render(p, QRectF((W - crest_w) / 2, 104, crest_w, crest_h))

    # Wordmark
    _text(p, QRectF(0, 420, W, 120), "PARADISE", _font("Cinzel", 112, bold=True, spacing=22),
          QBrush(_gold_gradient(QRectF(0, 425, W, 110), vertical=True)))
    rule_y = 560
    p.setPen(QPen(QColor(GOLD), 2))
    p.drawLine(QPointF(W / 2 - 330, rule_y), QPointF(W / 2 - 28, rule_y))
    p.drawLine(QPointF(W / 2 + 28, rule_y), QPointF(W / 2 + 330, rule_y))
    _diamond(p, QPointF(W / 2, rule_y), 11, gold_brush)
    p.setFont(_font("Cinzel", 34, spacing=12))
    p.setPen(QColor("#e9dcc0"))
    p.drawText(QRectF(0, 578, W, 48), int(Qt.AlignmentFlag.AlignCenter), "RESTAURANT · TLEMCEN")

    # Engraved VIP table plaque
    plaque = QRectF((W - 620) / 2, 656, 620, 160)
    path = QPainterPath()
    path.addRoundedRect(plaque, 30, 30)
    p.fillPath(path, QBrush(_gold_gradient(plaque)))
    p.setPen(QPen(QColor(255, 248, 225, 150), 2))
    p.drawLine(QPointF(plaque.left() + 30, plaque.top() + 2), QPointF(plaque.right() - 30, plaque.top() + 2))
    p.setPen(QPen(QColor(90, 64, 24, 140), 2))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(plaque.adjusted(12, 12, -12, -12), 20, 20)
    _engraved(p, QRectF(plaque.left(), plaque.top() + 18, plaque.width(), 36), "—   VIP   —", _font("Cinzel", 28, bold=True, spacing=10))
    _engraved(p, QRectF(plaque.left(), plaque.top() + 52, plaque.width(), 92), f"TABLE N° {table:02d}", _font("Cinzel", 70, bold=True, spacing=4))

    # QR panel (dark modules on cream: maximum scan reliability)
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_Q, border=4, box_size=1)
    qr.add_data(url)
    qr.make(fit=True)
    matrix = qr.get_matrix()
    n = len(matrix)
    panel = QRectF((W - 600) / 2, 852, 600, 600)
    ppath = QPainterPath()
    ppath.addRoundedRect(panel, 34, 34)
    p.fillPath(ppath, QColor(CREAM))
    p.setPen(QPen(QBrush(_gold_gradient(panel)), 5))
    p.drawPath(ppath)
    cell = (panel.width() - 24) / n
    ox, oy = panel.left() + 12, panel.top() + 12
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(OBSIDIAN))
    for r, row in enumerate(matrix):
        for c, on in enumerate(row):
            if on:
                p.drawRect(QRectF(ox + c * cell, oy + r * cell, cell + 0.6, cell + 0.6))

    # Call to action (FR / EN / AR)
    p.setPen(QColor(CREAM))
    p.setFont(_font("CormorantGaramond", 50, italic=True))
    p.drawText(QRectF(0, 1470, W, 62), int(Qt.AlignmentFlag.AlignCenter), "Scannez pour commander · Scan to order")
    p.setFont(_font("Amiri", 44, bold=True))
    p.setPen(QColor(GOLD_2))
    p.drawText(QRectF(0, 1534, W, 64), int(Qt.AlignmentFlag.AlignCenter), "امسح الرمز للطلب من طاولتك")
    p.setFont(_font("Cinzel", 24, spacing=4))
    p.setPen(QColor(244, 241, 234, 120))
    p.drawText(QRectF(0, 1612, W, 40), int(Qt.AlignmentFlag.AlignCenter), f"QR SIGNÉ · RÉSERVÉ À LA TABLE {table:02d}")
    p.end()
    return img


def card_path(table: int) -> str:
    return os.path.join(OUT_DIR, f"table_{table:02d}.png")


def save_card(table: int, base_url: str | None = None) -> str:
    os.makedirs(OUT_DIR, exist_ok=True)
    path = card_path(table)
    render_card(table, ts.table_url(table, base_url)).save(path, "PNG")
    return path


def build_pdf(tables: list[int] | None = None, base_url: str | None = None, staff_key: str | None = None) -> str:
    """ONE PDF with every table card + card 33 « ACCÈS CAISSIER » (A4, 4 cards per page)."""
    with open(PDF_PATH, "wb") as f:
        f.write(qr_sheet.build_pdf(base_url, staff_key, tables=tables))
    _private(PDF_PATH)
    return PDF_PATH


def build_html(tables: list[int] | None = None, base_url: str | None = None, staff_key: str | None = None) -> str:
    """ONE self-contained printable HTML page with the same cards (vector QR codes)."""
    with open(HTML_PATH, "w", encoding="utf-8") as f:
        f.write(qr_sheet.build_html(base_url, staff_key, tables=tables))
    _private(HTML_PATH)
    return HTML_PATH


def _private(path: str) -> None:
    try:
        os.chmod(path, 0o600)  # holds live table tokens and the staff key
    except OSError:
        pass


def parse_tables(spec: str | None) -> list[int]:
    if not spec:
        return list(range(ts.TABLE_MIN, ts.TABLE_MAX + 1))
    out: set[int] = set()
    for part in spec.split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-", 1)
            out.update(range(int(a), int(b) + 1))
        elif part:
            out.add(int(part))
    bad = [t for t in out if not ts.is_valid_table(t)]
    if bad:
        raise SystemExit(f"Tables hors plage {ts.TABLE_MIN}-{ts.TABLE_MAX}: {bad}")
    return sorted(out)


def main() -> None:
    ap = argparse.ArgumentParser(description="Génère les 33 cartes QR Paradise (tables 1-32 + accès caissier).")
    ap.add_argument("--base-url", default=None, help=f"URL publique (défaut : {ts.PUBLIC_BASE_URL})")
    ap.add_argument("--tables", default=None, help="cartes PNG à re-rendre, ex. 3 ou 1-8,12 (défaut : 1-32)")
    ap.add_argument("--staff-key", default=None, help="clé du personnel du serveur (défaut : PARADISE_STAFF_KEY / table_secrets.json)")
    ap.add_argument("--no-png", action="store_true", help="ne pas rendre les cartes PNG individuelles")
    args = ap.parse_args()

    tables = parse_tables(args.tables)
    if args.no_png:
        pass
    elif HAVE_QT:
        ensure_app()
        for t in tables:
            print("card", os.path.relpath(save_card(t, args.base_url), BASE_DIR))
    else:
        print("PySide6 absent : cartes PNG ignorées (le PDF et le HTML sont complets).")
    all_tables = list(range(ts.TABLE_MIN, ts.TABLE_MAX + 1))
    print("pdf ", os.path.relpath(build_pdf(all_tables, args.base_url, args.staff_key), BASE_DIR),
          f"({len(all_tables)} tables + carte caissier)")
    print("html", os.path.relpath(build_html(all_tables, args.base_url, args.staff_key), BASE_DIR))
    if ts.secret_source() == "generated":
        print("ATTENTION : secret QR généré à l'instant : ces QR ne correspondront pas au serveur.")


if __name__ == "__main__":
    main()
