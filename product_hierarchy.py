"""Parse product names into hierarchy levels for grouped display."""

import re

# === Sort priority maps (lower = shown first) ===

_IPHONE_LINE_ORDER = {
    "iPhone 17 Pro Max": 0,
    "iPhone 17 Pro": 1,
    "iPhone 17": 2,
    "iPhone 17e": 3,
    "iPhone Air": 4,
    "iPhone 16 Plus": 5,
    "iPhone 16": 6,
}

_MAC_PRODUCT_ORDER = {
    "MacBook Pro": 0,
    "MacBook Air": 1,
    "MacBook": 2,
    "iMac": 3,
    "Mac mini": 4,
    "Mac Studio": 5,
    "Mac Pro": 6,
    "Studio Display": 7,
}

_IPAD_LINE_ORDER = {
    "iPad Pro": 0,
    "iPad Air": 1,
    "iPad": 2,
    "iPad mini": 3,
}

_WATCH_LINE_ORDER = {
    "Ultra 2": 0,
    "Series 10": 1,
    "SE": 2,
    "Hermes": 3,
    "Hermès": 3,
    "Hermes Ultra": 4,
    "Hermès Ultra": 4,
}

_CHIP_VARIANT_ORDER = {"": 0, "PRO": 1, "MAX": 2, "ULTRA": 3}

_STORAGE_BYTES = {
    "128GB": 128, "256GB": 256, "512GB": 512,
    "1TB": 1024, "2TB": 2048, "4TB": 4096, "8TB": 8192,
}

# === Regex patterns ===

_IPHONE_RE = re.compile(r"^(iPhone\s+.+?)\s+(\d+(?:GB|TB))$")

_MAC_RE = re.compile(
    r"^(MacBook\s+(?:Air|Pro|Neo)|Mac\s+(?:mini|Studio|Pro)|iMac|Studio\s+Display)"
    r'(?:\s+(\d+)")?'
    r"(?:\s+(M\d+(?:\s+(?:PRO|MAX|ULTRA))?))?",
)

_IPAD_RE = re.compile(
    r"^(?:(\d+-inch)\s+)?"
    r"(iPad(?:\s+(?:Pro|Air|mini))?)"
    r"\s+(Wi-Fi(?:\s*\+\s*Cellular)?)"
    r"\s+(.+)$",
)

_WATCH_RE = re.compile(
    r"^Apple\s+Watch\s+"
    r"((?:Series\s+\d+|SE|Ultra\s+\d+|Herm[eè]s(?:\s+Ultra)?))"
    r"\s+(\d+mm)"
    r"(?:\s+(.+))?$",
)

_VISION_RE = re.compile(r"^(Apple\s+Vision\s+Pro)\s+(\d+(?:GB|TB))$")


def _storage_sort(s: str) -> int:
    """Convert storage/RAM string to sortable integer (in GB)."""
    s = s.strip()
    m = re.match(r"(\d+)(GB|TB)", s)
    if m:
        val = int(m.group(1))
        if m.group(2) == "TB":
            val *= 1024
        return val
    return _STORAGE_BYTES.get(s, 9999)


def _chip_sort(chip: str) -> tuple[int, int]:
    """Convert chip string to sortable tuple (generation, variant)."""
    if not chip:
        return (0, 0)
    m = re.match(r"M(\d+)(?:\s+(\w+))?", chip)
    if m:
        gen = int(m.group(1))
        variant = _CHIP_VARIANT_ORDER.get(m.group(2) or "", 0)
        return (gen, variant)
    return (0, 0)


def parse_product_hierarchy(name: str, category: str) -> tuple[str, ...]:
    """Parse a product name into hierarchy level strings.

    Returns a tuple of (level1, level2, ...) used for sorting and grouping.
    """
    if category == "iphone":
        m = _IPHONE_RE.match(name)
        if m:
            return (m.group(1), m.group(2))

    elif category == "mac":
        m = _MAC_RE.match(name)
        if m:
            product = m.group(1)
            screen = f'{m.group(2)}"' if m.group(2) else ""
            chip = m.group(3) or ""
            # Everything after chip+cores is the config detail
            rest = name[m.end():].strip()
            return (product, chip, screen, rest)

    elif category == "ipad":
        m = _IPAD_RE.match(name)
        if m:
            screen = m.group(1) or ""
            model = m.group(2)
            connectivity = m.group(3)
            storage_config = m.group(4)
            return (model, screen, connectivity, storage_config)

    elif category == "watch":
        m = _WATCH_RE.match(name)
        if m:
            line = m.group(1)
            size = m.group(2)
            variant = m.group(3) or ""
            return (line, size, variant)

    elif category == "vision":
        m = _VISION_RE.match(name)
        if m:
            return (m.group(1), m.group(2))

    return (name,)


def _hierarchy_sort_key(hierarchy: tuple[str, ...], category: str) -> tuple:
    """Convert hierarchy tuple into a fully sortable key."""
    if category == "iphone":
        if len(hierarchy) == 2:
            line, storage = hierarchy
            return (_IPHONE_LINE_ORDER.get(line, 99), _storage_sort(storage))

    elif category == "mac":
        if len(hierarchy) == 4:
            product, chip, screen, config = hierarchy
            screen_num = int(re.search(r"\d+", screen).group()) if screen else 0
            # Parse config: "18/20 48GB 2TB" → cores, ram, disk
            cpu_cores, gpu_cores = 0, 0
            ram_val, disk_val = 0, 0
            cores_m = re.match(r"(\d+)/(\d+)", config)
            if cores_m:
                cpu_cores = int(cores_m.group(1))
                gpu_cores = int(cores_m.group(2))
            sizes = re.findall(r"\d+(?:GB|TB)", config)
            if len(sizes) >= 2:
                ram_val = _storage_sort(sizes[0])
                disk_val = _storage_sort(sizes[1])
            elif len(sizes) == 1:
                disk_val = _storage_sort(sizes[0])
            return (
                _MAC_PRODUCT_ORDER.get(product, 99),
                _chip_sort(chip),
                screen_num,
                cpu_cores,
                gpu_cores,
                ram_val,
                disk_val,
            )

    elif category == "ipad":
        if len(hierarchy) == 4:
            model, screen, connectivity, storage_config = hierarchy
            screen_num = int(re.search(r"\d+", screen).group()) if screen else 0
            conn_order = 0 if "Cellular" not in connectivity else 1
            sm = re.search(r"(\d+(?:GB|TB))", storage_config)
            storage_val = _storage_sort(sm.group(1)) if sm else 0
            return (
                _IPAD_LINE_ORDER.get(model, 99),
                screen_num,
                conn_order,
                storage_val,
                storage_config,
            )

    elif category == "watch":
        if len(hierarchy) == 3:
            line, size, variant = hierarchy
            size_num = int(re.search(r"\d+", size).group()) if size else 0
            return (_WATCH_LINE_ORDER.get(line, 99), size_num, variant)

    elif category == "vision":
        if len(hierarchy) == 2:
            _, storage = hierarchy
            return (0, _storage_sort(storage))

    return (99, hierarchy)


def _is_stub(hierarchy: tuple[str, ...], category: str) -> bool:
    """Check if a product is a stub entry (no detailed config)."""
    if category == "mac":
        if len(hierarchy) == 4:
            _, chip, screen, config = hierarchy
            return not chip and not screen and not config
        return len(hierarchy) == 1
    return False


def build_grouped_rows(
    comparison: list[dict], category: str,
) -> list[dict]:
    """Transform flat comparison list into grouped list with header rows.

    Returns list of:
      {"type": "header", "level": 1|2|3, "label": str}
      {"type": "product", "row": dict, "display_name": str, "indent": int}
    """
    # Parse hierarchies
    items = []
    families_with_details: set[str] = set()
    for row in comparison:
        h = parse_product_hierarchy(row["name"], category)
        items.append((h, row))
        if not _is_stub(h, category) and len(h) > 1:
            families_with_details.add(h[0])

    # Filter stubs when detailed products exist
    items = [
        (h, row) for h, row in items
        if not _is_stub(h, category) or h[0] not in families_with_details
    ]

    # Sort
    items.sort(key=lambda x: _hierarchy_sort_key(x[0], x[1].get("_cat", category)))

    # Determine how many grouping levels to use (all levels except the last)
    max_depth = max((len(h) for h, _ in items), default=1)
    group_levels = max(max_depth - 1, 1)

    # Build grouped rows with headers
    result: list[dict] = []
    prev_groups: list[str] = [""] * group_levels

    for hierarchy, row in items:
        # Pad hierarchy to consistent length
        padded = list(hierarchy) + [""] * (max_depth - len(hierarchy))

        # Insert headers for changed group levels
        for level in range(group_levels):
            group_val = padded[level]
            if group_val and group_val != prev_groups[level]:
                result.append({
                    "type": "header",
                    "level": level + 1,
                    "label": group_val,
                })
                # Reset deeper groups
                for deeper in range(level + 1, group_levels):
                    prev_groups[deeper] = ""
                prev_groups[level] = group_val

        # The display name is the last non-empty hierarchy level(s)
        display_parts = [p for p in padded[group_levels:] if p]
        display_name = " ".join(display_parts) if display_parts else padded[-1] or row["name"]

        result.append({
            "type": "product",
            "row": row,
            "display_name": display_name,
            "indent": group_levels,
        })

    return result
