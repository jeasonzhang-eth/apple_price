"""Background scraper that periodically fetches Apple product prices."""

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from config import MAX_SCRAPE_WORKERS, PRODUCT_CATEGORIES
from db import is_data_stale, log_scrape_error, save_products, sync_to_turso
from scraper.apple_scraper import scrape_category_variants
from scraper.regions import REGIONS

logger = logging.getLogger(__name__)

SCRAPE_INTERVAL = 86400  # 24 hours

_scraping = False
_scrape_lock = threading.Lock()
_progress: dict = {}
_progress_lock = threading.Lock()


def is_scraping() -> bool:
    """Check if a scrape is currently in progress."""
    return _scraping


def get_scrape_progress() -> dict:
    """Get current scrape progress.

    Returns dict with keys:
      running: bool
      completed: int  (tasks finished)
      total: int      (total tasks)
      errors: int
    """
    with _progress_lock:
        return dict(_progress)


def _scrape_one(
    category: str, product_path: str, region_key: str, region: dict
) -> tuple[str, str | None]:
    """Scrape a single (category, region) pair.

    Returns (task_key, error_msg_or_None).
    """
    task_key = f"{category}:{region_key}"
    try:
        logger.info("Scraping %s for %s...", category, region_key)
        products = scrape_category_variants(
            region["url_prefix"], product_path, cache_ttl=0
        )
        save_products(category, region_key, region["currency"], products)
        logger.info("  Saved %d products for %s/%s", len(products), category, region_key)
        return task_key, None
    except Exception as e:
        error_msg = str(e)
        logger.error("  Error scraping %s/%s: %s", category, region_key, error_msg)
        log_scrape_error(category, region_key, error_msg)
        return task_key, error_msg


def scrape_all() -> dict[str, str]:
    """Scrape all categories for all regions in parallel, save to SQLite.

    Returns dict of errors: {"category:region": "error msg"}
    """
    global _scraping, _progress
    with _scrape_lock:
        if _scraping:
            return {}
        _scraping = True

    tasks = [
        (category, product_path, region_key, region)
        for category, product_path in PRODUCT_CATEGORIES.items()
        for region_key, region in REGIONS.items()
    ]
    total = len(tasks)
    errors: dict[str, str] = {}

    with _progress_lock:
        _progress = {"running": True, "completed": 0, "total": total, "errors": 0}

    start_time = time.time()
    try:
        with ThreadPoolExecutor(max_workers=MAX_SCRAPE_WORKERS) as executor:
            futures = {
                executor.submit(_scrape_one, cat, path, rk, reg): f"{cat}:{rk}"
                for cat, path, rk, reg in tasks
            }
            for future in as_completed(futures):
                task_key, error_msg = future.result()
                with _progress_lock:
                    _progress["completed"] += 1
                    if error_msg:
                        _progress["errors"] += 1
                        errors[task_key] = error_msg
    finally:
        elapsed = time.time() - start_time
        logger.info("Scrape complete in %.1fs (%d errors)", elapsed, len(errors))

        # Sync local DB → Turso cloud in one batch
        try:
            sync_to_turso()
        except Exception as e:
            logger.error("Failed to sync to Turso: %s", e)

        _scraping = False
        with _progress_lock:
            _progress = {
                "running": False,
                "completed": total,
                "total": total,
                "errors": len(errors),
            }

    return errors


def _scrape_loop():
    """Background loop that scrapes periodically."""
    while True:
        time.sleep(SCRAPE_INTERVAL)
        try:
            logger.info("Starting scheduled scrape...")
            scrape_all()
            logger.info("Scheduled scrape complete")
        except Exception as e:
            logger.error("Scrape loop error: %s", e)


def start_background_scraper():
    """Start the background scraper thread.

    Triggers immediate scrape if data is stale.
    """
    if is_data_stale():
        logger.info("Data is stale or missing, triggering immediate scrape...")
        thread = threading.Thread(target=scrape_all, daemon=True)
        thread.start()

    # Start periodic scraper
    periodic = threading.Thread(target=_scrape_loop, daemon=True)
    periodic.start()
