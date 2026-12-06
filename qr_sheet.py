"""
One printable sheet with every Paradise QR card: Table 01 … Table 32 + card 33 "ACCÈS CAISSIER".

Pure Python (qrcode + reportlab, no PySide6), so it runs both on Render — served by
main.py at /cashier/qr-sheet (HTML) and /cashier/qr-sheet.pdf — and on the cashier PC
through generate_qr_codes.py.

* Table cards encode the signed URL  <base>/table/<N>/<token>  (PARADISE_QR_SECRET).
* Card 33 encodes  <base>/cashier?key=<PARADISE_STAFF_KEY>: scanning it logs a phone
  into the cashier app. It is a password: keep it out of the dining room.

The output contains live secrets: never commit it (the GitHub repo is public).
"""

from __future__ import annotations

import base64
import html
import io
import os
from urllib.parse import quote

import qrcode

import table_security as ts

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CREST_SVG = os.path.join(BASE_DIR, "static", "crest.svg")
ICON_PNG = os.path.join(BASE_DIR, "paradise_icon.png")
FONT_DIR = os.path.join(BASE_DIR, "assets", "fonts")

OBSIDIAN, EMERALD = "#0e1513", "#182420"
GOLD, GOLD_2, CREAM, BRONZE = "#d4b06a", "#ebd094", "#f4f1ea", "#4a3410"

CASHIER_CARD_NO = 33
SHEET_TITLE = "Paradise — QR codes Tables 1-32 + Caisse (CONFIDENTIEL)"
DOWNLOAD_LABEL = "Download / Print All QR Codes (Tables 1-32 + Cashier)"

AR_TABLE = "امسح الرمز للطلب من طاولتك"
AR_CASHIER = "خاص بالموظفين"
# The same phrases pre-shaped for the PDF (Arabic presentation forms, visual order):
# reportlab does not shape Arabic. Generated with arabic_reshaper + python-bidi get_display.
_AR_TABLE_PDF = ("ﻚﺘﻟﻭﺎﻃ ﻦﻣ ﺐﻠﻄﻠﻟ "
                 "ﺰﻣﺮﻟﺍ ﺢﺴﻣﺍ")
_AR_CASHIER_PDF = "ﻦﻴﻔﻇﻮﻤﻟﺎﺑ ﺹﺎﺧ"


# ------------------------------------------------------------------ card data
def cashier_url(base_url: str | None = None, staff_key: str | None = None) -> str:
    key = staff_key or ts.staff_key()
    return f"{(base_url or ts.PUBLIC_BASE_URL).rstrip('/')}/cashier?key={quote(key, safe='')}"


def cards(base_url: str | None = None, staff_key: str | None = None,
          tables: list[int] | None = None) -> list[dict]:
    """The 33 cards in print order: tables 1-32, then the cashier card."""
    tables = tables or list(range(ts.TABLE_MIN, ts.TABLE_MAX + 1))
    out = [{"kind": "table", "no": t, "label": f"TABLE N° {t:02d}", "url": ts.table_url(t, base_url)}
           for t in tables]
    out.append({"kind": "cashier", "no": CASHIER_CARD_NO, "label": "ACCÈS CAISSIER",
                "url": cashier_url(base_url, staff_key)})
    return out


def qr_matrix(url: str) -> list[list[bool]]:
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_Q, border=0, box_size=1)
    qr.add_data(url)
    qr.make(fit=True)
    return qr.get_matrix()


def _runs(matrix):
    """Horizontal runs of dark modules: (row, col, length)."""
    for r, row in enumerate(matrix):
        c, n = 0, len(row)
        while c < n:
            if row[c]:
                start = c
                while c < n and row[c]:
                    c += 1
                yield r, start, c - start
            else:
                c += 1


def qr_svg(url: str) -> str:
    m = qr_matrix(url)
    n = len(m)
    d = "".join(f"M{c} {r}h{ln}v1h-{ln}z" for r, c, ln in _runs(m))
    return (f'<svg class="qr" viewBox="-2 -2 {n + 4} {n + 4}" shape-rendering="crispEdges" '
            f'xmlns="http://www.w3.org/2000/svg" role="img" aria-label="QR">'
            f'<rect x="-2" y="-2" width="{n + 4}" height="{n + 4}" fill="{CREAM}"/>'
            f'<path d="{d}" fill="{OBSIDIAN}"/></svg>')


def _crest_data_uri() -> str:
    try:
        with open(CREST_SVG, "rb") as f:
            return "data:image/svg+xml;base64," + base64.b64encode(f.read()).decode()
    except OSError:
        return ""


# ------------------------------------------------------------------ HTML
def build_html(base_url: str | None = None, staff_key: str | None = None, *,
               tables: list[int] | None = None, pdf_href: str | None = None,
               html_href: str | None = None, show_toolbar: bool = True) -> str:
    """One self-contained printable HTML page with all the cards (vector QR codes)."""
    crest = _crest_data_uri()
    crest_img = f'<img class="crest" src="{crest}" alt="" />' if crest else ""
    blocks = []
    for c in cards(base_url, staff_key, tables):
        cashier = c["kind"] == "cashier"
        top = "PERSONNEL · STAFF" if cashier else "—&nbsp; VIP &nbsp;—"
        cta = ("Scannez pour ouvrir la caisse · Scan to open the POS" if cashier
               else "Scannez pour commander · Scan to order")
        foot = ("CONFIDENTIEL · NE PAS AFFICHER EN SALLE" if cashier
                else f"QR SIGNÉ · RÉSERVÉ À LA TABLE {c['no']:02d}")
        blocks.append(f"""    <figure class="card{' cashier' if cashier else ''}" data-no="{c['no']}">
      <div class="frame">
        {crest_img}
        <div class="word">PARADISE</div>
        <div class="rule"><i></i></div>
        <div class="sub">RESTAURANT · TLEMCEN</div>
        <div class="plaque"><small>{top}</small><b>{html.escape(c['label'])}</b></div>
        <div class="qrbox">{qr_svg(c['url'])}</div>
        <p class="cta">{cta}</p>
        <p class="ar" dir="rtl" lang="ar">{AR_CASHIER if cashier else AR_TABLE}</p>
        <p class="foot">{foot}</p>
      </div>
      <figcaption>Carte {c['no']:02d} · <code>{html.escape(c['url'])}</code></figcaption>
    </figure>""")

    toolbar = ""
    if show_toolbar:
        pdf_btn = (f'<a class="btn primary" href="{html.escape(pdf_href)}" download="paradise_qr_codes.pdf">'
                   f'⬇ {DOWNLOAD_LABEL}</a>') if pdf_href else ""
        html_btn = (f'<a class="btn" href="{html.escape(html_href)}" download="paradise_qr_codes.html">'
                    'Fichier HTML</a>') if html_href else ""
        toolbar = f"""  <header class="toolbar">
    <div class="tb-title">
      <h1>PARADISE · QR CODES</h1>
      <p>33 cartes : Tables 01 → 32 + carte 33 « ACCÈS CAISSIER ». Confidentiel : chaque QR contient
      un lien signé, la carte 33 contient la clé du personnel. A4, 4 cartes par page.</p>
    </div>
    <div class="tb-actions">
      {pdf_btn or f'<button class="btn primary" onclick="window.print()">🖨 {DOWNLOAD_LABEL}</button>'}
      <button class="btn" onclick="window.print()">🖨 Imprimer</button>
      {html_btn}
      <a class="btn ghost" href="/cashier">← Caisse</a>
    </div>
  </header>"""

    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <meta name="robots" content="noindex, nofollow" />
  <meta name="referrer" content="no-referrer" />
  <meta name="theme-color" content="{OBSIDIAN}" />
  <title>{SHEET_TITLE}</title>
  <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Amiri:wght@700&family=Cinzel:wght@500;700&family=Cormorant+Garamond:ital,wght@1,600&display=swap" />
  <style>
    @page {{ size: A4; margin: 0; }}
    * {{ box-sizing: border-box; }}
    html, body {{ margin: 0; background: {OBSIDIAN}; color: {CREAM}; font-family: system-ui, sans-serif;
      -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
    .toolbar {{ position: sticky; top: 0; z-index: 5; display: flex; flex-wrap: wrap; gap: 12px 18px;
      align-items: center; justify-content: space-between; padding: 14px 18px;
      background: rgba(14,21,19,.95); backdrop-filter: blur(10px); border-bottom: 1px solid rgba(212,176,106,.35); }}
    .tb-title h1 {{ margin: 0; color: {GOLD}; font: 700 18px Cinzel, Georgia, serif; letter-spacing: .14em; }}
    .tb-title p {{ margin: 4px 0 0; max-width: 640px; font-size: 12.5px; line-height: 1.45; color: rgba(244,241,234,.7); }}
    .tb-actions {{ display: flex; flex-wrap: wrap; gap: 10px; }}
    .btn {{ display: inline-flex; align-items: center; justify-content: center; min-height: 48px; padding: 0 18px;
      border-radius: 14px; border: 1px solid rgba(212,176,106,.45); background: #182420; color: {CREAM};
      font: 700 14px system-ui, sans-serif; text-decoration: none; cursor: pointer; }}
    .btn.primary {{ background: linear-gradient(135deg, #f6e7bb, {GOLD} 45%, #b8924a); color: {OBSIDIAN}; border: 0;
      box-shadow: 0 8px 24px rgba(212,176,106,.25); }}
    .btn.ghost {{ background: transparent; }}
    .sheet {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 18px; padding: 18px; }}
    .card {{ margin: 0; break-inside: avoid; }}
    .frame {{ position: relative; aspect-ratio: 105 / 148.5; border-radius: 16px; padding: 6% 7% 4%;
      display: flex; flex-direction: column; align-items: center; text-align: center;
      background: radial-gradient(120% 75% at 50% 26%, #24443a 0%, {EMERALD} 45%, {OBSIDIAN} 100%);
      border: 2px solid {GOLD}; box-shadow: inset 0 0 0 7px {OBSIDIAN}, inset 0 0 0 8px rgba(212,176,106,.45);
      container-type: inline-size; overflow: hidden; }}
    .crest {{ width: 20cqw; height: auto; margin-top: 1cqw; }}
    .word {{ font: 700 9.4cqw Cinzel, Georgia, serif; letter-spacing: .2em; margin: 2cqw 0 0 .2em;
      background: linear-gradient(180deg, #f8ebc4, {GOLD} 45%, #a8833f 56%, #ecd59b);
      -webkit-background-clip: text; background-clip: text; color: transparent; }}
    .rule {{ position: relative; width: 56cqw; height: 1px; background: {GOLD}; margin: 1.8cqw 0 2.6cqw; }}
    .rule i {{ position: absolute; left: 50%; top: 50%; width: 2.2cqw; height: 2.2cqw; background: {GOLD};
      transform: translate(-50%, -50%) rotate(45deg); box-shadow: 0 0 0 .8cqw {EMERALD}; }}
    .sub {{ font: 500 2.9cqw Cinzel, Georgia, serif; letter-spacing: .3em; color: #e9dcc0; }}
    .plaque {{ margin-top: 3cqw; width: 54cqw; padding: 1.4cqw 0 1.6cqw; border-radius: 2.6cqw; color: {BRONZE};
      background: linear-gradient(135deg, #f6e7bb, {GOLD} 25%, #9c7a38 50%, {GOLD_2} 72%, #b8924a);
      box-shadow: inset 0 0 0 1.1cqw transparent, inset 0 0 0 1.25cqw rgba(90,64,24,.45);
      text-shadow: 0 1px 0 rgba(255,238,195,.75); }}
    .plaque small {{ display: block; font: 700 2.3cqw Cinzel, Georgia, serif; letter-spacing: .25em; }}
    .plaque b {{ display: block; font: 700 5.8cqw Cinzel, Georgia, serif; letter-spacing: .06em; }}
    .cashier .plaque b {{ font-size: 5.2cqw; }}
    .qrbox {{ margin-top: 3cqw; width: 50cqw; padding: 1.6cqw; background: {CREAM}; border-radius: 3cqw;
      border: .45cqw solid {GOLD}; }}
    .qr {{ display: block; width: 100%; height: auto; }}
    .cta {{ margin: 2.4cqw 0 0; font: italic 600 4cqw 'Cormorant Garamond', Georgia, serif; color: {CREAM}; }}
    .ar {{ margin: .6cqw 0 0; font: 700 3.7cqw Amiri, 'Noto Naskh Arabic', serif; color: {GOLD_2}; }}
    .foot {{ margin: auto 0 0; font: 500 2cqw Cinzel, Georgia, serif; letter-spacing: .12em; color: rgba(244,241,234,.5); }}
    .cashier .frame {{ background: radial-gradient(120% 75% at 50% 26%, #3a2f17 0%, #1d1a12 45%, {OBSIDIAN} 100%); }}
    .cashier .foot {{ color: #f0b46a; }}
    figcaption {{ margin-top: 6px; font-size: 10.5px; color: rgba(244,241,234,.5); word-break: break-all; }}
    @media print {{
      html, body {{ background: #fff; }}
      .toolbar, figcaption {{ display: none !important; }}
      .sheet {{ display: grid; grid-template-columns: 105mm 105mm; grid-auto-rows: 148.5mm; gap: 0; padding: 0; }}
      .card {{ display: flex; align-items: center; justify-content: center; width: 105mm; height: 148.5mm;
        outline: .2mm dashed #bbb; outline-offset: -.1mm; }}
      .frame {{ width: 97mm; height: 137.5mm; aspect-ratio: auto; border-radius: 4mm; }}
      .card:nth-child(4n) {{ break-after: page; }}
    }}
  </style>
</head>
<body>
{toolbar}
  <main class="sheet">
{chr(10).join(blocks)}
  </main>
</body>
</html>
"""


# ------------------------------------------------------------------ PDF
_pdf_fonts: dict[str, str] = {}


def _register_fonts() -> dict[str, str]:
    if _pdf_fonts:
        return _pdf_fonts
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    wanted = {"serif": ("Cinzel.ttf", "Times-Bold"),
              "italic": ("CormorantGaramond-Italic.ttf", "Times-Italic"),
              "arabic": ("Amiri-Bold.ttf", None)}
    for key, (fname, fallback) in wanted.items():
        path = os.path.join(FONT_DIR, fname)
        try:
            name = "Paradise-" + key
            pdfmetrics.registerFont(TTFont(name, path))
            _pdf_fonts[key] = name
        except Exception:
            if fallback:
                _pdf_fonts[key] = fallback
    return _pdf_fonts


def _draw_card(cv, x: float, y: float, w: float, h: float, card: dict) -> None:
    cv.saveState()  # colours with alpha persist in the graphics state: isolate each card
    try:
        _draw_card_inner(cv, x, y, w, h, card)
    finally:
        cv.restoreState()


def _draw_card_inner(cv, x: float, y: float, w: float, h: float, card: dict) -> None:
    from reportlab.lib.colors import Color, HexColor
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfbase.pdfmetrics import stringWidth

    fonts = _register_fonts()
    cashier = card["kind"] == "cashier"
    s = w / 280.0  # design units: card is 280 × 396
    cx = x + w / 2

    def centred(text, font, size, ty, color, spacing=0.0):
        size *= s
        tw = stringWidth(text, font, size) + spacing * s * len(text)
        t = cv.beginText()
        t.setFont(font, size)
        t.setCharSpace(spacing * s)
        t.setFillColor(color)
        t.setTextOrigin(cx - tw / 2 + spacing * s / 2, y + h - ty * s)
        t.textOut(text)
        cv.drawText(t)

    def diamond(px, py, r, color):
        p = cv.beginPath()
        p.moveTo(px, py + r)
        p.lineTo(px + r, py)
        p.lineTo(px, py - r)
        p.lineTo(px - r, py)
        p.close()
        cv.setFillColor(color)
        cv.drawPath(p, stroke=0, fill=1)

    gold, gold2, cream = HexColor(GOLD), HexColor(GOLD_2), HexColor(CREAM)
    radius = 12 * s

    # Background spotlight, clipped to the rounded card
    cv.saveState()
    clip = cv.beginPath()
    clip.roundRect(x, y, w, h, radius)
    cv.clipPath(clip, stroke=0, fill=0)
    inner = HexColor("#3a2f17") if cashier else HexColor("#24443a")
    mid = HexColor("#1d1a12") if cashier else HexColor(EMERALD)
    cv.radialGradient(cx, y + h * 0.74, h * 0.75, (inner, mid, HexColor(OBSIDIAN)), (0, 0.45, 1), extend=True)
    cv.restoreState()

    # Gold frame
    cv.setStrokeColor(gold)
    cv.setLineWidth(1.6 * s)
    cv.roundRect(x, y, w, h, radius, stroke=1, fill=0)
    cv.setStrokeColor(Color(0.83, 0.69, 0.42, alpha=0.45))
    cv.setLineWidth(0.6 * s)
    cv.roundRect(x + 7 * s, y + 7 * s, w - 14 * s, h - 14 * s, radius * 0.7, stroke=1, fill=0)
    for dx, dy in ((7, 7), (273, 7), (7, 389), (273, 389)):
        diamond(x + dx * s, y + dy * s, 3.2 * s, gold)

    # Crest (the 256 px app icon)
    if os.path.exists(ICON_PNG):
        icon = 62 * s
        cv.drawImage(ImageReader(ICON_PNG), cx - icon / 2, y + h - (20 + 62) * s, icon, icon, mask="auto")

    centred("PARADISE", fonts["serif"], 27, 112, gold, spacing=5)
    cv.setStrokeColor(gold)
    cv.setLineWidth(0.6 * s)
    ry = y + h - 122 * s
    cv.line(cx - 80 * s, ry, cx - 8 * s, ry)
    cv.line(cx + 8 * s, ry, cx + 80 * s, ry)
    diamond(cx, ry, 3 * s, gold)
    centred("RESTAURANT · TLEMCEN", fonts["serif"], 8, 137, HexColor("#e9dcc0"), spacing=2.4)

    # Gold plaque
    pw, ph, ptop = 160 * s, 42 * s, 146
    px, py = cx - pw / 2, y + h - ptop * s - ph
    cv.saveState()
    pclip = cv.beginPath()
    pclip.roundRect(px, py, pw, ph, 8 * s)
    cv.clipPath(pclip, stroke=0, fill=0)
    cv.linearGradient(px, py + ph, px + pw, py,
                      (HexColor("#f6e7bb"), gold, HexColor("#9c7a38"), gold2, HexColor("#b8924a")),
                      (0, 0.25, 0.5, 0.72, 1), extend=True)
    cv.restoreState()
    cv.setStrokeColor(Color(0.35, 0.25, 0.09, alpha=0.5))
    cv.setLineWidth(0.5 * s)
    cv.roundRect(px + 3 * s, py + 3 * s, pw - 6 * s, ph - 6 * s, 5.5 * s, stroke=1, fill=0)
    bronze = HexColor(BRONZE)
    centred("PERSONNEL · STAFF" if cashier else "—   VIP   —", fonts["serif"], 6.5, ptop + 13, bronze, spacing=2)
    centred(card["label"], fonts["serif"], 15 if cashier else 17, ptop + 33, bronze, spacing=0.8)

    # QR panel: dark modules on cream
    m = qr_matrix(card["url"])
    n = len(m)
    qs, qtop = 150 * s, 198
    qx, qy = cx - qs / 2, y + h - qtop * s - qs
    cv.setFillColor(cream)
    cv.setStrokeColor(gold)
    cv.setLineWidth(1.2 * s)
    cv.roundRect(qx, qy, qs, qs, 9 * s, stroke=1, fill=1)
    pad = 8 * s
    cell = (qs - 2 * pad) / n
    cv.setFillColor(HexColor(OBSIDIAN))
    for r, c, ln in _runs(m):
        cv.rect(qx + pad + c * cell, qy + qs - pad - (r + 1) * cell, ln * cell + 0.05, cell + 0.05,
                stroke=0, fill=1)

    cta = "Scannez pour ouvrir la caisse · Scan to open the POS" if cashier else "Scannez pour commander · Scan to order"
    centred(cta, fonts["italic"], 10.5 if cashier else 12, 367 - 7, cream)
    if "arabic" in fonts:
        centred(_AR_CASHIER_PDF if cashier else _AR_TABLE_PDF, fonts["arabic"], 10.5, 380 - 4, gold2)
    foot = "CONFIDENTIEL · NE PAS AFFICHER EN SALLE" if cashier else f"QR SIGNÉ · RÉSERVÉ À LA TABLE {card['no']:02d}"
    centred(foot, fonts["serif"], 5.2, 389, HexColor("#f0b46a") if cashier else Color(0.96, 0.95, 0.92, alpha=0.55),
            spacing=1)


def build_pdf(base_url: str | None = None, staff_key: str | None = None, *,
              tables: list[int] | None = None) -> bytes:
    """A4 PDF, 4 cards per page (A4 quarters with dashed cut guides): 33 cards on 9 pages."""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    cv = canvas.Canvas(buf, pagesize=A4, pageCompression=1)
    cv.setTitle(SHEET_TITLE)
    cv.setAuthor("Paradise Restaurant Tlemcen")
    cv.setCreator("qr_sheet.py")
    page_w, page_h = A4
    qw, qh = page_w / 2, page_h / 2
    cw, ch = 97 * mm, 137.2 * mm  # printer-safe card inside each 105 × 148.5 mm quarter
    all_cards = cards(base_url, staff_key, tables)
    for i, card in enumerate(all_cards):
        slot = i % 4
        if slot == 0:
            if i:
                cv.showPage()
            cv.setStrokeColorRGB(0.6, 0.6, 0.6)
            cv.setLineWidth(0.5)
            cv.setDash(4, 4)
            cv.line(qw, 0, qw, page_h)
            cv.line(0, qh, page_w, qh)
            cv.setDash()
        col, row = slot % 2, slot // 2
        x0, y0 = col * qw, page_h - (row + 1) * qh
        _draw_card(cv, x0 + (qw - cw) / 2, y0 + (qh - ch) / 2, cw, ch, card)
    cv.showPage()
    cv.save()
    return buf.getvalue()
