from decimal import Decimal
import pytest

from portfolio_tracker.errors import (
    InsufficientCashError,
    InsufficientSharesError,
    InvalidQuantityError,
    UnknownPortfolioError,
    UnknownTickerError,
)
from portfolio_tracker.market_data import MarketDataError
from portfolio_tracker.storage import get_ordered_trades


def _trade_count(session_factory) -> int:
    with session_factory() as session:
        return len(get_ordered_trades(session))


def test_deposit_cash_increases_balance(trading_service):
    assert trading_service.get_cash() == Decimal("0.00")

    balance = trading_service.deposit_cash(Decimal("250.00"))

    assert balance == Decimal("250.00")
    assert trading_service.get_cash() == Decimal("250.00")


def test_deposit_cash_rounds_to_two_decimals(trading_service):
    balance = trading_service.deposit_cash(Decimal("500.555"))

    assert balance == Decimal("500.56")
    assert trading_service.get_cash() == Decimal("500.56")


@pytest.mark.parametrize("bad_deposit", [Decimal("0"), Decimal("-10.00"), 0, -5, True])
def test_zero_and_negative_deposit_rejected_and_preserves_cash(
    trading_service, session_factory, bad_deposit
):
    trading_service.deposit_cash(Decimal("100.00"))
    before_cash = trading_service.get_cash()
    before_trades = _trade_count(session_factory)

    with pytest.raises(InvalidQuantityError):
        trading_service.deposit_cash(bad_deposit)

    assert trading_service.get_cash() == before_cash
    assert _trade_count(session_factory) == before_trades


def test_buy_with_exact_available_cash_succeeds(
    funded_portfolio, portfolio_service, trading_service, price_provider, session_factory
):
    price_provider.set_price("AAPL", "100.0000")
    trade = trading_service.buy("Core", "AAPL", Decimal("100"))

    assert trade["total"] == Decimal("10000.00")
    assert trading_service.get_cash() == Decimal("0.00")
    assert _trade_count(session_factory) == 1
    view = portfolio_service.get_portfolio_view("Core")
    assert view["holdings"][0]["quantity"] == Decimal("100.000000")


def test_weighted_average_cost_with_unequal_purchase_quantities(
    funded_portfolio, portfolio_service, trading_service, price_provider
):
    price_provider.set_price("AAPL", "100.0000")
    trading_service.buy("Core", "AAPL", Decimal("3"))
    price_provider.set_price("AAPL", "120.0000")
    trading_service.buy("Core", "AAPL", Decimal("7"))

    view = portfolio_service.get_portfolio_view("Core")

    assert view["holdings"][0]["quantity"] == Decimal("10.000000")
    assert view["holdings"][0]["avg_cost"] == Decimal("114.000000")


def test_sell_all_available_shares_records_realized_gain_and_clears_holding(
    funded_portfolio, portfolio_service, trading_service, price_provider, session_factory
):
    price_provider.set_price("AAPL", "100.0000")
    trading_service.buy("Core", "AAPL", Decimal("10"))
    price_provider.set_price("AAPL", "125.0000")

    sell_trade = trading_service.sell("Core", "AAPL", Decimal("10"))

    assert sell_trade["proceeds"] == Decimal("1250.00")
    assert sell_trade["realized_gain"] == Decimal("250.00")
    assert trading_service.get_cash() == Decimal("10250.00")
    assert _trade_count(session_factory) == 2

    view = portfolio_service.get_portfolio_view("Core")
    assert view["holdings"] == []
    assert view["realized_gain"] == Decimal("250.00")


def test_provider_supplied_zero_sell_price_is_accepted(
    funded_portfolio, portfolio_service, trading_service, price_provider, session_factory
):
    price_provider.set_price("AAPL", "100.0000")
    trading_service.buy("Core", "AAPL", Decimal("5"))
    price_provider.set_price("AAPL", "0.0000")

    sell_trade = trading_service.sell("Core", "AAPL", Decimal("5"))

    assert sell_trade["price"] == Decimal("0.0000")
    assert sell_trade["proceeds"] == Decimal("0.00")
    assert sell_trade["realized_gain"] == Decimal("-500.00")
    assert trading_service.get_cash() == Decimal("9500.00")
    assert _trade_count(session_factory) == 2

    view = portfolio_service.get_portfolio_view("Core")
    assert view["holdings"] == []
    assert view["realized_gain"] == Decimal("-500.00")


def test_insufficient_cash_rejected_and_preserves_cash_and_trades(
    funded_portfolio, trading_service, price_provider, session_factory
):
    price_provider.set_price("AAPL", "100.0000")
    before_cash = trading_service.get_cash()
    before_trades = _trade_count(session_factory)

    with pytest.raises(InsufficientCashError):
        trading_service.buy("Core", "AAPL", Decimal("200"))

    assert trading_service.get_cash() == before_cash
    assert _trade_count(session_factory) == before_trades


def test_overselling_rejected_and_preserves_cash_and_trades(
    funded_portfolio, trading_service, price_provider, session_factory
):
    price_provider.set_price("AAPL", "100.0000")
    trading_service.buy("Core", "AAPL", Decimal("5"))
    price_provider.set_price("AAPL", "110.0000")
    before_cash = trading_service.get_cash()
    before_trades = _trade_count(session_factory)

    with pytest.raises(InsufficientSharesError):
        trading_service.sell("Core", "AAPL", Decimal("6"))

    assert trading_service.get_cash() == before_cash
    assert _trade_count(session_factory) == before_trades


@pytest.mark.parametrize("bad_qty", [Decimal("0"), Decimal("-1"), Decimal("0.0000001"), 0, -2, True])
def test_invalid_buy_quantity_rejected_and_preserves_state(
    funded_portfolio, trading_service, price_provider, session_factory, bad_qty
):
    before_cash = trading_service.get_cash()
    before_trades = _trade_count(session_factory)
    before_calls = len(price_provider.calls)

    with pytest.raises(InvalidQuantityError):
        trading_service.buy("Core", "AAPL", bad_qty)

    assert trading_service.get_cash() == before_cash
    assert _trade_count(session_factory) == before_trades
    assert len(price_provider.calls) == before_calls


@pytest.mark.parametrize("bad_sell_qty", [Decimal("0"), Decimal("-1"), Decimal("0.0000001"), 0, -2, True])
def test_zero_and_negative_sell_quantity_rejected_and_preserves_state(
    funded_portfolio, trading_service, price_provider, session_factory, bad_sell_qty
):
    price_provider.set_price("AAPL", "100.0000")
    trading_service.buy("Core", "AAPL", Decimal("5"))
    before_cash = trading_service.get_cash()
    before_trades = _trade_count(session_factory)
    before_calls = len(price_provider.calls)

    with pytest.raises(InvalidQuantityError):
        trading_service.sell("Core", "AAPL", bad_sell_qty)

    assert trading_service.get_cash() == before_cash
    assert _trade_count(session_factory) == before_trades
    assert len(price_provider.calls) == before_calls


def test_buy_with_unavailable_price_rejected_and_preserves_state(
    funded_portfolio, trading_service, price_provider, session_factory
):
    price_provider.set_unavailable("AAPL")
    before_cash = trading_service.get_cash()
    before_trades = _trade_count(session_factory)

    with pytest.raises(MarketDataError):
        trading_service.buy("Core", "AAPL", Decimal("2"))

    assert trading_service.get_cash() == before_cash
    assert _trade_count(session_factory) == before_trades


def test_sell_with_unavailable_price_rejected_and_preserves_state(
    funded_portfolio, trading_service, price_provider, session_factory
):
    price_provider.set_price("AAPL", "100.0000")
    trading_service.buy("Core", "AAPL", Decimal("5"))
    price_provider.set_unavailable("AAPL")
    before_cash = trading_service.get_cash()
    before_trades = _trade_count(session_factory)

    with pytest.raises(MarketDataError):
        trading_service.sell("Core", "AAPL", Decimal("2"))

    assert trading_service.get_cash() == before_cash
    assert _trade_count(session_factory) == before_trades


def test_buy_with_unknown_portfolio_rejected_and_preserves_state(
    asset_service, trading_service, price_provider, session_factory
):
    asset_service.add_asset("AAPL", "Apple Inc.")
    trading_service.deposit_cash(Decimal("500.00"))
    before_cash = trading_service.get_cash()
    before_trades = _trade_count(session_factory)
    before_calls = len(price_provider.calls)

    with pytest.raises(UnknownPortfolioError):
        trading_service.buy("Missing", "AAPL", Decimal("1"))

    assert trading_service.get_cash() == before_cash
    assert _trade_count(session_factory) == before_trades
    assert len(price_provider.calls) == before_calls


def test_buy_with_unknown_ticker_rejected_and_preserves_state(
    funded_portfolio, trading_service, price_provider, session_factory
):
    before_cash = trading_service.get_cash()
    before_trades = _trade_count(session_factory)
    before_calls = len(price_provider.calls)

    with pytest.raises(UnknownTickerError):
        trading_service.buy("Core", "UNKN", Decimal("1"))

    assert trading_service.get_cash() == before_cash
    assert _trade_count(session_factory) == before_trades
    assert len(price_provider.calls) == before_calls
