import hashlib
import hmac
import json
import os
import sqlite3
from datetime import datetime, timedelta
from typing import Optional
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import table_security as ts

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("PARADISE_DB_PATH", os.path.join(BASE_DIR, "paradise_v2.db"))
STATIC_DIR = os.path.join(BASE_DIR, "static")
TABLE_CONTEXT_MARKER = "window.PARADISE_TABLE = null; /*__PARADISE_TABLE__*/"
WAITER_CALL_COOLDOWN_S = 30

app = FastAPI(title="PARADISE Restaurant — Customer & Cashier POS API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

os.makedirs(STATIC_DIR, exist_ok=True)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS menu_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL,
            name TEXT NOT NULL,
            description TEXT DEFAULT '',
            price TEXT NOT NULL,
            image_url TEXT DEFAULT '',
            available INTEGER DEFAULT 1
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            table_number INTEGER NOT NULL,
            items TEXT NOT NULL,
            total_price REAL NOT NULL,
            notes TEXT DEFAULT '',
            status TEXT DEFAULT 'pending',
            created_at TEXT NOT NULL
        )
    """)

    # Safe schema migration for cashier POS fields on existing databases
    existing_cols = [row[1] for row in cur.execute("PRAGMA table_info(orders)").fetchall()]
    if "order_type" not in existing_cols:
        cur.execute("ALTER TABLE orders ADD COLUMN order_type TEXT DEFAULT 'qr_table'")
    if "payment_method" not in existing_cols:
        cur.execute("ALTER TABLE orders ADD COLUMN payment_method TEXT DEFAULT 'cash'")

    cur.execute("""
        CREATE TABLE IF NOT EXISTS table_alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            table_number INTEGER NOT NULL,
            message TEXT NOT NULL,
            resolved INTEGER DEFAULT 0,
            created_at TEXT NOT NULL
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS stock_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'Ingrédients',
            quantity REAL NOT NULL DEFAULT 0,
            unit TEXT NOT NULL DEFAULT 'unités',
            min_threshold REAL NOT NULL DEFAULT 5,
            unit_cost REAL NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL
        )
    """)

    conn.commit()

    # Seed menu if empty
    count = cur.execute("SELECT COUNT(*) FROM menu_items").fetchone()[0]
    if count == 0:
        try:
            from seed_menu import FULL_PARADISE_MENU
            # Importing seed_menu runs its own seeding script against DB_PATH; only
            # insert here if that did not happen, otherwise every dish appears twice.
            if cur.execute("SELECT COUNT(*) FROM menu_items").fetchone()[0]:
                FULL_PARADISE_MENU = []
            for cat, name, desc, price in FULL_PARADISE_MENU:
                cur.execute(
                    "INSERT INTO menu_items (category, name, description, price, image_url, available) VALUES (?, ?, ?, ?, '', 1)",
                    (cat, name, desc, price),
                )
            conn.commit()
        except ImportError:
            pass

    # Seed starter stock inventory if empty
    stock_count = cur.execute("SELECT COUNT(*) FROM stock_items").fetchone()[0]
    if stock_count == 0:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        starter_stock = [
            ("Pain Burger Brioché", "Boulangerie", 45, "pièces", 15, 45),
            ("Viande Hachée Boeuf", "Viandes & Volailles", 12.5, "kg", 4, 1850),
            ("Escalope de Poulet", "Viandes & Volailles", 18.0, "kg", 5, 880),
            ("Fromage Mozzarella", "Produits Laitiers", 6.0, "kg", 3, 1250),
            ("Galettes Tortilla Tacos", "Boulangerie", 60, "pièces", 20, 35),
            ("Frites Surgelées", "Épicerie & Frais", 25.0, "kg", 8, 320),
            ("Coca-Cola 33cl", "Boissons", 48, "canettes", 12, 85),
            ("Eau Minérale 1.5L", "Boissons", 36, "bouteilles", 10, 40),
            ("Sauce Fromagère Maison", "Sauces & Condiments", 4.5, "L", 2, 450),
            ("Boîtes Emballage Emporter", "Emballages", 80, "unités", 25, 30),
        ]
        for name, cat, qty, unit, min_th, cost in starter_stock:
            cur.execute(
                """INSERT INTO stock_items (name, category, quantity, unit, min_threshold, unit_cost, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (name, cat, qty, unit, min_th, cost, now),
            )
        conn.commit()

    conn.close()


init_db()

if os.environ.get("RENDER") and ts.secret_source() != "env":
    print(
        "WARNING: PARADISE_QR_SECRET is not set on this Render service - a random secret is in use, "
        "so every printed table QR code will be refused (403). Set it in Render > Environment.",
        flush=True,
    )


# ---------- Pydantic Models ----------

class OrderCreate(BaseModel):
    table_number: int
    items: str
    total_price: float
    notes: Optional[str] = ""
    order_type: Optional[str] = None
    payment_method: Optional[str] = "cash"
    status: Optional[str] = None
    token: Optional[str] = None


class WaiterCall(BaseModel):
    table_number: int
    token: str


class StatusUpdate(BaseModel):
    status: str


class MenuItemCreate(BaseModel):
    category: str
    name: str
    description: Optional[str] = ""
    price: str
    image_url: Optional[str] = ""
    available: Optional[int] = 1


class MenuItemUpdate(BaseModel):
    category: Optional[str] = None
    name: Optional[str] = None
    description: Optional[str] = None
    price: Optional[str] = None
    image_url: Optional[str] = None
    available: Optional[int] = None


class StockItemCreate(BaseModel):
    name: str
    category: Optional[str] = "Ingrédients"
    quantity: float
    unit: Optional[str] = "unités"
    min_threshold: Optional[float] = 5.0
    unit_cost: Optional[float] = 0.0


class StockItemUpdate(BaseModel):
    name: Optional[str] = None
    category: Optional[str] = None
    quantity: Optional[float] = None
    unit: Optional[str] = None
    min_threshold: Optional[float] = None
    unit_cost: Optional[float] = None


class StockAdjust(BaseModel):
    delta: float


# ---------- HTML Pages ----------

PRIVATE_PAGE_HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Robots-Tag": "noindex, nofollow",
}


def _read_static(name: str) -> str:
    with open(os.path.join(STATIC_DIR, name), "r", encoding="utf-8") as f:
        return f.read()


def _customer_page(table_ctx: Optional[dict]) -> HTMLResponse:
    html = _read_static("customer.html")
    if table_ctx is not None:
        html = html.replace(TABLE_CONTEXT_MARKER, f"window.PARADISE_TABLE = {json.dumps(table_ctx)};", 1)
    return HTMLResponse(html, headers=PRIVATE_PAGE_HEADERS)


def _locked_page() -> HTMLResponse:
    return HTMLResponse(_read_static("locked.html"), status_code=403, headers=PRIVATE_PAGE_HEADERS)


def _parse_table(raw) -> Optional[int]:
    raw = str(raw).strip()
    if not raw.isdigit() or len(raw) > 3:
        return None
    n = int(raw)
    return n if ts.is_valid_table(n) else None


def _require_table_token(table_number: int, token: Optional[str]) -> None:
    if not ts.verify(table_number, token):
        raise HTTPException(status_code=403, detail="table_token_invalid")


def _require_staff(key: Optional[str]) -> None:
    if not ts.verify_staff(key):
        raise HTTPException(status_code=403, detail="staff_key_invalid")


@app.get("/")
def serve_customer():
    # Browse-only menu: ordering requires a signed /table/N/<token> URL.
    return _customer_page(None)


@app.get("/table/{table_number}/{token}")
def serve_table(table_number: str, token: str):
    n = _parse_table(table_number)
    if n is None or not ts.verify(n, token):
        return _locked_page()
    return _customer_page({"number": n, "token": token.strip().lower()})


@app.get("/table/{table_number}")
@app.get("/table/{table_number}/")
def serve_table_without_token(table_number: str):
    return _locked_page()


# ---------- Cashier (phone app, desktop web POS, QR sheet) ----------

STAFF_COOKIE = "paradise_staff"
STAFF_COOKIE_MAX_AGE = 180 * 24 * 3600


def _staff_session_value() -> str:
    # Derived from the staff key: changing PARADISE_STAFF_KEY logs every phone out.
    return hmac.new(ts.staff_key().encode("utf-8"), b"paradise-staff-session", hashlib.sha256).hexdigest()


def _has_staff_cookie(request: Request) -> bool:
    got = request.cookies.get(STAFF_COOKIE) or ""
    return bool(got) and hmac.compare_digest(got.encode("utf-8"), _staff_session_value().encode("utf-8"))


def _is_staff(request: Request, key: Optional[str] = None) -> bool:
    return (ts.verify_staff(key) or ts.verify_staff(request.headers.get("x-staff-key"))
            or _has_staff_cookie(request))


def _set_staff_cookie(request: Request, response: Response) -> None:
    secure = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
    response.set_cookie(STAFF_COOKIE, _staff_session_value(), max_age=STAFF_COOKIE_MAX_AGE,
                        httponly=True, samesite="lax", secure=secure, path="/")


@app.get("/cashier")
def serve_cashier(request: Request, key: Optional[str] = None):
    # Phone-first cashier app. /cashier?key=<PARADISE_STAFF_KEY> (the "ACCÈS CAISSIER" QR card)
    # logs the phone in: the page keeps the key in localStorage and strips it from the URL.
    resp = HTMLResponse(_read_static("cashier.html"), headers=PRIVATE_PAGE_HEADERS)
    if key and ts.verify_staff(key):
        _set_staff_cookie(request, resp)
    return resp


@app.get("/cashier/desktop")
def serve_cashier_desktop():
    # The full desktop web POS (counter orders, menu editor, sales, calculator).
    return HTMLResponse(_read_static("cashier_desktop.html"), headers=PRIVATE_PAGE_HEADERS)


@app.get("/cashier/sw.js")
def serve_cashier_sw():
    # Served from /cashier/ so its scope covers the installed phone app.
    return FileResponse(os.path.join(STATIC_DIR, "cashier-sw.js"), media_type="application/javascript",
                        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/cashier"})


@app.get("/cashier/icon.png")
def serve_cashier_icon():
    return FileResponse(os.path.join(BASE_DIR, "paradise_icon.png"), media_type="image/png")


def _qr_sheet_login_page(invalid: bool) -> HTMLResponse:
    page = f"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="UTF-8" /><meta name="viewport" content="width=device-width, initial-scale=1" />
<meta name="robots" content="noindex, nofollow" /><title>Paradise — Accès personnel</title>
<style>
  body {{ margin: 0; min-height: 100vh; display: grid; place-items: center; background: #0e1513; color: #f4f1ea;
         font-family: system-ui, sans-serif; padding: 20px; box-sizing: border-box; }}
  form {{ width: 100%; max-width: 380px; background: #182420; border: 1px solid rgba(212,176,106,.4);
         border-radius: 20px; padding: 26px; text-align: center; }}
  h1 {{ margin: 0 0 6px; color: #d4b06a; font: 700 20px Georgia, serif; letter-spacing: .14em; }}
  p {{ margin: 0 0 18px; color: rgba(244,241,234,.7); font-size: 14px; }}
  input, button {{ width: 100%; min-height: 54px; border-radius: 14px; font-size: 16px; box-sizing: border-box; }}
  input {{ background: #0e1513; color: #f4f1ea; border: 1px solid rgba(212,176,106,.45); padding: 0 14px; }}
  button {{ margin-top: 12px; border: 0; font-weight: 800; color: #0e1513;
           background: linear-gradient(135deg, #f6e7bb, #d4b06a 45%, #b8924a); }}
  .err {{ color: #f0a08a; }}
</style></head><body>
<form method="get" action="/cashier/qr-sheet">
  <h1>PARADISE · QR</h1>
  <p class="{'err' if invalid else ''}">{'Clé personnel invalide.' if invalid else 'Entrez la clé du personnel (PARADISE_STAFF_KEY).'}</p>
  <input name="key" type="password" autocomplete="current-password" placeholder="Clé personnel" required autofocus />
  <button type="submit">Ouvrir</button>
</form></body></html>"""
    return HTMLResponse(page, status_code=403 if invalid else 401, headers=PRIVATE_PAGE_HEADERS)


def _qr_sheet_guard(request: Request, key: Optional[str]):
    """None when the caller is staff, else the login page to return."""
    if _is_staff(request, key):
        return None
    return _qr_sheet_login_page(invalid=bool(key))


@app.get("/cashier/qr-sheet")
def qr_sheet_page(request: Request, key: Optional[str] = None):
    """One printable page with all 33 cards: Tables 01-32 (signed) + card 33 « ACCÈS CAISSIER »."""
    denied = _qr_sheet_guard(request, key)
    if denied:
        return denied
    if key:
        # Remember this browser, then drop the key from the address bar / history.
        resp = RedirectResponse("/cashier/qr-sheet", status_code=303, headers=PRIVATE_PAGE_HEADERS)
        _set_staff_cookie(request, resp)
        return resp
    import qr_sheet
    page = qr_sheet.build_html(pdf_href="/cashier/qr-sheet.pdf", html_href="/cashier/qr-sheet.html")
    return HTMLResponse(page, headers=PRIVATE_PAGE_HEADERS)


@app.get("/cashier/qr-sheet.pdf")
def qr_sheet_pdf(request: Request, key: Optional[str] = None):
    denied = _qr_sheet_guard(request, key)
    if denied:
        return denied
    import qr_sheet
    return Response(qr_sheet.build_pdf(), media_type="application/pdf", headers={
        **PRIVATE_PAGE_HEADERS,
        "Content-Disposition": 'attachment; filename="paradise_qr_codes.pdf"',
    })


@app.get("/cashier/qr-sheet.html")
def qr_sheet_html_file(request: Request, key: Optional[str] = None):
    denied = _qr_sheet_guard(request, key)
    if denied:
        return denied
    import qr_sheet
    return HTMLResponse(qr_sheet.build_html(), headers={
        **PRIVATE_PAGE_HEADERS,
        "Content-Disposition": 'attachment; filename="paradise_qr_codes.html"',
    })


@app.post("/api/staff/login")
def staff_login(request: Request, x_staff_key: Optional[str] = Header(default=None)):
    """Checks the staff key and remembers this phone (cookie for the QR sheet downloads)."""
    _require_staff(x_staff_key)
    resp = Response(json.dumps({"status": "ok"}), media_type="application/json")
    _set_staff_cookie(request, resp)
    return resp


# ---------- Menu Endpoints ----------

@app.get("/api/menu")
def get_menu():
    conn = get_db()
    rows = conn.execute("SELECT * FROM menu_items ORDER BY category, id").fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.post("/api/menu")
def create_menu_item(item: MenuItemCreate):
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        """INSERT INTO menu_items (category, name, description, price, image_url, available)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (
            item.category.strip(),
            item.name.strip(),
            (item.description or "").strip(),
            str(item.price).strip(),
            (item.image_url or "").strip(),
            1 if item.available else 0,
        ),
    )
    new_id = cur.lastrowid
    conn.commit()
    row = conn.execute("SELECT * FROM menu_items WHERE id = ?", (new_id,)).fetchone()
    conn.close()
    return dict(row)


@app.put("/api/menu/{item_id}")
def update_menu_item(item_id: int, item: MenuItemUpdate):
    conn = get_db()
    existing = conn.execute("SELECT * FROM menu_items WHERE id = ?", (item_id,)).fetchone()
    if not existing:
        conn.close()
        raise HTTPException(status_code=404, detail="Article introuvable")

    cat = item.category.strip() if item.category is not None else existing["category"]
    name = item.name.strip() if item.name is not None else existing["name"]
    desc = item.description.strip() if item.description is not None else existing["description"]
    price = str(item.price).strip() if item.price is not None else existing["price"]
    img = item.image_url.strip() if item.image_url is not None else existing["image_url"]
    avail = (1 if item.available else 0) if item.available is not None else existing["available"]

    conn.execute(
        """UPDATE menu_items
           SET category = ?, name = ?, description = ?, price = ?, image_url = ?, available = ?
           WHERE id = ?""",
        (cat, name, desc, price, img, avail, item_id),
    )
    conn.commit()
    updated = conn.execute("SELECT * FROM menu_items WHERE id = ?", (item_id,)).fetchone()
    conn.close()
    return dict(updated)


@app.patch("/api/menu/{item_id}/toggle")
def toggle_menu_item(item_id: int):
    conn = get_db()
    existing = conn.execute("SELECT * FROM menu_items WHERE id = ?", (item_id,)).fetchone()
    if not existing:
        conn.close()
        raise HTTPException(status_code=404, detail="Article introuvable")
    new_val = 0 if existing["available"] else 1
    conn.execute("UPDATE menu_items SET available = ? WHERE id = ?", (new_val, item_id))
    conn.commit()
    conn.close()
    return {"status": "ok", "id": item_id, "available": new_val}


@app.delete("/api/menu/{item_id}")
def delete_menu_item(item_id: int):
    conn = get_db()
    cur = conn.cursor()
    cur.execute("DELETE FROM menu_items WHERE id = ?", (item_id,))
    if cur.rowcount == 0:
        conn.close()
        raise HTTPException(status_code=404, detail="Article introuvable")
    conn.commit()
    conn.close()
    return {"status": "ok", "deleted_id": item_id}


# ---------- Orders Endpoints ----------

@app.post("/api/orders")
def create_order(order: OrderCreate, x_staff_key: Optional[str] = Header(default=None)):
    items = (order.items or "").strip()
    if not items or len(items) > 4000 or len(order.notes or "") > 1000:
        raise HTTPException(status_code=422, detail="invalid_order")
    if not (0 <= order.total_price < 10_000_000):
        raise HTTPException(status_code=422, detail="invalid_total")

    if ts.verify_staff(x_staff_key):
        # Cashier (web /cashier or desktop POS): any channel, any table.
        inferred_type = order.order_type or ("comptoir" if order.table_number == 0 else "qr_table")
        initial_status = order.status or ("preparing" if inferred_type == "comptoir" else "pending")
        payment_method = order.payment_method or "cash"
    else:
        # Customer: the (table_number, token) pair must match the signed QR code.
        _require_table_token(order.table_number, order.token)
        inferred_type = "qr_table"
        initial_status = "pending"
        payment_method = "cash"

    conn = get_db()
    cur = conn.cursor()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    cur.execute(
        """INSERT INTO orders (table_number, items, total_price, notes, status, created_at, order_type, payment_method)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            order.table_number,
            items,
            order.total_price,
            order.notes or "",
            initial_status,
            now,
            inferred_type,
            payment_method,
        ),
    )
    order_id = cur.lastrowid
    conn.commit()
    conn.close()
    return {
        "status": "ok",
        "order_id": order_id,
        "order_state": initial_status,
        "created_at": now,
    }


@app.get("/api/orders")
def list_all_orders():
    conn = get_db()
    rows = conn.execute("SELECT * FROM orders ORDER BY id DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.get("/api/orders/table/{table_number}")
def get_table_orders(table_number: int, token: Optional[str] = None):
    _require_table_token(table_number, token)
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM orders WHERE table_number = ? ORDER BY id DESC LIMIT 10",
        (table_number,),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.post("/api/orders/{order_id}/status")
def update_order_status(order_id: int, payload: StatusUpdate):
    conn = get_db()
    cur = conn.cursor()
    cur.execute("UPDATE orders SET status = ? WHERE id = ?", (payload.status, order_id))
    if cur.rowcount == 0:
        conn.close()
        raise HTTPException(status_code=404, detail="Commande introuvable")
    conn.commit()
    conn.close()
    return {"status": "ok", "order_id": order_id, "new_status": payload.status}


@app.delete("/api/orders/{order_id}")
def delete_order(order_id: int):
    conn = get_db()
    cur = conn.cursor()
    cur.execute("DELETE FROM orders WHERE id = ?", (order_id,))
    if cur.rowcount == 0:
        conn.close()
        raise HTTPException(status_code=404, detail="Commande introuvable")
    conn.commit()
    conn.close()
    return {"status": "ok", "deleted_id": order_id}


# ---------- Stock / Inventory Endpoints ----------

@app.get("/api/stock")
def get_stock():
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM stock_items ORDER BY (quantity <= min_threshold) DESC, category ASC, name ASC"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.post("/api/stock")
def create_stock_item(item: StockItemCreate):
    conn = get_db()
    cur = conn.cursor()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cur.execute(
        """INSERT INTO stock_items (name, category, quantity, unit, min_threshold, unit_cost, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (
            item.name.strip(),
            (item.category or "Ingrédients").strip(),
            float(item.quantity),
            (item.unit or "unités").strip(),
            float(item.min_threshold or 5.0),
            float(item.unit_cost or 0.0),
            now,
        ),
    )
    new_id = cur.lastrowid
    conn.commit()
    row = conn.execute("SELECT * FROM stock_items WHERE id = ?", (new_id,)).fetchone()
    conn.close()
    return dict(row)


@app.put("/api/stock/{stock_id}")
def update_stock_item(stock_id: int, item: StockItemUpdate):
    conn = get_db()
    existing = conn.execute("SELECT * FROM stock_items WHERE id = ?", (stock_id,)).fetchone()
    if not existing:
        conn.close()
        raise HTTPException(status_code=404, detail="Article stock introuvable")

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    name = item.name.strip() if item.name is not None else existing["name"]
    cat = item.category.strip() if item.category is not None else existing["category"]
    qty = float(item.quantity) if item.quantity is not None else existing["quantity"]
    unit = item.unit.strip() if item.unit is not None else existing["unit"]
    min_th = float(item.min_threshold) if item.min_threshold is not None else existing["min_threshold"]
    cost = float(item.unit_cost) if item.unit_cost is not None else existing["unit_cost"]

    conn.execute(
        """UPDATE stock_items
           SET name = ?, category = ?, quantity = ?, unit = ?, min_threshold = ?, unit_cost = ?, updated_at = ?
           WHERE id = ?""",
        (name, cat, max(0.0, qty), unit, max(0.0, min_th), max(0.0, cost), now, stock_id),
    )
    conn.commit()
    updated = conn.execute("SELECT * FROM stock_items WHERE id = ?", (stock_id,)).fetchone()
    conn.close()
    return dict(updated)


@app.post("/api/stock/{stock_id}/adjust")
def adjust_stock(stock_id: int, payload: StockAdjust):
    conn = get_db()
    existing = conn.execute("SELECT * FROM stock_items WHERE id = ?", (stock_id,)).fetchone()
    if not existing:
        conn.close()
        raise HTTPException(status_code=404, detail="Article stock introuvable")
    new_qty = max(0.0, round(float(existing["quantity"]) + float(payload.delta), 3))
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        "UPDATE stock_items SET quantity = ?, updated_at = ? WHERE id = ?",
        (new_qty, now, stock_id),
    )
    conn.commit()
    updated = conn.execute("SELECT * FROM stock_items WHERE id = ?", (stock_id,)).fetchone()
    conn.close()
    return dict(updated)


@app.delete("/api/stock/{stock_id}")
def delete_stock_item(stock_id: int):
    conn = get_db()
    cur = conn.cursor()
    cur.execute("DELETE FROM stock_items WHERE id = ?", (stock_id,))
    if cur.rowcount == 0:
        conn.close()
        raise HTTPException(status_code=404, detail="Article stock introuvable")
    conn.commit()
    conn.close()
    return {"status": "ok", "deleted_id": stock_id}


# ---------- Waiter Alerts Endpoints ----------

@app.post("/api/call-waiter")
def call_waiter(payload: WaiterCall):
    _require_table_token(payload.table_number, payload.token)
    n = payload.table_number
    now_dt = datetime.now()
    now = now_dt.strftime("%Y-%m-%d %H:%M:%S")
    conn = get_db()
    recent = conn.execute(
        "SELECT created_at FROM table_alerts WHERE table_number = ? AND resolved = 0 ORDER BY id DESC LIMIT 1",
        (n,),
    ).fetchone()
    if recent:
        try:
            last = datetime.strptime(recent["created_at"], "%Y-%m-%d %H:%M:%S")
            if now_dt - last < timedelta(seconds=WAITER_CALL_COOLDOWN_S):
                conn.close()
                return {"status": "ok", "deduplicated": True}
        except ValueError:
            pass
    conn.execute(
        "INSERT INTO table_alerts (table_number, message, resolved, created_at) VALUES (?, ?, 0, ?)",
        (n, f"Table {n} demande un serveur", now),
    )
    conn.commit()
    conn.close()
    return {"status": "ok"}


@app.get("/api/alerts")
def get_active_alerts():
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM table_alerts WHERE resolved = 0 ORDER BY id DESC"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.post("/api/alerts/{alert_id}/resolve")
def resolve_alert(alert_id: int):
    conn = get_db()
    conn.execute("UPDATE table_alerts SET resolved = 1 WHERE id = ?", (alert_id,))
    conn.commit()
    conn.close()
    return {"status": "ok", "resolved_id": alert_id}


# ---------- Staff: signed table QR management ----------

def _table_info(n: int) -> dict:
    return {
        "table": n,
        "version": ts.table_version(n),
        "path": ts.table_path(n),
        "url": ts.table_url(n),
    }


@app.get("/api/health/qr")
def qr_health():
    """Public, secret-free diagnostics: compare `secret_fingerprint` with
    `python3 table_security.py` on the machine that printed the QR cards."""
    return {
        "secret_source": ts.secret_source(),
        "secret_fingerprint": ts.secret_fingerprint(),
        "rotated_tables": ts.versions_env_string(),
        "tables": [ts.TABLE_MIN, ts.TABLE_MAX],
    }


@app.get("/api/admin/tables")
def list_table_links(x_staff_key: Optional[str] = Header(default=None)):
    _require_staff(x_staff_key)
    return {
        "tables": [_table_info(n) for n in range(ts.TABLE_MIN, ts.TABLE_MAX + 1)],
        "versions_env": ts.versions_env_string(),
    }


@app.post("/api/admin/tables/{table_number}/regenerate")
def regenerate_table(table_number: int, x_staff_key: Optional[str] = Header(default=None)):
    _require_staff(x_staff_key)
    if not ts.is_valid_table(table_number):
        raise HTTPException(status_code=404, detail="table_not_found")
    ts.rotate(table_number)
    return {**_table_info(table_number), "versions_env": ts.versions_env_string()}
