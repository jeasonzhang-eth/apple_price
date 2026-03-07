from scraper.apple_scraper import (
    _humanize_pricekey,
    _mac_config_dedup_key,
    build_detail_url,
    build_store_url,
    extract_mac_config_slugs,
    extract_sub_product_slugs,
    parse_mac_config_name,
    parse_prices_from_html,
    parse_pricekey_variants,
    parse_variants_from_detail,
    strip_color_from_name,
)


def test_build_store_url_us():
    url = build_store_url("", "buy-iphone")
    assert url == "https://www.apple.com/shop/buy-iphone/"


def test_build_store_url_hk():
    url = build_store_url("hk", "buy-iphone")
    assert url == "https://www.apple.com/hk/shop/buy-iphone/"


def test_build_store_url_jp():
    url = build_store_url("jp", "buy-mac")
    assert url == "https://www.apple.com/jp/shop/buy-mac/"


def test_build_detail_url_us():
    url = build_detail_url("", "buy-iphone", "iphone-17-pro")
    assert url == "https://www.apple.com/shop/buy-iphone/iphone-17-pro"


def test_build_detail_url_cn():
    url = build_detail_url("cn", "buy-iphone", "iphone-17-pro")
    assert url == "https://www.apple.com/cn/shop/buy-iphone/iphone-17-pro"


def test_strip_color_iphone_style():
    assert strip_color_from_name("iPhone 17 Pro Max 256GB Cosmic Orange") == "iPhone 17 Pro Max 256GB"
    assert strip_color_from_name("iPhone 17 Pro 1TB Silver") == "iPhone 17 Pro 1TB"
    assert strip_color_from_name("iPhone 17 Pro Max 2TB Deep Blue") == "iPhone 17 Pro Max 2TB"


def test_strip_color_ipad_style():
    name = "11-inch iPad Pro Wi\u2011Fi 2TB with standard glass - Space Black"
    # \u2011 (non-breaking hyphen) is normalized to regular hyphen
    assert strip_color_from_name(name) == "11-inch iPad Pro Wi-Fi 2TB with standard glass"


def test_strip_color_no_capacity():
    assert strip_color_from_name("Apple Watch Ultra 2") == "Apple Watch Ultra 2"


def test_extract_sub_product_slugs():
    html = '''
    <a href="/shop/buy-iphone/iphone-17-pro">Pro</a>
    <a href="/shop/buy-iphone/iphone-17">iPhone 17</a>
    <a href="/shop/buy-iphone/iphone-air">Air</a>
    <a href="/shop/buy-iphone/carrier-offers">Carriers</a>
    '''
    slugs = extract_sub_product_slugs(html, "buy-iphone")
    assert slugs == ["iphone-17", "iphone-17-pro", "iphone-air"]
    assert "carrier-offers" not in slugs


def test_extract_sub_product_slugs_empty():
    html = "<html><body>no links here</body></html>"
    slugs = extract_sub_product_slugs(html, "buy-iphone")
    assert slugs == []


def test_parse_variants_from_detail():
    """Test parsing the analytics products array from iPhone/iPad detail pages."""
    html = '''
    <html><body>
    <script>
    var data = {"currency":"USD","area":"shop","category":"iphone_17_pro","products":[
    {"sku":"MG7K4","partNumber":"MG7K4LL/A","price":{"fullPrice":1099.00},"category":"iphone","name":"iPhone 17 Pro 256GB Silver"},
    {"sku":"MG7L4","partNumber":"MG7L4LL/A","price":{"fullPrice":1099.00},"category":"iphone","name":"iPhone 17 Pro 256GB Cosmic Orange"},
    {"sku":"MG7N4","partNumber":"MG7N4LL/A","price":{"fullPrice":1299.00},"category":"iphone","name":"iPhone 17 Pro 512GB Silver"},
    {"sku":"MG7P4","partNumber":"MG7P4LL/A","price":{"fullPrice":1299.00},"category":"iphone","name":"iPhone 17 Pro 512GB Deep Blue"},
    {"sku":"MG7Q4","partNumber":"MG7Q4LL/A","price":{"fullPrice":1499.00},"category":"iphone","name":"iPhone 17 Pro 1TB Silver"},
    {"sku":"MFXG4","partNumber":"MFXG4LL/A","price":{"fullPrice":1199.00},"category":"iphone","name":"iPhone 17 Pro Max 256GB Silver"},
    {"sku":"MFXH4","partNumber":"MFXH4LL/A","price":{"fullPrice":1199.00},"category":"iphone","name":"iPhone 17 Pro Max 256GB Cosmic Orange"},
    {"sku":"MFXK4","partNumber":"MFXK4LL/A","price":{"fullPrice":1399.00},"category":"iphone","name":"iPhone 17 Pro Max 512GB Silver"}
    ]};
    </script>
    </body></html>
    '''
    variants = parse_variants_from_detail(html)
    names = [v["name"] for v in variants]
    prices = {v["name"]: v["price"] for v in variants}

    # Colors should be stripped, so we get unique model+capacity combos
    assert "iPhone 17 Pro 256GB" in names
    assert "iPhone 17 Pro 512GB" in names
    assert "iPhone 17 Pro 1TB" in names
    assert "iPhone 17 Pro Max 256GB" in names
    assert "iPhone 17 Pro Max 512GB" in names

    # Same capacity different colors should NOT produce duplicates
    assert len([n for n in names if n == "iPhone 17 Pro 256GB"]) == 1

    # Prices should be correct
    assert prices["iPhone 17 Pro 256GB"] == 1099.00
    assert prices["iPhone 17 Pro 512GB"] == 1299.00
    assert prices["iPhone 17 Pro 1TB"] == 1499.00
    assert prices["iPhone 17 Pro Max 256GB"] == 1199.00


def test_parse_variants_from_detail_empty():
    html = "<html><body><script>var x = 1;</script></body></html>"
    assert parse_variants_from_detail(html) == []


def test_parse_variants_ipad_style():
    """iPad names use ' - Color' suffix."""
    html = '''
    <html><body>
    <script>
    var data = {"products":[
    {"sku":"A1","partNumber":"A1LL/A","price":{"fullPrice":999.00},"category":"ipad","name":"11-inch iPad Pro Wi-Fi 256GB with standard glass - Space Black"},
    {"sku":"A2","partNumber":"A2LL/A","price":{"fullPrice":999.00},"category":"ipad","name":"11-inch iPad Pro Wi-Fi 256GB with standard glass - Silver"},
    {"sku":"A3","partNumber":"A3LL/A","price":{"fullPrice":1199.00},"category":"ipad","name":"11-inch iPad Pro Wi-Fi 512GB with standard glass - Space Black"}
    ]};
    </script>
    </body></html>
    '''
    variants = parse_variants_from_detail(html)
    names = [v["name"] for v in variants]
    prices = {v["name"]: v["price"] for v in variants}

    assert "11-inch iPad Pro Wi-Fi 256GB with standard glass" in names
    assert "11-inch iPad Pro Wi-Fi 512GB with standard glass" in names
    assert len(variants) == 2
    assert prices["11-inch iPad Pro Wi-Fi 256GB with standard glass"] == 999.00


def test_parse_prices_headline_and_raw_price():
    """Test parsing with real Apple page structure: headline + productPrice."""
    html = '''
    <html><body>
    <script>
    window.pageLevelData.slots.push({
        "items":[{"value":{"heroCard":{"heroStoreCard":{
            "headline":"iPhone&nbsp;17&nbsp;Pro &amp; iPhone&nbsp;17&nbsp;Pro Max",
            "productPrice":{"priceData":{"fullPrice":{
                "priceString":"From <span>$1099</span>",
                "raw":{"price":"1099.00"}
            }}}
        }}}}]
    });
    window.pageLevelData.slots.push({
        "items":[{"value":{"heroCard":{"heroStoreCard":{
            "headline":"iPhone Air",
            "productPrice":{"priceData":{"fullPrice":{
                "priceString":"From <span>$999</span>",
                "raw":{"price":"999.00"}
            }}}
        }}}}]
    });
    </script>
    </body></html>
    '''
    products = parse_prices_from_html(html)
    assert len(products) == 2
    assert products[0]["name"] == "iPhone 17 Pro & iPhone 17 Pro Max"
    assert products[0]["price"] == 1099.00
    assert products[1]["name"] == "iPhone Air"
    assert products[1]["price"] == 999.00


def test_parse_prices_skips_accessories():
    html = '''
    <html><body>
    <script>
    var data = {
        "headline":"Explore iPhone accessories.",
        "productPrice":{"priceData":{"fullPrice":{"raw":{"price":"49.00"}}}}
    };
    </script>
    </body></html>
    '''
    products = parse_prices_from_html(html)
    assert products == []


def test_parse_prices_empty_html():
    products = parse_prices_from_html("<html><body></body></html>")
    assert products == []


# === Mac config parsing tests ===

def test_mac_config_dedup_key_single_color():
    # New format: only numeric segments are kept
    key = _mac_config_dedup_key(
        "13-inch-midnight-m5-chip-10-core-cpu-10-core-gpu-24gb-memory-512gb-storage"
    )
    assert "13" in key and "m5" in key and "24gb" in key and "512gb" in key


def test_mac_config_dedup_key_two_word_color():
    key = _mac_config_dedup_key(
        "13-inch-sky-blue-m5-chip-10-core-cpu-10-core-gpu-24gb-memory-512gb-storage"
    )
    assert "13" in key and "24gb" in key


def test_mac_config_dedup_key_space_black():
    key = _mac_config_dedup_key(
        "16-inch-space-black-m5-pro-chip-12-core-cpu-18-core-gpu-36gb-memory-512gb-storage"
    )
    assert "16" in key and "36gb" in key and "512gb" in key


def test_mac_config_dedup_same_spec_different_colors():
    key1 = _mac_config_dedup_key(
        "13-inch-midnight-m5-chip-10-core-cpu-10-core-gpu-24gb-memory-512gb-storage"
    )
    key2 = _mac_config_dedup_key(
        "13-inch-silver-m5-chip-10-core-cpu-10-core-gpu-24gb-memory-512gb-storage"
    )
    key3 = _mac_config_dedup_key(
        "13-inch-sky-blue-m5-chip-10-core-cpu-10-core-gpu-24gb-memory-512gb-storage"
    )
    assert key1 == key2 == key3


def test_parse_mac_config_name_macbook_air():
    name = parse_mac_config_name(
        "macbook-air",
        "13-inch-midnight-m5-chip-10-core-cpu-10-core-gpu-24gb-memory-512gb-storage"
    )
    assert name == 'MacBook Air 13" M5 10/10 24GB 512GB'


def test_parse_mac_config_name_macbook_pro():
    name = parse_mac_config_name(
        "macbook-pro",
        "16-inch-space-black-m5-pro-chip-12-core-cpu-18-core-gpu-36gb-memory-1tb-storage"
    )
    assert name == 'MacBook Pro 16" M5 PRO 12/18 36GB 1TB'


def test_parse_mac_config_name_imac():
    name = parse_mac_config_name(
        "imac",
        "24-inch-green-m5-chip-10-core-cpu-10-core-gpu-32gb-memory-1tb-storage"
    )
    assert name == 'iMac 24" M5 10/10 32GB 1TB'


def test_extract_mac_config_slugs():
    html = '''
    <a href="/shop/buy-mac/macbook-air/13-inch-midnight-m5-chip-10-core-cpu-10-core-gpu-24gb-memory-512gb-storage">Config 1</a>
    <a href="/shop/buy-mac/macbook-air/13-inch-silver-m5-chip-10-core-cpu-10-core-gpu-24gb-memory-512gb-storage">Config 2</a>
    <a href="/shop/buy-mac/macbook-air/13-inch-midnight-m5-chip-10-core-cpu-10-core-gpu-24gb-memory-1tb-storage">Config 3</a>
    <a href="/shop/buy-mac/macbook-air/short-slug">Not a config</a>
    '''
    slugs = extract_mac_config_slugs(html, "buy-mac", "macbook-air")
    # Two unique configs after color dedup (512gb and 1tb)
    assert len(slugs) == 2
    # Both should contain memory/storage info
    for s in slugs:
        assert "gb-memory" in s or "gb-storage" in s


# === Watch/Vision priceKey parsing tests ===

def test_humanize_pricekey_watch_aluminum_gps():
    name = _humanize_pricekey("watch_cases-aluminum-42mm-gps", "apple-watch")
    assert name == "Apple Watch Series 10 42mm Aluminum GPS"


def test_humanize_pricekey_watch_titanium_cell():
    name = _humanize_pricekey("watch_cases-titanium-46mm-gpscell", "apple-watch")
    assert name == "Apple Watch Series 10 46mm Titanium GPS+Cellular"


def test_humanize_pricekey_watch_se():
    name = _humanize_pricekey("watch_cases-aluminum-40mm-gps", "apple-watch-se")
    assert name == "Apple Watch SE 40mm Aluminum GPS"


def test_humanize_pricekey_watch_ultra():
    name = _humanize_pricekey("watch_cases-49mm", "apple-watch-ultra")
    assert name == "Apple Watch Ultra 2 49mm"


def test_humanize_pricekey_vision_pro():
    assert _humanize_pricekey("apple_vision_pro_2025-256gb") == "Apple Vision Pro 256GB"
    assert _humanize_pricekey("apple_vision_pro_2025-512gb") == "Apple Vision Pro 512GB"
    assert _humanize_pricekey("apple_vision_pro_2025-1tb") == "Apple Vision Pro 1TB"


def test_humanize_pricekey_unknown():
    assert _humanize_pricekey("some_random_key-value") is None


def test_parse_pricekey_variants_watch():
    html = '''
    <script>
    var prices = {
        "watch_cases-aluminum-42mm-gpscell":{"comparativeDisplayPrice":"From $499","amount":499.00,"promoSavings":null},
        "watch_cases-aluminum-42mm-gps":{"comparativeDisplayPrice":"From $399","amount":399.00,"promoSavings":null},
        "watch_cases-aluminum-46mm-gpscell":{"comparativeDisplayPrice":"From $529","amount":529.00,"promoSavings":null},
        "watch_cases-aluminum-46mm-gps":{"comparativeDisplayPrice":"From $429","amount":429.00,"promoSavings":null},
        "watch_cases-titanium-42mm-gpscell":{"comparativeDisplayPrice":"From $699","amount":699.00,"promoSavings":null},
        "watch_cases-titanium-46mm-gpscell":{"comparativeDisplayPrice":"From $749","amount":749.00,"promoSavings":null}
    };
    </script>
    '''
    variants = parse_pricekey_variants(html, "apple-watch")
    names = [v["name"] for v in variants]
    prices = {v["name"]: v["price"] for v in variants}

    assert len(variants) == 6
    assert "Apple Watch Series 10 42mm Aluminum GPS" in names
    assert "Apple Watch Series 10 46mm Titanium GPS+Cellular" in names
    assert prices["Apple Watch Series 10 42mm Aluminum GPS"] == 399.00
    assert prices["Apple Watch Series 10 46mm Titanium GPS+Cellular"] == 749.00


def test_parse_pricekey_variants_vision():
    html = '''
    <script>
    "apple_vision_pro_2025-256gb":{"comparativeDisplayPrice":"$3,499","amount":3499.00,"seoPrice":3499.00},
    "apple_vision_pro_2025-512gb":{"comparativeDisplayPrice":"$3,699","amount":3699.00,"seoPrice":3699.00},
    "apple_vision_pro_2025-1tb":{"comparativeDisplayPrice":"$3,899","amount":3899.00,"seoPrice":3899.00}
    </script>
    '''
    variants = parse_pricekey_variants(html, "apple-vision-pro")
    assert len(variants) == 3
    prices = {v["name"]: v["price"] for v in variants}
    assert prices["Apple Vision Pro 256GB"] == 3499.00
    assert prices["Apple Vision Pro 512GB"] == 3699.00
    assert prices["Apple Vision Pro 1TB"] == 3899.00


def test_parse_pricekey_variants_watch_ultra():
    html = '''
    <script>
    "watch_cases-49mm":{"comparativeDisplayPrice":"$799","amount":799.00,"promoSavings":null}
    </script>
    '''
    variants = parse_pricekey_variants(html, "apple-watch-ultra")
    assert len(variants) == 1
    assert variants[0]["name"] == "Apple Watch Ultra 2 49mm"
    assert variants[0]["price"] == 799.00


def test_parse_pricekey_variants_empty():
    html = "<html><body>no pricing data</body></html>"
    assert parse_pricekey_variants(html) == []
