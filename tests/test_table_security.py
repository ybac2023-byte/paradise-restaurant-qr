#!/usr/bin/env python3
"""
End-to-end checks for the signed table QR codes (stdlib only: unittest + urllib).

Starts a real uvicorn server on a free port, against a throw-away copy of the
database and a throw-away secrets file, so the real paradise_v2.db and
table_secrets.json are never touched.

    python3 tests/test_table_security.py
"""

import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REAL_DB = os.path.join(ROOT, "paradise_v2.db")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _menu_rows(db_path: str) -> list:
    conn = sqlite3.connect(db_path)
    rows = conn.execute("SELECT id, category, name, price FROM menu_items ORDER BY id").fetchall()
    conn.close()
    return [list(r) for r in rows]


class TableSecurityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="paradise_test_")
        cls.db = os.path.join(cls.tmp, "test.db")
        if os.path.exists(REAL_DB):
            shutil.copy(REAL_DB, cls.db)  # same menu as production-local
        cls.secrets = os.path.join(cls.tmp, "secrets.json")
        cls.env = dict(os.environ, PARADISE_DB_PATH=cls.db, PARADISE_SECRETS_PATH=cls.secrets)
        for k in ("PARADISE_QR_SECRET", "PARADISE_STAFF_KEY", "PARADISE_TABLE_VERSIONS"):
            cls.env.pop(k, None)
        cls.menu_before = _menu_rows(cls.db) if os.path.exists(cls.db) else None

        cls.port = _free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        cls.proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "main:app", "--port", str(cls.port), "--ws", "none", "--log-level", "warning"],
            cwd=ROOT, env=cls.env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        )
        for _ in range(100):
            try:
                urllib.request.urlopen(cls.base + "/api/menu", timeout=1)
                break
            except Exception:
                if cls.proc.poll() is not None:
                    raise RuntimeError(cls.proc.stderr.read().decode())
                time.sleep(0.1)
        else:
            raise RuntimeError("server did not start")

        # Read the secrets the server generated, through the same module.
        sys.path.insert(0, ROOT)
        os.environ["PARADISE_SECRETS_PATH"] = cls.secrets
        for k in ("PARADISE_QR_SECRET", "PARADISE_STAFF_KEY", "PARADISE_TABLE_VERSIONS"):
            os.environ.pop(k, None)
        import table_security as ts
        cls.ts = ts

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait(5)
        shutil.rmtree(cls.tmp, ignore_errors=True)

    # ------------------------------------------------------------------ helpers
    def req(self, method, path, body=None, headers=None):
        data = json.dumps(body).encode() if body is not None else None
        h = {"Content-Type": "application/json"} if body is not None else {}
        h.update(headers or {})
        r = urllib.request.Request(self.base + path, data=data, headers=h, method=method)
        try:
            with urllib.request.urlopen(r, timeout=5) as resp:
                return resp.status, resp.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()

    def token(self, n):
        return self.ts.make_token(n)

    # ------------------------------------------------------------------ pages
    def test_valid_table_page_loads(self):
        code, body = self.req("GET", f"/table/3/{self.token(3)}")
        self.assertEqual(code, 200)
        self.assertIn('window.PARADISE_TABLE = {"number": 3,', body)

    def test_swapped_token_is_rejected(self):
        code, body = self.req("GET", f"/table/4/{self.token(3)}")
        self.assertEqual(code, 403)
        self.assertIn("Accès Non Autorisé", body)
        self.assertNotIn('"number": 4', body)

    def test_tampered_and_out_of_range_urls_are_rejected(self):
        t3 = self.token(3)
        for path in (f"/table/3/{t3[:-1]}0" if t3[-1] != "0" else f"/table/3/{t3[:-1]}1",
                     "/table/3/", "/table/3", "/table/3/nope", f"/table/33/{t3}", f"/table/0/{t3}",
                     f"/table/03/{t3}x"):
            code, _ = self.req("GET", path)
            self.assertEqual(code, 403, path)

    def test_every_table_has_a_distinct_valid_token(self):
        tokens = {self.token(n) for n in range(1, 33)}
        self.assertEqual(len(tokens), 32)
        code, _ = self.req("GET", f"/table/32/{self.token(32)}")
        self.assertEqual(code, 200)

    # ------------------------------------------------------------------ orders
    def test_customer_order_requires_matching_token(self):
        order = {"table_number": 4, "items": "1x Eau", "total_price": 100, "token": self.token(3)}
        self.assertEqual(self.req("POST", "/api/orders", order)[0], 403)
        order.pop("token")
        self.assertEqual(self.req("POST", "/api/orders", order)[0], 403)

        order["token"] = self.token(4)
        order.update(order_type="comptoir", status="paid")  # a customer cannot choose these
        code, body = self.req("POST", "/api/orders", order)
        self.assertEqual(code, 200, body)
        self.assertEqual(json.loads(body)["order_state"], "pending")

        code, body = self.req("GET", f"/api/orders/table/4?token={self.token(4)}")
        self.assertEqual(code, 200)
        self.assertTrue(any(o["items"] == "1x Eau" for o in json.loads(body)))
        self.assertEqual(self.req("GET", f"/api/orders/table/4?token={self.token(3)}")[0], 403)

    def test_staff_key_allows_counter_orders(self):
        order = {"table_number": 0, "items": "1x Eau", "total_price": 100}
        self.assertEqual(self.req("POST", "/api/orders", order)[0], 403)
        code, body = self.req("POST", "/api/orders", order, {"X-Staff-Key": "wrong"})
        self.assertEqual(code, 403)
        code, body = self.req("POST", "/api/orders", order, {"X-Staff-Key": self.ts.staff_key()})
        self.assertEqual(code, 200, body)
        self.assertEqual(json.loads(body)["order_state"], "preparing")

    def test_call_waiter(self):
        self.assertEqual(self.req("POST", "/api/call-waiter", {"table_number": 6, "token": self.token(5)})[0], 403)
        code, body = self.req("POST", "/api/call-waiter", {"table_number": 6, "token": self.token(6)})
        self.assertEqual(code, 200, body)
        code, body = self.req("POST", "/api/call-waiter", {"table_number": 6, "token": self.token(6)})
        self.assertTrue(json.loads(body).get("deduplicated"))

    # ------------------------------------------------------------------ rotation
    def test_regenerate_invalidates_old_qr(self):
        old = self.token(9)
        self.assertEqual(self.req("POST", "/api/admin/tables/9/regenerate")[0], 403)
        code, body = self.req("POST", "/api/admin/tables/9/regenerate", headers={"X-Staff-Key": self.ts.staff_key()})
        self.assertEqual(code, 200, body)
        res = json.loads(body)
        self.assertIn("9:", res["versions_env"])
        self.assertEqual(self.req("GET", f"/table/9/{old}")[0], 403)
        self.assertEqual(self.req("GET", res["path"])[0], 200)
        self.assertEqual(self.req("GET", f"/table/8/{self.token(8)}")[0], 200)  # other tables unaffected

    def test_health_fingerprint_matches_local_secret(self):
        code, body = self.req("GET", "/api/health/qr")
        self.assertEqual(code, 200)
        info = json.loads(body)
        self.assertEqual(info["secret_fingerprint"], self.ts.secret_fingerprint())
        self.assertNotIn(self.ts._secret().decode(), body)

    # ------------------------------------------------------------------ menu untouched
    def test_menu_is_untouched(self):
        if self.menu_before is None:
            self.skipTest("no local paradise_v2.db")
        code, body = self.req("GET", "/api/menu")
        self.assertEqual(code, 200)
        served = [[m["id"], m["category"], m["name"], m["price"]] for m in json.loads(body)]
        self.assertEqual(sorted(served), sorted(self.menu_before))
        self.assertEqual(_menu_rows(self.db), self.menu_before)

    def test_seed_menu_unchanged_since_last_commit(self):
        r = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", "seed_menu.py"], cwd=ROOT)
        self.assertEqual(r.returncode, 0, "seed_menu.py differs from HEAD")


if __name__ == "__main__":
    unittest.main(verbosity=2)
