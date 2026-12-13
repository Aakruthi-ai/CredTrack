"""Database + JWT auth helpers for CredTrack.

SQLite by default (a local file). Set DATABASE_URL to a postgres:// URL (for example a free Neon database)
and the same code runs on Postgres, so data survives redeploys on hosts with no disk.
"""
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import jwt

HERE = Path(__file__).parent
# On a host with a persistent disk, point DATA_DIR at it so accounts survive redeploys.
DATA_DIR = Path(os.environ.get("DATA_DIR", str(HERE)))
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "app.db"
SECRET_FILE = DATA_DIR / ".jwt_secret"

# Production: set the JWT_SECRET environment variable. Locally, a random one is created once and saved.
JWT_SECRET = os.environ.get("JWT_SECRET", "").strip()
if not JWT_SECRET:
    if SECRET_FILE.exists():
        JWT_SECRET = SECRET_FILE.read_text().strip()
    else:
        JWT_SECRET = secrets.token_urlsafe(48)
        SECRET_FILE.write_text(JWT_SECRET)
        try:
            SECRET_FILE.chmod(0o600)
        except OSError:
            pass

_RAW_DB_URL = os.environ.get("DATABASE_URL", "").strip()


def _clean_db_url(raw: str) -> str:
    """Accept what people actually paste: quotes, a leading "psql ", the old postgres:// name."""
    m = re.search(r"postgres(?:ql)?://[^\s'\"]+", raw)
    if not m:
        return raw.strip()
    url = m.group(0)
    return "postgresql://" + url.split("://", 1)[1]


DATABASE_URL = _clean_db_url(_RAW_DB_URL)
USE_PG = DATABASE_URL.startswith("postgresql://")
DB_BACKEND = "postgresql" if USE_PG else "sqlite"
DB_WARNING = ("DATABASE_URL is set but is not a postgresql:// link, so SQLite is used and accounts are lost on every restart."
              if (_RAW_DB_URL and not USE_PG) else None)
print(f"[credtrack] database: {DB_BACKEND}" + (f" WARNING: {DB_WARNING}" if DB_WARNING else ""), flush=True)
if USE_PG:
    import psycopg2
    import psycopg2.extras

JWT_ALG = "HS256"
JWT_EXPIRE_DAYS = 7
PBKDF2_ITER = 200_000


_NEW_COLS = [("score", "INTEGER"), ("rule_triggered", "INTEGER DEFAULT 0"),
             ("round", "INTEGER DEFAULT 1"), ("annual_income", "REAL"),
             ("loan_amount", "REAL"), ("instalment_amount", "REAL"), ("reason", "TEXT")]

_SQLITE_SCHEMA = """
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        email TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        full_name TEXT,
        work_phone TEXT,
        home_phone TEXT,
        email_address TEXT,
        monthly_budget REAL,
        email_verified INTEGER DEFAULT 1,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS email_codes (
        email TEXT PRIMARY KEY,
        code_hash TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        attempts INTEGER DEFAULT 0,
        last_sent TEXT NOT NULL,
        window_start TEXT NOT NULL,
        sends INTEGER DEFAULT 1
    );
    CREATE TABLE IF NOT EXISTS expenses (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        amount REAL NOT NULL,
        category TEXT NOT NULL,
        description TEXT,
        expense_date TEXT NOT NULL,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id)
    );
    CREATE INDEX IF NOT EXISTS idx_expenses_user_date ON expenses(user_id, expense_date);
    CREATE TABLE IF NOT EXISTS streaks (
        user_id INTEGER PRIMARY KEY,
        current_streak INTEGER DEFAULT 0,
        longest_streak INTEGER DEFAULT 0,
        last_activity TEXT,
        FOREIGN KEY (user_id) REFERENCES users(id)
    );
    CREATE TABLE IF NOT EXISTS applications (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        risk REAL NOT NULL,
        decision TEXT NOT NULL,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id)
    );
"""

# Same tables for Postgres. created_at stays TEXT in the same "YYYY-MM-DD HH:MM:SS" UTC format as SQLite.
_NOW = "to_char(now() at time zone 'utc', 'YYYY-MM-DD HH24:MI:SS')"
_PG_SCHEMA = [
    f"""CREATE TABLE IF NOT EXISTS users (
        id SERIAL PRIMARY KEY, email TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL, full_name TEXT,
        work_phone TEXT, home_phone TEXT, email_address TEXT, monthly_budget DOUBLE PRECISION,
        email_verified INTEGER DEFAULT 1, created_at TEXT DEFAULT ({_NOW}))""",
    """CREATE TABLE IF NOT EXISTS email_codes (
        email TEXT PRIMARY KEY, code_hash TEXT NOT NULL, expires_at TEXT NOT NULL, attempts INTEGER DEFAULT 0,
        last_sent TEXT NOT NULL, window_start TEXT NOT NULL, sends INTEGER DEFAULT 1)""",
    f"""CREATE TABLE IF NOT EXISTS expenses (
        id SERIAL PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), amount DOUBLE PRECISION NOT NULL,
        category TEXT NOT NULL, description TEXT, expense_date TEXT NOT NULL, created_at TEXT DEFAULT ({_NOW}))""",
    "CREATE INDEX IF NOT EXISTS idx_expenses_user_date ON expenses(user_id, expense_date)",
    """CREATE TABLE IF NOT EXISTS streaks (
        user_id INTEGER PRIMARY KEY REFERENCES users(id), current_streak INTEGER DEFAULT 0,
        longest_streak INTEGER DEFAULT 0, last_activity TEXT)""",
    f"""CREATE TABLE IF NOT EXISTS applications (
        id SERIAL PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), risk DOUBLE PRECISION NOT NULL,
        decision TEXT NOT NULL, created_at TEXT DEFAULT ({_NOW}))""",
]


def init_db():
    with get_conn() as conn:
        if USE_PG:
            for stmt in _PG_SCHEMA:
                conn.execute(stmt)
            for col, ddl in _NEW_COLS:
                conn.execute(f"ALTER TABLE applications ADD COLUMN IF NOT EXISTS {col} "
                             f"{ddl.replace('REAL', 'DOUBLE PRECISION')}")
            # accounts made before email verification existed count as verified
            conn.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS email_verified INTEGER DEFAULT 1")
            return
        conn.executescript(_SQLITE_SCHEMA)
        # Older databases only had risk + decision. Add the newer columns without losing history.
        have = {r["name"] for r in conn.execute("PRAGMA table_info(applications)")}
        for col, ddl in _NEW_COLS:
            if col not in have:
                conn.execute(f"ALTER TABLE applications ADD COLUMN {col} {ddl}")
        if "email_verified" not in {r["name"] for r in conn.execute("PRAGMA table_info(users)")}:
            conn.execute("ALTER TABLE users ADD COLUMN email_verified INTEGER DEFAULT 1")


class _PgResult:
    """Looks like a sqlite3 cursor: fetchone/fetchall give dict rows, lastrowid is the new id."""
    def __init__(self, cur, lastrowid=None):
        self._cur, self.lastrowid = cur, lastrowid

    def fetchone(self):
        return self._cur.fetchone() if self._cur.description else None

    def fetchall(self):
        return self._cur.fetchall() if self._cur.description else []

    def __iter__(self):
        return iter(self.fetchall())


class _PgConn:
    """Lets the rest of the code keep its sqlite-style `conn.execute("... ?", params)` calls."""
    _ID_TABLES = re.compile(r"^\s*INSERT\s+INTO\s+(users|expenses|applications)\b", re.I)

    def __init__(self, raw):
        self.raw = raw

    def execute(self, sql, params=()):
        add_id = bool(self._ID_TABLES.match(sql)) and "returning" not in sql.lower()
        if add_id:
            sql += " RETURNING id"
        cur = self.raw.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        cur.execute(sql.replace("?", "%s"), tuple(params))
        lastrowid = cur.fetchone()["id"] if add_id else None
        return _PgResult(cur, lastrowid)


@contextmanager
def get_conn():
    if USE_PG:
        raw = psycopg2.connect(DATABASE_URL, connect_timeout=15)
        try:
            yield _PgConn(raw)
            raw.commit()
        except Exception:
            raw.rollback()
            raise
        finally:
            raw.close()
        return
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    key = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ITER, dklen=32)
    return f"{salt.hex()}:{key.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt_hex, key_hex = stored.split(":")
        key = hashlib.pbkdf2_hmac("sha256", password.encode(),
                                  bytes.fromhex(salt_hex), PBKDF2_ITER, dklen=32)
        return hmac.compare_digest(key.hex(), key_hex)
    except Exception:
        return False


CODE_MINUTES = 10        # how long a code works
CODE_MAX_TRIES = 5       # wrong guesses before the code is burned
RESEND_SECONDS = 60      # wait between two emails
MAX_SENDS_PER_HOUR = 5


def new_code() -> str:
    return f"{secrets.randbelow(10**6):06d}"


def hash_code(email: str, code: str) -> str:
    return hmac.new(JWT_SECRET.encode(), f"{email}:{code}".encode(), hashlib.sha256).hexdigest()


def create_token(user_id: int) -> str:
    return jwt.encode({"sub": str(user_id),
                       "exp": datetime.now(timezone.utc) + timedelta(days=JWT_EXPIRE_DAYS)},
                      JWT_SECRET, algorithm=JWT_ALG)


def decode_token(token: str) -> Optional[int]:
    try:
        return int(jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALG])["sub"])
    except Exception:
        return None


def touch_streak(user_id: int) -> dict:
    today = date.today().isoformat()
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM streaks WHERE user_id = ?", (user_id,)).fetchone()
        if not row:
            conn.execute("INSERT INTO streaks (user_id, current_streak, longest_streak, last_activity) "
                         "VALUES (?, 1, 1, ?)", (user_id, today))
            return {"current_streak": 1, "longest_streak": 1}
        if row["last_activity"] == today:
            return {"current_streak": row["current_streak"],
                    "longest_streak": row["longest_streak"]}
        new = row["current_streak"] + 1 if row["last_activity"] == yesterday else 1
        longest = max(row["longest_streak"], new)
        conn.execute("UPDATE streaks SET current_streak = ?, longest_streak = ?, last_activity = ? "
                     "WHERE user_id = ?", (new, longest, today, user_id))
        return {"current_streak": new, "longest_streak": longest}


def read_streak(user_id: int) -> dict:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM streaks WHERE user_id = ?", (user_id,)).fetchone()
    if not row:
        return {"current_streak": 0, "longest_streak": 0, "last_activity": None}
    current = row["current_streak"]
    if row["last_activity"] and (date.today() - date.fromisoformat(row["last_activity"])).days > 1:
        current = 0
    return {"current_streak": current, "longest_streak": row["longest_streak"],
            "last_activity": row["last_activity"]}