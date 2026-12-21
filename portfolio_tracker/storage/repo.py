from datetime import datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Asset, Portfolio, SharedCash, Trade

def register_asset(
    session: Session,
    ticker: str,
    name: str,
    current_price: Decimal | None = None,
) -> Asset:
    asset = Asset(
        ticker=ticker,
        name=name,
        current_price=current_price,
    )
    session.add(asset)
    session.flush()
    return asset


def get_asset_by_id(session: Session, asset_id: int) -> Asset | None:
    return session.get(Asset, asset_id)


def get_asset_by_ticker(session: Session, ticker: str) -> Asset | None:
    stmt = select(Asset).where(Asset.ticker == ticker)
    return session.scalar(stmt)


def list_assets(session: Session) -> list[Asset]:
    stmt = select(Asset).order_by(Asset.id)
    return list(session.scalars(stmt))


def update_asset_price(
    session: Session,
    asset: Asset,
    price: Decimal,
) -> Asset:
    asset.current_price = price
    session.flush()
    return asset

def create_portfolio(session: Session, name: str, strategy: str) -> Portfolio:
    portfolio = Portfolio(name=name, strategy=strategy)
    session.add(portfolio)
    session.flush()
    return portfolio



def get_portfolio_by_id(session: Session, portfolio_id: int) -> Portfolio | None:
    return session.get(Portfolio, portfolio_id)


def get_portfolio_by_name(session: Session, name: str) -> Portfolio | None:
    stmt = select(Portfolio).where(Portfolio.name == name)
    return session.scalar(stmt)


def list_portfolios(session: Session) -> list[Portfolio]:
    stmt = select(Portfolio).order_by(Portfolio.id)
    return list(session.scalars(stmt))


def delete_portfolio(session: Session, portfolio: Portfolio) -> None:
    session.delete(portfolio)
    session.flush()

def store_trade(
    session: Session,
    portfolio_id: int,
    asset_id: int,
    side: str,
    quantity: Decimal,
    price: Decimal,
    executed_at: datetime,
) -> Trade:
    trade = Trade(
        portfolio_id=portfolio_id,
        asset_id=asset_id,
        side=side,
        quantity=quantity,
        price=price,
        executed_at=executed_at,
    )
    session.add(trade)
    session.flush()
    return trade


def get_ordered_trades(
    session: Session,
    portfolio_id: int | None = None,
    asset_id: int | None = None,
) -> list[Trade]:
    stmt = select(Trade)
    if portfolio_id is not None:
        stmt = stmt.where(Trade.portfolio_id == portfolio_id)
    if asset_id is not None:
        stmt = stmt.where(Trade.asset_id == asset_id)
    stmt = stmt.order_by(Trade.executed_at, Trade.id)
    return list(session.scalars(stmt))

def get_shared_cash(session: Session) -> SharedCash | None:
    stmt = select(SharedCash).order_by(SharedCash.id).limit(1)
    return session.scalar(stmt)


def update_shared_cash(
    session: Session,
    balance: Decimal,
) -> SharedCash:
    record = get_shared_cash(session)
    if record is None:
        record = SharedCash(balance=balance)
        session.add(record)
    else:
        record.balance = balance
    session.flush()
    return record
