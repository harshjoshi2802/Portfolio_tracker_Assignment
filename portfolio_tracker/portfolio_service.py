from decimal import Decimal, ROUND_HALF_UP

from .errors import (
    DuplicatePortfolioError,
    PortfolioHasSharesError,
    UnknownPortfolioError,
)
from .market_data import MarketDataError, fetch_quote_price
from .storage import (
    SessionLocal,
    create_portfolio as repo_create_portfolio,
    delete_portfolio as repo_delete_portfolio,
    get_asset_by_ticker,
    get_ordered_trades,
    get_portfolio_by_name,
    get_shared_cash,
    list_portfolios as repo_list_portfolios,
    session_scope,
)

CASH_QUANT = Decimal("0.01")
QTY_QUANT = Decimal("0.000001")
PRICE_QUANT = Decimal("0.0001")


def _quantize(value: Decimal, scale: Decimal) -> Decimal:
    return Decimal(value).quantize(scale, rounding=ROUND_HALF_UP)


class PortfolioService:

    def __init__(self, asset_service=None, session_factory=SessionLocal, quote_fetcher=fetch_quote_price):
        self.asset_service = asset_service
        self.session_factory = session_factory
        self.quote_fetcher = quote_fetcher

    def attach_trading_service(self, trading_service) -> None:
        self.trading_service = trading_service

    def create_portfolio(self, name: str, strategy: str):
        clean_name = (name or "").strip()
        clean_strategy = (strategy or "").strip()
        if not clean_name or not clean_strategy:
            raise ValueError("Portfolio name and strategy are required.")

        with session_scope(self.session_factory) as session:
            if get_portfolio_by_name(session, clean_name) is not None:
                raise DuplicatePortfolioError(f"Portfolio '{clean_name}' already exists.")
            return repo_create_portfolio(session, name=clean_name, strategy=clean_strategy)

    def get_portfolio(self, name: str):
        clean_name = (name or "").strip()
        with session_scope(self.session_factory) as session:
            portfolio = get_portfolio_by_name(session, clean_name)
            if portfolio is None:
                raise UnknownPortfolioError(f"Unknown portfolio '{clean_name}'.")
            return portfolio

    def list_portfolios(self) -> list[tuple[str, str]]:
        with session_scope(self.session_factory) as session:
            portfolios = repo_list_portfolios(session)
            return [(p.name, p.strategy) for p in portfolios]

    def _compute_holdings_and_realized(self, session, portfolio_id: int):
        trades = get_ordered_trades(session, portfolio_id=portfolio_id)
        positions: dict[str, dict[str, Decimal]] = {}
        realized_gain = Decimal("0.00")

        for trade in trades:
            raw_ticker = trade.asset.ticker if trade.asset is not None else str(trade.asset_id)
            ticker = raw_ticker.strip().upper()
            qty = _quantize(Decimal(trade.quantity), QTY_QUANT)
            price = _quantize(Decimal(trade.price), PRICE_QUANT)
            side = (trade.side or "").upper()

            if ticker not in positions:
                positions[ticker] = {
                    "quantity": Decimal("0.000000"),
                    "avg_cost": Decimal("0.000000"),
                }

            pos = positions[ticker]
            if side == "BUY":
                old_qty = pos["quantity"]
                new_qty = _quantize(old_qty + qty, QTY_QUANT)
                total_cost = (old_qty * pos["avg_cost"]) + (qty * price)
                pos["avg_cost"] = total_cost / new_qty if new_qty > 0 else Decimal("0.000000")
                pos["quantity"] = new_qty
            elif side == "SELL":
                gain = (price - pos["avg_cost"]) * qty
                realized_gain = _quantize(realized_gain + gain, CASH_QUANT)
                new_qty = _quantize(pos["quantity"] - qty, QTY_QUANT)
                pos["quantity"] = new_qty
                if new_qty == 0:
                    pos["avg_cost"] = Decimal("0.000000")

        active_positions: dict[str, dict[str, Decimal]] = {}
        for ticker, pos in positions.items():
            if pos["quantity"] > 0 and get_asset_by_ticker(session, ticker) is not None:
                active_positions[ticker] = pos

        return active_positions, realized_gain

    def delete_portfolio(self, name: str) -> None:
        clean_name = (name or "").strip()
        with session_scope(self.session_factory) as session:
            portfolio = get_portfolio_by_name(session, clean_name)
            if portfolio is None:
                raise UnknownPortfolioError(f"Unknown portfolio '{clean_name}'.")

            active_positions, _ = self._compute_holdings_and_realized(session, portfolio.id)
            if active_positions:
                raise PortfolioHasSharesError(
                    f"Cannot delete portfolio '{clean_name}' while it still holds shares."
                )

            repo_delete_portfolio(session, portfolio)

    def get_portfolio_view(self, name: str) -> dict:
        clean_name = (name or "").strip()
        with session_scope(self.session_factory) as session:
            portfolio = get_portfolio_by_name(session, clean_name)
            if portfolio is None:
                raise UnknownPortfolioError(f"Unknown portfolio '{clean_name}'.")

            active_positions, realized_gain = self._compute_holdings_and_realized(
                session, portfolio.id
            )
            cash_record = get_shared_cash(session)
            cash_balance = _quantize(
                Decimal(cash_record.balance) if cash_record is not None else Decimal("0.00"),
                CASH_QUANT,
            )

        holdings = []
        excluded_tickers: list[str] = []
        total_market_value = Decimal("0.00")
        total_unrealized_gain = Decimal("0.00")

        for ticker, pos in sorted(active_positions.items()):
            qty = _quantize(pos["quantity"], QTY_QUANT)
            avg_cost = pos["avg_cost"]

            try:
                live_price = _quantize(self.quote_fetcher(ticker), PRICE_QUANT)
            except MarketDataError:
                excluded_tickers.append(ticker)
                holdings.append(
                    {
                        "ticker": ticker,
                        "quantity": qty,
                        "avg_cost": avg_cost,
                        "current_price": None,
                        "market_value": None,
                        "unrealized_gain": None,
                    }
                )
                continue

            market_value = qty * live_price
            unrealized_gain = (live_price - avg_cost) * qty

            holdings.append(
                {
                    "ticker": ticker,
                    "quantity": qty,
                    "avg_cost": avg_cost,
                    "current_price": live_price,
                    "market_value": market_value,
                    "unrealized_gain": unrealized_gain,
                }
            )
            total_market_value = _quantize(total_market_value + market_value, CASH_QUANT)
            total_unrealized_gain = _quantize(
                total_unrealized_gain + unrealized_gain, CASH_QUANT
            )

        totals_label = "priced holdings only" if excluded_tickers else "all holdings"

        return {
            "name": portfolio.name,
            "strategy": portfolio.strategy,
            "cash": cash_balance,
            "holdings": holdings,
            "excluded_tickers": excluded_tickers,
            "total_market_value": total_market_value,
            "total_unrealized_gain": total_unrealized_gain,
            "realized_gain": realized_gain,
            "totals_label": totals_label,
        }
