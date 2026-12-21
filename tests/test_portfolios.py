from decimal import Decimal
import pytest

from portfolio_tracker import portfolio_service as portfolio_service_module
from portfolio_tracker.errors import (
    DuplicatePortfolioError,
    NoSelectedPortfolioError,
    PortfolioHasSharesError,
    UnknownPortfolioError,
)
from portfolio_tracker.storage import get_ordered_trades


class _PriceRecord:
    def __init__(self, current_price):
        self.current_price = current_price


def _remaining_trade_count(session_factory) -> int:
    with session_factory() as session:
        return len(get_ordered_trades(session))


def test_create_portfolio_adds_portfolio(portfolio_service):
    portfolio_service.create_portfolio("Growth", "Tech")

    assert portfolio_service.list_portfolios() == [("Growth", "Tech", False)]


def test_list_portfolios_marks_selected_portfolio(portfolio_service):
    portfolio_service.create_portfolio("Growth", "Tech")
    portfolio_service.create_portfolio("Income", "Dividends")
    portfolio_service.get_portfolio("Growth")

    assert portfolio_service.list_portfolios() == [
        ("Growth", "Tech", True),
        ("Income", "Dividends", False),
    ]


def test_select_portfolio_updates_selected_portfolio(portfolio_service):
    portfolio_service.create_portfolio("Growth", "Tech")

    selected = portfolio_service.get_portfolio("Growth")

    assert selected.name == "Growth"
    assert portfolio_service.selected_portfolio is not None
    assert portfolio_service.selected_portfolio.name == "Growth"


def test_delete_empty_portfolio_removes_it(portfolio_service):
    portfolio_service.create_portfolio("Growth", "Tech")
    portfolio_service.create_portfolio("Income", "Dividends")
    portfolio_service.get_portfolio("Growth")

    portfolio_service.delete_portfolio("Growth")

    assert portfolio_service.selected_portfolio is None
    assert portfolio_service.list_portfolios() == [("Income", "Dividends", False)]


def test_delete_portfolio_with_prior_trades_removes_trades_and_realized_gain(
    funded_portfolio, portfolio_service, trading_service, session_factory
):
    trading_service.buy("AAPL", Decimal("10"), Decimal("100.00"))
    trading_service.sell("AAPL", Decimal("10"), Decimal("120.00"))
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


def test_select_unknown_portfolio_rejected_and_preserves_state(portfolio_service):
    portfolio_service.create_portfolio("Core", "Index")
    portfolio_service.get_portfolio("Core")
    before_list = portfolio_service.list_portfolios()
    before_selected = portfolio_service.selected_portfolio.name

    with pytest.raises(UnknownPortfolioError):
        portfolio_service.get_portfolio("Missing")

    assert portfolio_service.selected_portfolio.name == before_selected
    assert portfolio_service.list_portfolios() == before_list


def test_delete_unknown_portfolio_rejected_and_preserves_state(portfolio_service):
    portfolio_service.create_portfolio("Core", "Index")
    before_list = portfolio_service.list_portfolios()

    with pytest.raises(UnknownPortfolioError):
        portfolio_service.delete_portfolio("Missing")

    assert portfolio_service.list_portfolios() == before_list


def test_delete_portfolio_with_active_shares_rejected_and_preserves_state(
    funded_portfolio, portfolio_service, trading_service, session_factory
):
    trading_service.buy("AAPL", Decimal("5"), Decimal("100.00"))
    before_list = portfolio_service.list_portfolios()
    before_cash = trading_service.get_cash()
    before_trades = _remaining_trade_count(session_factory)

    with pytest.raises(PortfolioHasSharesError):
        portfolio_service.delete_portfolio("Core")

    assert portfolio_service.list_portfolios() == before_list
    assert trading_service.get_cash() == before_cash
    assert _remaining_trade_count(session_factory) == before_trades


def test_portfolio_isolation_keeps_holdings_separate(
    asset_service, portfolio_service, trading_service, monkeypatch
):
    asset_service.add_asset("AAPL", "Apple Inc.")
    asset_service.add_asset("MSFT", "Microsoft Corp.")
    portfolio_service.create_portfolio("Alpha", "Momentum")
    portfolio_service.create_portfolio("Beta", "Value")
    trading_service.deposit_cash(Decimal("5000.00"))

    portfolio_service.get_portfolio("Alpha")
    trading_service.buy("AAPL", Decimal("10"), Decimal("100.00"))

    portfolio_service.get_portfolio("Beta")
    trading_service.buy("MSFT", Decimal("4"), Decimal("200.00"))

    monkeypatch.setattr(
        portfolio_service_module,
        "get_asset_by_ticker",
        lambda session, ticker: _PriceRecord(Decimal("110.0000") if ticker == "AAPL" else Decimal("210.0000")),
    )

    portfolio_service.get_portfolio("Alpha")
    alpha_view = portfolio_service.get_selected_portfolio_view()
    assert [h["ticker"] for h in alpha_view["holdings"]] == ["AAPL"]

    portfolio_service.get_portfolio("Beta")
    beta_view = portfolio_service.get_selected_portfolio_view()
    assert [h["ticker"] for h in beta_view["holdings"]] == ["MSFT"]


def test_market_value_and_unrealized_gain_with_controlled_price(
    funded_portfolio, portfolio_service, trading_service, monkeypatch
):
    trading_service.buy("AAPL", Decimal("10"), Decimal("100.00"))

    monkeypatch.setattr(
        portfolio_service_module,
        "get_asset_by_ticker",
        lambda session, ticker: _PriceRecord(Decimal("125.0000") if ticker == "AAPL" else None),
    )

    view = portfolio_service.get_selected_portfolio_view()

    assert len(view["holdings"]) == 1
    assert view["holdings"][0]["ticker"] == "AAPL"
    assert view["holdings"][0]["quantity"] == Decimal("10.000000")
    assert view["holdings"][0]["avg_cost"] == Decimal("100.000000")
    assert view["holdings"][0]["market_value"] == Decimal("1250.000000")
    assert view["holdings"][0]["unrealized_gain"] == Decimal("250.000000")
    assert view["total_market_value"] == Decimal("1250.00")
    assert view["total_unrealized_gain"] == Decimal("250.00")
    assert view["totals_label"] == "all holdings"


def test_unpriced_holding_sets_none_fields_and_priced_only_label(
    funded_portfolio, portfolio_service, trading_service, monkeypatch
):
    trading_service.buy("MSFT", Decimal("4"), Decimal("200.00"))

    monkeypatch.setattr(
        portfolio_service_module,
        "get_asset_by_ticker",
        lambda session, ticker: _PriceRecord(None),
    )

    view = portfolio_service.get_selected_portfolio_view()

    assert len(view["holdings"]) == 1
    assert view["holdings"][0]["ticker"] == "MSFT"
    assert view["holdings"][0]["current_price"] is None
    assert view["holdings"][0]["market_value"] is None
    assert view["holdings"][0]["unrealized_gain"] is None
    assert view["totals_label"] == "priced holdings only"
    assert view["total_market_value"] == Decimal("0.00")


def test_view_without_selected_portfolio_raises(portfolio_service):
    with pytest.raises(NoSelectedPortfolioError):
        portfolio_service.get_selected_portfolio_view()
