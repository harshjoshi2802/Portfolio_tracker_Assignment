import pytest

from portfolio_tracker.errors import DuplicateTickerError


def test_register_asset_normalizes_ticker_and_lists(asset_service):
    asset = asset_service.add_asset("  aapl ", "Apple Inc.")

    assert asset.ticker == "AAPL"
    assert asset.name == "Apple Inc."
    assert asset_service.list_assets() == [("AAPL", "Apple Inc.")]


def test_duplicate_ticker_rejected_case_insensitively_and_preserves_state(asset_service):
    asset_service.add_asset("AAPL", "Apple Inc.")
    before = asset_service.list_assets()

    with pytest.raises(DuplicateTickerError):
        asset_service.add_asset("aapl", "Duplicate Apple")

    assert asset_service.list_assets() == before
