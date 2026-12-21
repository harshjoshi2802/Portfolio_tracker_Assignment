from decimal import Decimal
import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from portfolio_tracker.asset_service import AssetService
from portfolio_tracker.portfolio_service import PortfolioService
from portfolio_tracker.storage import Base, create_session_factory
from portfolio_tracker.trading_service import TradingService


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
def asset_service(session_factory):
    return AssetService(session_factory=session_factory)


@pytest.fixture
def portfolio_service(asset_service, session_factory):
    return PortfolioService(asset_service, session_factory=session_factory)


@pytest.fixture
def trading_service(asset_service, portfolio_service, session_factory):
    service = TradingService(
        asset_service,
        portfolio_service,
        session_factory=session_factory,
    )
    portfolio_service.attach_trading_service(service)
    return service


@pytest.fixture
def funded_portfolio(asset_service, portfolio_service, trading_service):
    asset_service.add_asset("AAPL", "Apple Inc.")
    asset_service.add_asset("MSFT", "Microsoft Corp.")
    portfolio = portfolio_service.create_portfolio("Core", "Long-term growth")
    portfolio_service.get_portfolio("Core")
    trading_service.deposit_cash(Decimal("10000.00"))
    return portfolio
