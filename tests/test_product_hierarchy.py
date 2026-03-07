"""Tests for product_hierarchy module."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from product_hierarchy import build_grouped_rows, parse_product_hierarchy


# === iPhone ===

def test_iphone_pro_max():
    assert parse_product_hierarchy("iPhone 17 Pro Max 256GB", "iphone") == (
        "iPhone 17 Pro Max", "256GB",
    )


def test_iphone_pro():
    assert parse_product_hierarchy("iPhone 17 Pro 1TB", "iphone") == (
        "iPhone 17 Pro", "1TB",
    )


def test_iphone_air():
    assert parse_product_hierarchy("iPhone Air 512GB", "iphone") == (
        "iPhone Air", "512GB",
    )


def test_iphone_17e():
    assert parse_product_hierarchy("iPhone 17e 256GB", "iphone") == (
        "iPhone 17e", "256GB",
    )


def test_iphone_16_plus():
    assert parse_product_hierarchy("iPhone 16 Plus 128GB", "iphone") == (
        "iPhone 16 Plus", "128GB",
    )


# === Mac ===

def test_mac_macbook_pro_full():
    assert parse_product_hierarchy(
        'MacBook Pro 14" M5 PRO 18/20 24GB 2TB', "mac",
    ) == ("MacBook Pro", "M5 PRO", '14"', "18/20 24GB 2TB")


def test_mac_macbook_air():
    assert parse_product_hierarchy(
        'MacBook Air 13" M5 10/10 24GB 512GB', "mac",
    ) == ("MacBook Air", "M5", '13"', "10/10 24GB 512GB")


def test_mac_mini():
    assert parse_product_hierarchy(
        "Mac mini M4 10/10 16GB 256GB", "mac",
    ) == ("Mac mini", "M4", "", "10/10 16GB 256GB")


def test_mac_imac():
    assert parse_product_hierarchy(
        'iMac 24" M4 10/10 32GB 1TB', "mac",
    ) == ("iMac", "M4", '24"', "10/10 32GB 1TB")


def test_mac_studio():
    assert parse_product_hierarchy(
        "Mac Studio M4 MAX 16/40 64GB 2TB", "mac",
    ) == ("Mac Studio", "M4 MAX", "", "16/40 64GB 2TB")


def test_mac_stub():
    h = parse_product_hierarchy("MacBook Air", "mac")
    assert h[0] == "MacBook Air"
    assert h[1] == ""  # no chip


# === iPad ===

def test_ipad_pro_with_glass():
    assert parse_product_hierarchy(
        "11-inch iPad Pro Wi-Fi + Cellular 2TB with nano-texture glass", "ipad",
    ) == ("iPad Pro", "11-inch", "Wi-Fi + Cellular", "2TB with nano-texture glass")


def test_ipad_base():
    assert parse_product_hierarchy("iPad Wi-Fi 128GB", "ipad") == (
        "iPad", "", "Wi-Fi", "128GB",
    )


def test_ipad_mini():
    assert parse_product_hierarchy(
        "iPad mini Wi-Fi + Cellular 256GB", "ipad",
    ) == ("iPad mini", "", "Wi-Fi + Cellular", "256GB")


def test_ipad_air():
    assert parse_product_hierarchy(
        "11-inch iPad Air Wi-Fi 512GB", "ipad",
    ) == ("iPad Air", "11-inch", "Wi-Fi", "512GB")


# === Watch ===

def test_watch_series_10():
    assert parse_product_hierarchy(
        "Apple Watch Series 10 42mm Aluminum GPS", "watch",
    ) == ("Series 10", "42mm", "Aluminum GPS")


def test_watch_series_10_cellular():
    assert parse_product_hierarchy(
        "Apple Watch Series 10 46mm Titanium GPS+Cellular", "watch",
    ) == ("Series 10", "46mm", "Titanium GPS+Cellular")


def test_watch_ultra():
    assert parse_product_hierarchy(
        "Apple Watch Ultra 2 49mm", "watch",
    ) == ("Ultra 2", "49mm", "")


def test_watch_se():
    assert parse_product_hierarchy(
        "Apple Watch SE 40mm Aluminum GPS", "watch",
    ) == ("SE", "40mm", "Aluminum GPS")


# === Vision ===

def test_vision_pro():
    assert parse_product_hierarchy("Apple Vision Pro 256GB", "vision") == (
        "Apple Vision Pro", "256GB",
    )


# === Fallback ===

def test_unknown_name():
    assert parse_product_hierarchy("Some Unknown Product", "iphone") == (
        "Some Unknown Product",
    )


# === build_grouped_rows ===

def test_grouped_rows_iphone():
    comparison = [
        {"name": "iPhone Air 256GB", "prices": {}, "cheapest_region": None, "savings": 0},
        {"name": "iPhone 17 Pro 256GB", "prices": {}, "cheapest_region": None, "savings": 0},
        {"name": "iPhone 17 Pro 512GB", "prices": {}, "cheapest_region": None, "savings": 0},
    ]
    rows = build_grouped_rows(comparison, "iphone")
    headers = [r for r in rows if r["type"] == "header"]
    products = [r for r in rows if r["type"] == "product"]
    assert len(headers) == 2
    assert len(products) == 3
    # Pro should come before Air
    assert headers[0]["label"] == "iPhone 17 Pro"
    assert headers[1]["label"] == "iPhone Air"


def test_grouped_rows_mac_filters_stubs():
    comparison = [
        {"name": "MacBook Air", "prices": {}, "cheapest_region": None, "savings": 0},
        {"name": 'MacBook Air 13" M5 10/10 24GB 512GB', "prices": {}, "cheapest_region": None, "savings": 0},
    ]
    rows = build_grouped_rows(comparison, "mac")
    products = [r for r in rows if r["type"] == "product"]
    # Stub should be filtered
    assert len(products) == 1
    assert "512GB" in products[0]["display_name"]


def test_grouped_rows_mac_keeps_stub_when_no_details():
    comparison = [
        {"name": "Studio Display", "prices": {}, "cheapest_region": None, "savings": 0},
    ]
    rows = build_grouped_rows(comparison, "mac")
    products = [r for r in rows if r["type"] == "product"]
    assert len(products) == 1
