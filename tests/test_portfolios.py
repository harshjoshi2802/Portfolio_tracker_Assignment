from decimal import Decimal
import pytest

from portfolio_tracker.errors import (
    DuplicatePortfolioError,
    PortfolioHasSharesError,
    UnknownPortfolioError,
)
from portfolio_tracker.storage import get_ordered_trades


def _remaining_trade_count(session_factory) -> int:
    with session_factory() as session:
        return len(get_ordered_trades(session))


def test_create_portfolio_adds_portfolio(portfolio_service):
    portfolio_service.create_portfolio("Growth", "Tech")

    assert portfolio_service.list_portfolios() == [("Growth", "Tech")]


def test_list_portfolios_returns_all_portfolios_without_selection_flag(portfolio_service):
    portfolio_service.create_portfolio("Growth", "Tech")
    portfolio_service.create_portfolio("Income", "Dividends")

    assert portfolio_service.list_portfolios() == [
        ("Growth", "Tech"),
        ("Income", "Dividends"),
    ]


def test_get_portfolio_retrieves_existing_portfolio(portfolio_service):
    portfolio_service.create_portfolio("Growth", "Tech")

    fetched = portfolio_service.get_portfolio("Growth")

    assert fetched.name == "Growth"
    assert fetched.strategy == "Tech"


def test_delete_empty_portfolio_removes_it(portfolio_service):
    portfolio_service.create_portfolio("Growth", "Tech")
    portfolio_service.create_portfolio("Income", "Dividends")

    portfolio_service.delete_portfolio("Growth")

    assert portfolio_service.list_portfolios() == [("Income", "Dividends")]


def test_delete_portfolio_with_prior_trades_removes_trades_and_realized_gain(
    funded_portfolio, portfolio_service, trading_service, price_provider, session_factory
):
    price_provider.set_price("AAPL", "100.0000")
    trading_service.buy("Core", "AAPL", Decimal("10"))
    price_provider.set_price("AAPL", "120.0000")
    trading_service.sell("Core", "AAPL", Decimal("10"))
    assert _remaining_trade_count(session_factory) == 2

    portfolio_service.delete_portfolio("Core")

    assert portfolio_service.list_portfolios() == []
    assert _remaining_trade_count(session_factory) == 0


def test_duplicate_portfolio_name_rejected_and_preserves_state(portfolio_service):
    portfolio_service.create_portfolio("Core", "Index")
    before = portfolio_service.list_portfolios()

    with pytest.raises(DuplicatePortfolioError):
        portfolio_service.create_portfolio("Core", "Other")

    assert portfolio_service.list_portfolios() == before


def test_get_unknown_portfolio_rejected_and_preserves_state(portfolio_service):
    portfolio_service.create_portfolio("Core", "Index")
    before_list = portfolio_service.list_portfolios()

    with pytest.raises(UnknownPortfolioError):
        portfolio_service.get_portfolio("Missing")

    assert portfolio_service.list_portfolios() == before_list


def test_delete_unknown_portfolio_rejected_and_preserves_state(portfolio_service):
    portfolio_service.create_portfolio("Core", "Index")
    before_list = portfolio_service.list_portfolios()

    with pytest.raises(UnknownPortfolioError):
        portfolio_service.delete_portfolio("Missing")

    assert portfolio_service.list_portfolios() == before_list


def test_delete_portfolio_with_active_shares_rejected_and_preserves_state(
    funded_portfolio, portfolio_service, trading_service, price_provider, session_factory
):
    price_provider.set_price("AAPL", "100.0000")
    trading_service.buy("Core", "AAPL", Decimal("5"))
    before_list = portfolio_service.list_portfolios()
    before_cash = trading_service.get_cash()
    before_trades = _remaining_trade_count(session_factory)

    with pytest.raises(PortfolioHasSharesError):
        portfolio_service.delete_portfolio("Core")

    assert portfolio_service.list_portfolios() == before_list
    assert trading_service.get_cash() == before_cash
    assert _remaining_trade_count(session_factory) == before_trades


def test_portfolio_isolation_keeps_holdings_separate(
    asset_service, portfolio_service, trading_service, price_provider
):
    asset_service.add_asset("AAPL", "Apple Inc.")
    asset_service.add_asset("MSFT", "Microsoft Corp.")
    portfolio_service.create_portfolio("Alpha", "Momentum")
    portfolio_service.create_portfolio("Beta", "Value")
    trading_service.deposit_cash(Decimal("5000.00"))

    price_provider.set_price("AAPL", "100.0000")
    price_provider.set_price("MSFT", "200.0000")
    trading_service.buy("Alpha", "AAPL", Decimal("10"))
    trading_service.buy("Beta", "MSFT", Decimal("4"))

    price_provider.set_price("AAPL", "110.0000")
    price_provider.set_price("MSFT", "210.0000")

    alpha_view = portfolio_service.get_portfolio_view("Alpha")
    assert [h["ticker"] for h in alpha_view["holdings"]] == ["AAPL"]

    beta_view = portfolio_service.get_portfolio_view("Beta")
    assert [h["ticker"] for h in beta_view["holdings"]] == ["MSFT"]


def test_market_value_and_unrealized_gain_with_controlled_price(
    funded_portfolio, portfolio_service, trading_service, price_provider
):
    price_provider.set_price("AAPL", "100.0000")
    trading_service.buy("Core", "AAPL", Decimal("10"))
    price_provider.set_price("AAPL", "125.0000")

    view = portfolio_service.get_portfolio_view("Core")

    assert len(view["holdings"]) == 1
    assert view["holdings"][0]["ticker"] == "AAPL"
    assert view["holdings"][0]["quantity"] == Decimal("10.000000")
    assert view["holdings"][0]["avg_cost"] == Decimal("100.000000")
    assert view["holdings"][0]["current_price"] == Decimal("125.0000")
    assert view["holdings"][0]["market_value"] == Decimal("1250.000000")
    assert view["holdings"][0]["unrealized_gain"] == Decimal("250.000000")
    assert view["excluded_tickers"] == []
    assert view["total_market_value"] == Decimal("1250.00")
    assert view["total_unrealized_gain"] == Decimal("250.00")
    assert view["totals_label"] == "all holdings"


def test_unavailable_price_excludes_ticker_from_totals_and_keeps_summary(
    funded_portfolio, portfolio_service, trading_service, price_provider
):
    price_provider.set_price("AAPL", "100.0000")
    price_provider.set_price("MSFT", "200.0000")
    trading_service.buy("Core", "AAPL", Decimal("10"))
    trading_service.buy("Core", "MSFT", Decimal("4"))

    price_provider.set_price("AAPL", "125.0000")
    price_provider.set_unavailable("MSFT")

    view = portfolio_service.get_portfolio_view("Core")

    by_ticker = {h["ticker"]: h for h in view["holdings"]}
    assert by_ticker["AAPL"]["current_price"] == Decimal("125.0000")
    assert by_ticker["MSFT"]["quantity"] == Decimal("4.000000")
    assert by_ticker["MSFT"]["avg_cost"] == Decimal("200.000000")
    assert by_ticker["MSFT"]["current_price"] is None
    assert by_ticker["MSFT"]["market_value"] is None
    assert by_ticker["MSFT"]["unrealized_gain"] is None
    assert view["excluded_tickers"] == ["MSFT"]
    assert view["total_market_value"] == Decimal("1250.00")
    assert view["total_unrealized_gain"] == Decimal("250.00")
    assert view["totals_label"] == "priced holdings only"


def test_view_unknown_portfolio_raises_and_preserves_state(portfolio_service):
    portfolio_service.create_portfolio("Core", "Index")
    before_list = portfolio_service.list_portfolios()

    with pytest.raises(UnknownPortfolioError):
        portfolio_service.get_portfolio_view("Missing")

    assert portfolio_service.list_portfolios() == before_list
