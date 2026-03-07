import pytest
from unittest.mock import patch, MagicMock

from currency.converter import get_exchange_rates, convert_to_cny


@pytest.fixture
def mock_rates():
    return {
        "USD": 1.0,
        "CNY": 6.9011,
        "HKD": 7.8209,
        "JPY": 157.54,
        "GBP": 0.74841,
        "AUD": 1.4193,
        "SGD": 1.2772,
        "EUR": 0.86073,
    }


def test_get_exchange_rates_returns_dict(mock_rates):
    mock_response = MagicMock()
    mock_response.json.return_value = {
        "base": "USD",
        "rates": {k: v for k, v in mock_rates.items() if k != "USD"},
    }
    mock_response.raise_for_status = MagicMock()

    with patch("currency.converter.requests.get", return_value=mock_response):
        rates = get_exchange_rates(["USD", "HKD", "JPY", "CNY"])
        assert "HKD" in rates
        assert "JPY" in rates
        assert "USD" in rates


def test_convert_to_cny_usd(mock_rates):
    cny_price = convert_to_cny(999.0, "USD", mock_rates)
    assert round(cny_price, 2) == round(999.0 * 6.9011, 2)


def test_convert_to_cny_already_cny(mock_rates):
    cny_price = convert_to_cny(7999.0, "CNY", mock_rates)
    assert cny_price == 7999.0


def test_convert_to_cny_hkd(mock_rates):
    cny_price = convert_to_cny(8599.0, "HKD", mock_rates)
    expected = 8599.0 * (6.9011 / 7.8209)
    assert round(cny_price, 2) == round(expected, 2)


def test_convert_to_cny_jpy(mock_rates):
    cny_price = convert_to_cny(179800.0, "JPY", mock_rates)
    expected = 179800.0 * (6.9011 / 157.54)
    assert round(cny_price, 2) == round(expected, 2)
