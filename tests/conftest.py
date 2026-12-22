from decimal import Decimal
import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from portfolio_tracker.asset_service import AssetService
from portfolio_tracker.market_data import MarketDataError
from portfolio_tracker.portfolio_service import PortfolioService
from portfolio_tracker.storage import Base, create_session_factory
from portfolio_tracker.trading_service import TradingService
from portfolio_tracker.web import create_app


class ControlledPriceProvider:

    def __init__(self, prices: dict[str, Decimal | None] | None = None):
        self.prices: dict[str, Decimal | None] = {
            (k or "").strip().upper(): v for k, v in (prices or {}).items()
        }
        self.fail_tickers: set[str] = set()
        self.calls: list[str] = []

    def set_price(self, ticker: str, price: Decimal | str | int | None) -> None:
        norm = ticker.strip().upper()
        self.fail_tickers.discard(norm)
        if price is None or isinstance(price, Decimal):
            self.prices[norm] = price
        else:
            self.prices[norm] = Decimal(str(price))

    def set_unavailable(self, ticker: str) -> None:
        self.fail_tickers.add(ticker.strip().upper())

    def clear_unavailable(self, ticker: str) -> None:
        self.fail_tickers.discard(ticker.strip().upper())

    def __call__(self, symbol: str) -> Decimal:
        norm = (symbol or "").strip().upper()
        self.calls.append(norm)
        if norm in self.fail_tickers:
            raise MarketDataError(f"Simulated market data failure for {norm}.")
        price = self.prices.get(norm)
        if price is None:
            raise MarketDataError(f"No controlled price configured for {norm}.")
        return price


@pytest.fixture
def session_factory():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(bind=engine)
    factory = create_session_factory(engine)
    try:
        yield factory
    finally:
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture
def price_provider():
    return ControlledPriceProvider({"AAPL": Decimal("100.0000"), "MSFT": Decimal("200.0000")})


@pytest.fixture
def asset_service(session_factory):
    return AssetService(session_factory=session_factory)


@pytest.fixture
def portfolio_service(asset_service, session_factory, price_provider):
    return PortfolioService(
        asset_service,
        session_factory=session_factory,
        quote_fetcher=price_provider,
    )


@pytest.fixture
def trading_service(asset_service, portfolio_service, session_factory, price_provider):
    service = TradingService(
        asset_service,
        portfolio_service,
        session_factory=session_factory,
        quote_fetcher=price_provider,
    )
    portfolio_service.attach_trading_service(service)
    return service


@pytest.fixture
def funded_portfolio(asset_service, portfolio_service, trading_service):
    asset_service.add_asset("AAPL", "Apple Inc.")
    asset_service.add_asset("MSFT", "Microsoft Corp.")
    portfolio = portfolio_service.create_portfolio("Core", "Long-term growth")
    trading_service.deposit_cash(Decimal("10000.00"))
    return portfolio


@pytest.fixture
def flask_app(
    tmp_path,
    session_factory,
    asset_service,
    portfolio_service,
    trading_service,
):
    log_file = tmp_path / "test_portfolio_tracker.log"
    return create_app(
        session_factory=session_factory,
        asset_service=asset_service,
        portfolio_service=portfolio_service,
        trading_service=trading_service,
        run_init_db=False,
        log_path=str(log_file),
    )


@pytest.fixture
def client(flask_app):
    return flask_app.test_client()
