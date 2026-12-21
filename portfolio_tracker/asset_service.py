from decimal import Decimal

from .errors import DuplicateTickerError, InvalidPriceError, UnknownTickerError
from .storage import (
    SessionLocal,
    get_asset_by_ticker,
    list_assets,
    register_asset,
    session_scope,
    update_asset_price,
)


class AssetService:
    def __init__(self, session_factory=SessionLocal):
        self._session_factory = session_factory

    def add_asset(self, ticker, name):
        ticker_name = ticker.strip().upper()
        with session_scope(self._session_factory) as session:
            if get_asset_by_ticker(session, ticker_name) is not None:
                raise DuplicateTickerError(f"{ticker_name} already exists")
            asset = register_asset(session, ticker_name, name)
            return asset

    def set_price(self, ticker, price):
        ticker_name = ticker.strip().upper()
        with session_scope(self._session_factory) as session:
            asset = get_asset_by_ticker(session, ticker_name)
            if asset is None:
                raise UnknownTickerError(f"{ticker_name} does not exist")

            if isinstance(price, bool) or not isinstance(price, (int, Decimal)):
                raise InvalidPriceError(f"{price} is not a valid price")

            decimal_price = Decimal(price) if isinstance(price, int) else price

            if not decimal_price.is_finite() or decimal_price < 0:
                raise InvalidPriceError(f"{price} is not a valid price")

            update_asset_price(session, asset, decimal_price)

    def list_assets(self):
        results = []
        with session_scope(self._session_factory) as session:
            for asset in list_assets(session):
                results.append((asset.ticker, asset.name, asset.current_price))
        return results
