"""Database layer: local SQLite for scraping, Turso for cloud serving."""

import logging
import os
import time
from pathlib import Path

import libsql_experimental as libsql

logger = logging.getLogger(__name__)

TURSO_URL = os.environ.get("TURSO_DATABASE_URL", "")
TURSO_TOKEN = os.environ.get("TURSO_AUTH_TOKEN", "")

LOCAL_DB_PATH = str(Path(__file__).parent / "prices.db")


def _is_cloud() -> bool:
    """Detect if running in cloud / Docker environment."""
    if os.environ.get("RENDER"):
        return True
    if Path("/.dockerenv").exists():
        return True
    return False


IS_CLOUD = _is_cloud()


def get_connection():
    """Get DB connection based on environment.

    - Cloud/Docker: connect to Turso remote.
    - Local: connect to local SQLite file.
    """
    if IS_CLOUD and TURSO_URL:
        return libsql.connect(TURSO_URL, auth_token=TURSO_TOKEN)
    return libsql.connect(LOCAL_DB_PATH)


def _get_turso_connection():
    """Get a direct connection to Turso (for sync only)."""
    if not TURSO_URL:
        raise RuntimeError("TURSO_DATABASE_URL not set, cannot sync")
    return libsql.connect(TURSO_URL, auth_token=TURSO_TOKEN)


def _rows_to_dicts(cursor) -> list[dict]:
    """Convert cursor rows to list of dicts using cursor.description."""
    cols = [d[0] for d in cursor.description]
    return [dict(zip(cols, row)) for row in cursor.fetchall()]


def _row_to_dict(cursor):
    """Fetch one row as dict, or None."""
    row = cursor.fetchone()
    if row is None:
        return None
    cols = [d[0] for d in cursor.description]
    return dict(zip(cols, row))


# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------

def init_db() -> None:
    """Create tables if they don't exist."""
    conn = get_connection()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            region TEXT NOT NULL,
            category TEXT NOT NULL,
            price REAL NOT NULL,
            currency TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT 'static',
            updated_at REAL NOT NULL,
            UNIQUE(name, region, category)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS scrape_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL,
            region TEXT NOT NULL,
            status TEXT NOT NULL,
            message TEXT,
            timestamp REAL NOT NULL
        )
    """)
    conn.commit()
    conn.close()


# ---------------------------------------------------------------------------
# Write (always to local DB)
# ---------------------------------------------------------------------------

def save_products(
    category: str,
    region: str,
    currency: str,
    products: list[dict],
) -> None:
    """Save scraped products to LOCAL database."""
    now = time.time()
    conn = libsql.connect(LOCAL_DB_PATH)
    conn.execute(
        "DELETE FROM products WHERE category = ? AND region = ?",
        (category, region),
    )
    conn.executemany(
        """INSERT INTO products (name, region, category, price, currency, source, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        [(p["name"], region, category, p["price"], currency,
          p.get("source", "static"), now) for p in products],
    )
    conn.execute(
        "INSERT INTO scrape_log (category, region, status, message, timestamp) VALUES (?, ?, ?, ?, ?)",
        (category, region, "ok", f"{len(products)} products", now),
    )
    conn.commit()
    conn.close()


def log_scrape_error(category: str, region: str, error: str) -> None:
    """Log a scraping failure to LOCAL database."""
    conn = libsql.connect(LOCAL_DB_PATH)
    conn.execute(
        "INSERT INTO scrape_log (category, region, status, message, timestamp) VALUES (?, ?, ?, ?, ?)",
        (category, region, "error", error, time.time()),
    )
    conn.commit()
    conn.close()


# ---------------------------------------------------------------------------
# Read (from whichever DB the environment dictates)
# ---------------------------------------------------------------------------

def get_products(category: str, regions: list[str]) -> list[dict]:
    """Get products for a category across specified regions."""
    conn = get_connection()
    placeholders = ",".join("?" for _ in regions)
    cur = conn.execute(
        f"SELECT name, region, price, currency, source FROM products WHERE category = ? AND region IN ({placeholders})",
        (category, *regions),
    )
    result = _rows_to_dicts(cur)
    conn.close()
    return result


def get_scrape_stats() -> list[dict]:
    """Get product counts grouped by category, region, and source."""
    conn = get_connection()
    cur = conn.execute(
        """SELECT category, region, source, COUNT(*) as count,
                  MAX(updated_at) as last_updated
           FROM products
           GROUP BY category, region, source
           ORDER BY category, region, source""",
    )
    result = _rows_to_dicts(cur)
    conn.close()
    return result


def get_last_update(category: str | None = None) -> float | None:
    """Get timestamp of last successful scrape."""
    conn = get_connection()
    if category:
        cur = conn.execute(
            "SELECT MAX(timestamp) as ts FROM scrape_log WHERE status = 'ok' AND category = ?",
            (category,),
        )
    else:
        cur = conn.execute(
            "SELECT MAX(timestamp) as ts FROM scrape_log WHERE status = 'ok'",
        )
    row = _row_to_dict(cur)
    conn.close()
    return row["ts"] if row and row["ts"] else None


def is_data_stale(max_age_seconds: int = 86400) -> bool:
    """Check if data is older than max_age or doesn't exist."""
    last = get_last_update()
    if last is None:
        return True
    return (time.time() - last) > max_age_seconds


# ---------------------------------------------------------------------------
# Sync: local SQLite → Turso (called once after scrape completes)
# ---------------------------------------------------------------------------

def sync_to_turso(batch_size: int = 200) -> None:
    """Push all data from local SQLite to Turso cloud DB.

    Uses INSERT OR REPLACE in batches so:
    - UNIQUE(name, region, category) prevents duplicates
    - If sync is interrupted mid-way, already-written batches are valid
    - Next sync will overwrite with fresh data
    """
    if not TURSO_URL:
        logger.warning("TURSO_DATABASE_URL not set, skipping sync")
        return

    local = libsql.connect(LOCAL_DB_PATH)
    remote = _get_turso_connection()

    # Ensure remote tables exist
    remote.execute("""
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            region TEXT NOT NULL,
            category TEXT NOT NULL,
            price REAL NOT NULL,
            currency TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT 'static',
            updated_at REAL NOT NULL,
            UNIQUE(name, region, category)
        )
    """)
    remote.execute("""
        CREATE TABLE IF NOT EXISTS scrape_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL,
            region TEXT NOT NULL,
            status TEXT NOT NULL,
            message TEXT,
            timestamp REAL NOT NULL
        )
    """)
    remote.commit()

    # --- Sync products in batches ---
    cur = local.execute(
        "SELECT name, region, category, price, currency, source, updated_at FROM products"
    )
    products = cur.fetchall()
    total = len(products)

    for i in range(0, total, batch_size):
        batch = products[i : i + batch_size]
        remote.executemany(
            """INSERT OR REPLACE INTO products (name, region, category, price, currency, source, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            batch,
        )
        remote.commit()
        logger.info("  Synced products %d/%d", min(i + batch_size, total), total)

    # --- Sync scrape_log (latest per category/region only) ---
    cur = local.execute(
        """SELECT category, region, status, message, timestamp FROM scrape_log
           WHERE id IN (
               SELECT MAX(id) FROM scrape_log GROUP BY category, region
           )"""
    )
    logs = cur.fetchall()
    local.close()

    # Clear old logs on remote and insert fresh
    remote.execute("DELETE FROM scrape_log")
    if logs:
        remote.executemany(
            "INSERT INTO scrape_log (category, region, status, message, timestamp) VALUES (?, ?, ?, ?, ?)",
            logs,
        )
    remote.commit()
    remote.close()

    logger.info("Sync complete: %d products, %d log entries", total, len(logs))
