import os
import sqlite3
from datetime import datetime
from typing import Optional
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "paradise_v2.db")
STATIC_DIR = os.path.join(BASE_DIR, "static")

app = FastAPI(title="PARADISE Restaurant — Customer & POS API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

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
    cur.execute("""
        CREATE TABLE IF NOT EXISTS table_alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            table_number INTEGER NOT NULL,
            message TEXT NOT NULL,
            resolved INTEGER DEFAULT 0,
            created_at TEXT NOT NULL
        )
    """)
    conn.commit()
    count = cur.execute("SELECT COUNT(*) FROM menu_items").fetchone()[0]
    conn.close()

    # Auto-seed all 101 menu items on fresh cloud deploys (e.g., Render)
    if count == 0:
        from seed_menu import FULL_PARADISE_MENU
        conn = get_db()
        cur = conn.cursor()
        for cat, name, desc, price in FULL_PARADISE_MENU:
            cur.execute(
                "INSERT INTO menu_items (category, name, description, price, image_url, available) VALUES (?, ?, ?, ?, '', 1)",
                (cat, name, desc, price),
            )
        conn.commit()
        conn.close()

init_db()

class OrderCreate(BaseModel):
    table_number: int
    items: str
    total_price: float
    notes: Optional[str] = ""

class StatusUpdate(BaseModel):
    status: str

@app.get("/")
def serve_customer():
    return FileResponse(os.path.join(STATIC_DIR, "customer.html"))

@app.get("/api/menu")
def get_menu():
    conn = get_db()
    rows = conn.execute("SELECT * FROM menu_items ORDER BY id").fetchall()
    conn.close()
    return [dict(r) for r in rows]

@app.post("/api/orders")
def create_order(order: OrderCreate):
    conn = get_db()
    cur = conn.cursor()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cur.execute(
        "INSERT INTO orders (table_number, items, total_price, notes, status, created_at) VALUES (?, ?, ?, ?, 'pending', ?)",
        (order.table_number, order.items, order.total_price, order.notes or "", now),
    )
    order_id = cur.lastrowid
    conn.commit()
    conn.close()
    return {"status": "ok", "order_id": order_id, "order_state": "pending"}

@app.get("/api/orders")
def list_all_orders():
    conn = get_db()
    rows = conn.execute("SELECT * FROM orders ORDER BY id DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]

@app.get("/api/orders/table/{table_number}")
def get_table_orders(table_number: int):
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

@app.post("/api/tables/call/{table_number}")
def call_waiter(table_number: int):
    conn = get_db()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        "INSERT INTO table_alerts (table_number, message, resolved, created_at) VALUES (?, ?, 0, ?)",
        (table_number, f"Table {table_number} demande un serveur", now),
    )
    conn.commit()
    conn.close()
    return {"status": "ok"}
