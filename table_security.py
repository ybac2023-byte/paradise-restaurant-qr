"""
Signed table identities for the Paradise customer QR app.

Every table N (1..32) has one valid URL:  /table/N/<token>
where token = HMAC-SHA256(secret, "paradise-table|N|v<version>") truncated to 32 hex chars.

* Editing N in the address bar breaks the signature -> the server answers 403.
* "Regenerating" a table bumps its version, which instantly invalidates the old
  printed/photographed QR code for that table only.

Where the state lives (first match wins):
  secret      : env PARADISE_QR_SECRET   -> table_secrets.json["qr_secret"]   -> generated
  staff key   : env PARADISE_STAFF_KEY   -> table_secrets.json["staff_key"]   -> generated
  versions    : max(table_secrets.json["versions"], env PARADISE_TABLE_VERSIONS "3:2,7:1")

table_secrets.json is gitignored: the GitHub repository is public, so the secret
must never be committed. On Render, set the PARADISE_* variables in the dashboard.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import threading

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SECRETS_PATH = os.environ.get("PARADISE_SECRETS_PATH", os.path.join(BASE_DIR, "table_secrets.json"))
PUBLIC_BASE_URL = os.environ.get("PARADISE_PUBLIC_URL", "https://paradise-restaurant-qr.onrender.com").rstrip("/")

TABLE_MIN = 1
TABLE_MAX = 32
TOKEN_LEN = 32
_TOKEN_RE = re.compile(r"^[0-9a-f]{%d}$" % TOKEN_LEN)

_lock = threading.RLock()
_cache: dict = {"mtime": None, "data": None, "generated": False}


# ---------------------------------------------------------------- file storage
def _read_file() -> dict:
    try:
        with open(SECRETS_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return {}


def _write_file(data: dict) -> None:
    tmp = f"{SECRETS_PATH}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, sort_keys=True)
        f.write("\n")
    os.replace(tmp, SECRETS_PATH)
    _cache["mtime"] = None  # force reload


def _file_data() -> dict:
    """File contents, reloaded whenever the file changes on disk (e.g. the POS rotated a table)."""
    with _lock:
        try:
            mtime = os.path.getmtime(SECRETS_PATH)
        except OSError:
            mtime = None
        if _cache["data"] is None or mtime != _cache["mtime"]:
            data = _read_file()
            changed = False
            if not _env("PARADISE_QR_SECRET") and not data.get("qr_secret"):
                data["qr_secret"] = secrets.token_hex(32)
                _cache["generated"] = True  # nobody's printed QR cards can match this one
                changed = True
            if not _env("PARADISE_STAFF_KEY") and not data.get("staff_key"):
                data["staff_key"] = secrets.token_urlsafe(24)
                changed = True
            if not isinstance(data.get("versions"), dict):
                data["versions"] = {}
                changed = True
            if changed:
                try:
                    _write_file(data)
                    mtime = os.path.getmtime(SECRETS_PATH)
                except OSError:
                    pass  # read-only filesystem: keep in memory
            _cache["data"] = data
            _cache["mtime"] = mtime
        return _cache["data"]


def _env_versions() -> dict[int, int]:
    raw = os.environ.get("PARADISE_TABLE_VERSIONS", "").strip()
    out: dict[int, int] = {}
    if not raw:
        return out
    for part in raw.split(","):
        if ":" in part:
            t, v = part.split(":", 1)
            try:
                out[int(t)] = int(v)
            except ValueError:
                continue
    return out


# ---------------------------------------------------------------- public API
def _env(name: str) -> str:
    """Env value with pasted whitespace/quotes removed (common dashboard copy-paste slip)."""
    return os.environ.get(name, "").strip().strip("'\"").strip()


def _secret() -> bytes:
    return (_env("PARADISE_QR_SECRET") or _file_data()["qr_secret"]).encode("utf-8")


def staff_key() -> str:
    return _env("PARADISE_STAFF_KEY") or _file_data()["staff_key"]


def is_valid_table(n) -> bool:
    return isinstance(n, int) and not isinstance(n, bool) and TABLE_MIN <= n <= TABLE_MAX


def table_version(n: int) -> int:
    file_v = _file_data().get("versions", {})
    try:
        v_file = int(file_v.get(str(n), 0))
    except (TypeError, ValueError):
        v_file = 0
    return max(v_file, _env_versions().get(n, 0))


def make_token(n: int, version: int | None = None) -> str:
    if not is_valid_table(n):
        raise ValueError(f"table must be {TABLE_MIN}..{TABLE_MAX}")
    v = table_version(n) if version is None else version
    msg = f"paradise-table|{n}|v{v}".encode("utf-8")
    return hmac.new(_secret(), msg, hashlib.sha256).hexdigest()[:TOKEN_LEN]


def verify(table_number, token) -> bool:
    """True only for the exact (table, current-version token) pair."""
    if not is_valid_table(table_number) or not isinstance(token, str):
        return False
    token = token.strip().lower()
    if not _TOKEN_RE.match(token):
        return False
    return hmac.compare_digest(make_token(table_number), token)


def verify_staff(key) -> bool:
    if not isinstance(key, str) or not key:
        return False
    return hmac.compare_digest(staff_key().encode("utf-8"), key.strip().encode("utf-8"))


def table_path(n: int) -> str:
    return f"/table/{n}/{make_token(n)}"


def table_url(n: int, base_url: str | None = None) -> str:
    return f"{(base_url or PUBLIC_BASE_URL).rstrip('/')}{table_path(n)}"


def rotate(n: int) -> int:
    """Invalidate table n's current QR code. Returns the new version."""
    if not is_valid_table(n):
        raise ValueError(f"table must be {TABLE_MIN}..{TABLE_MAX}")
    with _lock:
        data = dict(_file_data())
        versions = dict(data.get("versions", {}))
        new_v = table_version(n) + 1
        versions[str(n)] = new_v
        data["versions"] = versions
        _write_file(data)
        return new_v


def set_version(n: int, version: int) -> None:
    """Align the local version with the server's (used by the POS after a cloud rotation)."""
    if not is_valid_table(n):
        raise ValueError(f"table must be {TABLE_MIN}..{TABLE_MAX}")
    with _lock:
        data = dict(_file_data())
        versions = dict(data.get("versions", {}))
        versions[str(n)] = int(version)
        data["versions"] = versions
        _write_file(data)


def secret_source() -> str:
    """'env' (PARADISE_QR_SECRET), 'file' (table_secrets.json) or 'generated' (invented at startup)."""
    if _env("PARADISE_QR_SECRET"):
        return "env"
    _file_data()
    return "generated" if _cache["generated"] else "file"


def secret_fingerprint() -> str:
    """Short one-way hash of the QR secret: safe to publish, lets two machines compare secrets."""
    return hashlib.sha256(b"paradise-fingerprint|" + _secret()).hexdigest()[:12]


def versions_env_string() -> str:
    """Value to paste into Render's PARADISE_TABLE_VERSIONS so rotations survive restarts."""
    pairs = [(n, table_version(n)) for n in range(TABLE_MIN, TABLE_MAX + 1)]
    return ",".join(f"{n}:{v}" for n, v in pairs if v > 0)


if __name__ == "__main__":
    import sys

    if "--print-secret" in sys.argv:
        print(_secret().decode())
    else:
        print(f"secret source      : {secret_source()}")
        print(f"secret fingerprint : {secret_fingerprint()}")
        print(f"rotated tables     : {versions_env_string() or '(none)'}")
        print(f"table 3 URL        : {table_url(3)}")
