import pandas as pd
import pytest

from src.models.pricing import price_series, tou_price


@pytest.mark.parametrize("ts, expected", [
    ("2022-01-10 03:00", 25.0),   # winter off-peak (22:00-06:00)
    ("2022-01-10 09:00", 45.0),   # winter shoulder (06:00-13:00)
    ("2022-01-10 15:00", 75.0),   # winter peak (13:00-19:00)
    ("2022-01-10 20:00", 45.0),   # winter shoulder (19:00-22:00)
    ("2022-07-10 15:00", 95.0),   # summer peak
    ("2022-07-10 23:00", 28.0),   # summer off-peak
])
def test_tou_price_rate_card(ts, expected):
    assert tou_price(pd.Timestamp(ts)) == expected


def test_price_series_matches_scalar():
    ts = pd.date_range("2022-06-30 20:00", periods=8, freq="h")
    assert list(price_series(ts)) == [tou_price(t) for t in ts]
