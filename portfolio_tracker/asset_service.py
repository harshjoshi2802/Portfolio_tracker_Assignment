from .errors import DuplicateTickerError, UnknownTickerError
from .storage import (
    SessionLocal,
    get_asset_by_ticker,
    list_assets as repo_list_assets,
    register_asset as repo_register_asset,
    session_scope,
)


class AssetService:

    def __init__(self, session_factory=SessionLocal):
        self.session_factory = session_factory

    @staticmethod
    def normalize_ticker(ticker: str) -> str:
        return (ticker or "").strip().upper()

    def add_asset(self, ticker: str, name: str):
        norm_ticker = self.normalize_ticker(ticker)
        clean_name = (name or "").strip()
        if not norm_ticker or not clean_name:
            raise ValueError("Ticker and asset name are required.")

        with session_scope(self.session_factory) as session:
            if get_asset_by_ticker(session, norm_ticker) is not None:
                raise DuplicateTickerError(f"Asset '{norm_ticker}' already exists.")
            return repo_register_asset(session, ticker=norm_ticker, name=clean_name)

    def get_asset(self, ticker: str):
        norm_ticker = self.normalize_ticker(ticker)
        with session_scope(self.session_factory) as session:
            asset = get_asset_by_ticker(session, norm_ticker)
            if asset is None:
                raise UnknownTickerError(f"Unknown ticker '{norm_ticker}'.")
            return asset

    def list_assets(self) -> list[tuple[str, str]]:
        with session_scope(self.session_factory) as session:
            assets = repo_list_assets(session)
            return [(a.ticker, a.name) for a in assets]
