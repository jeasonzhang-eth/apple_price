"""Application configuration."""

# Cache durations in seconds
PRICE_CACHE_TTL = 3600      # 1 hour
RATE_CACHE_TTL = 86400       # 24 hours

# Scraper settings
REQUEST_DELAY = 0.5          # seconds between requests
USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"

# Product categories
PRODUCT_CATEGORIES = {
    "iphone": "buy-iphone",
    "mac": "buy-mac",
    "ipad": "buy-ipad",
    "watch": "buy-watch",
    "vision": "buy-vision",
}

# BTO scraping (Playwright)
BTO_ENABLED = True
BTO_PAGE_TIMEOUT = 45000        # ms to wait for page load

# Concurrency settings
MAX_SCRAPE_WORKERS = 6          # parallel scrape threads
MAX_CONCURRENT_REQUESTS = 8     # max simultaneous HTTP requests

# Exchange rate API
FRANKFURTER_API = "https://api.frankfurter.app/latest"
TARGET_CURRENCY = "CNY"
