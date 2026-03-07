"""SQLite database for storing scraped Apple product prices."""

import os
import sqlite3
import time
from pathlib import Path

DB_PATH = Path(os.environ.get("DATABASE_PATH", Path(__file__).parent / "prices.db"))


def get_connection() -> sqlite3.Connection:
    """Get a SQLite connection with row factory enabled."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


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
    # Migrate: add source column if missing (existing DB)
    cols = [r[1] for r in conn.execute("PRAGMA table_info(products)").fetchall()]
    if "source" not in cols:
        conn.execute("ALTER TABLE products ADD COLUMN source TEXT NOT NULL DEFAULT 'static'")
        conn.commit()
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


def save_products(
    category: str,
    region: str,
    currency: str,
    products: list[dict],
) -> None:
    """Save scraped products to database, replacing old data for this category+region."""
    now = time.time()
    conn = get_connection()
    # Delete old data for this category+region
    conn.execute(
        "DELETE FROM products WHERE category = ? AND region = ?",
        (category, region),
    )
    # Insert new data
    conn.executemany(
        """INSERT INTO products (name, region, category, price, currency, source, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        [(p["name"], region, category, p["price"], currency,
          p.get("source", "static"), now) for p in products],
    )
    # Log success
    conn.execute(
        "INSERT INTO scrape_log (category, region, status, message, timestamp) VALUES (?, ?, ?, ?, ?)",
        (category, region, "ok", f"{len(products)} products", now),
    )
    conn.commit()
    conn.close()


def log_scrape_error(category: str, region: str, error: str) -> None:
    """Log a scraping failure."""
    conn = get_connection()
    conn.execute(
        "INSERT INTO scrape_log (category, region, status, message, timestamp) VALUES (?, ?, ?, ?, ?)",
        (category, region, "error", error, time.time()),
    )
    conn.commit()
    conn.close()


def get_products(category: str, regions: list[str]) -> list[dict]:
    """Get products for a category across specified regions."""
    conn = get_connection()
    placeholders = ",".join("?" for _ in regions)
    rows = conn.execute(
        f"SELECT name, region, price, currency, source FROM products WHERE category = ? AND region IN ({placeholders})",
        [category, *regions],
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_scrape_stats() -> list[dict]:
    """Get product counts grouped by category, region, and source."""
    conn = get_connection()
    rows = conn.execute(
        """SELECT category, region, source, COUNT(*) as count,
                  MAX(updated_at) as last_updated
           FROM products
           GROUP BY category, region, source
           ORDER BY category, region, source""",
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_last_update(category: str | None = None) -> float | None:
    """Get timestamp of last successful scrape, optionally filtered by category."""
    conn = get_connection()
    if category:
        row = conn.execute(
            "SELECT MAX(timestamp) as ts FROM scrape_log WHERE status = 'ok' AND category = ?",
            (category,),
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT MAX(timestamp) as ts FROM scrape_log WHERE status = 'ok'",
        ).fetchone()
    conn.close()
    return row["ts"] if row and row["ts"] else None


def is_data_stale(max_age_seconds: int = 86400) -> bool:
    """Check if data is older than max_age or doesn't exist."""
    last = get_last_update()
    if last is None:
        return True
    return (time.time() - last) > max_age_seconds
