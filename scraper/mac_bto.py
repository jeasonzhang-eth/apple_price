"""Playwright-based Mac BTO configuration scraper.

Extracts full BTO pricing (memory/storage upgrades) by interacting with
Apple's step-1 configurator.  For each chip × screen × core-count combo,
selects the options via label clicks, then reads the memory and storage
upgrade options with their delta prices from the DOM.

Total BTO price = base_price + memory_delta + storage_delta.
"""

import logging
import re

from config import BTO_ENABLED, BTO_PAGE_TIMEOUT

logger = logging.getLogger(__name__)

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

# JS: extract all standard-finish base products with prices from bootstrap.
_BOOTSTRAP_EXTRACT_JS = """() => {
    const bs = window.PRODUCT_SELECTION_BOOTSTRAP;
    if (!bs || !bs.productSelectionData) return [];

    const psd = bs.productSelectionData;
    const products = psd.products || [];
    const prices = (psd.mainDisplayValues || {}).prices
                || psd.prices
                || {};

    const results = [];
    const seen = new Set();

    for (const p of products) {
        const key = p.priceKey;
        if (!key || typeof key !== 'string' || seen.has(key)) continue;
        seen.add(key);

        // Skip nano-texture
        const dims = p.dimensions || {};
        if ((dims['display-dimensionFinish'] || '').toLowerCase().includes('nano')) continue;

        const pd = prices[key];
        if (!pd || !pd.currentPrice) continue;

        let price = 0;
        const cp = pd.currentPrice;
        if (cp.raw_amount) {
            price = parseFloat(String(cp.raw_amount).replace(/[^0-9.]/g, '')) || 0;
        } else if (typeof cp.amount === 'string') {
            price = parseFloat(cp.amount.replace(/[^0-9.]/g, '')) || 0;
        } else if (typeof cp.amount === 'number') {
            price = cp.amount;
        }
        if (price <= 0) continue;

        results.push({key, price, dims, type: p.type || ''});
    }
    return results;
}"""


def _parse_delta_price(label_text: str) -> float:
    """Parse upgrade delta price from label text.

    Handles multiple formats:
      "48GB+ $400.00"      (US)
      "48GB+ RMB 3,000"    (CN)
      "48GB+ ¥30,000"      (JP)
      "48GB+ £300.00"      (UK)
      "48GB+ A$600.00"     (AU)
      "24GBIncluded"        (base option)
      "24GB已含"            (CN base)
    """
    # Look for + sign followed by price, or price followed by +
    m = re.search(r"\+\s*(.+)$", label_text)
    if not m:
        # Korean format: "24GB₩300,000 +"
        m2 = re.search(r"(\d[\d.,]+)\s*\+", label_text)
        if not m2:
            return 0.0
        price_str = m2.group(1)
    else:
        price_str = m.group(1)
    # Strip everything except digits, dots, and commas
    cleaned = re.sub(r"[^\d.,]", "", price_str)
    if not cleaned:
        return 0.0
    # Handle comma as thousands separator vs decimal
    if "," in cleaned and "." in cleaned:
        if cleaned.rindex(",") > cleaned.rindex("."):
            # 1.234,56 format (EU)
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            # 1,234.56 format
            cleaned = cleaned.replace(",", "")
    elif "," in cleaned:
        parts = cleaned.split(",")
        if len(parts[-1]) == 3:
            # Thousands separator
            cleaned = cleaned.replace(",", "")
        else:
            cleaned = cleaned.replace(",", ".")
    elif cleaned.count(".") > 1:
        # Multiple dots = thousands separator (e.g., "5.500.000" for VND)
        cleaned = cleaned.replace(".", "")
    try:
        return float(cleaned)
    except ValueError:
        return 0.0


def _build_bto_name(
    sub_slug: str,
    screen: str,
    chip: str,
    cores: str,
    memory: str,
    storage: str,
) -> str:
    """Build human-readable BTO variant name.

    Example: "MacBook Pro 14\" M5 PRO 18/20 48GB 2TB"
    """
    product = _MAC_PRODUCT_NAMES.get(sub_slug, sub_slug.replace("-", " ").title())
    parts: list[str] = []

    # Screen size
    m = re.search(r"(\d+)", screen)
    if m:
        parts.append(f'{m.group(1)}"')

    # Chip
    cm = re.match(r"(m\d+)(pro|max|ultra)?", chip)
    if cm:
        chip_name = cm.group(1).upper()
        if cm.group(2):
            chip_name += " " + cm.group(2).upper()
        parts.append(chip_name)

    # Core counts
    if cores:
        core_parts = cores.replace(f"{chip}-", "").split("-")
        if len(core_parts) >= 2:
            parts.append(f"{core_parts[0]}/{core_parts[1]}")

    # Memory and storage
    parts.append(memory.upper())
    parts.append(storage.upper())

    return f"{product} {' '.join(parts)}"


def _click_radio(page, autom_value: str) -> bool:
    """Click a radio button via its label to trigger React state updates."""
    return page.evaluate(f"""(() => {{
        const input = document.querySelector('[data-autom="{autom_value}"]');
        if (!input) return false;
        const label = document.querySelector('label[for="' + input.id + '"]');
        if (label) label.click();
        else input.click();
        return true;
    }})()""")


def _get_options(page, radio_name: str) -> list[dict]:
    """Read radio options with label text for a given radio group name."""
    return page.evaluate(f"""(() => {{
        const results = [];
        for (const r of document.querySelectorAll('[name="{radio_name}"]')) {{
            const label = document.querySelector('label[for="' + r.id + '"]');
            results.push({{
                value: r.value,
                checked: r.checked,
                disabled: r.disabled,
                label: label?.textContent?.trim() || '',
            }});
        }}
        return results;
    }})()""")


def _wait_for_enabled(page, selector: str, timeout_ms: int = 5000) -> None:
    """Wait until at least one element matching selector is enabled."""
    page.evaluate(f"""(timeout) => {{
        return new Promise((resolve) => {{
            const check = () => {{
                const els = document.querySelectorAll('{selector}');
                for (const el of els) {{
                    if (!el.disabled) return resolve();
                }}
            }};
            check();
            const interval = setInterval(() => check(), 200);
            setTimeout(() => {{ clearInterval(interval); resolve(); }}, timeout);
        }});
    }}""", timeout_ms)


def _parse_radio_choices(opts: list[dict]) -> list[tuple[str, float]]:
    """Parse enabled radio options into (size, delta) tuples."""
    choices = []
    for opt in opts:
        if opt["disabled"]:
            continue
        delta = _parse_delta_price(opt["label"])
        m = re.match(r"(\d+(?:gb|tb))", opt["value"], re.IGNORECASE)
        size = m.group(1).upper() if m else opt["value"].upper()
        choices.append((size, delta))
    return choices


def _click_radio_by_name(page, radio_name: str, value: str) -> None:
    """Click a radio button by its name and value attributes."""
    page.evaluate(f"""(() => {{
        const inputs = document.querySelectorAll('[name="{radio_name}"]');
        for (const r of inputs) {{
            if (r.value === '{value}') {{
                const label = document.querySelector('label[for="' + r.id + '"]');
                if (label) label.click();
                else r.click();
                break;
            }}
        }}
    }})()""")


def _extract_step2_configs(page, sub_slug: str) -> list[dict]:
    """Extract all BTO configs by iterating through step-1 selections.

    For each screen × chip × core-count combo, selects the options and
    reads memory/storage upgrade pricing from the DOM.

    Returns list of BTO variant dicts: {"name": str, "price": float}.
    """
    # Get all base products with prices from bootstrap
    raw = page.evaluate(_BOOTSTRAP_EXTRACT_JS)
    if not isinstance(raw, list) or not raw:
        return []

    # Build price lookup: priceKey -> price
    price_lookup: dict[str, float] = {}
    for item in raw:
        price_lookup[item["key"]] = item["price"]

    # Discover available screen sizes (may be empty for Mac mini, etc.)
    screen_opts = page.evaluate("""() => {
        const inputs = document.querySelectorAll('[name="chassis-dimensionScreensize"]');
        return Array.from(inputs).map(i => ({
            value: i.value,
            autom: i.getAttribute('data-autom') || '',
        }));
    }""")

    # If no screen size selector, use a dummy entry
    if not screen_opts:
        screen_opts = [{"value": "", "autom": ""}]

    variants: list[dict] = []
    seen_names: set[str] = set()

    for screen in screen_opts:
        screen_val = screen["value"]
        screen_autom = screen["autom"]

        # Select screen size (if present)
        if screen_autom:
            _click_radio(page, screen_autom)
            page.wait_for_timeout(1000)

        # Select first available color (if present)
        page.evaluate("""(() => {
            const color = document.querySelector('[name="chassis-dimensionColor"]:not(:disabled)');
            if (color) {
                const label = document.querySelector('label[for="' + color.id + '"]');
                if (label) label.click(); else color.click();
            }
        })()""")
        page.wait_for_timeout(500)

        # Select standard finish if present (skip nano-texture)
        _click_radio(page, "display-dimensionFinishstandard")
        page.wait_for_timeout(500)

        # Wait for chip options to become enabled after size/color/finish
        _wait_for_enabled(page, '[name="processor-dimensionChip"]')

        # Discover available chips for this screen size
        chip_opts = page.evaluate("""() => {
            const inputs = document.querySelectorAll('[name="processor-dimensionChip"]:not(:disabled)');
            return Array.from(inputs).map(i => ({
                value: i.value,
                autom: i.getAttribute('data-autom') || '',
            }));
        }""")

        for chip in chip_opts:
            chip_val = chip["value"]

            _click_radio(page, chip["autom"])
            page.wait_for_timeout(800)

            # Discover core-count sub-options
            cc_name = f"{chip_val}-processor-dimensionChip-cpuCoreCount-gpuCoreCount"
            cc_opts = page.evaluate(f"""(() => {{
                const inputs = document.querySelectorAll('[name="{cc_name}"]:not(:disabled)');
                return Array.from(inputs).map(i => ({{
                    value: i.value,
                    autom: i.getAttribute('data-autom') || '',
                }}));
            }})()""")

            # If no core-count options, treat as single config
            if not cc_opts:
                cc_opts = [{"value": "", "autom": ""}]

            for cc in cc_opts:
                cc_val = cc["value"]
                if cc_val and cc["autom"]:
                    _click_radio(page, cc["autom"])
                page.wait_for_timeout(1000)

                # Wait for memory options to become enabled
                _wait_for_enabled(page, '[name="memory-dimensionMemory"]')

                # Look up base price from bootstrap data
                base_price = _find_base_price(
                    price_lookup, screen_val, chip_val, cc_val
                )
                if base_price is None:
                    logger.debug(
                        "No base price for %s/%s/%s, skipping",
                        screen_val, chip_val, cc_val,
                    )
                    continue

                # Read memory options
                mem_opts = _get_options(page, "memory-dimensionMemory")
                mem_choices = _parse_radio_choices(mem_opts)
                if not mem_choices:
                    continue

                # Click the first (default) memory option to trigger
                # storage options to load (some products like Mac mini
                # keep storage disabled until memory is selected).
                _click_radio_by_name(
                    page, "memory-dimensionMemory",
                    mem_choices[0][0].lower(),
                )
                page.wait_for_timeout(800)

                # Wait for storage options to become enabled
                _wait_for_enabled(page, '[name="storage-dimensionCapacity"]')

                # Read storage options
                stor_opts = _get_options(page, "storage-dimensionCapacity")
                stor_choices = _parse_radio_choices(stor_opts)
                if not stor_choices:
                    continue

                # Generate all memory × storage combinations
                for mem_size, mem_delta in mem_choices:
                    for stor_size, stor_delta in stor_choices:
                        total = base_price + mem_delta + stor_delta
                        name = _build_bto_name(
                            sub_slug, screen_val, chip_val,
                            cc_val, mem_size, stor_size,
                        )
                        if name not in seen_names:
                            seen_names.add(name)
                            variants.append({"name": name, "price": total})

    return variants


def _find_base_price(
    price_lookup: dict[str, float],
    screen: str,
    chip: str,
    core_count: str,
) -> float | None:
    """Find the base price for a chip/screen/core-count combo.

    Matches against priceKey patterns like:
      "14inch-spaceblack-standard-m5pro-18-20"  (MacBook Pro)
      "m4pro-12-16"                              (Mac mini, no screen)
    """
    if core_count:
        suffix = core_count  # e.g., "m5pro-18-20"
    else:
        suffix = chip  # e.g., "m5"

    # Products with screen size (MacBook Pro/Air, iMac)
    if screen:
        for key, price in price_lookup.items():
            if key.startswith(screen) and "standard" in key and key.endswith(suffix):
                return price
        # Fuzzy: match screen + chip substring
        for key, price in price_lookup.items():
            if screen in key and "standard" in key and suffix in key:
                return price
    else:
        # Products without screen size (Mac mini, Mac Studio, Mac Pro)
        # priceKey is just the chip-cores like "m4pro-12-16"
        for key, price in price_lookup.items():
            if key == suffix:
                return price
        # Fuzzy: suffix contained in key
        for key, price in price_lookup.items():
            if suffix in key:
                return price

    return None


def scrape_mac_bto_variants(
    region_prefix: str,
    product_path: str,
    sub_slug: str,
    config_url: str,
    preset_names: set[str],
) -> list[dict]:
    """Extract BTO Mac variant prices using Playwright step-2 scraping.

    Navigates to the config page, iterates through all chip/screen/core-count
    combinations, and reads memory/storage upgrade pricing.  Generates all
    valid BTO variants with total prices (base + upgrade deltas).

    Args:
        region_prefix: Region URL prefix (e.g., "jp" for Japan).
        product_path: Product path ("buy-mac").
        sub_slug: Sub-product slug (e.g., "macbook-pro").
        config_url: Config page URL for this sub-product.
        preset_names: Names already scraped by static parser.

    Returns:
        List of {"name": str, "price": float} for new BTO variants.
    """
    if not BTO_ENABLED:
        return []

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        logger.warning("Playwright not installed; skipping Mac BTO scraping")
        return []

    variants: list[dict] = []

    # Build the listing page URL (step-1 config page)
    if region_prefix:
        listing_url = f"https://www.apple.com/{region_prefix}/shop/{product_path}/{sub_slug}"
    else:
        listing_url = f"https://www.apple.com/shop/{product_path}/{sub_slug}"

    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            try:
                page = browser.new_page(
                    viewport={"width": 1280, "height": 2000},
                )
                page.goto(
                    listing_url,
                    wait_until="domcontentloaded",
                    timeout=BTO_PAGE_TIMEOUT,
                )
                page.wait_for_function(
                    "() => window.PRODUCT_SELECTION_BOOTSTRAP",
                    timeout=BTO_PAGE_TIMEOUT,
                )
                page.wait_for_timeout(2000)

                all_bto = _extract_step2_configs(page, sub_slug)

                # Filter: only keep variants not already in preset_names
                for v in all_bto:
                    if v["name"] not in preset_names:
                        variants.append(v)

                page.close()
            except Exception as exc:
                logger.warning(
                    "BTO scrape failed for %s (%s): %s",
                    sub_slug, region_prefix or "us", exc,
                )
            finally:
                browser.close()

    except Exception as exc:
        logger.error("Playwright launch failed: %s", exc)

    if variants:
        logger.info(
            "BTO: found %d extra variants for %s (%s)",
            len(variants),
            sub_slug,
            region_prefix or "us",
        )
    return variants
