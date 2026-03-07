"""Exchange rate fetching and currency conversion."""

import logging
import time

import requests

from config import FRANKFURTER_API, RATE_CACHE_TTL, TARGET_CURRENCY

_rate_cache: dict[str, float] = {}
_cache_timestamp = 0.0

# Frankfurter (ECB) does not support these currencies
_FALLBACK_API = "https://open.er-api.com/v6/latest/USD"

logger = logging.getLogger(__name__)


def get_exchange_rates(currencies: list[str]) -> dict[str, float]:
    """Fetch exchange rates from Frankfurter.app, with fallback for unsupported currencies."""
    global _rate_cache, _cache_timestamp

    now = time.time()
    unique_currencies = set(currencies) - {"USD"}
    if TARGET_CURRENCY not in unique_currencies:
        unique_currencies.add(TARGET_CURRENCY)

    # Return cache only if fresh AND all requested currencies are present
    if (_rate_cache
            and (now - _cache_timestamp) < RATE_CACHE_TTL
            and unique_currencies <= set(_rate_cache.keys())):
        return _rate_cache

    resp = requests.get(
        FRANKFURTER_API,
        params={"from": "USD", "to": ",".join(sorted(unique_currencies))},
        timeout=10,
    )
    resp.raise_for_status()
    data = resp.json()

    _rate_cache = data["rates"]
    _rate_cache["USD"] = 1.0

    # Check for missing currencies (not supported by Frankfurter/ECB)
    missing = unique_currencies - set(_rate_cache.keys())
    if missing:
        _fetch_fallback_rates(missing)

    _cache_timestamp = now
    return _rate_cache


def _fetch_fallback_rates(currencies: set[str]) -> None:
    """Fetch rates for currencies not supported by Frankfurter from a fallback API."""
    try:
        resp = requests.get(_FALLBACK_API, timeout=10)
        resp.raise_for_status()
        fallback_rates = resp.json().get("rates", {})
        for currency in currencies:
            if currency in fallback_rates:
                _rate_cache[currency] = fallback_rates[currency]
                logger.info("Fallback rate for %s: %s", currency, fallback_rates[currency])
    except Exception:
        logger.warning("Failed to fetch fallback rates for %s", currencies)


def convert_to_cny(price: float, currency: str, rates: dict[str, float]) -> float:
    """Convert a price from any currency to CNY using USD-based rates."""
    return convert_price(price, currency, "CNY", rates)


def convert_price(
    price: float, from_currency: str, to_currency: str, rates: dict[str, float],
) -> float:
    """Convert a price between any two currencies using USD-based rates."""
    if from_currency == to_currency:
        return price

    to_rate = rates.get(to_currency, 1.0)
    from_rate = rates.get(from_currency, 1.0)

    return price * (to_rate / from_rate)
