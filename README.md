# Apple Price Comparison

Compare Apple product prices across countries, converted to CNY in real-time.

## Features

- Scrapes prices from Apple official stores (US, CN, HK, JP, UK, AU, SG, DE)
- Real-time exchange rates via Frankfurter.app (ECB data)
- All prices converted to CNY for easy comparison
- Highlights the cheapest region and shows savings vs China price
- Covers all product lines: iPhone, Mac, iPad, Apple Watch, AirPods
- Configurable regions in `scraper/regions.py`

## Quick Start

```bash
# Install dependencies
uv sync

# Run the web app
uv run python app.py

# Open http://localhost:5001
```

## Run Tests

```bash
uv run pytest tests/ -v
```

## Project Structure

```
├── app.py                  # Flask web app
├── config.py               # Cache TTL, product categories, API settings
├── scraper/
│   ├── apple_scraper.py    # Apple store page scraping
│   └── regions.py          # Country/region definitions
├── currency/
│   └── converter.py        # Exchange rate API + conversion
├── templates/
│   └── index.html          # Web UI
├── static/
│   └── style.css           # Styling
└── tests/
    ├── test_converter.py   # Currency conversion tests
    └── test_scraper.py     # Scraper tests
```

## Adding a Region

Edit `scraper/regions.py` and add an entry:

```python
"kr": {
    "name": "South Korea",
    "url_prefix": "kr",
    "currency": "KRW",
},
```
