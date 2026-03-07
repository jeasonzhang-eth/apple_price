"""Scrape Apple store pages for product pricing."""

import re
import threading
import time
from urllib.parse import unquote

import requests
from bs4 import BeautifulSoup

from config import MAX_CONCURRENT_REQUESTS, PRICE_CACHE_TTL, REQUEST_DELAY, USER_AGENT

_price_cache: dict[str, tuple[float, list]] = {}
_cache_lock = threading.Lock()
_request_semaphore = threading.Semaphore(MAX_CONCURRENT_REQUESTS)


def build_store_url(region_prefix: str, product_path: str) -> str:
    """Build Apple store URL for a given region and product category."""
    if region_prefix:
        return f"https://www.apple.com/{region_prefix}/shop/{product_path}/"
    return f"https://www.apple.com/shop/{product_path}/"


def build_detail_url(region_prefix: str, product_path: str, slug: str) -> str:
    """Build Apple store detail page URL for a specific sub-product."""
    if region_prefix:
        return f"https://www.apple.com/{region_prefix}/shop/{product_path}/{slug}"
    return f"https://www.apple.com/shop/{product_path}/{slug}"


def fetch_page(url: str) -> str:
    """Fetch a page with proper headers and concurrency limiting."""
    headers = {"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"}
    with _request_semaphore:
        time.sleep(REQUEST_DELAY)
        resp = requests.get(url, headers=headers, timeout=15)
        resp.raise_for_status()
        return resp.text


def _clean_html_text(text: str) -> str:
    """Remove HTML entities and tags, normalize whitespace."""
    text = text.replace("&nbsp;", " ").replace("&amp;", "&")
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def normalize_product_name(name: str) -> str:
    """Normalize product name for cross-region matching.

    Different regions use different conjunctions:
    EN: "iPhone 17 Pro & iPhone 17 Pro Max"
    JP: "iPhone 17 Pro と iPhone 17 Pro Max"
    CN: "iPhone 17 Pro 和 iPhone 17 Pro Max"
    """
    name = re.sub(r"\s*(?:と|和|及|und|et)\s+", " & ", name)
    name = re.sub(r"\s+(?:y|e)\s+", " & ", name)
    name = re.sub(r"\s+", " ", name).strip()
    return name


def _parse_price_string(raw: str) -> float | None:
    """Parse a price string like '1099.00', 'RMB 8,999', '¥179,800' to float."""
    cleaned = re.sub(r"[^\d.,]", "", raw)
    if not cleaned:
        return None
    if "," in cleaned and "." in cleaned:
        if cleaned.rindex(",") > cleaned.rindex("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif "," in cleaned:
        parts = cleaned.split(",")
        if len(parts[-1]) == 3:
            cleaned = cleaned.replace(",", "")
        else:
            cleaned = cleaned.replace(",", ".")
    try:
        return float(cleaned)
    except ValueError:
        return None


def strip_color_from_name(name: str) -> str:
    """Strip color suffix from product name for deduplication.

    iPad style: "11-inch iPad Pro Wi-Fi 2TB with standard glass - Space Black"
      -> "11-inch iPad Pro Wi-Fi 2TB with standard glass"
    iPhone style: "iPhone 17 Pro Max 256GB Cosmic Orange"
      -> "iPhone 17 Pro Max 256GB"

    Also normalizes non-breaking spaces (\\xa0) to regular spaces.
    """
    name = name.replace("\xa0", " ").replace("\u2011", "-")
    name = re.sub(r"\s+", " ", name).strip()

    # iPad/Watch style: "... - Color"
    if " - " in name:
        return name.rsplit(" - ", 1)[0].strip()

    # iPhone style: "... 256GB Color Name" -> keep up to and including capacity
    m = re.match(r"(.+?\d+\s*(?:GB|TB))\b", name, re.IGNORECASE)
    if m:
        return m.group(1).strip()

    return name


def extract_sub_product_slugs(html: str, product_path: str) -> list[str]:
    """Extract sub-product detail page slugs from a category listing page.

    Finds URLs like /shop/buy-iphone/iphone-17-pro and returns slugs.
    """
    slugs = set()
    pattern = rf"/shop/{re.escape(product_path)}/([a-z0-9][a-z0-9-]+)"
    for m in re.finditer(pattern, html):
        slug = m.group(1)
        if slug not in ("carrier-offers", "trade-in", "accessories"):
            slugs.add(slug)
    return sorted(slugs)


def parse_variants_from_detail(html: str) -> list[dict]:
    """Extract all SKU variants from a product detail page.

    Parses the analytics-friendly products array embedded in script tags:
    {"sku":"...","partNumber":"...","price":{"fullPrice":N},"category":"...","name":"..."}

    Works for iPhone, iPad, and Mac config pages.
    Returns list of {"name": str, "price": float}.
    Colors are stripped since same-capacity variants have identical prices.
    """
    variants: dict[str, float] = {}
    pattern = (
        r'\{"sku":"[^"]+","partNumber":"[^"]+","price":\{"fullPrice":([0-9.]+)\},'
        r'"category":"[^"]+","name":"([^"]+)"\}'
    )

    for m in re.finditer(pattern, html):
        price = float(m.group(1))
        full_name = m.group(2)
        variant_name = strip_color_from_name(full_name)

        if variant_name not in variants:
            variants[variant_name] = price

    return [{"name": name, "price": price} for name, price in sorted(variants.items())]


def parse_prices_from_html(html: str) -> list[dict]:
    """Extract product names and starting prices from Apple store listing page.

    Used as fallback when detail page variant extraction is not available.
    """
    products: list[dict] = []
    soup = BeautifulSoup(html, "html.parser")

    for script in soup.find_all("script"):
        text = script.string or ""
        if "productPrice" not in text:
            continue

        headlines = [
            (m.start(), _clean_html_text(m.group(1)))
            for m in re.finditer(r'"headline"\s*:\s*"([^"]+)"', text)
        ]
        prices = []
        for m in re.finditer(
            r'"raw"\s*:\s*\{[^}]*"price"\s*:\s*"([^"]+)"', text
        ):
            price_val = _parse_price_string(m.group(1))
            if price_val is not None:
                prices.append((m.start(), price_val))

        if not headlines or not prices:
            continue

        for _hpos, htext in headlines:
            if not htext or any(
                kw in htext.lower()
                for kw in ("accessories", "配件", "アクセサリ", "zubehör", "适合")
            ):
                continue
            for ppos, pprice in prices:
                if ppos > _hpos and pprice > 0:
                    products.append({
                        "name": normalize_product_name(htext),
                        "price": pprice,
                    })
                    break

    return products


# === Mac configuration parsing ===

_MAC_COLORS = frozenset({
    "midnight", "starlight", "silver", "gold", "pink", "green", "blue",
    "purple", "orange", "yellow", "red",
})

_MAC_COLOR_PAIRS = frozenset({
    "sky-blue", "space-black", "space-gray",
})

_MAC_PRODUCT_NAMES = {
    "macbook-air": "MacBook Air",
    "macbook-pro": "MacBook Pro",
    "macbook-neo": "MacBook",
    "imac": "iMac",
    "mac-mini": "Mac mini",
    "mac-studio": "Mac Studio",
    "mac-pro": "Mac Pro",
    "studio-display": "Studio Display",
}


def _mac_config_dedup_key(slug: str) -> str:
    """Build dedup key from spec-relevant parts, ignoring color words.

    Works across all locales by extracting only segments containing digits,
    since color words (midnight, スカイブルー, himmelblau) never contain digits.
    """
    decoded = unquote(slug).replace("\u2011", "-").lower()
    parts = []
    for segment in re.split(r"[-\s]+", decoded):
        if re.search(r"\d", segment):
            parts.append(segment)
    return "-".join(parts)


def parse_mac_config_name(sub_slug: str, config_slug: str) -> str:
    """Build human-readable name from Mac sub-product and config slug.

    Works across all locales. Spec parts (m5, gb, tb, cpu, gpu) are
    universal; locale-specific words (inch/インチ/zoll, memory/メモリ/arbeitsspeicher)
    are matched flexibly.

    Example: ("macbook-air", "13-inch-midnight-m5-chip-10-core-cpu-10-core-gpu-24gb-memory-512gb-storage")
    -> "MacBook Air 13\" M5 10/10 24GB 512GB"
    """
    decoded = unquote(config_slug).replace("\u2011", "-").lower()
    product = _MAC_PRODUCT_NAMES.get(sub_slug, sub_slug.replace("-", " ").title())
    parts = []

    # Screen size: number before inch/インチ/zoll/pouces/pollici/นิ้ว/inç/모델
    m = re.search(r"(\d+)[\w-]*(?:inch|インチ|zoll|pouces|pollici|นิ้ว|inç|모델)", decoded)
    if m:
        parts.append(f'{m.group(1)}"')

    # Chip: m followed by digit, optionally -pro/-max/-ultra
    m = re.search(r"(m\d+)(?:[\s-]+(pro|max|ultra))?", decoded)
    if m:
        chip = m.group(1).upper()
        if m.group(2):
            chip += " " + m.group(2).upper()
        parts.append(chip)

    # CPU/GPU cores: find N-core/N-lõi/N-コア patterns in order.
    # EN: "10-core-cpu-10-core-gpu", TH: "cpu-แบบ-10-core-gpu-แบบ-10-core",
    # VN: "cpu-10-lõi-gpu-10-lõi" — first match is CPU, second is GPU.
    core_matches = list(re.finditer(r"(\d+)[-\s]?(?:core|lõi|コア|kern|코어|çekirdekli)", decoded))
    if len(core_matches) >= 2:
        parts.append(f"{core_matches[0].group(1)}/{core_matches[1].group(1)}")

    # Memory: first Xgb (before storage)
    # Find all Ngb and Ntb occurrences; memory is first gb, storage is last gb/tb
    # Allow optional hyphen between number and unit (DE uses "16-gb-arbeitsspeicher")
    gb_matches = list(re.finditer(r"(\d+)[-\s]?gb", decoded))
    tb_matches = list(re.finditer(r"(\d+)[-\s]?tb", decoded))

    if len(gb_matches) >= 2:
        # First gb is memory, last is storage
        parts.append(f"{gb_matches[0].group(1)}GB")
        parts.append(f"{gb_matches[-1].group(1)}GB")
    elif len(gb_matches) == 1 and tb_matches:
        # gb is memory, tb is storage
        parts.append(f"{gb_matches[0].group(1)}GB")
        parts.append(f"{tb_matches[-1].group(1)}TB")
    elif len(gb_matches) == 1:
        # Single gb value: >=256 is storage, otherwise memory
        val = int(gb_matches[0].group(1))
        parts.append(f"{val}GB")
    elif tb_matches:
        parts.append(f"{tb_matches[-1].group(1)}TB")

    if parts:
        return f"{product} {' '.join(parts)}"
    return product


def extract_mac_config_slugs(html: str, product_path: str, sub_slug: str) -> list[str]:
    """Extract unique Mac config slugs from a sub-product buyflow page.

    Mac detail pages contain links to specific configurations.
    URLs may be localized (EN: 13-inch-..., JP: 13%E3%82%A4%E3%83%B3%E3%83%81-...,
    DE: 13-zoll-...) so we match any non-whitespace/non-quote characters.

    Returns deduplicated slugs (same spec, different colors -> one slug).
    """
    pattern = rf'/shop/{re.escape(product_path)}/{re.escape(sub_slug)}/([^\s"\'><]+)'
    all_configs = set()
    for m in re.finditer(pattern, html):
        config = m.group(1)
        decoded = unquote(config).lower()
        # Must contain memory/storage indicators (gb or tb)
        if re.search(r"\d+\s*gb", decoded) or re.search(r"\d+\s*tb", decoded):
            all_configs.add(config)

    seen: dict[str, str] = {}
    for slug in sorted(all_configs):
        key = _mac_config_dedup_key(slug)
        if key not in seen:
            seen[key] = slug
    return sorted(seen.values())


# === Watch/Vision priceKey parsing ===

_WATCH_PRODUCT_LINES = {
    "apple-watch": "Series 10",
    "apple-watch-se": "SE",
    "apple-watch-ultra": "Ultra 2",
    "apple-watch-hermes": "Hermès",
    "apple-watch-hermes-ultra": "Hermès Ultra",
}


def _humanize_pricekey(key: str, sub_slug: str = "") -> str | None:
    """Convert priceKey identifier to human-readable product name.

    Examples:
      "watch_cases-aluminum-42mm-gps" -> "Apple Watch Series 10 42mm Aluminum GPS"
      "watch_cases-49mm" -> "Apple Watch Ultra 2 49mm"
      "apple_vision_pro_2025-256gb" -> "Apple Vision Pro 256GB"
    """
    # Watch: watch_cases-{material}-{size}-{connectivity}
    m = re.match(r"watch_cases-(\w+)-(\d+mm)-(\w+)", key)
    if m:
        material = m.group(1).title()
        size = m.group(2)
        conn = m.group(3)
        conn_display = "GPS+Cellular" if "cell" in conn.lower() else "GPS"
        line = _WATCH_PRODUCT_LINES.get(sub_slug, "")
        prefix = f"Apple Watch {line} " if line else "Apple Watch "
        return f"{prefix}{size} {material} {conn_display}".strip()

    # Watch single-dimension (Ultra): watch_cases-{size}
    m = re.match(r"watch_cases-(\d+mm)$", key)
    if m:
        line = _WATCH_PRODUCT_LINES.get(sub_slug, "")
        prefix = f"Apple Watch {line} " if line else "Apple Watch "
        return f"{prefix}{m.group(1)}".strip()

    # Vision Pro: apple_vision_pro_YEAR-{storage}
    m = re.match(r"apple_vision_pro_\d+-(\d+[gt]b)", key, re.IGNORECASE)
    if m:
        return f"Apple Vision Pro {m.group(1).upper()}"

    return None


def parse_pricekey_variants(html: str, sub_slug: str = "") -> list[dict]:
    """Parse priceKey-based pricing for Watch and Vision Pro pages.

    These pages embed pricing as:
    "watch_cases-aluminum-42mm-gps": {"...", "amount": 399.00, ...}
    "apple_vision_pro_2025-256gb": {"...", "amount": 3499.00, ...}

    Returns list of {"name": str, "price": float}.
    """
    variants: dict[str, float] = {}

    pattern = (
        r'"([a-z][a-z0-9_]*(?:-[a-z0-9]+)+)"'
        r'\s*:\s*\{[^}]*?"amount":\s*(\d+\.?\d*)'
    )

    for m in re.finditer(pattern, html):
        key = m.group(1)
        price = float(m.group(2))
        if price <= 0:
            continue
        name = _humanize_pricekey(key, sub_slug)
        if name and name not in variants:
            variants[name] = price

    return [{"name": name, "price": price} for name, price in sorted(variants.items())]


# === Main scraping orchestrator ===

def scrape_category_variants(
    region_prefix: str, product_path: str, cache_ttl: int = PRICE_CACHE_TTL
) -> list[dict]:
    """Scrape all SKU variants for a product category in a specific region.

    Strategy per category:
    - iPhone/iPad: detail pages have products array with all SKU variants
    - Mac: detail pages have config URLs; fetch each config for price
    - Watch/Vision: detail pages have priceKey format with amounts

    Returns list of {"name": str, "price": float}.
    """
    cache_key = f"variants:{region_prefix}:{product_path}"
    now = time.time()

    with _cache_lock:
        if cache_key in _price_cache:
            cached_time, cached_data = _price_cache[cache_key]
            if (now - cached_time) < cache_ttl:
                return cached_data

    listing_url = build_store_url(region_prefix, product_path)
    listing_html = fetch_page(listing_url)
    slugs = extract_sub_product_slugs(listing_html, product_path)

    all_variants: list[dict] = []
    seen: set[str] = set()

    is_mac = "buy-mac" in product_path

    for slug in slugs:
        try:
            detail_url = build_detail_url(region_prefix, product_path, slug)
            detail_html = fetch_page(detail_url)

            if is_mac:
                # Mac: extract config URLs, build name from slug, get price
                config_slugs = extract_mac_config_slugs(
                    detail_html, product_path, slug
                )
                for config in config_slugs:
                    try:
                        config_url = build_detail_url(
                            region_prefix, product_path, f"{slug}/{config}"
                        )
                        config_html = fetch_page(config_url)
                        config_variants = parse_variants_from_detail(config_html)
                        if config_variants:
                            name = parse_mac_config_name(slug, config)
                            price = config_variants[0]["price"]
                            if name not in seen:
                                seen.add(name)
                                all_variants.append({"name": name, "price": price})
                    except Exception:
                        continue

                # BTO: extract additional configs via Playwright
                try:
                    from scraper.mac_bto import scrape_mac_bto_variants

                    if config_slugs:
                        bto_url = build_detail_url(
                            region_prefix, product_path,
                            f"{slug}/{config_slugs[0]}"
                        )
                        bto_variants = scrape_mac_bto_variants(
                            region_prefix, product_path, slug,
                            bto_url, seen,
                        )
                        for v in bto_variants:
                            if v["name"] not in seen:
                                seen.add(v["name"])
                                v["source"] = "bto"
                                all_variants.append(v)
                except ImportError:
                    pass
            else:
                # Try products array first (iPhone/iPad)
                variants = parse_variants_from_detail(detail_html)
                if not variants:
                    # Try priceKey format (Watch/Vision)
                    variants = parse_pricekey_variants(detail_html, slug)
                for v in variants:
                    if v["name"] not in seen:
                        seen.add(v["name"])
                        all_variants.append(v)
        except Exception:
            continue

    if not all_variants:
        all_variants = parse_prices_from_html(listing_html)

    # Filter out nano-texture variants (keep standard finish only)
    all_variants = [
        v for v in all_variants
        if "nano-texture" not in v["name"].lower()
        and "nano texture" not in v["name"].lower()
    ]

    with _cache_lock:
        _price_cache[cache_key] = (now, all_variants)
    return all_variants


# Keep for backward compatibility
def scrape_region_prices(
    region_prefix: str, product_path: str, cache_ttl: int = PRICE_CACHE_TTL
) -> list[dict]:
    """Scrape starting prices for a product category (listing page only)."""
    cache_key = f"{region_prefix}:{product_path}"
    now = time.time()

    with _cache_lock:
        if cache_key in _price_cache:
            cached_time, cached_data = _price_cache[cache_key]
            if (now - cached_time) < cache_ttl:
                return cached_data

    url = build_store_url(region_prefix, product_path)
    html = fetch_page(url)
    products = parse_prices_from_html(html)

    with _cache_lock:
        _price_cache[cache_key] = (now, products)
    return products
