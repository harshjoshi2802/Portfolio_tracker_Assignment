from decimal import Decimal
import pytest

from portfolio_tracker.errors import (
    DuplicateTickerError,
    InvalidPriceError,
    UnknownTickerError,
)


def test_register_asset_normalizes_ticker_and_lists(asset_service):
    asset = asset_service.add_asset("  aapl ", "Apple Inc.")

    assert asset.ticker == "AAPL"
    assert asset.name == "Apple Inc."
    assert asset.current_price is None
    assert asset_service.list_assets() == [("AAPL", "Apple Inc.", None)]


def test_duplicate_ticker_rejected_case_insensitively_and_preserves_state(asset_service):
    asset_service.add_asset("AAPL", "Apple Inc.")
    before = asset_service.list_assets()

    with pytest.raises(DuplicateTickerError):
        asset_service.add_asset("aapl", "Duplicate Apple")

    assert asset_service.list_assets() == before


def test_set_price_valid_and_zero_updates_persisted_price(asset_service):
    asset_service.add_asset("AAPL", "Apple Inc.")

    asset_service.set_price("aapl", Decimal("185.2550"))
    assert asset_service.list_assets() == [("AAPL", "Apple Inc.", Decimal("185.2550"))]

    asset_service.set_price("AAPL", 200)
    assert asset_service.list_assets() == [("AAPL", "Apple Inc.", Decimal("200"))]

    asset_service.set_price("AAPL", Decimal("0.0000"))
    assert asset_service.list_assets() == [("AAPL", "Apple Inc.", Decimal("0.0000"))]


def test_set_price_unknown_ticker_rejected_and_preserves_state(asset_service):
    asset_service.add_asset("AAPL", "Apple Inc.")
    asset_service.set_price("AAPL", Decimal("150.0000"))
    before = asset_service.list_assets()

    with pytest.raises(UnknownTickerError):
        asset_service.set_price("NVDA", Decimal("120.0000"))

    assert asset_service.list_assets() == before


@pytest.mark.parametrize(
    "bad_price",
    [
        Decimal("-1.00"),
        -5,
        True,
        False,
        "100.00",
        100.0,
        Decimal("NaN"),
        Decimal("Infinity"),
        Decimal("-Infinity"),
    ],
)
def test_set_price_invalid_prices_rejected_and_preserve_state(asset_service, bad_price):
    asset_service.add_asset("AAPL", "Apple Inc.")
    asset_service.set_price("AAPL", Decimal("175.0000"))
    before = asset_service.list_assets()

    with pytest.raises(InvalidPriceError):
        asset_service.set_price("AAPL", bad_price)

    assert asset_service.list_assets() == before
