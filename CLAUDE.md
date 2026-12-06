# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

Paradise Restaurant ordering system: customers scan a per-table QR code to order from their phone, and the cashier manages orders, menu, stock and waiter calls. The UI and data are in French; the cashier UIs are trilingual (FR / EN / AR, with RTL for Arabic). Prices are in DA (Algerian dinar).

There is no linter or build step. The only tests are `tests/test_table_security.py` (stdlib unittest; starts uvicorn on a temp copy of the DB and a temp secrets file).

## Permanent rules

- **Brand & visual theme:** 5-star luxury look for Paradise Restaurant Tlemcen: dark obsidian-emerald (`#0e1513`, `#182420`), brushed champagne gold (`#d4b06a`) and warm cream (`#f4f1ea`).
- **Languages:** full support for French, English and Arabic, with the layout switching automatically to RTL when Arabic is selected.
- **100% halal:** never put pork, pig, bacon or alcohol icons, emojis (🐷, 🐖, 🥓) or text anywhere in the customer page, the menu database (including `seed_menu.py`) or the cashier apps.
- **Architecture & sync:** keep the customer QR web app compatible with the Render deployment (https://paradise-restaurant-qr.onrender.com) and in sync with the native PySide6 desktop POS (`cashier_pos_qt.py`).

## Commands

```bash
pip install -r requirements.txt                 # fastapi, uvicorn, pydantic, qrcode[pil], reportlab
uvicorn main:app --reload --port 8000           # dev server: / = customer page, /cashier = phone cashier app, /cashier/desktop = full web POS, /docs = API docs
python3 seed_menu.py                            # WIPES menu_items and reloads the full menu from FULL_PARADISE_MENU
python3 tests/test_table_security.py            # signed-table / order / menu-untouched checks
python3 generate_qr_codes.py [--tables 3] [--base-url URL] [--staff-key KEY] [--no-png]   # ONE PDF + ONE HTML with 33 cards (tables 1-32 + ACCÈS CAISSIER); PNG cards need PySide6
python3 tools/build_brand_assets.py             # rebuild static/crest.svg + paradise_icon.png

python3 cashier_pos_qt.py                       # native desktop POS on the local SQLite DB (needs PySide6)
python3 cashier_pos_qt.py --cloud [--url URL]   # same app, talking to the deployed REST API instead
python3 cashier_pos_qt.py --fullscreen --no-intro [--staff-key KEY]
./install_native_pos.sh                         # apt/pip install of PySide6 + .desktop launchers (uses sudo)
```

Deployment is on Render (`render.yaml`): `uvicorn main:app --host 0.0.0.0 --port $PORT`. The default cloud URL is hardcoded as `DEFAULT_CLOUD_URL` in `cashier_pos_qt.py`.

## Architecture

There are three clients and one SQLite file (`paradise_v2.db`, next to the code and gitignored):

- **`main.py`** is a FastAPI app with plain `sqlite3` (no ORM). Each endpoint opens and closes its own connection through `get_db()`. `init_db()` runs at import time: it creates the tables, does ad-hoc migrations (`PRAGMA table_info` + `ALTER TABLE ADD COLUMN`), and seeds the menu (from `seed_menu.FULL_PARADISE_MENU`) and the starter stock when those tables are empty. All routes live in this one file under `/api/*` (menu, orders, stock, tables/alerts).
- **`static/customer.html`**, **`static/cashier.html`** and **`static/cashier_desktop.html`** are single-file vanilla HTML/CSS/JS pages that call the API with `fetch` and refresh by polling with `setInterval`. There are no WebSockets. Both cashier pages keep translations in an `I18N` object and share `localStorage` keys `paradise_cashier_lang` and `paradise_staff_key`.
- **Phone cashier app (`/cashier` → `static/cashier.html`).** Mobile-first PWA with bottom tabs (Orders, Waiter Calls, Menu Stock, QR Codes). `/cashier?key=<staff key>` (card 33) logs in: the page stores the key, strips it from the URL, and `POST /api/staff/login` sets the HttpOnly `paradise_staff` cookie (HMAC of the staff key) used by the QR sheet routes. New table orders / waiter calls trigger a WebAudio chime + `navigator.vibrate` + an overlay (and a system notification if enabled). Sold out/available uses `PUT /api/menu/{id}` with only `available`. PWA files: `static/manifest.json`, `static/icons/*.png` (built from crest.svg), `static/cashier-sw.js` served at `/cashier/sw.js` (network-only, no caching). The old full web POS lives at `/cashier/desktop`.
- **`qr_sheet.py`** builds the single 33-card sheet (tables 1-32 + « ACCÈS CAISSIER » → `<base>/cashier?key=<staff key>`) as HTML (inline SVG QR codes) and PDF (reportlab, A4 4-up), with no PySide6. Served by `/cashier/qr-sheet`, `/cashier/qr-sheet.pdf`, `/cashier/qr-sheet.html` (staff key via `?key=`, `X-Staff-Key` or the cookie; otherwise a login form with 401/403) and used by `generate_qr_codes.py` / the POS regenerate dialog.
- **Customer page & signed tables.** Customers reach `/table/<N>/<token>` (N = 1–32). `main.py` verifies the token and injects `window.PARADISE_TABLE = {"number", "token"}` by replacing the marker line `window.PARADISE_TABLE = null; /*__PARADISE_TABLE__*/` in customer.html (keep that line verbatim). A bad/tampered/swapped token serves `static/locked.html` with HTTP 403. `/` is browse-only (no ordering). The page sends the token with POST `/api/orders`, POST `/api/call-waiter` and GET `/api/orders/table/N?token=`. Brand art comes from `static/brand.js` (`ParadiseBrand.mount()` fills `[data-crest]` / `[data-wordmark]`). Dish photos: `item.image_url`, else `static/img/food/manifest.json` (`{"<dish name>": "/static/img/food/x.jpg"}`), else built-in SVG art.
- **`table_security.py`** owns the HMAC-SHA256 tokens (`make_token`, `verify`, `rotate`, `table_url`) and the staff key. Secrets live in gitignored `table_secrets.json` (auto-created, 0600), overridden by env `PARADISE_QR_SECRET`, `PARADISE_STAFF_KEY`, `PARADISE_TABLE_VERSIONS` (`"3:2,7:1"` = rotated tables). Rotating a table bumps its version, which invalidates its old QR. Render's disk is ephemeral, so on Render the env vars are the source of truth.
- **Auth model.** Customer orders need a valid `(table_number, token)` and are forced to `qr_table`/`pending`. Requests with a valid `X-Staff-Key` (web cashier, desktop POS in `--cloud`) may use any table/type/status. `/api/admin/tables*` (list, regenerate) require the staff key. Menu/stock/status/delete endpoints are still unauthenticated.
- **`cashier_pos_qt.py`** is a standalone PySide6 desktop POS. Its `POSDataStore` class has two backends: by default it **talks to SQLite directly**, and with `--cloud` it calls the same REST API through `urllib` (with `X-Staff-Key`). `LiveSyncWorker` (a QThread) does the polling. Its strings are in a trilingual dictionary at the top of the file. The "Régénérer QR Table" dialog rotates one table (locally via `table_security.rotate`, or via the admin API in cloud mode) and re-renders its card with `generate_qr_codes`. It needs PySide6 QtSvg; QtMultimedia is optional (bell chime, else `QApplication.beep`).

### Things to keep in sync

- **The schema is duplicated.** `main.init_db()` and `POSDataStore._init_local_db()` each create the tables and run the same migrations, and each has its own copy of the starter stock list. A schema change has to be made in both places. In local mode, `POSDataStore` must also mirror the server-side logic of each endpoint, such as clamping stock at 0 and inferring order type and status.
- **Order conventions:** `items` is a free-text summary string, not JSON: `"2x Burger Paradise (V-H 200g) [Sauce: Algérienne + Harissa · Menu Frites + Boisson · Note: bien cuit], 1x Eau"`. Options go in `[...]` separated by ` · `; the customer page strips `[ ] ,` from notes. Parse with `split_order_items()` in cashier_pos_qt.py (comma split that respects `[]`/`()`). `table_number == 0` gives `order_type='comptoir'` with initial status `preparing`. Otherwise it is `qr_table` with status `pending`. The statuses used are `pending`, `preparing`, `ready`, `paid` and `cancelled`.
- **Menu `price` is TEXT** such as `"700 DA"`, not a number. Clients parse it. Stock `quantity`, `unit_cost` and order `total_price` are REAL.
- API error messages are in French (for example `"Article introuvable"`).

### Gotchas

- `seed_menu.py` imports `main` (which runs `init_db()`), so `main.py` imports it lazily inside `init_db()` to avoid a circular import. Keep that import lazy.
- `seed_menu.py` reads a legacy DB from the hardcoded path `/home/vengun/paradise_qr_system/restaurant.db` to keep custom prices and descriptions. It is skipped if the file is missing.
- `paradise_native_qt_pos-v3.zip` is a committed distribution bundle of `cashier_pos_qt.py`, `install_native_pos.sh` and the icon. It does not update itself when those files change.
- `*.png` is gitignored except `paradise_icon.png` and `static/icons/*.png`.
- **Never commit** `table_secrets.json`, `qr_codes/`, `paradise_qr_codes.pdf` or `paradise_qr_codes.html` (gitignored): they contain the live table tokens (and, card 33, the staff key) and the GitHub repo is public. Cards must be generated on a machine whose secret matches Render's `PARADISE_QR_SECRET`.
- The crest geometry exists twice: `static/brand.js` (animated, web) and `tools/build_brand_assets.py` (static `crest.svg` + icon). Change both.
- `seed_menu.py` always writes to `main.DB_PATH` (the real DB unless `PARADISE_DB_PATH` is set), even when called from a POS whose own DB is elsewhere. Set `PARADISE_DB_PATH` when experimenting with copies.
- `MENU_UPGRADE_PRICE` (customer.html) is the price added by "Menu Frites + Boisson"; sauces/upgrade are offered only on dishes matched by `SAUCE_KEYS` / `UPGRADE_KEYS`.
