"""Flask web app for Apple price comparison."""

import datetime
import logging
import os
import threading

from flask import Flask, jsonify, redirect, render_template, request, url_for

from background_scraper import get_scrape_progress, is_scraping, scrape_all, start_background_scraper
from config import PRODUCT_CATEGORIES
from currency.converter import convert_price, get_exchange_rates
from db import get_last_update, get_products, get_scrape_stats
from product_hierarchy import build_grouped_rows
from scraper.regions import REGIONS

app = Flask(__name__)


@app.route("/")
def index():
    category = request.args.get("category", "iphone")
    selected_regions = request.args.getlist("regions") or list(REGIONS.keys())
    target_currency = request.args.get("target", "CNY")

    # All available currencies from regions (for the selector)
    all_currencies = sorted({r["currency"] for r in REGIONS.values()})

    product_path = PRODUCT_CATEGORIES.get(category, "buy-iphone")

    # Get exchange rates
    currencies = [REGIONS[r]["currency"] for r in selected_regions if r in REGIONS]
    if target_currency not in currencies:
        currencies.append(target_currency)
    try:
        rates = get_exchange_rates(currencies)
    except Exception:
        rates = {"USD": 1.0, "CNY": 6.9, "HKD": 7.82, "JPY": 157.5,
                 "GBP": 0.75, "AUD": 1.42, "SGD": 1.28, "EUR": 0.86,
                 "THB": 31.7, "VND": 26100.0}

    # Read products from SQLite
    products = get_products(category, selected_regions)

    # Build region_data from DB results
    region_data = {}
    bto_names: set[str] = set()
    for p in products:
        rk = p["region"]
        if rk not in REGIONS:
            continue
        if rk not in region_data:
            region_data[rk] = {
                "info": REGIONS[rk],
                "products": {},
            }
        region_data[rk]["products"][p["name"]] = p["price"]
        if p.get("source") == "bto":
            bto_names.add(p["name"])

    # Build comparison table
    all_product_names: set[str] = set()
    for rd in region_data.values():
        all_product_names.update(rd["products"].keys())

    comparison = []
    for product_name in sorted(all_product_names):
        row = {"name": product_name, "prices": {}, "cheapest_region": None,
               "source": "bto" if product_name in bto_names else "static"}
        min_cny = float("inf")

        for region_key, rd in region_data.items():
            local_price = rd["products"].get(product_name)
            if local_price is None:
                continue
            currency = rd["info"]["currency"]
            converted = convert_price(local_price, currency, target_currency, rates)
            row["prices"][region_key] = {
                "local": local_price,
                "currency": currency,
                "converted": round(converted, 2),
            }
            if converted < min_cny:
                min_cny = converted
                row["cheapest_region"] = region_key

        if row["prices"]:
            # Find the region whose currency matches target for savings calc
            home_region = None
            for rk in row["prices"]:
                if REGIONS.get(rk, {}).get("currency") == target_currency:
                    home_region = rk
                    break
            home_price = row["prices"].get(home_region, {}).get("converted") if home_region else None
            if home_price and row["cheapest_region"] != home_region:
                row["savings"] = round(home_price - min_cny, 2)
            else:
                row["savings"] = 0
            comparison.append(row)

    # Build hierarchical grouping
    grouped_rows = build_grouped_rows(comparison, category)
    total_cols = len([r for r in selected_regions if r in REGIONS]) + 3

    # Last update time
    last_update = get_last_update(category)
    last_update_str = None
    if last_update:
        last_update_str = datetime.datetime.fromtimestamp(last_update).strftime("%Y-%m-%d %H:%M")

    return render_template(
        "index.html",
        comparison=comparison,
        grouped_rows=grouped_rows,
        total_cols=total_cols,
        categories=PRODUCT_CATEGORIES,
        current_category=category,
        regions=REGIONS,
        selected_regions=selected_regions,
        target_currency=target_currency,
        all_currencies=all_currencies,
        rates=rates,
        errors=[],
        last_update=last_update_str,
        scraping=is_scraping(),
    )


@app.route("/scrape-progress")
def scrape_progress():
    """Return current scrape progress as JSON."""
    return jsonify(get_scrape_progress())


@app.route("/scrape-stats")
def scrape_stats():
    """Return scrape statistics by category, region, and source."""
    stats = get_scrape_stats()
    return jsonify(stats)


@app.route("/refresh", methods=["POST"])
def refresh():
    """Manually trigger a background scrape."""
    if not is_scraping():
        thread = threading.Thread(target=scrape_all, daemon=True)
        thread.start()
    category = request.form.get("category", "iphone")
    return redirect(url_for("index", category=category))


logging.basicConfig(level=logging.INFO)

# Start background scraper:
# - In debug mode: only in reloader child process
# - In production (gunicorn): always start
debug = os.environ.get("FLASK_DEBUG", "1") == "1"
if not debug or os.environ.get("WERKZEUG_RUN_MAIN") == "true":
    start_background_scraper()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5001))
    app.run(debug=debug, port=port)
